#!/usr/bin/env python3
#########################################################################
# File Name: dl_ydl.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: yt-dlp wrapper, option building and format expression logic.
#########################################################################

"""dl_ydl - yt-dlp 封装、参数构造与格式选择表达式。"""

import argparse
import json
import os
import re
import urllib.request

import yt_dlp

from dl_constants import AUDIO_CODEC_REGEX, VIDEO_CODEC_REGEX
from dl_input import parse_browser_spec
from dl_utils import (
    audio_codec_type,
    format_duration,
    print_table,
    video_codec_type,
)


def sanitize_filename(stem):
    """空格替换为 -，特殊符号替换为 _。"""
    chars = []
    for ch in stem:
        if ch.isspace():
            chars.append("-")
        elif ch.isalnum() or ch in "._-":
            chars.append(ch)
        else:
            chars.append("_")
    return "".join(chars)


class QuietYoutubeDL(yt_dlp.YoutubeDL):
    """屏蔽 Python 3.10 的 deprecated feature 提示，保持输出整洁。"""

    def deprecated_feature(self, message):
        if "Support for Python version" in message:
            return
        super().deprecated_feature(message)

    def prepare_filename(self, info_dict, dir_type="", **kwargs):
        path = super().prepare_filename(info_dict, dir_type, **kwargs)
        if not path or path == "-":
            return path
        directory, base = os.path.split(path)
        stem, ext = os.path.splitext(base)
        if not stem:
            return path
        return os.path.join(directory, sanitize_filename(stem) + ext)


def make_base_opts(args):
    """构造所有操作共用的 YoutubeDL 参数。"""
    opts = {
        "quiet": not args.verbose,
        "no_warnings": True,
        "ignoreconfig": True,
        "color": "never",
    }
    part = getattr(args, "part", None)
    if part is not None:
        opts["noplaylist"] = True
    if args.cookies_from_browser:
        opts["cookiesfrombrowser"] = parse_browser_spec(args.cookies_from_browser)
    if args.proxy:
        opts["proxy"] = args.proxy
    if args.retries is not None:
        opts["retries"] = args.retries
        opts["fragment_retries"] = args.retries
    if args.verbose:
        opts["verbose"] = True
    return opts


def build_format_expr(platform, height, vcodec, acodec):
    """按分辨率/视频编码/音频编码生成 yt-dlp format 选择表达式。"""
    hf = f"[height={height}]" if height else ""
    vf = f"[vcodec~='{VIDEO_CODEC_REGEX[vcodec]}']" if vcodec != "auto" else ""
    af = f"[acodec~='{AUDIO_CODEC_REGEX[acodec]}']" if acodec != "auto" else ""

    # avc/hevc 未指定音频编码时优先 aac，合并后可直接得到 mp4
    prefer_af = af
    if vcodec != "auto" and acodec == "auto" and vcodec in ("avc", "hevc"):
        prefer_af = f"[acodec~='{AUDIO_CODEC_REGEX['aac']}']"

    candidates = []
    if vcodec != "auto":
        candidates.append(f"bestvideo{hf}{vf}+bestaudio{prefer_af}")
        candidates.append(f"bestvideo{hf}{vf}+bestaudio")
    elif acodec != "auto":
        candidates.append(f"bestvideo{hf}+bestaudio{af}")
    candidates.append(f"bestvideo{hf}+bestaudio")

    if vcodec != "auto" or acodec != "auto":
        candidates.append(f"best{hf}{vf}{af}")
    if vcodec != "auto":
        candidates.append(f"best{hf}{vf}")
    if acodec != "auto":
        candidates.append(f"best{hf}{af}")
    candidates.append(f"best{hf}")

    result = []
    for expr in candidates:
        if expr not in result:
            result.append(expr)
    if height:
        result.append(f"best{hf}")
    else:
        result.append("best")
    return "/".join(result)


def choose_merge_format(platform, vcodec, acodec):
    """按编码自动选择合并容器。"""
    if platform == "bilibili":
        return "mp4"
    if vcodec in ("avc", "hevc"):
        return "mp4"
    if vcodec in ("vp9", "av1"):
        if acodec in ("auto", "opus", "vorbis"):
            return "webm"
        return "mkv"
    return None


def prepare_opts(platform, url, args, for_list=False):
    """补充 noplaylist 判断：下载仅处理当前视频，列表模式可展开条目。"""
    opts = make_base_opts(args)
    if for_list:
        if platform == "youtube" and "list=" in url and ("/watch" in url or "youtu.be/" in url):
            opts["noplaylist"] = True
        opts.pop("playlist_items", None)
        return opts
    opts["noplaylist"] = True
    if getattr(args, "part", None) is None:
        # 纯播放列表 URL 在 noplaylist 下仍会展开，这里限定为仅第一个条目
        opts["playlist_items"] = "1"
    else:
        opts.pop("playlist_items", None)
    return opts


def fetch_bilibili_pages(url, proxy=None):
    """通过 B 站 view 接口获取分P列表，失败返回 None。"""
    match = re.search(r"/(BV[0-9A-Za-z]{10})", url)
    if match is None:
        return None
    bvid = match.group(1)
    api = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": f"https://www.bilibili.com/video/{bvid}",
    }
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(api, headers=headers)
    try:
        with opener.open(request, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    if data.get("code") != 0 or not data.get("data"):
        return None
    payload = data["data"]
    pages = []
    for page in payload.get("pages") or []:
        pages.append({
            "page": page.get("page"),
            "part": page.get("part") or "",
            "duration": page.get("duration"),
            "cid": page.get("cid"),
        })
    return payload.get("title") or "", pages
