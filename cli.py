"""調整さんイベント管理CLI.

ワークフロー:
  1. fetch <url>    候補日を取得して events/<slug>.json を生成
  2. (Claudeに依頼) カレンダーと照合して answer を埋めてもらう
  3. submit <slug>  Playwrightで送信
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from playwright.sync_api import Page, sync_playwright

load_dotenv()

ROOT = Path(__file__).parent
EVENTS_DIR = ROOT / "events"
DEFAULT_NAME = os.getenv("CHOUSEISAN_NAME", "")

DATE_RE = re.compile(r"^\d{1,2}/\d{1,2}\([月火水木金土日]\)")
ANSWER_TO_COL = {"◯": 0, "○": 0, "△": 1, "×": 2}
COL_TO_DISPLAY = {0: "◯", 1: "△", 2: "×"}


def slug_from_url(url: str) -> str:
    h = parse_qs(urlparse(url).query).get("h", [""])[0]
    return h[:12] if h else "event"


def event_path(slug: str) -> Path:
    return EVENTS_DIR / f"{slug}.json"


def load_event(slug: str) -> dict:
    p = event_path(slug)
    if not p.exists():
        raise FileNotFoundError(f"events/{slug}.json が見つかりません")
    return json.loads(p.read_text(encoding="utf-8"))


def save_event(slug: str, data: dict) -> None:
    EVENTS_DIR.mkdir(exist_ok=True)
    event_path(slug).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def fetch_candidates(url: str) -> tuple[str, list[str]]:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url)
        page.wait_for_load_state("domcontentloaded")

        title = ""
        try:
            title = page.locator("#event_name, h1").first.inner_text(timeout=1000).strip()
        except Exception:
            try:
                title = page.title().split(" - ")[0].strip()
            except Exception:
                pass

        candidates: list[str] = []
        for row in page.locator("table tr").all():
            try:
                text = row.locator("th, td").first.inner_text(timeout=300).strip()
            except Exception:
                continue
            if DATE_RE.match(text):
                candidates.append(text.splitlines()[0].strip())

        seen, uniq = set(), []
        for c in candidates:
            if c not in seen:
                seen.add(c)
                uniq.append(c)

        browser.close()
    return title, uniq


# --------------------------------------------------------------------------
# subcommand: fetch
# --------------------------------------------------------------------------
def cmd_fetch(args: argparse.Namespace) -> int:
    slug = args.slug or slug_from_url(args.url)
    out = event_path(slug)
    if out.exists() and not args.force:
        print(f"既に存在します: {out.relative_to(ROOT)} （上書きするなら --force）", file=sys.stderr)
        return 1

    print(f"取得中: {args.url}")
    label, candidates = fetch_candidates(args.url)
    if not candidates:
        print("候補日を抽出できませんでした", file=sys.stderr)
        return 2

    payload = {
        "slug": slug,
        "label": label or slug,
        "url": args.url,
        "name": args.name or DEFAULT_NAME or "",
        "comment": "",
        "choices": [{"date": d, "answer": "×"} for d in candidates],
    }
    save_event(slug, payload)
    print(f"作成: events/{slug}.json ({len(candidates)} 候補)")
    print(f"次のステップ: Claudeに「{slug} のスケジュールをカレンダーと照合して埋めて」と依頼")
    return 0


# --------------------------------------------------------------------------
# subcommand: list
# --------------------------------------------------------------------------
def cmd_list(args: argparse.Namespace) -> int:
    if not EVENTS_DIR.exists() or not any(EVENTS_DIR.glob("*.json")):
        print("(イベント未登録)")
        return 0
    for f in sorted(EVENTS_DIR.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        choices = d.get("choices", [])
        n = len(choices)
        n_ok = sum(1 for c in choices if c["answer"] in ("◯", "○"))
        n_maybe = sum(1 for c in choices if c["answer"] == "△")
        n_no = n - n_ok - n_maybe
        label = d.get("label", "")[:36]
        name = d.get("name") or "(未設定)"
        print(f"  {d['slug']:14s}  {label:36s}  {n}件 ◯{n_ok} △{n_maybe} ×{n_no}  [{name}]")
    return 0


# --------------------------------------------------------------------------
# subcommand: submit
# --------------------------------------------------------------------------
def _existing_entry_link(page: Page, name: str):
    """既存エントリの名前リンクを返す（無ければ None）."""
    link = page.get_by_role("link", name=name, exact=True)
    return link.first if link.count() > 0 else None


def _open_form(page: Page, name: str) -> str:
    """出欠フォームを開く。既存エントリがあれば編集モード、なければ新規モード."""
    link = _existing_entry_link(page, name)
    if link is not None:
        link.click()
        page.wait_for_selector("#f_name", state="visible", timeout=5000)
        return "update"
    page.locator("#add_btn").click()
    page.wait_for_selector("#f_name", state="visible", timeout=5000)
    return "new"


def _click_choice(page: Page, idx: int, col: int) -> None:
    btn = page.locator(f"#kouho{idx} ~ input.oax-{col}").first
    btn.scroll_into_view_if_needed()
    btn.click()


def cmd_submit(args: argparse.Namespace) -> int:
    try:
        data = load_event(args.slug)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 1

    name = (data.get("name") or "").strip()
    if not name:
        print(f"events/{args.slug}.json の name を設定してください", file=sys.stderr)
        return 1

    choices: list[tuple[str, int]] = []
    for c in data["choices"]:
        a = c["answer"].strip()
        if a not in ANSWER_TO_COL:
            print(f"不正な answer: {a!r}（◯/△/×）", file=sys.stderr)
            return 1
        choices.append((c["date"], ANSWER_TO_COL[a]))

    headful = args.headful or args.debug
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headful)
        page = browser.new_context().new_page()
        page.goto(data["url"])
        page.wait_for_load_state("domcontentloaded")

        if args.debug:
            print("[debug] ページを開きました。Resume で次へ。")
            page.pause()

        mode = _open_form(page, name)
        page.locator("#f_name").fill(name)
        print(f"イベント: {data.get('label', args.slug)}")
        print(f"名前: {name}  （モード: {'更新' if mode == 'update' else '新規登録'}）")

        for i, (date_text, col) in enumerate(choices, 1):
            try:
                _click_choice(page, i, col)
                print(f"  [{i:>2}/{len(choices)}] {date_text} → {COL_TO_DISPLAY[col]}")
            except Exception as e:
                print(f"  [{i:>2}/{len(choices)}] {date_text} → 失敗: {e}", file=sys.stderr)

        page.locator('input[name="hitokoto"]').fill(data.get("comment", ""))

        if args.debug:
            print("[debug] 入力完了。Resume で送信。")
            page.pause()
            page.locator("#memUpdBtn").click()
            page.wait_for_load_state("load", timeout=15000)
            print("送信完了")
        elif args.dry_run:
            print("dry-run: 送信せず終了")
        else:
            page.locator("#memUpdBtn").click()
            page.wait_for_load_state("load", timeout=15000)
            print("送信完了")

        browser.close()
    return 0


# --------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(prog="cli", description="調整さんイベント管理")
    sub = parser.add_subparsers(dest="cmd", required=True)

    pf = sub.add_parser("fetch", help="URLから候補日を取得してテンプレ作成")
    pf.add_argument("url")
    pf.add_argument("--slug", help="イベントslug（省略時はURLハッシュから自動）")
    pf.add_argument("--name", help="名前（省略時は.envのCHOUSEISAN_NAME）")
    pf.add_argument("--force", action="store_true", help="既存を上書き")
    pf.set_defaults(func=cmd_fetch)

    sub.add_parser("list", help="登録済みイベント一覧").set_defaults(func=cmd_list)

    ps = sub.add_parser("submit", help="出欠を送信")
    ps.add_argument("slug")
    ps.add_argument("--headful", action="store_true")
    ps.add_argument("--dry-run", action="store_true")
    ps.add_argument("--debug", action="store_true")
    ps.set_defaults(func=cmd_submit)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
