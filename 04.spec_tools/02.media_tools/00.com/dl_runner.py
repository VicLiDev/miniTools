#!/usr/bin/env python3
#########################################################################
# File Name: dl_runner.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Per-input list and download execution logic.
#########################################################################

"""dl_runner - 单个输入的格式列表与下载执行流程。"""

import sys
import time

from dl_display import (
    extract_result_paths,
    print_dry_run_result,
    print_formats,
    print_playlist_entries,
)
import yt_dlp

from dl_constants import DEFAULT_FIELDS
from dl_input import normalize_input
from dl_ydl import (
    QuietYoutubeDL,
    build_format_expr,
    choose_merge_format,
    prepare_opts,
)


def run_list(platform, raw, args):
    """处理单个输入的列表请求。"""
    url = normalize_input(platform, raw, args)
    fields = list(DEFAULT_FIELDS)
    opts = prepare_opts(platform, url, args, for_list=True)
    opts["extract_flat"] = "in_playlist"
    with QuietYoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        return True
    if info.get("entries") or info.get("_type") == "playlist":
        print_playlist_entries(platform, url, info, args)
    else:
        print_formats(info, fields)
    return True


def run_download(platform, raw, args, output_dir):
    """处理单个输入的下载请求。"""
    url = normalize_input(platform, raw, args)
    opts = prepare_opts(platform, url, args)
    if args.format_selector:
        fmt_expr = args.format_selector
    else:
        fmt_expr = build_format_expr(
            platform, args.resolution, args.vcodec, args.acodec)
    opts["format"] = fmt_expr
    merge_format = choose_merge_format(
        platform, args.vcodec, args.acodec)
    if merge_format:
        opts["merge_output_format"] = merge_format
    opts["paths"] = {"home": output_dir}
    opts["outtmpl"] = {"default": "%(title)s [%(id)s].%(ext)s"}
    opts["noprogress"] = True
    if args.dry_run:
        opts["simulate"] = True
    attempts = 1 if args.dry_run else max(1, args.retry_all)
    last_exc = None
    for attempt in range(1, attempts + 1):
        try:
            with QuietYoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if not info:
                    return True
                if args.dry_run:
                    print_dry_run_result(info, ydl)
                    return True
                paths = extract_result_paths(info, ydl)
                if not paths:
                    print(f"[done] {info.get('title') or '-'}")
                for path in paths:
                    print(f"[done] {path}")
            return True
        except yt_dlp.utils.DownloadError as exc:
            last_exc = exc
            if attempt >= attempts:
                break
            message = str(exc).replace("ERROR: ", "").strip()
            sys.stderr.write(
                f"warning: [{raw}] download failed "
                f"(attempt {attempt}/{attempts}), retrying: {message}\n")
            time.sleep(args.retry_interval)
    raise last_exc
