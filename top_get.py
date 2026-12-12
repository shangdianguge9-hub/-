import json
import re
import requests
from bs4 import BeautifulSoup
from pathlib import Path

url = 'https://rank.gravity-engine.com/wechat/day/'

headers = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0 Safari/537.36"
    ),
    "Referer": "https://rank.gravity-engine.com/",
}

resp = requests.get(url, headers=headers, timeout=30)
resp.raise_for_status()

soup = BeautifulSoup(resp.text, "html.parser")
script = soup.find("script", id="rank-initial-state")

if not script:
    raise RuntimeError("没有找到 rank-initial-state")

data = json.loads(script.string)

for rank_group in data["ranks"]:
    print("榜单：", rank_group["title"])

    for item in rank_group["data"]["list"][:10]:
        app = item["app_info"]

        print(
            item["ranking"],
            app["app_name"],
            item.get("change"),
            item.get("change_label", {}).get("first_msg", ""),
            item.get("stat_datetime")
        )



raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)

(raw_dir / "2026-12-12_wechat_day.html").write_text(
    resp.text,
    encoding="utf-8"
)