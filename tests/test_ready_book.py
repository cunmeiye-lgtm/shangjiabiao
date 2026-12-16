"""Mode 1 schema and end-to-end job gates without any live share or seller data."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ready_book as rb
import pricing_api

TITLE = "彩色纹身贴粉色花朵绿叶水彩晕染飘落花瓣锁骨贴纸清新温柔风"


@pytest.fixture(params=["pdd", "tiktok-id"])
def setup(request, tmp_path, monkeypatch):
    tk = request.param == "tiktok-id"
    src = tmp_path / "source.xlsx"
    src.write_bytes(b"sample")
    root = tmp_path / "goods"
    images = dict(
        root=str(root),
        brand="No Brand" if tk else "无",
        model="Varian Herbal" if tk else "无",
    )
    skus = (
        [
            ["AA01", None, None, "1 lembar", 48000, 200, 2],
            ["AA01*2", None, None, "2 lembar", 68000, 200, 2],
        ]
        if tk
        else [
            ["AA01", None, "花叶一张", None, 4.77, 3.77, 100, 95, 1],
            ["AA01*2", None, "花叶两张", None, 5, 4, 100, 95, 1],
        ]
    )
    group = dict(images=images, codes=["AA01"], skus=skus)
    if tk:
        group.update(kind="herbal", description="Stiker tato herbal.", weight=15)
    data = dict(
        local_only=True,
        platform=request.param,
        source=str(src),
        output=str(tmp_path / "out.xlsx"),
        draft=int(tk),
        groups={"a": group},
        links=[
            dict(uid=uid, group="a", title="Stiker Tato Bunga" if tk else TITLE)
            for uid in ["S123", "S234"]
        ],
    )
    headers = rb.headers(request.param)
    base = {
        "所属平台": "TIKTOK_SHOP,TOKOPEDIA",
        "店铺品牌": "No Brand",
        "类目id": 824592,
        "类目id*": 18558,
        "类目序号": 1,
        "上架状态": 1,
        "货币单位": "IDR",
        "物流方案": "REQUIRED",
        "原图路径": "stale",
        "PSD路径": "stale",
        "包装重量": 23,
        "商品描述": "old",
        "统一价格": 45,
        "统一折扣": 88,
    }

    def book(rows):
        return type("Book", (dict,), {"close": lambda self: None})(
            {s: SimpleNamespace(values=iter([headers[s], *rows[s]])) for s in headers}
        )

    monkeypatch.setattr(
        rb.openpyxl,
        "load_workbook",
        lambda *a, **k: book(
            {"SPU": [[base.get(h) for h in headers["SPU"]]], "SKU": [["sample"]]}
        ),
    )
    report = dict(
        counts=dict(main=5, detail=2, sku=2, white=1),
        files=[
            dict(
                relative="x",
                sha256="a",
                role="main",
                pixel_sha256="p",
                width=1254,
                height=1254,
                source="front.png",
            )
        ],
        warnings=[],
    )
    monkeypatch.setattr(rb.ready_images, "validate", lambda images, **kw: report)
    return data, book, report


@pytest.mark.parametrize("setup", ["tiktok-id"], indirect=True)
@pytest.mark.parametrize("draft", [0, 1])
def test_reject_all_bad_mains_before_quote_or_copy(
    priced, draft, tmp_path, monkeypatch
):
    cfg = {**priced, "draft": draft}
    group = cfg["groups"]["a"]
    root = str(tmp_path / "second")
    cfg["groups"]["b"] = {**group, "images": {**group["images"], "root": root}}
    cfg["links"].append(dict(uid="S345", group="b", title="Stiker Tato Bunga"))

    def inspect(images, *, copy=False):
        assert not copy
        second = images["root"] == root
        sizes = (
            [(1000, 1000), (1500, 900)]
            if second
            else [(1000, 1000), (1054, 1492), (1280, 1824)]
        )
        files = [
            dict(
                role="main",
                width=w,
                height=h,
                pixel_sha256=str(i),
                relative=f"主图/images/主图_{i:02}.png",
                source=str(Path(images["root"]) / f"photo{i}.png"),
            )
            for i, (w, h) in enumerate(sizes, 1)
        ]
        return dict(
            files=files, counts=dict(main=len(files), detail=2, sku=2), warnings=[]
        )

    monkeypatch.setattr(rb.ready_images, "validate", inspect)
    monkeypatch.setattr(rb, "quote_tiktok", lambda *_: pytest.fail("提前报价"))
    with pytest.raises(ValueError, match="1:1") as exc:
        rb.prepare(cfg, tmp_path / "job")
    msg = str(exc.value)
    assert all(
        s in msg
        for s in (
            "链接 1、2",
            "链接 3",
            "主图_02.png",
            "主图_03.png",
            "1054×1492",
            "1280×1824",
            "1500×900",
            root,
            "photo2.png",
        )
    )
    assert msg.count("1054×1492") == 1 and "主图_01.png" not in msg
    assert not (tmp_path / "job").exists() and not Path(cfg["output"]).exists()


def test_non_main_images_and_pdd_are_exempt(setup):
    cfg, _, report = setup
    roles = ["detail", "sku", "white"]
    if cfg["platform"] == "pdd":
        roles.append("main")
    report["files"].extend(dict(role=r, width=800, height=1600) for r in roles)
    assert rb.plan(cfg)[2]["links"] == 2


@pytest.mark.parametrize("setup", ["tiktok-id"], indirect=True)
def test_verify_rechecks_old_main_dimensions(setup, tmp_path, monkeypatch):
    cfg, book, report = setup
    dr = tmp_path / "old"
    job = rb.prepare(cfg, dr)
    rows = {s: v["rows"] for s, v in job["sheets"].items()}
    monkeypatch.setattr(rb.openpyxl, "load_workbook", lambda *a, **k: book(rows))
    Path(job["output"]).write_bytes(b"old")
    report["files"][0]["height"] = 1400
    with pytest.raises(ValueError, match="1254×1400"):
        rb.verify(dr)


def test_prepare_verify(setup, tmp_path, monkeypatch):
    cfg, book, report = setup
    dr = tmp_path / "job"
    job = rb.prepare(cfg, dr)
    assert json.loads((dr / "job.json").read_text(encoding="utf8")) == job
    rows = {s: v["rows"] for s, v in job["sheets"].items()}
    r = dict(zip(job["headers"]["SPU"], rows["SPU"][1]))
    assert (
        r["链接序号"] == 2
        and r["上架状态"] == 0
        and r["上架模式"] == 1
        and r["保存草稿箱"] == cfg["draft"]
    )
    assert not any(r[n] for n in ["原图路径", "PSD路径", "镜头路径", "统一价格"])
    assert r["详情图位置"] == "1，2" and r["主图位置"] == "1，2，3，4，5"
    assert [x[0] for x in rows["SKU"]] == [1, 1, 2, 2]
    if cfg["draft"]:
        assert (
            r["包含型号*"] == "Varian Herbal"
            and r["包装重量"] == 15
            and r["商品描述"] == "Stiker tato herbal."
        )
    else:
        assert (
            r["所属平台"] == "S234" and r["统一折扣"] is None and r["商品描述"] is None
        )
    monkeypatch.setattr(rb.openpyxl, "load_workbook", lambda *a, **k: book(rows))
    Path(job["output"]).write_bytes(b"new")
    assert rb.verify(dr)["links"] == 2
    rows["SKU"][1][-1] = 0
    with pytest.raises(ValueError):
        rb.verify(dr)
    rows["SKU"][1][-1] = 2 if cfg["draft"] else 1
    report["files"][0]["sha256"] = "other"
    with pytest.raises(ValueError):
        rb.verify(dr)


@pytest.mark.parametrize(
    "bad",
    [
        "uid",
        "collision",
        "sku",
        "quantity",
        "code",
        "price",
        "image",
        "stock",
        "draft",
        "group",
        "unknown",
        "source",
        "history",
        "model",
        "headers",
    ],
)
def test_reject(setup, bad, tmp_path):
    cfg, _, _ = setup
    g = cfg["groups"]["a"]
    s = g["skus"][0]
    if bad == "uid":
        cfg["links"][0]["uid"] = "123"
    if bad == "collision":
        cfg["links"][1]["uid"] = "S123"
    if bad == "sku":
        s[3 if cfg["draft"] else 2] = "AA01"
    if bad == "quantity":
        s[0] = "AA01*1"
    if bad == "code":
        s[0] = "OTHER"
    if bad == "price":
        s[4] = -1
    if bad == "image":
        s[-1] = 3
    if bad == "stock":
        s[5 if cfg["draft"] else 6] = "200"
    if bad == "draft":
        cfg["draft"] = True
    if bad == "group":
        cfg["links"][0]["group"] = "unknown"
    if bad == "unknown":
        cfg["mode"] = 0
    if bad == "source":
        cfg["output"] = cfg["source"]
    if bad == "history":
        cfg["history"] = ["nonexistent.xlsx"]
    if bad == "model":
        g["images"]["model"] = "Warna Biasa"
    if bad == "headers":
        cfg["platform"] = "pdd" if cfg["draft"] else "tiktok-id"
    with pytest.raises((ValueError, RuntimeError, OSError)):
        rb.prepare(cfg, tmp_path / "job")
    assert not (tmp_path / "job/job.json").exists()


def test_plan_cli(setup, monkeypatch, tmp_path, capsys):
    cfg, _, _ = setup
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({**cfg, "draft": 1}), encoding="utf8")
    monkeypatch.setattr(sys, "argv", ["ready_book", "plan", str(path)])
    rb.main()
    result = json.loads(capsys.readouterr().out)
    assert result["links"] == 2 and result["skus"] == 4
    assert result["warnings"]
    assert not Path(cfg["output"]).exists()


def test_unc(setup):
    cfg, _, _ = setup
    cfg.pop("local_only")
    with pytest.raises(ValueError, match="UNC"):
        rb.plan(cfg)


@pytest.mark.parametrize("setup", ["tiktok-id"], indirect=True)
def test_scope_manual_by_store(priced, monkeypatch):
    def send(body):
        return dict(
            body,
            ready=True,
            version="v",
            items=[
                dict(
                    sku=it["sku"],
                    currency="IDR",
                    quantity=n,
                    price=int(it.get("override", 60000)),
                    source="override" if "override" in it else "formula",
                    profit_cny="1.000000",
                )
                for n, it in enumerate(body["items"], 1)
            ],
        )

    monkeypatch.setattr(pricing_api, "_post", send)
    priced["pricing"]["manual_by_uid"] = {"S123": {"by_quantity": {"1": 52000}}}
    rows = rb.plan(priced)[0]["sheets"]["SKU"]["rows"]
    assert [r[5] for r in rows] == [52000, 60000, 60000, 60000]
    priced["pricing"]["manual_by_uid"] = {"S999": {"by_quantity": {"1": 52000}}}
    with pytest.raises(ValueError):
        rb.plan(priced)
    del priced["pricing"]["manual_by_uid"]
    priced["pricing"]["manual"] = {"linear": {"first": 50000, "step": 20000}}
    rows = rb.plan(priced)[0]["sheets"]["SKU"]["rows"]
    assert [r[5] for r in rows] == [50000, 70000] * 2


def test_multipack():
    g = dict(
        codes=["AA01", "AA02"],
        single_code="AA02",
        skus=[
            ["AA02", None, None, "1 lembar", 48000, 200, 2],
            ["AA01*2+AA02*2", None, None, "4 lembar", 96000, 200, 1],
        ],
    )
    assert rb.sku_rows(g, rb.TK_SKU, 2) == g["skus"]
    g["skus"][1][0] = "(AA01+AA02)*2"
    with pytest.raises(ValueError):
        rb.sku_rows(g, rb.TK_SKU, 2)


def test_seed_required(setup, monkeypatch):
    cfg, book, _ = setup
    monkeypatch.setattr(
        rb.openpyxl,
        "load_workbook",
        lambda *a, **k: book({"SPU": [[1] * 50], "SKU": []}),
    )
    with pytest.raises(ValueError, match="SKU"):
        rb.plan(cfg)


def test_duplicate_destination(setup):
    cfg, _, _ = setup
    cfg["groups"]["other"] = cfg["groups"]["a"]
    cfg["links"][0]["group"] = "other"
    with pytest.raises(ValueError, match="目录"):
        rb.plan(cfg)


def test_strict_readback(setup, monkeypatch, tmp_path):
    cfg, book, _ = setup
    dr = tmp_path / "work"
    job = rb.prepare(cfg, dr)
    rows = {s: v["rows"] for s, v in job["sheets"].items()}
    rows["SPU"].insert(0, [None] * len(rows["SPU"][0]))
    monkeypatch.setattr(rb.openpyxl, "load_workbook", lambda *a, **k: book(rows))
    Path(job["output"]).write_bytes(b"new")
    with pytest.raises(ValueError):
        rb.verify(dr)


@pytest.mark.parametrize("setup", ["pdd"], indirect=True)
def test_pdd_keeps_manual_prices_and_never_calls_api(setup, monkeypatch):
    cfg, _, _ = setup
    monkeypatch.setattr(pricing_api, "_post", lambda _: pytest.fail())
    job = rb.plan(cfg)[0]
    assert "pricing_version" not in job
    assert job["sheets"]["SKU"]["rows"][0][5:9] == [4.77, 3.77, 100, 95]
    with pytest.raises(ValueError):
        rb.plan(dict(cfg, pricing={"stores": {}, "sizes": {}, "discount_percent": 70}))


@pytest.fixture
def priced(setup):
    cfg, _, _ = setup
    cfg["pricing"] = dict(
        stores={"S123": "甲店", "S234": "乙店"}, sizes={"AA01": "O"}, discount_percent=0
    )
    for row in cfg["groups"]["a"]["skus"]:
        row[4] = None
    return cfg


@pytest.mark.parametrize("setup", ["tiktok-id"], indirect=True)
def test_quote_by_store_and_lock_version(priced, monkeypatch, tmp_path):
    cfg = priced
    calls = []

    def post(request):
        calls.append(request)
        start = len(calls) * 10
        rows = [
            dict(
                item,
                price=(start + i) * 1000,
                quantity=i + 1,
                currency="IDR",
                activity_idr=5000,
            )
            for i, item in enumerate(request["items"])
        ]
        return dict(request, ready=True, items=rows, version="a" * 64)

    monkeypatch.setattr(pricing_api, "_post", post)
    job = rb.prepare(cfg, tmp_path / "priced")
    expected = dict(
        platform="tiktok_id",
        sizes={"AA01": "O"},
        discount_percent=0,
        items=[dict(sku="AA01"), dict(sku="AA01*2")],
    )
    assert calls == [
        dict(expected, store="甲店"),
        dict(expected, store="乙店", version="a" * 64),
    ]
    assert job["pricing_version"] == "a" * 64
    rows = job["sheets"]["SKU"]["rows"]
    assert [r[5:7] for r in rows] == [[n * 1000, 200] for n in (10, 11, 20, 21)]
    assert all(r[4] is None for r in cfg["groups"]["a"]["skus"])


@pytest.mark.parametrize("setup", ["tiktok-id"], indirect=True)
def test_unpriced_group_blocks_prepare(priced, monkeypatch, tmp_path):
    cfg = priced
    cfg["pricing"]["version"] = "b" * 64
    cfg["pricing"]["sizes"]["AA02"] = "O"
    group = cfg["groups"]["a"]
    group["codes"].append("AA02")
    code = "AA01*2+AA02*2"
    group["skus"][1][0] = code

    def quote(request):
        assert request["version"] == "b" * 64
        assert request["items"][1] == dict(sku=code, quantity=4)
        raise ValueError("quantity_unpriced")

    monkeypatch.setattr(pricing_api, "quote", quote)
    with pytest.raises(ValueError, match="quantity_unpriced"):
        rb.prepare(cfg, tmp_path / "priced")
    assert not (tmp_path / "priced").exists()


@pytest.mark.parametrize("setup", ["tiktok-id"], indirect=True)
def test_invalid_pricing_config(priced, monkeypatch):
    cfg = priced
    monkeypatch.setattr(pricing_api, "_post", lambda _: pytest.fail())
    for change in [dict(stores={}), dict(sizes={}), dict(token="not allowed")]:
        with pytest.raises(ValueError):
            rb.plan(dict(cfg, pricing={**cfg["pricing"], **change}))
    pricing = {k: v for k, v in cfg["pricing"].items() if k != "discount_percent"}
    with pytest.raises(ValueError):
        rb.plan(dict(cfg, pricing=pricing))
    cfg["groups"]["a"]["skus"][1][4] = 999
    with pytest.raises(ValueError):
        rb.plan(cfg)
