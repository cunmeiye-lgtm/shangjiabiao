# 只上架，不套图（模式 1）

拼多多和 TikTok 印尼本土的成品图任务先走本入口。只准备文件，不启动精制、Photoshop 或发布。

## 输入和成品结构

先确认平台、现行 UID、已验证的同类目基底、发货款号和顺序、实际主图/详情/SKU/白底图、销售规格、拼多多价格或 TikTok 尺寸与活动优惠、库存、草稿目标。只分析时只读。成品可沿用模式 3 导出的目录，也可从散图复制成一套，供多店共用。同一套图在 groups 中只登记一次。不同款出现相同头图先排查串图。不要把别款、草稿、备用图或历史成品混入本批。

| 相对于 SPU 的“图片路径” | 示例 |
|---|---|
| 品牌/型号/主图/images | 主图_01.jpg、主图_02.jpg |
| 品牌/型号/详情/images | 详情_01.png、详情_02.png |
| 品牌/型号/sku/images | sku_01.jpg、sku_02.jpg |
| 品牌/型号/白底 | 白底.png，直接放在此层 |

“图片路径”填打开后能看到品牌文件夹的那一层，如 `//server/share/batch/item`。后面由精制拼接品牌和型号。注意 `sku` 小写，白底不建 images。文件名从 01 连续编号。仅用实际解码为 JPEG/PNG 的文件。散图按顺序复制原始字节，.jpeg 规范为 .jpg。遇到异名旧图、同名异内容、缺图或 GIF，停下报告。禁止改后缀冒充转换。检查像素重复，目视确认款式、语言、主体、尺寸标注和图位，哈希不能证明发货内容正确。

新建模式 1 的原图、PSD、镜头路径留空。图片路径为可访问的共享 UNC。SKU 来源于表格填 1，上架状态填 0，保存草稿箱独立确认。使用时提醒操作者在百宝箱勾“不换镜头”，核实不是“边套边上架”。本入口每条只填一个型号，如需多个型号先核实精制只取首个型号的 SKU 图这一限制。只修改旧文件则按[表格保真](workbook-io.md)定点操作。

### TikTok 印尼本土主图预检

模式 1 的普通主图按本流程的 1:1 方图标准检查，不限定为 1000×1000。草稿和正式表、复用目录和散图整理都要先运行 `ready_book plan`。发现非方图时，按组向用户列出全部关联链接序号、主图文件名、实际宽高和来源路径，停止制表。不得自行裁图、拉伸、删图或跳过检查。更换后重新运行预检。

`prepare` 在报价、复制和生成任务前执行同一检查。`verify` 复核当前成品主图，旧任务也要通过。此规则不限制详情图、SKU 图、白底图或拼多多。

## 配置示例

使用 UTF-8 JSON，下面仅示范字段。按[店铺核对](store-identity.md)替换示例 UID。每条链接单独提供标题。基底必须有已核验的 SPU、SKU 第 2 行以及本批适用的辅助页，保留其类目关联和适用设置。先核对基底的品牌、属性、运费、发货、保质期、渠道和物流，遇到不符先更换或按用户确认另存适用基底。

```json
{
  "platform": "pdd",
  "source": "C:/batch/approved.xlsx",
  "output": "C:/batch/new.xlsx",
  "draft": 0,
  "groups": {
    "flower": {
      "images": {"root": "//server/share/batch/flower", "brand": "无", "model": "无"},
      "codes": ["DEMO01"],
      "skus": [
        ["DEMO01", null, "花叶 1张", null, 4.77, 3.77, 100, 95, 1],
        ["DEMO01*2", null, "花叶 2张", null, 5.56, 4.56, 100, 95, 1]
      ]
    }
  },
  "links": [{"uid": "S123456", "group": "flower", "title": "彩色纹身贴粉色花朵绿叶水彩晕染飘落花瓣锁骨贴纸清新温柔风"}]
}
```

- 复用时 images 只含 root、brand、model。整理散图时额外传 main、detail、sku 三个绝对文件路径数组和 white 单个绝对文件路径。root 选独立新目录，来源不能放在该目录内。所列主图、详情全部选用，保留一份白底图。图片不足先说明，不能复制同一主图凑数。
- skus 为各平台原表 SKU 行去掉首列链接序号。名称最多 30 字符且不带编码。codes 按实际图案顺序填写，支持已定义的单款及 2、4、6、8 款组合。可在组内用 single_code 指定确认的固定单款，省略按首款，单张不写 *1。SKU 图位从 1 起，必须与实际发货一致。每组至少两个规格。不同定价的店铺分任务复用成品。
- 拼多多使用 18558 国内基底，品牌/型号为 无/无，所属平台随 UID。SKU 依次填固定编码、空、名称、空、单买价、售价、库存、折扣、图位。统一折扣留空。按[业务规则](business-rules.md)审标题。原厂批注提示拼多多草稿未实现，即使填 1 也不能据此保证不发布。
- TikTok 设 platform 为 `tiktok-id`，按[印尼本土规则](tiktok-indonesia.md)核对 824592 类目、印尼语标题描述和 IDR。测试 draft 1、正式 0。使用 No Brand，草本 kind 为 herbal、型号 Varian Herbal，普通彩色 kind 为 color、型号 Warna Biasa。SKU 依次填固定编码、空、空、印尼语名称、IDR 整数、库存、图位。双款各两张按 `DEMO01*2+DEMO02*2` 核对。本批确认的重量为克。新制表在顶层加入 `pricing`，如 `{"stores":{"S123456":"演示店"},"sizes":{"DEMO02":"O"},"discount_percent":70}`，可选 `version` 锁定已核对版本。店铺名按最新 UID 映射，尺寸和优惠由用户指定。若用户指定价格，按[本批自定义原价](tiktok-indonesia.md#本批自定义原价)设置 `pricing.manual` 或 `pricing.manual_by_uid`。无论是否自定义，价格位填 `null`，`ready_book` 直接取得每店原价，核对报告 `pricing_version`。未含 `pricing` 的旧任务可按原价回放。拼多多不传此字段。以下示例替换上面整组并同步更换标题、平台和基底，图 2 需确为本款尺寸图。

```json
{
  "images": {"root": "//server/share/batch/herbal", "brand": "No Brand", "model": "Varian Herbal"},
  "kind": "herbal",
  "description": "Stiker tato temporer herbal motif bunga. Pilih satu atau dua lembar.",
  "weight": 15,
  "codes": ["DEMO02"],
  "skus": [
    ["DEMO02", null, null, "1 lembar", null, 200, 2],
    ["DEMO02*2", null, null, "2 lembar", null, 200, 2]
  ]
}
```

## 操作顺序

1. 另在顶层 history 填可查的历史工作簿绝对路径数组。按 UID 查重，未提供时报告仅做本批查重。只读检查执行第一行，正式准备才执行第二行。NEW_DIR 必须全新。顶层 local_only 仅限明确的单机隔离测试，可设 true 放宽 UNC 要求。

```text
python scripts/ready_book.py plan CONFIG.json
python scripts/ready_book.py prepare CONFIG.json NEW_DIR
```

2. 检查 NEW_DIR/manifest.json 的数量、来源、图位和警告。把 NEW_DIR/job.json 交给[现有制表引擎](workbook-io.md)，另存全新工作簿并完成引擎核验。失败时保留现场和原件，禁止跳过核验。
3. 再执行下行，核对图片哈希和输出表的全部 SPU、SKU 单元格，与引擎回执对照输出哈希。保存清单、回执和台账。报告平台、店数、链接、SKU 数、草稿、图位、共享路径及未核验事项。不要把制表成功说成上架成功。

```text
python scripts/ready_book.py verify NEW_DIR
```
