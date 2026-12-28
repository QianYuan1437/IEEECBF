# CBF Library · IEEE & arXiv

[打开论文库](https://qianyuan1437.github.io/IEEECBF/) · [自动更新记录](https://github.com/QianYuan1437/IEEECBF/actions/workflows/update.yml) · [合并数据](papers_data.json)

本仓库独立采集控制障碍函数（CBF）文献、维护引用缓存、生成 GitHub Pages 页面和提供本地 Flask 服务。部署只需此仓库，网页和本地服务共用 `frontend/` 与 `backend/catalog.py`。

## 阅读和检索

- 默认列表包括 PTC 专题、两个高引集合、近期刊会论文、arXiv 预印本及作者和刊会索引中的 CBF 论文。扩展阅读单独列出，只收录未进入主列表的相关文献。在作者或刊会内还可以单独查看该组的扩展阅读。
- 按 `/` 定位搜索框，用空格组合关键词，可查标题、作者、摘要、刊会、DOI、学科或论文编号。筛选、排序和页码保存在网址中。收藏留在本机浏览器，清除站点存储会删除收藏。
- IEEE 高引集合以至少 30 次引用筛选，百引集合以至少 100 次筛选。两组检索条件不同，可以重叠。PTC 为预设时间控制专题。IEEE 专题检索也收录目标刊会以外的相关论文，勾选「仅目标刊会」可按发表元数据匹配 [目标列表](backend/fetcher.py)，包括 TAC、L-CSS、TRO、Automatica、CDC、ACC 等。
- 作者组按作者名匹配，刊会组从预印本备注和期刊字段推断，有同名及误分可能。学科来自 arXiv，主题和研究方向基于关键词。刊会分组不能作为正式录用证明。
- 论文按 OpenAlex、Semantic Scholar、去版本号的 arXiv 编号和 DOI 关联。仅一方缺 DOI 时，要求规范化的长标题相同、每位作者的姓和名字首字母按顺序吻合、年份相差至多一年、仅有一对候选且 arXiv 编号无冲突，才合并。保留来源、版本、原文与可用的预印本 PDF 链接。

## 论文采集和引用

| 来源 | 工作范围 | 服务不可用时 |
| --- | --- | --- |
| arXiv | 获取最新预印本、学科和刊会线索 | 沿用已有分组 |
| [Semantic Scholar](https://webflow.semanticscholar.org/product/api) | 配置密钥时补充 PTC 和高引查询、作者补查、引用核验 | 保留已有计数，限流持续时停止该来源的本轮请求 |
| [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/) | 检索近 60 天新登记的 DOI，筛选标题含 Control Barrier Function(s) 的 IEEE 相关或目标刊会论文及其引用数 | 保留上次成功的列表 |
| [OpenAlex](https://help.openalex.org/api/authentication/) | 每日检索 PTC 与高引论文，复用检索返回的引用数，按 DOI 或 arXiv 编号批量核验其余论文 | 保留已有记录，下一轮继续补查 |

「近期刊会论文」从每次检索相关性靠前的 180 条中筛选一年内已发表的记录，合并历史结果，按日期最多保留 300 条。出版日期可能仅精确到年或月。检索受来源覆盖、响应和元数据质量影响。

**OpenAlex 专题**  每天用[标题与摘要检索](https://help.openalex.org/api/searching/)，排除撤稿记录。PTC 查询同时要求 Control Barrier Function 和 prescribed time 或 predefined time，最多两页。高引查询从 30 次引用起，按被引量降序，最多六页，每页 100 条。用原文词序复核术语和控制工程语境，降低词干匹配误收生物学论文的风险。新增 30 引组论文须匹配目标刊会或 IEEE 相关 DOI 前缀。百引组不限刊会。检索不完整时保留对应分组的旧记录。

**引用口径**  每天更新一次。排序和高引筛选优先采用 OpenAlex，缺失时参考 Semantic Scholar 或 Crossref。每个计数独立保留，展开「引用来源与核验时间」可比较各库数据。接口中的 `total_citations` 沿用旧版 Semantic Scholar 口径，`openalex_citations` 单列 OpenAlex 合计，`citation_coverage` 按显示来源统计篇数。明确返回的零有效，未核验不等于零。核验日期按 UTC 记录，失败不重置日期。

**请求控制**  同一来源请求间隔至少 1.1 秒。Semantic Scholar 搜索和引用批查共享最多 32 次 HTTP 请求，搜索阶段到 20 次后不再启动新检索。每天轮换补查最多 5 个作者组，30 个组保留各自的种子论文和缓存。遇到 HTTP 429 时遵循 Retry-After，同轮间歇性限流时最短等待时间依次增至 6、12、24 秒，单次请求最多重试一次。连续限流或等待要求超过 45 秒时暂停该来源。OpenAlex 每轮最多 32 次 HTTP 请求（含重试），每批最多 45 个 DOI，优先补主列表缺失项。按[公开价格](https://help.openalex.org/access/example-costs/)估算，每次搜索 0.001 美元、筛选 0.0001 美元。运行摘要按请求尝试次数估算，实际用量以账户记录为准。Actions 运行摘要记录各服务的请求数、限流次数、回退分组和主列表、扩展阅读的引用覆盖情况。覆盖率包含仍在使用的历史核验值。

**可选密钥**  定时任务未配置 Semantic Scholar 密钥时跳过该服务的所有请求，保留已有专题和作者缓存。OpenAlex 未配置密钥时使用公开接口。可在仓库 Settings → Secrets and variables → Actions 新增 `S2_API_KEY` 和 `OPENALEX_API_KEY`，两者可单独配置。本地运行读取同名环境变量。工作流只在采集步骤读取仓库 Secrets。Semantic Scholar 使用 `x-api-key` 请求头，OpenAlex 使用 `Authorization: Bearer` 请求头，仅允许 HTTPS 官方域名且不跟随重定向。运行摘要显示携带密钥的请求次数、HTTP 200、401/403 和 429 次数，不输出密钥。

## 更新流程

[工作流](.github/workflows/update.yml) 每天北京时间 06:17 计划执行，GitHub 可能延迟启动。可在 Actions 里手动运行，勾选 `render_only` 只运行测试并用现有数据生成页面。手动采集时勾选 `recheck_all` 可提前复查缓存期内的引用，仍遵守各服务的请求上限和退避规则。仅成功返回的计数会更新核验日期。只生成页面时该选项无效。代码推送不会主动查询论文服务。

1. `backend.daily` 复用 arXiv Atom 响应和 OpenAlex 专题检索结果。来源失败时使用上次有效分组，PTC 与高引查询部分成功时合并旧记录。arXiv、三个专题和 Crossref 全部无可用检索结果时终止发布。页面时间表示合并数据上次变化的采集时间。
2. `backend/citation_cache.py` 在配置 Semantic Scholar 时将其核验计数写入 `citations.json`。优先采用搜索返回的有效计数，缺失或跨日的记录批量补查，遇到限流保留已有值。未确认的零值显示为「引用待核」。核验超过 60 天的记录从缓存清理。
3. `papers_data.json` 保留原有 `latest`、`high_cited`、`arxiv` 字段，OpenAlex 新记录存于 `openalex`，由 `backend/catalog.py` 合并进专题和高引视图，分组总数以 `/api/catalog` 为准。另存 `published`、`supplementalCitations`、`high_citation`、`authors`、`conferences` 及回退信息 `fallback`。作者和刊会条目依次记录组名、主列表和扩展阅读。
4. `fetch_papers.py` 校验输入并将去重结果、样式和脚本嵌入 `docs/index.html`，可离线打开。仅提交有变化的文件，GitHub Pages 发布自 main 的 /docs 目录。

## 本地使用

在仓库根目录用 Python 3.11 安装依赖，执行测试并启动服务。

```sh
python -m pip install -r backend/requirements.txt
python -B -m unittest discover -b -s tests
python -B -m backend.app
```

访问 [localhost:5000](http://localhost:5000)。本地服务提供在线搜索和从本仓库 main 同步已发布快照的功能。同步失败时保留本地缓存。修改模板后执行 `python -B fetch_papers.py` 重建页面。要实地采集，依次运行 `python -B -m backend.daily` 和 `python -B fetch_papers.py`，会更新本地数据文件。

| 本地接口 | 用途 |
| --- | --- |
| GET /api/catalog | 去重后的论文、索引、方向、统计和回退信息 |
| GET /api/search | 支持 keyword、source、group、related=1、refined、venue、topic、subject、year、target=1、sort、limit 和 offset |
| GET /api/search/realtime | 用 keyword 和 refined 查询 Semantic Scholar |
| GET /api/paper/编号 | 按论文 ID 或别名读取详情 |
| GET /api/health、/api/stats、/api/venues、/api/keywords | 健康状态、主列表统计、刊会与方向 |
| POST /api/refresh | 从本仓库同步已发布数据，不触发采集 |

`source` 可选 all、latest、high_cited、arxiv、openalex、published、high_citation、authors、conferences、related。作者或刊会索引可用 `group` 指定组名。排序支持 date 和 citations，每页最多 200 条。

[MIT License](LICENSE)
