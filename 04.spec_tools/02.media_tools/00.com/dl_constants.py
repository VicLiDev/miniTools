#!/usr/bin/env python3
#########################################################################
# File Name: dl_constants.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Codec/field/platform constants shared by video downloader tools.
#########################################################################

"""dl_constants - 编码、字段与平台相关的常量定义。"""

import re

VIDEO_CODEC_ALIASES = {
    "auto": "auto",
    "avc": "avc", "avc1": "avc", "h264": "avc", "x264": "avc",
    "hevc": "hevc", "hvc": "hevc", "hvc1": "hevc", "hev1": "hevc",
    "h265": "hevc", "x265": "hevc",
    "vp9": "vp9", "vp09": "vp9",
    "av1": "av1", "av01": "av1",
}

VIDEO_CODEC_REGEX = {
    "avc": r"^(avc|h264)",
    "hevc": r"^(hev|hvc|hevc)",
    "vp9": r"^(vp0?9|vp9)",
    "av1": r"^(av01|av1)",
}

VIDEO_CODEC_SHORT = {
    "avc": "avc", "h264": "avc",
    "hev": "hevc", "hvc": "hevc", "hevc": "hevc",
    "vp9": "vp9", "vp09": "vp9",
    "av01": "av1", "av1": "av1",
}

AUDIO_CODEC_ALIASES = {
    "auto": "auto",
    "aac": "aac", "mp4a": "aac", "m4a": "aac",
    "opus": "opus",
    "vorbis": "vorbis",
}

AUDIO_CODEC_REGEX = {
    "aac": r"^(mp4a|aac)",
    "opus": r"^opus",
    "vorbis": r"^vorbis",
}

AUDIO_CODEC_SHORT = {
    "mp4a": "aac", "aac": "aac",
    "opus": "opus",
    "vorbis": "vorbis",
}

DEFAULT_FIELDS = ["id", "ext", "res", "fps", "vcodec", "acodec",
                  "proto", "tbr", "size", "note"]

FIELD_ALIASES = {
    "id": "id", "format_id": "id",
    "ext": "ext", "container": "ext",
    "res": "res", "resolution": "res",
    "fps": "fps",
    "vcodec": "vcodec", "codec": "vcodec", "video_codec": "vcodec",
    "acodec": "acodec", "audio": "acodec", "audio_codec": "acodec",
    "proto": "proto", "protocol": "proto",
    "tbr": "tbr", "bitrate": "tbr",
    "size": "size", "filesize": "size",
    "note": "note", "desc": "note",
}

FIELD_HEADERS = {
    "id": "ID", "ext": "EXT", "res": "RES", "fps": "FPS",
    "vcodec": "VCODEC", "acodec": "ACODEC", "proto": "PROTO",
    "tbr": "TBR", "size": "SIZE", "note": "NOTE",
}

BROWSER_SPEC_RE = re.compile(r"""(?x)
    (?P<name>[^+:]+)
    (?:\s*\+\s*(?P<keyring>[^:]+))?
    (?:\s*:\s*(?!:)(?P<profile>.+?))?
    (?:\s*::\s*(?P<container>.+))?
""")

MIN_YTDLP_VERSION = "2026.10.21"
PYPI_YTDLP_URL = "https://pypi.org/pypi/yt-dlp/json"

PLATFORMS = {
    "youtube": {
        "prog": "dl_yt",
        "label": "YouTube",
    },
    "bilibili": {
        "prog": "dl_bili",
        "label": "Bilibili",
    },
}
