#!/usr/bin/env python3
"""将采集结果转换为网页可直接加载的 data.js，并下载离线图标。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "rankings.json"
OUTPUT_PATH = ROOT / "data.js"
ICON_DIR = ROOT / "assets" / "icons"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
BUILD_VERSION = os.environ.get("ASSET_VERSION", "").strip()


def detect_extension(content: bytes, content_type: str) -> str:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if content.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return ".webp"
    if content.startswith(b"GIF8"):
        return ".gif"
    if "png" in content_type:
        return ".png"
    if "jpeg" in content_type or "jpg" in content_type:
        return ".jpg"
    if "webp" in content_type:
        return ".webp"
    return ".img"


def download_icon(url: str) -> str | None:
    if not url:
        return None
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]

    for existing in ICON_DIR.glob(f"{key}.*"):
        return existing.relative_to(ROOT).as_posix()

    try:
        req = Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://rank.gravity-engine.com/"})
        with urlopen(req, timeout=30) as response:
            content = response.read()
            content_type = response.headers.get_content_type()
        ext = detect_extension(content, content_type)
        target = ICON_DIR / f"{key}{ext}"
        target.write_bytes(content)
        return target.relative_to(ROOT).as_posix()
    except Exception as exc:
        print(f"[图标下载失败] {url} -> {exc}")
        return None


def versioned_icon_path(local_icon: str) -> str:
    """Add a content hash so GitHub Pages never serves a stale icon URL."""
    path = ROOT / local_icon
    digest = hashlib.sha1(path.read_bytes()).hexdigest()[:10]
    version = f"{digest}-{BUILD_VERSION}" if BUILD_VERSION else digest
    return f"{local_icon}?v={version}"


def clean_item(item: dict) -> dict:
    return {
        "rank": item.get("rank"),
        "app_id": item.get("app_id"),
        "mini_app_id": item.get("mini_app_id"),
        "name": item.get("name"),
        "icon": item.get("icon"),
        "icon_remote": item.get("icon_remote") or item.get("icon"),
        "category": item.get("category"),
        "subcategory": item.get("subcategory"),
        "publisher": item.get("publisher"),
        "genre_rank": item.get("genre_rank"),
        "genre_name": item.get("genre_name"),
        "change_value": item.get("change_value"),
        "change_text": item.get("change_text"),
        "change_type": item.get("change_type"),
        "stat_datetime": item.get("stat_datetime"),
    }


def main() -> None:
    if not DATA_PATH.exists():
        raise SystemExit(f"找不到数据文件: {DATA_PATH}")

    raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    snapshots = sorted(raw.get("snapshots", []), key=lambda s: s["meta"]["date"])
    if not snapshots:
        raise SystemExit("rankings.json 中没有 snapshots")

    icon_cache: dict[str, str | None] = {}
    clean_snapshots = []

    for snapshot in snapshots:
        lists = []
        for group in snapshot.get("lists", []):
            items = []
            for item in group.get("items", []):
                icon_url = item.get("icon")
                if icon_url not in icon_cache:
                    icon_cache[icon_url] = download_icon(icon_url) if icon_url else None
                local_icon = icon_cache[icon_url]
                copied = dict(item)
                copied["icon_remote"] = icon_url
                copied["icon"] = versioned_icon_path(local_icon) if local_icon else (icon_url or "")
                items.append(clean_item(copied))
            lists.append({"type": group.get("type"), "title": group.get("title"), "items": items})

        clean_snapshots.append({"meta": snapshot.get("meta", {}), "lists": lists})

    first_lists = clean_snapshots[0]["lists"]
    website_data = {
        "meta": {
            "title": "小游戏日榜",
            "platform": "wechat",
            "platformLabel": "微信小游戏",
            "period": "day",
            "periodLabel": "日榜",
            "sourceName": "引力引擎小游戏排行榜",
            "sourceUrl": "https://rank.gravity-engine.com/wechat/day/",
            "dateRange": [clean_snapshots[0]["meta"]["date"], clean_snapshots[-1]["meta"]["date"]],
            "generatedAt": raw.get("generated_at") or clean_snapshots[-1]["meta"].get("captured_at"),
            "listOrder": [{"type": x.get("type"), "title": x.get("title")} for x in first_lists],
        },
        "snapshots": clean_snapshots,
    }

    payload = json.dumps(website_data, ensure_ascii=False, indent=2).replace("</", "<\\/")
    OUTPUT_PATH.write_text(f"window.RANK_DATA = {payload};\n", encoding="utf-8")
    print(f"已生成 {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size} bytes)")
    print(f"已准备 {len(icon_cache)} 个图标，保存目录: {ICON_DIR}")


if __name__ == "__main__":
    main()
