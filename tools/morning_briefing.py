#!/usr/bin/env python3
"""朝のブリーフィング（経済・AI/テック）の素材集めと LINE 送信。

毎朝の定期タスク（Claude のセッション）がこの順に使う:

  python3 tools/morning_briefing.py collect > items.md   # 各ソースの新着見出しを集める
  （Claude が tools/morning_briefing_guide.md に沿って 10 分で読める本文を書く）
  LINE_TO=Uxxxx python3 tools/morning_briefing.py send briefing.txt

ソース: 日経（wor.jp 経由の見出し RSS）、Google ニュース（読売・NHK・ロイター・
Bloomberg・東洋経済など）、ITmedia AI+、YouTube（テレ東BIZ ほか）。
"""
import argparse
import datetime as dt
import email.utils
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET

JST = dt.timezone(dt.timedelta(hours=9))
GN = "https://news.google.com/rss/{}hl=ja&gl=JP&ceid=JP:ja"

# (ジャンル, 表示名, URL, 最大件数)
SOURCES = [
    ("経済", "日経 経済", "https://assets.wor.jp/rss/rdf/nikkei/economy.rdf", 12),
    ("経済", "日経 マーケット", "https://assets.wor.jp/rss/rdf/nikkei/markets.rdf", 12),
    ("経済", "日経 ビジネス", "https://assets.wor.jp/rss/rdf/nikkei/business.rdf", 10),
    ("経済", "Googleニュース ビジネス", GN.format("headlines/section/topic/BUSINESS?"), 15),
    ("AI・テック", "日経 テック", "https://assets.wor.jp/rss/rdf/nikkei/technology.rdf", 10),
    ("AI・テック", "ITmedia AI+", "https://rss.itmedia.co.jp/rss/2.0/aiplus.xml", 10),
    ("AI・テック", "Googleニュース テクノロジー", GN.format("headlines/section/topic/TECHNOLOGY?"), 12),
    ("AI・テック", "Googleニュース 生成AI", GN.format("search?q=%E7%94%9F%E6%88%90AI+when:1d&"), 10),
]
YOUTUBE = [
    ("経済", "テレ東BIZ ダイジェスト", "UCkKVQ_GNjd8FbAuT6xDcWgg", 5),
    ("AI・テック", "AI大学", "UCXo1SsIDZ_dke2Nr1r3qk6w", 2),
    ("AI・テック", "チャエン【AI研究所】", "UC9buL3Iph_f7AZxdzmiBL8Q", 2),
    ("AI・テック", "Fireship", "UCsBjURrPoezykLs9EqgamOA", 2),
]


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _child(el, name):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _text(el, *names):
    for n in names:
        c = _child(el, n)
        if c is not None:
            if n == "link" and c.get("href"):
                return c.get("href")
            if c.text:
                return c.text.strip()
    return ""


def _date(s):
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = email.utils.parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None
    return d if d.tzinfo else d.replace(tzinfo=JST)


def parse_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (morning-briefing)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    items = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        vid = _text(el, "videoId")
        items.append({
            "title": _text(el, "title"),
            "url": f"https://youtu.be/{vid}" if vid else _text(el, "link"),
            "date": _date(_text(el, "published", "pubDate", "date", "updated")),
        })
    return items


def collect(hours):
    since = dt.datetime.now(JST) - dt.timedelta(hours=hours)
    jobs = [(g, n, u, k, False) for g, n, u, k in SOURCES] + [
        (g, n, f"https://www.youtube.com/feeds/videos.xml?channel_id={c}", k, True)
        for g, n, c, k in YOUTUBE
    ]
    out = []
    for genre, name, url, limit, is_video in jobs:
        try:
            items = parse_feed(url)
        except Exception as ex:  # 1ソースの失敗で全体を止めない
            out.append({"genre": genre, "source": name, "error": f"{ex.__class__.__name__}: {ex}"})
            continue
        items = [i for i in items if i["date"] is None or i["date"] >= since]
        if is_video:
            items = [i for i in items if "#shorts" not in i["title"].lower()]
        items.sort(key=lambda i: i["date"] or since, reverse=True)
        out.append({"genre": genre, "source": name, "video": is_video, "items": items[:limit]})
    return out


def to_markdown(data):
    lines = [f"# 朝のブリーフィング素材 {dt.datetime.now(JST):%Y-%m-%d %H:%M} JST"]
    for genre in ("経済", "AI・テック"):
        lines.append(f"\n## {genre}")
        for s in (d for d in data if d["genre"] == genre):
            kind = "動画" if s.get("video") else "記事"
            lines.append(f"\n### {s['source']}（{kind}）")
            if "error" in s:
                lines.append(f"- 取得エラー: {s['error']}")
                continue
            if not s["items"]:
                lines.append("- 新着なし")
            for i in s["items"]:
                t = i["date"].astimezone(JST).strftime("%m/%d %H:%M") if i["date"] else "--"
                lines.append(f"- [{t}] {i['title']} <{i['url']}>")
    return "\n".join(lines)


def send(path):
    text = open(path, encoding="utf-8").read().strip()
    if not text:
        sys.exit("本文が空です")
    to = os.environ.get("LINE_TO") or sys.exit("LINE_TO が未設定です")
    token = os.environ.get("LINE_TOKEN", "dummy")  # クラウドではプロキシが差し替え
    req = urllib.request.Request(
        "https://api.line.me/v2/bot/message/push",
        data=json.dumps({"to": to, "messages": [{"type": "text", "text": text[:4900]}]}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        print("LINE push:", r.status, f"({len(text)}文字)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="各ソースの新着見出しを Markdown で出力")
    c.add_argument("--hours", type=int, default=26)
    s = sub.add_parser("send", help="テキストファイルの内容を LINE に送信")
    s.add_argument("file")
    a = ap.parse_args()
    if a.cmd == "collect":
        print(to_markdown(collect(a.hours)))
    else:
        send(a.file)


if __name__ == "__main__":
    main()
