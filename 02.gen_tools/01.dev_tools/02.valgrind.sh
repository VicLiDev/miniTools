#!/usr/bin/env bash
#########################################################################
# File Name: 02.valgrind.sh
# Author: Hongjin Li
# mail: 872648180@qq.com
# Created Time: Mon 29 Jul 2024 11:34:24 AM CST
#########################################################################

# download:
# https://valgrind.org/
# https://valgrind.org/downloads/current.html

# reference:
# https://valgrind.org/docs/manual/dist.readme-android.html
# https://www.cnblogs.com/yucloud/p/armbuild_valgrind3.html

# 遇到的问题：
# 1. sysroot 会指定类似操作系统的环境，sysroot的路径下会有类似 /usr 的文件夹，
#    因此这里sysroot指定的是系统根目录的环境，例如 stdio.h 头文件等，
# 2. 遇到 c preprocessor arm-linux-androideabi-cpp fails sanity check 的问题，
#    这是因为没有正确指定CXX参数导致
# 3. 测试过ndk：android-ndk-r16b，由于它的 platforms/android 中均没有stdio.h
#    文件，因此改用android-ndk-r10d
# 3. 遇到找不到 stdio.h 的问题，这是因为sysroot中，有些android-<num>存在问题，
#    可以切换android-<num>试一下

# riscv64:
#   valgrind 从 3.25.0 才开始支持 RISCV64/Linux, 3.24 及更早的源码里没有
#   riscv64 的 guest 支持. 选 riscv 平台时脚本会检查源码版本, 版本不够会
#   直接报错; 下载 3.25.0 以上版本后, 用 -s/--src 指定源码目录.
#   注意 3.28.0 的 configure 有交叉编译 bug(armv8.2 dotprod 用了
#   AC_RUN_IFELSE), 任何平台交叉编译都会失败, 建议用 3.25.x ~ 3.27.x.

# deploy:
# 看脚本最后的打印

cmd_use_def="false"
cmd_clean="false"
cmd_src=""
cmd_ndk=""
cmd_jobs="`nproc 2>/dev/null || echo 4`"

# 默认源码目录, 可以用 -s/--src 覆盖
vld_src_dir="${HOME}/Projects/valgrind-3.27.0"

sel_tag_vld="vld_b: "

# 平台列表: 名字与 build_<name>() 对应, 增删平台时两边一起改
plt_lst=(
    "android_32"           # Android armv7  32bit
    "android_64"           # Android arm64  64bit
    "linux_32"             # Linux   armv7  32bit(hardfp)
    "linux_64"             # Linux   aarch64 64bit
    "linux_riscv64"        # Linux   riscv64 musl
    "linux_x86_64"         # 宿主 x86_64, 本地调试
    )

# 平台说明: 只用于 usage 打印, 顺序与 plt_lst 一致
plt_desc_lst=(
    "Android armv7 (32bit), NDK gcc"
    "Android arm64 (64bit), NDK gcc"
    "Linux armv7 hardfp (32bit)"
    "Linux aarch64 (64bit)"
    "Linux riscv64 musl (需要 valgrind >= 3.25.0)"
    "Host x86_64, for local debugging"
    )

# 工具链路径, 与 rkBuildMpp.sh 保持一致
android_ndk_dir="${HOME}/work/android/ndk/android-ndk-r10d"
prebuilts_tc_dir="${HOME}/Projects/prebuilts/toolchains"
linux32_tc_dir="${prebuilts_tc_dir}/arm/gcc-arm-8.3-2019.03-x86_64-arm-linux-gnueabihf"
linux64_tc_dir="${prebuilts_tc_dir}/aarch64/gcc-arm-10.3-2021.07-x86_64-aarch64-none-linux-gnu"
riscv64_musl_tc_dir="${prebuilts_tc_dir}/riscv_1860sdk/riscv64/Xuantie-900-gcc-linux-6.6.36-musl64-x86_64-V3.3.0"

# 以下变量由 cfg_<platform> 填充, 供 do_build 使用
cfg_desc=""
cfg_tc_dir=""
cfg_tc_prefix=""
cfg_sysroot=""
cfg_host_tri=""
cfg_target_tri=""
cfg_tmpdir=""
cfg_min_vld=""
cfg_expect_variant=""
cfg_deploy_root=""
cfg_only64bit="false"

# 版本比较: $1 >= $2 返回 0
function ver_ge()
{
    local ver_a="${1}"
    local ver_b="${2}"

    [ -z "${ver_b}" ] && return 0
    [ -z "${ver_a}" ] && return 1
    [ "$(printf '%s\n%s\n' "${ver_a}" "${ver_b}" | sort -V | tail -1)" = "${ver_a}" ]
}

# 取 valgrind 源码版本: 从 configure 里读 PACKAGE_VERSION, 读不到用目录名
function get_vld_version()
{
    local src_dir="${1}"
    local ver=""

    if [ -f "${src_dir}/configure" ]; then
        ver=`sed -n "s/^PACKAGE_VERSION='\([0-9][0-9.]*\)'.*/\1/p" \
            "${src_dir}/configure" | head -1`
    fi
    [ -z "${ver}" ] && ver="${src_dir##*valgrind-}"
    echo "${ver}"
}

# 3.28.0 把 armv8.2 dotprod 的编译检查改成了运行检查, 交叉编译时
# configure 会直接报 "cannot run test program while cross compiling".
# 这里在 configure 之前把它识别出来, 免得用户对着 configure.log 猜原因.
function vld_cross_broken()
{
    local src_dir="${1}"
    local cfg_file=""

    [ -f "${src_dir}/configure.ac" ] && cfg_file="${src_dir}/configure.ac"
    [ -z "${cfg_file}" ] && [ -f "${src_dir}/configure" ] \
        && cfg_file="${src_dir}/configure"
    [ -z "${cfg_file}" ] && return 1

    grep -q "if armv82-a+dotprod is supported for tests" "${cfg_file}"
}

# 导出工具链环境, 并把工具链目录放在 PATH 前面, 避免用到宿主的 ranlib 等
function setup_toolchain()
{
    if [ -z "${cfg_tc_dir}" ]; then
        export AR="ar"
        export RANLIB="ranlib"
        export LD="ld"
        export CC="gcc"
        export CXX="g++"
        log_kv "toolchain" "host (`gcc -dumpmachine`)" 12
        return 0
    fi

    if [ ! -d "${cfg_tc_dir}" ]; then
        log_fail "toolchain dir not exist: ${cfg_tc_dir}"
        return 1
    fi

    export AR="${cfg_tc_dir}/${cfg_tc_prefix}ar"
    export RANLIB="${cfg_tc_dir}/${cfg_tc_prefix}ranlib"
    export LD="${cfg_tc_dir}/${cfg_tc_prefix}ld"
    export CC="${cfg_tc_dir}/${cfg_tc_prefix}gcc"
    export CXX="${cfg_tc_dir}/${cfg_tc_prefix}g++"
    export PATH="${cfg_tc_dir}:${PATH}"

    if [ ! -x "${CC}" ]; then
        log_fail "compiler not found: ${CC}"
        return 1
    fi

    log_kv "toolchain" "${cfg_tc_dir}" 12
    log_kv "compiler"  "`${CC} --version | head -1`" 12
    return 0
}

function print_deploy_hint()
{
    local dst="${cfg_deploy_root}/vld_pre"

    log_title "deploy (${cfg_desc})"
    if [ -z "${cfg_tc_dir}" ]; then
        log_summary "host build, just run: ${PrefixDir}/bin/valgrind"
        return 0
    fi

    log_summary "Manual execution is recommended"
    if [ "${cfg_deploy_root}" = "/usr" ]; then
        log_warn "It is recommended to use the buildroot system for Linux,"
        log_warn "otherwise the relocation information may not be found"
    fi
    log_summary "1. adb shell df -h ${cfg_deploy_root}   # check free space first"
    log_summary "2. adb push ${PrefixDir} ${cfg_deploy_root}/"
    log_summary "3. adb shell chmod -R 777 ${dst}"
    log_summary "4. export PATH=\$PATH:${dst}/bin/"
    log_summary "5. export VALGRIND_LIB=${dst}/libexec/valgrind/"
    log_summary "6. export LD_LIBRARY_PATH=${dst}/libexec/valgrind/"
    log_summary "7. adb shell ls ${dst}/libexec/valgrind/vgpreload*"
    log_summary "   # vgpreload_memcheck is required, otherwise every run"
    log_summary "   # reports '0 allocs' and leak check is meaningless"
}

# 各平台的公共构建流程: 版本检查 -> 工具链 -> configure -> make install
function do_build()
{
    log_title "${m_sel}: ${cfg_desc}"
    log_step 1 3 "prepare toolchain"

    # 1. 源码目录: -s 指定优先, 否则用默认目录
    VLDROOT="${cmd_src:-${vld_src_dir}}"
    if [ ! -d "${VLDROOT}" ]; then
        log_fail "src dir not exist: ${VLDROOT}"
        return 1
    fi

    # 2. 源码版本检查, riscv64 需要 >= 3.25.0
    local vld_ver
    vld_ver=`get_vld_version "${VLDROOT}"`
    log_kv "src dir"     "${VLDROOT}" 12
    log_kv "src version" "${vld_ver}" 12
    if [ -n "${cfg_min_vld}" ] && ! ver_ge "${vld_ver}" "${cfg_min_vld}"; then
        log_fail "${m_sel} needs valgrind >= ${cfg_min_vld}, but ${VLDROOT} is ${vld_ver}"
        log_fail "download: https://valgrind.org/downloads/current.html"
        log_fail "then use -s/--src <dir> to point to the source"
        return 1
    fi

    # 3.28.0 的 configure 不能交叉编译, 直接提示换版本
    if [ -n "${cfg_host_tri}" ] && vld_cross_broken "${VLDROOT}"; then
        log_fail "${VLDROOT} cannot be cross compiled"
        log_fail "(AC_RUN_IFELSE in the armv8.2 dotprod test, 3.28.0 bug)"
        log_fail "please use valgrind 3.25.x ~ 3.27.x, e.g. 3.27.0"
        return 1
    fi

    # 3. 工具链
    setup_toolchain || return 1

    # 4. 构建目录: 每个平台独立, 互不覆盖
    BuildDir="${VLDROOT}/build/${m_sel}"
    PrefixDir="${BuildDir}/vld_pre"
    if [ "${cmd_clean}" = "true" ]; then
        remove_dir "${BuildDir}"
    fi
    create_dir "${PrefixDir}"
    log_setup "${BuildDir}/build.log"     # 此后的日志同时写入构建日志
    log_kv "build dir"  "${BuildDir}"  12
    log_kv "prefix dir" "${PrefixDir}" 12

    # 5. sysroot: 只有 android 需要, linux 工具链自己知道 sysroot
    if [ -n "${cfg_sysroot}" ]; then
        if [ ! -d "${cfg_sysroot}" ]; then
            log_fail "sysroot not exist: ${cfg_sysroot}"
            return 1
        fi
        local sysroot_flag="--sysroot=${cfg_sysroot}"
        export CPPFLAGS="${sysroot_flag} ${CPPFLAGS}"
        export CFLAGS="${sysroot_flag} ${CFLAGS}"
        export CXXFLAGS="${sysroot_flag} ${CXXFLAGS}"
        export LDFLAGS="${sysroot_flag} ${LDFLAGS}"
        log_kv "sysroot" "${cfg_sysroot}" 12
    fi

    # 6. configure: 发布 tarball 自带 configure, git 源码才需要 autogen
    if [ ! -x "${VLDROOT}/configure" ]; then
        log_info "generate configure..."
        ( cd "${VLDROOT}" && ./autogen.sh )
        if [ $? -ne 0 ]; then
            log_fail "generate configure failed"
            return 1
        fi
    fi

    local -a cfg_args=(--prefix="${PrefixDir}")
    if [ -n "${cfg_host_tri}" ]; then
        cfg_args+=(--host="${cfg_host_tri}"
                   --target="${cfg_target_tri:-${cfg_host_tri}}")
    fi
    [ -n "${cfg_tmpdir}" ] && cfg_args+=(--with-tmpdir="${cfg_tmpdir}")
    # 宿主 x86_64 默认会同时构建 32bit 版本, 需要 32bit 头文件;
    # 只建 64bit 可以避免 multilib 依赖
    [ "${cfg_only64bit}" = "true" ] && cfg_args+=(--enable-only64bit)

    log_step 2 3 "config valgrind"
    ( cd "${BuildDir}" && "${VLDROOT}/configure" "${cfg_args[@]}" ) 2>&1 \
        | tee "${BuildDir}/configure.log"
    local cfg_ret=${PIPESTATUS[0]}
    if [ ${cfg_ret} -ne 0 ]; then
        log_fail "configure failed, see ${BuildDir}/configure.log"
        return 1
    fi

    # android 编译必须被识别成 android 平台, 否则编译出来跑不了
    if [ -n "${cfg_expect_variant}" ] \
        && ! grep -q "Platform variant: ${cfg_expect_variant}" \
            "${BuildDir}/configure.log"; then
        log_fail "platform variant is not ${cfg_expect_variant}!"
        log_fail "check NDK/sysroot, see ${BuildDir}/configure.log"
        return 1
    fi

    # 7. build and install
    log_step 3 3 "build valgrind"
    ( cd "${BuildDir}" && make -j"${cmd_jobs}" && make install ) 2>&1 \
        | tee -a "${BuildDir}/build.log"
    if [ ${PIPESTATUS[0]} -ne 0 ]; then
        log_fail "build valgrind failed, see ${BuildDir}/build.log"
        return 1
    fi

    # 8. memcheck 依赖 preload 库接管 malloc, 缺失时 leak check 会静默失效
    local miss=""
    local name
    for name in vgpreload_core vgpreload_memcheck; do
        ls "${PrefixDir}/libexec/valgrind/${name}"-*.so >/dev/null 2>&1 \
            || miss="${miss} ${name}"
    done
    if [ -n "${miss}" ]; then
        log_fail "missing preload libs:${miss}"
        log_fail "heap usage will always be 0 allocs without them"
        return 1
    fi

    log_pass "build ${m_sel} done"
    print_deploy_hint
}

function cfg_android_32()
{
    cfg_desc="Android armv7 (32bit), NDK gcc"
    cfg_tc_dir="${android_ndk_dir}/toolchains/arm-linux-androideabi-4.9/prebuilt/linux-x86_64/bin"
    cfg_tc_prefix="arm-linux-androideabi-"
    cfg_sysroot="${android_ndk_dir}/platforms/android-19/arch-arm"
    cfg_host_tri="armv7-unknown-linux"
    cfg_target_tri="armv7-unknown-linux"
    cfg_tmpdir="/sdcard"
    cfg_expect_variant="android"
    cfg_deploy_root="/vendor"
}

function cfg_android_64()
{
    cfg_desc="Android arm64 (64bit), NDK gcc"
    cfg_tc_dir="${android_ndk_dir}/toolchains/aarch64-linux-android-4.9/prebuilt/linux-x86_64/bin"
    cfg_tc_prefix="aarch64-linux-android-"
    cfg_sysroot="${android_ndk_dir}/platforms/android-21/arch-arm64"
    cfg_host_tri="aarch64-unknown-linux"
    cfg_target_tri="aarch64-unknown-linux"
    cfg_tmpdir="/sdcard"
    cfg_expect_variant="android"
    cfg_deploy_root="/vendor"
}

function cfg_linux_32()
{
    cfg_desc="Linux armv7 hardfp (32bit)"
    cfg_tc_dir="${linux32_tc_dir}/bin"
    cfg_tc_prefix="arm-linux-gnueabihf-"
    cfg_host_tri="armv7-unknown-linux"
    cfg_target_tri="armv7-unknown-linux"
    cfg_deploy_root="/usr"
}

function cfg_linux_64()
{
    cfg_desc="Linux aarch64 (64bit)"
    cfg_tc_dir="${linux64_tc_dir}/bin"
    cfg_tc_prefix="aarch64-none-linux-gnu-"
    cfg_host_tri="aarch64-unknown-linux"
    cfg_target_tri="aarch64-unknown-linux"
    cfg_deploy_root="/usr"
}

function cfg_linux_riscv64()
{
    cfg_desc="Linux riscv64 musl"
    cfg_tc_dir="${riscv64_musl_tc_dir}/bin"
    cfg_tc_prefix="riscv64-unknown-linux-musl-"
    cfg_host_tri="riscv64-unknown-linux-musl"
    cfg_target_tri="riscv64-unknown-linux-musl"
    cfg_min_vld="3.25.0"
    cfg_deploy_root="/usr"
}

function cfg_linux_x86_64()
{
    cfg_desc="host x86_64"
    cfg_only64bit="true"
    cfg_deploy_root="/usr"
}

function build_android_32()          { cfg_android_32;          do_build; }
function build_android_64()          { cfg_android_64;          do_build; }
function build_linux_32()            { cfg_linux_32;            do_build; }
function build_linux_64()            { cfg_linux_64;            do_build; }
function build_linux_riscv64()       { cfg_linux_riscv64;       do_build; }
function build_linux_x86_64()        { cfg_linux_x86_64;        do_build; }

function usage()
{
    local i
    cat <<EOF
Usage: 02.valgrind.sh [options]

  -s|--src <dir>         Valgrind source tree (default: ${vld_src_dir})
  -n|--ndk <dir>         Android NDK dir (default: ${android_ndk_dir})
  -j|--jobs <num>        Parallel make jobs (default: ${cmd_jobs})
  -c|--clean             Remove the platform build dir before building
  -y|--yes               Accept the cached/default choice instead of asking
  -h|--help              Show this help

Build targets:
EOF
    for i in "${!plt_lst[@]}"; do
        printf '  %2d  %-22s %s\n' \
            "${i}" "${plt_lst[${i}]}" "${plt_desc_lst[${i}]}"
    done
}

function parse_args()
{
    # 带值的选项解析完自身再 shift 一次跳过它的值, 循环末尾统一 shift
    while [[ ${#} -gt 0 ]]; do
        case "${1}" in
            -s|--src)     cmd_src="${2}"; shift ;;
            -n|--ndk)     cmd_ndk="${2}"; shift ;;
            -j|--jobs)    cmd_jobs="${2}"; shift ;;
            -c|--clean)   cmd_clean="true" ;;
            -y|--yes)     cmd_use_def="true" ;;
            -h|--help)    usage; exit 0 ;;
            *)            log_fail "Unknown option: ${1}"; usage; exit 1; ;;
        esac
        shift
    done

    # 并行数只能是正整数
    if [[ -n "${cmd_jobs//[0-9]/}" ]] || [ "${cmd_jobs}" -lt 1 ]; then
        log_fail "Invalid jobs: ${cmd_jobs} (>=1)"
        exit 1
    fi

    [ -n "${cmd_ndk}" ] && android_ndk_dir="${cmd_ndk}"

    # print result
    log_sep
    log_kv "cmd_src"     "${cmd_src}"     12
    log_kv "cmd_ndk"     "${android_ndk_dir}" 12
    log_kv "cmd_jobs"    "${cmd_jobs}"    12
    log_kv "cmd_clean"   "${cmd_clean}"   12
    log_kv "cmd_no_ask"  "${cmd_use_def}" 12
    log_sep
    log_out ""
}

function main()
{
    source ${HOME}/bin/_log.sh
    log_setup ""

    parse_args "${@}"

    source ${HOME}/bin/_select_node.sh
    source ${HOME}/bin/_dir_file_opt.sh

    select_node "${sel_tag_vld}" "plt_lst" "m_sel" "platform" "" \
        "${cmd_use_def}"

    build_${m_sel}
}

main "$@"
