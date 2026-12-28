#!/usr/bin/env python3
#########################################################################
# File Name: dl_cli.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Command line argument parser builder and option validators.
#########################################################################

"""dl_cli - 平台专属命令行参数解析器构造。"""

import argparse

from dl_constants import PLATFORMS
from dl_formats import resolution_type
from dl_utils import audio_codec_type, video_codec_type


def build_youtube_epilog(prog):
    return (
        "Examples:\n"
        f"  {prog} -i -u dQw4w9WgXcQ\n"
        f"  {prog} -u dQw4w9WgXcQ -r 1080 -c avc\n"
        f"  {prog} -u dQw4w9WgXcQ -r 720 -c av1 -a opus -o ~/Videos\n"
        f"  {prog} -l videos.txt -r 1080 -c avc\n"
        f"  {prog} -l videos.txt -i\n"
        "\n"
        "Video list file demo (-l/--list FILE):\n"
        "  Write one URL or ID per line; blank lines and lines starting with # or ; are ignored.\n"
        "  Use - to read from stdin.\n"
        "  videos.txt:\n"
        "    # YouTube videos and playlists\n"
        "    dQw4w9WgXcQ\n"
        "    https://www.youtube.com/watch?v=dQw4w9WgXcQ\n"
        "    https://www.youtube.com/playlist?list=PLxxxxxxxxxxxxxxxx\n"
    )


def build_bilibili_epilog(prog):
    return (
        "Examples:\n"
        f"  {prog} -i -u BV1GJ411x7h7\n"
        f"  {prog} -u BV1GJ411x7h7 -r 1080 -c hevc\n"
        f"  {prog} -u BV1GJ411x7h7 -r 720 -c avc -a aac -o ~/Videos\n"
        f"  {prog} -l videos.txt -r 1080 -c avc\n"
        f"  {prog} -l videos.txt -i\n"
        "\n"
        "Video list file demo (-l/--list FILE):\n"
        "  Write one URL or ID per line; blank lines and lines starting with # or ; are ignored.\n"
        "  Use - to read from stdin.\n"
        "  videos.txt:\n"
        "    # Bilibili videos, parts and collections\n"
        "    BV1GJ411x7h7\n"
        "    https://www.bilibili.com/video/BV1GJ411x7h7?p=2\n"
        "    https://space.bilibili.com/2142762/lists/3662502\n"
    )


def add_common_arguments(parser):
    parser.add_argument(
        "-i", "--info", action="store_true", dest="cmd_list",
        help="Show video info and available formats (or playlist/part entries for playlist/multi-part input)")
    parser.add_argument(
        "-r", type=resolution_type, dest="resolution", default=None, metavar="RES",
        help="Target resolution, e.g. 2160/4k/1440/1080/720/480/360 "
             "(default: highest available)")
    parser.add_argument(
        "-c", type=video_codec_type, dest="vcodec", default="auto", metavar="CODEC",
        help="Video codec: auto/avc/hevc/vp9/av1 (default: auto)")
    parser.add_argument(
        "-a", type=audio_codec_type, dest="acodec", default="auto", metavar="CODEC",
        help="Audio codec: auto/aac/opus/vorbis (default: auto)")
    parser.add_argument(
        "-f", dest="format_selector", default=None, metavar="EXPR",
        help="Explicit yt-dlp format ID or expression, overrides -r/-c/-a")
    parser.add_argument(
        "-o", dest="output_dir", default=".", metavar="DIR",
        help="Output directory (default: current directory)")
    parser.add_argument(
        "--cookies", dest="cookies_from_browser", default="firefox", metavar="SPEC",
        help="Browser cookies source (default: firefox)")
    parser.add_argument(
        "--proxy", default=None, metavar="URL",
        help="Proxy URL, e.g. http://127.0.0.1:7890")
    parser.add_argument(
        "--retries", type=int, default=None, metavar="N",
        help="Number of yt-dlp per-request retries")
    parser.add_argument(
        "--retry-all", type=int, default=3, metavar="N",
        help="Number of whole-download attempts on failure (default: 3)")
    parser.add_argument(
        "--retry-interval", type=float, default=1.0, metavar="SEC",
        help="Seconds to wait between whole-download attempts (default: 1)")
    parser.add_argument(
        "--strict-version", action="store_true",
        help="Fail if installed yt-dlp is older than the recommended minimum")
    parser.add_argument(
        "--check-update", action="store_true",
        help="Check PyPI for the latest yt-dlp release (network required)")
    parser.add_argument(
        "-n", "--dry-run", action="store_true",
        help="Resolve and print the selected format and output path without downloading")
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Print verbose yt-dlp logs")


def build_parser(platform):
    """构造平台专属命令行解析器。"""
    meta = PLATFORMS[platform]
    if platform == "youtube":
        input_help = "YouTube video/playlist URL or ID (11-char video ID or playlist ID)"
        epilog = build_youtube_epilog(meta["prog"])
    else:
        input_help = "Bilibili video/bangumi URL or ID (BV, av, ep, ss)"
        epilog = build_bilibili_epilog(meta["prog"])

    parser = argparse.ArgumentParser(
        prog=meta["prog"],
        description=f"{meta['label']} video downloader based on yt-dlp, "
                    "supports resolution/codec selection and format listing.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-u", "--url", action="append", dest="urls", default=None,
        metavar="URL_OR_ID",
        help=input_help + " (single video; repeatable)")
    parser.add_argument(
        "-l", "--list", dest="batch_file", default=None, metavar="FILE",
        help="Video list file, one URL/ID per line (- reads stdin, see demo below)")
    add_common_arguments(parser)
    if platform == "bilibili":
        parser.add_argument(
            "-p", "--part", type=int, default=None, metavar="N",
            help="Process only the specified part (optional for single-part videos)")
    return parser
