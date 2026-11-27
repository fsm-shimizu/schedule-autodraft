#!/usr/bin/env python3
"""候補枠の仮押さえを作る・探す・確定後に片付ける。

仮押さえは自分のカレンダーにだけ入れる（参加者を入れない・通知を出さない）。
説明欄に目印 `sadhold` とスレッドの印 `t<threadId>` を書き、
この 2 語で全文検索して、このスクリプトが作った予定だけを扱う。

  hold.py create --thread ID --who 相手 --subject 件名 --slots slots.json
  hold.py list   [--thread ID]
  hold.py confirm --thread ID --keep EVENT_ID   # 1 つを残して確定の名前に変え、残りを消す
  hold.py release --thread ID                   # そのスレッドの仮押さえをすべて消す
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys

GW = "gwscli"
STATE = pathlib.Path(os.environ.get("SAD_STATE_DIR", "~/.local/state/schedule-autodraft")).expanduser()


def state_file(name):
    """候補枠のファイルは状態のフォルダの直下の slots*.json だけに限る（任意のパスに書かせない）。"""
    if not re.fullmatch(r"slots[A-Za-z0-9_-]*\.json", name or ""):
        sys.exit("ファイル名は slots で始まる英数字の .json だけを指定できます（例 slots-abc123.json）")
    STATE.mkdir(parents=True, exist_ok=True)
    return STATE / name

MARK = "sadhold"
PREFIX = "仮押さえ｜"


NEED_OK = 3  # gwscli が利用者の確認を求めたが、答えられる端末が無かった


def gw(*args, ask=False):
    """ask=True は予定の作成・変更・削除。gwscli は書き込みの前に利用者の確認を求めることがある
    （確認の文は標準エラー、答えは標準入力）。端末で動かしたときは、確認の文を利用者に見せ、
    答えを利用者に入れてもらう。このスクリプトが代わりに答えることはしない。"""
    if not ask:
        out = subprocess.run([GW, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if out.returncode != 0:
            sys.exit(f"gwscli {' '.join(args[:2])} が失敗しました: {out.stderr.strip()[:300]}")
        return json.loads(out.stdout or "{}")
    tty = sys.stdin.isatty()
    out = subprocess.run([GW, *args], stdout=subprocess.PIPE, text=True,
                         stdin=None if tty else subprocess.DEVNULL,
                         stderr=None if tty else subprocess.PIPE)
    if out.returncode != 0:
        err = out.stderr or ""
        if not tty and "confirmation required" in err:
            print(f"gwscli {args[1]} が利用者の確認を求めました。端末で実行して答えてください"
                  "（毎回出さないようにするには、端末で 1 回「Always allow this tool」を選ぶ）", file=sys.stderr)
            sys.exit(NEED_OK)
        sys.exit(f"gwscli {' '.join(args[:2])} が失敗しました: "
                 + (err.strip()[-300:] if err else "確認で許可されなかったか、上のエラーのとおりです"))
    return json.loads(out.stdout or "{}")


def find(thread=None):
    q = MARK + (f" t{thread}" if thread else "")
    now = dt.datetime.now()
    ev = gw("calendar", "list_events", f"--fullText={q}",
            f"--startTime={now:%Y-%m-%dT00:00:00}",
            f"--endTime={now + dt.timedelta(days=120):%Y-%m-%dT00:00:00}",
            "--pageSize=100", "--orderBy=startTime").get("events", [])
    # 全文検索の取りこぼしと誤ヒットに備え、説明欄の目印で絞り直す
    return [e for e in ev if MARK in (e.get("description") or "")
            and (not thread or f"t{thread}" in (e.get("description") or ""))]


def create(a):
    slots = json.loads(state_file(a.slots).read_text())["slots"]
    exist = find(a.thread)
    if exist:
        print(json.dumps({"skipped": "このスレッドの仮押さえは既にあります",
                          "events": [short(e) for e in exist]}, ensure_ascii=False, indent=1))
        return
    made = []
    for s in slots:
        desc = (f"{a.who} さんとの日程調整の候補として仮押さえ（自動作成）。\n"
                f"件名: {a.subject}\nメール: {a.thread_url or ''}\n\n"
                f"{MARK} t{a.thread}")
        r = gw("calendar", "create_event",
               f"--summary={PREFIX}{a.who}｜{a.subject[:30]}",
               f"--startTime={s['start'][:19]}", f"--endTime={s['end'][:19]}",
               f"--description={desc}", "--colorId=8", "--notificationLevel=NONE", ask=True)
        made.append(short(r.get("event", r)))
    print(json.dumps({"created": made}, ensure_ascii=False, indent=1))


def short(e):
    return {"id": e.get("id"), "summary": e.get("summary"),
            "start": (e.get("start") or {}).get("dateTime"), "viewUrl": e.get("htmlLink") or e.get("viewUrl")}


def delete(eid):
    gw("calendar", "delete_event", f"--eventId={eid}", "--notificationLevel=NONE", ask=True)


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("create")
    c.add_argument("--thread", required=True)
    c.add_argument("--who", required=True)
    c.add_argument("--subject", required=True)
    c.add_argument("--slots", required=True)
    c.add_argument("--thread-url")
    l = sp.add_parser("list")
    l.add_argument("--thread")
    f = sp.add_parser("confirm")
    f.add_argument("--thread", required=True)
    f.add_argument("--keep", required=True)
    r = sp.add_parser("release")
    r.add_argument("--thread", required=True)
    a = p.parse_args()

    if a.cmd == "create":
        create(a)
    elif a.cmd == "list":
        print(json.dumps([short(e) for e in find(a.thread)], ensure_ascii=False, indent=1))
    elif a.cmd == "confirm":
        evs = find(a.thread)
        if a.keep not in [e["id"] for e in evs]:
            sys.exit("--keep の予定がこのスレッドの仮押さえに見つかりません")
        for e in evs:
            if e["id"] == a.keep:
                # 確定した予定は目印を外し、以後の release や重複判定の対象にしない
                gw("calendar", "update_event", f"--eventId={e['id']}",
                   f"--summary={e['summary'].replace(PREFIX, '', 1)}",
                   f"--description={(e.get('description') or '').replace(MARK, 'sadconfirmed')}",
                   "--notificationLevel=NONE", ask=True)
            else:
                delete(e["id"])
        print(json.dumps({"kept": a.keep, "deleted": [e["id"] for e in evs if e["id"] != a.keep]}, indent=1))
    elif a.cmd == "release":
        evs = find(a.thread)
        for e in evs:
            delete(e["id"])
        print(json.dumps({"deleted": [e["id"] for e in evs]}, indent=1))


if __name__ == "__main__":
    main()
