#!/usr/bin/env python3
"""日程調整が必要そうなメールを拾う（1 段目: キーワードで粗く拾う）。

受信箱の新着からキーワードで候補を拾い、次のものを外して JSON で出す。
- 最新のメッセージが受信箱に無い（自分が返信済み）
- そのスレッドに下書きが既にある
- そのスレッドの仮押さえが既にある
- 前回見たときから新しいメッセージが来ていない（seen に記録済み）
2 段目（本文を読んで型を決める）はエージェントが行う。

  scan.py [--days 3] [--query-extra '...'] [--limit 10]
  scan.py mark --thread ID --kind 型 [--note メモ]   # 見た印を付ける（型: 下書き済み・対象外 など）
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys

GW = "gwscli"
STATE = pathlib.Path(os.environ.get("SAD_STATE_DIR", "~/.local/state/schedule-autodraft")).expanduser()
SEEN = STATE / "seen.json"

# 日本語と英語のシグナル。広めに拾い、2 段目で絞る。
SIGNALS = [
    "日程調整", "日程のご調整", "候補日", "候補日時", "ご都合", "ご都合のよい", "ご都合の良い",
    "お時間いただけ", "お時間をいただけ", "お時間を頂戴", "打ち合わせ", "お打ち合わせ", "打合せ", "お打合せ",
    "面談", "MTG", "ミーティング", "商談", "オンラインで", "ご面談", "日時",
    "availability", "available", "schedule a call", "schedule a meeting", "find a time",
    "time slot", "meeting", "call next week", "calendly",
]
NOISE = ("-category:promotions -category:social -category:forums -category:updates "
         "-from:noreply -from:no-reply -from:donotreply -from:notifications -from:mailer-daemon -filename:ics")


def gw(*args):
    out = subprocess.run([GW, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if out.returncode != 0:
        sys.exit(f"gwscli {' '.join(args[:2])} が失敗しました: {out.stderr.strip()[:300]}")
    return json.loads(out.stdout or "{}")


def load_seen():
    try:
        return json.loads(SEEN.read_text())
    except FileNotFoundError:
        return {}


def save_seen(d):
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = SEEN.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1))
    tmp.replace(SEEN)


def draft_threads():
    d = gw("gmail", "list_drafts", "--pageSize=50").get("drafts", [])
    return {x.get("threadId") for x in d}


def hold_threads():
    now = dt.datetime.now()
    ev = gw("calendar", "list_events", "--fullText=sadhold",
            f"--startTime={now:%Y-%m-%dT00:00:00}",
            f"--endTime={now + dt.timedelta(days=120):%Y-%m-%dT00:00:00}",
            "--pageSize=250").get("events", [])
    out = set()
    for e in ev:
        for w in (e.get("description") or "").split():
            if w.startswith("t") and len(w) > 8 and w[1:].isalnum():
                out.add(w[1:])
    return out


def scan(a):
    terms = " OR ".join(f'"{s}"' if " " in s else s for s in SIGNALS)
    q = f"in:inbox newer_than:{a.days}d {NOISE} ({terms}) {a.query_extra}".strip()
    threads = gw("gmail", "search_threads", f"--query={q}", f"--pageSize={a.limit}",
                 "--view=THREAD_VIEW_SUMMARY").get("threads", [])
    seen, drafts, holds = load_seen(), draft_threads(), hold_threads()
    out = []
    for t in threads:
        tid = t["id"]
        if tid in drafts or tid in holds:
            continue
        full = gw("gmail", "get_thread", f"--threadId={tid}").get("messages", [])
        if not full:
            continue
        last = full[-1]
        if "INBOX" not in (last.get("labelIds") or []):
            continue  # 最新が自分の返信
        if seen.get(tid, {}).get("lastMessageId") == last["id"]:
            continue
        out.append({
            "threadId": tid,
            "lastMessageId": last["id"],
            "subject": last.get("subject"),
            "from": last.get("sender"),
            "date": last.get("date"),
            "threadUrl": t.get("viewUrl"),
            # 直近 3 通の本文（引用行を除いて 2000 字まで）
            "messages": [{
                "from": m.get("sender"), "date": m.get("date"),
                "body": "\n".join(l for l in (m.get("plaintextBody") or "").splitlines()
                                  if not l.startswith(">"))[:2000],
            } for m in full[-3:]],
        })
    print(json.dumps({"query": q, "candidates": out}, ensure_ascii=False, indent=1))


def mark(a):
    seen = load_seen()
    full = gw("gmail", "get_thread", f"--threadId={a.thread}", "--messageFormat=METADATA_ONLY").get("messages", [])
    seen[a.thread] = {"lastMessageId": full[-1]["id"] if full else None, "kind": a.kind,
                      "note": a.note, "at": dt.datetime.now().isoformat(timespec="seconds")}
    save_seen(seen)
    print(json.dumps({a.thread: seen[a.thread]}, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--limit", type=int, default=15)
    p.add_argument("--query-extra", default="", help="検索語に足す条件（例 'subject:【テスト】'）")
    sp = p.add_subparsers(dest="cmd")
    m = sp.add_parser("mark")
    m.add_argument("--thread", required=True)
    m.add_argument("--kind", required=True)
    m.add_argument("--note", default="")
    a = p.parse_args()
    mark(a) if a.cmd == "mark" else scan(a)


if __name__ == "__main__":
    main()
