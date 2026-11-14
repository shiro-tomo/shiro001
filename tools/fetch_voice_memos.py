#!/usr/bin/env python3
"""Chatwork マイチャットから【音声メモ】を取得して Markdown で出力する。

使い方:
    CHATWORK_TOKEN=xxxx python3 tools/fetch_voice_memos.py [--days N] [--room ROOM_ID]

※ API の仕様上、取得対象は直近 100 件のメッセージ。
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.chatwork.com/v2"
MARK = "【音声メモ】"
JST = timezone(timedelta(hours=9))


def get(path, token):
    req = urllib.request.Request(API + path, headers={"X-ChatWorkToken": token})
    with urllib.request.urlopen(req) as r:
        data = r.read()
    return json.loads(data) if data else []


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=None, help="直近 N 日分のみ")
    p.add_argument("--room", type=int, default=None, help="room_id（省略時はマイチャット）")
    a = p.parse_args()

    token = os.environ.get("CHATWORK_TOKEN", "dummy")  # プロキシ注入環境では dummy で可
    room = a.room or get("/me", token)["room_id"]
    msgs = get(f"/rooms/{room}/messages?force=1", token)

    since = time.time() - a.days * 86400 if a.days else 0
    memos = [m for m in msgs if m["body"].lstrip().startswith(MARK) and m["send_time"] >= since]

    print(f"# 音声メモ一覧（{len(memos)} 件）\n")
    for m in memos:
        ts = datetime.fromtimestamp(m["send_time"], JST).strftime("%Y/%m/%d %H:%M")
        lines = m["body"].strip().splitlines()[1:]
        body = "\n".join(l for l in lines if not l.startswith("送信日時")).strip()
        print(f"## {ts}\n\n{body}\n")


if __name__ == "__main__":
    sys.exit(main())
