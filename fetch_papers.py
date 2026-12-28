"""Render the validated IEEE + arXiv library without any external assets."""
import argparse
import json
from pathlib import Path

from backend.catalog import build
from backend.snapshot import read_snapshot, save_snapshot, write_if_changed

ROOT = Path(__file__).resolve().parent


def render(data):
    return render_catalog(build(data))


def render_catalog(catalog):
    frontend = ROOT / "frontend"

    def source(name):
        return (frontend / name).read_text(encoding="utf-8")

    # An abstract may contain HTML or even a literal closing script tag.
    payload = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = source("index.html").replace('<link rel="stylesheet" href="style.css">',
                                        f'<style>{source("style.css")}</style>')
    html = html.replace('<script src="app.js" defer></script>', f'<script>{source("app.js")}</script>')
    return html.replace('type="application/json"></script>', f'type="application/json">{payload}</script>')


def publish(output_dir, source=None):
    cache = Path(output_dir) / "papers_data.json"
    docs = Path(output_dir) / "docs"
    data = read_snapshot(cache, source)
    catalog = build(data)
    html = render_catalog(catalog)
    save_snapshot(cache, data)
    write_if_changed(docs / ".nojekyll", "")
    write_if_changed(docs / "index.html", html)
    print("IEEE + arXiv", data["updated"], dict(catalog["counts"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "papers_data.json",
                        help="Local collection from backend.daily")
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    publish(args.output_dir, args.input)
