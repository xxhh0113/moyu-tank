# -*- coding: utf-8 -*-
"""离屏渲染 + 逻辑自检（不需要真实桌面）。

用法：在仓库根目录执行  python tools/selftest.py
"""
import json
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFontDatabase, QImage, QMouseEvent,  # noqa: E402
                           QPainter, QPixmap)
from PySide6.QtWidgets import QApplication  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import game as T  # noqa: E402

app = QApplication([])
for f in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
          r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc"):
    try:
        QFontDatabase.addApplicationFont(f)
    except Exception:
        pass
print("font families:", QFontDatabase.families()[:6])
g = T.Game(app)
g.show()
app.processEvents()

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ("  " + extra if extra else ""))
    if not cond:
        fails.append(name)


def grab(name):
    pm = g.grab()
    img = pm.toImage().convertToFormat(QImage.Format_RGBA8888)
    img.save("shots/%s.png" % name)
    print("shot", name, img.width(), img.height())


def click(x, y):
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(x, y), QPointF(x, y),
                     Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    g.mousePressEvent(ev)


def paint_rects(fn):
    pm = QPixmap(max(1, g.width()), max(1, g.height()))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    fn(p)
    p.end()


os.makedirs("shots", exist_ok=True)

# ---- 1. start screen ------------------------------------------------------
g.menu = "start"
app.processEvents()
grab("r_start")
check("start rects", len(getattr(g, "start_rects", [])) == 3)

# ---- 2. lineup ------------------------------------------------------------
g.menu = "lineup"
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
app.processEvents()
grab("r_lineup")
check("lineup 5 cards", len(g.slot_rects) == 5)
check("start button", g.start_rect.width() > 0)

# ---- 2b. endless menu -----------------------------------------------------
g.menu = "endless"
app.processEvents()
grab("r_endless")
check("endless 3 modes", len(g.endless_rects) == 3, str(len(g.endless_rects)))
check("endless lineup 1v1", T.Game._endless_lineup(1) == ["enemy", "empty", "empty", "empty", "empty"])
check("endless lineup 2v2", T.Game._endless_lineup(2) == ["ally", "enemy", "enemy", "empty", "empty"],
      str(T.Game._endless_lineup(2)))
check("endless lineup 3v3", T.Game._endless_lineup(3) == ["ally", "ally", "enemy", "enemy", "enemy"],
      str(T.Game._endless_lineup(3)))
er = g.endless_rects[2][0]
click(er.center().x(), er.center().y())
app.processEvents()
check("endless 3v3 started", g.mode == "endless" and g.menu is False and len(g.units) == 6,
      "mode=%s units=%d" % (g.mode, len(g.units)))
grab("r_endless_3v3")
g.battle_end(1)
g.timer = 0.0
g.step(0.1)
check("endless next battle", g.mode == "endless" and g.battle_no == 2 and len(g.units) == 6,
      "battle=%d" % g.battle_no)
g.battle_end(0)
g.timer = 0.0
g.step(0.1)
check("endless game over", g.state == "match_over", g.state)
g.state = "aim"
g.menu = "lineup"
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.mode = "normal"

# ---- 3. battles 1v1 / 2v2 / 3v3 ------------------------------------------
for tag, lineup, units, pw in (
        ("1v1", ["enemy", "empty", "empty", "empty", "empty"], 2, 600),
        ("2v2", ["enemy", "ally", "enemy", "empty", "empty"], 4, 1140),
        ("3v3", ["ally", "ally", "enemy", "enemy", "enemy"], 6, 1680)):
    g.menu = False
    g.mode = "normal"
    g.lineup = list(lineup)
    g.paused = False
    g.start_match()
    app.processEvents()
    check("units %s" % tag, len(g.units) == units, str(len(g.units)))
    check("width %s" % tag, g.width() == pw + T.GAP + T.HUD_W, str(g.width()))
    grab("r_battle_" + tag)

# play one shot to exercise projectile -> crater -> settle
g.act = g.player
g.state = "aim"
g.player["power"] = 0.6
g.player["angle"] = 45.0
g.fire()
check("single shot", len(g.projs) == 1)
paint_rects(lambda p: g.draw_hud(p))
grab("r_fire")

# ---- 4. burst of 5 shells -------------------------------------------------
g.state = "aim"
g.player["double"] = True
g.fire()
check("double = 5 shells", len(g.projs) == 5, str(len(g.projs)))
grab("r_burst")
g.projs = []
g.state = "aim"

# ---- 5. shop --------------------------------------------------------------
g.mode = "normal"
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
g.start_match()
g.act = g.player
g.state = "aim"
g.coins = 500
g.shop_open = True
g.ally_select = False
app.processEvents()
grab("r_shop")
check("shop 7 items", len(g.shop_rects) == 7, str(len(g.shop_rects)))

# buy double
double_rect = [r for r, a in g.shop_rects if a == "double"][0]
click(double_rect.center().x(), double_rect.center().y())
check("bought double", g.player.get("double") is True and g.coins == 440,
      "coins=%d" % g.coins)

shield_rect = [r for r, a in g.shop_rects if a == "shield"][0]
click(shield_rect.center().x(), shield_rect.center().y())
check("bought shield", g.player.get("shield") == 2 and g.coins == 390,
      "coins=%d" % g.coins)

# buy heal for ally and pick the ally
ally = [u for u in g.units if u["team"] == 0 and not u["is_player"]][0]
ally["hp"] = 40
ally_item = [r for r, a in g.shop_rects if a == "ally"][0]
click(ally_item.center().x(), ally_item.center().y())
check("ally picker", g.ally_select is True and g.coins == 350, "coins=%d" % g.coins)
paint_rects(lambda p: g.draw_shop(p))
grab("r_shop_ally")
ar = g.ally_rects[0][0]
click(ar.center().x(), ar.center().y())
check("ally healed", ally["hp"] == 60 and g.coins == 350,
      "hp=%d coins=%d" % (ally["hp"], g.coins))
g.shop_open = False

# ---- 5b. 弹道残影（3 回合） ---------------------------------------------
trail_item = [r for r, a in g.shop_rects if a == "trail"][0]
g.shop_open = True
g.ally_select = False
click(trail_item.center().x(), trail_item.center().y())
check("bought trail", g.trail_until == g.round_no + 3 and g.coins == 290,
      "until=%d coins=%d" % (g.trail_until, g.coins))
g.shop_open = False
g._shotpath = [(200 + i * 6, 300 - i * 4) for i in range(12)]
g.resolve()
check("trail recorded", len(g.trails) == 1, str(len(g.trails)))
grab("r_trail")

# ---- 5c. 飘字 / 慢放 -----------------------------------------------------
g.start_match()
g.act = g.player
g.state = "aim"
g.trail_until = 0
enemy = [u for u in g.units if u["team"] == 1][0]
enemy["hp"] = 5
g.explode(enemy["x"], g.gy(enemy["x"]) - 14, False)
check("kill float", any(f[2] == "击杀" for f in g.floats), str(g.floats)[:60])
check("slowmo on kill", g.slowmo > 0)
grab("r_float")

# ---- 6. shield soaks damage ----------------------------------------------
g.start_match()
g.act = g.player
g.state = "aim"
g.player["shield"] = 2
hp0 = g.player["hp"]
g.explode(g.player["x"], g.gy(g.player["x"]) - 14, False)
check("shield 2 blocks direct", g.player["hp"] == hp0 and g.player["shield"] == 0,
      "hp=%d shield=%d" % (g.player["hp"], g.player["shield"]))

g.player["shield"] = 2
g.explode(g.player["x"] + 30, g.gy(g.player["x"] + 30) - 14, False)
check("shield 2 eats near hit", g.player["shield"] == 1,
      "shield=%d" % g.player["shield"])

# ---- 7. stats -------------------------------------------------------------
before = dict(g.stats)
g.start_match()
g.act = g.player
g.state = "aim"
g.player["power"] = 0.5
g.fire()
check("stats shots", g.stats["shots"] == before["shots"] + 1)

# ---- 8. slots -------------------------------------------------------------
g.mode = "endless"
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.coins = 77
g.save_slot(2)
data = json.load(open("save_slots.json", encoding="utf-8"))
check("slot written", data[2] and data[2]["coins"] == 77 and data[2]["mode"] == "endless",
      str(data[2]))
g.slot_open = "save"
paint_rects(lambda p: g.draw_slots(p))
grab("r_slots")
check("slot rects", len(g.slot_rects) == 3)

g.coins = 0
g.mode = "normal"
g.load_slot(2)
check("slot loaded", g.coins == 77 and g.mode == "endless" and g.menu is False)
g.slot_open = None

# 从开始界面进"载入存档"，ESC 要能退回开始界面
g.menu = "start"
g.menu = "start"
app.processEvents()
g.grab()
load_rect = [r for r, a in g.start_rects if a == "load"][0]
click(load_rect.center().x(), load_rect.center().y())
check("slots opened from menu",
      g.slot_open == "load" and g.slot_from == "menu" and g.menu == "start",
      "slot=%s from=%s menu=%s" % (g.slot_open, g.slot_from, g.menu))
paint_rects(lambda p: g.draw_slots(p))
grab("r_slots_menu")
g.close_slots()
check("esc back to start menu", g.slot_open is None and g.menu == "start",
      "slot=%s menu=%s" % (g.slot_open, g.menu))

# 从游戏里打开存档，关闭后不回菜单
g.menu = False
g.open_save()
check("slots opened from game", g.slot_from == "game")
g.close_slots()
check("game stays in game", g.menu is False and g.slot_open is None,
      "menu=%s" % g.menu)

# ---- 9. stats screen / settings / collapsed / info ------------------------
g.stats_open = True
app.processEvents()
grab("r_stats")
# 正常模式 + 困难 + 第 2 场，检查面板上的上下文行
g.mode = "normal"
g.diff = "hard"
g.battle_no = 2
g.round_no = 3
g.coins = 45
g.stats["shots"] = 17
g.stats["hits"] = 9
g.stats["kills"] = 4
g.stats["wins"] = 1
app.processEvents()
grab("r_stats_normal")
g.stats_open = False

g.settings_open = True
g.bind_wait = "shop"
app.processEvents()
grab("r_settings")
check("bind rows", len(g.bind_rects) == 9)
g.settings_open = False

g.info_open = True
app.processEvents()
grab("r_info")
check("info rect", g.info_rect.width() > 0)
g.info_open = False

g.collapsed = True
app.processEvents()
grab("r_collapsed")
g.collapsed = False

# ---- 10. 难度 / 物价 ------------------------------------------------------
g.diff = "normal"
g.battle_no = 1
check("price b1", g.price("heal") == 40, str(g.price("heal")))
g.battle_no = 3
check("price normal b3", g.price("heal") == 44, str(g.price("heal")))
g.diff = "hard"
check("price hard b3", g.price("heal") == 48, str(g.price("heal")))
g.battle_no = 60
check("price cap 1.8", g.price("heal") == 72, str(g.price("heal")))
check("diff name", g.diff_name() == "困难")

# 困难模式第 4 场的商店（物价 +33%）
g.mode = "normal"
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
g.start_match()
g.battle_no = 4
g.coins = 500
g.act = g.player
g.state = "aim"
g.shop_open = True
g.ally_select = False
app.processEvents()
grab("r_shop_hard")
g.shop_open = False

# 难度写进存档并读回
g.diff = "hard"
g.mode = "normal"
g.battle_no = 1
g.coins = 12
g.save_slot(0)
saved = json.load(open("save_slots.json", encoding="utf-8"))
check("slot diff", saved[0]["diff"] == "hard", str(saved[0].get("diff")))
g.diff = "normal"
g.load_slot(0)
check("load diff", g.diff == "hard")

# ---- 11. 连击 / 双杀 ------------------------------------------------------
g.diff = "normal"
g.mode = "normal"
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
g.start_match()
g.act = g.player
g.state = "aim"
g._turn_dmg = 0
foes = [u for u in g.units if u["team"] == 1]
foes[0]["hp"] = 100
g.explode(foes[0]["x"], g.gy(foes[0]["x"]) - 14, False)
check("combo +1", g.combo == 1, "combo=%d" % g.combo)
check("turn dmg", g._turn_dmg == 20, "dmg=%d" % g._turn_dmg)

g.combo = 5
c0 = g.coins
foes[1]["hp"] = 100
g.explode(foes[1]["x"], g.gy(foes[1]["x"]) - 14, False)
check("combo mult 1.5", g.coins - c0 == 30, "gain=%d" % (g.coins - c0))

# 空一回合清空连击
g.combo = 4
g._turn_dmg = 0
g.act = g.player
g.resolve()
check("combo reset on miss", g.combo == 0, "combo=%d" % g.combo)

# 双杀：一次开火内击毁两个
g.start_match()
g.act = g.player
g.state = "aim"
g._shot_kills = 0
g._dk_done = False
g.banner = None
g.coins = 0
foes = [u for u in g.units if u["team"] == 1]
for f in foes:
    f["hp"] = 5
g.explode(foes[0]["x"], g.gy(foes[0]["x"]) - 14, False)
g.explode(foes[1]["x"], g.gy(foes[1]["x"]) - 14, False)
check("double kill banner", g.banner is not None and "双杀" in g.banner[0],
      str(g.banner))
check("double kill bonus", g.coins >= 100, "coins=%d" % g.coins)
grab("r_banner")

# ---- 12. 无尽按难度记波次 ------------------------------------------------
g.ensure_stats()
g.diff = "hard"
g.mode = "endless"
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.start_match()
g.battle_no = 4
g.battle_end(1)
g.timer = 0.0
g.step(0.1)
check("endless best hard", g.stats["endless"]["hard"] >= 5,
      str(g.stats["endless"]))
check("endless normal untouched", g.stats["endless"]["normal"] >= 0)

# ---- 13. 困难：地形 / 武器 ------------------------------------------------
g.diff = "hard"
g.slabs = []
g._add_feature("slab", T.WW // 2)
s = g.slabs[0]
check("slab added", len(g.slabs) == 1)
check("slab_at hit", g.slab_at(s["x"] + s["w"] / 2, s["y"] + 4) is not None)
check("slab_at miss", g.slab_at(s["x"] - 60, s["y"]) is None)

g.h = [100.0] * (T.WW + 1)
g._add_feature("ridge", T.WW // 2)
check("ridge raises", g.h[T.WW // 2] > 130, "%.1f" % g.h[T.WW // 2])
g.h = [100.0] * (T.WW + 1)
g._add_feature("pit", T.WW // 2)
check("pit lowers", g.h[T.WW // 2] < 75, "%.1f" % g.h[T.WW // 2])

# 武器分配
g.menu = False
g.mode = "normal"
g.weapon = "air"
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
g.start_match()
check("player weapon air", g.player["weapon"] == "air")
check("all weapons valid",
      all(u["weapon"] in ("std", "bounce", "air") for u in g.units),
      str([u["weapon"] for u in g.units]))
seen = set()
for _ in range(30):
    g.start_match()
    seen |= {u["weapon"] for u in g.units if not u["is_player"]}
check("ai rolls specials", "bounce" in seen and "air" in seen, str(seen))
g.start_match()
g.info_open = True
app.processEvents()
grab("r_info_hard")
g.info_open = False
grab("r_battle_hard")

# 普通模式固定标准弹
g.diff = "normal"
g.start_match()
check("normal weapon std", g.player["weapon"] == "std")
check("normal no slabs", len(getattr(g, "slabs", [])) == 0, str(g.slabs))

# 跳弹：撞地反弹一次
g.diff = "hard"
g.weapon = "bounce"
g.start_match()
g.units = []
g.projs = [[100.0, g.gy(100) - 2, 120.0, 320.0, 1]]
g.state = "flying"
g.step_proj(0.016)
check("bounce survives", len(g.projs) == 1, str(g.projs))
if g.projs:
    check("bounce flips up", g.projs[0][3] < 0 and g.projs[0][4] == 0,
          str(g.projs[0]))

# 空爆：飞行中手动引爆
g.diff = "hard"
g.weapon = "air"
g.start_match()
g.act = g.player
g.state = "aim"
g.player["power"] = 0.6
g.fire()
g.projs[0][1] -= 50
g.detonate()
check("air detonated", g.state == "settle" and not g.projs, g.state)

# AI 用新武器
g.diff = "hard"
g.weapon = "std"
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.start_match()
foe = [u for u in g.units if u["team"] == 1][0]
foe["weapon"] = "air"
g.act = foe
foe["angle"] = 135.0
foe["power"] = 0.6
g._ai_target_x = g.player["x"]
g.fire()
check("ai fuse armed", g._fuse is not None)
for _ in range(400):
    if not g.projs:
        break
    g.step_proj(0.016)
check("ai airburst fired", not g.projs and g.state == "settle", g.state)

foe["weapon"] = "bounce"
g.projs = []
g.act = foe
g.ai_aim()
check("bounce ai aims", g.state == "ai_aim" and 0.0 < foe["power"] <= 1.0,
      "p=%.2f" % foe["power"])

# 燃料：困难更短
g.diff = "hard"
check("fuel hard 110", g.fuel_max() == 110.0, str(g.fuel_max()))
g.diff = "normal"
check("fuel normal 180", g.fuel_max() == 180.0, str(g.fuel_max()))

# 随机武器
g.diff = "hard"
g.weapon = "random"
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.start_match()
check("random weapon picked", g.player["weapon"] in ("std", "bounce", "air"),
      g.player["weapon"])

# 高地加成：站得高 45+ 打低处 ×1.2
g.weapon = "std"
g.start_match()
g.act = g.player
g.state = "aim"
p = g.player
foe = [u for u in g.units if u["team"] == 1][0]
for xx in range(max(0, int(p["x"]) - 25), min(T.WW, int(p["x"]) + 25)):
    g.h[xx] = 160.0
for xx in range(max(0, int(foe["x"]) - 25), min(T.WW, int(foe["x"]) + 25)):
    g.h[xx] = 40.0
hp0 = foe["hp"]
g.explode(foe["x"], g.gy(foe["x"]) - 14, False)
check("high ground x1.3", hp0 - foe["hp"] == 26, "dmg=%d" % (hp0 - foe["hp"]))

# 石板 3 下打碎 + 砸伤
g.weapon = "std"
g.start_match()
g.act = g.player
g.state = "aim"
g.units = [g.player] + [u for u in g.units if u["team"] == 1]
foe = [u for u in g.units if u["team"] == 1][0]
foe["x"] = 450.0
g.slabs = [{"x": 400.0, "y": 200.0, "w": 100.0, "h": 9.0, "hp": 3}]
for i in range(3):
    g.projs = [[450.0, 198.0, 0.0, 200.0, 0]]
    g.state = "flying"
    g.step_proj(0.016)
check("slab destroyed", len(g.slabs) == 0, str(g.slabs))
check("collapse damaged", foe["hp"] <= 85, "hp=%d" % foe["hp"])

# 编队里的武器行
g.diff = "hard"
g.menu = "lineup"
app.processEvents()
grab("r_lineup_weapons")
check("weapon row 4", len(g.weapon_rects) == 4, str(len(g.weapon_rects)))
g.diff = "normal"
g.menu = "lineup"
app.processEvents()
g.grab()
check("normal has no weapon row", len(g.weapon_rects) == 0)

# 存档带武器
g.diff = "hard"
g.weapon = "bounce"
g.save_slot(1)
saved = json.load(open("save_slots.json", encoding="utf-8"))
check("slot weapon", saved[1]["weapon"] == "bounce", str(saved[1].get("weapon")))

# ---- 13b. 力度上限跟血量绑定 ---------------------------------------------
g.diff = "normal"
g.mode = "normal"
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.start_match()
g.player["hp"] = 100
check("cap 100hp", abs(g.power_cap(g.player) - 1.0) < 1e-6,
      str(g.power_cap(g.player)))
g.player["hp"] = 60
check("cap 60hp", abs(g.power_cap(g.player) - 0.6) < 1e-6,
      str(g.power_cap(g.player)))
g.player["hp"] = 20
check("cap 20hp floor 30", abs(g.power_cap(g.player) - 0.30) < 1e-6,
      str(g.power_cap(g.player)))

# 开火时被截断：50 血最高 50%，初速 = 150 + 930 * 0.5
g.menu = False
g.act = g.player
g.state = "aim"
g.player["hp"] = 50
g.player["power"] = 1.0
g.fire()
v = math.hypot(g.projs[0][2], g.projs[0][3])
check("fire clamped to cap", abs(v - 615.0) < 1.0, "v=%.1f" % v)
g.projs = []
g.state = "aim"
g.player["hp"] = 60
g.player["power"] = 0.6
app.processEvents()
grab("r_power_cap")

# ---- 13c. 主控坦克阵亡后接管友军 ------------------------------------------
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
g.menu = False
g.start_match()
p0 = g.player
ally = [u for u in g.units if u["team"] == 0 and not u["is_player"]][0]
p0["hp"] = 0
g.check_end()
check("control transferred", g.player is ally and ally["is_player"]
      and not p0["is_player"], "player=%s" % g.player["label"])
check("battle not over yet", g.state != "battle_over", g.state)
grab("r_takeover")

ally["hp"] = 0
g.check_end()
check("lose when all allies dead", g.state == "battle_over", g.state)
check("loss counted", g.score[0] >= 1, str(g.score))

# ---- 14. keybinds ---------------------------------------------------------
g.binds["shop"] = "x"
g.save_binds()
kb = json.load(open("keybinds.json", encoding="utf-8"))
check("keybinds written", kb.get("shop") == "x")
g.binds["shop"] = "b"
g.save_binds()

print("\n%d failure(s)" % len(fails))
for f in fails:
    print(" -", f)
sys.exit(1 if fails else 0)
