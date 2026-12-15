# 精制素材分配与上架表

Codex 使用 `jingzhi-listing`，Windows WorkBuddy 使用 `jingzhi-listing-workbuddy`。两者共用同一份素材分配脚本、拼多多及 TikTok 印尼本土制表规则。

根据 PSD 的实际替换位计算链接数量、复制分配已有图片，并制作精制拼多多上架表。支持单款及 2、4、6、8 款组合，也支持只修改已有表的指定字段。生成的素材和工作簿供精制工具后续使用；技能本身不发布商品。

支持多头图联合去重、同店跨日期标题台账、可配置SKU名称和最新工作簿版本指针。本次补充关键词组标题及重复描述词检查、尺寸图内容核验与授权例外、低重复度数量建议、改动后的重新核验流程。另附独立的[精制PSD模板检查与维护](skills/jingzhi-psd-maintenance/SKILL.md)和[纹身与皮肤真实融合](skills/tattoo-skin-blend/SKILL.md)技能。

店铺名用于识别目标，UID会因重新授权变化。每批读取用户指定的最新店铺表或采用其本批明确的新UID，不把旧UID固化为默认值；已明确的信息不重复问。详见[店铺身份与UID核对](references/store-identity.md)。真实店铺清单由团队在业务目录维护，不随技能发布。

## 1.4.0 自动配置印尼报价凭据

### 新电脑安装并验证报价

在能访问公司 NAS 的 Windows 电脑上，使用 Python 3.11 以上版本。把下面一段发给 AI 即可。

```text
请将 https://github.com/cunmeiye-lgtm/shangjiabiao.git 的 main 分支克隆到新的本地临时目录，在仓库根目录运行 python -I -B -X utf8 scripts/install_codex.py。检查退出码和每个技能的“报价凭据验证通过”提示。不要显示令牌，不要覆盖已有的本地改动。
```

安装器优先使用 `CODEX_HOME`，默认安装到 `%USERPROFILE%\.codex\skills`。新安装后自动检查报价。相同版本可重复验证，已有不同文件会停止，更新前先核对差异并备份。退出码 2 表示文件已安装但报价未就绪，恢复权限或网络后可重试。单独复制或使用标准安装器时，在每个技能根目录执行 `python -I -B -X utf8 scripts/pricing_api.py --setup`。跳过该步骤时首次报价也会自动配置。

三个入口共用本机当前 Windows 用户的凭据。安装时会核对 NAS 提供的证书指纹，并用测试 SKU 做一次带身份验证的只读报价。不需要手动粘贴令牌。缓存令牌返回 401 时自动重新同步一次。显式配置的环境变量和服务主机文件不会被覆盖。

管理员应限制凭据目录的写权限，并在 NAS 上启用 SMB 加密。更换服务器证书时同步更新 NAS 公开证书和各报价脚本的指纹。撤销 NAS 权限不能使原缓存立即失效，撤销已分发的访问权限须同步轮换服务端和 NAS 的令牌。不要将凭据写入仓库或对话。

WorkBuddy 安装及更新后自动验证报价。失败时单独提示印尼报价未就绪，保留已安装的拼多多功能。预检和回滚不会获取报价凭据。

## 1.3.0 TikTok 本批自定义原价

可按指定 SKU、发货张数或每张增量填写临时原价。其余档位继续自动报价。指定价未达目标时先展示投前利润，等待用户决定。

## 1.2.0 印尼 TikTok 接口报价

提供每款尺寸编码和本批活动优惠比例，按[印尼 TikTok 规则](references/tiktok-indonesia.md)调用局域网服务。成品图模式自动把报价填入 SKU 行。拼多多继续使用原价格表。

## 1.1.0 新增成品图只上架

拼多多和 TikTok 印尼本土支持[模式 1 的目录与制表](references/ready-images.md)。可以复用已有成品或按用户确认的顺序整理散图，多家店共用一套图。按平台生成关联行、核对草稿值、图位与文件哈希，不启动上传。原有 PSD 套图流程保留。

示例指令：“用指定的草本款成品图，按印尼本土模式 1 给本批 UID 各做一条，草稿 1，先核对 5 张主图和 SKU 图 2 的尺寸图，价格库存按本批表。”

## 在 Windows WorkBuddy 中安装

独立版需要 Windows、WorkBuddy 和 **Python 3.11 及以上版本**。无需安装 Codex、Node.js 或 Microsoft Office。安装器检查 WorkBuddy 自带的 Python 和系统 Python，优先复用依赖齐全的解释器。缺库时用 pip 下载 lxml、Pillow、openpyxl、et-xmlfile 的固定版本二进制包，存放在技能的 `vendor` 目录，不修改全局 Python。若没有合适的解释器，请先准备带 pip 的 Python。首次补包需要能访问配置的 Python 软件源。

把下面这段发给能访问本机文件和终端的 WorkBuddy。

```text
请从 https://github.com/cunmeiye-lgtm/shangjiabiao 的 main 分支下载最新完整仓库到新的本地临时目录。有 Git 就浅克隆，没有 Git 就下载并解压 main 分支 ZIP。在完整仓库根目录运行 .\install-workbuddy.cmd --update，允许安装器将缺少的依赖装到技能私有目录。检查退出码，按已安装的 SKILL.md 运行 doctor，确认 engine 为 workbuddy-native，确认 jingzhi-listing-workbuddy 与 jingzhi-updater 版本一致，含模式 1。遇到来源不明或本地修改停止并报告。仅安装和自检，不套图、不发布。
```

也可手动下载 [main 分支 ZIP](https://github.com/cunmeiye-lgtm/shangjiabiao/archive/refs/heads/main.zip) 并完整解压。运行根目录的 `install-workbuddy.cmd` 安装，或用 `install-workbuddy.cmd --check` 在临时目录预检。预检也可能下载缺少的依赖。安装位置为 `%USERPROFILE%\.workbuddy\skills\jingzhi-listing-workbuddy`。完成后在 WorkBuddy「技能 → 已安装」确认启用，并新开对话。安装器不会修改其他技能、店铺表或素材。安装不需要挂载网络盘，实际操作时仍须能访问指定来源和输出位置。

独立版使用原生 XLSX 结构写入和 openpyxl 只读核验。它核对工作表顺序、请求值、格式、未改动的文件部件及已缓存错误，输出 `preview.json` 单元格样本及 `verification.json` 核验回执。它不渲染版式或重算公式。仅另存新工作簿。为独立版使用单独的版本台账，保留旧版回执，历史表可用于标题查重。

首次安装或旧版迁移用 `install-workbuddy.cmd --update`，一次安装制表和更新两个技能。无参数安装仍保护同名目录。更新器仅管理上述两项，使用固定 GitHub 仓库 main 分支，发布新版本时递增 VERSION。更新前自检并备份至 `%USERPROFILE%\.workbuddy\jingzhi-backups`，保留非冲突的个人新增文件，检测到受管文件被手改或无法识别旧版时停止。不要强行覆盖。旧版没有更新器时先执行一次上述安装指令。

新开对话说 **更新skills**。未命中时说“使用 jingzhi-updater 更新精制技能”。另支持“检查skills版本”“修复精制上架技能”“恢复上一个版本”。回滚使用本地完整备份，也可在该版本的完整仓库运行 `install-workbuddy.cmd --rollback`。只更新技能文件，不改变店铺、图片或表格。新版本生效前请新开对话。

## 在 Codex 中安装

在 Codex 对话中直接粘贴以下指令：

```text
$skill-installer
请从 https://github.com/cunmeiye-lgtm/shangjiabiao 的 main 分支根目录安装技能。
仓库内路径是 .，安装名称为 jingzhi-listing。安装后在已安装的技能目录运行 python -I -B -X utf8 scripts/pricing_api.py --setup 并核验成功提示，不要输出令牌。
```

仓库名称是 `shangjiabiao`，技能名称是 `jingzhi-listing`，不要把仓库名当成调用名。标准安装器对应参数为 `--repo cunmeiye-lgtm/shangjiabiao --ref main --path . --name jingzhi-listing`。安装后在下一轮对话使用 `$jingzhi-listing`；若界面尚未刷新，可重新打开对话。私有仓库需要当前用户已有访问权限。

已安装时，标准安装器会拒绝覆盖。更新应先核对并备份现有技能，再合并本地自定义规则；不要删除整个 `.codex` 或直接覆盖未核对的修改。

当前验证环境为 Windows + Codex 桌面应用。先下载仓库 ZIP 并解压，将包含 `SKILL.md` 的整个文件夹命名为 `jingzhi-listing`，放到：

```text
%USERPROFILE%\.codex\skills\jingzhi-listing
```

若已自定义 `CODEX_HOME`，则放到该目录的 `skills\jingzhi-listing`。最终必须直接存在 `jingzhi-listing\SKILL.md`，不要多套一层仓库文件夹。安装后在下一轮对话用 `$jingzhi-listing` 调用；未显示时重新打开对话。

更新时先备份现有技能目录，核对差异并保留本地自定义规则；不把业务配置或素材保存在安装目录。仅更新这个技能，不覆盖整个 `.codex` 目录。

需要模板检查/修复功能时，将仓库内`skills/jingzhi-psd-maintenance`单独复制到`%USERPROFILE%\.codex\skills\jingzhi-psd-maintenance`，可用`$jingzhi-psd-maintenance`调用。该技能自含检查及授权修复方法，不附带通用PSD二进制修补器；只做素材和表格时不需要启动修复流程。

需要AI纹身融合时，将`skills/tattoo-skin-blend`单独复制到`%USERPROFILE%\.codex\skills\tattoo-skin-blend`（自定义`CODEX_HOME`时放其`skills`下），使用`$tattoo-skin-blend`并提供输入目录、成品目录及命名要求。它依赖Codex可用的内置AI图片编辑与本地图片查看能力，不是独立生图程序；逐张融合已有黑色或彩色纹身，保留图案与画面，成品平铺保存，不用代码合成图片。默认正常显色，只有本批明确要求时才制作刚揭下的近透明状态。AI编辑不保证非目标区域逐像素不变；工具拦截或效果不合格时明确报告缺失项，不用原图补数。

## 新增任务：TikTok印尼本土

原拼多多流程保持不变。新增[印尼本土表格分支](references/tiktok-indonesia.md)，支持单款多张、八款组合及从国内表抽取一条转制。使用用户最新验证的本土基底，按字段名匹配，不沿用国内表列号、中文标题限制或折扣列；市场、店铺、价格和物流按本批确认。

```text
$jingzhi-listing
从我提供的国内上架表抽取第1条组合，按已验证的TikTok印尼本土基底制作一条测试表。
使用本批确认的印尼本土店铺，保存草稿箱1，库存和含包装重量按本批确认值。
各款1张的固定编码直接相加，不写*1；同款多张使用*数量。
SKU名称用印尼语、不带编码、不超过30字符，核对实际发货组合与图片。
只准备素材和表格，不执行上传；国内原表不改。
```

测试草稿1，正式准备表0；配置正式值并不执行发布。真实成功表和店铺数据留在业务目录，不随仓库发布。价格、库存和15克等已测试实例均不是未来批次默认值。

## Codex 版运行条件

- Codex 能访问本机文件及业务共享盘；上架表中的素材、PSD、成品路径使用当前账号可访问的 UNC 路径。
- 制表需当前可用的 `spreadsheets:Spreadsheets` 技能、`load_workspace_dependencies` 工具及其提供的 Artifact Tool、Node 和 Python 依赖。技能不是独立运行的软件，也不附带这些运行时。
- Python 脚本使用 Pillow、openpyxl（只读）和 lxml。优先使用 Codex 提供的依赖，不向同事电脑静默安装软件或修改运行时。
- 新 PSD 的结构和分页须有实际检查证据；需要原生导出验证时还需可用的 Photoshop 环境。已有档案仅在文件版本匹配时复用。

若同事的 Codex 没有上述表格能力，可以先计算和分配素材；完整制表需先补齐受支持的运行环境，不能把未验证的输出当作完成品。WorkBuddy 请使用上面的独立版安装流程。

## 怎么使用

在 Codex 对话中输入，例如：

```text
$jingzhi-listing
请先检查我提供的模板档案和素材，计算可做多少条链接。
素材目录：填写实际目录
模板目录或档案：填写实际路径
```

整批制作时再提供：

- 商品编码及款式顺序、固定单张款、尺寸档、SKU 名称和图片位置的特殊要求。
- 店铺名称及本批最新店铺表，或本批明确的最新UID；价格表及工作表名称、保存草稿值。
- 精制上架表基底、素材批次目录、成品目录和上架表输出路径。
- 要做的链接数量，或明确要求按可行容量制作；已有信息无需重复提供。

下面是可替换路径和设置后直接输入的案例。目录、店铺数、价格和数量都是示例，不是技能默认值。

**只计算，不复制或制表：**

```text
$jingzhi-listing
素材在 O:\素材\商品批次，模板在 Q:\模板\商品模板，只用第3、4套。
先核对产品、效果和尺寸图，计算实际可做链接数，并给低重复度建议。
这一轮只计算，不复制素材、不制作表格。
```

**已确认方案后执行：**

```text
$jingzhi-listing
按已核验方案做4条/店，第3、4套各2条。
使用本批已确认的25店名单和UID，价格表 O:\尺寸-资料-上架.xlsx 的1.5倍工作表O档。
草稿0、SKU折扣95、SPU统一折扣留空、保质期365天。
素材分配到 O:\素材\分配结果，上架表放 O:\上架表格，只做一份总表。
标题用关键词组，不写尺寸、数量或服装穿搭词；SKU名称不带编码、不超过30字符。
只准备素材和表格，不实际套图或发布。
```

**只改已有表的一个字段：**

```text
$jingzhi-listing
把 O:\上架表格\待修改.xlsx 的SKU页“折扣”列全部改成95。
其他字段、图位和软件回写状态不变；另存新版并核对差异。
```

“1.5倍”表示读取价格表同名工作表，不是把旧售价乘以 1.5。保存草稿、上架模式和上架状态是不同字段。

同一链接的随机效果位不重复，同一模板的头图不重复；其他位置跨链接可复用。固定产品、尺寸和显色对比图可复用。多模板按轮循环排列，图片名称来自实际 PSD 替换组名。

头图含多个效果位时，全部位联合占用唯一图片。共用一个池的多头模板按“不同图片数÷头图位数”取整；这与每条链接的全部效果图数不同。单头多款池继续做完整匹配，多池多头暂不支持。跨模板排列有界搜索失败会停止，不冒称已算出全局最大。

标题26～30个汉字、总字符不超过30；新链接需与指定同店历史及台账查重。参考同行标题会重新写作，按实际商品筛词。连续改表先解析本批最新版本，按所用版本完成回读核验后显式登记；旧表和核验报告均保留。详情见[标题台账与表格版本](references/history-and-versions.md)。业务台账只记录准备过的表格，不代表商品已发布。

SKU营销名由`sku_names`明确配置，例如`【试贴体验】1张`；改名不改变固定编码、数量、价格、库存和图位，不把示例词当成所有商品默认。 SKU名称不得含商品编码或短码，总长度不超过30个字符（含空格和标点）；相近图案用真实特征或前后款式区分，不能追加款号。

交付包括上架表、素材分配清单和核验记录。“素材准备完成”不代表已经套图或已经发布商品。

## 团队数据与仓库

仓库根目录继续是可直接安装的`jingzhi-listing`，含本文件、`SKILL.md`、`agents/`、`references/`、`scripts/` 和 `tests/`；`skills/`内附可独立安装的PSD维护和AI纹身融合技能。建议使用私有仓库，由负责人管理成员访问。

PSD、产品图、效果图、价格表、上架表基底、真实模板档案和批次配置由团队在业务共享盘维护，均不包含在技能包中。历史 D06 和四款案例仅用于回归验证；它们的店铺、数量和价格不是新批次默认设置。

不要把整个业务项目上传。`.gitignore` 用于防止常见素材、表格和临时文件误入仓库，但上传前仍应核对文件列表，避免提交个人路径、账号资料及真实批次清单。

## 维护与测试

业务规则入口为 [SKILL.md](SKILL.md)，脚本接口及模板档案格式在 `references/`。在仓库根目录使用带上述依赖的 Python 运行：

```text
python -m pytest tests -q
```

完整开发测试需已有`pytest`，覆盖率统计另需`pytest-cov`；不要为运行测试向业务运行时静默安装包。`unittest discover`仍能运行旧用例及业务/状态测试，但不收集函数式多头测试，不能用它代替全套回归。Codex 版真实 Artifact 集成测试的准备方式见[验证说明](references/verification.md)。未配置集成环境时对应测试会跳过；不能据此宣称制表引擎已通过验证。首次在同事电脑使用时，先用少量真实素材在隔离目录完成一轮分配、制表和精制预览核验。
