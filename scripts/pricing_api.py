"""Validated read-only listing quotes. Uses only Python's standard library."""

import argparse
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import re
import ssl
import sys

PLATFORM = "tiktok_id"
HOST = "192.168.10.22"
SECURE = Path(r"C:\ProgramData\JingzhiPricing\secure")
MAX_BODY = 1024 * 1024


def _check(ok, message="报价响应与请求不符，整批停止写表"):
    if not ok:
        raise ValueError(message)


def _post(body):
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    _check(len(raw) <= MAX_BODY, "请求超过 1 MiB，请缩小批次")
    try:
        key = (
            os.environ.get("PRICING_TOKEN")
            or (SECURE / "api.key").read_text("ascii").strip()
        )
        _check(re.fullmatch(r"[!-~]{32,512}", key), "报价令牌无效")
        cert = os.environ.get("PRICING_CERT") or str(SECURE / "server.crt")
        context = ssl.create_default_context(cafile=cert)
        conn = HTTPSConnection(HOST, 8765, context=context, timeout=30)
        try:
            conn.request(
                "POST",
                "/v1/quotes",
                body=raw,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + key,
                },
            )
            res = conn.getresponse()
            _check(
                res.status == 200, f"报价 HTTP {res.status}，请检查鉴权、请求和规则版本"
            )
            payload = res.read(2 * MAX_BODY + 1)
            _check(len(payload) <= 2 * MAX_BODY, "报价响应过大")
            return json.loads(payload)
        finally:
            conn.close()
    except (HTTPException, OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("报价连接或响应异常，请检查局域网服务、令牌和证书") from None


def _validate(data):
    fields = {
        "platform",
        "store",
        "sizes",
        "items",
        "discount_percent",
        "version",
        "quantity_table",
        "manual",
    }
    _check(
        isinstance(data, dict)
        and data.keys() <= fields
        and data.get("platform") == PLATFORM,
        "平台或报价参数错误",
    )
    store = data.get("store")
    _check(
        isinstance(store, str) and store.strip() == store and store, "需要本批店铺名"
    )
    tiers = data.get("sizes", {})
    _check(
        isinstance(tiers, dict)
        and (tiers or PLATFORM == "shopee_id")
        and all(
            isinstance(v, str) and re.fullmatch("[A-P]", v) for v in tiers.values()
        ),
        "请指定款号对应的 A–P 尺寸档",
    )
    if PLATFORM == "tiktok_id":
        discount = data.get("discount_percent")
        _check(
            type(discount) in (int, float) and 0 <= discount < 100,
            "TikTok 需要本批活动优惠比例",
        )
    else:
        _check(
            "discount_percent" not in data and "quantity_table" not in data,
            "Shopee 不使用 TikTok 参数",
        )
    _check(type(data.get("quantity_table", False)) is bool, "数量价格表开关应为布尔值")
    items = data.get("items")
    _check(isinstance(items, list) and items, "缺少发货明细")
    for item in items:
        _check(
            isinstance(item, dict)
            and item.keys() == {"sku", "quantity"}
            and isinstance(item["sku"], str)
            and 1 <= len(item["sku"]) <= 512
            and type(item["quantity"]) is int
            and 1 <= item["quantity"] <= 100,
            "请核对发货 SKU 和总张数",
        )
    if "version" in data:
        _check(isinstance(data["version"], str) and data["version"], "报价版本为空")


def _money(n):
    return type(n) is int and 0 < n < 10**12


def _manual_items(data):
    items = data["items"]
    if "manual" not in data:
        return [{"sku": i["sku"]} for i in items]
    rule = data["manual"]
    keys = {"by_sku", "by_quantity", "linear", "confirmations"}
    _check(isinstance(rule, dict) and rule and rule.keys() <= keys, "手动定价字段错误")
    skus = {i["sku"] for i in items}
    tiers = {str(i["quantity"]) for i in items}
    for name, allowed in [("by_sku", skus), ("by_quantity", tiers)]:
        if name in rule:
            values = rule[name]
            _check(
                isinstance(values, dict)
                and values
                and values.keys() <= allowed
                and all(_money(v) for v in values.values()),
                f"{name} 未匹配本批规格或价格无效",
            )
    if "linear" in rule:
        linear = rule["linear"]
        _check(
            isinstance(linear, dict)
            and linear.keys() == {"first", "step"}
            and _money(linear["first"])
            and type(linear["step"]) is int
            and 0 <= linear["step"] < 10**12,
            "请指定正整数首价和非负整数增量",
        )
    if "confirmations" in rule:
        codes = rule["confirmations"]
        _check(
            PLATFORM == "tiktok_id"
            and isinstance(codes, dict)
            and codes
            and codes.keys() <= skus
            and all(
                isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                for v in codes.values()
            ),
            "请核对待确认的 SKU 和报价摘要",
        )
    return [_manual_row(rule, item["sku"], item["quantity"]) for item in items]


def _manual_row(rule, sku, quantity):
    price = rule.get("by_sku", {}).get(sku)
    if price is None:
        price = rule.get("by_quantity", {}).get(str(quantity))
    if price is None and "linear" in rule:
        linear = rule["linear"]
        price = linear["first"] + (quantity - 1) * linear["step"]
    confirmation = rule.get("confirmations", {}).get(sku)
    if price is None:
        _check(confirmation is None, "确认必须对应手动原价")
        return {"sku": sku}
    _check(_money(price), "指定原价超出范围")
    return {
        "sku": sku,
        "override": str(price),
        **({"confirmation": confirmation} if confirmation else {}),
    }


class PendingQuotes(ValueError):
    def __init__(self, version, details):
        self.version = version
        super().__init__(details)


def _pending(row, sent):
    issue = f"{row['sku']} ({row['reason']})"
    if "confirmation" not in row:
        return issue
    _check(
        "override" in sent
        and row.get("preview_price") == int(sent["override"])
        and isinstance(row.get("profit_cny"), str)
        and re.fullmatch("[0-9a-f]{64}", str(row["confirmation"]))
    )
    return (
        f"{issue} 原价 Rp {row['preview_price']}，投前利润 ¥{row['profit_cny']}，"
        f"待用户确认 confirmation={row['confirmation']}"
    )


def _check_override(row, sent):
    if "override" not in sent:
        _check(row.get("source") != "override" and "warning" not in row)
        return
    _check(
        row.get("source") == "override" and row["price"] == int(sent["override"]),
        "接口未按指定原价报价",
    )
    if PLATFORM == "tiktok_id":
        _check(
            isinstance(row.get("profit_cny"), str)
            and re.fullmatch(r"-?\d+\.\d{6}", row["profit_cny"]),
            "缺少投前利润",
        )
    _check(
        ("warning" in row) == ("confirmation" in sent), "低利润报价尚未确认或确认已失效"
    )


def _verify(response, body, expected):
    _check(isinstance(response, dict) and isinstance(response.get("items"), list))
    rows = response["items"]
    _check(len(rows) == len(expected) and all(isinstance(r, dict) for r in rows))
    for field in ("platform", "store", "discount_percent"):
        _check(
            response.get(field) == body.get(field)
            and not isinstance(response.get(field), bool)
        )
    version = response.get("version")
    _check(
        isinstance(version, str)
        and version
        and version == body.get("version", version),
        "定价版本变化，请整批重算",
    )
    for row, item in zip(rows, expected):
        _check(row.get("sku") == item["sku"])
    if response.get("ready") is not True:
        errors = [
            _pending(row, sent)
            for row, sent in zip(rows, body["items"])
            if row.get("reason")
        ]
        raise PendingQuotes(
            version,
            f"{body['store']} 报价待确认 version={version} " + ", ".join(errors),
        )
    for row, item, sent in zip(rows, expected, body["items"]):
        _check("reason" not in row and row.get("currency") == "IDR")
        _check(
            type(row.get("quantity")) is int and row["quantity"] == item["quantity"],
            "发货张数不符",
        )
        _check(type(row.get("price")) is int and row["price"] > 0, "缺少有效 IDR 原价")
        _check_override(row, sent)
    return version


def quote(data):
    """Quote one store. Keep expected quantities local, independently check service parsing."""
    _validate(data)
    options = {k: v for k, v in data.items() if k not in ("items", "manual")}
    items = data["items"]
    expanded = _manual_items(data)
    _check(
        data.get("sizes") or all("override" in i for i in expanded),
        "自动取价需要尺寸档",
    )
    issues = []
    rows = []
    for start in range(0, len(items), 1000):
        chunk = items[start : start + 1000]
        body = {**options, "items": expanded[start : start + 1000]}
        response = _post(body)
        try:
            version = _verify(response, body, chunk)
        except PendingQuotes as exc:
            version = exc.version
            issues.append(str(exc))
        options = {**options, "version": version}
        rows.extend(response["items"])
    if issues:
        raise PendingQuotes(version, "\n".join(issues))
    return {**response, "items": rows}


def quote_all(batches):
    _check(isinstance(batches, list) and batches, "需要至少一组报价")
    version = None
    totals = {}
    results = []
    issues = []
    for data in batches:
        _validate(data)
        _check(
            data.get("discount_percent") == batches[0].get("discount_percent"),
            "同批优惠不一致",
        )
        _check(version is None or data.get("version", version) == version, "版本不一致")
        try:
            res = quote({**data, "version": version} if version else data)
        except PendingQuotes as exc:
            version = exc.version
            issues.append(str(exc))
            continue
        version = res["version"]
        results.append(res)
        if data.get("quantity_table"):
            for row in res["items"]:
                n = row["quantity"]
                _check(
                    totals.setdefault(n, row["price"]) == row["price"],
                    f"数量价格表 {n} 张有多个原价",
                )
    if issues:
        raise PendingQuotes(version, "\n".join(issues))
    return {
        "ready": True,
        "version": version,
        "batches": results,
        "quantity_prices": [
            {"quantity": n, "price": totals[n]} for n in sorted(totals)
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.input.read_text("utf-8-sig"))
        result = quote_all(data if isinstance(data, list) else [data])
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except (ValueError, OSError) as exc:
        print(f"停止写表。{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
