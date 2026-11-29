# -*- coding: utf-8 -*-
"""
Performance Center — 性能控制中心（丝滑版 v2）
--------------------------------------------
• 深色霓虹 Dashboard：渐变温度环 + 圆角卡片 + 平滑动画
• 实时读取 Core Temp 传感器（Win32 窗口枚举，零依赖）
• 一键切换 性能 / 平衡 / 清凉 / 省电

风格参考：LibreHardwareMonitor（深色）、Glances（环形指标）、
         Armoury Crate / Legion Toolkit（分区卡片布局）

依赖：仅 Python 标准库
"""

import ctypes
import datetime
import os
import re
import subprocess
import sys
import traceback
import winreg
from ctypes import wintypes

import tkinter as tk
import tkinter.font as tkfont

# ---------------------------------------------------------------- 崩溃日志

LOG_PATH = os.path.join(
    os.path.dirname(sys.executable if getattr(sys, "frozen", False)
                   else os.path.abspath(__file__)),
    "pc_error.log")


def log_exc(exc_type, exc, tb):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] "
                    f"frozen={getattr(sys, 'frozen', False)}\n")
            traceback.print_exception(exc_type, exc, tb, file=f)
    except Exception:
        pass


sys.excepthook = log_exc

user32 = ctypes.windll.user32
EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
CREATE_NO_WINDOW = 0x08000000

# ---------------------------------------------------------------- 配色

BG      = "#070a0f"
BG_TOP  = "#0d131c"
CARD    = "#111823"
CARD_HI = "#182131"
FG      = "#e8eef5"
FG_DIM  = "#7c8b9e"
FG_FAINT = "#38465a"
LINE    = "#18212e"

CYAN    = "#00d4ff"
GREEN   = "#00e676"
YELLOW  = "#ffd600"
ORANGE  = "#ff9100"
RED     = "#ff5252"
PURPLE  = "#b388ff"

FONT = "Microsoft YaHei UI"

# 温度渐变色带：低 → 高
STOPS = [
    (0.00, (0, 212, 255)),
    (0.55, (0, 230, 118)),
    (0.72, (255, 214, 0)),
    (0.84, (255, 145, 0)),
    (0.93, (255, 82, 82)),
    (1.00, (255, 34, 84)),
]


def lerp_color(frac):
    """按 0~1 的温度比例取渐变色。"""
    frac = max(0.0, min(1.0, frac))
    for i in range(len(STOPS) - 1):
        a, ca = STOPS[i]
        b, cb = STOPS[i + 1]
        if a <= frac <= b:
            t = (frac - a) / (b - a) if b > a else 0.0
            r = int(ca[0] + (cb[0] - ca[0]) * t)
            g = int(ca[1] + (cb[1] - ca[1]) * t)
            bl = int(ca[2] + (cb[2] - ca[2]) * t)
            return "#%02x%02x%02x" % (r, g, bl)
    return RED


def mix(c1, c2, t):
    """两个颜色按比例混合。"""
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    return "#%02x%02x%02x" % (
        int(r1 + (r2 - r1) * t),
        int(g1 + (g2 - g1) * t),
        int(b1 + (b2 - b1) * t),
    )


def round_rect(cv, x1, y1, x2, y2, r, **kw):
    """在 Canvas 上画圆角矩形。"""
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1,
        x2, y1 + r, x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2, x1, y2,
        x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return cv.create_polygon(pts, smooth=True, **kw)

# ---------------------------------------------------------------- 传感器


def _window_texts(hwnd):
    out = []

    def cb(h, _l):
        n = user32.GetWindowTextLengthW(h)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, buf, n + 1)
            out.append(buf.value)
        return True

    user32.EnumChildWindows(hwnd, EnumProc(cb), 0)
    return out


def find_core_temp():
    found = []

    def cb(h, _l):
        n = user32.GetWindowTextLengthW(h)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, buf, n + 1)
            if buf.value.startswith("Core Temp"):
                found.append(h)
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return found[0] if found else None


def _num(text):
    m = re.search(r"(\d+(?:\.\d+)?)", text or "")
    return float(m.group(1)) if m else 0.0


def read_sensors():
    hwnd = find_core_temp()
    data = {
        "ok": False, "cpu": "", "freq": "", "power": 0.0,
        "tjmax": 100, "cores": [], "pkg": None, "tick": 0.0,
    }
    if not hwnd:
        return data

    texts = _window_texts(hwnd)
    data["ok"] = True

    for i, raw in enumerate(texts):
        t = raw.strip()
        if not data["cpu"] and (t.startswith("Intel") or t.startswith("AMD")
                                or "Ryzen" in t):
            # Core Temp 会把 10 代 Comet Lake-U（如 i5-10210U）误标为 Whiskey Lake-U，
            # 这里按型号纠正：Whiskey Lake-U 是 8 代（8265U 等），Comet Lake-U 才是 10 代
            cpu = t
            if re.search(r"i[3579][\s-]*10\d{3}", cpu):
                cpu = cpu.replace("Whiskey Lake-U", "Comet Lake-U")
                cpu = cpu.replace("Whiskey Lake", "Comet Lake")
            data["cpu"] = cpu
        elif t == "主频:" and i + 1 < len(texts):
            data["freq"] = texts[i + 1].strip()
        elif t == "耐热:" and i + 1 < len(texts):
            v = _num(texts[i + 1])
            if v:
                data["tjmax"] = int(v)
        elif t == "功率:" and i + 5 < len(texts):
            data["power"] = _num(texts[i + 1])
        elif re.match(r"核心 #\d+:", t):
            idx = int(re.search(r"\d+", t).group())
            v = texts[i + 1:i + 6]
            if len(v) == 5:
                data["cores"].append({
                    "idx": idx,
                    "cur": int(_num(v[0])),
                    "hi": int(_num(v[2])),
                    "load": int(_num(v[4])),
                })
        elif t.startswith("Cpu #0:"):
            v = texts[i + 1:i + 6]
            if len(v) == 5:
                data["pkg"] = {
                    "cur": int(_num(v[0])),
                    "hi": int(_num(v[2])),
                    "load": int(_num(v[4])),
                }

    data["cores"].sort(key=lambda c: c["idx"])
    return data

# ---------------------------------------------------------------- 电源模式

SUB_PROC = "54533251-82be-4824-96c1-47b60b740d00"
MAX_STATE = "bc5038f7-23e0-4960-96da-33abaf5935ec"

MODES = [
    ("perf", "性能", "满血睿频", ORANGE, "SCHEME_MIN", 100),
    ("bal",  "平衡", "默认策略", CYAN,   "SCHEME_BALANCED", 100),
    ("cool", "清凉", "关闭睿频", GREEN,  "SCHEME_BALANCED", 99),
    ("eco",  "省电", "压到 80%", PURPLE, "SCHEME_MAX", 80),
]


def _run(args):
    return subprocess.run(args, creationflags=CREATE_NO_WINDOW, capture_output=True)


def active_scheme_guid():
    try:
        out = _run(["powercfg", "/getactivescheme"]).stdout.decode("gbk", "ignore")
        m = re.search(r"([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})", out)
        return m.group(1).lower() if m else None
    except Exception:
        return None


def read_current_state():
    guid = active_scheme_guid()
    pct = 100
    if guid:
        path = (r"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes"
                rf"\{guid}\{SUB_PROC}\{MAX_STATE}")
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
                pct = int(winreg.QueryValueEx(k, "ACSettingIndex")[0])
        except OSError:
            pct = 100
    alias = None
    if guid == "381b4222-f694-41f0-9685-ff5bb260df2e":
        alias = "SCHEME_BALANCED"
    elif guid == "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c":
        alias = "SCHEME_MIN"
    elif guid == "a1841308-3541-4fab-bc81-f71556f20b4a":
        alias = "SCHEME_MAX"
    return pct, alias


def apply_mode(key):
    for m in MODES:
        if m[0] == key:
            _, _, _, _, scheme, pct = m
            _run(["powercfg", "/setactive", scheme])
            _run(["powercfg", "/setacvalueindex", "SCHEME_CURRENT",
                  "SUB_PROCESSOR", "PROCTHROTTLEMAX", str(pct)])
            _run(["powercfg", "/setactive", "SCHEME_CURRENT"])
            return True
    return False

# ---------------------------------------------------------------- 界面


class App:
    W, H = 580, 752
    SEG = 72            # 圆环分段数
    RING_R = 86
    RING_W = 12

    def __init__(self):
        self.root = tk.Tk()
        self.root.report_callback_exception = lambda et, e, tb: log_exc(et, e, tb)
        self.root.title("Performance Center")
        self.root.geometry(f"{self.W}x{self.H}+100+60")
        self.root.configure(bg=BG)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", False)

        self._drag = None
        self.mode_key = "bal"
        self.data = {"ok": False, "cores": [], "pkg": None, "tjmax": 100}

        # 动画状态（真实值 → 显示值的插值）
        self.anim_pkg = 0.0
        self.anim_cores = [0.0] * 8
        self.anim_ratio = 0.0
        self.spin = 0.0          # 圆环呼吸偏移
        self.fade = 0.0          # 进场淡入

        self.cv = tk.Canvas(self.root, width=self.W, height=self.H,
                            bg=BG, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)

        self.cv.bind("<Button-1>", self._on_press)
        self.cv.bind("<B1-Motion>", self._on_drag)
        self.root.bind("<Escape>", lambda e: self.root.destroy())

        self._build()
        self._detect_mode()
        self._poll()
        self._animate()

    # ---------------------------------------------------------- 绘制

    def _build(self):
        c = self.cv

        # 顶部渐变背景（模拟柔光）
        for i in range(140):
            t = i / 140
            col = mix(BG_TOP, BG, t)
            c.create_line(0, i, self.W, i, fill=col)

        # 标题栏
        c.create_text(28, 30, text="⚡", font=(FONT, 18), fill=CYAN, anchor="w")
        f_title = tkfont.Font(family=FONT, size=13, weight="bold")
        c.create_text(58, 30, text="PERFORMANCE", font=f_title,
                      fill=FG, anchor="w")
        c.create_text(58 + f_title.measure("PERFORMANCE") + 4, 30,
                      text="CENTER", font=f_title, fill=CYAN, anchor="w")
        c.create_text(self.W - 56, 30, text="✕", font=(FONT, 12, "bold"),
                      fill=FG_FAINT, anchor="center", tags=("close",))
        c.tag_bind("close", "<Enter>", lambda e: c.itemconfigure(
            "close", fill=RED))
        c.tag_bind("close", "<Leave>", lambda e: c.itemconfigure(
            "close", fill=FG_FAINT))
        c.tag_bind("close", "<Button-1>", lambda e: self.root.destroy())
        c.create_line(0, 58, self.W, 58, fill=LINE)

        # CPU 型号
        self.t_cpu = c.create_text(30, 84, text="正在连接 Core Temp ...",
                                   font=(FONT, 11), fill=FG_DIM, anchor="w")
        self.t_sub = c.create_text(30, 104, text="", font=(FONT, 8),
                                   fill=FG_FAINT, anchor="w")

        # ---- 圆环 ----
        cx, cy, r, w = self.W // 2, 252, self.RING_R, self.RING_W
        # 底环
        c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=-359.9,
                     style="arc", width=w, outline="#0f1824")
        # 发光底（更宽的暗色）
        c.create_arc(cx - r - 6, cy - r - 6, cx + r + 6, cy + r + 6,
                     start=90, extent=-359.9, style="arc", width=2,
                     outline="#101a26")

        self.ring = []
        for i in range(self.SEG):
            start = 90 - i * (360 / self.SEG)
            arc = c.create_arc(cx - r, cy - r, cx + r, cy + r,
                               start=start, extent=-(360 / self.SEG) + 1.2,
                               style="arc", width=w, outline="#0f1824")
            self.ring.append(arc)

        self.t_temp = c.create_text(cx, cy - 14, text="--",
                                    font=(FONT, 44, "bold"), fill=FG)
        self.t_unit = c.create_text(cx, cy + 24, text="°C",
                                    font=(FONT, 12), fill=FG_DIM)
        self.t_cap = c.create_text(cx, cy + 58, text="封装温度",
                                   font=(FONT, 9), fill=FG_DIM)
        self.t_peak = c.create_text(cx, cy + 108, text="",
                                    font=(FONT, 8), fill=FG_FAINT)

        # ---- 核心卡片 ----
        top = 384
        self.cores = []
        for i in range(4):
            y = top + i * 48
            card = round_rect(c, 30, y, self.W - 30, y + 38, 10,
                              fill=CARD, outline="")
            c.create_text(50, y + 20, text=f"C{i}", font=(FONT, 9, "bold"),
                          fill=CYAN, anchor="w")
            # 轨道
            c.create_line(80, y + 28, self.W - 118, y + 28,
                          fill="#0b1119", width=6, capstyle="round")
            bar = c.create_line(80, y + 28, 80, y + 28, fill=GREEN, width=6,
                                capstyle="round")
            temp = c.create_text(self.W - 96, y + 18, text="--",
                                 font=(FONT, 15, "bold"), fill=FG, anchor="e")
            c.create_text(self.W - 80, y + 18, text="°", font=(FONT, 8),
                          fill=FG_FAINT, anchor="w")
            load = c.create_text(self.W - 46, y + 20, text="--",
                                 font=(FONT, 9), fill=FG_DIM, anchor="e")
            self.cores.append({"card": card, "bar": bar, "temp": temp,
                               "load": load, "y": y})

        # ---- 底部三格 ----
        base = 592
        for i, (label, unit) in enumerate((("频率", "MHz"), ("功耗", "W"), ("峰值", "°C"))):
            x = 30 + i * 176
            round_rect(c, x, base, x + 164, base + 58, 12,
                       fill=CARD, outline="")
            c.create_text(x + 82, base + 20, text=label, font=(FONT, 8),
                          fill=FG_DIM)
        self.t_freq = c.create_text(112, base + 40, text="--",
                                    font=(FONT, 13, "bold"), fill=CYAN)
        self.t_power = c.create_text(288, base + 40, text="--",
                                     font=(FONT, 13, "bold"), fill=YELLOW)
        self.t_peak2 = c.create_text(464, base + 40, text="--",
                                     font=(FONT, 13, "bold"), fill=ORANGE)

        # ---- 模式按钮 ----
        self.btns = {}
        bw, bh, gap = 120, 56, 10
        x0 = (self.W - (bw * 4 + gap * 3)) // 2
        for i, (key, name, desc, color, _, _) in enumerate(MODES):
            x = x0 + i * (bw + gap)
            y = 660
            tag = f"btn_{key}"
            box = round_rect(c, x, y, x + bw, y + bh, 12,
                             fill=CARD, outline=LINE, width=1, tags=(tag,))
            txt = c.create_text(x + bw // 2, y + 22, text=name,
                                font=(FONT, 10, "bold"), fill=FG_DIM, tags=(tag,))
            sub = c.create_text(x + bw // 2, y + 40, text=desc,
                                font=(FONT, 7), fill=FG_FAINT, tags=(tag,))
            c.tag_bind(tag, "<Enter>",
                       lambda e, k=key: self._hover(k, True))
            c.tag_bind(tag, "<Leave>",
                       lambda e, k=key: self._hover(k, False))
            c.tag_bind(tag, "<Button-1>", lambda e, k=key: self._switch(k))
            self.btns[key] = {"box": box, "txt": txt, "sub": sub,
                              "color": color, "x": x, "y": y, "w": bw, "h": bh}

        self.t_hint = c.create_text(self.W // 2, self.H - 12,
                                    text="ESC 退出 · 拖动标题栏移动",
                                    font=(FONT, 7), fill=FG_FAINT)

    # ---------------------------------------------------------- 交互

    def _on_press(self, e):
        self._drag = (e.x_root, e.y_root)

    def _on_drag(self, e):
        if self._drag:
            dx = e.x_root - self._drag[0]
            dy = e.y_root - self._drag[1]
            self.root.geometry(f"+{self.root.winfo_x() + dx}+{self.root.winfo_y() + dy}")
            self._drag = (e.x_root, e.y_root)

    def _hover(self, key, on):
        if key == self.mode_key:
            return
        b = self.btns[key]
        self.cv.itemconfigure(b["box"],
                              fill=(CARD_HI if on else CARD),
                              outline=(b["color"] if on else LINE))
        self.cv.itemconfigure(b["txt"], fill=(FG if on else FG_DIM))

    def _switch(self, key):
        if apply_mode(key):
            self.mode_key = key
            self._paint_mode()
            name = dict((m[0], m[1]) for m in MODES)[key]
            self.cv.itemconfigure(self.t_hint, text=f"✓ 已切换到「{name}」模式",
                                  fill=GREEN)
            self.root.after(2200, lambda: self.cv.itemconfigure(
                self.t_hint, text="ESC 退出 · 拖动标题栏移动", fill=FG_FAINT))

    def _detect_mode(self):
        pct, alias = read_current_state()
        if pct >= 99 and alias == "SCHEME_MIN":
            self.mode_key = "perf"
        elif pct == 99:
            self.mode_key = "cool"
        elif pct <= 85:
            self.mode_key = "eco"
        else:
            self.mode_key = "bal"
        self._paint_mode()

    def _paint_mode(self):
        for key, b in self.btns.items():
            active = key == self.mode_key
            color = b["color"]
            self.cv.itemconfigure(b["box"],
                                  fill=("#0f2028" if active else CARD),
                                  outline=(color if active else LINE),
                                  width=(2 if active else 1))
            self.cv.itemconfigure(b["txt"], fill=(color if active else FG_DIM))
            self.cv.itemconfigure(b["sub"],
                                  fill=(mix(color, BG, 0.5) if active else FG_FAINT))

    # ---------------------------------------------------------- 数据

    def _poll(self):
        self.data = read_sensors()
        self.root.after(900, self._poll)

    # ---------------------------------------------------------- 动画

    def _animate(self):
        d = self.data
        tj = max(d.get("tjmax") or 100, 1)

        if not d.get("ok"):
            self.cv.itemconfigure(self.t_cpu,
                                  text="✕ 未检测到 Core Temp（请先启动它）",
                                  fill=RED)
            self.cv.itemconfigure(self.t_sub, text="")
            self.cv.itemconfigure(self.t_temp, text="--", fill=FG_FAINT)
            for i, seg in enumerate(self.ring):
                self.cv.itemconfigure(seg, outline="#0f1824")
            for core in self.cores:
                self.cv.itemconfigure(core["temp"], text="--", fill=FG_FAINT)
                self.cv.coords(core["bar"], 80, core["y"] + 28, 80, core["y"] + 28)
            self.root.after(120, self._animate)
            return

        pkg = d.get("pkg") or {}
        target = float(pkg.get("cur", 0) or 0)

        # 平滑跟随（指数插值）
        self.anim_pkg += (target - self.anim_pkg) * 0.18
        if abs(target - self.anim_pkg) < 0.35:
            self.anim_pkg = target

        ratio = min(max(self.anim_pkg / tj, 0.0), 1.0)
        self.anim_ratio += (ratio - self.anim_ratio) * 0.16

        shown = int(round(self.anim_pkg))
        color = lerp_color(self.anim_spin_ratio())

        # 圆环：按比例点亮分段
        upto = max(1, int(round(self.anim_ratio * self.SEG)))
        for i, seg in enumerate(self.ring):
            if i < upto:
                seg_color = lerp_color(self.anim_ratio * (i + 1) / upto)
                self.cv.itemconfigure(seg, outline=seg_color)
            else:
                self.cv.itemconfigure(seg, outline="#0f1824")

        self.cv.itemconfigure(self.t_temp, text=str(shown), fill=color)
        self.cv.itemconfigure(self.t_peak,
                              text=f"最高 {pkg.get('hi', 0)}°C · TjMax {tj}°C")

        # 型号
        cpu = d.get("cpu") or "CPU"
        self.cv.itemconfigure(self.t_cpu, text="● " + cpu, fill=FG_DIM)
        self.cv.itemconfigure(self.t_sub,
                              text=f"负载 {pkg.get('load', 0)}% · 4 核 8 线程",
                              fill=FG_FAINT)

        # 核心条
        for i, core_item in enumerate(self.cores):
            if i < len(d["cores"]):
                core = d["cores"][i]
                self.anim_cores[i] += (core["cur"] - self.anim_cores[i]) * 0.2
                t = self.anim_cores[i]
                self.cv.itemconfigure(core_item["temp"], text=str(int(round(t))),
                                      fill=lerp_color(t / tj))
                self.cv.itemconfigure(core_item["load"], text=f"{core['load']}%")
                total = (self.W - 118) - 80
                x2 = 80 + total * min(t / tj, 1.0)
                self.cv.coords(core_item["bar"], 80, core_item["y"] + 28,
                               x2, core_item["y"] + 28)
                self.cv.itemconfigure(core_item["bar"], fill=lerp_color(t / tj))
            else:
                self.cv.itemconfigure(core_item["temp"], text="--", fill=FG_FAINT)

        # 底部
        freq = (d.get("freq") or "").split("(")[0].replace("MHz", "").strip()
        self.cv.itemconfigure(self.t_freq, text=freq or "--")
        self.cv.itemconfigure(self.t_power,
                              text=f"{d.get('power', 0):.1f}")
        self.cv.itemconfigure(self.t_peak2, text=str(pkg.get("hi", 0)))

        self.root.after(60, self._animate)

    def anim_spin_ratio(self):
        return min(max(self.anim_pkg / 100.0, 0.0), 1.0)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
