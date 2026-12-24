#!/usr/bin/env python3
#########################################################################
# File Name: 07.sys_stat.py
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Thu 24 Dec 2026 03:15:00 PM CST
#########################################################################

# 系统资源统计查询工具（类似 top/htop 的批量查询）
#
# 功能:
#   - 系统概览: uptime / 负载 / CPU 使用率 / 内存 / Swap
#   - 按用户聚合: 进程数 / CPU% / MEM% / RSS / VSZ
#   - 进程排行: 按 CPU / 内存 / PID 排序，支持按用户、PID 过滤
#   - 支持 --json 输出，便于脚本处理
#
# 数据源:
#   - Linux/Android: /proc/stat, /proc/meminfo, /proc/<pid>/*
#   - macOS: host_processor_info, ps, sysctl, vm_stat
#
# 说明:
#   - 除首次采集外，统计值来自两次采样的差值，默认采样间隔 1 秒
#   - 进程 %CPU 与 top 一致：单核跑满为 100%，多核可超过 100%
#   - TOT% 为占总 CPU 资源的百分比，全部核心合计为 100%
#   - 按用户汇总的 CPU% 为进程 %CPU 之和，多核下同样可超过 100%
#   - 按用户汇总的 MEM% 为进程 %MEM 之和，共享内存会被重复计算
#

import argparse
import json
import os
import pwd
import re
import shutil
import socket
import subprocess
import sys
import time

IS_LINUX = os.path.exists('/proc/stat') and os.path.exists('/proc/self/stat')

try:
    PAGE_SIZE = os.sysconf('SC_PAGE_SIZE')
except (AttributeError, OSError, ValueError):
    PAGE_SIZE = 4096

try:
    CLK_TCK = os.sysconf('SC_CLK_TCK')
except (AttributeError, OSError, ValueError):
    CLK_TCK = 100

UID_CACHE = {}


# ---------------------------------------------------------------------
# 通用工具函数
# ---------------------------------------------------------------------

def _read_file(path):
    try:
        with open(path, 'r', errors='replace') as f:
            return f.read()
    except (IOError, OSError):
        return ''


def _run_cmd(cmd):
    try:
        env = dict(os.environ)
        env['LC_ALL'] = 'C'
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env)
        out, _ = proc.communicate()
        if proc.returncode != 0:
            return ''
        return out.decode('utf-8', 'replace')
    except Exception:
        return ''


def _username(uid):
    if uid in UID_CACHE:
        return UID_CACHE[uid]
    try:
        name = pwd.getpwuid(uid).pw_name
    except (KeyError, OverflowError):
        name = str(uid)
    UID_CACHE[uid] = name
    return name


def _fmt_size(kb):
    if kb is None:
        return '-'
    value = max(0.0, float(kb) * 1024.0)
    for unit in ('B', 'K', 'M', 'G', 'T', 'P'):
        if value < 1024.0 or unit == 'P':
            if unit == 'B':
                return '%dB' % int(value)
            return '%.1f%s' % (value, unit)
        value /= 1024.0
    return '%.1fP' % value


def _fmt_uptime(seconds):
    seconds = int(max(0, seconds))
    days = seconds // 86400
    rest = seconds % 86400
    hours = rest // 3600
    mins = (rest % 3600) // 60
    secs = rest % 60
    if days > 0:
        return '%dd %02d:%02d:%02d' % (days, hours, mins, secs)
    return '%02d:%02d:%02d' % (hours, mins, secs)


def _truncate(text, width):
    if width <= 0:
        return ''
    if len(text) <= width:
        return text
    if width <= 3:
        return text[:width]
    return text[:width - 3] + '...'


def _table_lines(headers, rows, right_cols=()):
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            if len(cell) > widths[idx]:
                widths[idx] = len(cell)

    def _format_row(row):
        cells = []
        for idx, cell in enumerate(row):
            if idx in right_cols:
                cells.append(cell.rjust(widths[idx]))
            else:
                cells.append(cell.ljust(widths[idx]))
        return '  '.join(cells).rstrip()

    lines = [_format_row(headers)]
    lines.append('  '.join('-' * w for w in widths).rstrip())
    for row in rows:
        lines.append(_format_row(row))
    return lines


# ---------------------------------------------------------------------
# Linux /proc 数据采集
# ---------------------------------------------------------------------

def _parse_cpu_times(values):
    nums = []
    for value in values:
        try:
            nums.append(int(value))
        except ValueError:
            nums.append(0)
    while len(nums) < 8:
        nums.append(0)
    names = ('user', 'nice', 'system', 'idle',
             'iowait', 'irq', 'softirq', 'steal')
    times = {name: nums[idx] for idx, name in enumerate(names)}
    return sum(nums[:8]), times


def _read_proc_stat():
    cpu_total = 0
    cpu_times = {}
    per_cpu = []
    for line in _read_file('/proc/stat').splitlines():
        if not line.startswith('cpu'):
            continue
        parts = line.split()
        if not parts:
            continue
        name = parts[0]
        if name == 'cpu':
            cpu_total, cpu_times = _parse_cpu_times(parts[1:])
        elif name[3:].isdigit():
            total, times = _parse_cpu_times(parts[1:])
            per_cpu.append({'name': name, 'total': total, 'times': times})
    return cpu_total, cpu_times, per_cpu


def _read_mem_linux():
    info = {}
    for line in _read_file('/proc/meminfo').splitlines():
        if ':' not in line:
            continue
        key, value = line.split(':', 1)
        match = re.match(r'\s*(\d+)', value)
        if match:
            info[key.strip()] = int(match.group(1))

    total = info.get('MemTotal', 0)
    available = info.get('MemAvailable')
    if available is None:
        available = (info.get('MemFree', 0) + info.get('Buffers', 0) +
                     info.get('Cached', 0) + info.get('SReclaimable', 0) -
                     info.get('Shmem', 0))
    available = max(0, available)
    buffers = info.get('Buffers', 0)
    cached = info.get('Cached', 0) + info.get('SReclaimable', 0)
    used = max(0, total - available)

    swap_total = info.get('SwapTotal', 0)
    swap_free = info.get('SwapFree', 0)
    swap_used = max(0, swap_total - swap_free)

    return {
        'total_kb': total,
        'used_kb': used,
        'available_kb': available,
        'buffers_kb': buffers,
        'cached_kb': cached,
        'swap_total_kb': swap_total,
        'swap_used_kb': swap_used,
    }


def _read_proc_info(pid):
    try:
        stat = _read_file('/proc/%d/stat' % pid)
        if not stat:
            return None
        left = stat.find('(')
        right = stat.rfind(')')
        if left < 0 or right < 0 or right <= left:
            return None
        comm = stat[left + 1:right].replace('\n', ' ').replace('\t', ' ')
        rest = stat[right + 2:].split()
        if len(rest) < 22:
            return None

        state = rest[0]
        ppid = int(rest[1])
        utime = int(rest[11])
        stime = int(rest[12])
        starttime = int(rest[19])
        vsize = int(rest[20])
        rss_pages = int(rest[21])

        try:
            uid = os.stat('/proc/%d' % pid).st_uid
        except OSError:
            return None

        raw = b''
        try:
            with open('/proc/%d/cmdline' % pid, 'rb') as f:
                raw = f.read()
        except (IOError, OSError):
            pass
        if raw:
            command = ' '.join(
                part.decode('utf-8', 'replace')
                for part in raw.split(b'\0') if part
            ).strip()
        else:
            command = comm
        if not command:
            command = comm

        return {
            'pid': pid,
            'ppid': ppid,
            'state': state,
            'ticks': utime + stime,
            'starttime': starttime,
            'rss_kb': max(0, rss_pages * PAGE_SIZE // 1024),
            'vsz_kb': max(0, vsize // 1024),
            'uid': uid,
            'user': _username(uid),
            'command': command,
        }
    except (ValueError, IndexError, OSError):
        return None


def _collect_linux_raw():
    cpu_total, cpu_times, per_cpu = _read_proc_stat()
    mem = _read_mem_linux()

    procs = {}
    try:
        entries = os.listdir('/proc')
    except OSError:
        entries = []
    for name in entries:
        if not name.isdigit():
            continue
        info = _read_proc_info(int(name))
        if info:
            procs[info['pid']] = info

    try:
        uptime = float(_read_file('/proc/uptime').split()[0])
    except (ValueError, IndexError):
        uptime = 0.0
    try:
        loadavg = list(os.getloadavg())
    except OSError:
        loadavg = [0.0, 0.0, 0.0]

    return {
        'mono': time.monotonic(),
        'wall': time.time(),
        'uptime': uptime,
        'loadavg': loadavg,
        'mem': mem,
        'cpu_total': cpu_total,
        'cpu_times': cpu_times,
        'per_cpu': per_cpu,
        'procs': procs,
    }


# ---------------------------------------------------------------------
# macOS 数据采集（host_processor_info + ps + sysctl + vm_stat）
# ---------------------------------------------------------------------

def _init_mac_cpu_api():
    try:
        import ctypes
        lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib')
        lib.mach_host_self.restype = ctypes.c_uint
        lib.mach_task_self.restype = ctypes.c_uint
        lib.host_processor_info.argtypes = [
            ctypes.c_uint, ctypes.c_int,
            ctypes.POINTER(ctypes.c_uint),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_int)),
            ctypes.POINTER(ctypes.c_uint),
        ]
        lib.host_processor_info.restype = ctypes.c_int
        lib.vm_deallocate.argtypes = [ctypes.c_uint, ctypes.c_void_p,
                                      ctypes.c_size_t]
        lib.vm_deallocate.restype = ctypes.c_int
        return lib
    except Exception:
        return None


_MAC_CPU_LIB = (_init_mac_cpu_api()
                if (not IS_LINUX and sys.platform == 'darwin') else None)


def _read_cpu_mac():
    if _MAC_CPU_LIB is None:
        return None
    import ctypes
    lib = _MAC_CPU_LIB
    num_cpu = ctypes.c_uint(0)
    info = ctypes.POINTER(ctypes.c_int)()
    info_count = ctypes.c_uint(0)
    kr = -1
    try:
        # PROCESSOR_CPU_LOAD_INFO = 2
        kr = lib.host_processor_info(
            lib.mach_host_self(), 2, ctypes.byref(num_cpu),
            ctypes.byref(info), ctypes.byref(info_count))
        if kr != 0 or not info or num_cpu.value <= 0 or info_count.value < 4:
            return None
        count = min(num_cpu.value, info_count.value // 4)
        per_cpu = []
        total = 0
        sums = {'user': 0, 'nice': 0, 'system': 0, 'idle': 0}
        for idx in range(count):
            base = idx * 4
            # CPU_STATE_USER, SYSTEM, IDLE, NICE
            user = info[base]
            system = info[base + 1]
            idle = info[base + 2]
            nice = info[base + 3]
            times = {
                'user': user, 'nice': nice, 'system': system, 'idle': idle,
                'iowait': 0, 'irq': 0, 'softirq': 0, 'steal': 0,
            }
            cpu_sum = user + system + idle + nice
            total += cpu_sum
            for key, value in (('user', user), ('nice', nice),
                               ('system', system), ('idle', idle)):
                sums[key] += value
            per_cpu.append({
                'name': 'cpu%d' % idx,
                'total': cpu_sum,
                'times': times,
            })
        if not per_cpu:
            return None
        times = {
            'user': sums['user'], 'nice': sums['nice'],
            'system': sums['system'], 'idle': sums['idle'],
            'iowait': 0, 'irq': 0, 'softirq': 0, 'steal': 0,
        }
    except Exception:
        return None
    finally:
        if kr == 0 and info and info_count.value > 0:
            try:
                lib.vm_deallocate(
                    lib.mach_task_self(), ctypes.cast(info, ctypes.c_void_p),
                    info_count.value * ctypes.sizeof(ctypes.c_int))
            except Exception:
                pass
    return {
        'cpu_total': total,
        'cpu_times': times,
        'per_cpu': per_cpu,
    }


def _parse_ps_time(text):
    text = text.strip()
    if not text:
        return 0.0
    days = 0
    if '-' in text:
        day_part, text = text.split('-', 1)
        try:
            days = int(day_part)
        except ValueError:
            return 0.0
    try:
        parts = [float(x) for x in text.split(':')]
    except ValueError:
        return 0.0
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60.0 + part
    return days * 86400.0 + seconds


def _read_mem_mac():
    total_kb = 0
    try:
        total_kb = int(_run_cmd(['sysctl', '-n', 'hw.memsize']).strip()) // 1024
    except ValueError:
        total_kb = 0

    vm_stat = _run_cmd(['vm_stat'])
    page_size = PAGE_SIZE
    match = re.search(r'page size of (\d+) bytes', vm_stat)
    if match:
        page_size = int(match.group(1))
    stats = {}
    for line in vm_stat.splitlines():
        if ':' not in line:
            continue
        key, value = line.split(':', 1)
        try:
            stats[key.strip()] = int(value.strip().rstrip('.'))
        except ValueError:
            pass

    def pages(*keys):
        return sum(stats.get(key, 0) for key in keys)

    used_pages = (pages('Pages active') + pages('Pages wired down') +
                  pages('Pages occupied by compressor'))
    used_kb = used_pages * page_size // 1024
    if total_kb and used_kb > total_kb:
        used_kb = total_kb
    available_kb = max(0, total_kb - used_kb)
    cached_kb = pages('File-backed pages') * page_size // 1024

    swap_total_kb = 0
    swap_used_kb = 0
    swap_text = _run_cmd(['sysctl', '-n', 'vm.swapusage'])
    match = re.search(r'total\s*=\s*([0-9.]+)M', swap_text)
    if match:
        swap_total_kb = int(float(match.group(1)) * 1024)
    match = re.search(r'used\s*=\s*([0-9.]+)M', swap_text)
    if match:
        swap_used_kb = int(float(match.group(1)) * 1024)

    return {
        'total_kb': total_kb,
        'used_kb': used_kb,
        'available_kb': available_kb,
        'buffers_kb': 0,
        'cached_kb': cached_kb,
        'swap_total_kb': swap_total_kb,
        'swap_used_kb': swap_used_kb,
    }


def _read_uptime_mac():
    output = _run_cmd(['sysctl', '-n', 'kern.boottime'])
    match = re.search(r'sec\s*=\s*(\d+)', output)
    if match:
        return max(0.0, time.time() - int(match.group(1)))
    return 0.0


def _collect_mac_raw():
    output = _run_cmd([
        'ps', '-axww', '-o',
        'uid=,user=,pid=,ppid=,time=,rss=,vsz=,stat=,command='
    ])
    procs = {}
    for line in output.splitlines():
        parts = line.split(None, 8)
        if len(parts) < 8:
            continue
        if len(parts) == 8:
            parts.append('')
        try:
            uid = int(parts[0])
            pid = int(parts[2])
            ppid = int(parts[3])
            rss_kb = int(parts[5])
            vsz_kb = int(parts[6])
        except ValueError:
            continue
        command = parts[8].strip()
        # 跳过本工具采样时临时生成的 ps 命令
        if pid != os.getpid() and 'ps -axww -o uid=,user=' in command:
            continue
        procs[pid] = {
            'pid': pid,
            'ppid': ppid,
            'state': parts[7],
            'cpu_sec': _parse_ps_time(parts[4]),
            'rss_kb': max(0, rss_kb),
            'vsz_kb': max(0, vsz_kb),
            'uid': uid,
            'user': parts[1],
            'command': command,
        }

    try:
        loadavg = list(os.getloadavg())
    except OSError:
        loadavg = [0.0, 0.0, 0.0]

    raw = {
        'mono': time.monotonic(),
        'wall': time.time(),
        'uptime': _read_uptime_mac(),
        'loadavg': loadavg,
        'mem': _read_mem_mac(),
        'procs': procs,
    }
    cpu = _read_cpu_mac()
    if cpu:
        raw.update(cpu)
    return raw


def _collect_raw():
    if IS_LINUX:
        return _collect_linux_raw()
    return _collect_mac_raw()


# ---------------------------------------------------------------------
# 快照计算与过滤
# ---------------------------------------------------------------------

def _calc_cpu_delta(old_total, old_times, new_total, new_times):
    delta_total = new_total - old_total
    result = {}
    if delta_total <= 0:
        for name in old_times:
            result[name + '_pct'] = 0.0
        return result
    for name in old_times:
        delta = new_times.get(name, 0) - old_times.get(name, 0)
        result[name + '_pct'] = max(0.0, delta * 100.0 / delta_total)
    return result


def _build_cpu_summary(prev, cur, args):
    cpu = {'cores': len(cur.get('per_cpu') or []) or
           (os.cpu_count() or 1)}
    pcts = _calc_cpu_delta(prev['cpu_total'], prev['cpu_times'],
                           cur['cpu_total'], cur['cpu_times'])
    cpu['used_pct'] = sum(pcts.get(name + '_pct', 0.0) for name in (
        'user', 'nice', 'system', 'irq', 'softirq', 'steal'))
    for name in ('user', 'nice', 'system', 'idle',
                 'iowait', 'irq', 'softirq', 'steal'):
        cpu[name + '_pct'] = pcts.get(name + '_pct', 0.0)

    if args.percpu or args.json:
        old_map = {item['name']: item for item in prev.get('per_cpu', [])}
        per_cpu_items = []
        for item in cur.get('per_cpu', []):
            old = old_map.get(item['name'])
            if not old:
                continue
            if item['total'] <= old['total']:
                continue
            cpu_pcts = _calc_cpu_delta(old['total'], old['times'],
                                       item['total'], item['times'])
            sub = {'name': item['name']}
            sub['used_pct'] = sum(cpu_pcts.get(name + '_pct', 0.0)
                                  for name in (
                                      'user', 'nice', 'system',
                                      'irq', 'softirq', 'steal'))
            for name in ('user', 'nice', 'system', 'idle',
                         'iowait', 'irq', 'softirq', 'steal'):
                sub[name + '_pct'] = cpu_pcts.get(name + '_pct', 0.0)
            per_cpu_items.append(sub)
        cpu['per_cpu'] = per_cpu_items
    return cpu


def _build_snapshot(prev, cur, elapsed, args):
    mem = cur['mem']
    mem_total = mem['total_kb']
    procs_all = []

    if IS_LINUX:
        cpu = _build_cpu_summary(prev, cur, args)
        for pid, proc in cur['procs'].items():
            old = prev['procs'].get(pid)
            if old and old.get('starttime') == proc.get('starttime'):
                delta_ticks = max(0, proc['ticks'] - old['ticks'])
            else:
                delta_ticks = max(0, proc['ticks'])
            cpu_pct = 0.0
            if elapsed > 0:
                cpu_pct = delta_ticks / float(CLK_TCK) / elapsed * 100.0
            item = dict(proc)
            item['cpu_pct'] = cpu_pct
            item['mem_pct'] = (proc['rss_kb'] * 100.0 / mem_total
                               if mem_total else 0.0)
            procs_all.append(item)
    else:
        cores = len(cur.get('per_cpu') or []) or (os.cpu_count() or 1)
        total_cpu_pct = 0.0
        for pid, proc in cur['procs'].items():
            old = prev['procs'].get(pid)
            if old:
                delta_sec = proc['cpu_sec'] - old['cpu_sec']
                if delta_sec < 0:
                    delta_sec = proc['cpu_sec']
            else:
                delta_sec = proc['cpu_sec']
            cpu_pct = 0.0
            if elapsed > 0:
                cpu_pct = delta_sec / elapsed * 100.0
            total_cpu_pct += cpu_pct
            item = dict(proc)
            item['cpu_pct'] = cpu_pct
            item['mem_pct'] = (proc['rss_kb'] * 100.0 / mem_total
                               if mem_total else 0.0)
            procs_all.append(item)
        if 'cpu_total' in cur and 'cpu_total' in prev:
            cpu = _build_cpu_summary(prev, cur, args)
        else:
            used = min(100.0, max(0.0, total_cpu_pct / float(cores)))
            cpu = {
                'cores': cores,
                'used_pct': used,
                'idle_pct': 100.0 - used,
            }

    # 按用户 / PID 过滤
    filtered = []
    for proc in procs_all:
        if args.user_set and (proc['user'] not in args.user_set and
                              str(proc['uid']) not in args.user_set):
            continue
        if args.pid_set and proc['pid'] not in args.pid_set:
            continue
        filtered.append(proc)

    total_matching = len(filtered)

    # 按用户聚合（基于过滤后的全部进程，而非 top N）
    agg = {}
    for proc in filtered:
        name = proc['user']
        user = agg.get(name)
        if user is None:
            user = {
                'user': name,
                'procs': 0,
                'cpu_pct': 0.0,
                'mem_pct': 0.0,
                'rss_kb': 0,
                'vsz_kb': 0,
            }
            agg[name] = user
        user['procs'] += 1
        user['cpu_pct'] += proc['cpu_pct']
        user['mem_pct'] += proc['mem_pct']
        user['rss_kb'] += proc['rss_kb']
        user['vsz_kb'] += proc['vsz_kb']
    users = sorted(agg.values(),
                   key=lambda u: (-u['cpu_pct'], -u['rss_kb'], u['user']))

    # 进程排序与数量限制
    if args.sort == 'cpu':
        sorted_procs = sorted(
            filtered,
            key=lambda p: (-p['cpu_pct'], -p['rss_kb'], p['pid']))
    elif args.sort in ('mem', 'rss'):
        sorted_procs = sorted(filtered,
                              key=lambda p: (-p['rss_kb'], p['pid']))
    else:
        sorted_procs = sorted(filtered, key=lambda p: p['pid'])

    shown = sorted_procs[:args.limit] if args.limit > 0 else sorted_procs
    cores = max(1, int(cpu.get('cores') or 1))
    output_procs = []
    for proc in shown:
        output_procs.append({
            'user': proc['user'],
            'uid': proc['uid'],
            'pid': proc['pid'],
            'ppid': proc['ppid'],
            'cpu_pct': round(proc['cpu_pct'], 2),
            'cpu_total_pct': round(proc['cpu_pct'] / cores, 2),
            'mem_pct': round(proc['mem_pct'], 2),
            'rss_kb': proc['rss_kb'],
            'vsz_kb': proc['vsz_kb'],
            'state': proc['state'],
            'command': proc['command'],
        })

    output_users = []
    for user in users:
        output_users.append({
            'user': user['user'],
            'procs': user['procs'],
            'cpu_pct': round(user['cpu_pct'], 2),
            'cpu_total_pct': round(user['cpu_pct'] / cores, 2),
            'mem_pct': round(user['mem_pct'], 2),
            'rss_kb': user['rss_kb'],
            'vsz_kb': user['vsz_kb'],
        })
    total_users = len(output_users)
    if args.user_limit > 0:
        output_users = output_users[:args.user_limit]

    # 统一百分比字段的小数位
    for key in list(cpu.keys()):
        if key.endswith('_pct'):
            cpu[key] = round(cpu[key], 2)
    for item in cpu.get('per_cpu', []):
        for key in list(item.keys()):
            if key.endswith('_pct'):
                item[key] = round(item[key], 2)

    memory = {
        'total_kb': mem['total_kb'],
        'used_kb': mem['used_kb'],
        'available_kb': mem['available_kb'],
        'buffers_kb': mem['buffers_kb'],
        'cached_kb': mem['cached_kb'],
        'used_pct': round(mem['used_kb'] * 100.0 / mem_total, 2)
        if mem_total else 0.0,
    }
    swap = {
        'total_kb': mem['swap_total_kb'],
        'used_kb': mem['swap_used_kb'],
        'used_pct': round(mem['swap_used_kb'] * 100.0 /
                          mem['swap_total_kb'], 2)
        if mem['swap_total_kb'] else 0.0,
    }

    running = sum(1 for proc in procs_all
                  if str(proc['state']).startswith('R'))

    return {
        'time': time.strftime('%Y-%m-%d %H:%M:%S',
                              time.localtime(cur['wall'])),
        'hostname': socket.gethostname(),
        'platform': 'Linux' if IS_LINUX else sys.platform,
        'uptime_sec': round(cur['uptime'], 2),
        'loadavg': [round(float(v), 2) for v in cur['loadavg']],
        'tasks': {
            'total': len(procs_all),
            'running': running,
        },
        'cpu': cpu,
        'memory': memory,
        'swap': swap,
        'total_processes': total_matching,
        'total_users': total_users,
        'users': output_users,
        'processes': output_procs,
    }


# ---------------------------------------------------------------------
# 文本渲染
# ---------------------------------------------------------------------

def _section_title(title, width=78):
    title = ' %s ' % title
    pad = max(0, width - len(title))
    left = pad // 2
    right = pad - left
    return '=' * left + title + '=' * right


def _cpu_detail(cpu):
    if 'user_pct' in cpu:
        return ('used %.1f%% [us %.1f sy %.1f ni %.1f id %.1f '
                'wa %.1f hi %.1f si %.1f st %.1f]') % (
            cpu['used_pct'], cpu['user_pct'], cpu['system_pct'],
            cpu['nice_pct'], cpu['idle_pct'], cpu['iowait_pct'],
            cpu['irq_pct'], cpu['softirq_pct'], cpu['steal_pct'])
    return 'used %.1f%% [idle %.1f%%]' % (
        cpu['used_pct'], cpu['idle_pct'])


def _render_text(snap, args):
    lines = []
    lines.append(_section_title('System Overview'))

    lines.append('Host      : %s' % snap['hostname'])
    lines.append('Time      : %s' % snap['time'])
    lines.append('Platform  : %s' % snap['platform'])
    lines.append('Uptime    : %s' % _fmt_uptime(snap['uptime_sec']))
    lines.append('Load      : %.2f  %.2f  %.2f' % tuple(snap['loadavg']))
    lines.append('Tasks     : %d total, %d running' % (
        snap['tasks']['total'], snap['tasks']['running']))

    cpu = snap['cpu']
    lines.append('CPU       : %d cores, %s' % (cpu['cores'], _cpu_detail(cpu)))
    if args.percpu:
        for item in cpu.get('per_cpu', []):
            lines.append('  %-7s : %s' % (item['name'], _cpu_detail(item)))

    mem = snap['memory']
    lines.append('Memory    : used %s / %s (%.1f%%), avail %s, cache %s' % (
        _fmt_size(mem['used_kb']), _fmt_size(mem['total_kb']),
        mem['used_pct'], _fmt_size(mem['available_kb']),
        _fmt_size(mem['buffers_kb'] + mem['cached_kb'])))
    swap = snap['swap']
    lines.append('Swap      : used %s / %s (%.1f%%)' % (
        _fmt_size(swap['used_kb']), _fmt_size(swap['total_kb']),
        swap['used_pct']))
    if not (args.no_user and args.no_proc):
        lines.append('Note      : CPU% is per core (100% = 1 core), '
                     'TOT% is share of total CPU')

    if not args.no_user:
        lines.append('')
        title = 'User Summary'
        if len(snap['users']) != snap.get('total_users', len(snap['users'])):
            title = 'User Summary (top %d of %d, sort: cpu)' % (
                len(snap['users']), snap['total_users'])
        lines.append(_section_title(title))
        if snap['users']:
            rows = []
            for user in snap['users']:
                rows.append([
                    user['user'],
                    str(user['procs']),
                    '%.1f' % user['cpu_pct'],
                    '%.1f' % user['cpu_total_pct'],
                    '%.1f' % user['mem_pct'],
                    _fmt_size(user['rss_kb']),
                    _fmt_size(user['vsz_kb']),
                ])
            lines.extend(_table_lines(
                ['USER', 'PROCS', 'CPU%', 'TOT%', 'MEM%', 'RSS', 'VSZ'],
                rows, right_cols={1, 2, 3, 4, 5, 6}))
        else:
            lines.append('(no matching processes)')

    if not args.no_proc:
        lines.append('')
        scope = 'top %d' % args.limit if args.limit > 0 else 'all'
        if len(snap['processes']) != snap['total_processes']:
            scope += ' of %d' % snap['total_processes']
        lines.append(_section_title('Processes (%s, sort: %s)' % (
            scope, args.sort)))

        procs = snap['processes']
        if not procs:
            lines.append('(no matching processes)')
        else:
            headers = ['USER', 'PID', 'PPID', '%CPU', 'TOT%', '%MEM',
                       'RSS', 'STATE', 'COMMAND']
            raw_rows = []
            for proc in procs:
                command = proc['command'].replace('\n', ' ').replace('\t', ' ')
                raw_rows.append([
                    proc['user'],
                    str(proc['pid']),
                    str(proc['ppid']),
                    '%.1f' % proc['cpu_pct'],
                    '%.1f' % proc['cpu_total_pct'],
                    '%.1f' % proc['mem_pct'],
                    _fmt_size(proc['rss_kb']),
                    str(proc['state']),
                    command,
                ])
            fixed_widths = [len(headers[i]) for i in range(8)]
            for row in raw_rows:
                for i in range(8):
                    if len(row[i]) > fixed_widths[i]:
                        fixed_widths[i] = len(row[i])
            fixed_total = sum(fixed_widths) + 2 * (len(headers) - 1)
            term_cols = shutil.get_terminal_size((120, 24)).columns
            cmd_width = max(24, term_cols - fixed_total)
            for row in raw_rows:
                row[8] = _truncate(row[8], cmd_width)
            lines.extend(_table_lines(
                headers, raw_rows, right_cols={1, 2, 3, 4, 5, 6}))

    return '\n'.join(lines)


# ---------------------------------------------------------------------
# 参数解析与主流程
# ---------------------------------------------------------------------

def _parse_args(argv):
    parser = argparse.ArgumentParser(
        description='Query system statistics (CPU / memory / per-user / processes).',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''examples:
  %(prog)s                      # one snapshot (1s sampling interval)
  %(prog)s -d 2 -n 5            # 5 snapshots with 2s interval
  %(prog)s -u root -l 10        # top 10 processes of root
  %(prog)s -s mem --percpu      # sort by memory, show per-CPU usage
  %(prog)s --json | jq .memory  # JSON output
''')
    parser.add_argument('-d', '--interval', type=float, default=1.0,
                        help='sampling interval in seconds (default: 1.0)')
    parser.add_argument('-n', '--iterations', type=int, default=1,
                        help='number of snapshots, 0 = continuous (default: 1)')
    parser.add_argument('-l', '--limit', type=int, default=15,
                        help='max processes in output, 0 = all (default: 15)')
    parser.add_argument('-a', '--all', action='store_true',
                        help='show all processes and users')
    parser.add_argument('-U', '--user-limit', type=int, default=15,
                        help='max users in output, 0 = all (default: 15)')
    parser.add_argument('-s', '--sort', choices=('cpu', 'mem', 'pid'),
                        default='cpu',
                        help='sort processes by cpu / mem / pid (default: cpu)')
    parser.add_argument('-u', '--user', action='append', default=[],
                        metavar='USER',
                        help='filter by user name or uid, repeatable')
    parser.add_argument('-p', '--pid', action='append', default=[],
                        metavar='PID[,PID...]',
                        help='filter by PID list, repeatable')
    parser.add_argument('--percpu', action='store_true',
                        help='show per-CPU usage (Linux / macOS)')
    parser.add_argument('--no-user', action='store_true',
                        help='hide per-user summary')
    parser.add_argument('--no-proc', action='store_true',
                        help='hide process table')
    parser.add_argument('--json', action='store_true',
                        help='output JSON (array when -n > 1, NDJSON when -n 0)')

    args = parser.parse_args(argv)
    if args.interval <= 0:
        parser.error('--interval must be > 0')
    if args.limit < 0:
        parser.error('--limit must be >= 0')
    if args.user_limit < 0:
        parser.error('--user-limit must be >= 0')
    if args.iterations < 0:
        parser.error('--iterations must be >= 0')
    if args.all:
        args.limit = 0
        args.user_limit = 0

    user_set = set()
    for item in args.user:
        for token in item.split(','):
            token = token.strip()
            if token:
                user_set.add(token)
    args.user_set = user_set

    pid_set = set()
    for item in args.pid:
        for token in item.split(','):
            token = token.strip()
            if not token:
                continue
            try:
                pid_set.add(int(token))
            except ValueError:
                parser.error('invalid PID: %s' % token)
    args.pid_set = pid_set
    return args


def main(argv=None):
    args = _parse_args(argv)
    continuous = (args.iterations == 0)
    finite_multi = (not continuous and args.iterations > 1)
    json_snaps = []

    prev = _collect_raw()
    count = 0
    try:
        while True:
            time.sleep(args.interval)
            cur = _collect_raw()
            elapsed = cur['mono'] - prev['mono']
            if elapsed <= 0:
                elapsed = args.interval
            snap = _build_snapshot(prev, cur, elapsed, args)
            prev = cur
            count += 1

            if args.json:
                if continuous:
                    print(json.dumps(snap, ensure_ascii=False))
                    sys.stdout.flush()
                else:
                    json_snaps.append(snap)
                    if count >= args.iterations:
                        payload = json_snaps[0] if count == 1 else json_snaps
                        print(json.dumps(payload, ensure_ascii=False, indent=2))
                        break
            else:
                if continuous and sys.stdout.isatty():
                    sys.stdout.write('\033[2J\033[H')
                sys.stdout.write(_render_text(snap, args) + '\n')
                sys.stdout.flush()
                if not continuous and count >= args.iterations:
                    break
                if finite_multi or continuous:
                    sys.stdout.write('\n')

            if not continuous and count >= args.iterations:
                break
    except KeyboardInterrupt:
        if not args.json:
            sys.stdout.write('\n')
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
