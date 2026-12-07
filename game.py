# -*- coding: utf-8 -*-
"""摸鱼小游戏（Moyu Tank）— 贴在 Windows 任务栏上的回合制坦克对战。

PySide6 实现，透明无边框窗口，纯线条画风。
"""
import math
import os

_DEBUG = bool(os.environ.get("MOYU_DEBUG"))


def dbg(m):
    """调试日志：设置环境变量 MOYU_DEBUG=1 后写入同目录 debug.log。"""
    if not _DEBUG:
        return
    try:
        with open("debug.log", "a", encoding="utf-8") as f:
            f.write(str(m) + "\n")
    except Exception:
        pass


dbg("module import")
import os
import random
import struct
import sys
import tempfile
import time
import wave
import ctypes
import ctypes.wintypes
import json
import socket
import winreg

try:
    import winsound
except Exception:
    winsound = None

user32 = ctypes.windll.user32
BIND_FILE = "keybinds.json"

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QMenu, QPushButton, QVBoxLayout, QWidget)

WW, WH = 1200, 500
VH = 250
HUD_W, HUD_H, GAP = 168, 60, 6
HP_MAX = 100
FUEL = 180.0
MOVE = 280.0
GRAV = 900.0
SPD_MIN, SPD_MAX = 150.0, 1080.0
P_MIN, P_MAX = 0.01, 1.00
A_MIN, A_MAX = 0.0, 180.0
WIND_MAX = 7.0
CR_R, CR_D = 32, 15
DMG_DIRECT, DMG_NEAR = 20, 10
POWER_FLOOR = 0.30

# 难度：困难 = 普通的一半误差（武器/地形在困难模式里另外启用）
DIFF_CFG = {
    "normal": {"name": "普通", "infl": 0.05,
               "ai_noise": 0.045, "ai_retarget": 0.20, "ai_ang": 3.2},
    "hard": {"name": "困难", "infl": 0.10,
             "ai_noise": 0.0225, "ai_retarget": 0.10, "ai_ang": 1.6},
}
INFL_CAP = 1.8
SHOP_BASE = {"heal": 40, "fuel": 20, "heavy": 30, "ally": 40,
             "double": 60, "shield": 50, "trail": 60}

# 武器：d 直击伤害 / n 溅射伤害 / rd 直击半径 / rn 溅射半径
WEAPONS = {
    "std":    {"name": "标准", "d": 20, "n": 10, "rd": 24.0, "rn": 42.0},
    "bounce": {"name": "跳弹", "d": 18, "n": 8,  "rd": 22.0, "rn": 38.0},
    "air":    {"name": "空爆", "d": 16, "n": 13, "rd": 30.0, "rn": 52.0},
}
WEAPON_ORDER = ("std", "bounce", "air")
# 编队里可选的项：随机 + 三种主武器
PICK_ORDER = (("random", "随机"), ("std", "标准"),
              ("bounce", "跳弹"), ("air", "空爆"))


def is_dark_theme():
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        return v == 0
    except Exception:
        return True


# ---------------------------------------------------------------- 音效
SFX_SPEC = {
    "fire": (260.0, 80.0, 0.12, 9.0, 0.55),
    "hit": (200.0, 120.0, 0.08, 11.0, 0.25),
    "kill": (150.0, 45.0, 0.38, 5.0, 0.45),
    "coin": (900.0, 1400.0, 0.07, 7.0, 0.0),
    "buy": (620.0, 930.0, 0.09, 8.0, 0.0),
    "double": (480.0, 1180.0, 0.30, 3.5, 0.15),
    "bounce": (1500.0, 700.0, 0.09, 13.0, 0.08),
    "air": (320.0, 110.0, 0.26, 6.0, 0.55),
}
SFX_GAP = {"fire": 0.03, "hit": 0.04, "kill": 0.18, "coin": 0.10,
           "buy": 0.06, "double": 0.30, "bounce": 0.06, "air": 0.12}
SFX_DIR = None
_sfx_last = {}


def _synth(path, f0, f1, dur, decay, noise):
    rate = 22050
    n = max(1, int(rate * dur))
    buf = bytearray()
    phase = 0.0
    for i in range(n):
        k = i / float(n)
        phase += 6.283185307 * (f0 + (f1 - f0) * k) / rate
        v = math.sin(phase)
        if noise > 0:
            v = v * (1.0 - noise) + (random.random() * 2.0 - 1.0) * noise
        env = math.exp(-decay * k)
        buf += struct.pack("<h", int(max(-1.0, min(1.0, v * env * 0.32)) * 32000))
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(rate)
    w.writeframes(bytes(buf))
    w.close()


def init_sfx():
    """首次运行生成几个几十 KB 的 wav；失败就静默放弃。"""
    global SFX_DIR
    if winsound is None:
        return
    for d in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "sfx"),
              os.path.join(tempfile.gettempdir(), "tankbar_sfx")):
        try:
            if not os.path.isdir(d):
                os.makedirs(d)
            SFX_DIR = d
            break
        except Exception:
            continue
    if not SFX_DIR:
        return
    for name, spec in SFX_SPEC.items():
        p = os.path.join(SFX_DIR, name + ".wav")
        try:
            if os.path.exists(p) and os.path.getsize(p) > 200:
                continue
            _synth(p, *spec)
        except Exception:
            pass


def play(name):
    if winsound is None or not SFX_DIR:
        return
    now = time.perf_counter()
    if now - _sfx_last.get(name, 0.0) < SFX_GAP.get(name, 0.05):
        return
    _sfx_last[name] = now
    try:
        winsound.PlaySound(os.path.join(SFX_DIR, name + ".wav"),
                           winsound.SND_FILENAME | winsound.SND_ASYNC
                           | winsound.SND_NODEFAULT)
    except Exception:
        pass


class LineupDialog(QDialog):
    def __init__(self, game):
        super().__init__(game)
        self.game = game
        self.slots = ["enemy", "empty", "empty", "empty", "empty"]
        self.setWindowTitle("编队")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("编队（5 个 AI 位）"))
        row = QHBoxLayout()
        self.btns = []
        for i in range(5):
            b = QPushButton(self._txt(self.slots[i]))
            b.setFixedWidth(52)
            b.clicked.connect(lambda _=False, i=i: self.toggle(i))
            row.addWidget(b)
            self.btns.append(b)
        lay.addLayout(row)
        self.hint = QLabel("至少 1 个敌人")
        lay.addWidget(self.hint)
        ok = QPushButton("开始")
        ok.clicked.connect(self.try_start)
        lay.addWidget(ok)

    @staticmethod
    def _txt(s):
        return {"empty": "空", "ally": "友", "enemy": "敌"}[s]

    def toggle(self, i):
        self.slots[i] = {"empty": "ally", "ally": "enemy", "enemy": "empty"}[self.slots[i]]
        self.btns[i].setText(self._txt(self.slots[i]))

    def try_start(self):
        if "enemy" not in self.slots:
            self.hint.setText("至少要有一个敌人")
            return
        self.accept()


class ShopDialog(QDialog):
    def __init__(self, game):
        super().__init__(game)
        self.game = game
        self.setWindowTitle("商店")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("商店（只给你）"))
        self.lbl = QLabel("金币 %d" % game.coins)
        lay.addWidget(self.lbl)
        for text, cost, fn in (("修理 +20 血（40）", 40, self.heal),
                               ("加燃料 +80（20）", 20, self.fuel),
                               ("重弹 下一发 +10（30）", 30, self.heavy)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, c=cost, f=fn: self.buy(c, f))
            lay.addWidget(b)
        lay.addWidget(QPushButton("关闭", clicked=self.accept))

    def buy(self, cost, fn):
        if self.game.coins >= cost:
            self.game.coins -= cost
            fn()
            self.lbl.setText("金币 %d" % self.game.coins)
        else:
            self.lbl.setText("金币不够")

    def heal(self):
        p = self.game.player
        p["hp"] = min(HP_MAX, p["hp"] + 20)

    def fuel(self):
        self.game.player["fuel"] += 80

    def heavy(self):
        self.game.player["bonus"] += 10


class Game(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.dark = is_dark_theme()
        self.ink = QColor(245, 245, 245) if self.dark else QColor(24, 24, 24)
        self.card = QColor(23, 24, 28) if self.dark else QColor(247, 245, 239)
        self.f_small = QFont("Microsoft YaHei UI", 6)
        self.f_mid = QFont("Microsoft YaHei UI", 8)
        self.f_big = QFont("Microsoft YaHei UI", 14)
        self.lineup = ["enemy", "empty", "empty", "empty", "empty"]
        self.menu = "start"
        self.units = []
        self.score = [0, 0]
        self.coins = 0
        self.battle_no = 1
        self.round_no = 1
        self.wind = 0.0
        self.act = None
        self.projs = []
        self.boom = None
        self.state = "lineup"
        self.timer = 0.0
        self.msg = ""
        self.paused = True
        self.info_open = False
        self.info_out = 0.0
        self.shop_open = False
        self.ally_select = False
        self.marks = []
        self.shake = 0.0
        self.floats = []
        self.slowmo = 0.0
        self.trails = []
        self.trail_until = 0
        self._shotpath = []
        self.diff = "normal"
        self.weapon = "random"
        self.cur_weapon = "std"
        self.slabs = []
        self._fuse = None
        self.slot_from = None
        self.combo = 0
        self._turn_dmg = 0
        self._shot_kills = 0
        self._dk_done = False
        self.banner = None
        init_sfx()
        self.stats_open = False
        self.slot_open = None
        self.mode = "normal"
        self.slots = self._read_slots()
        self.stats = {"shots": 0, "hits": 0, "kills": 0,
                      "wins": 0, "best_coins": 0,
                      "endless": {"normal": 0, "hard": 0}}
        self.ensure_stats()
        self.collapsed = False
        self.settings_open = False
        self.bind_wait = None
        self.ui_scale_pref = "auto"
        self.k = 1.0
        self.binds = {"left": "a", "right": "d", "up": "w", "down": "s",
                      "minus": "q", "plus": "e", "shop": "b", "info": "tab",
                      "collapse": "esc"}
        self.load_binds()
        self.start_hotkey()
        self.start_server()
        self.top_timer = QTimer(self)
        self.top_timer.timeout.connect(self.keep_top)
        self.top_timer.start(2000)
        self.keys = {}
        self.last = 0.0
        self.play_w = 600
        self.setGeometry(0, 0, 600 + GAP + HUD_W, VH)
        self.place_window()
        self.tm = QTimer(self)
        self.tm.timeout.connect(self.tick)
        self.tm.start(16)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_menu)
        self.h = [0.0] * (WW + 1)
        self.void = [False] * (WW + 1)

    def calc_scale(self):
        """界面缩放：自动按屏幕高度推，也可手动 100/125/150%。"""
        if self.ui_scale_pref == "auto":
            h = self.app.primaryScreen().geometry().height()
            k = round(h / 1080.0 * 4) / 4.0
            return max(1.0, min(2.0, k))
        try:
            return float(self.ui_scale_pref)
        except Exception:
            return 1.0

    def place_window(self):
        scr = self.app.primaryScreen().geometry()
        self.k = self.calc_scale()
        w = self.play_w + GAP + HUD_W
        self.setFixedSize(int(round(w * self.k)), int(round(VH * self.k)))
        x = (scr.width() - self.play_w * self.k) // 2
        x = max(8, min(x, scr.width() - w * self.k - 8))
        self.move(scr.x() + x, scr.y() + scr.height() - int(round(VH * self.k)))

    def show_menu(self, pos):
        m = QMenu(self)
        m.addAction("按键设置", self.open_settings)
        m.addAction("收起", self.collapse_now)
        m.addAction("保存存档", self.open_save)
        m.addAction("统计", self.show_stats)
        m.addAction("重新开始", self.restart_match)
        m.addAction("重新编队", self.back_to_lineup)
        m.addAction("退出", self.close)
        m.exec(self.mapToGlobal(pos))

    def back_to_lineup(self):
        self.menu = "lineup"
        self.paused = True
        self.play_w = 600
        self.place_window()
        self.update()

    def _read_slots(self):
        try:
            with open("save_slots.json", encoding="utf-8-sig") as f:
                data = json.load(f)
            if isinstance(data, list) and len(data) == 3:
                return data
        except Exception:
            pass
        return [None, None, None]

    def _write_slots(self):
        try:
            with open("save_slots.json", "w", encoding="utf-8") as f:
                json.dump(self.slots, f, ensure_ascii=False)
        except Exception:
            pass

    def open_save(self):
        self.slot_open = "save"
        self.slot_from = "game"
        self.paused = True

    def open_load(self):
        self.slot_open = "load"
        self.slot_from = "game"
        self.paused = True

    def close_slots(self):
        """关掉存档面板：从开始界面进来的，就退回开始界面。"""
        back_to_menu = getattr(self, "slot_from", "") == "menu"
        self.slot_open = None
        self.slot_from = None
        if back_to_menu:
            self.menu = "start"
            self.paused = True
        else:
            self.paused = False
        self.update()

    # ------------------------------------------------------------ 难度/物价
    def diff_name(self):
        return DIFF_CFG.get(self.diff, DIFF_CFG["normal"])["name"]

    def fuel_max(self):
        """困难模式机动更短，逼你权衡"绕地形"的成本。"""
        return 110.0 if self.diff == "hard" else FUEL

    def power_cap(self, t):
        """力度上限和血量绑定：残血打不远，最低 30%。"""
        if not t:
            return 1.0
        return max(POWER_FLOOR, min(1.0, t["hp"] / float(HP_MAX)))

    def infl_factor(self):
        rate = DIFF_CFG.get(self.diff, DIFF_CFG["normal"])["infl"]
        return min(INFL_CAP, (1.0 + rate) ** max(0, self.battle_no - 1))

    def price(self, act):
        return int(round(SHOP_BASE[act] * self.infl_factor()))

    def ensure_stats(self):
        if not isinstance(self.stats, dict):
            self.stats = {}
        for k in ("shots", "hits", "kills", "wins", "best_coins"):
            self.stats.setdefault(k, 0)
        end = self.stats.get("endless")
        if not isinstance(end, dict):
            end = {"normal": 0, "hard": 0}
        end.setdefault("normal", 0)
        end.setdefault("hard", 0)
        self.stats["endless"] = end

    def save_slot(self, i):
        self.slots[i] = {"mode": self.mode, "lineup": list(self.lineup or []),
                         "score": list(self.score), "battle": self.battle_no,
                         "coins": self.coins, "stats": dict(self.stats),
                         "battle_no": self.battle_no, "diff": self.diff,
                         "weapon": self.weapon}
        self._write_slots()

    def load_slot(self, i):
        d = self.slots[i]
        if not d:
            return
        self.mode = d.get("mode", "normal")
        self.diff = d.get("diff", "normal")
        self.weapon = d.get("weapon", "std")
        self.lineup = list(d.get("lineup", []))
        self.score = list(d.get("score", [0, 0]))
        self.battle_no = d.get("battle", 1)
        self.coins = d.get("coins", 0)
        self.stats = dict(d.get("stats", self.stats))
        self.ensure_stats()
        self.slot_open = None
        self.slot_from = None
        self.paused = False
        self.menu = False
        self.start_battle()

    def show_stats(self):
        self.stats_open = True
        self.paused = True

    def restart_match(self):
        if self.lineup:
            self.menu = False
            self.paused = False
            self.start_match()
            self.update()

    def open_settings(self):
        self.settings_open = True
        self.bind_wait = None

    def collapse_now(self):
        self.collapsed = True
        self.paused = True

    def load_binds(self):
        try:
            with open(BIND_FILE, encoding="utf-8-sig") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.binds.update({k: v for k, v in data.items() if k in self.binds})
                if data.get("ui_scale") in ("auto", "1.0", "1.25", "1.5"):
                    self.ui_scale_pref = data["ui_scale"]
        except Exception:
            pass

    def save_binds(self):
        try:
            data = dict(self.binds)
            data["ui_scale"] = self.ui_scale_pref
            with open(BIND_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            pass

    def cycle_scale(self):
        order = ["auto", "1.0", "1.25", "1.5"]
        i = order.index(self.ui_scale_pref) if self.ui_scale_pref in order else 0
        self.ui_scale_pref = order[(i + 1) % len(order)]
        self.save_binds()
        self.place_window()
        self.update()

    def scale_label(self):
        if self.ui_scale_pref == "auto":
            return "自动 %.2f×" % self.calc_scale()
        return "%d%%" % round(float(self.ui_scale_pref) * 100)

    def start_hotkey(self):
        self.hot_ok = False
        try:
            if user32.RegisterHotKey(None, 1, 0x0001 | 0x0002 | 0x4000, 0x48):
                self.hot_ok = True
                self.hot_timer = QTimer(self)
                self.hot_timer.timeout.connect(self.poll_hotkey)
                self.hot_timer.start(100)
        except Exception:
            pass

    def poll_hotkey(self):
        try:
            msg = ctypes.wintypes.MSG()
            while user32.PeekMessageW(ctypes.byref(msg), 0, 0x0312, 0x0312, 0x0001):
                if msg.message == 0x0312:
                    self.toggle_collapse()
        except Exception:
            pass

    def start_server(self):
        self.srv = None
        try:
            srv = socket.socket()
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", 57321))
            srv.listen(1)
            srv.setblocking(False)
            self.srv = srv
            self.srv_timer = QTimer(self)
            self.srv_timer.timeout.connect(self.poll_srv)
            self.srv_timer.start(300)
        except Exception:
            self.srv = None

    def poll_srv(self):
        if not self.srv:
            return
        try:
            c, _ = self.srv.accept()
        except Exception:
            return
        try:
            data = c.recv(16)
            if b"show" in data:
                self.show()
                self.raise_()
                self.collapsed = False
                self.paused = False
                self.setFocus()
        except Exception:
            pass
        finally:
            try:
                c.close()
            except Exception:
                pass

    def keep_top(self):
        try:
            user32.SetWindowPos(int(self.winId()), -1, 0, 0, 0, 0,
                                0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass

    def toggle_collapse(self):
        self.collapsed = not getattr(self, "collapsed", False)
        self.paused = self.collapsed
        self.update()

    def closeEvent(self, e):
        try:
            if getattr(self, "hot_ok", False):
                user32.UnregisterHotKey(None, 1)
        except Exception:
            pass
        try:
            if getattr(self, "srv", None):
                self.srv.close()
        except Exception:
            pass
        super().closeEvent(e)
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def begin(self):
        dbg("begin")
        self.menu = "start"
        self.paused = True
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def start_match(self):
        self.score = [0, 0]
        self.coins = 0
        self.battle_no = 1
        self.start_battle()

    def start_battle(self):
        global WW
        n = 1 + sum(1 for x in (self.lineup or []) if x in ("ally", "enemy"))
        self.play_w = max(600, min(1680, 600 + 270 * (n - 2)))
        WW = self.play_w * 2
        if self.diff != "hard":
            self.weapon = "std"
        self.place_window()
        self.gen()
        self.spawn()
        self.build_order()
        self.round_no = 1
        self.projs = []
        self.boom = None
        self.floats = []
        self.trails = []
        self._shotpath = []
        self.slowmo = 0.0
        self.combo = 0
        self._turn_dmg = 0
        self._shot_kills = 0
        self._dk_done = False
        self.banner = None
        self.start_turn()
        if self.mode == "endless":
            self.ensure_stats()
            self.stats["endless"][self.diff] = max(
                self.stats["endless"][self.diff], self.battle_no)
        if self.diff == "hard":
            self.banner = ["本场武器  %s" % WEAPONS[self.cur_weapon]["name"],
                           time.perf_counter()]

    def gen(self):
        p = [random.uniform(0, 6.28) for _ in range(3)]
        self.h = [max(28.0, min(170.0, 95 + 34 * math.sin(x / 170 + p[0])
                             + 14 * math.sin(x / 61 + p[1])
                             + 6 * math.sin(x / 23 + p[2])))
                  for x in range(WW + 1)]
        self.void = [False] * (WW + 1)
        self.slabs = []
        if self.diff == "hard":
            kinds = random.sample(("ridge", "slab", "pit"), 2)
            for i, kind in enumerate(kinds):
                cx = WW * (0.30 + 0.40 * i) + random.uniform(-70, 70)
                self._add_feature(kind, cx)

    def _add_feature(self, kind, cx):
        cx = max(120, min(WW - 120, cx))
        if kind == "ridge":
            amp = random.uniform(46, 62)
            for x in range(max(0, int(cx) - 200), min(WW, int(cx) + 200)):
                k = (x - cx) / 58.0
                self.h[x] = min(176.0, self.h[x] + amp * math.exp(-k * k))
        elif kind == "pit":
            amp = random.uniform(38, 52)
            for x in range(max(0, int(cx) - 170), min(WW, int(cx) + 170)):
                k = (x - cx) / 52.0
                self.h[x] = max(12.0, self.h[x] - amp * math.exp(-k * k))
        else:
            w = random.uniform(96, 130)
            gy = WH - self.h[max(0, min(WW, int(cx)))]
            y = gy - random.uniform(58, 92)
            self.slabs.append({"x": cx - w / 2, "y": y, "w": w, "h": 9.0,
                               "hp": 3})

    def slab_at(self, x, y):
        for s in getattr(self, "slabs", ()):
            if s["x"] <= x <= s["x"] + s["w"] and s["y"] <= y <= s["y"] + s["h"]:
                return s
        return None

    def collapse_slab(self, s):
        """石板被打碎：砸到下方坦克。"""
        cx = s["x"] + s["w"] / 2
        self.floats.append([cx, s["y"] - 6, "坍塌", time.perf_counter()])
        play("kill")
        hit = False
        for u in self.units:
            if u["hp"] <= 0:
                continue
            if abs(u["x"] - cx) < s["w"] / 2 + 14:
                u["hp"] = max(0, u["hp"] - 15)
                self.floats.append([u["x"], self.gy(u["x"]) - 34, "-15",
                                    time.perf_counter()])
                hit = True
        if hit:
            self.check_end()

    def mk(self, team, label, x, player=False):
        return dict(x=float(x), hp=HP_MAX, angle=45.0 if team == 0 else 135.0,
                    power=0.75, facing=1 if team == 0 else -1, fuel=self.fuel_max(),
                    falling=False, y=None, fall_v=0.0, team=team,
                    label=label, is_player=player, bonus=0, weapon="std")

    def spawn(self):
        allies = [self.mk(0, "1", 100, True)]
        enemies = []
        for s in self.lineup or []:
            if s == "ally" and len(allies) < 5:
                allies.append(self.mk(0, str(len(allies) + 1), 100))
            elif s == "enemy" and len(enemies) < 5:
                enemies.append(self.mk(1, chr(65 + len(enemies)), 100))
        self.units = allies + enemies
        self.player = allies[0]
        if self.diff == "hard":
            # 玩家：选了什么用什么，选"随机"就抽一把
            if self.weapon in ("std", "bounce", "air"):
                self.cur_weapon = self.weapon
            else:
                self.cur_weapon = random.choice(("std", "bounce", "air"))
            self.player["weapon"] = self.cur_weapon
            # 其他所有坦克（友军 + 敌人）一律随机
            for u in allies[1:] + enemies:
                u["weapon"] = random.choice(("std", "bounce", "air"))
        else:
            self.cur_weapon = "std"
            self.player["weapon"] = "std"
        n = len(self.units)
        margin = 70
        seg = (WW - 2 * margin) / max(1, n)
        xs = [margin + seg * i + random.uniform(0.3, 0.7) * seg for i in range(n)]
        random.shuffle(xs)
        for u, x in zip(self.units, xs):
            u["x"] = x

    def build_order(self):
        a = [u for u in self.units if u["team"] == 0 and u["hp"] > 0]
        b = [u for u in self.units if u["team"] == 1 and u["hp"] > 0]
        order = []
        for i in range(max(len(a), len(b))):
            if i < len(a):
                order.append(a[i])
            if i < len(b):
                order.append(b[i])
        self.order = order
        self.oi = 0

    def start_turn(self):
        while self.oi < len(self.order) and self.order[self.oi]["hp"] <= 0:
            self.oi += 1
        if not self.order or self.oi >= len(self.order):
            self.round_no += 1
            self.build_order()
            if not self.order:
                return
            self.oi = 0
        self.act = self.order[self.oi]
        self.new_wind()
        self.projs = []
        self.boom = None
        t = self.act
        t["fuel"] = self.fuel_max()
        t["power"] = min(t["power"], self.power_cap(t))
        if t["is_player"]:
            self.state = "aim"
        else:
            step = self.fuel_max() * random.uniform(0.2, 0.7)
            tx = max(60, min(WW - 60, t["x"] + random.choice((-1, 1)) * step))
            for _ in range(18):
                if not self.is_void(tx):
                    break
                tx = max(60, min(WW - 60,
                                 t["x"] + random.uniform(-self.fuel_max(),
                                                         self.fuel_max())))
            t["move_to"] = tx
            self.state = "ai_move"
            self.timer = 1.4

    def new_wind(self):
        self.wind = random.uniform(-1, 1) * WIND_MAX

    def is_void(self, x):
        return self.void[max(0, min(WW, int(x)))]

    def gy(self, x):
        return WH - self.h[max(0, min(WW, int(x)))]

    def slope_deg(self, t):
        x = t["x"]
        return math.degrees(math.atan2(
            -(self.h[min(WW, int(x) + 3)] - self.h[max(0, int(x) - 3)]), 6))

    def tick(self):
        now = time.perf_counter()
        dt = min(0.05, now - self.last) if self.last else 0.016
        self.last = now
        if now - getattr(self, "_th", 0) > 2.0:
            self._th = now
            d = is_dark_theme()
            if d != self.dark:
                self.dark = d
                self.ink = QColor(245, 245, 245) if d else QColor(24, 24, 24)
                self.card = QColor(23, 24, 28) if d else QColor(247, 245, 239)
        rate = 1.0
        if self.slowmo > 0:
            self.slowmo = max(0.0, self.slowmo - dt)
            rate = 0.3
        if not self.paused:
            self.step(dt * rate)
        if self.info_open and getattr(self, "info_rect", None):
            g = self.mapToGlobal(QPoint(0, 0))
            r = self.info_rect
            kk = getattr(self, "k", 1.0)
            pos = QCursor.pos()
            inside = (g.x() + r.x() * kk <= pos.x()
                      <= g.x() + (r.x() + r.width()) * kk
                      and g.y() + r.y() * kk <= pos.y()
                      <= g.y() + (r.y() + r.height()) * kk)
            if inside:
                self.info_out = 0.0
            elif not self.info_out:
                self.info_out = now
            elif now - self.info_out > 3.0:
                self.info_open = False
                self.info_out = 0.0
        self.marks = [m for m in self.marks if now - m[2] < 0.5]
        self.floats = [f for f in self.floats if now - f[3] < 1.0]
        self.trails = [t for t in self.trails if t["until"] > self.round_no]
        if self.banner and now - self.banner[1] > 1.6:
            self.banner = None
        if self.shake > 0:
            self.shake = max(0.0, self.shake - dt)
        self.check_info(now)
        self.update()

    def step(self, dt):
        if self.state in ("over", "match_over"):
            return
        t = self.act
        if t is None:
            return
        if self.state == "aim" and t["is_player"]:
            t["angle"] = max(A_MIN, min(A_MAX, t["angle"]))
            if self.keys.get(self.binds["left"]) and t["fuel"] > 0:
                dx = min(MOVE * dt, t["fuel"])
                t["x"] = max(30, t["x"] - dx)
                t["fuel"] = max(0, t["fuel"] - dx)
            if self.keys.get(self.binds["right"]) and t["fuel"] > 0:
                dx = min(MOVE * dt, t["fuel"])
                t["x"] = min(WW - 30, t["x"] + dx)
                t["fuel"] = max(0, t["fuel"] - dx)
            if self.keys.get(self.binds["up"]):
                t["angle"] = min(A_MAX, t["angle"] + 50 * dt)
            if self.keys.get(self.binds["down"]):
                t["angle"] = max(A_MIN, t["angle"] - 50 * dt)
            if self.keys.get(self.binds["minus"]):
                t["power"] = max(P_MIN, t["power"] - 0.55 * dt)
            if self.keys.get(self.binds["plus"]):
                t["power"] = min(P_MAX, t["power"] + 0.55 * dt)
            t["power"] = min(t["power"], self.power_cap(t))
        elif self.state == "ai_move":
            if t["x"] != t.get("move_to", t["x"]):
                st = MOVE * dt
                if t["x"] < t["move_to"]:
                    t["x"] = min(t["move_to"], t["x"] + st)
                else:
                    t["x"] = max(t["move_to"], t["x"] - st)
            self.timer -= dt
            if self.timer <= 0:
                self.ai_aim()
        elif self.state == "ai_aim":
            self.timer += dt
            k = min(1.0, self.timer / 1.1)
            t["angle"] = t["aim_from"] + (t["aim_to"] - t["aim_from"]) * k
            if k >= 1.0:
                self.fire()
        elif self.state == "flying" and self.projs:
            self.step_proj(dt)
        elif self.state == "settle":
            self.timer -= dt
            if self.timer <= 0:
                self.resolve()
        elif self.state == "battle_over":
            self.timer -= dt
            if self.timer <= 0:
                if self.mode == "endless":
                    if getattr(self, "last_winner", 0) == 1:
                        self.battle_no += 1
                        self.ensure_stats()
                        self.stats["endless"][self.diff] = max(
                            self.stats["endless"][self.diff], self.battle_no)
                        self.start_battle()
                    else:
                        self.state = "match_over"
                        self.msg = "游戏结束"
                elif max(self.score) >= 3:
                    self.state = "match_over"
                    self.msg = "整轮赢了" if self.score[1] >= 3 else "整轮输了"
                else:
                    self.battle_no += 1
                    self.start_battle()
        for u in self.units:
            if u["falling"]:
                u["fall_v"] += 1400 * dt
                u["y"] = (u["y"] if u["y"] is not None else WH) + u["fall_v"] * dt
                if u["y"] > WH + 60:
                    u["hp"] = 0
                    u["falling"] = False
                    self.check_end()

    def alive_foes(self, u):
        return [v for v in self.units if v["team"] != u["team"] and v["hp"] > 0]

    def muzzle(self, t, ang):
        """炮口位置：和 draw_tank 里的炮管根部用同一套车体姿态变换。"""
        a = math.radians(ang)
        x = t["x"]
        slope = 0.0 if t["falling"] else math.atan2(
            -(self.h[min(WW, int(x) + 3)] - self.h[max(0, int(x) - 3)]), 6)
        ca, sa = math.cos(slope), math.sin(slope)
        lx = -3.0 * t["facing"]
        ly = -27.0
        bx = x + lx * ca - ly * sa
        by = self.gy(x) + lx * sa + ly * ca
        return (bx + math.cos(a) * 30, by - math.sin(a) * 30)

    def speed(self, t):
        return SPD_MIN + (SPD_MAX - SPD_MIN) * max(0.0, min(1.0, t["power"]))

    def fire(self):
        t = self.act
        ang = t["angle"] - self.slope_deg(t)
        powers = [t["power"]]
        if t.get("double"):
            t["double"] = False
            base = t["power"]
            powers = [max(P_MIN, min(P_MAX, base + d))
                      for d in (-0.08, -0.04, 0.0, 0.04, 0.08)]
        self.projs = []
        self._shotpath = []
        self._shot_kills = 0
        self._dk_done = False
        self._fuse = None
        self.stats["shots"] += 1
        bounces = 1 if t.get("weapon") == "bounce" else 0
        cap = self.power_cap(t)
        for pw in powers:
            pw = min(pw, cap)
            mx, my = self.muzzle(t, ang)
            a = math.radians(ang)
            v = SPD_MIN + (SPD_MAX - SPD_MIN) * pw
            self.projs.append([mx, my, math.cos(a) * v, -math.sin(a) * v, bounces])
        self.state = "flying"
        play("fire")
        if t.get("weapon") not in (None, "std"):
            fx = t["x"]
            self.floats.append([fx, self.gy(fx) - 46,
                                WEAPONS[t["weapon"]]["name"], time.perf_counter()])
            if not t["is_player"] and t.get("weapon") == "air":
                self._fuse = {"x": getattr(self, "_ai_target_x", None),
                              "t0": time.perf_counter()}

    def sim(self, t, ang, power, wind):
        mx, my = self.muzzle(t, ang)
        a = math.radians(ang)
        v = SPD_MIN + (SPD_MAX - SPD_MIN) * power
        vx, vy = math.cos(a) * v, -math.sin(a) * v
        x, y = mx, my
        for _ in range(700):
            vy += GRAV * 0.02
            vx += wind * 16 * 0.02
            x += vx * 0.02
            y += vy * 0.02
            if x < 0 or x > WW:
                return x
            if self.slab_at(x, y):
                return x
            if not self.is_void(x) and y >= self.gy(x):
                return x
            if y > WH:
                return x
        return x

    def solve_power(self, t, target, ang, wind):
        lo, hi = P_MIN, P_MAX
        for _ in range(20):
            mid = (lo + hi) / 2
            lx = self.sim(t, ang, mid, wind)
            if target["x"] > t["x"]:
                if lx < target["x"]:
                    lo = mid
                else:
                    hi = mid
            else:
                if lx > target["x"]:
                    lo = mid
                else:
                    hi = mid
        return (lo + hi) / 2

    def ai_aim(self):
        t = self.act
        foes = self.alive_foes(t)
        if not foes:
            return
        def score(v):
            sc = abs(v["x"] - t["x"]) - (HP_MAX - v["hp"]) * 3
            for w in self.units:
                if w is not t and w["team"] == t["team"] and w["hp"] > 0:
                    if abs(w["x"] - v["x"]) < 60:
                        sc += 220
            return sc
        target = min(foes, key=score)
        cfg = DIFF_CFG[self.diff]
        if random.random() < cfg["ai_retarget"]:
            target = random.choice(foes)
        right = target["x"] > t["x"]
        wp = t.get("weapon", "std")
        wind = self.wind * random.uniform(0.8, 1.2)
        if wp == "bounce":
            ang = random.uniform(8, 30) if right else random.uniform(150, 172)
            ang += random.gauss(0, cfg["ai_ang"] * 0.6)
            off = random.uniform(70, 160)
            fake = {"x": target["x"] - (off if right else -off)}
            p = self.solve_power(t, fake, ang, wind)
        elif wp == "air":
            ang = random.uniform(22, 62) if right else random.uniform(118, 158)
            ang += random.gauss(0, cfg["ai_ang"])
            p = self.solve_power(t, target, ang, wind)
        else:
            ang = random.uniform(15, 75) if right else random.uniform(105, 165)
            ang += random.gauss(0, cfg["ai_ang"])
            p = self.solve_power(t, target, ang, wind)
        self._ai_target_x = target["x"]
        p += random.gauss(0, cfg["ai_noise"])
        t["aim_from"] = t["angle"]
        t["aim_to"] = max(A_MIN, min(A_MAX, ang + self.slope_deg(t)))
        t["power"] = max(P_MIN, min(min(P_MAX, self.power_cap(t)), p))
        self.state = "ai_aim"
        self.timer = 0.0

    def step_proj(self, dt):
        alive = []
        shooter = self.act
        for idx, proj in enumerate(self.projs):
            x, y, vx, vy = proj[0], proj[1], proj[2], proj[3]
            bounces = proj[4] if len(proj) > 4 else 0
            h = dt / 5
            hit = False
            for _ in range(5):
                vy += GRAV * h
                vx += self.wind * 16 * h
                x += vx * h
                y += vy * h
                if x < 0 or x > WW:
                    hit = True
                    break
                if self._fuse and shooter is not None and \
                        abs(x - self._fuse["x"]) < 55 and vy > 0 and \
                        time.perf_counter() - self._fuse["t0"] > 0.5:
                    self.explode(x, y, False)
                    play("air")
                    hit = True
                    break
                for u in self.units:
                    if u["hp"] <= 0:
                        continue
                    ty = self.gy(u["x"]) - 14
                    if (x - u["x"]) ** 2 + (y - ty) ** 2 < 20 ** 2:
                        self.explode(x, y, False)
                        hit = True
                        break
                if hit:
                    break
                slab = self.slab_at(x, y)
                if slab is not None:
                    if bounces:
                        y = slab["y"] - 1
                        vy = -abs(vy) * 0.6
                        vx *= 0.85
                        bounces -= 1
                        play("bounce")
                        continue
                    self.explode(x, y, False)
                    slab["hp"] = slab.get("hp", 3) - 1
                    if slab["hp"] <= 0:
                        if slab in self.slabs:
                            self.slabs.remove(slab)
                        self.collapse_slab(slab)
                    hit = True
                    break
                if not self.is_void(x) and y >= self.gy(x):
                    if bounces:
                        y = self.gy(x) - 1
                        vy = -abs(vy) * 0.6
                        vx *= 0.85
                        bounces -= 1
                        play("bounce")
                        continue
                    self.explode(x, y, True)
                    hit = True
                    break
                if y > WH:
                    hit = True
                    break
            if not hit:
                alive.append([x, y, vx, vy, bounces])
                if idx == 0 and len(self._shotpath) < 600:
                    self._shotpath.append((x, y))
        self.projs = alive
        if not self.projs:
            self._fuse = None
            self.end_shot()

    def explode(self, x, y, crater):
        self.projs = []
        self.boom = [x, y, 0.0]
        if crater:
            for xi in range(max(0, int(x) - CR_R), min(WW, int(x) + CR_R)):
                tt = (xi - x) / CR_R
                if abs(tt) >= 1:
                    continue
                dep = CR_D * math.cos(tt * math.pi / 2)
                if self.h[xi] - dep <= 0.5:
                    self.h[xi] = 0.0
                    self.void[xi] = True
                else:
                    self.h[xi] = max(0.0, self.h[xi] - dep)
        shooter = self.act
        wspec = WEAPONS.get((shooter or {}).get("weapon", "std"), WEAPONS["std"])
        for u in self.units:
            if u["hp"] <= 0:
                continue
            d = math.hypot(u["x"] - x, (self.gy(u["x"]) - 14) - y)
            if d < wspec["rd"]:
                dmg = wspec["d"]
            elif d < wspec["rn"]:
                dmg = wspec["n"]
            else:
                dmg = 0
            if dmg:
                if u is self.player and self.player.get("shield", 0) > 0:
                    if dmg >= wspec["d"]:
                        if self.player["shield"] >= 2:
                            self.player["shield"] = 0
                            dmg = 0
                        else:
                            self.player["shield"] = 0
                            dmg = dmg // 2
                    else:
                        self.player["shield"] -= 1
                        dmg = 0
            if dmg and self.diff == "hard" and shooter is not None:
                dh = self.gy(u["x"]) - self.gy(shooter["x"])
                if dh >= 45:
                    dmg = int(round(dmg * 1.3))
                elif dh <= -45:
                    dmg = int(round(dmg * 0.85))
            if dmg:
                self.stats["hits"] += 1
                self.marks.append([x, y, time.perf_counter()])
                if shooter and shooter["is_player"]:
                    dmg += shooter.get("bonus", 0)
                dead = u["hp"] - dmg <= 0
                if dead:
                    self.shake = 0.25
                    self.slowmo = 0.35
                    if u["team"] == 1:
                        self.stats["kills"] += 1
                u["hp"] = max(0, u["hp"] - dmg)
                fy = self.gy(u["x"]) - 30
                if dead:
                    self.floats.append([u["x"], fy - 6, "击杀", time.perf_counter()])
                    play("kill")
                else:
                    self.floats.append([u["x"], fy, "-%d" % dmg,
                                        time.perf_counter()])
                    play("hit")
                if shooter and shooter["is_player"]:
                    self._turn_dmg += dmg
                    self.combo = min(9, self.combo + 1)
                    mult = 1.0 + 0.1 * min(5, self.combo)
                    if u["team"] == 1:
                        gain = int(round(dmg * mult))
                        self.coins += gain
                        self.stats["best_coins"] = max(self.stats["best_coins"],
                                                       self.coins)
                        play("coin")
                        if dead:
                            self._shot_kills += 1
                            if self._shot_kills >= 2 and not self._dk_done:
                                self._dk_done = True
                                self.coins += 100
                                self.banner = ["双杀 +100", time.perf_counter()]
                                play("double")
        if shooter and shooter["is_player"]:
            shooter["bonus"] = 0
        self.state = "settle"
        self.timer = 0.7

    def end_shot(self):
        self.state = "settle"
        self.timer = 0.45

    def detonate(self):
        """空爆：飞行中按空格，在弹丸当前位置引爆。"""
        if not self.projs or self.act is None:
            return
        if self.act.get("weapon") != "air":
            return
        x, y = self.projs[0][0], self.projs[0][1]
        self._fuse = None
        self.explode(x, y, False)
        play("air")

    def reassign_control(self):
        """主控坦克被打掉后，自动接管血量最高的友方坦克。"""
        if self.player["hp"] > 0:
            return False
        alive = [u for u in self.units if u["team"] == 0 and u["hp"] > 0]
        if not alive:
            return False
        best = max(alive, key=lambda u: (u["hp"], -u["x"]))
        self.player["is_player"] = False
        best["is_player"] = True
        self.player = best
        if self.act is best and self.state in ("ai_move", "ai_aim"):
            self.state = "aim"
            self.timer = 0.0
        self.floats.append([best["x"], self.gy(best["x"]) - 46, "接管",
                            time.perf_counter()])
        self.banner = ["%s 号车接管" % best["label"], time.perf_counter()]
        play("buy")
        return True

    def check_end(self):
        if self.state in ("battle_over", "match_over"):
            return True
        if self.player["hp"] <= 0:
            self.reassign_control()
        if not any(u["hp"] > 0 and u["team"] == 0 for u in self.units):
            self.battle_end(0)
            return True
        if not any(u["hp"] > 0 and u["team"] == 1 for u in self.units):
            self.battle_end(1)
            return True
        return False

    def battle_end(self, winner):
        if self.state in ("battle_over", "match_over"):
            return
        self.last_winner = winner
        self.score[winner] += 1
        if winner == 1:
            self.stats["wins"] += 1
        self.state = "battle_over"
        self.timer = 2.4
        self.msg = "这一场赢了" if winner == 1 else "这一场输了"

    def resolve(self):
        if self.trail_until > self.round_no and len(self._shotpath) > 6:
            self.trails.append({"pts": list(self._shotpath),
                                "until": self.trail_until})
        self._shotpath = []
        if self.act is self.player:
            if self._turn_dmg <= 0:
                self.combo = 0
            self._turn_dmg = 0
        for u in self.units:
            if not u["falling"] and self.is_void(u["x"]):
                u["falling"] = True
                u["y"] = self.gy(u["x"])
                u["fall_v"] = 0.0
        if any(u["falling"] for u in self.units):
            self.timer = 0.6
            return
        if self.check_end():
            return
        self.oi += 1
        self.start_turn()

    # ---------------------------------------------------------------- drawing
    @staticmethod
    def _endless_lineup(n):
        slots = []
        for i in range(5):
            if i < n - 1:
                slots.append("ally")
            elif i < n - 1 + n:
                slots.append("enemy")
            else:
                slots.append("empty")
        return slots

    def draw_start(self, p):
        cw, ch = 260, 240
        x0 = (self.play_w - cw) // 2
        y0 = (VH - ch) // 2
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 5, 5)
        # 难度开关
        p.setFont(self.f_small)
        p.drawText(QRectF(x0 + 14, y0 + 8, 44, 22),
                   int(Qt.AlignLeft | Qt.AlignVCenter), "难度")
        self.diff_rects = []
        for i, key in enumerate(("normal", "hard")):
            r = QRectF(x0 + 66 + i * 74, y0 + 8, 66, 22)
            self.diff_rects.append((r, key))
            if self.diff == key:
                p.setBrush(self.ink)
                p.drawRect(r)
                p.setPen(QPen(self.card, 1.0))
                p.drawText(r, int(Qt.AlignCenter), DIFF_CFG[key]["name"])
                p.setPen(QPen(self.ink, 1.0))
                p.setBrush(self.card)
            else:
                p.drawRect(r)
                p.drawText(r, int(Qt.AlignCenter), DIFF_CFG[key]["name"])
        p.setFont(self.f_big)
        p.drawText(QRectF(x0, y0 + 34, cw, 34), int(Qt.AlignCenter), "摸鱼小游戏")
        p.setFont(self.f_small)
        p.drawText(QRectF(x0, y0 + 66, cw, 16), int(Qt.AlignCenter),
                   "开始摸鱼吧")
        p.setFont(self.f_mid)
        self.start_rects = []
        for i, (act, label) in enumerate((("new", "新游戏"), ("load", "载入存档"),
                                          ("endless", "无尽模式"))):
            r = QRectF(x0 + 40, y0 + 86 + i * 40, cw - 80, 32)
            self.start_rects.append((r, act))
            p.drawRect(r)
            p.drawText(r, int(Qt.AlignCenter), label)
        p.setFont(self.f_small)
        p.drawText(QRectF(x0, y0 + ch - 20, cw, 16), int(Qt.AlignCenter),
                   "难度影响地形、武器与物价")

    def draw_endless(self, p):
        cw, ch = 240, 190
        x0 = (self.play_w - cw) // 2
        y0 = (VH - ch) // 2
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 5, 5)
        p.setFont(self.f_mid)
        p.drawText(QRectF(x0, y0 + 8, cw, 22), int(Qt.AlignCenter), "无尽模式")
        self.endless_rects = []
        for i, n in enumerate((1, 2, 3)):
            r = QRectF(x0 + 30, y0 + 38 + i * 40, cw - 60, 30)
            self.endless_rects.append((r, n))
            p.drawRect(r)
            p.drawText(r, int(Qt.AlignCenter), "%d v %d" % (n, n))
        p.setFont(self.f_small)
        p.drawText(QRectF(x0, y0 + ch - 22, cw, 16), int(Qt.AlignCenter),
                   "当前难度：%s   ESC 返回" % self.diff_name())

    def draw_lineup(self, p):
        self.lineup = (list(self.lineup or []) + ["empty"] * 5)[:5]
        cw, ch = 396, 186
        x0 = (self.play_w - cw) // 2
        y0 = (VH - ch) // 2
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 5, 5)
        p.setFont(self.f_mid)
        p.drawText(QRectF(x0, y0 + 8, cw, 22), int(Qt.AlignCenter), "编队")
        p.setFont(self.f_small)
        p.drawText(QRectF(x0 + cw - 110, y0 + 12, 100, 16),
                   int(Qt.AlignRight | Qt.AlignVCenter), self.diff_name())
        p.drawText(QRectF(x0, y0 + 30, cw, 16), int(Qt.AlignCenter),
                   "点格子切换：敌 / 友 / 空，至少 1 个敌人")
        self.slot_rects = []
        cwid, cgap = 60, 9
        total = 5 * cwid + 4 * cgap
        cx = x0 + (cw - total) // 2
        cy = y0 + 54
        marks = {"empty": "空", "ally": "友", "enemy": "敌"}
        p.setFont(self.f_mid)
        for i, s in enumerate(self.lineup):
            r = QRectF(cx + i * (cwid + cgap), cy, cwid, 38)
            self.slot_rects.append(r)
            p.drawRect(r)
            p.drawText(r, int(Qt.AlignCenter), marks.get(s, "空"))
        has_enemy = "enemy" in self.lineup
        self.weapon_rects = []
        if self.diff == "hard":
            for i, (key, label) in enumerate(PICK_ORDER):
                r = QRectF(x0 + 18 + i * 92, y0 + 98, 84, 26)
                self.weapon_rects.append((r, key))
                if self.weapon == key:
                    p.setBrush(self.ink)
                    p.drawRect(r)
                    p.setPen(QPen(self.card, 1.0))
                    p.drawText(r, int(Qt.AlignCenter), label)
                    p.setPen(QPen(self.ink, 1.0))
                    p.setBrush(self.card)
                else:
                    p.drawRect(r)
                    p.drawText(r, int(Qt.AlignCenter), label)
        else:
            p.drawText(QRectF(x0, y0 + 98, cw, 26), int(Qt.AlignCenter),
                       "普通模式固定标准弹")
        self.start_rect = QRectF(x0 + cw // 2 - 52, y0 + ch - 44, 104, 30)
        p.drawRect(self.start_rect)
        p.drawText(self.start_rect, int(Qt.AlignCenter),
                   "开始" if has_enemy else "需 1 个敌人")

    def draw_hud(self, p):
        x0 = self.play_w + GAP
        y0 = VH - HUD_H
        w, h = HUD_W, HUD_H
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRect(QRectF(x0, y0, w, h))
        p.drawLine(QPointF(x0 + 52, y0 + 3), QPointF(x0 + 52, y0 + h - 3))
        p.setFont(self.f_small)
        cy = y0 + 12
        p.drawLine(QPointF(x0 + 6, cy), QPointF(x0 + 34, cy))
        if self.wind >= 0:
            p.drawLine(QPointF(x0 + 34, cy), QPointF(x0 + 28, cy - 3))
            p.drawLine(QPointF(x0 + 34, cy), QPointF(x0 + 28, cy + 3))
        else:
            p.drawLine(QPointF(x0 + 6, cy), QPointF(x0 + 12, cy - 3))
            p.drawLine(QPointF(x0 + 6, cy), QPointF(x0 + 12, cy + 3))
        p.drawText(QRectF(x0 + 35, cy - 7, 16, 14),
                   int(Qt.AlignLeft | Qt.AlignVCenter), "%.1f" % abs(self.wind))
        shown = self.act if (self.act and self.act["hp"] > 0) else self.player
        pw = shown["power"] if shown else 0.75
        cap = int(round(self.power_cap(shown) * 100)) if shown else 100
        cur = int(round(pw * 100))
        p.setFont(self.f_small)
        if cur >= cap:
            p.setPen(QPen(QColor(214, 150, 40), 1.0))
        p.drawText(QRectF(x0 + 5, y0 + 22, 38, 14),
                   int(Qt.AlignLeft | Qt.AlignVCenter), "%d%%/%d" % (cur, cap))
        p.setPen(QPen(self.ink, 1.0))
        if self.combo >= 2:
            p.setFont(self.f_small)
            p.setPen(QPen(QColor(214, 150, 40), 1.0))
            p.drawText(QRectF(x0 + 42, y0 + 22, 10, 14),
                       int(Qt.AlignLeft | Qt.AlignVCenter), "x%d" % self.combo)
            p.setPen(QPen(self.ink, 1.0))
        fy = y0 + 48
        p.setFont(self.f_small)
        p.drawLine(QPointF(x0 + 6, fy), QPointF(x0 + 46, fy))
        fuel = self.act["fuel"] if self.act else self.fuel_max()
        frac = max(0.0, min(1.0, fuel / self.fuel_max()))
        px = x0 + 6 + 40 * frac
        p.setBrush(self.ink)
        p.drawPolygon(QPolygonF([QPointF(px, fy - 1), QPointF(px - 3, fy - 6),
                                 QPointF(px + 3, fy - 6)]))
        p.setBrush(self.card)
        p.drawLine(QPointF(x0 + 112, y0 + 3), QPointF(x0 + 112, y0 + h - 3))
        for r in (1, 2):
            p.drawLine(QPointF(x0 + 52, y0 + r * 20), QPointF(x0 + w - 2, y0 + r * 20))
        p.setFont(self.f_small)
        for i, u in enumerate(self.units[:6]):
            r, c = divmod(i, 2)
            ux = x0 + 55 + c * 58
            uy = y0 + r * 20
            col = QColor(230, 60, 70) if u is self.act and u["hp"] > 0 else self.ink
            p.setPen(QPen(col, 1.0))
            p.drawText(QRectF(ux, uy, 56, 20),
                       int(Qt.AlignLeft | Qt.AlignVCenter),
                       "%s %d" % (u["label"], int(u["hp"])))
        p.setPen(QPen(self.ink, 1.0))

    def draw_info(self, p):
        marks = {"empty": "空", "ally": "友", "enemy": "敌"}
        lines = []
        lines.append("编队 " + " ".join(marks.get(s, "空") for s in (self.lineup or [])))
        lines.append("金币 %d   比分 %d:%d" % (self.coins, self.score[1], self.score[0]))
        lines.append("第 %d 场   第 %d 回合   %s" % (self.battle_no, self.round_no,
                                                self.diff_name()))
        a = self.act
        if a:
            lines.append("当前 %s  血 %d  力度 %d%%/%d%%" % (
                a["label"], int(a["hp"]), round(a["power"] * 100),
                round(self.power_cap(a) * 100)))
        extra = []
        if self.combo >= 2:
            extra.append("连击 x%d" % self.combo)
        left = max(0, self.trail_until - self.round_no)
        if left:
            extra.append("残影 %d 回合" % left)
        if self.player.get("shield", 0):
            extra.append("护盾 %d" % self.player["shield"])
        if self.player.get("double"):
            extra.append("双发 待发")
        if extra:
            lines.append("  ".join(extra))
        for u in self.units:
            if u["hp"] > 0:
                wn = WEAPONS.get(u.get("weapon", "std"), WEAPONS["std"])["name"]
                if wn == "标准":
                    lines.append("%s  %d" % (u["label"], int(u["hp"])))
                else:
                    lines.append("%s  %d  %s" % (u["label"], int(u["hp"]), wn))
        cw = 208
        ch = 12 + 14 * len(lines)
        x0 = self.play_w - cw - 4
        y0 = max(4, VH - HUD_H - ch - 6)
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 4, 4)
        self.info_rect = QRectF(x0, y0, cw, ch)
        p.setFont(self.f_small)
        for i, line in enumerate(lines):
            p.drawText(QRectF(x0 + 8, y0 + 6 + i * 14, cw - 16, 14),
                       int(Qt.AlignLeft | Qt.AlignVCenter), line)

    def draw_tank(self, p, t, sx, sy):
        active = t is self.act
        tink = QColor(230, 60, 70) if active else self.ink
        x = t["x"]
        y = t["y"] if (t["falling"] and t["y"] is not None) else self.gy(x)
        facing = t["facing"]
        slope = 0.0 if t["falling"] else math.atan2(
            -(self.h[min(WW, int(x) + 3)] - self.h[max(0, int(x) - 3)]), 6)
        ca, sa = math.cos(slope), math.sin(slope)

        def T(px, py):
            lx = px * facing
            return QPointF((x + lx * ca - py * sa) * sx,
                           (y + lx * sa + py * ca) * sy)

        bw, bh, r = 56, 22, 10
        hl = bw / 2 - r
        bcy = -bh / 2
        pts = [(-hl + 2 * hl * i / 10, -bh) for i in range(11)]
        for i in range(1, 13):
            ang = -math.pi / 2 + math.pi * i / 12
            pts.append((hl + r * math.cos(ang), bcy + r * math.sin(ang)))
        pts += [(hl - 2 * hl * i / 10, 0) for i in range(1, 11)]
        for i in range(1, 13):
            ang = math.pi / 2 + math.pi * i / 12
            pts.append((-hl + r * math.cos(ang), bcy + r * math.sin(ang)))

        # 炮管跟着车体姿态走：angle 是相对车体的角，世界角 = angle - 车体斜率
        a = math.radians(t["angle"]) - slope
        tx, ty = -5, -bh + 1
        bx, by = tx + 10 * 0.2, ty - 10 * 0.6
        base = T(bx, by)
        tip = QPointF(base.x() + 30 * math.cos(a) * sx,
                      base.y() - 30 * math.sin(a) * sy)
        p.setPen(QPen(tink, 1.1))
        p.drawLine(base, tip)

        p.setPen(QPen(tink, 1.2))
        p.setBrush(QColor(255, 200, 206) if active else self.card)
        p.drawPolygon(QPolygonF([T(px, py) for px, py in pts]))

        arc = [T(tx + 10 * math.cos(math.pi + math.pi * i / 24),
                 ty + 10 * math.sin(math.pi + math.pi * i / 24))
               for i in range(25)]
        p.setPen(QPen(tink, 1.2))
        p.drawPolyline(QPolygonF(arc))
        p.setBrush(self.card)
        p.drawEllipse(tip, 2.2, 2.2)
        p.setFont(self.f_small)
        lp = T(0, -11)
        p.drawText(QRectF(lp.x() - 10, lp.y() - 7, 20, 14),
                   int(Qt.AlignCenter), t["label"])

    def draw_shop(self, p):
        cw, ch = 340, 236
        x0 = (self.play_w - cw) // 2
        y0 = (VH - ch) // 2
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 4, 4)
        p.setFont(self.f_mid)
        p.drawText(QRectF(x0, y0 + 4, cw, 20), int(Qt.AlignCenter), "商店")
        p.setFont(self.f_small)
        p.drawText(QPointF(x0 + 8, y0 + 30), "金币 %d" % self.coins)
        p.drawText(QPointF(x0 + 92, y0 + 30),
                   "第 %d 场 · 物价 +%d%%" % (self.battle_no,
                                             round((self.infl_factor() - 1) * 100)))
        left = max(0, self.trail_until - self.round_no)
        if left:
            trail_label = "弹道残影 剩 %d 回合" % left
        else:
            trail_label = "弹道残影 3 回合（%d）" % self.price("trail")
        items = [("heal", "修理自己 +20（%d）" % self.price("heal")),
                 ("fuel", "燃料 +80（%d）" % self.price("fuel")),
                 ("heavy", "重弹 +10（%d）" % self.price("heavy")),
                 ("ally", "维修包 队友 +20（%d）" % self.price("ally")),
                 ("double", "双发 5 弹（%d）" % self.price("double")),
                 ("shield", "护盾 2 点（%d）" % self.price("shield")),
                 ("trail", trail_label)]
        self.shop_rects = []
        for i, (act, label) in enumerate(items):
            col = i % 2
            row = i // 2
            r = QRectF(x0 + 8 + col * 166, y0 + 38 + row * 27, 158, 24)
            self.shop_rects.append((r, act))
            p.drawRect(r)
            p.drawText(r, int(Qt.AlignCenter), label)
        self.ally_rects = []
        if self.ally_select:
            p.setFont(self.f_mid)
            p.drawText(QRectF(x0 + 8, y0 + 156, 200, 18),
                       int(Qt.AlignLeft | Qt.AlignVCenter), "选择队友")
            for u in self.units:
                if u["team"] == 0 and not u["is_player"] and u["hp"] > 0:
                    i = u["label"]
                    r = QRectF(x0 + 88 + (ord(i) - ord("1")) * 36, y0 + 154, 32, 20)
                    self.ally_rects.append((r, u))
                    p.drawRect(r)
                    p.drawText(r, int(Qt.AlignCenter), i)
        self.shop_close = QRectF(x0 + cw // 2 - 40, y0 + ch - 26, 80, 20)
        p.setFont(self.f_small)
        p.drawRect(self.shop_close)
        p.drawText(self.shop_close, int(Qt.AlignCenter), "关闭")

    def dim_backdrop(self, p):
        c = self.card
        p.fillRect(QRectF(0, 0, self.play_w + GAP + HUD_W, VH),
                   QColor(c.red(), c.green(), c.blue(), 220))

    def draw_slots(self, p):
        cw, ch = 300, 206
        x0 = (self.play_w - cw) // 2
        y0 = (VH - ch) // 2
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 4, 4)
        p.setFont(self.f_mid)
        p.drawText(QRectF(x0, y0 + 6, cw, 20), int(Qt.AlignCenter),
                   "保存存档" if self.slot_open == "save" else "载入存档")
        self.slot_rects = []
        p.setFont(self.f_small)
        for i in range(3):
            r = QRectF(x0 + 10, y0 + 36 + i * 44, cw - 20, 38)
            self.slot_rects.append(r)
            p.drawRect(r)
            d = self.slots[i]
            if d:
                txt = "%d  %s  %d:%d  第%d场  %d金" % (
                    i + 1, "无尽" if d.get("mode") == "endless" else "正常",
                    d.get("score", [0, 0])[1], d.get("score", [0, 0])[0],
                    d.get("battle", 1), d.get("coins", 0))
            else:
                txt = "%d  空" % (i + 1)
            p.drawText(r, int(Qt.AlignLeft | Qt.AlignVCenter), "  " + txt)
        p.drawText(QRectF(x0, y0 + ch - 22, cw, 16), int(Qt.AlignCenter),
                   "ESC / 右键 返回" if self.slot_from == "menu" else "ESC / 右键 关闭")

    def draw_stats(self, p):
        st = self.stats
        self.ensure_stats()
        end = st["endless"]
        mode = "无尽模式" if self.mode == "endless" else "正常模式"
        where = ("第 %d 波" % self.battle_no if self.mode == "endless"
                 else "第 %d / 5 场" % self.battle_no)
        lines = ["统计",
                 "%s · %s" % (mode, self.diff_name()),
                 "%s   第 %d 回合" % (where, self.round_no),
                 "开火 %d   命中 %d" % (st["shots"], st["hits"]),
                 "命中率 %d%%   击毁 %d" % (
                     100 * st["hits"] // max(1, st["shots"]), st["kills"]),
                 "胜场 %d   金币 %d" % (st["wins"], self.coins),
                 "最高金币 %d" % st["best_coins"],
                 "无尽最高  普通 %d 波" % end["normal"],
                 "无尽最高  困难 %d 波" % end["hard"]]
        cw, ch = 208, 20 + 18 * len(lines)
        x0 = (self.play_w - cw) // 2
        y0 = (VH - ch) // 2
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 4, 4)
        p.setFont(self.f_mid)
        for i, line in enumerate(lines):
            p.drawText(QRectF(x0, y0 + 4 + i * 18, cw, 18),
                       int(Qt.AlignCenter), line)

    def draw_settings(self, p):
        rows = [("left", "左移"), ("right", "右移"), ("up", "炮管上"),
                ("down", "炮管下"), ("minus", "力度-"), ("plus", "力度+"),
                ("shop", "商店"), ("info", "信息"), ("collapse", "收起")]
        nrows = (len(rows) + 1) // 2
        cw = 380
        ch = 34 + nrows * 26 + 30 + 22
        x0 = (self.play_w - cw) // 2
        y0 = (VH - ch) // 2
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 4, 4)
        p.setFont(self.f_mid)
        p.drawText(QRectF(x0, y0 + 6, cw, 22), int(Qt.AlignCenter), "按键设置")
        half = cw // 2
        p.drawLine(QPointF(x0 + half, y0 + 30),
                   QPointF(x0 + half, y0 + 30 + nrows * 26))
        for r in range(nrows + 1):
            p.drawLine(QPointF(x0 + 8, y0 + 30 + r * 26),
                       QPointF(x0 + cw - 8, y0 + 30 + r * 26))
        self.bind_rects = []
        for idx, (act, label) in enumerate(rows):
            col = idx % 2
            row = idx // 2
            r = QRectF(x0 + col * half + 8, y0 + 30 + row * 26, half - 16, 26)
            self.bind_rects.append((r, act))
            val = "按新键…" if self.bind_wait == act else self.binds[act]
            p.drawText(r, int(Qt.AlignLeft | Qt.AlignVCenter),
                       "%s    %s" % (label, val))
        p.setFont(self.f_small)
        sy = y0 + 30 + nrows * 26
        p.drawLine(QPointF(x0 + 8, sy), QPointF(x0 + cw - 8, sy))
        self.scale_rect = QRectF(x0 + 8, sy + 2, cw - 16, 24)
        p.drawText(self.scale_rect, int(Qt.AlignCenter),
                   "界面缩放    %s（点我切换）" % self.scale_label())
        p.drawText(QRectF(x0, y0 + ch - 20, cw, 16), int(Qt.AlignCenter),
                   "点一行再按新键   ESC 关闭")

    def draw_focus(self, p):
        r = QRectF(self.play_w + GAP + HUD_W - 24, VH - HUD_H - 26, 22, 22)
        self.focus_rect = r
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(r, 3, 3)
        c = QPointF(r.x() + 10, r.y() + 10)
        p.drawEllipse(c, 3.5, 3.5)
        p.drawLine(QPointF(c.x(), c.y() - 6), QPointF(c.x(), c.y() - 3))
        p.drawLine(QPointF(c.x(), c.y() + 3), QPointF(c.x(), c.y() + 6))
        p.drawLine(QPointF(c.x() - 6, c.y()), QPointF(c.x() - 3, c.y()))
        p.drawLine(QPointF(c.x() + 3, c.y()), QPointF(c.x() + 6, c.y()))

    def draw_collapsed(self, p):
        # 停在任务栏上方，不压在任务栏图标上
        r = QRectF(self.play_w + GAP + HUD_W - 36, VH - HUD_H - 34, 32, 28)
        p.setPen(QPen(self.ink, 1.0))
        p.setBrush(self.card)
        p.drawRoundedRect(r, 3, 3)
        for i in range(3):
            p.drawLine(QPointF(r.x() + 7, r.y() + 8 + i * 6),
                       QPointF(r.x() + 25, r.y() + 8 + i * 6))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        k = getattr(self, "k", 1.0)
        if k != 1.0:
            p.scale(k, k)
        if self.shake > 0:
            p.translate(random.uniform(-2, 2), random.uniform(-2, 2))
        if getattr(self, "collapsed", False):
            self.draw_collapsed(p)
            p.end()
            return
        if self.settings_open:
            self.draw_settings(p)
            p.end()
            return
        if self.menu:
            if self.menu == "start":
                self.draw_start(p)
            elif self.menu == "endless":
                self.draw_endless(p)
            else:
                self.draw_lineup(p)
            if self.slot_open:
                self.dim_backdrop(p)
                self.draw_slots(p)
            p.end()
            return
        ink = self.ink
        sx = self.play_w / float(WW)
        sy = VH / float(WH)

        def S(x, y):
            return QPointF(x * sx, y * sy)

        p.setPen(QPen(ink, 1.4))
        run = []
        for x in range(0, WW + 1, 2):
            if self.void[x]:
                if run:
                    p.drawPolyline(QPolygonF(run))
                    wx = run[-1].x() / sx
                    wy = run[-1].y() / sy
                    p.drawLine(S(wx, wy), S(wx + 1, WH))
                    run = []
            else:
                run.append(S(x, WH - self.h[x]))
        if run:
            p.drawPolyline(QPolygonF(run))
            for pt in (run[0], run[-1]):
                bx = min(max(pt.x() / sx, 1), WW - 1)
                p.drawLine(S(bx, pt.y() / sy), S(bx, WH))
        p.setBrush(self.card)
        for s in getattr(self, "slabs", ()):
            r = QRectF(S(s["x"], s["y"]), S(s["x"] + s["w"], s["y"] + s["h"]))
            p.drawRoundedRect(r, 2, 2)
        p.setBrush(self.card)
        for tr in self.trails:
            if tr["until"] <= self.round_no or len(tr["pts"]) < 4:
                continue
            pen = QPen(QColor(ink.red(), ink.green(), ink.blue(), 70), 1.0)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawPolyline(QPolygonF([S(x, y) for x, y in tr["pts"]]))
        p.setPen(QPen(ink, 1.4))
        for t in self.units:
            if t["hp"] <= 0 and not t["falling"]:
                continue
            self.draw_tank(p, t, sx, sy)
        p.setPen(QPen(ink, 1.2))
        for proj in self.projs:
            p.drawEllipse(S(proj[0], proj[1]), 2.2, 2.2)
        if self.boom:
            bx, by, bt = self.boom
            bt += 0.033
            if bt < 0.4:
                p.setPen(QPen(ink, 1.1))
                p.drawEllipse(S(bx, by), (8 + bt * 90) * sx, (8 + bt * 90) * sy)
                self.boom = [bx, by, bt]
            else:
                self.boom = None
        for mk in self.marks:
            c = S(mk[0], mk[1])
            p.setPen(QPen(QColor(230, 60, 70), 1.4))
            p.drawLine(QPointF(c.x() - 4, c.y() - 4), QPointF(c.x() + 4, c.y() + 4))
            p.drawLine(QPointF(c.x() - 4, c.y() + 4), QPointF(c.x() + 4, c.y() - 4))
        now = time.perf_counter()
        for f in self.floats:
            age = now - f[3]
            if age >= 1.0:
                continue
            k = age / 1.0
            alpha = int(255 * (1.0 - k * k))
            if f[2].startswith("-"):
                col = QColor(230, 60, 70, alpha)
            elif f[2].startswith("+"):
                col = QColor(214, 150, 40, alpha)
            else:
                col = QColor(255, 120, 60, alpha)
            c = S(f[0], f[1] - 20 * k)
            p.setPen(QPen(col, 1.0))
            p.setFont(self.f_mid)
            p.drawText(QRectF(c.x() - 34, c.y() - 9, 68, 16),
                       int(Qt.AlignCenter), f[2])
        if self.banner:
            age = now - self.banner[1]
            if age < 1.6:
                a = int(255 * (1.0 - age / 1.6))
                p.setFont(self.f_big)
                p.setPen(QPen(QColor(214, 150, 40, a), 1.0))
                p.drawText(QRectF(0, VH / 2 - 82, self.play_w, 36),
                           int(Qt.AlignCenter), self.banner[0])
        p.setPen(QPen(ink, 1.0))
        if self.state in ("battle_over", "match_over"):
            p.setFont(self.f_big)
            p.drawText(QRectF(0, VH / 2 - 46, self.play_w, 34),
                       int(Qt.AlignCenter), self.msg or "")
            p.setFont(self.f_mid)
            p.drawText(QRectF(0, VH / 2 - 10, self.play_w, 22), int(Qt.AlignCenter),
                       "%d : %d    第 %d 场" % (self.score[1], self.score[0],
                                               self.battle_no))
            if self.state == "match_over":
                p.setFont(self.f_small)
                p.drawText(QRectF(0, VH / 2 + 16, self.play_w, 16),
                           int(Qt.AlignCenter),
                           "右键菜单：重新开始 / 重新编队")
        self.draw_hud(p)
        if getattr(self, "shop_open", False):
            self.draw_shop(p)
        if self.stats_open:
            self.draw_stats(p)
        if self.slot_open:
            self.dim_backdrop(p)
            self.draw_slots(p)
        self.draw_focus(p)
        if self.info_open:
            self.draw_info(p)
        p.end()

    def key_name(self, k):
        if 32 < k < 127:
            return chr(k).lower()
        return {Qt.Key_Escape: "esc", Qt.Key_Tab: "tab",
                Qt.Key_Return: "enter", Qt.Key_Enter: "enter",
                Qt.Key_Space: "space", Qt.Key_Backspace: "back"}.get(k, "")

    def keyPressEvent(self, e):
        name = self.key_name(e.key())
        if self.collapsed:
            if name in (self.binds["collapse"], "enter"):
                self.collapsed = False
                self.paused = False
                self.update()
            return
        if self.settings_open:
            if self.bind_wait and name and name != "esc":
                self.binds[self.bind_wait] = name
                self.save_binds()
                self.bind_wait = None
            elif name == "esc":
                self.settings_open = False
                self.bind_wait = None
            self.update()
            return
        if self.stats_open:
            if name in ("esc", "enter", "space"):
                self.stats_open = False
                self.paused = False
                self.update()
            return
        if self.slot_open:
            if name in ("esc", "back"):
                self.close_slots()
            return
        if self.menu == "start":
            if name in ("enter", "space"):
                self.menu = "lineup"
                self.update()
            elif name == "esc":
                self.close()
            return
        if self.menu == "endless":
            if name in ("esc", "back"):
                self.menu = "start"
                self.update()
            return
        if self.menu:
            if name in ("esc", "back"):
                self.menu = "start"
                self.update()
            elif name in ("enter", "space") and "enemy" in self.lineup:
                self.menu = False
                self.paused = False
                self.start_match()
                self.update()
            return
        if name == self.binds["collapse"]:
            if getattr(self, "shop_open", False):
                self.shop_open = False
                self.ally_select = False
                self.update()
                return
            self.collapsed = True
            self.paused = True
            self.update()
            return
        if name == self.binds["info"]:
            self.info_open = not self.info_open
            self.info_out = 0.0
            return
        if name == self.binds["shop"] and self.act and self.act["is_player"]:
            self.shop_open = not self.shop_open
            self.ally_select = False
            return
        if name == "space" and self.state == "aim" and self.act and self.act["is_player"]:
            self.fire()
            return
        if name == "space" and self.state == "flying":
            self.detonate()
            return
        if name:
            self.keys[name] = True

    def keyReleaseEvent(self, e):
        k = e.key()
        if 32 < k < 127:
            self.keys[chr(k).lower()] = False

    def mouse_pos(self, e):
        """把窗口坐标换算回未缩放的绘制坐标。"""
        k = getattr(self, "k", 1.0)
        pt = e.position()
        return QPointF(pt.x() / k, pt.y() / k)

    def mousePressEvent(self, e):
        x = self.mouse_pos(e).x()
        y = self.mouse_pos(e).y()
        if e.button() == Qt.RightButton:
            self.show_menu(e.pos())
            return
        if getattr(self, "focus_rect", QRectF()).contains(self.mouse_pos(e)):
            self.activateWindow()
            self.setFocus()
            if getattr(self, "collapsed", False):
                self.collapsed = False
                self.paused = False
            self.update()
            return
        if self.slot_open:
            if e.button() == Qt.RightButton:
                self.close_slots()
                return
            for i, r in enumerate(getattr(self, "slot_rects", [])):
                if r.contains(self.mouse_pos(e)):
                    if self.slot_open == "save":
                        self.save_slot(i)
                        self.slot_open = None
                        self.slot_from = None
                    else:
                        self.load_slot(i)
                    self.update()
                    return
            return
        if self.stats_open:
            self.stats_open = False
            self.paused = False
            self.update()
            return
        if getattr(self, "collapsed", False):
            self.collapsed = False
            self.paused = False
            self.update()
            return
        if self.settings_open:
            if getattr(self, "scale_rect", QRectF()).contains(self.mouse_pos(e)):
                self.cycle_scale()
                return
            for r, act in getattr(self, "bind_rects", []):
                if r.contains(self.mouse_pos(e)):
                    self.bind_wait = act
                    self.update()
                    return
            return
        if getattr(self, "shop_open", False):
            if self.ally_select:
                for r, u in getattr(self, "ally_rects", []):
                    if r.contains(self.mouse_pos(e)):
                        u["hp"] = min(HP_MAX, u["hp"] + 20)
                        self.ally_select = False
                        self.update()
                        return
                self.ally_select = False
                self.update()
                return
            for r, act in getattr(self, "shop_rects", []):
                if r.contains(self.mouse_pos(e)):
                    cost = self.price(act)
                    if self.coins >= cost:
                        self.coins -= cost
                        play("buy")
                        if act == "heal":
                            self.player["hp"] = min(HP_MAX, self.player["hp"] + 20)
                        elif act == "fuel":
                            self.player["fuel"] += 80
                        elif act == "heavy":
                            self.player["bonus"] += 10
                        elif act == "ally":
                            self.ally_select = True
                        elif act == "double":
                            self.player["double"] = True
                        elif act == "shield":
                            self.player["shield"] = 2
                        elif act == "trail":
                            self.trail_until = self.round_no + 3
                    self.update()
                    return
            if getattr(self, "shop_close", QRectF()).contains(self.mouse_pos(e)):
                self.shop_open = False
                self.update()
            return
        if self.menu == "start":
            for r, key in getattr(self, "diff_rects", []):
                if r.contains(self.mouse_pos(e)):
                    self.diff = key
                    self.update()
                    return
            for r, act in getattr(self, "start_rects", []):
                if r.contains(self.mouse_pos(e)):
                    if act == "new":
                        self.mode = "normal"
                        self.menu = "lineup"
                    elif act == "load":
                        self.paused = True
                        self.slot_open = "load"
                        self.slot_from = "menu"
                    else:
                        self.menu = "endless"
                    self.update()
                    return
            return
        if self.menu == "endless":
            for r, n in getattr(self, "endless_rects", []):
                if r.contains(self.mouse_pos(e)):
                    self.mode = "endless"
                    self.lineup = self._endless_lineup(n)
                    self.menu = False
                    self.paused = False
                    self.start_match()
                    self.update()
                    return
            return
        if self.menu:
            for r, key in getattr(self, "weapon_rects", []):
                if r.contains(self.mouse_pos(e)):
                    self.weapon = key
                    self.update()
                    return
            for i, r in enumerate(getattr(self, "slot_rects", [])):
                if r.contains(self.mouse_pos(e)):
                    self.lineup[i] = {"empty": "ally", "ally": "enemy", "enemy": "empty"}[self.lineup[i]]
                    self.update()
                    return
            if getattr(self, "start_rect", QRectF()).contains(self.mouse_pos(e)):
                if "enemy" in self.lineup:
                    self.menu = False
                    self.paused = False
                    self.start_match()
                    self.update()
            return
        if x >= self.play_w + GAP and y >= VH - HUD_H:
            self.info_open = not self.info_open
            self.info_out = 0.0

    def mouseMoveEvent(self, e):
        if not self.info_open:
            return
        r = getattr(self, "info_rect", QRectF(0, 0, 0, 0))
        if r.contains(self.mouse_pos(e)):
            self.info_out = 0.0
        elif not self.info_out:
            self.info_out = time.perf_counter()

    def check_info(self, now):
        if self.info_open and self.info_out and now - self.info_out > 3.0:
            self.info_open = False
            self.info_out = 0.0


def notify_existing():
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect(("127.0.0.1", 57321))
        s.sendall(b"show")
        s.close()
        return True
    except Exception:
        try:
            s.close()
        except Exception:
            pass
        return False


def main():
    dbg("main start")
    if notify_existing():
        return
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.Floor)
    app = QApplication(sys.argv)
    dbg("qapp ok")
    g = Game(app)
    dbg("game init ok")
    g.show()
    dbg("show ok")
    QTimer.singleShot(120, g.begin)
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        dbg(traceback.format_exc())
        raise
