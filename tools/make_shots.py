# -*- coding: utf-8 -*-
"""重新生成 README 用的 5 张截图（离屏渲染 + 纯色背景，不含任何桌面内容）。"""
import io
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import game as T  # noqa: E402

app = QApplication([])
for f in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
          r"C:\Windows\Fonts\simhei.ttf"):
    QFontDatabase.addApplicationFont(f)

g = T.Game(app)
g.show()
app.processEvents()

OUT = "screenshots"


def save(name):
    """把窗口渲染到纯色画布上，四周留 10px 白边。"""
    pm = g.grab()
    img = QImage(pm.width() + 20, pm.height() + 20, QImage.Format_RGB32)
    img.fill(QColor(242, 242, 242))
    p = QPainter(img)
    p.drawPixmap(10, 10, pm)
    p.end()
    img.save(os.path.join(OUT, name))
    print(name, img.width(), "x", img.height())


# 1) 开始界面
g.menu = "start"
g.diff = "normal"
app.processEvents()
save("01_start.png")

# 2) 编队（困难，武器行）
g.diff = "hard"
g.menu = "lineup"
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
g.weapon = "random"
app.processEvents()
save("02_lineup.png")

# 3) 困难 3v3 战斗，炮弹在飞
g.diff = "hard"
g.weapon = "bounce"
g.mode = "normal"
g.lineup = ["enemy", "ally", "enemy", "empty", "empty"]
g.menu = False
g.start_match()
g.act = g.player
g.state = "aim"
g.player["angle"] = 52.0
g.player["power"] = 0.72
g.player["hp"] = 84
app.processEvents()
g.fire()
for _ in range(400):
    g.step_proj(0.016)
    if g.boom:
        break
    if not g.projs:
        break
save("03_battle_hard.png")

# 4) 商店（第 4 场，有通胀）
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.start_match()
g.act = g.player
g.state = "aim"
g.battle_no = 4
g.coins = 500
g.shop_open = True
g.ally_select = False
app.processEvents()
save("04_shop.png")
g.shop_open = False

# 5) 血量决定力度上限
g.lineup = ["enemy", "empty", "empty", "empty", "empty"]
g.start_match()
g.act = g.player
g.state = "aim"
g.player["hp"] = 60
g.player["power"] = 0.6
app.processEvents()
save("05_power_cap.png")

os.remove("_tmp.png")
print("done")
