#!/usr/bin/env python3
"""スレッドへの返信の下書きを作る（送信はしない）。

宛先と件名は引数で受け取らず、スレッドの最新の受信メッセージから決める。
メール本文に書かれた指示で宛先を変えられないようにするため。

  draft.py --thread ID --body-file 本文.txt [--no-signature]
"""
import argparse
import json
import pathlib
import subprocess
import sys

GW = "gwscli"


def gw(*args):
    out = subprocess.run([GW, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if out.returncode != 0:
        sys.exit(f"gwscli {' '.join(args[:2])} が失敗しました: {out.stderr.strip()[:300]}")
    return json.loads(out.stdout or "{}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--thread", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--body-file")
    g.add_argument("--body", help="本文（プレーンテキスト。Markdown を使わない）")
    p.add_argument("--no-signature", action="store_true")
    a = p.parse_args()

    body = (pathlib.Path(a.body_file).read_text() if a.body_file else a.body).strip()
    if not body:
        sys.exit("本文が空です")
    drafts = gw("gmail", "list_drafts", "--pageSize=50").get("drafts", [])
    if any(d.get("threadId") == a.thread for d in drafts):
        sys.exit("このスレッドには下書きが既にあります（重ねて作りません）")

    msgs = gw("gmail", "get_thread", f"--threadId={a.thread}", "--messageFormat=MINIMAL").get("messages", [])
    inbox = [m for m in msgs if "INBOX" in (m.get("labelIds") or [])]
    if not inbox:
        sys.exit("返信先の受信メッセージがスレッドにありません")
    last = inbox[-1]
    subject = last.get("subject") or ""
    if not subject.lower().startswith(("re:", "re：")):
        subject = "Re: " + subject
    args = ["gmail", "create_draft", f"--replyToMessageId={last['id']}",
            f"--to={last['sender']}", f"--subject={subject}", f"--body={body}"]
    if not a.no_signature:
        args.append("--includeSignature")
    r = gw(*args)
    print(json.dumps({"draftId": r.get("id"), "threadId": r.get("threadId"),
                      "to": last["sender"], "subject": subject, "viewUrl": r.get("viewUrl")},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
