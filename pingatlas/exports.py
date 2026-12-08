# -*- coding: utf-8 -*-
"""导出：CSV / TXT / JSON / HTML / 剪贴板 TSV。

6000 行规模一律分块流式写入（列表 join 后一次 write），避免拼接巨型字符串。
"""

import csv
import io
import json
import os
import time

from . import __version__
from .models import fmt_time, fmt_rtt, fmt_percent, STATUS_TEXT
from .pingcmd import STATUS_SUCCESS, STATUS_UNPINGED

CHUNK = 500

EXPORT_HEADERS = [
    u"主机名", u"IP地址", u"回复IP地址", u"成功数", u"失败数", u"失败百分比",
    u"上次Ping状态", u"上次响应时间", u"上次生存时间", u"平均响应时间",
    u"描述", u"最后Ping通时间", u"最后失败时间",
]


def default_export_dir():
    d = os.path.join(os.path.expanduser("~"), "PingAtlas导出")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def _row_values(entry, gmt=False):
    return [
        entry.host, entry.ip, entry.reply_ip,
        str(entry.success), str(entry.fail),
        fmt_percent(entry.success, entry.fail),
        STATUS_TEXT.get(entry.last_status, entry.last_status),
        fmt_rtt(entry.last_rtt),
        "" if entry.last_ttl is None else str(entry.last_ttl),
        fmt_rtt(getattr(entry, "_avg_rtt", None)),
        entry.desc,
        fmt_time(entry.last_success_at, gmt),
        fmt_time(entry.last_fail_at, gmt),
    ]


def _esc(s):
    return s.replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")


# ---------------------------------------------------------------- CSV
def export_csv(entries, path, encoding="utf-8-sig", gmt=False):
    """流式写 CSV：每 CHUNK 行 flush 一次。"""
    with open(path, "w", encoding=encoding, errors="replace", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(EXPORT_HEADERS)
        rows = []
        for e in entries:
            rows.append(_row_values(e, gmt))
            if len(rows) >= CHUNK:
                writer.writerows(rows)
                f.flush()
                rows = []
        if rows:
            writer.writerows(rows)
    return path


# ---------------------------------------------------------------- TXT（按列对齐）
def _vis_width(s):
    return sum(2 if ord(c) > 127 else 1 for c in s)


def export_txt(entries, path, encoding="utf-8-sig", gmt=False):
    widths = [max(_vis_width(h), 10) for h in EXPORT_HEADERS]
    header = u" | ".join(h + u" " * max(0, w - _vis_width(h))
                         for h, w in zip(EXPORT_HEADERS, widths))
    sep = u"-+-".join(u"-" * w for w in widths)
    with open(path, "w", encoding=encoding, errors="replace") as f:
        f.write(header + u"\n" + sep + u"\n")
        lines = []
        for e in entries:
            vals = _row_values(e, gmt)
            cells = [v + u" " * max(0, widths[i] - _vis_width(v))
                     for i, v in enumerate(vals)]
            lines.append(u" | ".join(cells))
            if len(lines) >= CHUNK:
                f.write(u"\n".join(lines) + u"\n")
                f.flush()
                lines = []
        if lines:
            f.write(u"\n".join(lines) + u"\n")
    return path


# ---------------------------------------------------------------- JSON
def export_json(entries, path, gmt=False):
    """分块写 JSON（手写结构，避免一次性构建大对象）。"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(u'{\n "app": "PingAtlas",\n "version": "%s",\n'
                u' "exported_at": "%s",\n "hosts": [\n'
                % (__version__, fmt_time(time.time(), gmt)))
        parts = []
        for e in entries:
            parts.append(json.dumps({
                "host": e.host, "ip": e.ip, "reply_ip": e.reply_ip,
                "success": e.success, "fail": e.fail,
                "percent": fmt_percent(e.success, e.fail),
                "last_status": e.last_status,
                "last_status_text": STATUS_TEXT.get(e.last_status, e.last_status),
                "last_rtt_ms": e.last_rtt, "last_ttl": e.last_ttl,
                "avg_rtt_ms": getattr(e, "_avg_rtt", None),
                "desc": e.desc,
                "last_success_at": fmt_time(e.last_success_at, gmt),
                "last_fail_at": fmt_time(e.last_fail_at, gmt),
                "enabled": e.enabled,
                "detail_count": len(e.history),
            }, ensure_ascii=False))
            if len(parts) >= CHUNK:
                f.write(u",\n".join(parts) + u",\n")
                f.flush()
                parts = []
        if parts:
            f.write(u",\n".join(parts))
            f.write(u"\n")
        f.write(u" ]\n}\n")
    return path


# ---------------------------------------------------------------- HTML 报告
_HTML_HEAD = u"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>%s</title>
<style>
 body { font-family: "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
        margin: 24px; color: #1f2328; background: #ffffff; }
 h1 { font-size: 20px; } h2 { font-size: 15px; margin-top: 20px; }
 .meta { color: #57606a; font-size: 12px; margin-bottom: 12px; }
 table { border-collapse: collapse; width: 100%%; font-size: 12px; }
 th, td { border: 1px solid #d0d3d7; padding: 4px 8px; text-align: left; }
 th { background: #eceef0; }
 tr:nth-child(even) td { background: #fafbfc; }
 .ok { color: #1a7f37; font-weight: bold; }
 .fail { color: #cf222e; font-weight: bold; }
 .summary td { border: none; padding: 2px 12px 2px 0; }
</style></head><body>
"""


def export_html(entries, path, title=u"PingAtlas 报告", gmt=False):
    """浅色可打印 HTML 报告：汇总 + 逐行明细，分块写入。"""
    total = len(entries)
    n_ok = sum(1 for e in entries if e.last_status == STATUS_SUCCESS)
    now = fmt_time(time.time(), gmt)
    first = True

    def flush(chunks):
        nonlocal first
        if not chunks:
            return
        with open(path, "w" if first else "a", encoding="utf-8") as f:
            f.write(u"\n".join(chunks) + u"\n")
        first = False

    out = []
    out.append(_HTML_HEAD % _esc(title))
    out.append(u"<h1>%s</h1>" % _esc(title))
    out.append(u'<div class="meta">导出时间：%s ｜ PingAtlas %s ｜ 共 %d 项</div>'
               % (now, __version__, total))
    out.append(u'<table class="summary"><tr>'
               u'<td>总条目：<b>%d</b></td>'
               u'<td>最近一次成功：<b class="ok">%d</b></td>'
               u'<td>最近一次失败：<b class="fail">%d</b></td></tr></table>'
               % (total, n_ok, total - n_ok))
    out.append(u"<h2>全部项目</h2><table><thead><tr>")
    out.append(u"".join(u"<th>%s</th>" % _esc(h) for h in EXPORT_HEADERS))
    out.append(u"</tr></thead><tbody>")
    flush(out)
    out = []
    for e in entries:
        vals = _row_values(e, gmt)
        cells = []
        for i, v in enumerate(vals):
            cls = ""
            if EXPORT_HEADERS[i] == u"上次Ping状态":
                if v == STATUS_TEXT[STATUS_SUCCESS]:
                    cls = u' class="ok"'
                elif v != STATUS_TEXT[STATUS_UNPINGED]:
                    cls = u' class="fail"'
            cells.append(u"<td%s>%s</td>" % (cls, _esc(v)))
        out.append(u"<tr>%s</tr>" % u"".join(cells))
        if len(out) >= CHUNK:
            flush(out)
            out = []
    out.append(u"</tbody></table></body></html>")
    flush(out)
    return path


# ---------------------------------------------------------------- 剪贴板 TSV
def clipboard_tsv(entries, gmt=False):
    """TSV：Excel 可直接粘贴。"""
    lines = [u"\t".join(EXPORT_HEADERS)]
    for e in entries:
        lines.append(u"\t".join(_row_values(e, gmt)))
    return u"\n".join(lines)


# ---------------------------------------------------------------- 明细导出（Ctrl+D）
DETAIL_HEADERS = [u"主机名", u"描述", u"发送于", u"回复IP地址",
                  u"响应时间(ms)", u"TTL", u"状态"]


def _detail_rows(entries, gmt=False):
    for e in entries:
        for rec in e.history:
            yield [e.host, e.desc, fmt_time(rec.sent_at, gmt), rec.reply_ip,
                   "" if rec.rtt is None else ("%.3f" % rec.rtt),
                   "" if rec.ttl is None else str(rec.ttl),
                   STATUS_TEXT.get(rec.status, rec.status)]


def export_details_csv(entries, path, encoding="utf-8-sig", gmt=False):
    with open(path, "w", encoding=encoding, errors="replace", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(DETAIL_HEADERS)
        rows = []
        for row in _detail_rows(entries, gmt):
            rows.append(row)
            if len(rows) >= CHUNK:
                writer.writerows(rows)
                f.flush()
                rows = []
        if rows:
            writer.writerows(rows)
    return path


def export_details_txt(entries, path, encoding="utf-8-sig", gmt=False):
    widths = [16, 20, 20, 16, 14, 6, 12]
    with open(path, "w", encoding=encoding, errors="replace") as f:
        f.write(u" | ".join(h.ljust(w) for h, w in zip(DETAIL_HEADERS, widths)) + u"\n")
        lines = []
        for row in _detail_rows(entries, gmt):
            cells = [str(v).ljust(w) for v, w in zip(row, widths)]
            lines.append(u" | ".join(cells))
            if len(lines) >= CHUNK:
                f.write(u"\n".join(lines) + u"\n")
                f.flush()
                lines = []
        if lines:
            f.write(u"\n".join(lines) + u"\n")
    return path


def export_details_json(entries, path, gmt=False):
    with open(path, "w", encoding="utf-8") as f:
        f.write(u'{\n "app": "PingAtlas",\n "version": "%s",\n'
                u' "exported_at": "%s",\n "details": [\n'
                % (__version__, fmt_time(time.time(), gmt)))
        parts = []
        for e in entries:
            for rec in e.history:
                parts.append(json.dumps({
                    "host": e.host, "desc": e.desc,
                    "sent_at": fmt_time(rec.sent_at, gmt),
                    "reply_ip": rec.reply_ip,
                    "rtt_ms": rec.rtt, "ttl": rec.ttl,
                    "status": rec.status,
                    "status_text": STATUS_TEXT.get(rec.status, rec.status),
                }, ensure_ascii=False))
                if len(parts) >= CHUNK:
                    f.write(u",\n".join(parts) + u",\n")
                    f.flush()
                    parts = []
        if parts:
            f.write(u",\n".join(parts) + u"\n")
        f.write(u" ]\n}\n")
    return path