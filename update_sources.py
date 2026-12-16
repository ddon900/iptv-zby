# -*- coding: utf-8 -*-
"""
从 iptv-web (freetv) 拉取直播源，输出 CCTV + 卫视 两个分类
CCTV: CCTV-1~CCTV-17 按编号，末尾追加 CCTV5+（如果有）+ CHC 三个电影
卫视: 按拼音首字母排序
输出: zb.m3u + zb.txt
"""

import base64
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

try:
    from pypinyin import lazy_pinyin
except ImportError:
    print("[ERROR] 需要 pypinyin: pip install pypinyin")
    sys.exit(1)

# ---------- 配置 ----------
SOURCE_URL = "https://freetv.us.ci/channels.json"
OUTPUT_DIR = Path(__file__).parent
M3U_OUT = OUTPUT_DIR / "zb.m3u"
TXT_OUT = OUTPUT_DIR / "zb.txt"

# ---------- 正则 ----------
CCTV_RE = re.compile(r"^CCTV-(\d+)")          # CCTV-1 ~ CCTV-17
CCTV5PLUS_RE = re.compile(r"CCTV-?5\+", re.I)  # CCTV5+ / CCTV-5+
WEISHI_RE = re.compile(r"卫视")

# CCTV 1-17 固定顺序（编号）
CCTV_FIXED = list(range(1, 18))  # [1,2,...,17]

# CHC 三个电影固定顺序
CHC_ORDER = ["CHC家庭影院", "CHC动作电影", "CHC影迷电影"]


def fetch():
    print(f"[1/4] 拉取: {SOURCE_URL}")
    raw = requests.get(SOURCE_URL, timeout=30).json()
    print(f"      上游: total={raw.get('total')}, alive={raw.get('alive')}, updated={raw.get('updated')}")
    return raw


def classify(channels):
    """分类 + 取主URL"""
    def to_item(ch):
        urls = ch.get("alive_urls") or ch.get("urls") or []
        if not urls and ch.get("url"):
            urls = [ch["url"]]
        if not urls:
            return None
        return {
            "name": ch["name"],
            "url": urls[0],
            "logo": ch.get("logo", ""),
        }

    cctv_main = {}       # {cctv_num: item}
    cctv5plus = None
    chc_movies = {}      # {name: item}
    weishi_list = []

    for ch in channels:
        if not ch.get("alive"):
            continue
        item = to_item(ch)
        if not item:
            continue
        name = item["name"]

        # CCTV-1 ~ CCTV-17
        m = CCTV_RE.match(name)
        if m:
            num = int(m.group(1))
            if 1 <= num <= 17:
                cctv_main[num] = item
            continue

        # CCTV5+
        if CCTV5PLUS_RE.search(name):
            cctv5plus = item
            continue

        # CHC 三个电影
        if name in CHC_ORDER:
            chc_movies[name] = item
            continue

        # 卫视
        if WEISHI_RE.search(name):
            item["_pinyin"] = lazy_pinyin(name)[0] if name else "~"
            weishi_list.append(item)

    # --- 组装 CCTV 组 ---
    cctv_group = []
    for num in CCTV_FIXED:
        if num in cctv_main:
            cctv_group.append(cctv_main[num])
    if cctv5plus:
        cctv_group.append(cctv5plus)
    for chc_name in CHC_ORDER:
        if chc_name in chc_movies:
            cctv_group.append(chc_movies[chc_name])

    # --- 卫视排序 ---
    weishi_list.sort(key=lambda x: x["_pinyin"])
    for x in weishi_list:
        x.pop("_pinyin", None)

    cctv_missing = [n for n in CCTV_FIXED if n not in cctv_main]
    chc_missing = [n for n in CHC_ORDER if n not in chc_movies]

    print(f"[2/4] CCTV={len(cctv_group)} (缺: {cctv_missing}, CCTV5+={'有' if cctv5plus else '无'}, CHC缺: {chc_missing})")
    print(f"      卫视={len(weishi_list)}")
    return cctv_group, weishi_list


def write_m3u(cctv_group, weishi_list):
    """输出 zb.m3u"""
    tz = timezone(timedelta(hours=8))
    now = datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
    epg = 'x-tvg-url="https://epg.112114.xyz/pp.xml" url-tvg="https://epg.112114.xyz/pp.xml"'

    lines = [
        f"#EXTM3U {epg}",
        f"# zb 直播源 · 更新 {now} · 来源 freetv.us.ci",
        f"# CCTV {len(cctv_group)} 台 + 卫视 {len(weishi_list)} 台 = {len(cctv_group)+len(weishi_list)} 台",
        "#",
    ]

    def emit(group_title, items):
        if not items:
            return
        for ch in items:
            logo = ch["logo"] or ""
            lines.append(
                f'#EXTINF:-1 tvg-id="{ch["name"]}" tvg-name="{ch["name"]}" '
                f'tvg-logo="{logo}" group-title="{group_title}",{ch["name"]}'
            )
            lines.append(ch["url"])

    emit("央视", cctv_group)
    emit("卫视", weishi_list)

    M3U_OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"[3/4] 已生成: {M3U_OUT} ({len(cctv_group)+len(weishi_list)} 台)")


def write_txt(cctv_group, weishi_list):
    """输出 zb.txt（带分类：# 分组名 然后 名称,URL）"""
    lines = []
    tz = timezone(timedelta(hours=8))
    now = datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
    lines.append(f"# zb 直播源 · 更新 {now} · 共 {len(cctv_group)+len(weishi_list)} 台")
    lines.append(f"# 来源: https://freetv.us.ci")
    lines.append("")
    lines.append(f"# 央视（{len(cctv_group)} 台）")
    for ch in cctv_group:
        lines.append(f"{ch['name']},{ch['url']}")
    lines.append("")
    lines.append(f"# 卫视（{len(weishi_list)} 台）")
    for ch in weishi_list:
        lines.append(f"{ch['name']},{ch['url']}")
    TXT_OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"[4/4] 已生成: {TXT_OUT}（带分类）")


def main():
    try:
        raw = fetch()
        cctv_group, weishi_list = classify(raw.get("channels", []))
        write_m3u(cctv_group, weishi_list)
        write_txt(cctv_group, weishi_list)
        print("\n✅ 完成")
    except Exception as e:
        print(f"\n❌ 失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
