#!/usr/bin/env python3
#########################################################################
# File Name: dl_display.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Output rendering for format tables, summaries and playlists.
#########################################################################

"""dl_display - 格式列表、编码矩阵与播放列表/分P 输出渲染。"""

import re

from dl_constants import FIELD_HEADERS
from dl_formats import (
    format_cell,
    is_real_format,
    sort_formats,
)
from dl_input import append_bilibili_part
from dl_utils import format_duration, print_table
from dl_ydl import fetch_bilibili_pages


def print_info_header(info):
    title = info.get("title") or "-"
    vid = info.get("id") or "-"
    uploader = info.get("uploader") or info.get("channel") or "-"
    duration = format_duration(info.get("duration"))
    print(f"Title   : {title}")
    print(f"ID      : {vid}")
    print(f"Uploader: {uploader}")
    print(f"Duration: {duration}")


def print_format_table(formats, fields):
    """打印格式表格。"""
    headers = [FIELD_HEADERS[f] for f in fields]
    aligns = []
    for field in fields:
        if field in ("fps", "tbr", "size"):
            aligns.append("right")
        else:
            aligns.append("left")
    rows = []
    for fmt in sort_formats(formats):
        rows.append([format_cell(fmt, field) for field in fields])
    print_table(headers, rows, aligns)


def print_formats(info, fields):
    """输出单个视频的格式列表。"""
    print_info_header(info)
    formats = [f for f in info.get("formats") or [] if is_real_format(f)]
    if not formats:
        print("(no formats)")
        return
    print()
    print_format_table(formats, fields)


def print_playlist_entries(platform, url, info, args):
    """输出播放列表 / 分P 列表。"""
    entries = list(info.get("entries") or [])
    title = info.get("title") or ""
    base_url = re.sub(r"([?&])p=\d+", r"\1", url)
    base_url = re.sub(r"[?&]$", "", base_url)
    if platform == "bilibili":
        pages = fetch_bilibili_pages(url, args.proxy)
        if pages is not None and len(pages[1]) > 1:
            api_title, page_list = pages
            title = api_title or title
            total = len(page_list)
            rows = []
            for page in page_list:
                rows.append([
                    str(page["page"]),
                    f"p{page['page']}",
                    format_duration(page["duration"]),
                    page["part"],
                    append_bilibili_part(base_url, page["page"]),
                ])
            print(f"Playlist: {title} ({len(rows)}/{total} items)")
            print_table(["#", "ID", "DUR", "TITLE", "URL"], rows,
                        ["right", "left", "right", "left", "left"])
            return
    total = len(entries)
    rows = []
    for idx, entry in enumerate(entries, start=1):
        entry_url = entry.get("url") or ""
        entry_id = entry.get("id")
        if not entry_id and platform == "bilibili":
            part = re.search(r"[?&]p=(\d+)", entry_url)
            entry_id = f"p{part.group(1)}" if part else "-"
        entry_title = entry.get("title") or "-"
        if platform == "bilibili" and entry_title == "-":
            part = re.search(r"[?&]p=(\d+)", entry_url)
            if part:
                entry_title = f"part {part.group(1)}"
        rows.append([
            str(idx),
            str(entry_id or "-"),
            format_duration(entry.get("duration")),
            entry_title,
            entry_url or "-",
        ])
    print(f"Playlist: {title} ({len(rows)}/{total} items)")
    print_table(["#", "ID", "DUR", "TITLE", "URL"], rows,
                ["right", "left", "right", "left", "left"])


def extract_result_paths(info, ydl):
    """递归收集下载结果文件路径。"""
    paths = []
    if not info:
        return paths
    entries = info.get("entries")
    if entries:
        for entry in entries:
            paths.extend(extract_result_paths(entry, ydl))
        return paths
    downloads = info.get("requested_downloads") or []
    for item in downloads:
        path = item.get("filepath") or item.get("filename") or item.get("_filename")
        if path:
            paths.append(path)
    if not paths:
        try:
            path = ydl.prepare_filename(info)
        except Exception:
            path = None
        if path:
            paths.append(path)
    return paths


def extract_format_desc(info):
    """格式化 dry-run 的格式描述。"""
    fmt_id = info.get("format_id") or "-"
    vcodec = format_cell(info, "vcodec")
    acodec = format_cell(info, "acodec")
    ext = info.get("ext") or "-"
    res = format_cell(info, "res")
    return f"{fmt_id} [{res} {vcodec}/{acodec} {ext}]"


def print_dry_run_result(info, ydl):
    """simulate 模式下打印每个条目的选择结果与输出路径。"""
    entries = info.get("entries") if info else None
    if entries:
        for entry in entries:
            if entry:
                print_dry_run_result(entry, ydl)
        return
    if not info:
        return
    title = info.get("title") or "-"
    desc = extract_format_desc(info)
    path = extract_result_paths(info, ydl)
    target = path[0] if path else "-"
    print(f"[dry-run] {title} | {desc} -> {target}")


