#!/usr/bin/env python3
#########################################################################
# File Name: dl_utils.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Text/table/format helper utilities for video downloader tools.
#########################################################################

"""dl_utils - 显示、表格与编码字符串处理的通用工具函数。"""

import argparse
import unicodedata

from dl_constants import (
    AUDIO_CODEC_ALIASES,
    AUDIO_CODEC_SHORT,
    VIDEO_CODEC_ALIASES,
    VIDEO_CODEC_SHORT,
)


def display_width(text):
    """终端显示宽度，中日韩全角字符按 2 列计算。"""
    width = 0
    for ch in str(text):
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def pad_cell(text, width, align="left"):
    """按显示宽度补空格。"""
    text = str(text)
    gap = max(0, width - display_width(text))
    if align == "right":
        return " " * gap + text
    return text + " " * gap


def print_table(headers, rows, aligns=None):
    """打印对齐的纯文本表格。"""
    if aligns is None:
        aligns = ["left"] * len(headers)
    widths = [display_width(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], display_width(cell))
    line = "  ".join(
        pad_cell(h, widths[i], aligns[i]) for i, h in enumerate(headers)).rstrip()
    print(line)
    print("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        print("  ".join(
            pad_cell(cell, widths[i], aligns[i]) for i, cell in enumerate(row)).rstrip())


def format_size(num):
    """字节数转可读大小。"""
    if not num:
        return "-"
    size = float(num)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            if unit == "B":
                return f"{int(size)}{unit}"
            return f"{size:.1f}{unit}"
        size /= 1024.0
    return "-"


def short_codec(value, table, none_value="none"):
    """把完整 codec 字符串归一化为短名。"""
    if not value:
        return "-"
    low = str(value).lower()
    if low == "none":
        return none_value
    for prefix, name in table.items():
        if low.startswith(prefix):
            return name
    return low.split(".")[0]


def format_tbr(value):
    """码率显示为 kbps。"""
    if not value:
        return "-"
    return f"{float(value):.0f}k"


def video_codec_type(value):
    key = str(value).lower()
    if key not in VIDEO_CODEC_ALIASES:
        raise argparse.ArgumentTypeError(
            f"invalid video codec '{value}', choose from: auto, avc, hevc, vp9, av1")
    return VIDEO_CODEC_ALIASES[key]


def audio_codec_type(value):
    key = str(value).lower()
    if key not in AUDIO_CODEC_ALIASES:
        raise argparse.ArgumentTypeError(
            f"invalid audio codec '{value}', choose from: auto, aac, opus, vorbis")
    return AUDIO_CODEC_ALIASES[key]


def format_duration(seconds):
    """秒数格式化为 h:mm:ss / m:ss。"""
    if seconds is None:
        return "-"
    total = int(round(float(seconds)))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"
