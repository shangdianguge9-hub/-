#!/usr/bin/env python3
"""在 GitHub Actions 内持续守候更新窗口，数据过期时自动触发抓取部署。"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from datetime import date, datetime, time as dt_time, timedelta
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
ACTIVE_RUN_STATUSES = {
    "queued",
    "in_progress",
    "waiting",
    "requested",
    "pending",
}
# 中国时间 00:02 先试一次；若源站还没发布当天数据，则继续在后续窗口重试。
ATTEMPT_MINUTES = (2, 32, 62, 92, 122, 152, 182, 242, 362, 482, 722, 1082)


def run_gh(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def log(message: str) -> None:
    now = datetime.now(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now} Asia/Shanghai] {message}", flush=True)


def latest_upstream_date(repository: str) -> date | None:
    endpoint = (
        f"repos/{repository}/contents/data/rankings.json"
        f"?ref=main&cachebust={int(time.time())}"
    )
    result = run_gh(
        "api",
        "-H",
        "Accept: application/vnd.github.raw+json",
        endpoint,
    )
    if result.returncode != 0:
        log(f"读取仓库最新数据日期失败: {result.stderr.strip() or result.stdout.strip()}")
        return None

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        log(f"解析 rankings.json 失败: {exc}")
        return None

    dates: list[date] = []
    for snapshot in payload.get("snapshots", []):
        meta = snapshot.get("meta", {})
        if meta.get("platform") != "wechat" or meta.get("period") != "day":
            continue
        try:
            dates.append(date.fromisoformat(meta["date"]))
        except (KeyError, TypeError, ValueError):
            continue
    return max(dates) if dates else None


def pages_run_is_active() -> bool:
    result = run_gh(
        "run",
        "list",
        "--workflow",
        "pages.yml",
        "--limit",
        "20",
        "--json",
        "status,event",
    )
    if result.returncode != 0:
        log(f"查询 Pages 工作流状态失败: {result.stderr.strip() or result.stdout.strip()}")
        return False

    try:
        runs = json.loads(result.stdout)
    except json.JSONDecodeError:
        return False
    # push 触发的部署只发布已有数据，不会抓取，因此不能阻塞过期检测。
    return any(
        run.get("status") in ACTIVE_RUN_STATUSES and run.get("event") != "push"
        for run in runs
    )


def trigger_pages_update() -> bool:
    result = run_gh(
        "workflow",
        "run",
        "pages.yml",
        "--ref",
        "main",
        "-f",
        "force=false",
    )
    if result.returncode != 0:
        log(f"触发 pages.yml 失败: {result.stderr.strip() or result.stdout.strip()}")
        return False
    log("已自动触发 pages.yml（force=false）")
    return True


def check_and_trigger(repository: str, reason: str) -> bool:
    today = datetime.now(SHANGHAI).date()
    latest = latest_upstream_date(repository)
    if latest is not None and latest >= today:
        log(f"{reason}: 数据已是最新 ({latest.isoformat()})，无需抓取")
        return False

    latest_text = latest.isoformat() if latest else "未知"
    if pages_run_is_active():
        log(f"{reason}: 数据过期 ({latest_text} < {today.isoformat()})，但 pages.yml 已在运行")
        return False

    log(f"{reason}: 数据过期 ({latest_text} < {today.isoformat()})，准备自动抓取")
    return trigger_pages_update()


def next_attempt_time(now: datetime, delay_seconds: int) -> datetime:
    day_start = datetime.combine(now.date(), dt_time.min, tzinfo=SHANGHAI)
    for minute in ATTEMPT_MINUTES:
        candidate = day_start + timedelta(minutes=minute, seconds=delay_seconds)
        if candidate > now:
            return candidate
    return datetime.combine(now.date() + timedelta(days=1), dt_time.min, tzinfo=SHANGHAI) + timedelta(
        minutes=ATTEMPT_MINUTES[0], seconds=delay_seconds
    )


def sleep_until(target: datetime, end_monotonic: float) -> bool:
    """睡到目标时间；若先到任务寿命终点则返回 False。"""
    while True:
        remaining_job = end_monotonic - time.monotonic()
        if remaining_job <= 0:
            return False
        remaining_target = (target - datetime.now(SHANGHAI)).total_seconds()
        if remaining_target <= 0:
            return True
        time.sleep(min(30.0, remaining_job, remaining_target))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--duration-minutes",
        type=int,
        default=320,
        help="本次 GitHub Actions 心跳运行的寿命（必须小于 350）",
    )
    parser.add_argument(
        "--startup-delay-seconds",
        type=int,
        default=0,
        help="备份链延迟启动，避免两条链在同一秒重复触发",
    )
    parser.add_argument(
        "--window-delay-seconds",
        type=int,
        default=0,
        help="备份链在每个定时窗口后的延迟秒数",
    )
    args = parser.parse_args()

    repository = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not repository:
        raise SystemExit("缺少 GITHUB_REPOSITORY 环境变量")
    if not os.environ.get("GH_TOKEN"):
        raise SystemExit("缺少 GH_TOKEN 环境变量")

    started_monotonic = time.monotonic()
    end_monotonic = started_monotonic + max(1, args.duration_minutes) * 60
    log(
        f"云端调度链启动: run={os.environ.get('GITHUB_RUN_ID', 'local')} "
        f"寿命={args.duration_minutes}分钟 启动延迟={args.startup_delay_seconds}秒 "
        f"窗口延迟={args.window_delay_seconds}秒"
    )

    if args.startup_delay_seconds > 0:
        startup_at = datetime.now(SHANGHAI) + timedelta(seconds=args.startup_delay_seconds)
        if not sleep_until(startup_at, end_monotonic):
            log("任务在启动延迟期间结束")
            return 0

    check_and_trigger(repository, "启动检查")

    while time.monotonic() < end_monotonic:
        now = datetime.now(SHANGHAI)
        target = next_attempt_time(now, args.window_delay_seconds)
        if not sleep_until(target, end_monotonic):
            break
        label = target.strftime("定时窗口 %H:%M:%S")
        check_and_trigger(repository, label)

    log("本轮云端调度链结束，等待守护工作流续期")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
