#!/usr/bin/env python3
#########################################################################
# File Name: dl_main.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Entry point wiring arguments, input expansion and runners.
#########################################################################

"""dl_main - 工具统一入口，串联参数解析、输入展开与执行。"""

import os
import shutil
import sys

try:
    import yt_dlp
except ImportError:
    sys.stderr.write(
        "error: python module 'yt_dlp' not found, install it with: pip install yt-dlp\n")
    sys.exit(1)

from dl_cli import build_parser
from dl_input import expand_inputs, parse_browser_spec
from dl_runner import run_download, run_list
from dl_version import check_ytdlp_update, check_ytdlp_version


def main(platform, argv=None):
    """工具统一入口。"""
    parser = build_parser(platform)
    args = parser.parse_args(argv)
    if args.cookies_from_browser:
        try:
            parse_browser_spec(args.cookies_from_browser)
        except ValueError as exc:
            parser.error(str(exc))

    if not check_ytdlp_version(strict=args.strict_version):
        return 2
    if args.check_update:
        check_ytdlp_update(proxy=args.proxy)
        if not args.urls and not args.batch_file:
            return 0

    output_dir = os.path.abspath(os.path.expanduser(args.output_dir))
    if not args.cmd_list and not args.dry_run:
        try:
            os.makedirs(output_dir, exist_ok=True)
        except OSError as exc:
            sys.stderr.write(f"error: cannot create output dir '{output_dir}': {exc}\n")
            return 2
    if not shutil.which("ffmpeg") and not args.cmd_list and not args.dry_run:
        sys.stderr.write("warning: ffmpeg not found in PATH, merging streams may fail\n")

    try:
        inputs = expand_inputs(args)
    except ValueError as exc:
        parser.error(str(exc))

    had_error = False
    for raw in inputs:
        try:
            if args.cmd_list:
                run_list(platform, raw, args)
            else:
                run_download(platform, raw, args, output_dir)
        except yt_dlp.utils.DownloadError as exc:
            message = str(exc).replace("ERROR: ", "").strip()
            sys.stderr.write(f"error: [{raw}] {message}\n")
            if "HTTP Error 403" in message:
                sys.stderr.write(
                    "hint: server returned HTTP 403; yt-dlp may be outdated, "
                    "try upgrading it: python3 -m pip install -U yt-dlp\n")
            had_error = True
        except ValueError as exc:
            sys.stderr.write(f"error: [{raw}] {exc}\n")
            had_error = True
        except KeyboardInterrupt:
            sys.stderr.write("interrupted\n")
            return 130
    return 1 if had_error else 0
