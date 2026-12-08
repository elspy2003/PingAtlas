# -*- coding: utf-8 -*-
"""pingcmd 解析测试：Linux 英文/中文、busybox、Windows 中英文、IPv6、DNS、超时。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pingatlas import pingcmd
from pingatlas.pingcmd import (parse_output, build_command, run_ping_sync,
                                  STATUS_SUCCESS, STATUS_TIMEOUT,
                                  STATUS_UNREACHABLE, STATUS_DNS_FAIL,
                                  STATUS_ERROR)


class TestParseLinux(unittest.TestCase):
    def test_success_english(self):
        out = ("PING 10.0.0.1 (10.0.0.1) 56(84) bytes of data.\n"
               "64 bytes from 10.0.0.1: icmp_seq=1 ttl=64 time=0.041 ms\n")
        r = parse_output(out, 0, "10.0.0.1", 0)
        self.assertEqual(r.status, STATUS_SUCCESS)
        self.assertAlmostEqual(r.rtt, 0.041)
        self.assertEqual(r.ttl, 64)
        self.assertEqual(r.reply_ip, "10.0.0.1")

    def test_success_chinese(self):
        out = (u"正在 Ping 10.0.0.1 (10.0.0.1) 具有 32 字节的数据:\n"
               u"来自 10.0.0.1 的回复: 字节=32 时间=1ms TTL=64\n")
        r = parse_output(out.encode("gbk"), 0, "10.0.0.1", 0)
        self.assertEqual(r.status, STATUS_SUCCESS)
        self.assertAlmostEqual(r.rtt, 1.0)
        self.assertEqual(r.ttl, 64)

    def test_busybox(self):
        out = "64 bytes from 192.168.1.1: seq=0 ttl=64 time=0.123 ms\n"
        r = parse_output(out, 0, "192.168.1.1", 0)
        self.assertEqual(r.status, STATUS_SUCCESS)
        self.assertAlmostEqual(r.rtt, 0.123)

    def test_timeout_chinese(self):
        # v2：中文兜底 100% 丢失 → 超时
        out2 = (u"正在 Ping 10.0.0.1 具有 32 字节的数据:\n"
                u"\n10.0.0.1 的 Ping 统计信息:\n"
                u"    数据包: 已发送 = 1，已接收 = 0，丢失 = 1 (100% 丢失)，\n")
        r = parse_output(out2.encode("gbk"), 1, "10.0.0.1", 0)
        self.assertEqual(r.status, STATUS_TIMEOUT)

    def test_timeout_english(self):
        out = ("PING 10.0.0.1 (10.0.0.1) 56(84) bytes of data.\n"
               "\n--- 10.0.0.1 ping statistics ---\n"
               "1 packets transmitted, 0 received, 100% packet loss, time 0ms\n")
        r = parse_output(out, 1, "10.0.0.1", 0)
        self.assertEqual(r.status, STATUS_TIMEOUT)

    def test_unreachable(self):
        out = ("PING 10.0.0.1 (10.0.0.1) 56(84) bytes of data.\n"
               "From 10.0.0.2 icmp_seq=1 Destination Host Unreachable\n")
        r = parse_output(out, 1, "10.0.0.1", 0)
        self.assertEqual(r.status, STATUS_UNREACHABLE)

    def test_dns_fail(self):
        out = ("ping: nohost.invalid: Name or service not known\n")
        r = parse_output(out, 2, "nohost.invalid", 0)
        self.assertEqual(r.status, STATUS_DNS_FAIL)

    def test_dns_fail_chinese(self):
        out = u"ping: 找不到主机 nohost\n"
        r = parse_output(out.encode("gbk"), 2, "nohost", 0)
        self.assertEqual(r.status, STATUS_DNS_FAIL)

    def test_ipv6(self):
        out = ("64 bytes from ::1: icmp_seq=1 ttl=64 time=0.041 ms\n")
        r = parse_output(out, 0, "::1", 0)
        self.assertEqual(r.status, STATUS_SUCCESS)
        self.assertEqual(r.reply_ip, "::1")


class TestParseWindows(unittest.TestCase):
    def test_success_english(self):
        out = (u"\nPinging 127.0.0.1 with 32 bytes of data:\n"
               u"Reply from 127.0.0.1: bytes=32 time<1ms TTL=128\n")
        r = parse_output(out.encode("gbk"), 0, "127.0.0.1", 0)
        self.assertEqual(r.status, STATUS_SUCCESS)
        self.assertLessEqual(r.rtt, 1)
        self.assertEqual(r.ttl, 128)

    def test_success_chinese(self):
        out = (u"\n正在 Ping 127.0.0.1 具有 32 字节的数据:\n"
               u"来自 127.0.0.1 的回复: 字节=32 时间=1ms TTL=128\n")
        r = parse_output(out.encode("gbk"), 0, "127.0.0.1", 0)
        self.assertEqual(r.status, STATUS_SUCCESS)
        self.assertEqual(r.ttl, 128)

    def test_timeout_english(self):
        out = (u"\nPinging 10.0.0.1 with 32 bytes of data:\n"
               u"Request timed out.\n")
        r = parse_output(out.encode("gbk"), 0, "10.0.0.1", 0)
        self.assertEqual(r.status, STATUS_TIMEOUT)

    def test_timeout_chinese(self):
        out = (u"\n正在 Ping 10.0.0.1 具有 32 字节的数据:\n"
               u"请求超时。\n")
        r = parse_output(out.encode("gbk"), 0, "10.0.0.1", 0)
        self.assertEqual(r.status, STATUS_TIMEOUT)

    def test_exec_error_blocked(self):
        # v2/R3：360 拦截表现 “PING：传输失败。常见故障。”
        out = u"\nPING：传输失败。常见故障。\n"
        r = parse_output(out.encode("gbk"), 1, "127.0.0.1", 0)
        self.assertEqual(r.status, STATUS_ERROR)

    def test_dns_fail_windows(self):
        out = (u"\nPing 请求找不到主机 nohost。请检查该名称，然后重试。\n")
        r = parse_output(out.encode("gbk"), 1, "nohost", 0)
        self.assertEqual(r.status, STATUS_DNS_FAIL)


class TestCommand(unittest.TestCase):
    class _Opts(object):
        ping_path = ""
        timeout_ms = 1000
        packet_size = 32

    def test_windows_cmd(self):
        if not pingcmd.IS_WINDOWS:
            self.skipTest("windows only")
        cmd = build_command("10.0.0.1", self._Opts())
        self.assertIn("-n", cmd)
        self.assertIn("-w", cmd)
        self.assertEqual(cmd[cmd.index("-w") + 1], "1000")

    def test_linux_cmd(self):
        if pingcmd.IS_WINDOWS:
            self.skipTest("linux only")
        cmd = build_command("10.0.0.1", self._Opts())
        self.assertIn("-c", cmd)
        self.assertIn("-W", cmd)
        cmd6 = build_command("fd00::1", self._Opts())
        self.assertIn("-6", cmd6)

    def test_missing_ping_error(self):
        class Opts(self._Opts):
            ping_path = "/nonexistent/ping-binary-xyz"
        r = run_ping_sync("127.0.0.1", Opts())
        self.assertEqual(r.status, STATUS_ERROR)


class TestTargetIp(unittest.TestCase):
    """R21：从 ping 输出头部解析被 ping 的 IP（超时也有头部行）。"""

    def test_windows_chinese_timeout(self):
        out = (u"正在 Ping www.baidu.com [2408:871a:2100:0:0:0:0:2008] "
               u"具有 32 字节的数据:\n"
               u"请求超时。\n请求超时。\n")
        r = parse_output(out.encode("gbk"), 0, "www.baidu.com", 0)
        self.assertEqual(r.status, STATUS_TIMEOUT)
        self.assertEqual(r.target_ip, "2408:871a:2100:0:0:0:0:2008")

    def test_windows_english_success(self):
        out = ("Pinging example.com [93.184.216.34] with 32 bytes of data:\n"
               "Reply from 93.184.216.34: bytes=32 time=9ms TTL=54\n")
        r = parse_output(out, 0, "example.com", 0)
        self.assertEqual(r.status, STATUS_SUCCESS)
        self.assertEqual(r.target_ip, "93.184.216.34")

    def test_linux_paren(self):
        out = ("PING example.com (93.184.216.34) 56(84) bytes of data.\n"
               "64 bytes from 93.184.216.34: icmp_seq=1 ttl=54 time=9 ms\n")
        r = parse_output(out, 0, "example.com", 0)
        self.assertEqual(r.target_ip, "93.184.216.34")

    def test_ip_literal_no_brackets(self):
        # 实测 Windows：IP 字面量头部无方括号，超时必须回退到主机本身
        out = ("Pinging 10.1.1.1 with 32 bytes of data:\n"
               "Request timed out.\n")
        r = parse_output(out, 1, "10.1.1.1", 0)
        self.assertEqual(r.status, STATUS_TIMEOUT)
        self.assertEqual(r.target_ip, "10.1.1.1")

    def test_hostname_without_brackets_stays_empty(self):
        out = "Some odd output without header.\n"
        r = parse_output(out, 1, "no-such-host.invalid", 0)
        self.assertEqual(r.target_ip, "")


if __name__ == "__main__":
    unittest.main()