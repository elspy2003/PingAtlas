# -*- coding: utf-8 -*-
"""数据模型：HostEntry、主表模型、明细模型、筛选代理、Ping 选项。"""

import collections
import datetime
import time

from PyQt5.QtCore import (QAbstractTableModel, QModelIndex, QSortFilterProxyModel,
                          Qt)
from PyQt5.QtGui import QColor, QPixmap, QPainter, QBrush, QFont

from .pingcmd import (STATUS_UNPINGED, STATUS_SUCCESS, STATUS_TIMEOUT,
                      STATUS_UNREACHABLE, STATUS_DNS_FAIL, STATUS_ERROR,
                      STATUS_TEXT, FAIL_STATUSES)

# 语义色（与 theme.py 调色板一致）
COLOR_SUCCESS = "#2ea043"
COLOR_FAIL = "#f85149"
COLOR_UNPINGED = "#8b909a"
COLOR_INFLIGHT = "#58a6ff"

STATUS_COLORS = {
    STATUS_SUCCESS: COLOR_SUCCESS,
    STATUS_TIMEOUT: COLOR_FAIL,
    STATUS_UNREACHABLE: COLOR_FAIL,
    STATUS_DNS_FAIL: COLOR_FAIL,
    STATUS_ERROR: COLOR_FAIL,
    STATUS_UNPINGED: COLOR_UNPINGED,
}

# ---------------------------------------------------------------- 主表列定义
# (id, 标题, 默认宽度, 是否默认可见)
COLUMNS = [
    ("host",        u"主机名",       150, True),
    ("ip",          u"IP地址",       120, True),
    ("reply_ip",    u"回复IP地址",   110, True),
    ("success",     u"成功数",        70, True),
    ("fail",        u"失败数",        70, True),
    ("percent",     u"失败百分比",    90, True),
    ("status",      u"上次Ping状态", 100, True),
    ("last_rtt",    u"上次响应时间", 100, True),
    ("last_ttl",    u"上次生存时间",  90, True),
    ("avg_rtt",     u"平均响应时间", 100, True),
    ("desc",        u"描述",         180, True),
    ("last_ok_at",  u"最后Ping通时间", 150, True),
    ("last_fail_at", u"最后失败时间", 150, True),
]
COLUMN_IDS = [c[0] for c in COLUMNS]
COLUMN_TITLE = dict((c[0], c[1]) for c in COLUMNS)
COLUMN_WIDTH = dict((c[0], c[2]) for c in COLUMNS)

# 明细表列
DETAIL_COLUMNS = [
    ("sent_at",  u"发送于",       190),
    ("reply_ip", u"回复IP地址",   120),
    ("rtt",      u"响应时间",     110),
    ("ttl",      u"Ping生存时间",  90),
    ("status",   u"Ping状态",     100),
]

TIME_FMT = "%Y-%m-%d %H:%M:%S"


def fmt_time(ts, gmt=False):
    if ts is None:
        return ""
    dt = datetime.datetime.utcfromtimestamp(ts) if gmt else datetime.datetime.fromtimestamp(ts)
    return dt.strftime(TIME_FMT)


def fmt_rtt(rtt):
    if rtt is None:
        return ""
    if rtt < 1:
        return u"%.2f ms" % rtt
    return u"%d ms" % int(round(rtt))


def fmt_percent(success, fail):
    total = success + fail
    if total == 0:
        return "0%"
    p = fail * 100.0 / total
    if p == 0:
        return "0%"
    return "%.2f%%" % p


def category_of(entry):
    """主机当前所属筛选类别：success / fail / unpinged / inflight（互斥且完备）。

    v2.3/R16-R17：成功主机在途**不再**归入 Ping中（仍按成功计）；
    失败/未Ping 主机在途仍归入 Ping中（状态照显 Ping中）。
    """
    if entry.in_flight:
        if entry.last_status == STATUS_SUCCESS:
            return "success"
        return "inflight"
    if entry.last_status == STATUS_UNPINGED and entry.success == 0 and entry.fail == 0:
        return "unpinged"
    if entry.last_status == STATUS_SUCCESS:
        return "success"
    return "fail"


CATEGORY_TEXT = {"success": u"成功", "fail": u"失败",
                 "unpinged": u"未Ping", "inflight": u"Ping中"}


class DetailRecord(object):
    """一条逐次明细（轻量）。"""

    __slots__ = ("sent_at", "reply_ip", "rtt", "ttl", "status")

    def __init__(self, sent_at, reply_ip, rtt, ttl, status):
        self.sent_at = sent_at
        self.reply_ip = reply_ip
        self.rtt = rtt
        self.ttl = ttl
        self.status = status


class HostEntry(object):
    """一台被监控的主机。"""

    def __init__(self, host, desc="", ip="", enabled=True):
        self.host = host
        self.desc = desc
        self.ip = ip
        self.enabled = enabled
        self.in_flight = False                      # 在途标志（与 last_status 解耦）
        self.success = 0
        self.fail = 0
        self.last_status = STATUS_UNPINGED
        self.last_rtt = None
        self.last_ttl = None
        self.reply_ip = ""
        self._rtt_sum = 0.0                         # 仅成功 RTT 累加
        self.last_success_at = None
        self.last_fail_at = None
        self.history = collections.deque()          # maxlen 由历史上限控制
        self.ip_resolved_at = 0.0                   # 反向 DNS 缓存时间戳
        self._avg_rtt = None
        self.update_lc()

    # -- 小写缓存（搜索用，预计算） ------------------------------------
    def update_lc(self):
        self._lc = (self.host.lower(), self.ip.lower(), self.desc.lower())

    # -- 统计 -----------------------------------------------------------
    def record(self, result, history_limit=100):
        """应用一次 PingResult，更新统计与明细。"""
        self.last_status = result.status
        if result.status == STATUS_SUCCESS:
            self.success += 1
            self.last_rtt = result.rtt
            self.last_ttl = result.ttl
            self.reply_ip = result.reply_ip
            self._rtt_sum += (result.rtt or 0.0)
            self.avg_rtt = self._rtt_sum / self.success
            self.last_success_at = result.sent_at
        else:
            self.fail += 1
            self.last_rtt = None
            # last_ttl 保留最近一次成功值（NirSoft 语义：上次生存时间）
            self.avg_rtt = (self._rtt_sum / self.success) if self.success else None
            self.last_fail_at = result.sent_at
        rec = DetailRecord(result.sent_at, result.reply_ip, result.rtt,
                           result.ttl, result.status)
        self.history.append(rec)
        while len(self.history) > history_limit:
            self.history.popleft()

    @property
    def avg_rtt(self):
        return self._avg_rtt

    @avg_rtt.setter
    def avg_rtt(self, v):
        self._avg_rtt = v

    def reset_stats(self):
        self.success = 0
        self.fail = 0
        self.last_status = STATUS_UNPINGED
        self.last_rtt = None
        self.last_ttl = None
        self.reply_ip = ""
        self._rtt_sum = 0.0
        self._avg_rtt = None
        self.last_success_at = None
        self.last_fail_at = None
        self.history.clear()

    def key(self):
        return self.host.strip().lower()


class PingOptions(object):
    """Ping 与界面选项（全部可持久化）。"""

    def __init__(self):
        self.interval = 1.0            # 秒，下限 0.5
        self.timeout_ms = 1000
        self.packet_size = 32
        self.threads = 256             # 16–1024
        self.max_inflight = 256        # 在途上限（背压）
        self.history_limit = 100       # 单主机明细上限
        self.global_detail_limit = 500000
        self.time_gmt = False
        self.export_encoding = "utf-8-sig"   # 或 "gbk"
        self.ping_path = ""
        self.dns_cache_seconds = 300
        self.minimize_to_tray = False
        self.confirm_on_close = True
        self.theme = "dark"            # dark / light
        # 查看类开关
        self.highlight_fail = True
        self.sound_fail = True
        self.always_on_top = False
        self.show_grid = False
        self.show_tips = True
        self.resolve_ip = False
        self.auto_scroll = True
        self.auto_sort = False
        self.show_statusbar = True
        self.show_tray = True
        self.remember_hosts = True
        self.start_immediately = False

    def clamp(self):
        self.interval = max(0.5, float(self.interval))
        self.timeout_ms = max(100, int(self.timeout_ms))
        self.packet_size = max(8, min(65500, int(self.packet_size)))
        self.threads = max(16, min(1024, int(self.threads)))
        self.max_inflight = max(1, min(4096, int(self.max_inflight)))
        self.history_limit = max(1, min(10000, int(self.history_limit)))


# ---------------------------------------------------------------- 主表模型

def _status_dot(color):
    """10px 状态圆点 pixmap（按颜色缓存）。"""
    key = color.name() if hasattr(color, "name") else str(color)
    pm = _DOT_CACHE.get(key)
    if pm is None:
        pm = QPixmap(10, 10)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QBrush(QColor(color)))
        p.setPen(Qt.NoPen)
        p.drawEllipse(0, 0, 10, 10)
        p.end()
        _DOT_CACHE[key] = pm
    return pm


_DOT_CACHE = {}


def category_dot(entry):
    """主机行首圆点颜色：绿=成功、红=失败、灰=未Ping、蓝=进行中。"""
    cat = category_of(entry)
    if cat == "inflight":
        return COLOR_INFLIGHT
    if cat == "success":
        return COLOR_SUCCESS
    if cat == "fail":
        return COLOR_FAIL
    return COLOR_UNPINGED


class HostTableModel(QAbstractTableModel):
    """扁平 list 存储；批量插入用单次 beginInsertRows/endInsertRows。"""

    def __init__(self, parent=None):
        QAbstractTableModel.__init__(self, parent)
        self._entries = []
        self._index = {}                      # key -> entry
        self._row_index = {}                  # key -> 行号（删除后重建）
        self._order = list(COLUMN_IDS)        # 列显示顺序
        self._visible = dict((c[0], c[3]) for c in COLUMNS)

    # -- 列管理 ---------------------------------------------------------
    def column_order(self):
        return list(self._order)

    def set_column_order(self, order):
        valid = [c for c in order if c in COLUMN_TITLE]
        if len(valid) == len(COLUMN_IDS):
            self.beginResetModel()
            self._order = valid
            self.endResetModel()
            return True
        return False

    def is_column_visible(self, col_id):
        return self._visible.get(col_id, True)

    def set_column_visible(self, col_id, visible):
        self._visible[col_id] = bool(visible)

    # -- 数据访问 -------------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(self._entries)

    def columnCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(self._order)

    def entry_at(self, row):
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def entries(self):
        return self._entries

    def index_of(self, entry):
        return self._row_index.get(entry.key())

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal or role != Qt.DisplayRole:
            return None
        if 0 <= section < len(self._order):
            return COLUMN_TITLE.get(self._order[section], "")
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        entry = self.entry_at(index.row())
        if entry is None:
            return None
        col_id = self._order[index.column()] if index.column() < len(self._order) else None
        if role == Qt.DisplayRole:
            return self._cell_text(entry, col_id)
        if role == Qt.ForegroundRole and col_id in ("status",):
            color = STATUS_COLORS.get(entry.last_status, COLOR_UNPINGED)
            # R16：成功主机在途不显 Ping中（保持成功色）；其余在途显蓝
            if entry.in_flight and category_of(entry) != "success":
                color = COLOR_INFLIGHT
            return QBrush(QColor(color))
        if role == Qt.TextAlignmentRole and col_id in (
                "success", "fail", "percent", "last_rtt", "last_ttl", "avg_rtt",
                "last_ttl", "status"):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.DecorationRole and col_id == "host":
            return _status_dot(QColor(category_dot(entry)))
        return None

    def _cell_text(self, entry, col_id):
        gmt = getattr(self, "_gmt", False)
        if col_id == "host":
            return entry.host
        if col_id == "ip":
            return entry.ip
        if col_id == "reply_ip":
            return entry.reply_ip
        if col_id == "success":
            return str(entry.success)
        if col_id == "fail":
            return str(entry.fail)
        if col_id == "percent":
            return fmt_percent(entry.success, entry.fail)
        if col_id == "status":
            return STATUS_TEXT.get(entry.last_status, entry.last_status)
        if col_id == "last_rtt":
            return fmt_rtt(entry.last_rtt)
        if col_id == "last_ttl":
            return "" if entry.last_ttl is None else str(entry.last_ttl)
        if col_id == "avg_rtt":
            return fmt_rtt(getattr(entry, "_avg_rtt", None))
        if col_id == "desc":
            return entry.desc
        if col_id == "last_ok_at":
            return fmt_time(entry.last_success_at, gmt)
        if col_id == "last_fail_at":
            return fmt_time(entry.last_fail_at, gmt)
        return ""

    def set_gmt(self, gmt):
        self._gmt = bool(gmt)

    # -- 变更 -----------------------------------------------------------
    def add_hosts(self, entries):
        """批量添加，按主机名去重（含批内重复）。返回实际添加数。"""
        added = []
        for e in entries:
            k = e.key()
            if not k or k in self._index:
                continue
            added.append(e)
            self._index[k] = e
        if not added:
            return 0
        start = len(self._entries)
        self.beginInsertRows(QModelIndex(), start, start + len(added) - 1)
        self._entries.extend(added)
        for i, e in enumerate(added):
            self._row_index[e.key()] = start + i
        self.endInsertRows()
        return len(added)

    def remove_rows(self, rows):
        """按行号降序删除，返回被删 entry 列表。"""
        removed = []
        for row in sorted(rows, reverse=True):
            if 0 <= row < len(self._entries):
                e = self._entries.pop(row)
                self._index.pop(e.key(), None)
                removed.append(e)
        if removed:
            # 删除频率低：整体重置 + 重建行号索引
            self.beginResetModel()
            self._row_index = dict((e.key(), i)
                                   for i, e in enumerate(self._entries))
            self.endResetModel()
        return removed

    def update_entry(self, entry):
        row = self.index_of(entry)
        if row is None:
            return
        left = self.index(row, 0)
        right = self.index(row, max(0, self.columnCount() - 1))
        self.dataChanged.emit(left, right)

    def update_all(self):
        if not self._entries:
            return
        left = self.index(0, 0)
        right = self.index(len(self._entries) - 1, max(0, self.columnCount() - 1))
        self.dataChanged.emit(left, right)

    def clear_all(self):
        self.beginResetModel()
        self._entries = []
        self._index = {}
        self._row_index = {}
        self.endResetModel()


# ---------------------------------------------------------------- 明细模型

class DetailLogModel(QAbstractTableModel):
    """当前选中主机的逐次 Ping 记录；行首状态圆点 + 状态列同色文字。"""

    def __init__(self, parent=None):
        QAbstractTableModel.__init__(self, parent)
        self._entry = None
        self._gmt = False
        self._shown = 0                     # 已同步给视图的行数

    def set_entry(self, entry):
        self.beginResetModel()
        self._entry = entry
        self._shown = len(entry.history) if entry is not None else 0
        self.endResetModel()

    def entry(self):
        return self._entry

    def set_gmt(self, gmt):
        self._gmt = bool(gmt)
        if self._entry is not None:
            self.layoutChanged.emit()

    def resync(self):
        """history 被外部裁剪（全局上限）后重建视图行。"""
        if self._entry is None:
            return
        self._shown = len(self._entry.history)
        self.layoutChanged.emit()

    def append_record(self, rec):
        """当前主机新增一条明细：显示为倒序（最新在第 0 行），旧行不下移。"""
        if self._entry is None:
            return
        hist = self._entry.history
        n = len(hist)
        if n == self._shown:
            # deque 已满：新记录进第 0 行、最旧记录被移出，行数不变 → 整体重排
            self.layoutChanged.emit()
        else:
            self.beginInsertRows(QModelIndex(), 0, 0)
            self.endInsertRows()
        self._shown = n

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid() or self._entry is None:
            return 0
        return len(self._entry.history)

    def columnCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(DETAIL_COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal or role != Qt.DisplayRole:
            return None
        if 0 <= section < len(DETAIL_COLUMNS):
            return DETAIL_COLUMNS[section][1]
        return None

    def _rec_at(self, row):
        # 显示倒序：第 0 行 = 最新一条（history 末尾）
        if self._entry is None:
            return None
        hist = self._entry.history
        i = len(hist) - 1 - row
        if not (0 <= i < len(hist)):
            return None
        return hist[i]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        rec = self._rec_at(index.row())
        if rec is None:
            return None
        col_id = DETAIL_COLUMNS[index.column()][0]
        if role == Qt.DisplayRole:
            if col_id == "sent_at":
                return fmt_time(rec.sent_at, self._gmt)
            if col_id == "reply_ip":
                return rec.reply_ip
            if col_id == "rtt":
                return fmt_rtt(rec.rtt)
            if col_id == "ttl":
                return "" if rec.ttl is None else str(rec.ttl)
            if col_id == "status":
                return STATUS_TEXT.get(rec.status, rec.status)
        if role == Qt.ForegroundRole and col_id == "status":
            color = STATUS_COLORS.get(rec.status, COLOR_UNPINGED)
            return QBrush(QColor(color))
        if role == Qt.DecorationRole and index.column() == 0:
            return self._dot_pixmap(rec.status)
        return None

    _dot_cache = {}

    @classmethod
    def _dot_pixmap(cls, status):
        color = STATUS_COLORS.get(status, COLOR_UNPINGED)
        pm = cls._dot_cache.get(color)
        if pm is None:
            pm = QPixmap(10, 10)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QBrush(QColor(color)))
            p.setPen(Qt.NoPen)
            p.drawEllipse(0, 0, 10, 10)
            p.end()
            cls._dot_cache[color] = pm
        return pm


# ---------------------------------------------------------------- 筛选代理

def _sort_key(entry, col_id):
    """排序键：(有无值, 值)。无值 (0, 0.0) 排前；同列内值类型一致可比较。"""
    if col_id in ("success", "fail"):
        return (1, float(getattr(entry, col_id)))
    if col_id == "percent":
        total = entry.success + entry.fail
        if total:
            return (1, entry.fail * 100.0 / total)
        return (0, 0.0)
    if col_id == "last_rtt":
        return (1, float(entry.last_rtt)) if entry.last_rtt is not None else (0, 0.0)
    if col_id == "avg_rtt":
        v = getattr(entry, "_avg_rtt", None)
        return (1, float(v)) if v is not None else (0, 0.0)
    if col_id == "last_ttl":
        return (1, float(entry.last_ttl)) if entry.last_ttl is not None else (0, 0.0)
    if col_id == "last_ok_at":
        return (1, float(entry.last_success_at)) if entry.last_success_at else (0, 0.0)
    if col_id == "last_fail_at":
        return (1, float(entry.last_fail_at)) if entry.last_fail_at else (0, 0.0)
    if col_id == "host":
        return (1, entry.host.lower())
    if col_id == "ip":
        return (1, entry.ip.lower())
    if col_id == "reply_ip":
        return (1, entry.reply_ip.lower())
    if col_id == "desc":
        return (1, entry.desc.lower())
    if col_id == "status":
        return (1, STATUS_TEXT.get(entry.last_status, "").lower())
    return (1, entry.key())


class FilterProxyModel(QSortFilterProxyModel):
    """状态多选（并集）+ 搜索（AND）。静态排序：节流边界手动 sort。"""

    def __init__(self, parent=None):
        QSortFilterProxyModel.__init__(self, parent)
        self._statuses = set()      # 空 = 全部
        self._search = ""
        self._monitor_running = False
        self.setDynamicSortFilter(False)

    def set_monitor_running(self, running):
        """R26：Ping中筛选=监视运行期全部启用主机；停止后为空。"""
        if self._monitor_running != bool(running):
            self._monitor_running = bool(running)
            self.invalidateFilter()

    def monitor_running(self):
        return self._monitor_running

    def set_status_filter(self, statuses):
        self._statuses = set(statuses)
        self.invalidateFilter()

    def status_filter(self):
        return set(self._statuses)

    def set_search_text(self, text):
        self._search = (text or "").strip().lower()
        self.invalidateFilter()

    def search_text(self):
        return self._search

    def filterAcceptsRow(self, source_row, source_parent):
        src = self.sourceModel()
        if src is None:
            return True
        entry = src.entry_at(source_row) if hasattr(src, "entry_at") else None
        if entry is None:
            return True
        if self._statuses:
            cat = category_of(entry)
            if ("inflight" in self._statuses and self._monitor_running
                    and entry.enabled):
                # R26：Ping中=监视运行期全部启用主机（在途+结果后等待下一轮）
                pass
            elif cat in self._statuses and cat != "inflight":
                pass
            elif ("fail" in self._statuses
                  and entry.last_status in FAIL_STATUSES):
                # R17：失败筛选含“上次失败且在途”的主机
                pass
            else:
                return False
        if self._search:
            lc = getattr(entry, "_lc", None)
            if lc is None:
                entry.update_lc()
                lc = entry._lc
            if (self._search not in lc[0] and self._search not in lc[1]
                    and self._search not in lc[2]):
                return False
        return True

    def lessThan(self, left, right):
        """按当前排序列比较（auto_sort 开启时状态优先，再按列）。

        数值列按数值、时间列按时间戳、文本列按小写字符串；空值统一排前，
        同值以主机名作稳定 tiebreak。
        """
        src = self.sourceModel()
        if src is None:
            return QSortFilterProxyModel.lessThan(self, left, right)
        le = src.entry_at(left.row())
        re_ = src.entry_at(right.row())
        if le is None or re_ is None:
            return False
        if getattr(self, "_sort_by_status", False):
            rank = {"fail": 0, "inflight": 1, "success": 2, "unpinged": 3}
            rc = rank.get(category_of(le), 9) - rank.get(category_of(re_), 9)
            if rc != 0:
                return rc < 0
        col_id = self._column_id_at(left.column(), src)
        lk = _sort_key(le, col_id)
        rk = _sort_key(re_, col_id)
        if lk != rk:
            return lk < rk
        return le.key() < re_.key()

    @staticmethod
    def _column_id_at(col, src):
        if hasattr(src, "column_order"):
            order = src.column_order()
            if 0 <= col < len(order):
                return order[col]
        return None

    def set_sort_by_status(self, enabled):
        self._sort_by_status = bool(enabled)