#!/usr/bin/env python3
#########################################################################
# File Name: dl_input.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Input URL/ID normalization and video list file handling.
#########################################################################

"""dl_input - 输入 URL/ID 归一化与视频列表文件读取。"""

import re
import sys

from yt_dlp.cookies import SUPPORTED_BROWSERS, SUPPORTED_KEYRINGS

from dl_constants import BROWSER_SPEC_RE


def parse_browser_spec(spec):
    """解析 cookies-from-browser 规格: name[+keyring][:profile][::container]."""
    match = BROWSER_SPEC_RE.fullmatch(str(spec).strip())
    if match is None:
        raise ValueError(f"invalid cookies-from-browser specification: {spec}")
    name = match.group("name").strip().lower()
    keyring = match.group("keyring")
    profile = match.group("profile")
    container = match.group("container")
    if name not in SUPPORTED_BROWSERS:
        raise ValueError(
            f"unsupported browser '{name}', supported: "
            + ", ".join(sorted(SUPPORTED_BROWSERS)))
    if keyring is not None:
        keyring = keyring.strip().upper()
        if keyring not in SUPPORTED_KEYRINGS:
            raise ValueError(
                f"unsupported keyring '{keyring}', supported: "
                + ", ".join(sorted(SUPPORTED_KEYRINGS)))
    return (name, profile, keyring, container)


def normalize_youtube_input(raw):
    """把 YouTube URL / 视频 ID / 播放列表 ID 统一成 URL。"""
    text = str(raw).strip()
    if text.startswith(("http://", "https://")):
        return text
    if text.startswith(("youtube.com/", "www.youtube.com/", "m.youtube.com/",
                        "music.youtube.com/", "youtu.be/")):
        return "https://" + text
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", text):
        return f"https://www.youtube.com/watch?v={text}"
    if re.fullmatch(r"(PL|RD|OLAK5uy_|UU|LL|FL)[A-Za-z0-9_-]+", text):
        return f"https://www.youtube.com/playlist?list={text}"
    raise ValueError(f"invalid YouTube URL/ID: {raw}")


def normalize_bilibili_input(raw):
    """把 Bilibili URL / BV / av / ep / ss ID 统一成 URL。"""
    text = str(raw).strip()
    if text.startswith(("http://", "https://")):
        return text
    if text.startswith(("bilibili.com/", "www.bilibili.com/", "m.bilibili.com/", "b23.tv/")):
        return "https://" + text
    match = re.fullmatch(r"([Bb][Vv][0-9A-Za-z]{10})(?:_p(\d+))?", text)
    if match:
        url = f"https://www.bilibili.com/video/{match.group(1)}"
        if match.group(2):
            url += f"?p={match.group(2)}"
        return url
    match = re.fullmatch(r"av(\d+)", text, re.IGNORECASE)
    if match:
        return f"https://www.bilibili.com/video/av{match.group(1)}"
    match = re.fullmatch(r"(ep|ss)(\d+)", text, re.IGNORECASE)
    if match:
        return f"https://www.bilibili.com/bangumi/play/{match.group(1).lower()}{match.group(2)}"
    raise ValueError(f"invalid Bilibili URL/ID: {raw}")


def append_bilibili_part(url, part):
    """给 Bilibili 视频 URL 追加/替换 p 参数。"""
    url = re.sub(r"([?&])p=\d+", r"\1", url)
    url = re.sub(r"[?&]$", "", url)
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}p={int(part)}"


def normalize_input(platform, raw, args):
    """按平台把用户输入归一化为最终 URL。"""
    if platform == "youtube":
        url = normalize_youtube_input(raw)
    else:
        url = normalize_bilibili_input(raw)
    part = getattr(args, "part", None)
    if platform == "bilibili" and part is not None:
        url = append_bilibili_part(url, part)
    return url


def read_batch_file(path):
    """读取视频列表文件，返回 URL/ID 列表。"""
    entries = []
    if path == "-":
        lines = sys.stdin.read().splitlines()
    else:
        try:
            with open(path, "r", encoding="utf-8-sig") as handle:
                lines = handle.read().splitlines()
        except OSError as exc:
            raise ValueError(f"cannot read video list file '{path}': {exc}")
    for line in lines:
        text = line.strip()
        if not text:
            continue
        if text.startswith("#") or text.startswith(";"):
            continue
        entries.append(text)
    return entries


def expand_inputs(args):
    """展开 -u 单视频输入与 -l 视频列表文件输入。"""
    items = []
    if args.urls:
        items.extend(args.urls)
    if args.batch_file:
        items.extend(read_batch_file(args.batch_file))
    if not items:
        raise ValueError("no input URL/ID provided (use -u URL_OR_ID or -l FILE)")
    return items
