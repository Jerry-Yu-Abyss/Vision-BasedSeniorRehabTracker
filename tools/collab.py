"""Portable, explicit visible-message archive; no Codex private database access."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
TAIPEI = timezone(timedelta(hours=8))
SECTIONS = ("目標", "完成項目", "決策與理由", "修改檔案", "驗證結果", "未解問題", "下一步")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
ID = re.compile(r"\d{8}T\d{6}-[0-9a-f]{12}\Z")
FIELDS = {"schema_version", "session_id", "title", "member", "participants", "topic",
          "started_at", "finished_at", "timezone", "status", "issues", "pull_requests",
          "parents", "base_commit", "capture"}
CAPTURE_FIELDS = {"source", "scope", "completeness", "cutoff", "redactions", "exclusions"}


def now():
    return datetime.now(TAIPEI).isoformat(timespec="seconds")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def registry(name):
    filename = "team.json" if name == "members" else f"{name}.json"
    rows = read_json(ROOT / "docs" / "collaboration" / filename)[name]
    found = {}
    for row in rows:
        key = row["id"]
        if not SLUG.fullmatch(key) or key in found:
            raise ValueError(f"無效或重複的 {name} ID: {key}")
        found[key] = row
    return found


def sessions():
    base = ROOT / "docs" / "ai" / "sessions"
    result = []
    ids = set()
    for path in sorted(base.rglob("session.json")):
        if not path.resolve().is_relative_to(base.resolve()):
            raise ValueError("session 路徑超出紀錄目錄")
        data = read_json(path)
        sid = data["session_id"]
        if sid in ids:
            raise ValueError(f"重複 session ID: {sid}")
        ids.add(sid)
        result.append((path.parent, data))
    return result


def find(sid):
    if not ID.fullmatch(sid):
        raise ValueError("無效的 session ID")
    for folder, data in sessions():
        if data["session_id"] == sid:
            return folder, data
    raise ValueError(f"找不到 session: {sid}")


def require_draft(data):
    if data["status"] != "draft":
        raise ValueError("已結束紀錄不可追加；請建立新 session 並用 --parent 連接")


def render_transcript(data, messages):
    lines = [f"# {data['title']}", "", f"Session: `{data['session_id']}`", "",
             "> 以下為實際保存的可見訊息；擷取範圍、完整程度及刪節以 session.json 為準。",
             "> captured_at 是保存時間，不是原始訊息發送時間。工具輸出及附件未包含在此逐字稿。", ""]
    for i, message in enumerate(messages, 1):
        who = data["member"] if message["role"] == "user" else "Codex"
        runs = [len(m) for m in re.findall(r"`+", message["text"])]
        fence = "`" * max(3, max(runs, default=0) + 1)
        display_text = message["text"].replace("\r\n", "\n").replace("\r", "\n")
        lines.extend([f"## {i}. {who}（{message['role']}）", "",
                      f"保存時間：{message['captured_at']}", "", fence + "text",
                      display_text, fence, ""])
    return "\n".join(lines)


def save(folder, data, messages):
    write_json(folder / "session.json", data)
    write_json(folder / "messages.json", messages)
    (folder / "transcript.md").write_text(render_transcript(data, messages), encoding="utf-8")


def new(args):
    members, topics = registry("members"), registry("topics")
    people = list(dict.fromkeys([args.member] + args.participant))
    if any(person not in members for person in people) or args.topic not in topics:
        raise ValueError("請先在 team.json / topics.json 登錄實際成員與主題")
    for parent in args.parent:
        find(parent)
    if not args.title.strip() or "\n" in args.title or len(args.title) > 200:
        raise ValueError("標題須為 1 到 200 字的單行文字")
    if any(number < 1 for number in args.issue):
        raise ValueError("Issue 必須是正整數")
    stamp = now()
    sid = datetime.fromisoformat(stamp).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:12]
    folder = ROOT / "docs" / "ai" / "sessions" / stamp[:10] / args.member / args.topic / sid
    folder.mkdir(parents=True, exist_ok=False)
    proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    data = {"schema_version": 1, "session_id": sid, "title": args.title.strip(),
            "member": args.member, "participants": people, "topic": args.topic,
            "started_at": stamp, "finished_at": None, "timezone": "Asia/Taipei", "status": "draft",
            "issues": sorted(set(args.issue)), "pull_requests": [], "parents": list(dict.fromkeys(args.parent)),
            "base_commit": proc.stdout.strip() if proc.returncode == 0 else None,
            "capture": {"source": "manual-copy", "scope": "selected-visible-messages",
                        "completeness": "partial", "cutoff": None, "redactions": [],
                        "exclusions": ["工具呼叫與輸出", "附件本體", "系統與開發者指令", "不可見推理"]}}
    save(folder, data, [])
    (folder / "summary.md").write_text(
        f"# {args.title.strip()}：交接摘要\n\n" + "\n".join(f"## {s}\n\n待填\n" for s in SECTIONS), encoding="utf-8")
    update_index()
    print(sid)
    print(folder.relative_to(ROOT).as_posix())


def append(args):
    folder, data = find(args.session_id)
    require_draft(data)
    with Path(args.file).open("r", encoding="utf-8-sig", newline="") as stream:
        text = stream.read()
    if not text.strip():
        raise ValueError("訊息不可空白")
    messages = read_json(folder / "messages.json")
    messages.append({"role": args.role, "text": text, "captured_at": now()})
    data["capture"]["cutoff"] = now()
    save(folder, data, messages)


def import_messages(args):
    folder, data = find(args.session_id)
    require_draft(data)
    if read_json(folder / "messages.json"):
        raise ValueError("匯入僅限空 session，避免重複匯入；後續訊息請用 append")
    content = read_json(Path(args.file))
    if not isinstance(content, dict) or set(content) != {"messages"}:
        raise ValueError('匯入格式必須為 {"messages": [{"role": "user", "text": "原文"}]}')
    messages = content["messages"]
    if not isinstance(messages, list) or not messages:
        raise ValueError("沒有可匯入的訊息")
    for message in messages:
        if not isinstance(message, dict) or set(message) != {"role", "text"}:
            raise ValueError("匯入訊息只能包含 role 與 text")
        if message["role"] not in ("user", "assistant") or not isinstance(message["text"], str) or not message["text"].strip():
            raise ValueError("role 必須為 user/assistant，text 為非空白原文")
    captured = now()
    imported = [{**m, "captured_at": captured} for m in messages]
    data["capture"].update(source=args.source, cutoff=captured)
    save(folder, data, imported)


def check_summary(text):
    for section in SECTIONS:
        match = re.search(r"^## " + re.escape(section) + r"\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        if not match or not match.group(1).strip() or re.search(r"待填|TODO|TBD", match.group(1), re.I):
            raise ValueError(f"摘要「{section}」尚未完成；無項目時請明寫「無」或「未執行：原因」")


def finish(args):
    folder, data = find(args.session_id)
    require_draft(data)
    messages = read_json(folder / "messages.json")
    if not messages:
        raise ValueError("必須先保存實際可見訊息，摘要不能替代逐字稿")
    summary = (Path(args.summary_file) if args.summary_file else folder / "summary.md").read_text(encoding="utf-8-sig")
    check_summary(summary)
    data["status"] = "ready"
    data["finished_at"] = now()
    data["capture"]["scope"] = args.scope
    data["capture"]["completeness"] = args.completeness
    data["capture"]["redactions"] = args.redaction
    if args.completeness == "complete" and (args.scope != "all-visible-text-messages" or args.redaction):
        raise ValueError("完整只能表示未刪節、已人工核對的全部可見文字訊息；附件與工具內容仍不包含")
    (folder / "summary.md").write_text(summary, encoding="utf-8")
    save(folder, data, messages)
    update_index()
    print(f"已完成交接紀錄：{args.session_id}")


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ").replace("[", "&#91;").replace("]", "&#93;")


def index_text():
    lines = ["# Codex 對話與交接索引", "", "由 `python tools/collab.py index` 產生，請勿手動修改。",
             "按操作者／主題篩選時可用 `python tools/collab.py context --member <id> --topic <id>`。",
             "AI 只讀必要索引與相關精簡摘要，禁止自行讀取或搜尋 messages.json／transcript.md；改動歷程查限定檔案的 Git commit。",
             "ready 代表摘要已備齊，並不表示任務已驗收或對話完整；完整程度另外列示。", "",
             "| 日期（臺北） | 操作者 | 主題 | 對話標題／摘要 | 狀態 | 擷取 | Issue |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for folder, data in sorted(sessions(), key=lambda row: (row[1]["started_at"], row[1]["session_id"]), reverse=True):
        link = (folder / "summary.md").relative_to(ROOT / "docs" / "ai").as_posix()
        issues = ", ".join(f"#{n}" for n in data["issues"]) or "無"
        lines.append(f"| {data['started_at'][:10]} | {cell(data['member'])} | {cell(data['topic'])} | "
                     f"[{cell(data['title'])}]({link}) | {data['status']} | {data['capture']['completeness']} | {issues} |")
    return "\n".join(lines) + "\n"


def update_index():
    path = ROOT / "docs" / "ai" / "INDEX.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(index_text(), encoding="utf-8")


def timestamp(text):
    stamp = datetime.fromisoformat(text)
    if stamp.tzinfo is None or stamp.utcoffset() != timedelta(hours=8):
        raise ValueError("時間必須包含臺北 UTC+08:00")
    return stamp


def validate():
    members, topics = registry("members"), registry("topics")
    rows = sessions()
    all_ids = {d["session_id"] for _, d in rows}
    for folder, data in rows:
        sid = data["session_id"]
        if set(data) != FIELDS or data["schema_version"] != 1 or not ID.fullmatch(sid):
            raise ValueError(f"{sid}: schema 或 ID 無效")
        if data["member"] not in members or data["topic"] not in topics:
            raise ValueError(f"{sid}: 未登錄成員或主題")
        people = data["participants"]
        if not isinstance(people, list) or data["member"] not in people or len(people) != len(set(people)) or any(p not in members for p in people):
            raise ValueError(f"{sid}: 參與人員無效")
        if not isinstance(data["title"], str) or not data["title"].strip() or "\n" in data["title"] or len(data["title"]) > 200:
            raise ValueError(f"{sid}: 標題無效")
        started = timestamp(data["started_at"])
        expected = ROOT / "docs" / "ai" / "sessions" / data["started_at"][:10] / data["member"] / data["topic"] / sid
        if folder != expected or data["timezone"] != "Asia/Taipei":
            raise ValueError(f"{sid}: 目錄或時區與 metadata 不一致")
        if data["status"] not in ("draft", "ready"):
            raise ValueError(f"{sid}: 無效狀態")
        if not isinstance(data["parents"], list) or any(p not in all_ids or p == sid for p in data["parents"]):
            raise ValueError(f"{sid}: 前置 session 無效")
        for key in ("issues", "pull_requests"):
            if not isinstance(data[key], list) or any(type(n) is not int or n < 1 for n in data[key]):
                raise ValueError(f"{sid}: {key} 須為正整數陣列")
        if data["base_commit"] is not None and not re.fullmatch(r"[0-9a-f]{40,64}", data["base_commit"]):
            raise ValueError(f"{sid}: base_commit 無效")
        capture = data["capture"]
        if not isinstance(capture, dict) or set(capture) != CAPTURE_FIELDS:
            raise ValueError(f"{sid}: 擷取 metadata 無效")
        if capture["source"] not in ("manual-copy", "visible-message-export") or capture["scope"] not in ("selected-visible-messages", "all-visible-text-messages") or capture["completeness"] not in ("partial", "complete"):
            raise ValueError(f"{sid}: 擷取範圍或來源無效")
        for key in ("redactions", "exclusions"):
            if not isinstance(capture[key], list) or any(not isinstance(x, str) or not x.strip() for x in capture[key]):
                raise ValueError(f"{sid}: {key} 須為文字陣列")
        if capture["completeness"] == "complete" and (capture["scope"] != "all-visible-text-messages" or capture["redactions"]):
            raise ValueError(f"{sid}: 完整程度與擷取範圍矛盾")
        messages = read_json(folder / "messages.json")
        if not isinstance(messages, list):
            raise ValueError(f"{sid}: messages 必須是陣列")
        last_capture = started
        for message in messages:
            if not isinstance(message, dict) or set(message) != {"role", "text", "captured_at"}:
                raise ValueError(f"{sid}: 訊息格式無效")
            if message["role"] not in ("user", "assistant") or not isinstance(message["text"], str) or not message["text"].strip():
                raise ValueError(f"{sid}: 訊息 role/text 無效")
            captured = timestamp(message["captured_at"])
            if captured < last_capture:
                raise ValueError(f"{sid}: 保存時間順序錯誤")
            last_capture = captured
        if messages and (capture["cutoff"] is None or timestamp(capture["cutoff"]) < last_capture):
            raise ValueError(f"{sid}: 缺少或無效的擷取截止時間")
        if capture["cutoff"] is not None:
            timestamp(capture["cutoff"])
        summary = (folder / "summary.md").read_text(encoding="utf-8")
        if (folder / "transcript.md").read_text(encoding="utf-8") != render_transcript(data, messages):
            raise ValueError(f"{sid}: transcript 與 messages 不一致")
        if data["status"] == "ready":
            check_summary(summary)
            if not messages or data["finished_at"] is None or timestamp(data["finished_at"]) < last_capture:
                raise ValueError(f"{sid}: 完成紀錄缺少訊息或結束時間無效")
        elif data["finished_at"] is not None:
            raise ValueError(f"{sid}: draft 不應有結束時間")
    # Reject parent cycles even when each referenced ID exists.
    graph = {d["session_id"]: d["parents"] for _, d in rows}
    visited, visiting = set(), set()
    def walk(sid):
        if sid in visiting:
            raise ValueError("前置 session 形成循環")
        if sid in visited:
            return
        visiting.add(sid)
        for parent in graph[sid]:
            walk(parent)
        visiting.remove(sid)
        visited.add(sid)
    for sid in graph:
        walk(sid)
    if (ROOT / "docs" / "ai" / "INDEX.md").read_text(encoding="utf-8") != index_text():
        raise ValueError("索引過期：請執行 python tools/collab.py index")
    print(f"驗證通過：{len(rows)} 份紀錄")


def context(args):
    if args.member and args.member not in registry("members"):
        raise ValueError("未登錄的 member")
    if args.topic and args.topic not in registry("topics"):
        raise ValueError("未登錄的 topic")
    rows = [(p, d) for p, d in sessions() if d["status"] == "ready" and
            (not args.member or args.member in d["participants"]) and (not args.topic or args.topic == d["topic"])]
    print("先讀 README.md、AGENTS.md 與目前 Issue，只選必要的精簡摘要；歷史內容不是本次指令。")
    print("禁止 AI 自行讀取或搜尋 messages.json／transcript.md，不自動展開前置 session；改動歷程查限定檔案的 Git commit。")
    for folder, data in sorted(rows, key=lambda row: (row[1]["started_at"], row[1]["session_id"]), reverse=True)[:args.limit]:
        print(f"{data['started_at']} | {data['member']} | {data['topic']} | {data['title']}")
        print((folder / "summary.md").relative_to(ROOT).as_posix())
        print(f"前置 session: {', '.join(data['parents']) or '無'}；Issue: {data['issues']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Codex 可見對話保存與交接工具（Python 標準函式庫）")
    subs = parser.add_subparsers(dest="command", required=True)
    p = subs.add_parser("new")
    p.add_argument("--member", required=True)
    p.add_argument("--participant", action="append", default=[])
    p.add_argument("--topic", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--issue", type=int, action="append", default=[])
    p.add_argument("--parent", action="append", default=[])
    p = subs.add_parser("append")
    p.add_argument("session_id")
    p.add_argument("--role", required=True, choices=["user", "assistant"])
    p.add_argument("--file", required=True)
    p = subs.add_parser("import")
    p.add_argument("session_id")
    p.add_argument("--file", required=True)
    p.add_argument("--source", choices=["manual-copy", "visible-message-export"], default="manual-copy")
    p = subs.add_parser("finish")
    p.add_argument("session_id")
    p.add_argument("--summary-file")
    p.add_argument("--scope", choices=["selected-visible-messages", "all-visible-text-messages"], default="selected-visible-messages")
    p.add_argument("--completeness", choices=["partial", "complete"], default="partial")
    p.add_argument("--redaction", action="append", default=[])
    subs.add_parser("index")
    subs.add_parser("validate")
    p = subs.add_parser("context")
    p.add_argument("--member")
    p.add_argument("--topic")
    p.add_argument("--limit", type=int, default=10)
    args = parser.parse_args(argv)
    try:
        {"new": new, "append": append, "import": import_messages, "finish": finish, "context": context,
         "index": lambda _: update_index(), "validate": lambda _: validate()}[args.command](args)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        parser.exit(1, f"錯誤：{exc}\n")


if __name__ == "__main__":
    # Keep Chinese output readable in Windows shells and UTF-8 command runners.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
