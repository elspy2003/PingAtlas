# -*- coding: utf-8 -*-
"""Ping 命令构造与输出解析。

平台差异集中在本模块：
- Windows: ``ping -n 1 -w <ms> -l <size> <host>``，输出英文或中文（系统语言）。
- Linux/麒麟: ``ping -c 1 -W <sec> -s <size> <host>``，子进程强制 LANG=C LC_ALL=C，
  始终得到英文输出；解析器同时对中文/busybox 文本做兜底。
"""

import math
import os
import re
import subprocess
import sys
import threading
import time

IS_WINDOWS = (sys.platform == "win32")

# ---------------------------------------------------------------- 状态定义

STATUS_UNPINGED = "UNPINGED"    # 尚未 Ping 过
STATUS_SUCCESS = "SUCCESS"      # 最近一次成功
STATUS_TIMEOUT = "TIMEOUT"      # 请求超时
STATUS_UNREACHABLE = "UNREACHABLE"  # 目标不可达
STATUS_DNS_FAIL = "DNS_FAIL"    # 名称解析失败
STATUS_ERROR = "ERROR"          # 执行错误（安全软件拦截、ping 缺失等）

STATUS_ORDER = [STATUS_UNPINGED, STATUS_SUCCESS, STATUS_TIMEOUT,
                STATUS_UNREACHABLE, STATUS_DNS_FAIL, STATUS_ERROR]

STATUS_TEXT = {
    STATUS_UNPINGED: u"未Ping",
    STATUS_SUCCESS: u"成功",
    STATUS_TIMEOUT: u"请求超时",
    STATUS_UNREACHABLE: u"目标不可达",
    STATUS_DNS_FAIL: u"解析失败",
    STATUS_ERROR: u"执行错误",
}

# 失败类状态（用于统计“失败数”）
FAIL_STATUSES = (STATUS_TIMEOUT, STATUS_UNREACHABLE, STATUS_DNS_FAIL, STATUS_ERROR)


class PingResult(object):
    """一次 Ping 的结果。"""

    __slots__ = ("status", "rtt", "ttl", "reply_ip", "sent_at", "message",
                 "target_ip")

    def __init__(self, status, rtt=None, ttl=None, reply_ip="", sent_at=None,
                 message="", target_ip=""):
        self.status = status
        self.rtt = rtt            # float，毫秒；仅成功时有值
        self.ttl = ttl            # int 或 None
        self.reply_ip = reply_ip  # str，可能为空
        self.sent_at = sent_at if sent_at is not None else time.time()
        self.message = message
        # 被 ping 地址（ping 输出头部解析出的解析结果），可能为空
        self.target_ip = target_ip

    @property
    def ok(self):
        return self.status == STATUS_SUCCESS


# ---------------------------------------------------------------- 输出解析

# time=1.23 ms / time<1ms / 时间=1ms / 时间<1ms
_RE_RTT = re.compile(r"(?:time|时间)\s*[=<]\s*([0-9]+(?:\.[0-9]+)?)\s*ms", re.I)
# from 10.0.0.1 / 来自 10.0.0.1 的回复（IPv4/IPv6）
_RE_FROM = re.compile(r"(?:from|来自)\s+([0-9a-fA-F:.]+)", re.I)
# TTL=128 / ttl=64
_RE_TTL = re.compile(r"ttl\s*[=:：]\s*(\d+)", re.I)
# 100% loss / 100% 丢失 / Received = 0 / 已接收 = 0
_RE_LOSS100 = re.compile(r"100%|\(0%\)|丢失|已接收\s*=\s*0|Received\s*=\s*0", re.I)
# DNS 失败
_RE_DNS = re.compile(
    u"找不到主机|could not find host|name or service not known|unknown host"
    u"|name resolution|unidentified host|无法解析|解析失败", re.I)
# 目标不可达
_RE_UNREACH = re.compile(
    u"destination host unreachable|destination net unreachable|network is unreachable"
    u"|无法访问|不可达|host unreachable|net unreachable", re.I)
# 执行错误（安全软件拦截 / 常见故障文案）
_RE_EXECERR = re.compile(
    u"传输失败|常见故障|无法传输|一般故障|transmission failed|general failure"
    u"|ping: unknown|拒绝访问|access is denied|not recognized", re.I)
# 超时文案
_RE_TIMEOUT = re.compile(u"请求超时|timed? ?out|超时|request expired", re.I)
# 头部解析目标：Pinging host [ip] / 正在 Ping host [ip] / PING host (ip)
_RE_TARGET_IP = re.compile(
    r"(?:Pinging|正在\s*Ping|PING)\s+[^\s\[\(]+\s*[\[\(]\s*([0-9a-fA-F:.]+)\s*[\]\)]")


_RE_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
_RE_IPV6 = re.compile(r"^[0-9a-fA-F:]+$")


def _looks_like_ip(host):
    """host 是否为 IP 字面量（IPv4 点分或 IPv6 冒分十六进制）。"""
    if not host:
        return False
    if ":" in host:
        return bool(_RE_IPV6.match(host))
    return bool(_RE_IPV4.match(host))


def decode_output(raw):
    """将 ping 输出字节流解码为文本：依次尝试 utf-8 / gbk / latin-1。"""
    if raw is None:
        return u""
    if isinstance(raw, str):
        return raw
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def parse_output(stdout, returncode, host, sent_at):
    """解析 ping 输出，返回 PingResult。

    判定顺序：有 time= → 成功；DNS 文案 → DNS_FAIL；不可达文案 → UNREACHABLE；
    执行错误文案 → ERROR；100% 丢失/超时文案/无回复 → TIMEOUT；其余非零退出 → ERROR。
    """
    text = decode_output(stdout)
    m_tgt = _RE_TARGET_IP.search(text)
    target_ip = m_tgt.group(1) if m_tgt else ""
    if not target_ip and _looks_like_ip(host):
        # R22：IP 字面量主机的 ping 头部无方括号（Pinging 10.1.1.1 with ...），
        # 被 ping 地址即主机本身，超时也不留空
        target_ip = host
    m_rtt = _RE_RTT.search(text)
    if m_rtt:
        rtt = float(m_rtt.group(1))
        m_ttl = _RE_TTL.search(text)
        m_from = _RE_FROM.search(text)
        reply_ip = m_from.group(1).rstrip(":") if m_from else ""
        return PingResult(
            STATUS_SUCCESS, rtt=rtt,
            ttl=int(m_ttl.group(1)) if m_ttl else None,
            reply_ip=reply_ip,
            sent_at=sent_at,
            message=STATUS_TEXT[STATUS_SUCCESS],
            target_ip=target_ip)
    if _RE_DNS.search(text):
        return PingResult(STATUS_DNS_FAIL, sent_at=sent_at, message=STATUS_TEXT[STATUS_DNS_FAIL],
                          target_ip=target_ip)
    if _RE_UNREACH.search(text):
        return PingResult(STATUS_UNREACHABLE, sent_at=sent_at, message=STATUS_TEXT[STATUS_UNREACHABLE],
                          target_ip=target_ip)
    if _RE_EXECERR.search(text):
        return PingResult(STATUS_ERROR, sent_at=sent_at, message=STATUS_TEXT[STATUS_ERROR],
                          target_ip=target_ip)
    if _RE_TIMEOUT.search(text) or _RE_LOSS100.search(text):
        return PingResult(STATUS_TIMEOUT, sent_at=sent_at, message=STATUS_TEXT[STATUS_TIMEOUT],
                          target_ip=target_ip)
    if returncode != 0:
        return PingResult(STATUS_ERROR, sent_at=sent_at, message=STATUS_TEXT[STATUS_ERROR],
                          target_ip=target_ip)
    # 正常结束但没有任何回复行
    return PingResult(STATUS_TIMEOUT, sent_at=sent_at, message=STATUS_TEXT[STATUS_TIMEOUT],
                      target_ip=target_ip)


# ---------------------------------------------------------------- 命令构造

def build_command(host, opts):
    """构造 ping 命令列表。"""
    ping_bin = getattr(opts, "ping_path", "") or ("ping.exe" if IS_WINDOWS else "ping")
    if IS_WINDOWS:
        return [ping_bin, "-n", "1",
                "-w", str(int(getattr(opts, "timeout_ms", 1000))),
                "-l", str(int(getattr(opts, "packet_size", 32))),
                host]
    cmd = [ping_bin, "-c", "1",
           "-W", str(max(1, int(math.ceil(getattr(opts, "timeout_ms", 1000) / 1000.0)))),
           "-s", str(int(getattr(opts, "packet_size", 32)))]
    if ":" in host:  # IPv6 字面量
        cmd.insert(1, "-6")
    cmd.append(host)
    return cmd


def process_timeout(opts):
    """子进程硬超时（秒）：略大于 ping 自身超时，防止进程悬挂。"""
    base = getattr(opts, "timeout_ms", 1000) / 1000.0
    if IS_WINDOWS:
        return base + 4.0
    return base + 3.0


def _child_env():
    """Linux 子进程强制英文 locale；Windows 原样。"""
    if IS_WINDOWS:
        return None
    env = dict(os.environ)
    env["LANG"] = "C"
    env["LC_ALL"] = "C"
    return env


# ---------------------------------------------------------------- 调试日志

_debug_lock = threading.Lock()


def _debug_log_path():
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        d = os.path.join(base, "PingAtlas")
    else:
        d = os.path.join(os.path.expanduser("~"), ".local", "share", "pingatlas")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        return None
    return os.path.join(d, "ping_debug.log")


def debug_log(msg):
    """PINGVIEW_DEBUG_PING=1 时写调试日志（512KB 滚动）。"""
    if not os.environ.get("PINGVIEW_DEBUG_PING"):
        return
    path = _debug_log_path()
    if not path:
        return
    try:
        with _debug_lock:
            if os.path.exists(path) and os.path.getsize(path) > 512 * 1024:
                os.remove(path)
            with open(path, "a", encoding="utf-8") as f:
                f.write(u"[%.3f] %s\n" % (time.time(), msg))
    except OSError:
        pass


# ---------------------------------------------------------------- 执行

def run_ping_sync(host, opts):
    """同步执行一次 ping 并解析。找不到 ping / 权限不足等统一归类为 ERROR。"""
    sent_at = time.time()
    cmd = build_command(host, opts)
    debug_log(u"cmd=%r host=%s" % (cmd, host))
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=_child_env(),
            creationflags=(getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0))
    except FileNotFoundError:
        return PingResult(STATUS_ERROR, sent_at=sent_at,
                          message=u"未找到 ping 命令")
    except OSError as e:
        return PingResult(STATUS_ERROR, sent_at=sent_at,
                          message=u"执行错误: %s" % e)
    try:
        out, _ = proc.communicate(timeout=process_timeout(opts))
    except subprocess.TimeoutExpired:
        # 超时后必须 kill 并回收，防僵尸进程与 fd 泄漏
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.communicate(timeout=5)
        except Exception:
            pass
        debug_log(u"timeout-killed host=%s" % host)
        return PingResult(STATUS_TIMEOUT, sent_at=sent_at,
                          message=STATUS_TEXT[STATUS_TIMEOUT])
    rc = proc.returncode
    result = parse_output(out, rc, host, sent_at)
    debug_log(u"host=%s rc=%s status=%s rtt=%s out=%r" %
              (host, rc, result.status, result.rtt, decode_output(out)[:400]))
    return result