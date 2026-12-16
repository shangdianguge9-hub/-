#!/usr/bin/env python3
"""引力引擎小游戏排行榜采集器（登录态 + 公开页）。"""
from __future__ import annotations
import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

BASE_URL = "https://rank.gravity-engine.com"
PLATFORMS = {"wechat": "微信小游戏", "douyin": "抖音小游戏", "tiktok": "TikTok"}
PERIODS = {"day": "日榜", "week": "周榜", "month": "月榜"}
DEFAULT_BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

class AuthRequiredError(RuntimeError):
    pass

class ScrapeError(RuntimeError):
    pass

def find_browser_path(explicit_path: str | None) -> str | None:
    if explicit_path:
        p = Path(explicit_path)
        if not p.exists():
            raise FileNotFoundError(f"浏览器不存在: {p}")
        return str(p)
    for candidate in DEFAULT_BROWSER_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None

def route_for(platform: str, period: str) -> str:
    return f"{BASE_URL}/{platform}/{period}/"

def make_browser(playwright: Playwright, browser_path: str | None, headless: bool) -> Browser:
    kwargs: dict[str, Any] = {"headless": headless}
    executable = find_browser_path(browser_path)
    if executable:
        kwargs["executable_path"] = executable
    return playwright.chromium.launch(**kwargs)

def make_context(browser: Browser, state_path: Path | None, public: bool) -> BrowserContext:
    if public:
        return browser.new_context(viewport={"width": 1600, "height": 1100})
    if not state_path or not state_path.exists():
        raise AuthRequiredError(
            f"没有找到登录态文件: {state_path}\n"
            "先运行: python scraper.py login --state auth.json\n"
            "如果只想抓当天公开数据，加 --public。"
        )
    return browser.new_context(
        storage_state=str(state_path),
        viewport={"width": 1600, "height": 1100},
    )

def wait_until_loaded(page: Page) -> None:
    page.wait_for_selector(".rank-card", timeout=30000)
    page.wait_for_timeout(1500)

def goto_for_fetch(page: Page, url: str, public: bool) -> Any:
    # 公开页只需要服务器返回的 HTML 和其中的 rank-initial-state；
    # 等待 commit 可避免第三方脚本/资源阻塞 domcontentloaded 导致超时。
    return page.goto(
        url,
        wait_until="commit" if public else "domcontentloaded",
        timeout=90000,
    )

def fetch_public_html(context: BrowserContext, url: str) -> str | None:
    """先走浏览器上下文自带的 HTTP 请求，绕开页面脚本阻塞。"""
    try:
        response = context.request.get(url, timeout=90000)
        if response.ok:
            return response.text()
        print(f"[提示] 公开页 HTTP 状态码: {response.status}", file=sys.stderr)
    except Exception as exc:
        print(f"[提示] 公开页直接请求失败，改用浏览器导航: {exc}", file=sys.stderr)
    return None

def read_initial_state(page: Page) -> dict[str, Any] | None:
    locator = page.locator("#rank-initial-state")
    if locator.count() == 0:
        return None
    raw = locator.first.text_content()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def read_initial_state_from_html(content: str | None) -> dict[str, Any] | None:
    if not content:
        return None
    match = re.search(
        r'<script[^>]+id=["\']rank-initial-state["\'][^>]*>(.*?)</script>',
        content,
        flags=re.DOTALL,
    )
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None

def state_date(data: dict[str, Any] | None) -> str | None:
    if not data:
        return None
    for rank_group in data.get("ranks", []):
        for item in rank_group.get("data", {}).get("list", []):
            value = item.get("stat_datetime")
            if value:
                return str(value)
    return None

def parse_date_value(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"日期必须为 YYYY-MM-DD: {value}") from exc

def parse_dates(args: argparse.Namespace) -> list[date]:
    if args.date:
        return [parse_date_value(args.date)]
    if args.dates:
        return sorted({parse_date_value(x.strip()) for x in args.dates.split(",") if x.strip()})
    if args.last:
        if args.last < 1 or args.last > 366:
            raise ValueError("--last 必须在 1 到 366 之间")
        today = date.today()
        return [today - timedelta(days=i) for i in range(args.last - 1, -1, -1)]
    return [date.today()]

def current_date_from_page(page: Page) -> date | None:
    value = state_date(read_initial_state(page))
    if value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None

def select_date(page: Page, target: date) -> None:
    date_input = page.locator(".el-date-editor input").first
    if date_input.count() == 0:
        raise ScrapeError("找不到日期输入框 .el-date-editor input")
    if date_input.is_disabled():
        raise AuthRequiredError("日期选择器是禁用状态，登录态可能已过期。请重新执行 login。")

    target_text = target.isoformat()
    date_input.click()
    page.wait_for_timeout(300)
    try:
        date_input.fill(target_text)
        date_input.press("Enter")
        page.wait_for_timeout(1200)
        value = date_input.input_value()
        # Element Plus 会在值后面追加“今天/昨天”等文案。
        if value.strip().startswith(target_text):
            page.wait_for_timeout(800)
            return
    except Exception:
        pass

    # 输入可能已经关闭了面板；必须重新打开可见面板再做兜底选择。
    if page.locator(".el-picker-panel:visible").count() == 0:
        date_input.click()
        page.wait_for_timeout(400)
    panel = page.locator(".el-picker-panel").filter(has=page.locator(".el-date-table")).last
    try:
        panel.wait_for(state="visible", timeout=5000)
    except PlaywrightTimeoutError as exc:
        raise ScrapeError("日期选择面板没有出现") from exc

    for _ in range(36):
        labels = panel.locator(".el-date-picker__header-label").all_inner_texts()
        joined = " ".join(labels)
        ym = re.search(r"(\d{4})\s*年", joined)
        mm = re.search(r"(\d{1,2})\s*月", joined)
        if not ym or not mm:
            break
        current_year = int(ym.group(1))
        current_month = int(mm.group(1))
        if (current_year, current_month) == (target.year, target.month):
            break
        if (current_year, current_month) > (target.year, target.month):
            button = panel.locator("button.arrow-left")
        else:
            button = panel.locator("button.arrow-right")
        if button.count() == 0:
            raise ScrapeError("找不到日期面板的月份切换按钮")
        button.first.click()
        page.wait_for_timeout(300)

    cells = panel.locator("td.available:not(.disabled)")
    day_text = str(target.day)
    exact_cell = None
    for index in range(cells.count()):
        cell = cells.nth(index)
        first_line = (cell.inner_text() or "").strip().splitlines()
        if first_line and first_line[0].strip() == day_text:
            exact_cell = cell
            break
    if exact_cell is None:
        raise ScrapeError(f"日期面板中找不到可用日期: {target_text}")
    exact_cell.click()
    page.wait_for_timeout(1500)

def normalize_change(change_value: Any, change_text: str) -> dict[str, Any]:
    text = (change_text or "").strip()
    value = change_value
    if isinstance(value, str):
        try:
            value = int(value)
        except ValueError:
            value = None
    if text.startswith("霸榜"):
        return {"change_value": None, "change_text": text, "change_type": "streak"}
    if "稳定" in text:
        return {"change_value": 0, "change_text": text, "change_type": "stable"}
    match = re.search(r"([+-]?\d+)", text)
    if match:
        number = int(match.group(1))
        return {
            "change_value": number,
            "change_text": text,
            "change_type": "up" if number > 0 else "down" if number < 0 else "stable",
        }
    if isinstance(value, int):
        return {
            "change_value": value,
            "change_text": text or ("稳定" if value == 0 else str(value)),
            "change_type": "up" if value > 0 else "down" if value < 0 else "stable",
        }
    return {"change_value": None, "change_text": text, "change_type": "unknown"}

def split_category_text(text: str) -> tuple[str | None, int | None, str | None]:
    text = (text or "").strip()
    match = re.match(r"(.+?)\s*·\s*(\d+)\s*名", text)
    if not match:
        return None, None, text or None
    return match.group(1), int(match.group(2)), None

def type_from_heading(heading_id: str, title: str) -> str:
    mapping = {
        "rank-heading-popularity": "popularity",
        "rank-heading-bestseller": "bestseller",
        "rank-heading-most_played": "most_played",
    }
    if heading_id in mapping:
        return mapping[heading_id]
    title_map = {
        "人气榜": "popularity",
        "热门榜": "popularity",
        "畅销榜": "bestseller",
        "畅玩榜": "most_played",
        "新游榜": "fresh_game",
    }
    return title_map.get(title.strip(), title.strip().lower().replace(" ", "_"))

def lists_from_initial_state(data: dict[str, Any], requested_date: date) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for rank_group in data.get("ranks", []):
        group_type = str(rank_group.get("type") or "")
        title = str(rank_group.get("title") or group_type)
        items: list[dict[str, Any]] = []
        for item in rank_group.get("data", {}).get("list", []):
            app = item.get("app_info") or {}
            app_id = item.get("app_id") or app.get("app_id")
            change = normalize_change(
                item.get("change"),
                str((item.get("change_label") or {}).get("first_msg") or ""),
            )
            genre = item.get("app_genre_ranking") or {}
            genre_name = app.get("game_type_main_name")
            items.append({
                "rank": item.get("ranking"),
                "app_id": str(app_id) if app_id is not None else None,
                "mini_app_id": app.get("mini_app_id"),
                "name": app.get("app_name"),
                "icon": app.get("icon_url"),
                "category": app.get("game_type_main_name"),
                "subcategory": app.get("game_type_sub_name"),
                "publisher": app.get("publisher_name"),
                "genre_rank": genre.get("ranking"),
                "genre_name": genre_name,
                "change_value": change["change_value"],
                "change_text": change["change_text"],
                "change_type": change["change_type"],
                "stat_datetime": item.get("stat_datetime"),
            })
        result.append({"type": group_type, "title": title, "items": items})
    return result

def expand_rows(page: Page, limit: int) -> None:
    for _ in range(12):
        counts = page.evaluate(
            "() => [...document.querySelectorAll('.rank-card')].map(card => card.querySelectorAll('.rank-child-item').length)"
        )
        if not counts or min(counts) >= limit:
            return
        before = sum(counts)
        page.evaluate(
            """() => {
                const region = document.querySelector('#rank-board-content');
                if (region) region.scrollTop = region.scrollHeight;
                document.querySelectorAll('.rank-card').forEach((card) => {
                    card.scrollTop = card.scrollHeight;
                });
            }"""
        )
        try:
            page.mouse.wheel(0, 2200)
        except Exception:
            pass
        page.wait_for_timeout(900)
        after = page.evaluate(
            "() => [...document.querySelectorAll('.rank-card')].map(card => card.querySelectorAll('.rank-child-item').length).reduce((a, b) => a + b, 0)"
        )
        if after <= before:
            return

def lists_from_dom(page: Page, requested_date: date, limit: int) -> list[dict[str, Any]]:
    expand_rows(page, limit)
    cards = page.locator(".rank-card")
    if cards.count() == 0:
        raise ScrapeError("页面上找不到 .rank-card")
    result: list[dict[str, Any]] = []
    for card_index in range(cards.count()):
        card = cards.nth(card_index)
        heading_id = card.get_attribute("aria-labelledby") or ""
        title = ""
        if heading_id:
            heading_loc = page.locator(f"#{heading_id}").first
            if heading_loc.count():
                title = (heading_loc.inner_text() or "").strip()
        if not title:
            heading_loc = page.locator(".rank-list-headers .rank-card-title").nth(card_index)
            if heading_loc.count():
                title = (heading_loc.inner_text() or "").strip()
        group_type = type_from_heading(heading_id, title)
        rows = card.locator(".rank-child-item")
        items: list[dict[str, Any]] = []
        for row_index in range(min(rows.count(), limit)):
            row = rows.nth(row_index)
            name_loc = row.locator(".rank-app-name").first
            name = (name_loc.inner_text() if name_loc.count() else "").strip()
            if not name:
                continue
            icon_loc = row.locator(".rank-app-icon img").first
            icon = icon_loc.get_attribute("src") if icon_loc.count() else None
            publisher_loc = row.locator(".app-publisher").first
            publisher = None
            if publisher_loc.count():
                publisher = (publisher_loc.get_attribute("title") or publisher_loc.inner_text()).strip()
            tag_texts = [x.strip() for x in row.locator(".rank-tags-row .categorize").all_inner_texts() if x.strip()]
            category = genre_name = subcategory = None
            genre_rank = None
            if tag_texts:
                parsed_category, parsed_genre_rank, _ = split_category_text(tag_texts[0])
                if parsed_genre_rank is None:
                    category = tag_texts[0]
                else:
                    genre_name, genre_rank = parsed_category, parsed_genre_rank
                    category = parsed_category
                if len(tag_texts) > 1:
                    subcategory = tag_texts[1]
            right_loc = row.locator(".rank-right-item").first
            change_text = (right_loc.inner_text() if right_loc.count() else "").strip()
            change = normalize_change(None, change_text)
            items.append({
                "rank": row_index + 1,
                "app_id": None,
                "mini_app_id": None,
                "name": name,
                "icon": icon,
                "category": category,
                "subcategory": subcategory,
                "publisher": publisher,
                "genre_rank": genre_rank,
                "genre_name": genre_name,
                "change_value": change["change_value"],
                "change_text": change["change_text"],
                "change_type": change["change_type"],
                "stat_datetime": requested_date.isoformat(),
                "dom_text": row.inner_text(),
            })
        result.append({"type": group_type, "title": title, "items": items})
    return result

def choose_lists(
    page: Page,
    requested_date: date,
    limit: int,
    initial_state: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    data = initial_state or read_initial_state(page)
    data_date = state_date(data)
    if data and data_date == requested_date.isoformat():
        return lists_from_initial_state(data, requested_date), "initial-state"
    return lists_from_dom(page, requested_date, limit), "dom"

def trim_lists(lists: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    for rank_group in lists:
        rank_group["items"] = rank_group.get("items", [])[:limit]
    return lists

def save_artifact(
    page: Page | None,
    out_dir: Path,
    platform: str,
    period: str,
    target: date,
    lists: list[dict[str, Any]],
    source_mode: str,
    auth_used: bool,
    raw_html: str | None = None,
    initial_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{target.isoformat()}_{platform}_{period}"
    rendered_html = page.content() if page is not None else (raw_html or "")
    (raw_dir / f"{stem}.html").write_text(rendered_html, encoding="utf-8")
    if raw_html:
        (raw_dir / f"{stem}.server-response.html").write_text(raw_html, encoding="utf-8")
    initial_state = initial_state or read_initial_state_from_html(raw_html) or (read_initial_state(page) if page is not None else None)
    if initial_state is not None:
        state_suffix = (
            "initial-state"
            if state_date(initial_state) == target.isoformat()
            else "server-initial-state"
        )
        initial_state_path = raw_dir / f"{stem}.{state_suffix}.json"
        initial_state_path.write_text(
            json.dumps(initial_state, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    payload = {
        "meta": {
            "platform": platform,
            "platform_label": PLATFORMS.get(platform, platform),
            "period": period,
            "period_label": PERIODS.get(period, period),
            "date": target.isoformat(),
            "source_url": route_for(platform, period),
            "source_name": "引力引擎小游戏排行榜",
            "captured_at": captured_at,
            "source_mode": source_mode,
            "auth_used": auth_used,
            "note": "公开页当前数据优先；历史日期可能依赖登录态。",
        },
        "lists": lists,
    }
    (out_dir / f"{stem}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    combined_path = out_dir / "rankings.json"
    if combined_path.exists():
        try:
            combined = json.loads(combined_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            combined = {"snapshots": []}
    else:
        combined = {"snapshots": []}
    snapshots = combined.setdefault("snapshots", [])
    key = (target.isoformat(), platform, period)
    snapshots = [
        item for item in snapshots
        if (item.get("meta", {}).get("date"), item.get("meta", {}).get("platform"), item.get("meta", {}).get("period")) != key
    ]
    snapshots.append(payload)
    snapshots.sort(key=lambda item: (
        item.get("meta", {}).get("date", ""),
        item.get("meta", {}).get("platform", ""),
        item.get("meta", {}).get("period", ""),
    ))
    combined["snapshots"] = snapshots
    combined["generated_at"] = captured_at
    combined_path.write_text(
        json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload

def do_login(args: argparse.Namespace) -> int:
    state_path = Path(args.state)
    with sync_playwright() as playwright:
        browser = make_browser(playwright, args.browser_path, headless=False)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.goto(route_for(args.platform, args.period), wait_until="domcontentloaded", timeout=60000)
        print(f"已打开: {page.url}")
        print("请在浏览器中完成登录。登录完成后按回车保存登录态。")
        input()
        state_path.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(state_path))
        print(f"登录态已保存到: {state_path.resolve()}")
        print("请不要把这个文件提交到公开仓库。")
        context.close()
        browser.close()
    return 0

def do_fetch(args: argparse.Namespace) -> int:
    dates: list[date | None]
    if args.public and not (args.date or args.dates or args.last):
        dates = [None]
    else:
        dates = list(parse_dates(args))
    state_path = Path(args.state) if args.state else None
    out_dir = Path(args.out)
    with sync_playwright() as playwright:
        browser = make_browser(playwright, args.browser_path, headless=not args.headed)
        for target in dates:
            context = make_context(browser, state_path, public=args.public)
            page = context.new_page()
            url = route_for(args.platform, args.period)
            raw_html = fetch_public_html(context, url) if args.public else None
            if raw_html is None:
                response = goto_for_fetch(page, url, public=args.public)
                raw_html = response.text() if response else None
            initial_state = read_initial_state_from_html(raw_html)
            page_date = None
            state_value = state_date(initial_state)
            if state_value:
                try:
                    page_date = date.fromisoformat(state_value)
                except ValueError:
                    page_date = None

            # 公开当前页的榜单就在服务器返回的 rank-initial-state 中。
            # 直接解析可以绕开页面脚本和第三方资源的长时间等待。
            if args.public and target is None and page_date is not None and initial_state:
                quick_lists, quick_mode = choose_lists(
                    page, page_date, args.limit, initial_state=initial_state
                )
                quick_lists = trim_lists(quick_lists, args.limit)
                if quick_lists and all(group.get("items") for group in quick_lists):
                    target = page_date
                    payload = save_artifact(
                        page=None,
                        out_dir=out_dir,
                        platform=args.platform,
                        period=args.period,
                        target=target,
                        lists=quick_lists,
                        source_mode=quick_mode,
                        auth_used=False,
                        raw_html=raw_html,
                        initial_state=initial_state,
                    )
                    summary = ", ".join(
                        f"{group['title']}={len(group['items'])}" for group in payload["lists"]
                    )
                    print(f"{target} 完成: {summary} ({quick_mode})")
                    context.close()
                    continue

            wait_until_loaded(page)
            page_date = page_date or current_date_from_page(page) or (
                date.fromisoformat(state_date(initial_state)) if state_date(initial_state) else None
            )
            if target is None:
                if page_date is None:
                    raise ScrapeError("无法从公开页读取当前数据日期")
                target = page_date
            if args.public and page_date and page_date != target:
                raise AuthRequiredError(
                    f"公开模式只能抓当前页日期 {page_date}，请求的是 {target}。请加登录态或去掉 --public。"
                )
            if target != page_date:
                select_date(page, target)
                wait_until_loaded(page)
            lists, source_mode = choose_lists(page, target, args.limit, initial_state=initial_state)
            lists = trim_lists(lists, args.limit)
            if not lists or any(not group.get("items") for group in lists):
                raise ScrapeError(f"{target} 没有抓到有效榜单；请检查登录态、日期是否可用或页面结构。")
            payload = save_artifact(
                page=page,
                out_dir=out_dir,
                platform=args.platform,
                period=args.period,
                target=target,
                lists=lists,
                source_mode=source_mode,
                auth_used=not args.public,
                raw_html=raw_html,
            )
            summary = ", ".join(f"{group['title']}={len(group['items'])}" for group in payload["lists"])
            print(f"{target} 完成: {summary} ({source_mode})")
            context.close()
        browser.close()
    return 0

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="引力引擎小游戏排行榜采集器")
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login", help="手动登录并保存 storage state")
    login.add_argument("--platform", choices=sorted(PLATFORMS), default="wechat")
    login.add_argument("--period", choices=sorted(PERIODS), default="day")
    login.add_argument("--state", default="auth.json", help="登录态保存路径")
    login.add_argument("--browser-path", default=None, help="Edge/Chrome 可执行文件路径")
    login.set_defaults(func=do_login)

    fetch = sub.add_parser("fetch", help="抓取榜单并导出 JSON")
    fetch.add_argument("--platform", choices=sorted(PLATFORMS), default="wechat")
    fetch.add_argument("--period", choices=sorted(PERIODS), default="day")
    fetch.add_argument("--state", default="auth.json", help="登录态路径")
    fetch.add_argument("--public", action="store_true", help="不加载登录态，只抓公开当前页")
    fetch.add_argument("--date", help="单日，格式 YYYY-MM-DD")
    fetch.add_argument("--dates", help="多个日期，逗号分隔")
    fetch.add_argument("--last", type=int, help="抓最近 N 天，包含今天")
    fetch.add_argument("--limit", type=int, default=10, help="每个榜单抓多少名，默认 10")
    fetch.add_argument("--out", default="data", help="输出目录")
    fetch.add_argument("--headed", action="store_true", help="显示浏览器窗口")
    fetch.add_argument("--browser-path", default=None, help="Edge/Chrome 可执行文件路径")
    fetch.set_defaults(func=do_fetch)
    return parser

def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except AuthRequiredError as exc:
        print(f"[需要登录] {exc}", file=sys.stderr)
        return 2
    except (PlaywrightTimeoutError, ScrapeError) as exc:
        print(f"[抓取失败] {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
