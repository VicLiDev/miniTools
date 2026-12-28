#!/usr/bin/env python3
#########################################################################
# File Name: dl_version.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Mon Dec 28 2026 04:10:00 PM CST
# Description: yt-dlp version check and optional update lookup.
#########################################################################

"""dl_version - yt-dlp 版本检查与可选的最新版本查询。"""

import json
import platform
import re
import sys
import urllib.request

import yt_dlp

from dl_constants import MIN_YTDLP_VERSION, PYPI_YTDLP_URL


def get_ytdlp_version():
    """读取当前安装的 yt-dlp 版本号。"""
    try:
        from yt_dlp.version import __version__
        return __version__
    except Exception:
        return getattr(yt_dlp, "__version__", None) or "unknown"


def parse_ytdlp_version(version):
    """把日期版本号解析为可比较的整数元组。"""
    parts = []
    for comp in str(version).split("."):
        match = re.match(r"\d+", comp)
        if match:
            parts.append(int(match.group(0)))
        if len(parts) >= 3:
            break
    return tuple(parts)


def upgrade_hint():
    """返回升级 yt-dlp 的提示命令。"""
    return (
        "hint: upgrade with: python3 -m pip install -U "
        f"\"yt-dlp>={MIN_YTDLP_VERSION}\" "
        "(newer releases may require Python >= 3.11)"
    )


def check_ytdlp_version(strict=False):
    """检查 yt-dlp 版本，过旧时给出警告或严格模式报错。"""
    current = get_ytdlp_version()
    current_parts = parse_ytdlp_version(current)
    min_parts = parse_ytdlp_version(MIN_YTDLP_VERSION)
    if not current_parts or not min_parts or current_parts >= min_parts:
        return True
    message = (
        f"yt-dlp {current} is older than recommended minimum "
        f"{MIN_YTDLP_VERSION}; YouTube downloads may fail with HTTP 403"
    )
    if strict:
        sys.stderr.write(f"error: {message}\n")
        sys.stderr.write(upgrade_hint() + "\n")
        return False
    sys.stderr.write(f"warning: {message}\n")
    sys.stderr.write(upgrade_hint() + "\n")
    return True


def fetch_latest_ytdlp_info(proxy=None, timeout=15):
    """从 PyPI 查询最新 yt-dlp 版本信息。"""
    handlers = []
    if proxy:
        handlers.append(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        PYPI_YTDLP_URL, headers={"User-Agent": "m_dl_yt/version-check"})
    with opener.open(request, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    info = data.get("info") or {}
    return {
        "version": info.get("version") or "unknown",
        "requires_python": info.get("requires_python") or "",
    }


def check_ytdlp_update(proxy=None):
    """打印当前版本与 PyPI 最新版本对比。"""
    current = get_ytdlp_version()
    print(f"yt-dlp installed: {current}")
    try:
        info = fetch_latest_ytdlp_info(proxy=proxy)
    except Exception as exc:
        sys.stderr.write(
            f"warning: failed to query latest yt-dlp version: {exc}\n")
        return True
    latest = info["version"]
    print(f"yt-dlp latest:    {latest}")
    if info.get("requires_python"):
        print(
            f"requires Python:  {info['requires_python']} "
            f"(current: {platform.python_version()})")
    if parse_ytdlp_version(current) < parse_ytdlp_version(latest):
        print(f"update available: {current} -> {latest}")
        print("upgrade with: python3 -m pip install -U yt-dlp")
    else:
        print("status: up to date")
    return True
