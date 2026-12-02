#!/usr/bin/env python3
"""朝のルーティン YouTube 新着ダイジェストを LINE に送る。

YouTube のチャンネル RSS（APIキー不要）から直近の新着動画を拾い、
LINE Messaging API の push で自分の LINE に送信する。

  python3 tools/youtube_morning_digest.py            # LINE に送信
  python3 tools/youtube_morning_digest.py --dry-run  # 送信せず本文を表示

必要なもの:
  - www.youtube.com へのアクセス
  - LINE_TO 環境変数に送信先の LINE ユーザーID
  - api.line.me の Authorization ヘッダ（クラウド環境ではプロキシが注入。
    手元で動かす場合は LINE_TOKEN 環境変数にチャネルアクセストークン）
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET

JST = dt.timezone(dt.timedelta(hours=9))
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}

ECONOMY = [
    ("テレ東BIZ ダイジェスト", "UCkKVQ_GNjd8FbAuT6xDcWgg", 3),
    ("ごけラジ", "UCgvLNoHKiwkdscftXabOu7Q", 1),
]
AI_TECH = [
    ("AI大学", "UCXo1SsIDZ_dke2Nr1r3qk6w", 1),
    ("チャエン", "UC9buL3Iph_f7AZxdzmiBL8Q", 1),
    ("Fireship", "UCsBjURrPoezykLs9EqgamOA", 1),
]


def fetch(channel_id, since):
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    with urllib.request.urlopen(url, timeout=20) as r:
        root = ET.fromstring(r.read())
    out = []
    for e in root.findall("a:entry", NS):
        title = e.find("a:title", NS).text or ""
        vid = e.find("yt:videoId", NS).text
        pub = dt.datetime.fromisoformat(e.find("a:published", NS).text)
        if pub < since or "#shorts" in title.lower():
            continue
        out.append((pub, title, f"https://youtu.be/{vid}"))
    return sorted(out, reverse=True)


def section(channels, since):
    lines = []
    for name, cid, limit in channels:
        try:
            vids = fetch(cid, since)[:limit]
        except Exception as ex:  # 1チャンネルの失敗で全体を止めない
            lines.append(f"▼{name}\n（取得エラー: {ex.__class__.__name__}）")
            continue
        if not vids:
            continue
        body = "\n".join(f"・{t}\n{u}" for _, t, u in vids)
        lines.append(f"▼{name}\n{body}")
    return lines or ["（新着なし）"]


def build(hours):
    now = dt.datetime.now(JST)
    since = now - dt.timedelta(hours=hours)
    parts = [
        f"☀️朝のYouTube {now:%m/%d}({'月火水木金土日'[now.weekday()]})",
        "",
        "■1. 経済の全体像（3〜5分）",
        *section(ECONOMY, since),
        "",
        "■2. AI・テック（倍速で1本）",
        *section(AI_TECH, since),
    ]
    text = "\n".join(parts)
    return text[:4900]  # LINE テキスト上限 5000 文字


def push(text):
    token = os.environ.get("LINE_TOKEN", "dummy")  # クラウドではプロキシが差し替え
    req = urllib.request.Request(
        "https://api.line.me/v2/bot/message/push",
        data=json.dumps({"to": os.environ["LINE_TO"], "messages": [{"type": "text", "text": text}]}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--hours", type=int, default=26, help="何時間前までの新着を拾うか")
    a = ap.parse_args()
    text = build(a.hours)
    print(text)
    if not a.dry_run:
        if not os.environ.get("LINE_TO"):
            sys.exit("LINE_TO が未設定です")
        print("LINE push:", push(text), file=sys.stderr)


if __name__ == "__main__":
    main()
