#!/usr/bin/env python3
"""空き時間から返信に書く候補枠を選ぶ。

gwscli calendar suggest_time は「空いている塊」（例 10:00〜15:00）を返すので、
会議の長さで切り、日をまたいで散らし、午前と午後を交互に選ぶ。
祝日（祝日カレンダーで説明が「祝日」のもの）と、仮押さえで埋めた時間は除く。

出力: JSON {"self": 自分のアドレス, "slots": [{"start","end","label"}...]}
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

WD = "月火水木金土日"


def gw(*args):
    out = subprocess.run([GW, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if out.returncode != 0:
        sys.exit(f"gwscli {' '.join(args[:2])} が失敗しました: {out.stderr.strip()[:300]}")
    return json.loads(out.stdout or "{}")


def calendars():
    cals = gw("calendar", "list_calendars").get("calendars", [])
    own = next((c["id"] for c in cals if "@" in c["id"] and "#" not in c["id"]
                and "group.calendar.google.com" not in c["id"]), None)
    hol = next((c["id"] for c in cals if "#holiday@" in c["id"]), None)
    if not own:
        sys.exit("自分のカレンダーが list_calendars に見つかりません")
    return own, hol


def holidays(hol_id, start, end):
    if not hol_id:
        return set()
    ev = gw("calendar", "list_events", f"--calendarId={hol_id}",
            f"--startTime={start:%Y-%m-%dT00:00:00}", f"--endTime={end:%Y-%m-%dT00:00:00}",
            "--pageSize=100").get("events", [])
    return {e["start"].get("date") for e in ev
            if (e.get("description") or "").startswith("祝日")}


def emit(a, data):
    text = json.dumps(data, ensure_ascii=False, indent=1)
    if a.out:  # hold.py create --slots に渡すファイル（シェルのリダイレクトを使わずに済む）
        state_file(a.out).write_text(text)
    print(text)


def label(s, e):
    return f"{s.month}/{s.day}({WD[s.weekday()]}) {s:%H:%M}-{e:%H:%M}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--duration", type=int, default=60, help="会議の長さ（分）")
    p.add_argument("--count", type=int, default=3, help="候補の数")
    p.add_argument("--from-date", help="探し始める日 YYYY-MM-DD（既定: 明日）")
    p.add_argument("--to-date", help="探し終える日 YYYY-MM-DD（含む。既定: 開始から 14 日）")
    p.add_argument("--start-hour", default="10:00")
    p.add_argument("--end-hour", default="18:00")
    p.add_argument("--step", type=int, default=30, help="開始時刻のきざみ（分）")
    p.add_argument("--avoid", default="12:00-13:00", help="候補に重ねない時間帯（昼休み等。空文字で無効）")
    p.add_argument("--out", help="結果を状態のフォルダに書くファイル名（slots*.json。hold.py create --slots に渡す）")
    p.add_argument("--lead-days", type=int, default=1, help="今日から何日後を最初の候補にするか")
    p.add_argument("--horizon-days", type=int, default=14, help="何日先まで探すか")
    # 設定ファイルの値を既定にする（引数が優先）
    cfg = pathlib.Path(os.environ.get("SAD_CONFIG", "~/.config/schedule-autodraft/config.json")).expanduser()
    if cfg.exists():
        c = json.loads(cfg.read_text())
        p.set_defaults(**{k: c[k] for k in ("duration", "count", "start_hour", "end_hour", "avoid",
                                             "step", "lead_days", "horizon_days") if k in c})
    a = p.parse_args()

    today = dt.date.today()
    d0 = dt.date.fromisoformat(a.from_date) if a.from_date else today + dt.timedelta(days=a.lead_days)
    d1 = dt.date.fromisoformat(a.to_date) if a.to_date else d0 + dt.timedelta(days=a.horizon_days - 1)
    end_excl = d1 + dt.timedelta(days=1)

    own, hol_id = calendars()
    hol = holidays(hol_id, d0, end_excl)
    prefs = {"startHour": a.start_hour, "endHour": a.end_hour,
             "excludeWeekends": True, "pageSize": 50}
    res = gw("calendar", "suggest_time", f"--attendeeEmails={own}",
             f"--startTime={d0:%Y-%m-%dT00:00:00}", f"--endTime={end_excl:%Y-%m-%dT00:00:00}",
             f"--durationMinutes={a.duration}", f"--preferences={json.dumps(prefs)}")

    dur = dt.timedelta(minutes=a.duration)
    by_day = {}
    for w in res.get("timeSlots", []):
        ws = dt.datetime.fromisoformat(w["startTime"])
        we = dt.datetime.fromisoformat(w["endTime"])
        # suggest_time は endTime を過ぎた日の空きも返すことがある（実測）ので、日付で絞り直す
        if not (d0 <= ws.date() <= d1) or ws.weekday() >= 5 or ws.date().isoformat() in hol:
            continue
        # きざみに揃えた開始時刻を並べる
        m = (ws.minute + a.step - 1) // a.step * a.step
        s = ws.replace(minute=0, second=0) + dt.timedelta(minutes=m)
        while s + dur <= we:
            if a.avoid:
                h0, h1 = a.avoid.split("-")
                av0 = s.replace(hour=int(h0[:2]), minute=int(h0[3:5]))
                av1 = s.replace(hour=int(h1[:2]), minute=int(h1[3:5]))
                if s < av1 and s + dur > av0:
                    s += dt.timedelta(minutes=a.step)
                    continue
            by_day.setdefault(s.date(), []).append(s)
            s += dt.timedelta(minutes=a.step)

    days = sorted(by_day)
    if not days:
        emit(a, {"self": own, "slots": []})
        return
    # 日を散らす: 候補日の列から等間隔に選ぶ
    n = min(a.count, len(days))
    idx = sorted({round(i * (len(days) - 1) / max(n - 1, 1)) for i in range(n)})
    for i in days:
        if len(idx) >= n:
            break
        j = days.index(i)
        if j not in idx:
            idx.append(j)
    picked = []
    for k, j in enumerate(sorted(idx)[:n]):
        starts = by_day[days[j]]
        want_pm = k % 2 == 1  # 午前と午後を交互に
        pool = [s for s in starts if (s.hour >= 13) == want_pm] or starts
        # 午前は 10 時台、午後は 14 時台に近い時刻を選ぶ
        target = 14 if want_pm else 10
        s = min(pool, key=lambda x: (abs(x.hour + x.minute / 60 - target), x))
        picked.append({"start": s.isoformat(), "end": (s + dur).isoformat(), "label": label(s, s + dur)})
    emit(a, {"self": own, "slots": picked})


if __name__ == "__main__":
    main()
