#!/usr/bin/env python3
"""判断当天榜单是否需要重新采集，并输出 GitHub Actions 步骤变量。"""
from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def main() -> int:
    data_path = Path(os.environ.get("RANKINGS_PATH", "data/rankings.json"))
    event_name = os.environ.get("GITHUB_EVENT_NAME", "").strip().lower()
    force = os.environ.get("FORCE_UPDATE", "").strip().lower() in {"1", "true", "yes"}
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    latest: date | None = None

    if data_path.exists():
        payload = json.loads(data_path.read_text(encoding="utf-8"))
        dates: list[date] = []
        for snapshot in payload.get("snapshots", []):
            meta = snapshot.get("meta", {})
            if meta.get("platform") != "wechat" or meta.get("period") != "day":
                continue
            try:
                dates.append(date.fromisoformat(meta["date"]))
            except (KeyError, TypeError, ValueError):
                continue
        latest = max(dates) if dates else None

    should_fetch = event_name != "push" and (force or latest is None or latest < today)
    should_deploy = event_name == "push" or should_fetch

    print(f"event={event_name or 'local'} force={force}")
    print(f"today={today.isoformat()} latest={latest.isoformat() if latest else 'none'}")
    print(f"should_fetch={str(should_fetch).lower()} should_deploy={str(should_deploy).lower()}")

    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write(f"should_fetch={str(should_fetch).lower()}\n")
            output.write(f"should_deploy={str(should_deploy).lower()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
