#!/usr/bin/env python3
#########################################################################
# File Name: dl_formats.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Format parsing, filtering, sorting and cell rendering.
#########################################################################

"""dl_formats - 格式字段解析、过滤、排序与表格单元格渲染。"""

import argparse

from dl_constants import (
    AUDIO_CODEC_SHORT,
    DEFAULT_FIELDS,
    FIELD_ALIASES,
    VIDEO_CODEC_SHORT,
)
from dl_utils import format_size, format_tbr, short_codec


def parse_resolution(value):
    """解析目标分辨率，返回 int height。"""
    text = str(value).strip().lower()
    text = text.rstrip("p")
    mapping = {"4k": 2160, "8k": 4320, "2k": 1440}
    if text in mapping:
        return mapping[text]
    if not text.isdigit() or int(text) <= 0:
        raise ValueError(
            f"invalid resolution '{value}', examples: 2160, 4k, 1440, 1080, 720, 480, 360")
    return int(text)


def resolution_type(value):
    try:
        return parse_resolution(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc))


def parse_fields(value):
    """解析 --fields，返回规范化的字段名列表。"""
    fields = []
    for raw in str(value).split(","):
        key = raw.strip().lower()
        if not key:
            continue
        if key == "all":
            return list(DEFAULT_FIELDS)
        if key not in FIELD_ALIASES:
            choices = ", ".join(DEFAULT_FIELDS)
            raise ValueError(f"unknown field '{raw.strip()}', choose from: {choices}")
        name = FIELD_ALIASES[key]
        if name not in fields:
            fields.append(name)
    if not fields:
        raise ValueError("empty --fields")
    return fields


def fields_type(value):
    try:
        return parse_fields(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc))


def is_real_format(fmt):
    """过滤 storyboard / mhtml 等非音视频格式。"""
    ext = str(fmt.get("ext") or "").lower()
    proto = str(fmt.get("protocol") or "").lower()
    fid = str(fmt.get("format_id") or "")
    note = str(fmt.get("format_note") or "").lower()
    if ext in ("mhtml", "none") and proto == "mhtml":
        return False
    if proto == "mhtml" or ext == "mhtml":
        return False
    if fid.startswith("sb") or "storyboard" in note:
        return False
    if fmt.get("vcodec") == "images":
        return False
    if fmt.get("vcodec") in (None, "none") and fmt.get("acodec") in (None, "none"):
        return False
    return True


def video_codec_short(fmt):
    """提取短视频编码名。"""
    codec = short_codec(fmt.get("vcodec"), VIDEO_CODEC_SHORT, none_value="none")
    if codec == "none" and not fmt.get("height"):
        return "none"
    return codec


def audio_codec_short(fmt):
    """提取短音频编码名。"""
    return short_codec(fmt.get("acodec"), AUDIO_CODEC_SHORT, none_value="none")


def is_audio_only(fmt):
    return fmt.get("vcodec") in (None, "none") and fmt.get("height") is None


def format_cell(fmt, field):
    """取单个格式的某一列显示值。"""
    if field == "id":
        return str(fmt.get("format_id") or "-")
    if field == "ext":
        return str(fmt.get("ext") or "-")
    if field == "res":
        if is_audio_only(fmt):
            return "audio"
        width, height = fmt.get("width"), fmt.get("height")
        if width and height:
            return f"{width}x{height}"
        if height:
            return f"x{height}"
        return str(fmt.get("resolution") or "-")
    if field == "fps":
        value = fmt.get("fps")
        return f"{float(value):.0f}" if value else "-"
    if field == "vcodec":
        if fmt.get("vcodec") in (None, "none"):
            return "-"
        return video_codec_short(fmt)
    if field == "acodec":
        if fmt.get("acodec") in (None, "none"):
            return "-"
        return audio_codec_short(fmt)
    if field == "proto":
        return str(fmt.get("protocol") or "-")
    if field == "tbr":
        return format_tbr(fmt.get("tbr"))
    if field == "size":
        return format_size(fmt.get("filesize") or fmt.get("filesize_approx"))
    if field == "note":
        note = fmt.get("format_note") or ""
        if not note:
            note = fmt.get("resolution") or ""
        return str(note or "-")
    return "-"


def sort_formats(formats):
    """视频格式按分辨率/帧率/码率降序，音频格式按码率降序。"""
    videos = [f for f in formats if not is_audio_only(f)]
    audios = [f for f in formats if is_audio_only(f)]
    videos.sort(
        key=lambda f: (f.get("height") or 0, f.get("fps") or 0,
                       f.get("tbr") or 0),
        reverse=True)
    audios.sort(key=lambda f: f.get("abr") or f.get("tbr") or 0, reverse=True)
    return videos + audios

