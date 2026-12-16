"""Compile and check mode-1 jobs, with optional read-only TikTok quotes."""

import argparse
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path

import openpyxl
import business
import listing_state
from preserve_xlsx import sha256
import ready_images

TK_SPU = (
    "店铺Uid* 所属平台 标题* 前缀词 二级关键词 三级关键词 重复词过滤 品牌* 包含型号* "
    "主图位置 长主图位置 详情图位置 图片路径 计划上架时间 链接序号 类目序号 原图路径 PSD路径 "
    "镜头路径 保存草稿箱 两级SKU图 是否上长主图 是否单规格 规格顺序 SKU来源于表格 上架模式 "
    "统一价格 统一库存数量 上架状态 运费模板 保修服务 退换货承诺 是否假一赔十 发货时效* "
    "商品描述 发货模式 类目id 类目名称 店铺品牌 包装重量 包装长宽高 尺码信息 尺码图片 "
    "货币单位 货到付款 是否上传详情图 物流方案"
).split()
TK_SKU = "链接序号 固定编码 材质编码 图案编码 SKU名称 价格 数量 sku图位置".split()
MODELS = {"herbal": "Varian Herbal", "color": "Warna Biasa"}


def headers(platform):
    if platform == "pdd":
        return dict(SPU=business.SPU_HEADERS, SKU=business.SKU_HEADERS)
    if platform == "tiktok-id":
        return dict(SPU=TK_SPU, SKU=TK_SKU)
    raise ValueError("平台仅支持 pdd / tiktok-id")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(obj, required, optional=""):
    names = set(required.split())
    require(
        isinstance(obj, dict) and names <= obj.keys() <= names.union(optional.split()),
        f"字段不符，必填 {required}，可选 {optional}",
    )


def positive(n):
    return type(n) is int and n > 0


def text(value):
    return (
        isinstance(value, str)
        and value.strip() == value
        and value
        and not value.startswith("=")
    )


def seed(src, hdr):
    with closing(openpyxl.load_workbook(src, read_only=True)) as book:
        seeds = {}
        for key, names in hdr.items():
            require(key in book, f"缺少 {key}")
            values = iter(book[key].values)
            require(list(next(values, ())) == names, f"{key} 表头与平台不一致")
            seeds[key] = dict(zip(names, next(values, ())))
            require(any(seeds[key].values()), f"{key} 缺少业务种子行")
        base = seeds["SPU"]
    require(positive(base.get("类目序号")), "需要已核验的基底第2行与类目序号")
    require(
        not any(isinstance(v, str) and v.startswith("=") for v in base.values()),
        "请使用无公式的业务行",
    )
    return base


def tiktok_quantities(specs):
    return {
        "+".join(business.fixed_code({k: v}) for k, v in spec.items()): sum(
            spec.values()
        )
        for spec in specs
    }


def sku_rows(group, hdr, count, auto_price=False):
    codes = group["codes"]
    require(isinstance(codes, list) and codes, "缺少实际款号")
    specs = business.sku_specs(codes, group.get("single_code", codes[0]))
    if hdr == TK_SKU:
        allowed = tiktok_quantities(specs)
    else:
        allowed = {business.fixed_code(s) for s in specs}
    data = group["skus"]
    require(isinstance(data, list) and len(data) > 1, "当前流程需要多档 SKU")
    names = []
    fixed = set()
    for row in data:
        require(isinstance(row, list) and len(row) == len(hdr) - 1, "SKU 列数错误")
        record = dict(zip(hdr[1:], row))
        key = record["固定编码"]
        require(key in allowed and key not in fixed, "固定编码、倍数或组合顺序不符")
        fixed.add(key)
        names.append(record["SKU名称"])
        require(
            all(record.get(x) is None for x in ["材质编码", "图案编码", "SKU编码"]),
            "只使用固定编码",
        )
        require(
            positive(row[-1]) and row[-1] <= count and positive(record["数量"]),
            "库存或图位不符",
        )
        price = record["价格"]
        if "折扣" in record:
            for v in [record["单买价格"], price]:
                require(
                    type(v) in (int, float) and v > 0 and float(business.money(v)) == v,
                    "人民币价格错误",
                )
            require(
                record["单买价格"] >= price
                and positive(record["折扣"])
                and record["折扣"] <= 100,
                "单买价或折扣错误",
            )
        elif auto_price:
            require(price is None, "自动报价时 TikTok 价格列必须填 null")
        else:
            require(positive(price), "IDR 必须为正整数")
    business.validate_sku_names(names, codes)
    require(all(text(n) for n in names), "SKU 名称错误")
    return data


def positions(n):
    return "，".join(map(str, range(1, n + 1)))


def product(base, group, counts, tk):
    images = group["images"]
    row = {
        **base,
        **dict.fromkeys(
            "前缀词 二级关键词 三级关键词 重复词过滤 原图路径 PSD路径 镜头路径 计划上架时间 统一价格 统一库存数量 商品描述".split()
        ),
        "品牌*": images["brand"],
        "包含型号*": images["model"],
        "主图位置": positions(counts["main"]),
        "详情图位置": positions(counts["detail"]),
        "图片路径": str(Path(images["root"]).resolve()),
        "SKU来源于表格": 1,
        "上架状态": 0,
        "上架模式": 1,
        "两级SKU图": 0,
        "是否单规格": 0,
    }
    if not tk:
        require(
            (images["brand"], images["model"]) == ("无", "无")
            and str(base["类目id*"]) == "18558",
            "国内纹身贴需要无/无及匹配类目",
        )
        return {
            **row,
            **dict.fromkeys("统一单买价格 统一折扣 视频id 视频url 视频路径".split()),
            "规格顺序": "颜色-型号",
        }
    require(
        images["brand"] == "No Brand" and images["model"] == MODELS.get(group["kind"]),
        "印尼品牌或型号不匹配",
    )
    require(
        str(base["类目id"]) == "824592" and base["货币单位"] == "IDR",
        "印尼类目或币种错误",
    )
    require(
        base["所属平台"] in ("TIKTOK_SHOP", "TOKOPEDIA", "TIKTOK_SHOP,TOKOPEDIA"),
        "渠道错误",
    )
    require(
        positive(group["weight"]) and text(group["description"]), "需提供重量和说明"
    )
    return {
        **row,
        "商品描述": group["description"],
        "包装重量": group["weight"],
        "店铺品牌": "No Brand",
        "是否上长主图": 0,
        "长主图位置": None,
        "是否上传详情图": 1,
        "规格顺序": "Specification#color",
        "尺码信息": None,
        "尺码图片": None,
    }


def check_tiktok_main_images(reports, links=()):
    """Report each non-square main once, even when shops share a group."""
    numbers = defaultdict(list)
    for number, link in enumerate(links, 1):
        numbers[link["group"]].append(str(number))

    problems = []
    for name, report in reports.items():
        label = f"组 {name}"
        if name in numbers:
            label += f"（链接 {'、'.join(numbers[name])}）"
        for item in report["files"]:
            if item["role"] != "main":
                continue
            width, height = item["width"], item["height"]
            if width != height:
                problems.append(
                    f"{label} {item['relative']} {width}×{height} 像素，来源 {item['source']}"
                )
    if problems:
        raise ValueError(
            f"TikTok 模式 1 普通主图须为 1:1，发现 {len(problems)} 张非方图。"
            "请更换后重新检查。\n" + "\n".join(problems)
        )


def inspect_groups(groups, tk, links):
    reports = {}
    for name, g in groups.items():
        fields(
            g,
            "images codes skus" + (" kind description weight" if tk else ""),
            "single_code",
        )
        reports[name] = ready_images.validate(g["images"])
    if tk:
        check_tiktok_main_images(reports, links)
    return reports


def build_groups(groups, reports, base, hdr, tk, auto_price=False):
    products, seen = {}, {}
    folders = set()
    for name, g in groups.items():
        images = g["images"]
        report = reports[name]
        counts = report["counts"]
        row = product(base, g, counts, tk)
        folder = Path(row["图片路径"]) / images["brand"] / images["model"]
        require(folder not in folders, "重复成品目录，请复用同一组")
        folders.add(folder)
        skus = sku_rows(g, hdr["SKU"], counts["sku"], auto_price)
        first = next(f["pixel_sha256"] for f in report["files"] if f["role"] == "main")
        if first in seen and seen[first] != g["codes"]:
            raise ValueError(f"{name} 和其他款首图相同，请核对是否串图")
        seen[first] = g["codes"]
        products[name] = (row, skus)
    return products


def link_rows(cfg, hdr, products, tk):
    spus, skus, titles = [], [], defaultdict(list)
    history = cfg.get("history", [])
    require(
        isinstance(history, list) and all(Path(p).is_absolute() for p in history),
        "历史表需使用绝对路径",
    )
    for i, link in enumerate(cfg["links"], 1):
        fields(link, "uid title group")
        uid, title = link["uid"], link["title"]
        require(text(title) and len(title) <= 255, "标题为空或过长")
        titles[uid].append(title)
        template, items = products[link["group"]]
        row = {
            **template,
            "店铺Uid*": uid,
            "标题*": title,
            "链接序号": i,
            "保存草稿箱": cfg["draft"],
        }
        if not tk:
            row["所属平台"] = uid
        spus.append([row[k] for k in hdr["SPU"]])
        skus.extend([[i, *sku] for sku in items])
    for uid, values in titles.items():
        if not tk:
            business.validate_titles(values, len(values))
        listing_state.check_titles(values, uid, history_paths=history)
    return {s: dict(rows=r, seed_rows=[2]) for s, r in [("SPU", spus), ("SKU", skus)]}


def quote_tiktok(cfg, sheets):
    import pricing_api

    pricing = cfg["pricing"]
    fields(pricing, "stores sizes discount_percent", "version manual manual_by_uid")
    stores, sizes = pricing["stores"], pricing["sizes"]
    require(isinstance(stores, dict) and isinstance(sizes, dict), "缺少店铺或尺寸映射")
    quantities = {}
    for group in cfg["groups"].values():
        codes = group["codes"]
        require(all(c in sizes for c in codes), "请提供每个款号的尺寸档")
        specs = business.sku_specs(codes, group.get("single_code", codes[0]))
        quantities.update(tiktok_quantities(specs))

    requests = defaultdict(dict)
    rows = sheets["SKU"]["rows"]
    for link_id, sku, *_ in rows:
        uid = cfg["links"][link_id - 1]["uid"]
        require(text(stores.get(uid)), "请提供店铺 UID 对应的店铺名")
        requests[uid][sku] = dict(sku=sku, quantity=quantities[sku])

    options = {k: v for k, v in pricing.items() if k not in ("stores", "manual_by_uid")}
    scoped = pricing.get("manual_by_uid", {})
    if "manual_by_uid" in pricing:
        require(
            "manual" not in pricing
            and isinstance(scoped, dict)
            and scoped
            and scoped.keys() <= requests.keys(),
            "请按本批 UID 指定手动价，不能同时设置全店手动价",
        )
    result = pricing_api.quote_all(
        [
            dict(
                platform="tiktok_id",
                store=stores[uid],
                items=list(items.values()),
                **options,
                **({"manual": scoped[uid]} if uid in scoped else {}),
            )
            for uid, items in requests.items()
        ]
    )
    prices = {
        (uid, item["sku"]): item["price"]
        for uid, batch in zip(requests, result["batches"], strict=True)
        for item in batch["items"]
    }

    col = TK_SKU.index("价格")
    priced = [
        [*row[:col], prices[cfg["links"][row[0] - 1]["uid"], row[1]], *row[col + 1 :]]
        for row in rows
    ]
    return {**sheets, "SKU": {**sheets["SKU"], "rows": priced}}, result["version"]


def plan(cfg):
    fields(
        cfg, "platform source output draft groups links", "history local_only pricing"
    )
    hdr = headers(cfg["platform"])
    tk = cfg["platform"] == "tiktok-id"
    auto_price = "pricing" in cfg
    require(tk or not auto_price, "仅 TikTok 支持接口自动报价")
    require(type(cfg["draft"]) is int and cfg["draft"] in (0, 1), "请明确草稿值 0 或 1")
    require(
        isinstance(cfg["groups"], dict)
        and cfg["groups"]
        and isinstance(cfg["links"], list)
        and all(isinstance(x, dict) for x in cfg["links"])
        and set(cfg["groups"]) == {x.get("group") for x in cfg["links"]},
        "组与链接对应错误",
    )
    src, out = Path(cfg["source"]), Path(cfg["output"])
    require(
        all(p.is_absolute() and p.suffix.lower() == ".xlsx" for p in [src, out]),
        "需要绝对 xlsx 路径",
    )
    require(
        src.is_file() and not out.exists() and not out.is_symlink(),
        "基底缺失或输出已存在",
    )
    digest = sha256(src)
    base = seed(src, hdr)
    reports = inspect_groups(cfg["groups"], tk, cfg["links"])
    products = build_groups(cfg["groups"], reports, base, hdr, tk, auto_price)
    require(type(cfg.get("local_only", False)) is bool, "local_only 应为布尔值")
    if not cfg.get("local_only"):
        require(
            all(p["图片路径"].startswith("\\\\") for p, _ in products.values()),
            "上架机需要共享 UNC 成品路径",
        )
    sheets = link_rows(cfg, hdr, products, tk)
    metadata = {}
    if auto_price:
        sheets, version = quote_tiktok(cfg, sheets)
        metadata = {"pricing_version": version}
    require(sha256(src) == digest, "基底发生变化")
    previews = [
        dict(sheet="SPU", range=r)
        for r in (["H1:M2", "T1:Z2"] if tk else ["H1:L2", "S1:X2"])
    ]
    previews.append(
        dict(
            sheet="SKU",
            range="A1:"
            + ("H" if tk else "J")
            + str(min(9, 1 + len(sheets["SKU"]["rows"]))),
        )
    )
    job = dict(
        operation="batch",
        source=str(src.resolve()),
        source_sha256=digest,
        output=str(out.resolve()),
        headers=hdr,
        sheets=sheets,
        previews=previews,
        **metadata,
    )
    warnings = [w for r in reports.values() for w in r["warnings"]]
    if cfg.get("local_only"):
        warnings.append("仅限本机测试，未验证其他机器可访问性")
    if not cfg.get("history"):
        warnings.append("未提供历史表，仅检查本批同店标题")
    if not tk and cfg["draft"]:
        warnings.append("拼多多原厂批注提示草稿未实现，勿依赖该值防止发布")
    return (
        job,
        reports,
        dict(
            links=len(cfg["links"]),
            skus=len(sheets["SKU"]["rows"]),
            warnings=warnings,
            counts={name: r["counts"] for name, r in reports.items()},
            **metadata,
        ),
    )


def save(path, data):
    with path.open("x", encoding="utf8") as file:
        json.dump(data, file, ensure_ascii=False, allow_nan=False, indent=2)


def prepare(cfg, directory):
    job, reports, summary = plan(cfg)
    directory.mkdir(parents=True, exist_ok=False)
    roots = {}
    for key, g in cfg["groups"].items():
        images = g["images"]
        require(
            ready_images.validate(images, copy=True) == reports[key],
            "图片在准备期间发生变化",
        )
        roots[key] = {field: images[field] for field in ["root", "brand", "model"]}
    path = directory / "job.json"
    save(path, job)
    save(
        directory / "manifest.json",
        dict(images=reports, roots=roots, summary=summary, job_sha256=sha256(path)),
    )
    return job


def verify(directory):
    manifest = listing_state._json((directory / "manifest.json").read_bytes())
    path = directory / "job.json"
    require(sha256(path) == manifest["job_sha256"], "任务清单已变更")
    job = listing_state._json(path.read_bytes())
    require(sha256(job["source"]) == job["source_sha256"], "基底已变化")
    reports = {
        key: ready_images.validate(root) for key, root in manifest["roots"].items()
    }
    if job["headers"]["SPU"] == TK_SPU:
        check_tiktok_main_images(reports)
    for key, current in reports.items():

        def hashes(report):
            return {f["relative"]: f["sha256"] for f in report["files"]}

        require(hashes(current) == hashes(manifest["images"][key]), f"{key} 成品图变化")
    digest = sha256(job["output"])
    with closing(openpyxl.load_workbook(job["output"], read_only=True)) as book:
        for name, hdr in job["headers"].items():
            values = [list(r) for r in book[name].values]
            require(values == [hdr, *job["sheets"][name]["rows"]], f"{name} 回读不符")
    require(sha256(job["output"]) == digest, "工作簿在核验期间变化")
    return {**manifest["summary"], "output_sha256": digest, "output": job["output"]}


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ["plan", "prepare", "verify"]:
        sub = actions.add_parser(action)
        if action != "verify":
            sub.add_argument("config", type=Path)
        if action != "plan":
            sub.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "verify":
        report = verify(args.directory)
    else:
        cfg = listing_state._json(args.config.read_bytes())
        if args.action == "plan":
            report = plan(cfg)[2]
        else:
            prepare(cfg, args.directory)
            report = listing_state._json(
                (args.directory / "manifest.json").read_bytes()
            )["summary"]
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
