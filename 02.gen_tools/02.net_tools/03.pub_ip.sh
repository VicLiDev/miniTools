#!/usr/bin/env bash
#########################################################################
# File Name: 03.pub_ip.sh
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Wed 09 Dec 2026 09:32:52 AM CST
#
# 公网 IP 查询工具
#
# 设计约定:
#   - 对外只暴露一个函数 pubip；其余全部 _pubip_ 前缀，sourced 不污染命名空间
#   - 多源兜底：单个服务不可达/被墙/返回异常时自动切换下一个
#   - 结果做格式校验，避免把 HTML 错误页/跳转页当成 IP 输出
#   - 代理感知：环境里有代理时提示“结果为代理出口 IP”，--no-proxy 可强制直连
#   - 兼容 bash / zsh；跨平台 macOS / Linux；强制 LC_ALL=C 保证解析稳定
#
# 分层（自底向上，互不反向依赖）:
#   0) 配置    _pubip_cfg_*      只读配置，集中管理查询源
#   1) 基础件  _pubip_*          校验 / curl 封装 / 代理探测
#   2) 查询    _pubip_query      多源兜底取 IP，_pubip_geo 取归属地
#   3) 输出    _pubip_print_*    只做格式化，不查询
#   4) 入口    pubip             参数解析 + 校验 + 输出
#########################################################################

# =====================================================================
# 0) 配置（集中管理；换查询源只改这里）
# =====================================================================
_pubip_cfg_src4()
{
    echo "https://api.ipify.org \
https://ifconfig.me/ip \
https://ipinfo.io/ip \
https://icanhazip.com \
https://4.ipw.cn \
https://ip.3322.net"
}

_pubip_cfg_src6()
{
    echo "https://api6.ipify.org \
https://ifconfig.me/ip \
https://icanhazip.com \
https://6.ipw.cn \
https://ipv6.icanhazip.com"
}

_pubip_cfg_geo_url()    { echo "https://ipinfo.io"; }
_pubip_cfg_def_timeout() { echo "5"; }

# =====================================================================
# 1) 基础件（校验 / 请求 / 代理探测）
# =====================================================================

# --- 1.1 数值 & IP 校验 ---
_pubip_is_posint() { case "$1" in ''|*[!0-9]*) return 1;; esac; [ "$1" -gt 0 ]; }

# 严格 IPv4: 四段十进制，每段 0~255
_pubip_valid4()
{
    [ -n "$1" ] || return 1
    printf '%s\n' "$1" | awk -F. '
        NF != 4 { exit 1 }
        { for (i = 1; i <= 4; i++) if ($i !~ /^[0-9]+$/ || $i < 0 || $i > 255) exit 1 }
        { exit 0 }'
}

# IPv6: 至少两个冒号，且只含十六进制/冒号/点（兼容 ::ffff:1.2.3.4）
_pubip_valid6()
{
    [ -n "$1" ] || return 1
    case "$1" in
        *:*:*) ;;
        *) return 1;;
    esac
    printf '%s' "$1" | grep -qE '^[0-9a-fA-F:.]+$'
}

# --- 1.2 网络请求 ---
# 统一 curl: 第一个参数是地址族("4"/"6"/空)，其余透传
_pubip_curl()
{
    local fam="$1"; shift
    local -a opts
    opts=(curl -fsSL --connect-timeout "$_PUBIP_TIMEOUT" --max-time "$_PUBIP_MAXTIME")
    [ "$fam" = "4" ] && opts+=(-4)
    [ "$fam" = "6" ] && opts+=(-6)
    [ "$_PUBIP_NOPROXY" = "1" ] && opts+=(--noproxy '*')
    "${opts[@]}" "$@"
}

# --- 1.3 代理探测（只报告，不修改环境）---
# 命中则输出 "NAME=value"，未设置返回 1
_pubip_proxy_env()
{
    local v val
    for v in all_proxy ALL_PROXY https_proxy HTTPS_PROXY http_proxy HTTP_PROXY; do
        eval "val=\${$v:-}"
        [ -n "$val" ] && { printf '%s=%s' "$v" "$val"; return 0; }
    done
    return 1
}

# =====================================================================
# 2) 查询（多源兜底）
# =====================================================================

# 输出 "<ip> <provider>"；全部失败返回 1
_pubip_query()
{
    local fam="$1" url out
    local -a srcs
    if [ "$fam" = "6" ]; then
        srcs=($(_pubip_cfg_src6))
    else
        srcs=($(_pubip_cfg_src4))
    fi

    for url in "${srcs[@]}"; do
        out=$(_pubip_curl "$fam" "$url" 2>/dev/null | tr -d '[:space:]')
        if [ "$fam" = "6" ]; then
            _pubip_valid6 "$out" && { printf '%s %s\n' "$out" "$url"; return 0; }
        else
            _pubip_valid4 "$out" && { printf '%s %s\n' "$out" "$url"; return 0; }
        fi
    done
    return 1
}

# 输出 "国家 省 市 ISP"（缺失字段自动省略）；失败返回 1
_pubip_geo()
{
    local ip="$1" j
    j=$(_pubip_curl "" "$(_pubip_cfg_geo_url)/${ip}/json" 2>/dev/null) || return 1
    [ -z "$j" ] && return 1

    printf '%s' "$j" | tr -d '\n' | awk '
        function field(k,   s) {
            if (match($0, "\"" k "\": *\"[^\"]*\"") == 0) return ""
            s = substr($0, RSTART, RLENGTH)
            sub(/^"[^"]*": *"/, "", s)
            sub(/"$/, "", s)
            return s
        }
        {
            n = field("country"); r = field("region")
            c = field("city");    o = field("org")
            sub(/^AS[0-9]+ /, "", o)
            printf "%s %s %s %s", n, r, c, o
        }' | sed -e 's/  */ /g' -e 's/^ //' -e 's/ $//'
}

# =====================================================================
# 3) 输出（只做格式化，不查询）
# =====================================================================
_pubip_json_str()
{
    printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'
}

# <ip> <geo> -> JSON 值（无 ip 时为 null）
_pubip_json_val()
{
    local ip="$1" g="$2"
    if [ -z "$ip" ]; then
        printf 'null'
    elif [ -z "$g" ]; then
        printf '"%s"' "$(_pubip_json_str "$ip")"
    else
        printf '{"ip":"%s","geo":"%s"}' \
            "$(_pubip_json_str "$ip")" "$(_pubip_json_str "$g")"
    fi
}

# <label> <ip> <src> <geo> <verbose>
_pubip_print_row()
{
    local label="$1" ip="$2" src="$3" g="$4" verbose="$5" line
    line="${label}: ${ip}"
    [ -n "$g" ] && line="${line}  (${g})"
    [ "$verbose" = "1" ] && line="${line}  [来源: ${src}]"
    echo "$line"
}

_pubip_usage()
{
    cat <<'PUBIP_USAGE'
用法: pubip [选项]

查询本机当前的公网出口 IP（IPv4 / IPv6）。

选项:
  (无参数)          同时查询 IPv4 与 IPv6
  -4, --ipv4        只查 IPv4
  -6, --ipv6        只查 IPv6
  -a, --all         同时查 IPv4 与 IPv6 (默认)
  -g, --geo         附加归属地/运营商信息 (ipinfo.io)
  -q, --quiet       只输出 IP，每行一个，便于脚本取值
  -j, --json        以 JSON 输出 {"ipv4":...,"ipv6":...}
  -v, --verbose     显示实际命中的查询源
      --no-proxy    忽略环境代理，强制直连查询
      --timeout N   单次请求超时秒数 (默认 5)
  -h, --help        显示本帮助

示例:
  pubip                     # IPv4 + IPv6
  pubip -4 -g               # 只查 IPv4 并显示归属地
  pubip -q                  # 脚本取值: 第一行即 IPv4
  pubip -j                  # 机器可读的 JSON

说明:
  - 多个公共查询源自动兜底，单源不可用不影响结果
  - 设置了 http_proxy/https_proxy 时，查到的是代理出口 IP
PUBIP_USAGE
}

# =====================================================================
# 4) 入口：参数解析 + 校验 + 输出
# =====================================================================
function pubip()
{
    export LC_ALL=C

    local want4=1 want6=1 quiet=0 json=0 geo=0 verbose=0
    _PUBIP_NOPROXY=0
    _PUBIP_TIMEOUT="$(_pubip_cfg_def_timeout)"
    _PUBIP_MAXTIME="$((_PUBIP_TIMEOUT * 2))"

    while [ $# -gt 0 ]; do
        case "$1" in
            -h|--help) _pubip_usage; return 0;;
            -4|--ipv4) want4=1; want6=0; shift;;
            -6|--ipv6) want4=0; want6=1; shift;;
            -a|--all)  want4=1; want6=1; shift;;
            -q|--quiet) quiet=1; shift;;
            -j|--json) json=1; shift;;
            -g|--geo) geo=1; shift;;
            -v|--verbose) verbose=1; shift;;
            --no-proxy) _PUBIP_NOPROXY=1; shift;;
            --timeout)
                _pubip_is_posint "$2" || { echo "错误: --timeout 必须是正整数 (当前: ${2:-空})" >&2; return 2; }
                _PUBIP_TIMEOUT="$2"; _PUBIP_MAXTIME="$((_PUBIP_TIMEOUT * 2))"; shift 2;;
            --timeout=*)
                _pubip_is_posint "${1#*=}" || { echo "错误: --timeout 必须是正整数 (当前: ${1#*=})" >&2; return 2; }
                _PUBIP_TIMEOUT="${1#*=}"; _PUBIP_MAXTIME="$((_PUBIP_TIMEOUT * 2))"; shift;;
            *) echo "未知参数: $1 (pubip -h 查看帮助)" >&2; return 2;;
        esac
    done

    local ip4="" ip6="" src4="" src6="" geo4="" geo6="" r="" has=0

    if [ "$want4" = "1" ]; then
        r=$(_pubip_query 4) && { ip4="${r%% *}"; src4="${r#* }"; has=1; }
    fi
    if [ "$want6" = "1" ]; then
        r=$(_pubip_query 6) && { ip6="${r%% *}"; src6="${r#* }"; has=1; }
    fi

    if [ "$geo" = "1" ]; then
        [ -n "$ip4" ] && geo4=$(_pubip_geo "$ip4")
        [ -n "$ip6" ] && geo6=$(_pubip_geo "$ip6")
    fi

    if [ "$json" = "1" ]; then
        printf '{"ipv4":%s,"ipv6":%s}\n' \
            "$(_pubip_json_val "$ip4" "$geo4")" \
            "$(_pubip_json_val "$ip6" "$geo6")"
        [ "$has" = "1" ]
        return
    fi

    if [ "$quiet" = "1" ]; then
        [ -n "$ip4" ] && echo "$ip4"
        [ -n "$ip6" ] && echo "$ip6"
        [ "$has" = "1" ]
        return
    fi

    # 代理提示只走 stderr，不污染 stdout（方便重定向取值）
    local penv
    if [ "$_PUBIP_NOPROXY" != "1" ] && penv=$(_pubip_proxy_env); then
        echo "注意: 检测到代理环境 (${penv})，结果为代理出口 IP；直连查询请加 --no-proxy" >&2
    fi

    if [ "$want4" = "1" ]; then
        if [ -n "$ip4" ]; then
            _pubip_print_row "公网 IPv4" "$ip4" "$src4" "$geo4" "$verbose"
        else
            echo "公网 IPv4: (查询失败: 所有源均不可达或返回异常)"
        fi
    fi
    if [ "$want6" = "1" ]; then
        if [ -n "$ip6" ]; then
            _pubip_print_row "公网 IPv6" "$ip6" "$src6" "$geo6" "$verbose"
        else
            echo "公网 IPv6: (查询失败: 无 IPv6 出口或所有源均不可达)"
        fi
    fi

    [ "$has" = "1" ]
}

# =====================================================================
# 被 source 时仅注册函数；直接执行(./03.pub_ip.sh 或 m_pub_ip.sh)时查一次
# =====================================================================
_pubip_is_sourced()
{
    if [ -n "${ZSH_VERSION:-}" ]; then
        case "${ZSH_EVAL_CONTEXT:-}" in *:file*) return 0;; *) return 1;; esac
    fi
    if [ -n "${BASH_VERSION:-}" ]; then
        [ "${BASH_SOURCE[0]:-}" != "$0" ] && return 0 || return 1
    fi
    return 1
}

if ! _pubip_is_sourced; then
    pubip "$@"
fi
