# -*- coding: utf-8 -*-
"""主窗口：菜单/工具栏/筛选条/上下分栏双表格/状态栏/右键菜单/定时器。"""

import os
import socket
import subprocess
import time

from PyQt5.QtCore import Qt, QTimer, QObject, pyqtSignal, QByteArray
from PyQt5.QtGui import QKeySequence, QIcon
from PyQt5.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QTableView, QHeaderView, QSplitter, QLabel,
                             QFileDialog, QMessageBox, QInputDialog, QMenu,
                             QAction, QSystemTrayIcon, QAbstractItemView,
                             QApplication, QDialog, QPlainTextEdit,
                             QDialogButtonBox, QSpinBox, QToolButton,
                             QSizePolicy)

from . import __version__
from .models import (HostEntry, HostTableModel, DetailLogModel, FilterProxyModel,
                     PingOptions, COLUMN_IDS, COLUMN_WIDTH, COLUMN_TITLE,
                     category_of, fmt_time)
from .engine import PingEngine
from .pingcmd import STATUS_SUCCESS
from .config import ConfigStore
from .theme import apply_theme, palette
from .icons import IconSet, app_icon
from .widgets import FilterChipBar, EmptyOverlay, DetailHeader, CATEGORY_TEXT
from .dialogs import (PingOptionsDialog, HostPropertiesDialog,
                      AdvancedOptionsDialog, ColumnSelectDialog, AboutDialog,
                      parse_target_lines, ask_append_or_replace)
from . import exports as exports_mod


class DnsResolver(QObject):
    """异步反向 DNS（并发限制 8，带缓存）。"""

    resolved = pyqtSignal(str, str)   # (host, ip)
    finished = pyqtSignal()

    def __init__(self, parent=None):
        QObject.__init__(self, parent)
        self._stop = False

    def resolve_all(self, jobs, cache_seconds):
        """jobs: [(entry, host)]；缓存未过期且已有 ip 的跳过由调用方过滤。"""
        import threading
        from concurrent.futures import ThreadPoolExecutor

        def worker(host):
            try:
                return host, socket.gethostbyname(host)
            except OSError:
                return host, ""

        def run():
            with ThreadPoolExecutor(max_workers=8) as pool:
                for host, ip in pool.map(worker, [h for _e, h in jobs]):
                    if self._stop:
                        return
                    if ip:
                        self.resolved.emit(host, ip)
            self.finished.emit()

        t = threading.Thread(target=run, daemon=True)
        t.start()

    def abort(self):
        self._stop = True


class AddHostsDialog(QDialog):
    """添加主机（Insert）：多行输入 主机 或 主机|描述。"""

    def __init__(self, parent=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(u"添加主机")
        self.resize(420, 300)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(u"每行一个：主机 或 主机|描述"))
        self.edit = QPlainTextEdit()
        lay.addWidget(self.edit, 1)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def targets(self):
        return parse_target_lines(self.edit.toPlainText())


class MainWindow(QMainWindow):
    def __init__(self, config=None, opts=None, engine=None):
        QMainWindow.__init__(self)
        self.config = config or ConfigStore()
        self.opts = opts or PingOptions()
        self.engine = engine or PingEngine()
        self.engine.configure(self.opts)

        self._dirty = set()
        self._closing = False
        self._tray = None
        self._dns = None
        self._palette_name = self.opts.theme

        self.icons = IconSet(palette(self._palette_name)["icon"])
        self.icons_muted = IconSet(palette(self._palette_name)["text2"])
        self.model = HostTableModel()
        self.proxy = FilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.detail_model = DetailLogModel(self)

        # 筛选条先建，稍后放入工具栏同一行
        self.chipbar = FilterChipBar()
        self.chipbar.statuses_changed.connect(self._on_filter_statuses)
        self.chipbar.search_changed.connect(self._on_search_text)
        self.chipbar.clear_requested.connect(self._on_clear_filters)

        self._build_ui()
        # 记录初始工具提示，供“显示工具提示”开关恢复
        self._tip_map = {}
        for act in self._all_actions():
            if act.toolTip():
                self._tip_map[act] = act.toolTip()
        self.act_stop.setEnabled(False)   # 初始未运行
        self._bind_disabled_icons()
        self._restore_state()
        self._connect_engine()
        self._start_timers()

        if self.opts.minimize_to_tray and self._tray is not None:
            QTimer.singleShot(0, self.hide)

    # ============================================================ UI 构建
    def _build_ui(self):
        self.setWindowTitle(u"PingAtlas · 网络连通性监视")
        self.setWindowIcon(app_icon())
        self.resize(1080, 680)

        self._build_menu()
        self._build_toolbar()

        central = QWidget()
        vlay = QVBoxLayout(central)
        vlay.setContentsMargins(0, 0, 0, 0)
        vlay.setSpacing(0)

        # 上下分栏（筛选条已并入工具行）
        vlay.addWidget(self.toolrow)
        self.splitter = QSplitter(Qt.Vertical)

        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setAlternatingRowColors(True)
        self.view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.view.setSortingEnabled(False)
        self.view.setWordWrap(False)
        self.view.setSortingEnabled(True)   # 点击表头按该列排序
        self.view.verticalHeader().setDefaultSectionSize(26)
        self.view.verticalHeader().setVisible(False)
        self.view.horizontalHeader().setDefaultSectionSize(100)
        self.view.horizontalHeader().setHighlightSections(False)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._main_context_menu)
        self.view.selectionModel().selectionChanged.connect(self._on_selection_changed)
        self.view.doubleClicked.connect(lambda _i: self._show_properties())
        self.overlay_main = EmptyOverlay(self.view)

        bottom = QWidget()
        lay_b = QVBoxLayout(bottom)
        lay_b.setContentsMargins(0, 0, 0, 0)
        lay_b.setSpacing(0)
        self.detail_header = DetailHeader()
        lay_b.addWidget(self.detail_header)
        self.detail_view = QTableView()
        self.detail_view.setModel(self.detail_model)
        self.detail_view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.detail_view.setAlternatingRowColors(True)
        self.detail_view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.detail_view.setWordWrap(False)
        self.detail_view.verticalHeader().setDefaultSectionSize(26)
        self.detail_view.verticalHeader().setVisible(False)
        self.detail_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.detail_view.customContextMenuRequested.connect(self._detail_context_menu)
        lay_b.addWidget(self.detail_view)
        self.overlay_detail = EmptyOverlay(self.detail_view)

        self.splitter.addWidget(self.view)
        self.splitter.addWidget(bottom)
        self.splitter.setSizes([420, 240])
        vlay.addWidget(self.splitter, 1)
        self.setCentralWidget(central)

        # 状态栏
        self.statusBar().setSizeGripEnabled(True)
        self.lbl_status_left = QLabel(u"共 0 项，选中 0 项")
        self.lbl_status_right = QLabel(u"")
        self.statusBar().addWidget(self.lbl_status_left, 1)
        self.statusBar().addPermanentWidget(self.lbl_status_right)

        self._apply_view_options()
        self._apply_column_layout()
        self._apply_palette()

    def _build_menu(self):
        mb = self.menuBar()

        # ---- 文件 ----
        m_file = mb.addMenu(u"文件(F)")
        self.act_add = QAction(self.icons.get("add"), u"添加主机", self)
        self.act_add.setShortcut(QKeySequence("Insert"))
        self.act_add.triggered.connect(self._add_hosts)
        self.act_load = QAction(u"从文件载入地址列表", self)
        self.act_load.setShortcut(QKeySequence("Ctrl+L"))
        self.act_load.triggered.connect(self._load_from_file)
        self.act_savelist = QAction(u"保存地址列表", self)
        self.act_savelist.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.act_savelist.triggered.connect(self._save_address_list)
        self.act_options = QAction(u"Ping 选项", self)
        self.act_options.setShortcut(QKeySequence("F6"))
        self.act_options.triggered.connect(self._ping_options)
        self.act_reset = QAction(self.icons.get("reset"), u"重置", self)
        self.act_reset.setShortcut(QKeySequence("Ctrl+R"))
        self.act_reset.triggered.connect(self._reset)
        self.act_start = QAction(self.icons.get("start"), u"开始", self)
        self.act_start.setShortcut(QKeySequence("F7"))
        self.act_start.triggered.connect(self._start)
        self.act_stop = QAction(self.icons.get("stop"), u"停止", self)
        self.act_stop.setShortcut(QKeySequence("F8"))
        self.act_stop.triggered.connect(self._stop)
        self.act_sound = QAction(self.icons.get("sound"), u"声音", self)   # R9：三处共用
        self.act_sound.setCheckable(True)
        self.act_sound.setChecked(self.opts.sound_fail)
        self.act_sound.triggered.connect(self._on_sound_toggled)
        self.act_savedetail = QAction(self.icons.get("save"), u"保存详细数据", self)
        self.act_savedetail.setShortcut(QKeySequence("Ctrl+D"))
        self.act_savedetail.triggered.connect(self._save_detail_data)
        self.act_props = QAction(self.icons.get("edit"), u"属性", self)
        self.act_props.setShortcut(QKeySequence("Alt+Return"))
        self.act_props.triggered.connect(self._show_properties)
        self.act_exit = QAction(u"退出", self)
        self.act_exit.setShortcut(QKeySequence("Alt+F4"))
        self.act_exit.triggered.connect(self.close)
        for a in (self.act_add, self.act_load, self.act_savelist):
            m_file.addAction(a)
        m_file.addSeparator()
        for a in (self.act_options, self.act_reset, self.act_start, self.act_stop):
            m_file.addAction(a)
        m_file.addSeparator()
        for a in (self.act_sound, self.act_savedetail, self.act_props, self.act_exit):
            m_file.addAction(a)

        # ---- 编辑 ----
        m_edit = mb.addMenu(u"编辑(E)")
        self.act_find = QAction(u"查找", self)
        self.act_find.setShortcut(QKeySequence("Ctrl+F"))
        self.act_find.triggered.connect(self._focus_search)
        self.act_copy = QAction(self.icons.get("copy"), u"复制选定", self)
        self.act_copy.setShortcut(QKeySequence("Ctrl+C"))
        self.act_copy.triggered.connect(self._copy_selected)
        self.act_selectall = QAction(u"全选", self)
        self.act_selectall.setShortcut(QKeySequence("Ctrl+A"))
        self.act_selectall.triggered.connect(self._select_all)
        self.act_selnone = QAction(u"取消全选", self)
        self.act_selnone.setShortcut(QKeySequence("Ctrl+Shift+A"))
        self.act_selnone.triggered.connect(self._select_none)
        self.act_delete = QAction(u"删除主机", self)
        self.act_delete.setShortcut(QKeySequence("Delete"))
        self.act_delete.triggered.connect(self._delete_hosts)
        for a in (self.act_find, self.act_copy, self.act_selectall,
                  self.act_selnone, self.act_delete):
            m_edit.addAction(a)

        # ---- 查看 ----
        m_view = mb.addMenu(u"查看(V)")
        self.act_grid = QAction(u"显示网格线", self)
        self.act_grid.setCheckable(True)
        self.act_grid.setChecked(self.opts.show_grid)
        self.act_grid.triggered.connect(self._on_grid_toggled)
        self.act_tips = QAction(u"显示工具提示", self)
        self.act_tips.setCheckable(True)
        self.act_tips.setChecked(self.opts.show_tips)
        self.act_tips.triggered.connect(self._on_tips_toggled)
        m_view.addAction(self.act_grid)
        m_view.addAction(self.act_tips)
        m_view.addSeparator()

        self.filter_actions = {}
        m_filter = m_view.addMenu(u"筛选")
        for kind in ("success", "fail", "unpinged", "inflight"):
            act = QAction(CATEGORY_TEXT[kind], self)
            act.setCheckable(True)
            act.triggered.connect(lambda checked, k=kind: self._on_filter_menu(k, checked))
            self.filter_actions[kind] = act
            m_filter.addAction(act)
        act_clear = QAction(u"清空筛选", self)
        act_clear.setShortcut(QKeySequence("Ctrl+0"))
        act_clear.triggered.connect(self._on_clear_filters)
        m_filter.addAction(act_clear)

        self.act_html_all = QAction(u"HTML报告（全部项目）", self)
        self.act_html_all.triggered.connect(lambda: self._export_html(False))
        self.act_html_sel = QAction(u"HTML报告（选定项目）", self)
        self.act_html_sel.triggered.connect(lambda: self._export_html(True))
        m_view.addAction(self.act_html_all)
        m_view.addAction(self.act_html_sel)
        self.act_columns = QAction(self.icons.get("columns"), u"选择列", self)
        self.act_columns.triggered.connect(self._choose_columns)
        self.act_autowidth = QAction(u"自动调整列宽", self)
        self.act_autowidth.setShortcut(QKeySequence("Ctrl++"))
        self.act_autowidth.triggered.connect(self._auto_width)
        self.act_autowidth_header = QAction(u"自动调整列宽（含表头）", self)
        self.act_autowidth_header.setShortcut(QKeySequence("Ctrl+Shift++"))
        self.act_autowidth_header.triggered.connect(lambda: self._auto_width(True))
        self.act_refresh = QAction(self.icons.get("refresh"), u"刷新", self)
        self.act_refresh.setShortcut(QKeySequence("F5"))
        self.act_refresh.triggered.connect(self._refresh)
        for a in (self.act_columns, self.act_autowidth,
                  self.act_autowidth_header, self.act_refresh):
            m_view.addAction(a)

        # ---- 选项 ----
        m_opt = mb.addMenu(u"选项(O)")
        self.opt_actions = {}
        opt_defs = [
            ("time_gmt", u"以GMT显示时间"),
            ("always_on_top", u"窗口置顶"),
            ("sound_fail", None),          # 用 act_sound 占位（R9）
            ("show_tray", u"显示托盘图标"),
            ("resolve_ip", u"解析IP地址"),
            ("show_statusbar", u"显示状态栏"),
            ("auto_sort", u"自动排序"),
        ]
        for key, title in opt_defs:
            if key == "sound_fail":
                act = self.act_sound
            else:
                act = QAction(title, self)
                act.setCheckable(True)
                act.setChecked(bool(getattr(self.opts, key)))
                act.triggered.connect(
                    lambda checked, k=key: self._on_option_toggled(k, checked))
            self.opt_actions[key] = act
            m_opt.addAction(act)
        m_opt.addSeparator()
        m_theme = m_opt.addMenu(u"主题")
        self.act_theme_dark = QAction(u"深色", self)
        self.act_theme_dark.setCheckable(True)
        self.act_theme_dark.triggered.connect(lambda: self._set_theme("dark"))
        self.act_theme_light = QAction(u"浅色", self)
        self.act_theme_light.setCheckable(True)
        self.act_theme_light.triggered.connect(lambda: self._set_theme("light"))
        m_theme.addAction(self.act_theme_dark)
        m_theme.addAction(self.act_theme_light)
        self.act_advanced = QAction(self.icons.get("gear"), u"高级选项", self)
        self.act_advanced.setShortcut(QKeySequence("F9"))
        self.act_advanced.triggered.connect(self._advanced_options)
        m_opt.addAction(self.act_advanced)
        self._sync_theme_menu()

        # ---- 帮助 ----
        m_help = mb.addMenu(u"帮助(H)")
        self.act_manual = QAction(u"使用手册", self)
        self.act_manual.setShortcut(QKeySequence("F1"))
        self.act_manual.triggered.connect(self._open_manual)
        self.act_about = QAction(u"关于", self)
        self.act_about.triggered.connect(self._about)
        m_help.addAction(self.act_manual)
        m_help.addAction(self.act_about)

    def _build_toolbar(self):
        """自定义工具行：图标按钮 + 筛选条同一行（比 QToolBar 布局可控）。"""
        from PyQt5.QtWidgets import QFrame
        self.toolrow = QWidget()
        self.toolrow.setObjectName("toolRow")
        lay = QHBoxLayout(self.toolrow)
        lay.setContentsMargins(6, 1, 6, 1)
        lay.setSpacing(2)

        pairs = [
            (self.act_start, u"开始Ping(P)"),
            (self.act_stop, u"停止Ping(T)"),
            (self.act_refresh, u"刷新(F5)"),
            (self.act_reset, u"重置"),
            None,
            (self.act_add, u"添加主机"),
            (self.act_options, u"Ping 选项(F6)：管理目标列表/超时/包大小/间隔"),
            (self.act_savedetail, u"保存详细数据信息(S)"),
            (self.act_copy, u"复制选择项目(C)"),
            (self.act_columns, u"选择列"),
            (self.act_sound, u"失败时发声"),
            (self.act_advanced, u"高级选项"),
        ]
        for item in pairs:
            if item is None:
                sep = QFrame()
                sep.setFrameShape(QFrame.VLine)
                sep.setFrameShadow(QFrame.Sunken)
                sep.setFixedHeight(16)
                lay.addWidget(sep)
                continue
            act, tip = item
            lay.addWidget(self._tool_button(act, tip))
        # 主题切换按钮（齿轮后，v2）
        self.act_theme_toggle = QAction(u"切换深浅主题", self)
        self.act_theme_toggle.triggered.connect(self._toggle_theme)
        lay.addWidget(self._tool_button(self.act_theme_toggle, u"切换深浅主题"))
        # 筛选条：图标按钮之后，横向扩展占满剩余宽度
        self.chipbar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay.addWidget(self.chipbar, 1)
        self.toolrow.setMinimumHeight(26)

    def _tool_button(self, act, tip):
        btn = QToolButton()
        btn.setDefaultAction(act)
        btn.setToolTip(tip)
        btn.setAutoRaise(True)
        return btn

    # ============================================================ 状态恢复
    def _restore_state(self):
        cfg = self.config
        # 主机列表
        if self.opts.remember_hosts:
            entries = []
            for h in cfg.hosts():
                if not isinstance(h, dict):
                    continue
                e = HostEntry(h.get("host", ""), h.get("desc", ""),
                              h.get("ip", ""), h.get("enabled", True))
                iv = h.get("interval")
                if iv:
                    e.interval_override = float(iv)
                entries.append(e)
            if entries:
                self.model.add_hosts(entries)
        # 筛选
        f = cfg.data.get("filter", {})
        self.chipbar.set_selected(f.get("statuses", []))
        self.proxy.set_status_filter(f.get("statuses", []))
        search = f.get("search", "")
        if search:
            self.chipbar.search.setText(search)
            self.proxy.set_search_text(search)
        self.chipbar.set_total(self.model.rowCount())
        # 列布局
        ui = cfg.ui()
        self.model.set_column_order(ui.get("column_order", COLUMN_IDS))
        for col_id in COLUMN_IDS:
            self.model.set_column_visible(
                col_id, col_id not in ui.get("hidden_columns", []))
        self.model.set_gmt(self.opts.time_gmt)
        self.detail_model.set_gmt(self.opts.time_gmt)
        # 排序
        sort_col = ui.get("sort_column", 0)
        sort_order = ui.get("sort_order", Qt.AscendingOrder)
        self.proxy.sort(sort_col, sort_order)

    def _apply_column_layout(self):
        hh = self.view.horizontalHeader()
        cfg = self.config
        for i, col_id in enumerate(self.model.column_order()):
            hh.resizeSection(i, cfg.column_width(col_id, COLUMN_WIDTH.get(col_id, 100)))
            self.view.setColumnHidden(i, not self.model.is_column_visible(col_id))
        hh.setStretchLastSection(False)
        # 明细表
        dhh = self.detail_view.horizontalHeader()
        for i, (_cid, _title, w) in enumerate(
                [(c[0], c[1], c[2]) for c in _detail_col_widths()]):
            dhh.resizeSection(i, w)

    def _apply_view_options(self):
        self.view.setShowGrid(self.opts.show_grid)
        self.detail_view.setShowGrid(self.opts.show_grid)
        self.statusBar().setVisible(self.opts.show_statusbar)
        self._apply_topmost()
        self._apply_tooltip_enabled()

    def _apply_topmost(self):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, bool(self.opts.always_on_top))
        if self.isVisible():
            self.show()

    def _apply_tooltip_enabled(self):
        """显示工具提示开关：关闭时清空动作提示。"""
        if self.opts.show_tips:
            for act, tip in getattr(self, "_tip_map", {}).items():
                act.setToolTip(tip)
        else:
            for act in self._all_actions():
                act.setToolTip("")

    def _all_actions(self):
        out = []
        for m in self.menuBar().findChildren(QAction):
            out.append(m)
        return out

    def _apply_palette(self):
        app = QApplication.instance()
        p = apply_theme(app, self._palette_name)
        self.icons.set_color(p["icon"])
        self.icons_muted.set_color(p["text2"])
        self.chipbar.apply_theme_colors(p["text2"], p["panel"], p["border"])
        self._refresh_icons()
        self._overlay_style(p)

    def _overlay_style(self, p):
        qss = (u"QLabel { background: rgba(0,0,0,0); color: %s; font-size: 14px; }"
               % p["text2"])
        self.overlay_main.setStyleSheet(qss)
        self.overlay_detail.setStyleSheet(qss)

    # 动作 → 图标名（禁用态用 muted 图标，深色主题下不可用按钮 visibly 变灰）
    _ICON_MAP = None

    def _icon_map(self):
        return [
            (self.act_start, "start"), (self.act_stop, "stop"),
            (self.act_refresh, "refresh"), (self.act_reset, "reset"),
            (self.act_add, "add"), (self.act_options, "edit"),
            (self.act_savedetail, "save"), (self.act_copy, "copy"),
            (self.act_columns, "columns"), (self.act_sound, "sound"),
            (self.act_advanced, "gear"),
        ]

    def _refresh_icons(self):
        """主题切换后整条工具栏/菜单重绘图标（禁用态自动用灰图标）。"""
        for act, name in self._icon_map():
            self._sync_one_icon(act, name)
        self._sync_one_icon(self.act_theme_toggle, "theme")
        if self._tray is not None:
            self._tray.setIcon(app_icon())

    def _bind_disabled_icons(self):
        """动作 enabled 状态变化时切换正常/灰图标（PyQt5 无 setIconDisabled）。"""
        if getattr(self, "_icon_state_bound", False):
            return
        self._icon_state_bound = True
        for act, name in self._icon_map():
            act.changed.connect(lambda a=act, n=name: self._sync_one_icon(a, n))
        self.act_theme_toggle.changed.connect(
            lambda: self._sync_one_icon(self.act_theme_toggle, "theme"))

    def _sync_one_icon(self, act, name):
        src = self.icons if act.isEnabled() else self.icons_muted
        act.setIcon(src.get(name))

    # ============================================================ 引擎接线
    def _connect_engine(self):
        pass  # 引擎经 QTimer 拉取结果，无 Qt 信号跨线程

    def _start_timers(self):
        self.timer_poll = QTimer(self)
        self.timer_poll.setInterval(100)
        self.timer_poll.timeout.connect(self._on_poll)
        self.timer_poll.start()

        self.timer_ui = QTimer(self)
        self.timer_ui.setInterval(300)   # 节流：250–500ms 一次整表更新
        self.timer_ui.timeout.connect(self._on_ui_tick)
        self.timer_ui.start()

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(2000)   # 防抖合并 2s
        self.save_timer.timeout.connect(self._save_config_now)

    # ============================================================ 开始/停止/重置
    def _start(self):
        if self.model.rowCount() == 0:
            QMessageBox.information(self, u"提示", u"主机列表为空，请先添加主机。")
            self._ping_options()
            return
        if self.opts.resolve_ip:
            self._resolve_ips_async()
        self.engine.configure(self.opts)
        self.engine.start(self.model.entries())
        self.proxy.set_monitor_running(True)
        self.act_start.setEnabled(False)
        self.act_stop.setEnabled(True)
        self._update_status_bar()

    def _stop(self):
        self.engine.stop()
        self.proxy.set_monitor_running(False)
        self.act_start.setEnabled(True)
        self.act_stop.setEnabled(False)
        self._update_status_bar()
        self._on_ui_tick()

    def _reset(self):
        self.engine.reset()
        for e in self.model.entries():
            e.reset_stats()
        self.model.update_all()
        if self.detail_model.entry() is not None:
            self.detail_model.set_entry(self.detail_model.entry())
        self._update_status_bar()

    def _refresh(self):
        if self.opts.resolve_ip:
            self._resolve_ips_async()
        self.engine.refresh()

    # ============================================================ 结果应用
    def _on_poll(self):
        results = self.engine.poll()
        if results:
            self.apply_results(results)

    def apply_results(self, results):
        """把 [(entry, PingResult), ...] 应用到模型（压力测试也走这条路径）。"""
        if not results:
            return
        sel_entry = self.detail_model.entry()
        new_fail = False
        for entry, result in results:
            # R21：IP 地址列显示条目实际被 ping 的 IP（ping 头部解析结果）
            tgt = getattr(result, "target_ip", "")
            if tgt and tgt != entry.ip:
                entry.ip = tgt
                entry.update_lc()
            entry.record(result, self.opts.history_limit)
            self._dirty.add(entry)
            if entry is sel_entry:
                # 详情倒序显示：新记录插到第 0 行，已有行不下移
                self.detail_model.append_record(entry.history[-1])
            if result.status != STATUS_SUCCESS:
                new_fail = True
        self._trim_global_details()
        if new_fail and self.opts.sound_fail:
            QApplication.beep()

    def _trim_global_details(self):
        limit = self.opts.global_detail_limit
        entries = self.model.entries()
        total = sum(len(e.history) for e in entries)
        if total <= limit:
            return
        # 从明细最多的主机开始裁剪
        trimmed = False
        entries_sorted = sorted(entries, key=lambda e: -len(e.history))
        for e in entries_sorted:
            if total <= limit:
                break
            while len(e.history) > 1 and total > limit:
                e.history.popleft()
                total -= 1
                trimmed = True
        # 选中主机的明细被裁剪时重建详情视图行
        if trimmed and self.detail_model.entry() is not None:
            self.detail_model.resync()

    def _on_ui_tick(self):
        # 脏行刷新（视图只重绘可见行）
        if self._dirty:
            for e in self._dirty:
                self.model.update_entry(e)
            self._dirty.clear()
        # 筛选/排序在节流边界手动失效一次（setDynamicSortFilter=False，静态排序）
        self.proxy.invalidateFilter()
        if self.opts.auto_sort:
            self.proxy.set_sort_by_status(True)
            self.proxy.sort(self.proxy.sortColumn(), self.proxy.sortOrder())
        self._update_status_bar()
        self._update_overlays()
        # 详情头部统计
        sel = self.detail_model.entry()
        if sel is not None:
            self.detail_header.set_host(sel, self.opts.time_gmt)

    def _update_status_bar(self):
        total = self.model.rowCount()
        visible = self.proxy.rowCount()
        selected = len(self._selected_entries())
        parts = [u"共 %d 项，选中 %d 项 ｜ 显示 %d 项" % (total, selected, visible)]
        right = u"间隔 %gs 超时 %dms %dB ｜ %s v%s" % (
            self.opts.interval, self.opts.timeout_ms, self.opts.packet_size,
            self._running_text(), __version__)
        backlog = self.engine.backlog()
        if backlog > 0:
            right = u"%d 台等待 ｜ " % backlog + right
        self.lbl_status_left.setText(u" ｜ ".join(parts))
        self.lbl_status_right.setText(right)

    def _running_text(self):
        if self.engine.is_running():
            return u"运行中"
        return u"已停止"

    def _update_overlays(self):
        if self.proxy.rowCount() == 0 and self.model.rowCount() > 0:
            self.overlay_main.show_message(u"没有符合筛选条件的条目")
        elif self.model.rowCount() == 0:
            self.overlay_main.show_message(u"尚未添加主机：文件 → 添加主机（Insert）")
        else:
            self.overlay_main.show_message("")
        if self.detail_model.entry() is None:
            self.overlay_detail.show_message(u"选择上方主机查看逐次 Ping 记录")
        else:
            self.overlay_detail.show_message("")

    # ============================================================ 选择
    def _selected_entries(self):
        out = []
        for idx in self.view.selectionModel().selectedRows():
            src = self.proxy.mapToSource(idx)
            e = self.model.entry_at(src.row())
            if e is not None and e not in out:
                out.append(e)
        return out

    def _on_selection_changed(self, *_a):
        rows = self.view.selectionModel().selectedRows()
        if len(rows) == 1:
            src = self.proxy.mapToSource(rows[0])
            entry = self.model.entry_at(src.row())
            self.detail_model.set_entry(entry)
            self.detail_header.set_host(entry, self.opts.time_gmt)
        else:
            self.detail_model.set_entry(None)
            self.detail_header.set_host(None)
        self._update_status_bar()
        self._update_overlays()

    def _select_all(self):
        self.view.selectAll()

    def _select_none(self):
        self.view.clearSelection()

    def _focus_search(self):
        self.chipbar.search.setFocus()
        self.chipbar.search.selectAll()

    # ============================================================ 筛选
    def _on_filter_statuses(self, kinds):
        self.proxy.set_status_filter(kinds)
        for kind, act in self.filter_actions.items():
            act.blockSignals(True)
            act.setChecked(kind in kinds)
            act.blockSignals(False)
        self.chipbar.btn_clear.setEnabled(bool(kinds) or bool(self.chipbar.search.text()))
        self._update_status_bar()
        self._update_overlays()
        self._schedule_save()

    def _on_filter_menu(self, kind, checked):
        kinds = set(self.chipbar.selected())
        if checked:
            kinds.add(kind)
        else:
            kinds.discard(kind)
        self.chipbar.set_selected(list(kinds))
        self._on_filter_statuses(list(kinds))

    def _on_clear_filters(self):
        self.chipbar.clear_filters()
        self._on_filter_statuses([])

    def _on_search_text(self, text):
        self.proxy.set_search_text(text)
        self.chipbar.btn_clear.setEnabled(
            bool(self.chipbar.selected()) or bool(text))
        self._update_status_bar()
        self._update_overlays()
        self._schedule_save()

    # ============================================================ 主机管理
    def _add_hosts(self):
        dlg = AddHostsDialog(self)
        if dlg.exec_() != QDialog.Accepted:
            return
        targets = dlg.targets()
        if not targets:
            return
        entries = [HostEntry(h, d) for h, d in targets]
        n = self._add_entries(entries)
        if n == 0:
            QMessageBox.information(self, u"提示", u"没有新增主机（重复或为空）。")

    def _add_entries(self, entries):
        """模型去重添加 + 运行中增量同步给引擎。返回新增数。"""
        existing = set(e.key() for e in self.model.entries())
        batch = set()
        new = []
        for e in entries:
            k = e.key()
            if not k or k in existing or k in batch:
                continue
            batch.add(k)
            new.append(e)
        if not new:
            return 0
        self.model.add_hosts(new)
        if self.engine.is_running():
            self.engine.add_hosts(new)   # 运行中新增立即生效，无需停止重启
        self.chipbar.set_total(self.model.rowCount())
        self._update_status_bar()
        self._update_overlays()
        self._schedule_save()
        return len(new)

    def _load_from_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, u"从文件载入地址列表", "", u"文本/CSV (*.txt *.csv);;所有文件 (*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                content = f.read()
        except OSError as e:
            QMessageBox.warning(self, u"错误", u"读取文件失败：%s" % e)
            return
        pairs = []
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            if "," in line:
                parts = line.split(",", 1)
                pairs.append((parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""))
            elif "|" in line:
                h, d = line.split("|", 1)
                pairs.append((h.strip(), d.strip()))
            else:
                pairs.append((line, ""))
        if self.model.rowCount() > 0:
            mode = ask_append_or_replace(self)
            if mode is None:
                return
            if mode is False:
                self.model.clear_all()
        entries = [HostEntry(h, d) for h, d in pairs if h]
        self._add_entries(entries)

    def _save_address_list(self):
        path, _ = QFileDialog.getSaveFileName(
            self, u"保存地址列表", os.path.join(os.path.expanduser("~"), "地址列表.txt"),
            u"文本 (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                for e in self.model.entries():
                    f.write((u"%s|%s" % (e.host, e.desc)) if e.desc else e.host)
                    f.write(u"\n")
        except OSError as ex:
            QMessageBox.warning(self, u"错误", u"保存失败：%s" % ex)

    def _delete_hosts(self):
        entries = self._selected_entries()
        if not entries:
            return
        rows = [self.model.index_of(e) for e in entries]
        rows = [r for r in rows if r is not None]
        if self.detail_model.entry() in entries:
            self.detail_model.set_entry(None)
        self.model.remove_rows(rows)
        if self.engine.is_running():
            self.engine.remove_hosts(entries)   # 运行中移除立即生效
        self.chipbar.set_total(self.model.rowCount())
        self._update_status_bar()
        self._update_overlays()
        self._schedule_save()

    def _show_properties(self):
        entries = self._selected_entries()
        if not entries:
            return
        dlg = HostPropertiesDialog(entries[0], self)
        if dlg.exec_() == QDialog.Accepted:
            for e in entries:
                e.update_lc()
                self.model.update_entry(e)
            self._schedule_save()

    # ============================================================ 选项对话框
    def _ping_options(self):
        dlg = PingOptionsDialog(self.opts, self.model.entries(), self)
        if dlg.exec_() != QDialog.Accepted:
            return
        targets, vals = dlg.values()
        self.opts.timeout_ms = vals["timeout_ms"]
        self.opts.packet_size = vals["packet_size"]
        self.opts.interval = vals["interval"]
        self.opts.remember_hosts = vals["remember_hosts"]
        self.opts.clamp()
        # 目标列表为唯一事实来源：新增/删除/描述同步（运行中即时生效）
        self._sync_target_list(targets)
        if vals["start_immediately"]:
            self._start()

    def _sync_target_list(self, targets):
        """把对话框目标列表与模型全量对齐：增、删、描述更新。"""
        want = {}
        for h, d in targets:
            k = h.strip().lower()
            if k:
                want.setdefault(k, (h, d))
        cur = dict((e.key(), e) for e in self.model.entries())

        removed = [e for e in self.model.entries() if e.key() not in want]
        added = []
        for k, (h, d) in want.items():
            if k not in cur:
                added.append(HostEntry(h, d))
            elif d and d != cur[k].desc:
                cur[k].desc = d
                cur[k].update_lc()
                self.model.update_entry(cur[k])

        if removed:
            if self.detail_model.entry() in removed:
                self.detail_model.set_entry(None)
            rows = [r for r in (self.model.index_of(e) for e in removed)
                    if r is not None]
            self.model.remove_rows(rows)
            if self.engine.is_running():
                self.engine.remove_hosts(removed)
        if added:
            self._add_entries(added)
        else:
            self.chipbar.set_total(self.model.rowCount())
            self._update_status_bar()
            self._update_overlays()
            self._schedule_save()

    def _advanced_options(self):
        dlg = AdvancedOptionsDialog(self.opts, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        dlg.apply_to(self.opts)
        self.opts.clamp()
        self.model.set_gmt(self.opts.time_gmt)
        self.detail_model.set_gmt(self.opts.time_gmt)
        self._apply_view_options()
        self._apply_palette()
        self._sync_theme_menu()
        self.act_sound.setChecked(self.opts.sound_fail)
        self._update_status_bar()
        self.model.update_all()
        self._schedule_save()

    def _on_option_toggled(self, key, checked):
        setattr(self.opts, key, bool(checked))
        if key == "time_gmt":
            self.model.set_gmt(checked)
            self.detail_model.set_gmt(checked)
            self.model.update_all()
        elif key == "always_on_top":
            self._apply_topmost()
        elif key == "show_tray":
            self._setup_tray()
        elif key == "resolve_ip" and checked:
            self._resolve_ips_async()
        elif key == "show_statusbar":
            self.statusBar().setVisible(checked)
        elif key == "auto_sort":
            self.proxy.set_sort_by_status(checked)
            if checked:
                self.proxy.sort(0, Qt.AscendingOrder)
        self._schedule_save()

    def _on_grid_toggled(self, checked):
        self.opts.show_grid = checked
        self.view.setShowGrid(checked)
        self.detail_view.setShowGrid(checked)
        self._schedule_save()

    def _on_tips_toggled(self, checked):
        self.opts.show_tips = checked
        self._schedule_save()

    def _on_sound_toggled(self, checked):
        self.opts.sound_fail = checked
        # R9：三处（工具栏/文件菜单/选项菜单）共用同一 QAction，状态恒一致
        self.act_sound.setChecked(checked)
        if checked:
            QApplication.beep()
        self._schedule_save()

    # ============================================================ 主题
    def _set_theme(self, name):
        if name == self._palette_name:
            return
        self._palette_name = name
        self.opts.theme = name
        self._apply_palette()
        self._sync_theme_menu()
        self._schedule_save()

    def _toggle_theme(self):
        self._set_theme("light" if self._palette_name == "dark" else "dark")

    def _sync_theme_menu(self):
        self.act_theme_dark.setChecked(self._palette_name == "dark")
        self.act_theme_light.setChecked(self._palette_name == "light")

    # ============================================================ 列
    def _choose_columns(self):
        dlg = ColumnSelectDialog(self.model.column_order(),
                                 dict((c, self.model.is_column_visible(c))
                                      for c in COLUMN_IDS), self)
        if dlg.exec_() != QDialog.Accepted:
            return
        order, visible = dlg.result_order()
        self.model.set_column_order(order)
        for col_id, vis in visible.items():
            self.model.set_column_visible(col_id, vis)
        self._apply_column_layout()
        self._schedule_save()

    def _auto_width(self, include_header=False):
        self.view.resizeColumnsToContents()
        if include_header:
            self.view.resizeRowsToContents()
        self._schedule_save()

    # ============================================================ 复制/导出
    def _copy_selected(self):
        entries = self._selected_entries() or self.model.entries()
        if not entries:
            return
        QApplication.clipboard().setText(
            exports_mod.clipboard_tsv(entries, self.opts.time_gmt))

    def _save_detail_data(self):
        path, _ = QFileDialog.getSaveFileName(
            self, u"保存详细数据",
            os.path.join(exports_mod.default_export_dir(), u"详细数据.csv"),
            u"CSV (*.csv);;JSON (*.json);;TXT (*.txt)")
        if not path:
            return
        entries = self._selected_entries() or self.model.entries()
        if path.lower().endswith(".json"):
            exports_mod.export_details_json(entries, path)
        elif path.lower().endswith(".txt"):
            exports_mod.export_details_txt(entries, path)
        else:
            exports_mod.export_details_csv(entries, path, self.opts.export_encoding)
        self._open_after_export(path)

    def _export_html(self, selected_only):
        entries = self._selected_entries() if selected_only else self.model.entries()
        if not entries:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, u"HTML 报告",
            os.path.join(exports_mod.default_export_dir(), u"报告.html"),
            u"HTML (*.html)")
        if not path:
            return
        exports_mod.export_html(entries, path, gmt=self.opts.time_gmt)
        self._open_after_export(path)

    def _save_selected_items(self):
        entries = self._selected_entries()
        if not entries:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, u"保存选定项目",
            os.path.join(exports_mod.default_export_dir(), u"选定项目.csv"),
            u"CSV (*.csv);;TXT (*.txt);;JSON (*.json)")
        if not path:
            return
        if path.lower().endswith(".json"):
            exports_mod.export_json(entries, path, self.opts.time_gmt)
        elif path.lower().endswith(".txt"):
            exports_mod.export_txt(entries, path, "utf-8-sig", self.opts.time_gmt)
        else:
            exports_mod.export_csv(entries, path, self.opts.export_encoding,
                                   self.opts.time_gmt)
        self._open_after_export(path)

    def _open_after_export(self, path):
        try:
            os.startfile(path)   # Windows
        except AttributeError:
            try:
                subprocess.Popen(["xdg-open", path])
            except OSError:
                pass
        except OSError:
            pass

    # ============================================================ 右键菜单
    def _main_context_menu(self, pos):
        menu = QMenu(self)
        act_save_sel = QAction(u"保存选定项目", menu)
        act_save_sel.setShortcut(QKeySequence("Ctrl+S"))
        act_save_sel.triggered.connect(self._save_selected_items)
        act_copy = QAction(u"复制选定项目", menu)
        act_copy.triggered.connect(self._copy_selected)
        act_html_all = QAction(u"HTML报告 - 所有项目", menu)
        act_html_all.triggered.connect(lambda: self._export_html(False))
        act_html_sel = QAction(u"HTML报告 - 选定项目", menu)
        act_html_sel.triggered.connect(lambda: self._export_html(True))
        act_cols = QAction(u"选择列", menu)
        act_cols.triggered.connect(self._choose_columns)
        act_width = QAction(u"自动调整列宽", menu)
        act_width.triggered.connect(self._auto_width)
        act_props = QAction(u"属性", menu)
        act_props.triggered.connect(self._show_properties)
        act_refresh = QAction(u"刷新", menu)
        act_refresh.triggered.connect(self._refresh)
        for a in (act_save_sel, act_copy, act_html_all, act_html_sel,
                  act_cols, act_width, act_props, act_refresh):
            menu.addAction(a)
        menu.exec_(self.view.viewport().mapToGlobal(pos))

    def _detail_context_menu(self, pos):
        menu = QMenu(self)
        act_copy = QAction(u"复制", menu)
        act_copy.triggered.connect(self._copy_detail)
        act_width = QAction(u"自动调整列宽", menu)
        act_width.triggered.connect(
            lambda: self.detail_view.resizeColumnsToContents())
        menu.addAction(act_copy)
        menu.addAction(act_width)
        menu.exec_(self.detail_view.viewport().mapToGlobal(pos))

    def _copy_detail(self):
        entry = self.detail_model.entry()
        if entry is None:
            return
        from .models import DETAIL_COLUMNS, STATUS_TEXT, fmt_time, fmt_rtt
        lines = [u"\t".join(c[1] for c in DETAIL_COLUMNS)]
        for rec in entry.history:
            lines.append(u"\t".join([
                fmt_time(rec.sent_at, self.opts.time_gmt), rec.reply_ip,
                fmt_rtt(rec.rtt),
                "" if rec.ttl is None else str(rec.ttl),
                STATUS_TEXT.get(rec.status, rec.status)]))
        QApplication.clipboard().setText(u"\n".join(lines))

    # ============================================================ 反向 DNS
    def _resolve_ips_async(self):
        now = time.time()
        jobs = []
        for e in self.model.entries():
            cached_ok = (e.ip and now - e.ip_resolved_at < self.opts.dns_cache_seconds)
            if not cached_ok:
                jobs.append((e, e.host))
        if not jobs:
            return
        self._dns = DnsResolver(self)
        self._dns.resolved.connect(self._on_dns_resolved)
        self._dns.finished.connect(self._on_dns_finished)
        self._dns.resolve_all(jobs, self.opts.dns_cache_seconds)

    def _on_dns_resolved(self, host, ip):
        for e in self.model.entries():
            if e.host == host and e.ip != ip:
                e.ip = ip
                e.ip_resolved_at = time.time()
                e.update_lc()
                self.model.update_entry(e)
                break

    def _on_dns_finished(self):
        self.engine.refresh()

    # ============================================================ 托盘
    def _setup_tray(self):
        available = QSystemTrayIcon.isSystemTrayAvailable()
        if not available:
            self.opts.show_tray = False
            self.opt_actions["show_tray"].setChecked(False)
            return
        if self._tray is None:
            self._tray = QSystemTrayIcon(app_icon(), self)
            menu = QMenu()
            act_show = QAction(u"显示/隐藏", menu)
            act_show.triggered.connect(self._toggle_show)
            act_start = QAction(u"开始", menu)
            act_start.triggered.connect(self._start)
            act_stop = QAction(u"停止", menu)
            act_stop.triggered.connect(self._stop)
            act_quit = QAction(u"退出", menu)
            act_quit.triggered.connect(self._force_quit)
            for a in (act_show, act_start, act_stop, act_quit):
                menu.addAction(a)
            self._tray.setContextMenu(menu)
            self._tray.activated.connect(
                lambda reason: self._toggle_show()
                if reason == QSystemTrayIcon.DoubleClick else None)
            self._tray.setIcon(app_icon())
            self._tray.setToolTip(u"PingAtlas")
        if self.opts.show_tray:
            self._tray.show()
        else:
            self._tray.hide()

    def _toggle_show(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def _force_quit(self):
        self._closing = True
        self._save_config_now()
        QApplication.quit()

    # ============================================================ 配置持久化
    def _schedule_save(self):
        self.save_timer.start()

    def collect_config(self):
        cfg = self.config
        cfg.data["version"] = __version__
        if self.opts.remember_hosts:
            cfg.data["hosts"] = [
                {"host": e.host, "desc": e.desc, "ip": e.ip,
                 "enabled": e.enabled,
                 "interval": getattr(e, "interval_override", None)}
                for e in self.model.entries()]
        else:
            cfg.data["hosts"] = []
        cfg.data["options"] = dict(
            (k, getattr(self.opts, k)) for k in dir(self.opts)
            if not k.startswith("_") and not callable(getattr(self.opts, k)))
        ui = cfg.data["ui"]
        geo = self.saveGeometry().toBase64().data().decode("ascii")
        ui["geometry"] = geo
        ui["splitter"] = self.splitter.sizes()
        ui["column_widths"] = dict(
            (cid, self.view.horizontalHeader().sectionSize(i))
            for i, cid in enumerate(self.model.column_order()))
        ui["hidden_columns"] = [c for c in COLUMN_IDS
                                if not self.model.is_column_visible(c)]
        ui["column_order"] = self.model.column_order()
        ui["sort_column"] = self.proxy.sortColumn()
        ui["sort_order"] = int(self.proxy.sortOrder())
        cfg.data["filter"] = {
            "statuses": sorted(self.chipbar.selected()),
            "search": self.chipbar.search.text(),
        }

    def _save_config_now(self):
        try:
            self.collect_config()
        except RuntimeError:
            return
        self.config.save()

    def restore_geometry(self):
        geo = self.config.ui().get("geometry")
        if geo:
            try:
                import base64
                self.restoreGeometry(QByteArray(base64.b64decode(geo.encode("ascii"))))
            except Exception:
                pass
        sizes = self.config.ui().get("splitter")
        if sizes:
            self.splitter.setSizes([int(sizes[0]), int(sizes[1])])

    # ============================================================ 手册/关于
    def _open_manual(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for cand in (os.path.join(here, "docs", u"使用手册.md"),
                     os.path.join(here, "docs", u"使用手册.html")):
            if os.path.exists(cand):
                try:
                    os.startfile(cand)
                    return
                except AttributeError:
                    subprocess.Popen(["xdg-open", cand])
                    return
                except OSError:
                    pass
        QMessageBox.information(self, u"使用手册",
                                u"未找到使用手册文件。")

    def _about(self):
        AboutDialog(self).exec_()

    # ============================================================ 关闭
    @staticmethod
    def _headless():
        """离屏/无事件循环环境（自检、压测、CI）跳过模态确认，避免崩溃。"""
        return os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen"

    def closeEvent(self, ev):
        if self._closing:
            ev.accept()
            return
        headless = self._headless()
        if self.opts.show_tray and not headless \
                and QSystemTrayIcon.isSystemTrayAvailable():
            if self.opts.confirm_on_close:
                box = QMessageBox(self)
                box.setWindowTitle(u"PingAtlas")
                box.setText(u"程序将在后台继续 Ping（托盘常驻）。\n点击“退出”彻底关闭。")
                btn_bg = box.addButton(u"最小化到托盘", QMessageBox.AcceptRole)
                btn_quit = box.addButton(u"退出", QMessageBox.DestructiveRole)
                box.addButton(QMessageBox.Cancel)
                box.exec_()
                clicked = box.clickedButton()
                if clicked is btn_quit:
                    self._closing = True
                    self._save_config_now()
                    ev.accept()
                    return
                elif clicked is btn_bg:
                    ev.ignore()
                    self.hide()
                    return
                else:
                    ev.ignore()
                    return
            else:
                ev.ignore()
                self.hide()
                return
        if self.opts.confirm_on_close and not headless:
            ret = QMessageBox.question(
                self, u"PingAtlas", u"确定退出？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                ev.ignore()
                return
        self._closing = True
        self._save_config_now()
        ev.accept()


def _detail_col_widths():
    from .models import DETAIL_COLUMNS
    return [(c[0], c[1], c[2]) for c in DETAIL_COLUMNS]