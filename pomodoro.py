"""
Desktop Pomodoro Timer — 番茄形窗口
- 25 min work / 5 min short break / 15 min long break
- Start / Pause / Reset / Skip controls
- Desktop notifications
- Progress ring around the tomato
"""

import tkinter as tk
import time
import threading
import subprocess

# ── Config ──────────────────────────────────────────────────────────
WORK_MIN = 25
SHORT_BREAK_MIN = 5
LONG_BREAK_MIN = 15
POMODOROS_BEFORE_LONG_BREAK = 4

WIDTH, HEIGHT = 340, 420
TRANSPARENT = "#010101"

COLORS = {
    "work": "#f6f0ed",
    "break": "#f9d6c7",
    "long_break": "#e5dfd9",
    "progress_work": "#f6f0ed",
    "progress_break": "#f9d6c7",
    "progress_long": "#e5dfd9",
    "progress_track": "#b04a3a",
}

# Tomato drawing colors (warm earthy palette)
T = {
    "shadow": "#8c3a2e",
    "body": "#c75b49",
    "dimple": "#8c3a2e",
    "hl1": "#e07a6a",
    "hl2": "#f0a090",
    "stem": "#766c65",
    "leaf": "#d8cfca",
    "leaf_light": "#e5dfd9",
}


# ── Helpers ─────────────────────────────────────────────────────────

def notify(title, message):
    """Show a Windows Toast notification."""
    try:
        script = f'''
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications,
         ContentType = WindowsRuntime] > $null
        $tpl = [Windows.UI.Notifications.ToastNotificationManager]::
            GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
        $tpl.GetElementsByTagName("text").Item(0).AppendChild($tpl.CreateTextNode("{title}")) >$null
        $tpl.GetElementsByTagName("text").Item(1).AppendChild($tpl.CreateTextNode("{message}")) >$null
        $toast = [Windows.UI.Notifications.ToastNotification]::new($tpl)
        [Windows.UI.Notifications.ToastNotificationManager]::
            CreateToastNotifier("Pomodoro").Show($toast)
        '''
        subprocess.Popen(
            ["powershell.exe", "-Command", script],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def fmt(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


# ── Application ─────────────────────────────────────────────────────

class PomodoroTimer:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Pomodoro")
        self.root.geometry(f"{WIDTH}x{HEIGHT}")
        self.root.configure(bg=TRANSPARENT)
        self.root.overrideredirect(True)
        self.root.wm_attributes("-transparentcolor", TRANSPARENT)
        self.root.wm_attributes("-topmost", True)
        self.root.resizable(False, False)

        # Center window
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{WIDTH}x{HEIGHT}+{(sw-WIDTH)//2}+{(sh-HEIGHT)//2}")

        # ── State ──
        self.state = "idle"
        self.remaining = WORK_MIN * 60
        self.total = WORK_MIN * 60
        self.pomodoro_count = 0
        self.running = False
        self.timer_thread = None
        self.lock = threading.Lock()
        self._drag_data = {"x": 0, "y": 0}

        # ── Canvas (main surface) ──
        self.canvas = tk.Canvas(
            self.root,
            width=WIDTH, height=HEIGHT,
            bg=TRANSPARENT,
            highlightthickness=0,
            borderwidth=0,
        )
        self.canvas.pack()

        # Draw everything
        self._draw_tomato()
        self._draw_ui()

        # Drag (canvas-level — fires on any item, buttons consume own events)
        self.canvas.bind("<Button-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._do_drag)

        # Close
        self.root.bind("<Escape>", lambda e: self._on_close())
        self.canvas.tag_bind("close", "<Button-1>", self._close)

        self._set_state("work")

    # ── Tomato Drawing ──────────────────────────────────────────────

    def _draw_tomato(self):
        c = self.canvas
        C = c.create_oval
        P = c.create_polygon

        # Shadow (offset right/down)
        C(32, 77, 312, 397, fill=T["shadow"], outline="", tags="tomato")
        # Main body
        C(30, 75, 310, 395, fill=T["body"], outline="", tags="tomato")
        # Top dimple
        C(143, 68, 197, 98, fill=T["dimple"], outline="", tags="tomato")
        # Highlight 1
        C(65, 105, 155, 185, fill=T["hl1"], outline="", tags="tomato")
        # Highlight 2
        C(85, 125, 135, 160, fill=T["hl2"], outline="", tags="tomato")

        # ── Stem & Leaves ──
        # Stem
        P(166, 68, 161, 35, 170, 28, 179, 35, 174, 68,
          fill=T["stem"], outline="", smooth=False, tags="tomato")
        # Left large leaf
        P(172, 60, 128, 38, 150, 58,
          fill=T["leaf"], outline="", smooth=True, tags="tomato")
        # Right large leaf
        P(178, 60, 212, 38, 190, 58,
          fill=T["leaf"], outline="", smooth=True, tags="tomato")
        # Left small leaf
        P(168, 55, 143, 22, 163, 48,
          fill=T["leaf_light"], outline="", smooth=True, tags="tomato")
        # Right small leaf
        P(182, 55, 197, 22, 177, 48,
          fill=T["leaf_light"], outline="", smooth=True, tags="tomato")

        # ── Progress Ring ──
        c.create_arc(
            20, 65, 320, 405,
            start=90, extent=360,
            width=5, outline=COLORS["progress_track"],
            style="arc", tags="ring",
        )
        self._arc_progress = c.create_arc(
            20, 65, 320, 405,
            start=90, extent=0,
            width=5, outline=COLORS["progress_work"],
            style="arc", tags="ring",
        )

    # ── UI Drawing ──────────────────────────────────────────────────

    def _draw_ui(self):
        c = self.canvas

        # Session label
        self._session_text = c.create_text(
            170, 155,
            text="WORK",
            font=("Segoe UI", 11, "bold"),
            fill=COLORS["work"],
            tags="ui",
        )

        # Timer with shadow
        c.create_text(
            171, 216,
            text="25:00",
            font=("Segoe UI", 48, "bold"),
            fill="#4a3f3a",
            tags="ui",
        )
        self._timer_text = c.create_text(
            170, 215,
            text="25:00",
            font=("Segoe UI", 48, "bold"),
            fill="#f6f0ed",
            tags="ui",
        )

        # Pomodoro count
        self._count_text = c.create_text(
            170, 275,
            text="🍅 0 / 4",
            font=("Segoe UI", 12),
            fill="#f6f0ed",
            tags="ui",
        )

        # ── Buttons ──
        self._start_btn = self._mk_btn(
            c, 120, 340,
            "▶  Start", self._toggle_start,
        )
        self._reset_btn = self._mk_btn(
            c, 170, 340,
            "■  Reset", self._reset,
        )
        self._skip_btn = self._mk_btn(
            c, 220, 340,
            "⏭  Skip", self._skip,
        )

        # Close button
        self.canvas.create_text(
            325, 25,
            text="✕",
            font=("Segoe UI", 14, "bold"),
            fill="#f6f0ed",
            tags="close",
        )

        # Exit text
        self.canvas.create_text(
            170, 378,
            text="EXIT",
            font=("Segoe UI", 8, "bold"),
            fill="#8c3a2e",
            tags="exit",
        )
        self.canvas.tag_bind("exit", "<Button-1>", self._close)
        self.canvas.tag_bind("exit", "<Enter>", self._on_exit_enter)
        self.canvas.tag_bind("exit", "<Leave>", self._on_exit_leave)

    def _mk_btn(self, canvas, x, y, text, command):
        btn = tk.Button(
            self.root,
            text=text,
            command=command,
            font=("Segoe UI", 10, "bold"),
            bg="#7a3f36",
            fg="#f6f0ed",
            activebackground="#8c4a40",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            padx=8, pady=4,
            cursor="hand2",
        )
        canvas.create_window(x, y, window=btn, tags="ui")
        return btn

    # ── Drag ────────────────────────────────────────────────────────

    def _start_drag(self, event):
        self._drag_data["x"] = event.x
        self._drag_data["y"] = event.y

    def _do_drag(self, event):
        x = self.root.winfo_x() + event.x - self._drag_data["x"]
        y = self.root.winfo_y() + event.y - self._drag_data["y"]
        self.root.geometry(f"+{x}+{y}")

    def _close(self, event):
        self._on_close()
        return "break"

    def _on_exit_enter(self, _event):
        self.canvas.itemconfig("exit", fill="#f6f0ed")

    def _on_exit_leave(self, _event):
        self.canvas.itemconfig("exit", fill="#8c3a2e")

    # ── State Machine ───────────────────────────────────────────────

    def _set_state(self, state):
        self.state = state
        if state == "work":
            self.total = WORK_MIN * 60
            color = COLORS["work"]
            pcolor = COLORS["progress_work"]
            label = "WORK"
        elif state == "short_break":
            self.total = SHORT_BREAK_MIN * 60
            color = COLORS["break"]
            pcolor = COLORS["progress_break"]
            label = "SHORT BREAK"
        else:  # long_break
            self.total = LONG_BREAK_MIN * 60
            color = COLORS["long_break"]
            pcolor = COLORS["progress_long"]
            label = "LONG BREAK"

        self.remaining = self.total
        self.canvas.itemconfig(self._session_text, text=label, fill=color)
        self.canvas.itemconfig(self._arc_progress, outline=pcolor, extent=0)
        self._update_display()

    def _update_display(self):
        self.canvas.itemconfig(self._timer_text, text=fmt(self.remaining))
        elapsed_pct = 1 - (self.remaining / self.total)
        self.canvas.itemconfig(self._arc_progress, extent=-elapsed_pct * 360)
        self.canvas.itemconfig(
            self._count_text,
            text=f"🍅 {self.pomodoro_count} / {POMODOROS_BEFORE_LONG_BREAK}",
        )

    def _on_timer_complete(self):
        if self.state == "work":
            self.pomodoro_count += 1
            if self.pomodoro_count % POMODOROS_BEFORE_LONG_BREAK == 0:
                next_state = "long_break"
                notify("Pomodoro", "Great work! Time for a long break ☕")
            else:
                next_state = "short_break"
                notify("Pomodoro", "Good job! Take a short break 🧘")
        else:
            next_state = "work"
            notify("Pomodoro", "Break's over! Time to focus 🎯")

        self.root.after(0, self._transition, next_state)

    def _transition(self, next_state):
        self.running = False
        self._start_btn.config(text="▶  Start")
        self._set_state(next_state)

    # ── Controls ────────────────────────────────────────────────────

    def _toggle_start(self):
        if not self.running:
            self.running = True
            self._start_btn.config(text="⏸  Pause")
            self.timer_thread = threading.Thread(target=self._countdown, daemon=True)
            self.timer_thread.start()
        else:
            self.running = False
            self._start_btn.config(text="▶  Resume")

    def _reset(self):
        self.running = False
        self._start_btn.config(text="▶  Start")
        self._set_state(self.state)

    def _skip(self):
        self.running = False
        self._start_btn.config(text="▶  Start")
        self._on_timer_complete()

    def _on_close(self):
        self.running = False
        self.root.destroy()

    # ── Countdown ───────────────────────────────────────────────────

    def _countdown(self):
        while self.running and self.remaining > 0:
            time.sleep(0.5)
            with self.lock:
                if not self.running:
                    break
                self.remaining -= 0.5
                if self.remaining < 0:
                    self.remaining = 0
                self.root.after(0, self._update_display)

        if self.running and self.remaining <= 0:
            self._on_timer_complete()

    # ── Run ─────────────────────────────────────────────────────────

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    PomodoroTimer().run()
