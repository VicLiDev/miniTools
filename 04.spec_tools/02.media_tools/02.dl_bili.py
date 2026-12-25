#!/usr/bin/env python3
#########################################################################
# File Name: 02.dl_bili.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Fri 25 Dec 2026 05:52:05 PM CST
# Description: Bilibili video downloader with resolution/codec selection.
#########################################################################

"""dl_bili - Bilibili 视频下载工具。

功能:
  - 使用 -u URL_OR_ID 传入 Bilibili 视频/番剧 URL 或 ID（BV/av/ep/ss）下载
  - -r 指定分辨率上限, -c/-a 指定视频/音频编码
  - -i 查看视频信息与可用格式, 播放列表/分P输入列出分P条目
  - 使用 -l/--list FILE 从视频列表文件批量处理, 每行一个 URL/ID
  - --part 选分P

公共实现见同目录 00.com/ 下的 dl_*.py 模块。
"""

import os
import sys


def load_main():
    com_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "00.com")
    if not os.path.isdir(com_dir):
        sys.stderr.write(f"error: common module dir not found: {com_dir}\n")
        sys.exit(1)
    if com_dir not in sys.path:
        sys.path.insert(0, com_dir)
    import dl_main
    return dl_main


def main():
    dl_main = load_main()
    return dl_main.main("bilibili")


if __name__ == "__main__":
    sys.exit(main())
