"""
桌面番茄钟 - Pomodoro Timer
使用 Python tkinter 构建
"""

import tkinter as tk
from tkinter import ttk, messagebox
import time
import threading
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

# 尝试导入声音模块
try:
    import winsound

    def play_sound():
        for _ in range(3):
            winsound.Beep(800, 200)
            time.sleep(0.15)
except ImportError:
    def play_sound():
        pass  # 非 Windows 系统暂时无声


class Settings:
    """配置管理"""
    FILE = Path.home() / ".pomodoro_settings.json"

    DEFAULTS = {
        "work_minutes": 25,
        "short_break_minutes": 5,
        "long_break_minutes": 15,
        "pomodoros_before_long_break": 4,
        "always_on_top": True,
        "window_x": None,
        "window_y": None,
    }

    def __init__(self):
        self.data = dict(self.DEFAULTS)
        self.load()

    def load(self):
        if self.FILE.exists():
            try:
                stored = json.loads(self.FILE.read_text(encoding="utf-8"))
                self.data.update(stored)
            except Exception:
                pass

    def save(self):
        self.FILE.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
        self.save()


class Stats:
    """统计管理"""
    FILE = Path.home() / ".pomodoro_stats.json"

    def __init__(self):
        self.data = {"today": "1970-01-01", "count": 0, "total": 0}
        self.load()

    def load(self):
        if self.FILE.exists():
            try:
                self.data = json.loads(self.FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        self._check_date()

    def save(self):
        self.FILE.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _check_date(self):
        today = datetime.now().strftime("%Y-%m-%d")
        if self.data["today"] != today:
            self.data["today"] = today
            self.data["count"] = 0
            self.save()

    def add_pomodoro(self):
        self._check_date()
        self.data["count"] += 1
        self.data["total"] += 1
        self.save()

    @property
    def today_count(self):
        self._check_date()
        return self.data["count"]

    @property
    def total_count(self):
        return self.data["total"]


class PomodoroTimer:
    """番茄钟主程序"""

    # 颜色方案
    COLORS = {
        "work": {"bg": "#2B2B2B", "fg": "#FFFFFF", "accent": "#E74C3C",
                 "progress": "#E74C3C", "title": "专注工作"},
        "short_break": {"bg": "#2B2B2B", "fg": "#FFFFFF", "accent": "#2ECC71",
                        "progress": "#2ECC71", "title": "短休息"},
        "long_break": {"bg": "#2B2B2B", "fg": "#FFFFFF", "accent": "#3498DB",
                       "progress": "#3498DB", "title": "长休息"},
    }

    PHASE_WORK = "work"
    PHASE_SHORT = "short_break"
    PHASE_LONG = "long_break"

    def __init__(self):
        self.settings = Settings()
        self.stats = Stats()

        self.root = tk.Tk()
        self.root.title("🍅 番茄钟")
        self.root.minsize(360, 480)

        # 窗口位置
        x = self.settings["window_x"]
        y = self.settings["window_y"]
        if x is not None and y is not None:
            self.root.geometry(f"+{x}+{y}")

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # 状态变量
        self.phase = self.PHASE_WORK
        self.running = False
        self.paused = False
        self.remaining = 0
        self.total_time = 0
        self.pomodoro_count = 0
        self.timer_thread = None
        self.update_job = None

        # 构建 UI
        self._build_ui()
        self._reset_timer()
        self._update_display()

        # 键盘快捷键
        self.root.bind("<space>", lambda e: self.toggle_start_pause())
        self.root.bind("<Escape>", lambda e: self.reset_timer())
        self.root.bind("<Control-s>", lambda e: self.open_settings())

    # ─── UI 构建 ────────────────────────────────────────────────

    def _build_ui(self):
        self.root.configure(bg=self.COLORS[self.phase]["bg"])

        # 主容器
        self.main_frame = tk.Frame(self.root, bg=self.COLORS[self.phase]["bg"])
        self.main_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

        # ─ 顶部：标题 + 统计 ─
        self.top_frame = tk.Frame(self.main_frame, bg=self.COLORS[self.phase]["bg"])
        self.top_frame.pack(fill=tk.X)

        self.title_label = tk.Label(
            self.top_frame,
            text=self.COLORS[self.phase]["title"],
            font=("Microsoft YaHei", 14),
            bg=self.COLORS[self.phase]["bg"],
            fg=self.COLORS[self.phase]["accent"],
        )
        self.title_label.pack(side=tk.LEFT)

        self.stats_label = tk.Label(
            self.top_frame,
            text="",
            font=("Microsoft YaHei", 10),
            bg=self.COLORS[self.phase]["bg"],
            fg="#888888",
        )
        self.stats_label.pack(side=tk.RIGHT)

        # ─ 进度条 ─
        self.progress_bar = ttk.Progressbar(
            self.main_frame,
            mode="determinate",
            style="Pomodoro.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(fill=tk.X, pady=(15, 0))

        # ─ 计时器 ─
        self.time_label = tk.Label(
            self.main_frame,
            text="25:00",
            font=("Microsoft YaHei", 72, "bold"),
            bg=self.COLORS[self.phase]["bg"],
            fg=self.COLORS[self.phase]["fg"],
        )
        self.time_label.pack(pady=(20, 5))

        # ─ 阶段计数 ─
        self.phase_label = tk.Label(
            self.main_frame,
            text="第 0 / 4 个番茄",
            font=("Microsoft YaHei", 11),
            bg=self.COLORS[self.phase]["bg"],
            fg="#888888",
        )
        self.phase_label.pack()

        # ─ 按钮区域 ─
        self.btn_frame = tk.Frame(self.main_frame, bg=self.COLORS[self.phase]["bg"])
        self.btn_frame.pack(pady=(30, 0))

        self.start_btn = self._round_btn(
            self.btn_frame, "▶  开始", self.toggle_start_pause,
            self.COLORS[self.phase]["accent"], width=10,
        )
        self.start_btn.pack(side=tk.LEFT, padx=6)

        self.reset_btn = self._round_btn(
            self.btn_frame, "⟳  重置", self.reset_timer,
            "#555555", width=8,
        )
        self.reset_btn.pack(side=tk.LEFT, padx=6)

        self.settings_btn = self._round_btn(
            self.btn_frame, "⚙  设置", self.open_settings,
            "#555555", width=8,
        )
        self.settings_btn.pack(side=tk.LEFT, padx=6)

        # ─ 底部提示 ─
        self.hint_label = tk.Label(
            self.main_frame,
            text="Space: 开始/暂停  |  Esc: 重置  |  Ctrl+S: 设置",
            font=("Microsoft YaHei", 9),
            bg=self.COLORS[self.phase]["bg"],
            fg="#555555",
        )
        self.hint_label.pack(side=tk.BOTTOM, pady=(10, 0))

        # ─ 进度条样式 ─
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Pomodoro.Horizontal.TProgressbar",
            troughcolor="#3A3A3A",
            background=self.COLORS[self.phase]["progress"],
            thicknes=6,
            borderwidth=0,
        )

    def _round_btn(self, parent, text, cmd, color, width=8):
        """创建圆角风格的按钮 (使用标准的 tk.Button)"""
        btn = tk.Button(
            parent,
            text=text,
            command=cmd,
            font=("Microsoft YaHei", 11),
            bg=color,
            fg="white",
            relief=tk.FLAT,
            bd=0,
            padx=12,
            pady=6,
            cursor="hand2",
            width=width,
            activebackground=self._lighten(color),
            activeforeground="white",
        )
        btn.bind("<Enter>", lambda e: btn.configure(bg=self._lighten(color)))
        btn.bind("<Leave>", lambda e: btn.configure(bg=color))
        return btn

    def _lighten(self, color):
        """使颜色变亮"""
        color = color.lstrip("#")
        if len(color) != 6:
            return color
        r, g, b = int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
        r = min(255, r + 30)
        g = min(255, g + 30)
        b = min(255, b + 30)
        return f"#{r:02x}{g:02x}{b:02x}"

    # ─── 计时逻辑 ────────────────────────────────────────────────

    def _get_phase_seconds(self):
        m = self.settings[f"{self.phase}_minutes"]
        return m * 60

    def _reset_timer(self):
        self.running = False
        self.paused = False
        self.remaining = self._get_phase_seconds()
        self.total_time = self.remaining
        self.start_btn.configure(text="▶  开始")
        if self.timer_thread and self.timer_thread.is_alive():
            self.timer_thread = None

    def toggle_start_pause(self):
        if not self.running:
            self.start()
        elif self.paused:
            self.resume()
        else:
            self.pause()

    def start(self):
        if self.running and not self.paused:
            return
        if self.paused:
            self.resume()
            return

        self.running = True
        self.paused = False
        self.start_btn.configure(text="⏸  暂停")
        self._start_countdown()

    def pause(self):
        if not self.running or self.paused:
            return
        self.paused = True
        self.start_btn.configure(text="▶  继续")

    def resume(self):
        if not self.paused:
            return
        self.paused = False
        self.start_btn.configure(text="⏸  暂停")
        self._start_countdown()

    def reset_timer(self):
        if self.running:
            self.running = False
            self.paused = False
        if self.update_job:
            self.root.after_cancel(self.update_job)
            self.update_job = None
        self._reset_timer()
        self._update_display()

    def _start_countdown(self):
        if self.update_job:
            self.root.after_cancel(self.update_job)
            self.update_job = None

        def tick():
            if not self.running or self.paused:
                self.update_job = None
                return
            if self.remaining > 0:
                self.remaining -= 1
                self._update_display()
                self.update_job = self.root.after(1000, tick)
            else:
                self._on_complete()

        self.update_job = self.root.after(1000, tick)

    def _on_complete(self):
        self.running = False
        self.start_btn.configure(text="▶  开始")

        # 播放提示音
        threading.Thread(target=play_sound, daemon=True).start()

        # 统计
        if self.phase == self.PHASE_WORK:
            self.pomodoro_count += 1
            self.stats.add_pomodoro()

        # 自动切换
        self._next_phase()

        # 弹出通知
        self._show_notification()

    def _next_phase(self):
        if self.phase == self.PHASE_WORK:
            if self.pomodoro_count % self.settings["pomodoros_before_long_break"] == 0:
                self.phase = self.PHASE_LONG
            else:
                self.phase = self.PHASE_SHORT
        else:
            self.phase = self.PHASE_WORK

        self._apply_theme()
        self._reset_timer()
        self._update_display()

    def _show_notification(self):
        titles = {
            self.PHASE_WORK: "工作时间到！休息一下吧 🎉",
            self.PHASE_SHORT: "休息结束，继续专注 🍅",
            self.PHASE_LONG: "长休息结束，开始新的循环 🚀",
        }
        msg = titles.get(self.phase, "番茄钟时间到！")
        try:
            self.root.after(0, lambda: messagebox.showinfo("🍅 番茄钟", msg))
        except Exception:
            pass

    # ─── 界面更新 ────────────────────────────────────────────────

    def _update_display(self):
        mins, secs = divmod(self.remaining, 60)
        self.time_label.configure(text=f"{mins:02d}:{secs:02d}")

        # 进度条
        if self.total_time > 0:
            pct = (self.total_time - self.remaining) / self.total_time * 100
            self.progress_bar["value"] = pct

        # 阶段计数
        total_pomodoros = self.settings["pomodoros_before_long_break"]
        phase_text = self.COLORS[self.phase]["title"]
        if self.phase == self.PHASE_WORK:
            count_in_cycle = (self.pomodoro_count % total_pomodoros) or total_pomodoros
            self.phase_label.configure(
                text=f"🍅 第 {count_in_cycle} / {total_pomodoros} 个番茄"
            )
        else:
            self.phase_label.configure(text=f"☕ {phase_text}")

        # 统计
        self.stats_label.configure(
            text=f"今日: {self.stats.today_count} 个🍅 | 总计: {self.stats.total_count} 个"
        )

    def _apply_theme(self):
        colors = self.COLORS[self.phase]
        bg = colors["bg"]

        self.root.configure(bg=bg)
        self.main_frame.configure(bg=bg)
        self.top_frame.configure(bg=bg)
        self.title_label.configure(bg=bg, fg=colors["accent"], text=colors["title"])
        self.stats_label.configure(bg=bg)
        self.time_label.configure(bg=bg, fg=colors["fg"])
        self.phase_label.configure(bg=bg)
        self.hint_label.configure(bg=bg)
        self.btn_frame.configure(bg=bg)

        # 进度条
        style = ttk.Style()
        style.configure("Pomodoro.Horizontal.TProgressbar", background=colors["progress"])

        # 按钮
        self.start_btn.configure(bg=colors["accent"], activebackground=self._lighten(colors["accent"]))

    # ─── 设置窗口 ────────────────────────────────────────────────

    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("⚙ 设置")
        win.configure(bg="#2B2B2B")
        win.resizable(False, False)
        win.transient(self.root)

        fields = [
            ("工作时间 (分钟)", "work_minutes", 1, 120),
            ("短休息时间 (分钟)", "short_break_minutes", 1, 30),
            ("长休息时间 (分钟)", "long_break_minutes", 1, 60),
            ("几个番茄后长休息", "pomodoros_before_long_break", 1, 10),
        ]

        entries = {}
        for i, (label, key, minv, maxv) in enumerate(fields):
            tk.Label(
                win, text=label, font=("Microsoft YaHei", 10),
                bg="#2B2B2B", fg="#CCCCCC",
            ).grid(row=i, column=0, padx=15, pady=8, sticky="w")

            var = tk.StringVar(value=str(self.settings[key]))
            entries[key] = var
            entry = tk.Entry(
                win, textvariable=var, font=("Microsoft YaHei", 10),
                width=8, bg="#3A3A3A", fg="white", relief=tk.FLAT, bd=4,
                justify=tk.CENTER,
            )
            entry.grid(row=i, column=1, padx=15, pady=8)

        # 置顶选项
        top_var = tk.BooleanVar(value=self.settings["always_on_top"])
        top_cb = tk.Checkbutton(
            win, text="窗口置顶", variable=top_var,
            font=("Microsoft YaHei", 10), bg="#2B2B2B", fg="#CCCCCC",
            selectcolor="#2B2B2B", activebackground="#2B2B2B",
            activeforeground="#CCCCCC",
        )
        top_cb.grid(row=len(fields), column=0, columnspan=2, pady=5)

        def save_settings():
            try:
                for key, var in entries.items():
                    val = int(var.get().strip())
                    minv = next(f[3] for f in fields if f[1] == key)
                    maxv = next(f[2] for f in fields if f[1] == key)
                    if not (minv <= val <= maxv):
                        raise ValueError(f"{key} 超出范围")
                    self.settings[key] = val
                self.settings["always_on_top"] = top_var.get()
                self.root.attributes("-topmost", top_var.get())
                self.settings.save()

                # 如果计时器未在运行，刷新当前阶段时间
                if not self.running:
                    self._reset_timer()
                    self._update_display()

                win.destroy()
            except ValueError:
                messagebox.showwarning("输入错误", "请填写有效的整数！", parent=win)

        btn_frame = tk.Frame(win, bg="#2B2B2B")
        btn_frame.grid(row=len(fields) + 1, column=0, columnspan=2, pady=15)

        tk.Button(
            btn_frame, text="保存", command=save_settings,
            font=("Microsoft YaHei", 10), bg="#E74C3C", fg="white",
            relief=tk.FLAT, bd=0, padx=20, pady=4, cursor="hand2",
        ).pack(side=tk.LEFT, padx=5)

        tk.Button(
            btn_frame, text="取消", command=win.destroy,
            font=("Microsoft YaHei", 10), bg="#555555", fg="white",
            relief=tk.FLAT, bd=0, padx=20, pady=4, cursor="hand2",
        ).pack(side=tk.LEFT, padx=5)

        # 窗口位置居中
        win.update_idletasks()
        pw, ph = win.winfo_width(), win.winfo_height()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = (sw - pw) // 2, (sh - ph) // 2
        win.geometry(f"+{x}+{y}")
        win.grab_set()

    # ─── 窗口管理 ────────────────────────────────────────────────

    def on_close(self):
        self.settings["window_x"] = self.root.winfo_x()
        self.settings["window_y"] = self.root.winfo_y()
        self.settings.save()
        self.running = False
        if self.update_job:
            self.root.after_cancel(self.update_job)
        self.root.destroy()

    def run(self):
        self.root.attributes("-topmost", self.settings["always_on_top"])
        self.root.mainloop()


if __name__ == "__main__":
    app = PomodoroTimer()
    app.run()
