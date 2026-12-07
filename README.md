# 摸鱼小游戏 · Moyu Tank

贴在 Windows 任务栏上的回合制坦克对战小游戏。透明、无边框、置顶，只画线条——落在任务栏上方，不挡桌面，也不占任务栏位置。

用 PySide6 写成，单文件约 2000 行，无图片素材（音效是程序合成的）。

![开始界面](screenshots/01_start.png)

---

## 特性

**战斗**
- 1v1 / 2v2 / 3v3（最多 6 辆），敌我交替回合，5 场 3 胜
- 无尽模式：赢一场打下一场，记最高波次
- 血量决定力度上限：`上限 = max(30%, 当前血量)`，残血打不远
- 主控坦克阵亡后自动接管血量最高的友方，全员阵亡才判负

**难度**
- 普通：原版武器与地形，物价每场 +5%
- 困难：三种主武器、三种地形、AI 更准、物价每场 +10%、每回合燃料更少

**武器（困难）**：标准 / 跳弹（撞地反弹一次）/ 空爆（飞行中再按空格引爆）
**地形（困难）**：山脊（挡平射）/ 悬空石板（挡弹道，可打碎砸人）/ 深坑；站得高伤害 ×1.3

**经济**：连击加息（最高 ×1.5 金币）、一炮双杀 +100、商店每场通胀（×1.8 封顶）

**手感**：程序合成音效、伤害飘字、击毁慢放、弹道残影（商店可买 3 回合）

**系统**：3 个存档槽、按键自定义、统计面板、ESC 收成小框

**高分屏自适应**：界面按屏幕高度自动等比缩放——1080p 用 1.00×，2.5K（1440p）用 1.25×，
4K 用 2.00×；也可以在「按键设置」里手动切 100% / 125% / 150%。

<table>
<tr>
<td><img src="screenshots/02_lineup.png" width="380"></td>
<td><img src="screenshots/03_battle_hard.png" width="380"></td>
</tr>
<tr>
<td align="center">编队（困难可选武器）</td>
<td align="center">困难模式：武器 + 地形</td>
</tr>
</table>

![商店](screenshots/04_shop.png)
![血量决定力度上限](screenshots/05_power_cap.png)

---

## 运行

需要 Windows + Python 3.10 以上：

```bash
pip install -r requirements.txt
python game.py
```

**不想装 Python**：到 [Releases](../../releases) 下载 `moyu-tank-v1.1.0-portable.zip`（约 25 MB，自带运行时），解压后双击 `启动游戏.bat`。

---

## 操作

| 键 | 作用 |
|---|---|
| `A` / `D` | 左右移动（消耗燃料） |
| `W` / `S` | 炮管角度 |
| `Q` / `E` | 力度（不超过血量上限） |
| `空格` | 开炮；空爆武器飞行中再按一次＝空中引爆 |
| `B` | 商店（仅自己的回合） |
| `Tab` | 信息面板 |
| `Esc` | 收起成右下角小框；再按恢复 |
| `右键` | 按键设置 / 保存存档 / 统计 / 重新开始 / 重新编队 / 收起 / 退出 |

按键可在「按键设置」里改，写进 `keybinds.json`。

---

## 难度差异

| | 普通 | 困难 |
|---|---|---|
| 武器 | 全部标准弹 | 标准 / 跳弹 / 空爆（每辆坦克每场随机，玩家可在编队指定） |
| 地形 | 随机山丘 | 额外随机 2 个：山脊 / 悬空石板 / 深坑 |
| AI 瞄准误差 | ±0.045 | ±0.0225（一半） |
| 每回合燃料 | 180 | 110 |
| 物价上涨 | 每场 +5% | 每场 +10% |

---

## 文件说明

游戏会在**运行目录**生成：

- `keybinds.json` —— 按键绑定
- `save_slots.json` —— 3 个存档槽
- `sfx/` —— 首次启动时合成的 8 个音效 wav（删掉会自动重建）

这些都已在 `.gitignore` 里排除。

---

## 自检

不需要真实桌面，离屏渲染 + 逻辑断言，输出截图到 `shots/`：

```bash
python tools/selftest.py
```

覆盖：开始界面、编队、1v1/2v2/3v3、武器、地形、高地加成、石板碎裂、护盾、连击、双杀、
力度上限、接管、存档读写、统计、无尽波次等 60 多条断言。

---

## 已知限制

- 仅 Windows（用到了 `winreg`、`winsound`、`SetWindowPos`、`RegisterHotKey`）
- 单实例：占用端口 `57321`，重复启动会静默退出
- 屏幕建议 1920×1080 及以上（更高分辨率会自动放大界面）
- 中文界面

---

## 反馈与建议

玩过之后有什么想法都欢迎说，**不用写得很正式，一句话也行**：

- **发现 Bug** → [开 Issue](../../issues/new?template=bug_report.md)：
  说清楚「怎么操作的、期望什么、实际什么」，最好带上你的 Windows 版本
- **想要新玩法 / 新武器 / 新地形 / 新平衡** → [开 Issue](../../issues/new?template=feature_request.md)：
  标题写想法就行，觉得哪里不好玩也可以直说
- 想直接聊两句，也可以在我的 B 站视频下面留言

这是一个人的小项目，看到就会回，采纳的会写进更新日志。

---

## English

**Moyu Tank** is a tiny turn-based artillery game that draws itself on top of the Windows taskbar.
A transparent, borderless, always-on-top PySide6 window renders the whole battlefield with plain
lines: terrain, tanks, shells, HUD and shop. Two to six tanks take alternating shots; HP caps your
max shot power; when your tank is destroyed you take over the healthiest ally. A hard mode adds
three weapons (standard / bouncing / airburst) and three terrain features (ridge / floating slab /
pit), plus a smarter AI and shop inflation.

Run with `pip install -r requirements.txt && python game.py` (Windows + Python 3.10+), or grab the
portable zip from Releases.

Feedback, bug reports and gameplay ideas are all welcome — open an [issue](../../issues) and tell me
what you think, one sentence is enough.

The UI scales itself to the screen height (1.00× at 1080p, 1.25× at 1440p, 2.00× at 4K); you can
also pick 100% / 125% / 150% manually in the key-binding settings panel.

MIT licensed.

---

## 许可

[MIT](LICENSE)
