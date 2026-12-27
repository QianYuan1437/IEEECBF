# IEEE CBF Paper Tracker

> CBF (Control Barrier Function) papers from top IEEE journals and conferences (L-CSS, TAC, Automatica, TRO, CDC, ACC, etc.)

[ArxivCBF](https://github.com/QianYuan1437/ArxivCBF) 每日北京时间 06:17 计划统一采集论文并更新引用缓存。本仓库每日 15:43 计划读取其 [IEEE 快照](https://github.com/QianYuan1437/ArxivCBF/blob/main/docs/ieee_data.json)，发布 IEEE 站点。计划任务可能排队。手动运行本仓库的工作流仅同步快照。

静态页面保留 PTC 专题、高引与全部论文视图、刊会筛选、关键词搜索和排序。页面日期来自快照。上游超时、任一分组为空、格式错误、时间倒退或内容改变但已超过 72 小时时，同步失败并保留上次发布。若仅快照时间变化，则不更新本地时间戳，只有数据或模板实际改变才生成提交。

---

## Features

- **IEEE Venue Filtering**: Papers from IEEE Control Systems Letters, IEEE TAC, Automatica, IEEE TRO, CDC, ACC, ICRA, IROS, and more
- **Refined Keyword Search**: PTC (Prescribed-Time Control) as default, with optional sub-direction keywords
- **Real-time Search**: Custom keyword input with live API search via Semantic Scholar
- **Dual Mode**:
  1. **GitHub Actions**: Daily shared snapshot → papers_data.json + static HTML page
  2. **Local Backend**: Flask API + Vue 3 frontend for interactive real-time search

---

## Quick Start (Local)

```bash
python -m pip install -r backend/requirements.txt
python -B -m backend.app
```

Then open [http://localhost:5000](http://localhost:5000).

---

## Snapshot and tests

Use Python 3.11 from the repository root. The default command reads only the shared JSON. To preview a local snapshot without changing tracked files, provide both paths in the second command.

```bash
python -B fetch_papers.py
python -B fetch_papers.py --input ../ArxivCBF/docs/ieee_data.json --output-dir ../ieee-preview
python -B -m unittest discover -s tests
```

## Project Structure

```
IEEECBF/
├── .github/workflows/
│   └── update.yml          # GitHub Actions daily update
├── backend/
│   ├── app.py              # Flask API server
│   ├── snapshot.py         # Shared JSON reader and validator
│   ├── fetcher.py          # Semantic Scholar + ArXiv fetcher
│   └── requirements.txt
├── frontend/               # Vue 3 SPA
│   ├── index.html
│   ├── app.js
│   └── style.css
├── docs/                   # Generated static pages (GitHub Pages)
│   ├── index.html
│   └── .nojekyll
├── fetch_papers.py         # Static site renderer
├── papers_data.json        # Cached paper database
├── start.sh                # Local startup script
└── README.md
```

---

## API Endpoints (Local)

| Endpoint | Description |
|---|---|
| `GET /api/health` | Service health & cache status |
| `GET /api/search?keyword=&refined=&venue=&sort=` | Search local cache |
| `GET /api/search/realtime?keyword=&refined=` | Real-time Semantic Scholar search |
| `GET /api/keywords` | List refined CBF direction keywords |
| `GET /api/venues` | Venue distribution statistics |
| `GET /api/stats` | Summary statistics |
| `POST /api/refresh` | Sync the shared snapshot and preserve the last good cache on failure |

---

## Refined Direction Keywords

| Code | Label | Default |
|---|---|---|
| PTC | Prescribed-Time Control | Yes |
| FTC | Fixed-Time Control | No |
| FInTC | Finite-Time Control | No |
| Adaptive | Adaptive CBF | No |
| Robust | Robust CBF | No |
| Safety | Safety-Critical Control | No |
| HOCBF | High-Order CBF | No |
| ISSf | Input-to-State Safety | No |
| Learning | Learning-Based CBF | No |
| Stochastic | Stochastic CBF | No |
| Event | Event-Triggered CBF | No |
| Distributed | Distributed CBF | No |
| MPC | MPC + CBF | No |
| CLF | CLF-CBF QP | No |

---

## License

MIT
