"""
Mouse Wiggler - A configurable mouse movement tool with hotkey toggle.
Polished CustomTkinter UI with live pattern preview.
"""

import ctypes
import math
import os
import random
import sys
import threading
import time
import tkinter as tk

import customtkinter as ctk
from pynput.mouse import Controller as MouseController
from pynput.keyboard import Listener as KeyboardListener, Key, KeyCode
import pystray
from PIL import Image, ImageDraw

# ── Windows: prevent sleep while active ───────────────────────────────────

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


def prevent_sleep(on: bool):
    if sys.platform == "win32":
        if on:
            ctypes.windll.kernel32.SetThreadExecutionState(
                ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
            )
        else:
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)


# ── Constants ─────────────────────────────────────────────────────────────

PATTERNS = ["Circle", "Figure-8", "Square", "Zigzag", "Random Walk", "Bounce"]
DEFAULT_HOTKEY = "f1"

SPECIAL_KEYS = {
    "f1": Key.f1, "f2": Key.f2, "f3": Key.f3, "f4": Key.f4,
    "f5": Key.f5, "f6": Key.f6, "f7": Key.f7, "f8": Key.f8,
    "f9": Key.f9, "f10": Key.f10, "f11": Key.f11, "f12": Key.f12,
    "pause": Key.pause, "scroll_lock": Key.scroll_lock,
    "insert": Key.insert, "home": Key.home, "end": Key.end,
    "page_up": Key.page_up, "page_down": Key.page_down,
}

# Catppuccin Mocha palette
COL_BASE = "#1e1e2e"
COL_MANTLE = "#181825"
COL_SURFACE0 = "#313244"
COL_SURFACE1 = "#45475a"
COL_TEXT = "#cdd6f4"
COL_SUBTEXT = "#a6adc8"
COL_BLUE = "#89b4fa"
COL_GREEN = "#a6e3a1"
COL_RED = "#f38ba8"
COL_PEACH = "#fab387"
COL_YELLOW = "#f9e2af"
COL_MAUVE = "#cba6f7"
COL_TEAL = "#94e2d5"


def parse_hotkey(name: str):
    name = name.strip().lower().replace(" ", "_")
    if name in SPECIAL_KEYS:
        return SPECIAL_KEYS[name]
    if len(name) == 1:
        return KeyCode.from_char(name)
    return None


def create_tray_icon(color: str, size: int = 64) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4, 4, size - 4, size - 4], fill=color, outline="white", width=2)
    cx, cy = size // 2, size // 2
    draw.polygon(
        [(cx - 6, cy - 8), (cx - 6, cy + 4), (cx - 2, cy + 1), (cx + 1, cy + 7),
         (cx + 4, cy + 6), (cx + 1, cy), (cx + 5, cy - 1), (cx - 6, cy - 8)],
        fill="white"
    )
    return img


# ── Pattern generators ────────────────────────────────────────────────────

def pattern_circle(t, amp):
    return amp * math.cos(t), amp * math.sin(t)

def pattern_figure8(t, amp):
    return amp * math.sin(t), amp * math.sin(2 * t) / 2

def pattern_square(t, amp):
    p = (t % (2 * math.pi)) / (2 * math.pi)
    if p < 0.25:
        return amp, amp * (p / 0.25 * 2 - 1)
    elif p < 0.5:
        return amp * (1 - (p - 0.25) / 0.25 * 2), amp
    elif p < 0.75:
        return -amp, amp * (1 - (p - 0.5) / 0.25 * 2)
    else:
        return -amp * (1 - (p - 0.75) / 0.25 * 2), -amp

def pattern_zigzag(t, amp):
    x = amp * math.sin(t)
    y = amp * (2 * abs((t % (2 * math.pi)) / (2 * math.pi) - 0.5) - 0.5) * 2
    return x, y

def pattern_random_walk(t, amp):
    return amp * math.sin(t * 0.7 + random.uniform(-0.3, 0.3)), amp * math.cos(t * 0.5 + random.uniform(-0.3, 0.3))

def pattern_bounce(t, amp):
    return amp * math.sin(t * 1.3), -amp * abs(math.sin(t))

PATTERN_FUNCS = {
    "Circle": pattern_circle,
    "Figure-8": pattern_figure8,
    "Square": pattern_square,
    "Zigzag": pattern_zigzag,
    "Random Walk": pattern_random_walk,
    "Bounce": pattern_bounce,
}


# ── Core wiggler engine ──────────────────────────────────────────────────

class WigglerEngine:
    def __init__(self):
        self.mouse = MouseController()
        self.active = False
        self.pattern = "Circle"
        self.speed = 5
        self.amplitude = 50
        self.jitter = 0
        self.auto_stop_minutes = 0
        self.keep_awake = True
        self.bbox = None  # (x, y, w, h) or None for no constraint
        self._thread = None
        self._stop_event = threading.Event()
        self._start_time = 0
        self.on_status_change = None

    def start(self):
        if self.active:
            return
        self.active = True
        self._stop_event.clear()
        self._start_time = time.time()
        if self.keep_awake:
            prevent_sleep(True)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        if self.on_status_change:
            self.on_status_change(True)

    def stop(self):
        if not self.active:
            return
        self.active = False
        self._stop_event.set()
        prevent_sleep(False)
        if self.on_status_change:
            self.on_status_change(False)

    def toggle(self):
        if self.active:
            self.stop()
        else:
            self.start()

    def elapsed_seconds(self):
        if not self.active:
            return 0
        return time.time() - self._start_time

    def _run(self):
        t = 0.0
        # If bounding box is set, origin is center of box; otherwise current position
        if self.bbox:
            bx, by, bw, bh = self.bbox
            origin_x = bx + bw / 2
            origin_y = by + bh / 2
        else:
            origin_x, origin_y = self.mouse.position
        pattern_func = PATTERN_FUNCS.get(self.pattern, pattern_circle)
        interval = max(0.01, 0.08 - (self.speed - 1) * 0.003)

        while not self._stop_event.is_set():
            if self.auto_stop_minutes > 0:
                if (time.time() - self._start_time) / 60 >= self.auto_stop_minutes:
                    self.stop()
                    break

            if self.bbox:
                # When bbox is set, generate pattern with unit amplitude
                # then scale to fill the box. Amplitude slider = fill % (5-200 maps to ~2%-100%)
                bx, by, bw, bh = self.bbox
                raw_dx, raw_dy = pattern_func(t, 1.0)
                fill = min(self.amplitude / 200.0, 1.0)
                dx = raw_dx * (bw / 2) * fill
                dy = raw_dy * (bh / 2) * fill
            else:
                dx, dy = pattern_func(t, self.amplitude)

            if self.jitter > 0:
                dx += random.uniform(-self.jitter, self.jitter)
                dy += random.uniform(-self.jitter, self.jitter)

            target_x = int(origin_x + dx)
            target_y = int(origin_y + dy)

            # Hard clamp to bounding box edges
            if self.bbox:
                bx, by, bw, bh = self.bbox
                target_x = max(bx, min(bx + bw, target_x))
                target_y = max(by, min(by + bh, target_y))

            try:
                self.mouse.position = (target_x, target_y)
            except Exception:
                pass

            t += 0.05 * self.speed
            self._stop_event.wait(interval)


# ── Bounding box screen overlay selector ──────────────────────────────────

class BBoxSelector:
    """Full-screen transparent overlay for dragging a bounding box."""

    def __init__(self, on_selected):
        self.on_selected = on_selected
        self._start = None
        self._rect_id = None

        self.overlay = tk.Toplevel()
        self.overlay.attributes("-fullscreen", True)
        self.overlay.attributes("-topmost", True)
        self.overlay.attributes("-alpha", 0.25)
        self.overlay.configure(bg="black")
        self.overlay.config(cursor="crosshair")

        self.canvas = tk.Canvas(self.overlay, highlightthickness=0, bg="black")
        self.canvas.pack(fill="both", expand=True)

        # Instructions label
        self.canvas.create_text(
            self.overlay.winfo_screenwidth() // 2, 40,
            text="Click and drag to select bounding box  |  Right-click or Escape to cancel",
            fill="white", font=("Segoe UI", 16, "bold")
        )

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<ButtonPress-3>", self._cancel)
        self.overlay.bind("<Escape>", self._cancel)

    def _on_press(self, event):
        self._start = (event.x, event.y)
        if self._rect_id:
            self.canvas.delete(self._rect_id)
        self._rect_id = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y,
            outline="#89b4fa", width=3, dash=(6, 4)
        )

    def _on_drag(self, event):
        if self._start and self._rect_id:
            self.canvas.coords(self._rect_id, self._start[0], self._start[1], event.x, event.y)

    def _on_release(self, event):
        if not self._start:
            return
        x1, y1 = self._start
        x2, y2 = event.x, event.y
        # Normalize so x,y is top-left
        left = min(x1, x2)
        top = min(y1, y2)
        w = abs(x2 - x1)
        h = abs(y2 - y1)
        self.overlay.destroy()
        if w > 10 and h > 10:  # ignore tiny accidental clicks
            self.on_selected((left, top, w, h))
        else:
            self.on_selected(None)

    def _cancel(self, event=None):
        self.overlay.destroy()
        self.on_selected(None)


# ── GUI ───────────────────────────────────────────────────────────────────

class WigglerApp:
    def __init__(self):
        self.engine = WigglerEngine()
        self.engine.on_status_change = self._on_status_change
        self.hotkey = parse_hotkey(DEFAULT_HOTKEY)
        self.hotkey_name = DEFAULT_HOTKEY.upper()
        self.tray_icon = None
        self._recording_hotkey = False
        self._build_ui()
        self._start_hotkey_listener()
        self._tick_preview()
        self._tick_timer()

    def _build_ui(self):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.root = ctk.CTk()
        self.root.title("Mouse Wiggler")
        self.root.geometry("420x870")
        self.root.resizable(False, True)
        self.root.minsize(420, 600)
        self.root.configure(fg_color=COL_BASE)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Try to set icon
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        if os.path.exists(icon_path):
            self.root.iconbitmap(icon_path)

        # ── Header ────────────────────────────────────────────────────────
        header = ctk.CTkFrame(self.root, fg_color=COL_MANTLE, corner_radius=0)
        header.pack(fill="x")

        ctk.CTkLabel(header, text="Mouse Wiggler", font=("Segoe UI", 20, "bold"),
                      text_color=COL_BLUE).pack(pady=(14, 2))

        self.status_label = ctk.CTkLabel(header, text="INACTIVE", font=("Segoe UI", 13, "bold"),
                                          text_color=COL_RED)
        self.status_label.pack(pady=(0, 4))

        self.timer_label = ctk.CTkLabel(header, text="", font=("Segoe UI", 11),
                                         text_color=COL_SUBTEXT)
        self.timer_label.pack(pady=(0, 10))

        # ── Toggle button ─────────────────────────────────────────────────
        self.toggle_btn = ctk.CTkButton(
            self.root, text=f"Start  ({self.hotkey_name})", height=48,
            font=("Segoe UI", 14, "bold"), corner_radius=10,
            fg_color=COL_GREEN, hover_color="#81d694", text_color=COL_BASE,
            command=self._toggle
        )
        self.toggle_btn.pack(fill="x", padx=20, pady=(14, 10))

        # ── Scrollable content ────────────────────────────────────────────
        content = ctk.CTkScrollableFrame(self.root, fg_color="transparent",
                                          scrollbar_button_color=COL_SURFACE1,
                                          scrollbar_button_hover_color=COL_BLUE)
        content.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        # ── Pattern preview ───────────────────────────────────────────────
        preview_frame = ctk.CTkFrame(content, fg_color=COL_SURFACE0, corner_radius=10)
        preview_frame.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(preview_frame, text="Pattern Preview", font=("Segoe UI", 11, "bold"),
                      text_color=COL_SUBTEXT).pack(pady=(8, 0))

        self.preview_canvas = tk.Canvas(preview_frame, width=370, height=120,
                                         bg=COL_MANTLE, highlightthickness=0, bd=0)
        self.preview_canvas.pack(padx=10, pady=(4, 10))
        self._preview_t = 0.0

        # ── Settings card ─────────────────────────────────────────────────
        card = ctk.CTkFrame(content, fg_color=COL_SURFACE0, corner_radius=10)
        card.pack(fill="x", pady=(0, 10))
        card_inner = ctk.CTkFrame(card, fg_color="transparent")
        card_inner.pack(fill="x", padx=16, pady=14)

        # Pattern
        self._add_label(card_inner, "Pattern")
        self.pattern_var = ctk.StringVar(value="Circle")
        self.pattern_menu = ctk.CTkOptionMenu(
            card_inner, variable=self.pattern_var, values=PATTERNS,
            fg_color=COL_SURFACE1, button_color=COL_BLUE, button_hover_color="#7ba4ea",
            dropdown_fg_color=COL_SURFACE0, dropdown_hover_color=COL_SURFACE1,
            text_color=COL_TEXT, width=200, command=lambda _: self._update_engine()
        )
        self.pattern_menu.pack(fill="x", pady=(0, 10))

        # Speed
        self._add_label(card_inner, "Speed")
        speed_row = ctk.CTkFrame(card_inner, fg_color="transparent")
        speed_row.pack(fill="x", pady=(0, 10))
        self.speed_var = tk.IntVar(value=5)
        self.speed_slider = ctk.CTkSlider(
            speed_row, from_=1, to=20, number_of_steps=19,
            variable=self.speed_var, width=280,
            fg_color=COL_SURFACE1, progress_color=COL_BLUE, button_color=COL_BLUE,
            button_hover_color="#7ba4ea", command=lambda v: self._on_slider_change()
        )
        self.speed_slider.pack(side="left", fill="x", expand=True)
        self.speed_val_label = ctk.CTkLabel(speed_row, text="5", width=40, font=("Segoe UI", 12),
                                             text_color=COL_TEXT)
        self.speed_val_label.pack(side="right")

        # Amplitude
        self._add_label(card_inner, "Amplitude")
        amp_row = ctk.CTkFrame(card_inner, fg_color="transparent")
        amp_row.pack(fill="x", pady=(0, 10))
        self.amplitude_var = tk.IntVar(value=50)
        self.amplitude_slider = ctk.CTkSlider(
            amp_row, from_=5, to=200, number_of_steps=39,
            variable=self.amplitude_var, width=280,
            fg_color=COL_SURFACE1, progress_color=COL_PEACH, button_color=COL_PEACH,
            button_hover_color="#e8a070", command=lambda v: self._on_slider_change()
        )
        self.amplitude_slider.pack(side="left", fill="x", expand=True)
        self.amplitude_val_label = ctk.CTkLabel(amp_row, text="50 px", width=55, font=("Segoe UI", 12),
                                                 text_color=COL_TEXT)
        self.amplitude_val_label.pack(side="right")

        # Jitter
        self._add_label(card_inner, "Jitter")
        jit_row = ctk.CTkFrame(card_inner, fg_color="transparent")
        jit_row.pack(fill="x", pady=(0, 10))
        self.jitter_var = tk.IntVar(value=0)
        self.jitter_slider = ctk.CTkSlider(
            jit_row, from_=0, to=20, number_of_steps=20,
            variable=self.jitter_var, width=280,
            fg_color=COL_SURFACE1, progress_color=COL_MAUVE, button_color=COL_MAUVE,
            button_hover_color="#b892e0", command=lambda v: self._on_slider_change()
        )
        self.jitter_slider.pack(side="left", fill="x", expand=True)
        self.jitter_val_label = ctk.CTkLabel(jit_row, text="0 px", width=55, font=("Segoe UI", 12),
                                              text_color=COL_TEXT)
        self.jitter_val_label.pack(side="right")

        # Auto-stop
        self._add_label(card_inner, "Auto-stop (minutes, 0 = off)")
        autostop_row = ctk.CTkFrame(card_inner, fg_color="transparent")
        autostop_row.pack(fill="x", pady=(0, 4))
        self.autostop_var = tk.StringVar(value="0")
        self.autostop_entry = ctk.CTkEntry(
            autostop_row, textvariable=self.autostop_var, width=80,
            fg_color=COL_SURFACE1, border_color=COL_SURFACE1, text_color=COL_TEXT
        )
        self.autostop_entry.pack(side="left")

        # ── Bounding box card ─────────────────────────────────────────────
        bbox_card = ctk.CTkFrame(content, fg_color=COL_SURFACE0, corner_radius=10)
        bbox_card.pack(fill="x", pady=(0, 10))
        bbox_inner = ctk.CTkFrame(bbox_card, fg_color="transparent")
        bbox_inner.pack(fill="x", padx=16, pady=14)

        self._add_label(bbox_inner, "Bounding Box")

        self.bbox_info_label = ctk.CTkLabel(
            bbox_inner, text="No bounding box set (free movement)",
            font=("Segoe UI", 11), text_color=COL_SUBTEXT, anchor="w"
        )
        self.bbox_info_label.pack(fill="x", pady=(0, 8))

        # Coordinate display row
        self.bbox_coords_frame = ctk.CTkFrame(bbox_inner, fg_color=COL_SURFACE1, corner_radius=6)
        self.bbox_coords_frame.pack(fill="x", pady=(0, 8))
        self.bbox_coords_frame.pack_forget()  # hidden until bbox is set

        coords_grid = ctk.CTkFrame(self.bbox_coords_frame, fg_color="transparent")
        coords_grid.pack(fill="x", padx=10, pady=8)

        for col_idx, lbl in enumerate(["X", "Y", "W", "H"]):
            ctk.CTkLabel(coords_grid, text=lbl, font=("Segoe UI", 10, "bold"),
                          text_color=COL_SUBTEXT, width=30).grid(row=0, column=col_idx, padx=6)

        self.bbox_x_var = tk.StringVar(value="0")
        self.bbox_y_var = tk.StringVar(value="0")
        self.bbox_w_var = tk.StringVar(value="0")
        self.bbox_h_var = tk.StringVar(value="0")

        for col_idx, var in enumerate([self.bbox_x_var, self.bbox_y_var, self.bbox_w_var, self.bbox_h_var]):
            entry = ctk.CTkEntry(
                coords_grid, textvariable=var, width=65, height=28,
                fg_color=COL_MANTLE, border_color=COL_SURFACE0, text_color=COL_TEXT,
                font=("Segoe UI", 11), justify="center"
            )
            entry.grid(row=1, column=col_idx, padx=6, pady=(4, 0))
            entry.bind("<FocusOut>", lambda e: self._apply_manual_bbox())
            entry.bind("<Return>", lambda e: self._apply_manual_bbox())

        # Buttons row
        bbox_btn_row = ctk.CTkFrame(bbox_inner, fg_color="transparent")
        bbox_btn_row.pack(fill="x")

        ctk.CTkButton(
            bbox_btn_row, text="Select Area on Screen", height=32, corner_radius=6,
            fg_color=COL_BLUE, hover_color="#7ba4ea", text_color=COL_BASE,
            font=("Segoe UI", 11, "bold"), command=self._start_bbox_select
        ).pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.bbox_clear_btn = ctk.CTkButton(
            bbox_btn_row, text="Clear", width=70, height=32, corner_radius=6,
            fg_color=COL_SURFACE1, hover_color=COL_RED, text_color=COL_TEXT,
            font=("Segoe UI", 11), command=self._clear_bbox
        )
        self.bbox_clear_btn.pack(side="right")

        # ── Hotkey card ───────────────────────────────────────────────────
        hk_card = ctk.CTkFrame(content, fg_color=COL_SURFACE0, corner_radius=10)
        hk_card.pack(fill="x", pady=(0, 10))
        hk_inner = ctk.CTkFrame(hk_card, fg_color="transparent")
        hk_inner.pack(fill="x", padx=16, pady=14)

        hk_row = ctk.CTkFrame(hk_inner, fg_color="transparent")
        hk_row.pack(fill="x")
        ctk.CTkLabel(hk_row, text="Toggle Hotkey", font=("Segoe UI", 12, "bold"),
                      text_color=COL_SUBTEXT).pack(side="left")

        self.hotkey_btn = ctk.CTkButton(
            hk_row, text="Change", width=80, height=30, corner_radius=6,
            fg_color=COL_SURFACE1, hover_color=COL_BLUE, text_color=COL_TEXT,
            font=("Segoe UI", 11), command=self._start_hotkey_record
        )
        self.hotkey_btn.pack(side="right")

        self.hotkey_display = ctk.CTkLabel(
            hk_row, text=self.hotkey_name, font=("Segoe UI", 16, "bold"),
            text_color=COL_GREEN
        )
        self.hotkey_display.pack(side="right", padx=12)

        # ── Bottom bar ────────────────────────────────────────────────────
        bottom = ctk.CTkFrame(content, fg_color="transparent")
        bottom.pack(fill="x", pady=(0, 4))

        self.keep_awake_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            bottom, text="Prevent sleep", variable=self.keep_awake_var,
            font=("Segoe UI", 11), text_color=COL_SUBTEXT,
            fg_color=COL_BLUE, hover_color=COL_BLUE,
            command=self._update_engine
        ).pack(side="left")

        ctk.CTkButton(
            bottom, text="Minimize to Tray", width=130, height=30, corner_radius=6,
            fg_color=COL_SURFACE1, hover_color=COL_SURFACE0, text_color=COL_SUBTEXT,
            font=("Segoe UI", 11), command=self._minimize_to_tray
        ).pack(side="right")

    def _add_label(self, parent, text):
        ctk.CTkLabel(parent, text=text, font=("Segoe UI", 12, "bold"),
                      text_color=COL_SUBTEXT, anchor="w").pack(fill="x", pady=(2, 2))

    # ── Slider / engine sync ──────────────────────────────────────────────

    def _on_slider_change(self):
        self.speed_val_label.configure(text=str(self.speed_var.get()))
        amp = self.amplitude_var.get()
        self.jitter_val_label.configure(text=f"{self.jitter_var.get()} px")
        # Show amplitude as fill % when bbox is active, px otherwise
        if self.engine.bbox:
            fill_pct = min(amp / 200.0, 1.0) * 100
            self.amplitude_val_label.configure(text=f"{fill_pct:.0f}%")
            bx, by, bw, bh = self.engine.bbox
            self.bbox_info_label.configure(
                text=f"Area: {bw} x {bh} at ({bx}, {by})  —  Amplitude slider = {fill_pct:.0f}% fill"
            )
        else:
            self.amplitude_val_label.configure(text=f"{amp} px")
        self._update_engine()

    def _update_engine(self, *_):
        self.engine.pattern = self.pattern_var.get()
        self.engine.speed = self.speed_var.get()
        self.engine.amplitude = self.amplitude_var.get()
        self.engine.jitter = self.jitter_var.get()
        self.engine.keep_awake = self.keep_awake_var.get()
        try:
            val = int(self.autostop_var.get())
            self.engine.auto_stop_minutes = max(0, val)
        except (ValueError, tk.TclError):
            self.engine.auto_stop_minutes = 0

    # ── Bounding box ──────────────────────────────────────────────────────

    def _start_bbox_select(self):
        self.root.withdraw()
        self.root.after(300, self._open_bbox_overlay)

    def _open_bbox_overlay(self):
        BBoxSelector(self._on_bbox_selected)

    def _on_bbox_selected(self, bbox):
        self.root.deiconify()
        if bbox:
            self._set_bbox(bbox)

    def _set_bbox(self, bbox):
        x, y, w, h = bbox
        self.engine.bbox = (x, y, w, h)
        self.bbox_x_var.set(str(x))
        self.bbox_y_var.set(str(y))
        self.bbox_w_var.set(str(w))
        self.bbox_h_var.set(str(h))
        fill_pct = min(self.amplitude_var.get() / 200.0, 1.0) * 100
        self.bbox_info_label.configure(
            text=f"Area: {w} x {h} at ({x}, {y})  —  Amplitude slider = {fill_pct:.0f}% fill",
            text_color=COL_TEAL
        )
        self.bbox_coords_frame.pack(fill="x", pady=(0, 8))

    def _clear_bbox(self):
        self.engine.bbox = None
        self.bbox_info_label.configure(
            text="No bounding box set (free movement)",
            text_color=COL_SUBTEXT
        )
        self.bbox_coords_frame.pack_forget()

    def _apply_manual_bbox(self):
        try:
            x = int(self.bbox_x_var.get())
            y = int(self.bbox_y_var.get())
            w = int(self.bbox_w_var.get())
            h = int(self.bbox_h_var.get())
            if w > 0 and h > 0:
                self._set_bbox((x, y, w, h))
        except (ValueError, tk.TclError):
            pass

    # ── Preview animation ─────────────────────────────────────────────────

    def _tick_preview(self):
        canvas = self.preview_canvas
        pw, ph = 370, 120
        cx, cy = pw // 2, ph // 2
        canvas.delete("all")

        # Draw crosshair
        canvas.create_line(cx, 0, cx, ph, fill=COL_SURFACE1, dash=(2, 4))
        canvas.create_line(0, cy, pw, cy, fill=COL_SURFACE1, dash=(2, 4))

        pattern_func = PATTERN_FUNCS.get(self.pattern_var.get(), pattern_circle)
        amp = self.amplitude_var.get()
        bbox = self.engine.bbox

        if bbox:
            bx, by, bw, bh = bbox
            # Preview: the box fills most of the canvas, preserving aspect ratio
            max_hw, max_hh = pw / 2 - 10, ph / 2 - 10
            aspect = bw / max(bh, 1)
            if aspect > max_hw / max_hh:
                box_hw = max_hw
                box_hh = max_hw / aspect
            else:
                box_hh = max_hh
                box_hw = max_hh * aspect

            # Draw the box boundary
            canvas.create_rectangle(
                cx - box_hw, cy - box_hh, cx + box_hw, cy + box_hh,
                outline=COL_TEAL, width=2, dash=(4, 3)
            )

            # Pattern fills the box proportionally (amplitude = fill %)
            fill = min(amp / 200.0, 1.0)
            points = []
            for i in range(80):
                t = self._preview_t - (80 - i) * 0.05 * max(self.speed_var.get(), 1)
                raw_dx, raw_dy = pattern_func(t, 1.0)
                px = cx + raw_dx * box_hw * fill
                py = cy + raw_dy * box_hh * fill
                # Clamp to box
                px = max(cx - box_hw, min(cx + box_hw, px))
                py = max(cy - box_hh, min(cy + box_hh, py))
                points.append((px, py))
        else:
            # No bbox: scale so the pattern fits the canvas nicely
            scale = min(pw, ph) / 2.5 / max(amp, 1) * amp / 100
            points = []
            for i in range(80):
                t = self._preview_t - (80 - i) * 0.05 * max(self.speed_var.get(), 1)
                dx, dy = pattern_func(t, amp * scale)
                points.append((cx + dx, cy + dy))

        # Draw trail with gradient
        for i in range(1, len(points)):
            alpha = i / len(points)
            r = int(137 + (166 - 137) * alpha)
            g = int(180 + (227 - 180) * alpha)
            b = int(250 + (161 - 250) * alpha)
            color = f"#{r:02x}{g:02x}{b:02x}"
            canvas.create_line(points[i-1][0], points[i-1][1], points[i][0], points[i][1],
                               fill=color, width=2)

        # Draw head dot
        if points:
            lx, ly = points[-1]
            canvas.create_oval(lx - 5, ly - 5, lx + 5, ly + 5, fill=COL_GREEN, outline="")

        self._preview_t += 0.05 * max(self.speed_var.get(), 1)
        self.root.after(33, self._tick_preview)  # ~30 fps

    # ── Timer display ─────────────────────────────────────────────────────

    def _tick_timer(self):
        if self.engine.active:
            secs = int(self.engine.elapsed_seconds())
            m, s = divmod(secs, 60)
            h, m = divmod(m, 60)
            if h > 0:
                self.timer_label.configure(text=f"Running: {h}h {m:02d}m {s:02d}s")
            else:
                self.timer_label.configure(text=f"Running: {m}m {s:02d}s")
        else:
            self.timer_label.configure(text="")
        self.root.after(1000, self._tick_timer)

    # ── Toggle ────────────────────────────────────────────────────────────

    def _toggle(self):
        self._update_engine()
        self.engine.toggle()

    def _on_status_change(self, active: bool):
        def _update():
            if active:
                self.status_label.configure(text="ACTIVE", text_color=COL_GREEN)
                self.toggle_btn.configure(
                    text=f"Stop  ({self.hotkey_name})",
                    fg_color=COL_RED, hover_color="#e07080"
                )
                self._update_tray_icon(True)
            else:
                self.status_label.configure(text="INACTIVE", text_color=COL_RED)
                self.toggle_btn.configure(
                    text=f"Start  ({self.hotkey_name})",
                    fg_color=COL_GREEN, hover_color="#81d694"
                )
                self._update_tray_icon(False)
        self.root.after(0, _update)

    # ── Hotkey listener ───────────────────────────────────────────────────

    def _start_hotkey_listener(self):
        def on_press(key):
            if self._recording_hotkey:
                self._finish_hotkey_record(key)
                return
            if key == self.hotkey:
                self.root.after(0, self._toggle)

        self._kb_listener = KeyboardListener(on_press=on_press)
        self._kb_listener.daemon = True
        self._kb_listener.start()

    def _start_hotkey_record(self):
        self._recording_hotkey = True
        self.hotkey_btn.configure(text="Press key...")
        self.hotkey_display.configure(text="...", text_color=COL_YELLOW)

    def _finish_hotkey_record(self, key):
        self._recording_hotkey = False
        self.hotkey = key
        if isinstance(key, Key):
            name = key.name.upper().replace("_", " ")
        elif isinstance(key, KeyCode) and key.char:
            name = key.char.upper()
        else:
            name = str(key).upper()
        self.hotkey_name = name
        self.root.after(0, lambda: self._apply_hotkey_display(name))

    def _apply_hotkey_display(self, name):
        self.hotkey_display.configure(text=name, text_color=COL_GREEN)
        self.hotkey_btn.configure(text="Change")
        if self.engine.active:
            self.toggle_btn.configure(text=f"Stop  ({name})")
        else:
            self.toggle_btn.configure(text=f"Start  ({name})")

    # ── System tray ───────────────────────────────────────────────────────

    def _minimize_to_tray(self):
        self.root.withdraw()
        color = COL_GREEN if self.engine.active else COL_RED
        menu = pystray.Menu(
            pystray.MenuItem("Show", self._restore_from_tray, default=True),
            pystray.MenuItem("Toggle", lambda: self.root.after(0, self._toggle)),
            pystray.MenuItem("Quit", self._quit_from_tray),
        )
        self.tray_icon = pystray.Icon("MouseWiggler", create_tray_icon(color), "Mouse Wiggler", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _restore_from_tray(self, *_):
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        self.root.after(0, self.root.deiconify)

    def _quit_from_tray(self, *_):
        self.engine.stop()
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.after(0, self.root.destroy)

    def _update_tray_icon(self, active: bool):
        if self.tray_icon:
            self.tray_icon.icon = create_tray_icon(COL_GREEN if active else COL_RED)

    def _on_close(self):
        self.engine.stop()
        prevent_sleep(False)
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = WigglerApp()
    app.run()
