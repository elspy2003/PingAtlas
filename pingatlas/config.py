# -*- coding: utf-8 -*-
"""JSON 配置：读写、默认值、迁移、原子写入、损坏回退。

路径为**确定性**平台路径，不依赖 QStandardPaths（冻结后 Qt 会把
applicationName 拼进 AppConfigLocation，导致路径随调用时机漂移）：
- Windows: %LOCALAPPDATA%\\pingatlas\\config.json
- Linux/麒麟: ~/.config/pingatlas/config.json
"""

import json
import os
import shutil
import sys
import tempfile

from . import __version__
from .models import COLUMN_IDS, COLUMN_WIDTH


def _app_dir():
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "pingatlas")
    return os.path.join(os.path.expanduser("~"), ".config", "pingatlas")


def default_config_path():
    return os.path.join(_app_dir(), "config.json")


def error_log_path():
    return os.path.join(_app_dir(), "error.log")


DEFAULTS = {
    "version": __version__,
    "hosts": [],            # [{host, desc, ip, enabled, interval}]
    "options": {
        "interval": 1.0, "timeout_ms": 1000, "packet_size": 32,
        "threads": 256, "max_inflight": 256, "history_limit": 100,
        "global_detail_limit": 500000, "time_gmt": False,
        "export_encoding": "utf-8-sig", "ping_path": "",
        "dns_cache_seconds": 300, "minimize_to_tray": False,
        "confirm_on_close": True, "theme": "dark",
        "highlight_fail": True, "sound_fail": True, "always_on_top": False,
        "show_grid": False, "show_tips": True, "resolve_ip": False,
        "auto_scroll": True, "auto_sort": False, "show_statusbar": True,
        "show_tray": True, "remember_hosts": True,
    },
    "ui": {
        "geometry": None, "state": None, "splitter": [650, 260],
        "column_widths": {}, "hidden_columns": [], "column_order": list(COLUMN_IDS),
        "sort_column": 0, "sort_order": 0,
    },
    "filter": {"statuses": [], "search": ""},
    "export_dir": "",
}


def _merge_defaults(cfg):
    """浅合并默认值（配置损坏/缺字段时回退）。"""
    out = json.loads(json.dumps(DEFAULTS))  # deep copy
    if not isinstance(cfg, dict):
        return out
    for k, v in cfg.items():
        if k in ("options", "ui", "filter") and isinstance(v, dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


class ConfigStore(object):
    """加载/保存配置。save() 原子写入；损坏时备份 .bak 并回退默认。

    外来/旧版 schema（无 filter 键或版本不符）视为无配置，
    首次保存前把旧文件备份为 config.json.pre-v1.bak，不混用。
    """

    def __init__(self, path=None):
        self.path = path or default_config_path()
        self.data = _merge_defaults(None)
        self._loaded_ok = True
        self._foreign = None

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if (not isinstance(cfg, dict) or "filter" not in cfg
                    or cfg.get("version") != __version__):
                # 外来 schema（如旧项目 v1）：按无配置处理
                self._foreign = self.path
                self._loaded_ok = False
                self.data = _merge_defaults(None)
                return self.data
            self.data = _merge_defaults(cfg)
            self._loaded_ok = True
        except FileNotFoundError:
            self._loaded_ok = False
            self.data = _merge_defaults(None)
        except (ValueError, OSError):
            # 损坏：备份后回退默认
            self._loaded_ok = False
            try:
                if os.path.exists(self.path):
                    shutil.copyfile(self.path, self.path + ".bak")
            except OSError:
                pass
            self.data = _merge_defaults(None)
        return self.data

    def save(self):
        d = os.path.dirname(self.path)
        try:
            if d:
                os.makedirs(d, exist_ok=True)
                try:
                    os.chmod(d, 0o700)
                except OSError:
                    pass
            if self._foreign and os.path.exists(self.path):
                try:
                    shutil.move(self.path, self.path + ".pre-v1.bak")
                except OSError:
                    pass
                self._foreign = None
            fd, tmp = tempfile.mkstemp(prefix="cfg-", suffix=".tmp", dir=d or ".")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=1)
                os.replace(tmp, self.path)
            finally:
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
            return True
        except OSError:
            return False

    # -- 便捷访问 -------------------------------------------------------
    def options(self):
        return self.data["options"]

    def ui(self):
        return self.data["ui"]

    def hosts(self):
        return self.data["hosts"]

    def column_width(self, col_id, default=None):
        w = self.data["ui"].get("column_widths", {}).get(col_id)
        if w:
            return int(w)
        return default if default is not None else COLUMN_WIDTH.get(col_id, 100)