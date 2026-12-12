#!/usr/bin/env python3
"""校验采集结果是否满足网页所需的完整性。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/rankings.json")
    parser.add_argument("--platform", default="wechat")
    parser.add_argument("--period", default="day")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--min-lists", type=int, default=2)
    args = parser.parse_args()

    path = Path(args.input)
    data = json.loads(path.read_text(encoding="utf-8"))
    snapshots = [
        x for x in data.get("snapshots", [])
        if x.get("meta", {}).get("platform") == args.platform
        and x.get("meta", {}).get("period") == args.period
    ]
    snapshots.sort(key=lambda x: x["meta"]["date"])

    errors: list[str] = []
    dates: list[str] = []
    for snap in snapshots:
        meta = snap.get("meta", {})
        current_date = meta.get("date")
        dates.append(current_date)
        lists = snap.get("lists", [])
        if len(lists) < args.min_lists:
            errors.append(f"{current_date}: 榜单数不足 {args.min_lists}")
        for group in lists:
            title = group.get("title") or group.get("type")
            items = group.get("items", [])
            if len(items) < args.limit:
                errors.append(f"{current_date}/{title}: 仅 {len(items)} 条，少于 {args.limit}")
            seen = set()
            for item in items:
                key = item.get("app_id") or item.get("name")
                if key in seen:
                    errors.append(f"{current_date}/{title}: 重复游戏 {key}")
                seen.add(key)
                for field in ("rank", "name", "stat_datetime"):
                    if item.get(field) in (None, ""):
                        errors.append(f"{current_date}/{title}: 缺少字段 {field}")

    print(f"文件: {path.resolve()}")
    print(f"快照数: {len(snapshots)}")
    print(f"日期: {', '.join(dates) if dates else '无'}")
    if errors:
        print("校验失败:")
        for error in errors:
            print(" -", error)
        return 1
    print(f"校验通过: {args.platform}/{args.period}，至少 {args.min_lists} 个榜单，每榜至少 {args.limit} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
