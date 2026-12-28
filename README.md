# CBF Library · IEEE & arXiv

[打开论文库](https://qianyuan1437.github.io/IEEECBF/) · [自动更新记录](https://github.com/QianYuan1437/IEEECBF/actions/workflows/update.yml) · [合并数据](papers_data.json)

本仓库独立采集控制障碍函数（CBF）文献、维护引用缓存、生成 GitHub Pages 页面和提供本地 Flask 服务。部署只需此仓库，网页和本地服务共用 `frontend/` 与 `backend/catalog.py`。

## 阅读和检索

- 默认列表包括 PTC 专题、两个高引集合、arXiv 预印本及作者和刊会索引中的 CBF 论文。扩展阅读单独列出，只收录未进入主列表的相关文献。在作者或刊会内还可以单独查看该组的扩展阅读。
- 按 `/` 定位搜索框，用空格组合关键词，可查标题、作者、摘要、刊会、DOI、学科或论文编号。筛选、排序和页码保存在网址中。收藏留在本机浏览器，清除站点存储会删除收藏。
- IEEE 高引集合以至少 30 次引用筛选，百引集合以至少 100 次筛选。两组检索条件不同，可以重叠。PTC 为预设时间控制专题。IEEE 专题检索也收录目标刊会以外的相关论文，勾选「仅目标刊会」可按发表元数据匹配 [目标列表](backend/fetcher.py)，包括 TAC、L-CSS、TRO、Automatica、CDC、ACC 等。
- 作者组按作者名匹配，刊会组从预印本备注和期刊字段推断，有同名及误分可能。学科来自 arXiv，主题和研究方向基于关键词。刊会分组不能作为正式录用证明。
- 论文按 Semantic Scholar ID、去版本号的 arXiv 编号和 DOI 关联，每篇在主列表和统计中只计一次。保留来源、版本、原文与可用的预印本 PDF 链接。

## 更新流程

[工作流](.github/workflows/update.yml) 每天北京时间 06:17 计划执行，GitHub 可能延迟启动。可在 Actions 里手动运行，勾选 `render_only` 只运行测试并用现有数据生成页面。代码推送不会主动查询论文服务。

1. `backend.daily` 复用 arXiv Atom 响应和 Semantic Scholar 检索结果。来源失败时使用上次有效分组，PTC 与高引查询部分成功时合并旧记录。所有主要来源都失败时终止发布。页面时间表示合并数据上次变化的采集时间。
2. `backend/citation_cache.py` 将核验计数写入 `citations.json`。优先采用搜索返回的有效计数，缺失或满 7 天的记录批量补查，遇到限流保留已有值。未确认的零值显示为「引用待核」。核验超过 60 天的记录从缓存清理。
3. `papers_data.json` 保留原有 `latest`、`high_cited`、`arxiv` 字段，新增 `high_citation`、`authors`、`conferences` 及回退信息 `fallback`。作者和刊会条目依次记录组名、主列表和扩展阅读。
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

`source` 可选 all、latest、high_cited、arxiv、high_citation、authors、conferences、related。作者或刊会索引可用 `group` 指定组名。排序支持 date 和 citations，每页最多 200 条。

[MIT License](LICENSE)
