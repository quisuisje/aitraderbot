"""
AITraderBot Professional — Desktop Kontrol Uygulamasi
Tum bot kontrolu tek pencereden yapilir.
"""
from __future__ import annotations

import queue
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

from bot.gui_process import (
    ManagedProcess,
    app_root,
    build_mode_command,
    env_file_path,
    read_env_file,
    write_env_file,
)
from bot.gui_schema import C, SETTINGS_SECTIONS, all_settings


APP_TITLE = "AITraderBot Professional"
APP_VERSION = "2.0.0"


class AITraderApp(tk.Tk):
    """Bot kontrol merkezi ana penceresi."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_TITLE} v{APP_VERSION}")
        self.geometry("1180x760")
        self.minsize(960, 620)
        self.configure(bg=C["bg"])

        self._log_queue: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._bot = ManagedProcess("BOT", self._log_queue)
        self._web = ManagedProcess("WEB", self._log_queue)

        # env_key -> (widget, wtype)
        self._setting_widgets: dict[str, tuple[tk.Widget, str]] = {}

        self._setup_styles()
        self._build_ui()

        # Periyodik isler
        self.after(150, self._drain_log_queue)
        self.after(500, self._periodic_status)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._load_settings_to_widgets)
        self._log("GUI", "AITraderBot kontrol merkezi hazir.")

    # ───────────────────────── Styles ──────────────────────────
    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TNotebook", background=C["bg"], borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=C["bg3"],
            foreground=C["muted"],
            padding=[18, 9],
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", C["bg2"])],
            foreground=[("selected", C["accent2"])],
        )
        style.configure("TFrame", background=C["bg"])
        style.configure("Card.TFrame", background=C["card"])
        style.configure(
            "TSeparator",
            background=C["border"],
        )

    # ───────────────────────── UI build ─────────────────────────
    def _build_ui(self) -> None:
        self._build_header()
        self._build_controls()
        self._build_status_bar()
        self._build_notebook()
        self._build_footer()

    def _build_header(self) -> None:
        hdr = tk.Frame(self, bg=C["bg"])
        hdr.pack(fill="x", padx=16, pady=(12, 0))

        left = tk.Frame(hdr, bg=C["bg"])
        left.pack(side="left")
        tk.Label(
            left,
            text=f"AITraderBot",
            bg=C["bg"],
            fg=C["text"],
            font=("Segoe UI", 22, "bold"),
        ).pack(anchor="w")
        tk.Label(
            left,
            text="MetaTrader 5 Bot Kontrol Merkezi — Tum islemler tek pencereden",
            bg=C["bg"],
            fg=C["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w")

        right = tk.Frame(hdr, bg=C["bg"])
        right.pack(side="right")
        self._led = tk.Canvas(
            right, width=16, height=16, bg=C["bg"], highlightthickness=0
        )
        self._led.pack(side="left", padx=(0, 6))
        self._led_id = self._led.create_oval(2, 2, 14, 14, fill=C["red"], outline="")
        self._status_label = tk.Label(
            right,
            text="Bot Durdu",
            bg=C["bg"],
            fg=C["muted"],
            font=("Segoe UI", 11, "bold"),
        )
        self._status_label.pack(side="left")

        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=16, pady=(10, 0))

    def _build_controls(self) -> None:
        bar = tk.Frame(self, bg=C["bg"])
        bar.pack(fill="x", padx=16, pady=10)

        def _btn(parent, text, cmd, bg, fg=C["bg"]):
            return tk.Button(
                parent,
                text=text,
                command=cmd,
                bg=bg,
                fg=fg,
                font=("Segoe UI", 10, "bold"),
                relief="flat",
                padx=14,
                pady=9,
                cursor="hand2",
                activebackground=bg,
                activeforeground=fg,
                borderwidth=0,
            )

        _btn(bar, "  Bot Baslat  ", self._start_bot, C["green"]).pack(
            side="left", padx=(0, 6)
        )
        _btn(bar, "  Bot Durdur  ", self._stop_bot, C["red"], C["text"]).pack(
            side="left", padx=6
        )
        _btn(bar, "  Web UI Baslat  ", self._start_web, C["accent"], C["text"]).pack(
            side="left", padx=6
        )
        _btn(bar, "  Web UI Durdur  ", self._stop_web, "#555", C["text"]).pack(
            side="left", padx=6
        )
        _btn(
            bar, "  Tarayicida Ac  ", self._open_browser, C["accent2"]
        ).pack(side="left", padx=6)

        _btn(bar, "  ACIL DURDUR  ", self._emergency_stop, "#8b0000", C["text"]).pack(
            side="right"
        )

    def _build_status_bar(self) -> None:
        bar = tk.Frame(self, bg=C["bg"])
        bar.pack(fill="x", padx=16, pady=(0, 8))

        self._cards: dict[str, tk.Label] = {}
        metrics = [
            ("bot", "Bot Durumu", "Durduruldu", C["red"]),
            ("web", "Web UI", "Kapali", C["muted"]),
            ("mode", "Mod", "---", C["muted"]),
            ("symbol", "Sembol", "---", C["muted"]),
            ("envfile", ".env Dosyasi", "bulunmuyor", C["muted"]),
        ]
        for key, label, default, color in metrics:
            card = tk.Frame(bar, bg=C["card"], bd=0)
            card.pack(side="left", expand=True, fill="x", padx=4)
            tk.Label(
                card,
                text=label.upper(),
                bg=C["card"],
                fg=C["muted"],
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", padx=10, pady=(8, 0))
            val = tk.Label(
                card,
                text=default,
                bg=C["card"],
                fg=color,
                font=("Segoe UI", 13, "bold"),
            )
            val.pack(anchor="w", padx=10, pady=(2, 8))
            self._cards[key] = val

    def _build_notebook(self) -> None:
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        self._nb = nb

        self._build_dashboard_tab(nb)
        self._build_settings_tab(nb)
        self._build_logs_tab(nb)
        self._build_about_tab(nb)

    def _build_footer(self) -> None:
        footer = tk.Frame(self, bg=C["bg2"], height=24)
        footer.pack(fill="x", side="bottom")
        self._footer_text = tk.Label(
            footer,
            text=f".env: {env_file_path()}",
            bg=C["bg2"],
            fg=C["muted"],
            font=("Consolas", 9),
            anchor="w",
        )
        self._footer_text.pack(fill="x", padx=12, pady=4)

    # ───────────────────────── Dashboard Tab ─────────────────────────
    def _build_dashboard_tab(self, nb: ttk.Notebook) -> None:
        frame = tk.Frame(nb, bg=C["bg"])
        nb.add(frame, text="  Dashboard  ")

        left = tk.Frame(frame, bg=C["bg"])
        left.pack(side="left", fill="both", expand=True, padx=(8, 4), pady=8)
        right = tk.Frame(frame, bg=C["bg"])
        right.pack(side="right", fill="both", expand=True, padx=(4, 8), pady=8)

        tk.Label(
            left,
            text="Surec Bilgileri",
            bg=C["bg"],
            fg=C["accent2"],
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        self._proc_info = scrolledtext.ScrolledText(
            left,
            height=11,
            bg=C["bg3"],
            fg=C["text"],
            font=("Consolas", 10),
            relief="flat",
            wrap="word",
            insertbackground=C["text"],
            state="disabled",
            borderwidth=0,
        )
        self._proc_info.pack(fill="both", expand=True)

        tk.Label(
            left,
            text="Son Loglar",
            bg=C["bg"],
            fg=C["accent2"],
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w", pady=(12, 6))

        self._recent_log = scrolledtext.ScrolledText(
            left,
            height=9,
            bg=C["bg3"],
            fg=C["muted"],
            font=("Consolas", 9),
            relief="flat",
            wrap="word",
            insertbackground=C["text"],
            state="disabled",
            borderwidth=0,
        )
        self._recent_log.pack(fill="both", expand=True)

        tk.Label(
            right,
            text="Mevcut .env Yapilandirmasi",
            bg=C["bg"],
            fg=C["accent2"],
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        self._config_summary = scrolledtext.ScrolledText(
            right,
            bg=C["bg3"],
            fg=C["text"],
            font=("Consolas", 9),
            relief="flat",
            wrap="word",
            insertbackground=C["text"],
            state="disabled",
            borderwidth=0,
        )
        self._config_summary.pack(fill="both", expand=True)

        btn_row = tk.Frame(right, bg=C["bg"])
        btn_row.pack(fill="x", pady=(8, 0))
        tk.Button(
            btn_row,
            text="  Yenile  ",
            command=self._refresh_dashboard,
            bg=C["accent"],
            fg=C["text"],
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
            borderwidth=0,
        ).pack(side="left")

        self.after(500, self._refresh_dashboard)

    def _refresh_dashboard(self) -> None:
        # Surec bilgileri
        lines = ["=== SUREC DURUMU ===\n\n"]
        if self._bot.is_running():
            lines.append(f"[+] Bot    : Calisiyor (PID={self._bot.pid()})\n")
        else:
            lines.append("[ ] Bot    : Durduruldu\n")
        if self._web.is_running():
            lines.append(f"[+] Web UI : Calisiyor (PID={self._web.pid()})\n")
        else:
            lines.append("[ ] Web UI : Kapali\n")

        env = read_env_file()
        lines.append("\n=== HIZLI BAKIS ===\n\n")
        lines.append(f"Sembol     : {env.get('BOT_SYMBOL', '?')}\n")
        lines.append(f"Timeframe  : {env.get('BOT_TIMEFRAME', '?')}\n")
        lines.append(f"MT5 Login  : {env.get('MT5_LOGIN', '?')}\n")
        lines.append(f"MT5 Server : {env.get('MT5_SERVER', '?')}\n")
        dry = env.get("BOT_DRY_RUN", "true").lower() in ("1", "true", "yes", "on")
        lines.append(f"Mod        : {'DRY RUN (Simulasyon)' if dry else 'CANLI ISLEM'}\n")
        lines.append(f"Dongu      : {env.get('BOT_LOOP_SECONDS', '?')} sn\n")
        lines.append(f"Web URL    : {env.get('WEB_PUBLIC_URL', '?')}\n")

        self._set_ro_text(self._proc_info, "".join(lines))

        # Yapilandirma ozeti
        summary: list[str] = []
        for section, items in SETTINGS_SECTIONS.items():
            summary.append(f"[ {section} ]\n")
            for key, label, typ, default in items:
                val = env.get(key, default)
                if typ == "pass":
                    val = "******" if val else "(bos)"
                summary.append(f"  {label:<24}: {val}\n")
            summary.append("\n")
        self._set_ro_text(self._config_summary, "".join(summary))

    def _set_ro_text(self, widget: scrolledtext.ScrolledText, content: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.configure(state="disabled")

    # ───────────────────────── Settings Tab ─────────────────────────
    def _build_settings_tab(self, nb: ttk.Notebook) -> None:
        outer = tk.Frame(nb, bg=C["bg"])
        nb.add(outer, text="  Ayarlar  ")

        action = tk.Frame(outer, bg=C["bg"])
        action.pack(fill="x", padx=12, pady=12)

        tk.Button(
            action,
            text="  KAYDET (.env)  ",
            command=self._save_settings,
            bg=C["green"],
            fg=C["bg"],
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            padx=16,
            pady=9,
            cursor="hand2",
            borderwidth=0,
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            action,
            text="  .env'den Yukle  ",
            command=self._load_settings_to_widgets,
            bg=C["accent"],
            fg=C["text"],
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            padx=16,
            pady=9,
            cursor="hand2",
            borderwidth=0,
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            action,
            text="  Varsayilanlara Sifirla  ",
            command=self._reset_settings,
            bg="#555",
            fg=C["text"],
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            padx=16,
            pady=9,
            cursor="hand2",
            borderwidth=0,
        ).pack(side="left")

        self._save_msg = tk.Label(
            action, text="", bg=C["bg"], fg=C["green"], font=("Segoe UI", 10, "bold")
        )
        self._save_msg.pack(side="right", padx=8)

        ttk.Separator(outer, orient="horizontal").pack(fill="x", padx=12)

        # Scrollable area
        container = tk.Frame(outer, bg=C["bg"])
        container.pack(fill="both", expand=True)

        canvas = tk.Canvas(container, bg=C["bg"], highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        content = tk.Frame(canvas, bg=C["bg"])
        win_id = canvas.create_window((0, 0), window=content, anchor="nw")

        def _on_frame(_evt):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas(evt):
            canvas.itemconfig(win_id, width=evt.width)

        content.bind("<Configure>", _on_frame)
        canvas.bind("<Configure>", _on_canvas)

        def _on_wheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _on_wheel)
        canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

        # Sections
        for section_name, items in SETTINGS_SECTIONS.items():
            sec = tk.Frame(content, bg=C["bg2"])
            sec.pack(fill="x", padx=12, pady=(14, 0))
            tk.Label(
                sec,
                text=f"  {section_name}  ",
                bg=C["bg2"],
                fg=C["accent2"],
                font=("Segoe UI", 11, "bold"),
            ).pack(anchor="w", pady=7)

            grid = tk.Frame(content, bg=C["bg"])
            grid.pack(fill="x", padx=12, pady=(2, 4))
            for col in range(3):
                grid.columnconfigure(col, weight=1, uniform="col")

            for idx, (key, label, typ, default) in enumerate(items):
                r, c = divmod(idx, 3)
                cell = tk.Frame(grid, bg=C["bg"])
                cell.grid(row=r, column=c, sticky="ew", padx=6, pady=6)

                tk.Label(
                    cell,
                    text=label,
                    bg=C["bg"],
                    fg=C["muted"],
                    font=("Segoe UI", 9, "bold"),
                    anchor="w",
                ).pack(fill="x")

                if typ == "bool":
                    var = tk.BooleanVar()
                    cb = tk.Checkbutton(
                        cell,
                        text="Etkin",
                        variable=var,
                        bg=C["bg3"],
                        fg=C["text"],
                        selectcolor=C["accent"],
                        activebackground=C["bg3"],
                        activeforeground=C["text"],
                        font=("Segoe UI", 10),
                        relief="flat",
                        anchor="w",
                        padx=8,
                        pady=4,
                        bd=0,
                        highlightthickness=0,
                    )
                    cb.pack(fill="x")
                    self._setting_widgets[key] = (var, "bool")
                else:
                    entry = tk.Entry(
                        cell,
                        bg=C["bg3"],
                        fg=C["text"],
                        insertbackground=C["text"],
                        relief="flat",
                        font=("Consolas", 10),
                        bd=0,
                        highlightthickness=1,
                        highlightbackground=C["border"],
                        highlightcolor=C["accent"],
                    )
                    if typ == "pass":
                        entry.config(show="*")
                    entry.pack(fill="x", ipady=6, ipadx=4)
                    self._setting_widgets[key] = (entry, typ)

        tk.Frame(content, bg=C["bg"], height=20).pack()

    # ───────────────────────── Logs Tab ─────────────────────────
    def _build_logs_tab(self, nb: ttk.Notebook) -> None:
        frame = tk.Frame(nb, bg=C["bg"])
        nb.add(frame, text="  Loglar  ")

        toolbar = tk.Frame(frame, bg=C["bg"])
        toolbar.pack(fill="x", padx=12, pady=10)

        self._autoscroll = tk.BooleanVar(value=True)
        tk.Checkbutton(
            toolbar,
            text="Otomatik kaydir",
            variable=self._autoscroll,
            bg=C["bg"],
            fg=C["text"],
            selectcolor=C["bg2"],
            activebackground=C["bg"],
            activeforeground=C["text"],
            font=("Segoe UI", 10),
        ).pack(side="left")

        tk.Button(
            toolbar,
            text="  Temizle  ",
            command=self._clear_logs,
            bg="#555",
            fg=C["text"],
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
            borderwidth=0,
        ).pack(side="right")

        tk.Button(
            toolbar,
            text="  Dosya Kaydet  ",
            command=self._save_log_to_file,
            bg=C["accent"],
            fg=C["text"],
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
            borderwidth=0,
        ).pack(side="right", padx=8)

        self._log_text = scrolledtext.ScrolledText(
            frame,
            bg=C["dark"],
            fg="#8fc4ff",
            font=("Consolas", 9),
            relief="flat",
            wrap="word",
            insertbackground=C["text"],
            state="disabled",
            borderwidth=0,
        )
        self._log_text.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self._log_text.tag_configure("GUI", foreground=C["accent2"])
        self._log_text.tag_configure("BOT", foreground=C["green"])
        self._log_text.tag_configure("WEB", foreground=C["orange"])
        self._log_text.tag_configure("ERROR", foreground=C["red"])
        self._log_text.tag_configure("WARN", foreground=C["yellow"])

    def _clear_logs(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")
        self._recent_log.configure(state="normal")
        self._recent_log.delete("1.0", "end")
        self._recent_log.configure(state="disabled")

    def _save_log_to_file(self) -> None:
        try:
            from tkinter import filedialog

            path = filedialog.asksaveasfilename(
                defaultextension=".log",
                filetypes=[("Log dosyalari", "*.log"), ("Tum dosyalar", "*.*")],
                initialfile="aitraderbot.log",
            )
            if not path:
                return
            content = self._log_text.get("1.0", "end")
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            self._log("GUI", f"Loglar dosyaya kaydedildi: {path}")
        except Exception as e:
            self._log("ERROR", f"Log kaydetme hatasi: {e}")

    # ───────────────────────── About Tab ─────────────────────────
    def _build_about_tab(self, nb: ttk.Notebook) -> None:
        frame = tk.Frame(nb, bg=C["bg"])
        nb.add(frame, text="  Hakkinda  ")

        center = tk.Frame(frame, bg=C["bg"])
        center.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            center,
            text="AITraderBot Professional",
            bg=C["bg"],
            fg=C["text"],
            font=("Segoe UI", 26, "bold"),
        ).pack(pady=(0, 4))
        tk.Label(
            center,
            text=f"Versiyon {APP_VERSION}",
            bg=C["bg"],
            fg=C["accent2"],
            font=("Segoe UI", 14),
        ).pack(pady=(0, 16))

        tk.Label(
            center,
            text="MetaTrader 5 uzerinde calisan\nprofesyonel algoritmik trading botu",
            bg=C["bg"],
            fg=C["muted"],
            font=("Segoe UI", 12),
            justify="center",
        ).pack(pady=(0, 22))

        info = [
            ("Platform", "Windows (MT5) + Linux (Gelistirme)"),
            ("Strateji", "EMA50 (M15) + HH/LL (M5) + Renk Donusu (M1)"),
            ("Risk", "ATR Tabanli Dinamik Lot"),
            ("Yonetim", "Break-Even + TP10 Otomatik Kapatma"),
            ("Arayuz", "Desktop GUI + Flask Web + Streamlit"),
        ]
        for label, value in info:
            row = tk.Frame(center, bg=C["bg"])
            row.pack(fill="x", pady=3)
            tk.Label(
                row,
                text=f"{label}:",
                width=12,
                anchor="e",
                bg=C["bg"],
                fg=C["muted"],
                font=("Segoe UI", 11),
            ).pack(side="left")
            tk.Label(
                row,
                text=value,
                anchor="w",
                bg=C["bg"],
                fg=C["text"],
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left", padx=8)

        tk.Label(
            center,
            text="\nPython + MetaTrader5 + tkinter + Flask + Streamlit",
            bg=C["bg"],
            fg=C["border"],
            font=("Segoe UI", 9),
        ).pack(pady=(20, 0))

    # ───────────────────────── Process Control ─────────────────────────
    def _start_bot(self) -> None:
        if self._bot.is_running():
            self._log("GUI", "Bot zaten calisiyor.")
            return
        cmd = build_mode_command("bot")
        self._bot.start(cmd, cwd=app_root())

    def _stop_bot(self) -> None:
        if not self._bot.is_running():
            self._log("GUI", "Bot zaten durdurulmus.")
            return
        self._bot.stop()

    def _start_web(self) -> None:
        if self._web.is_running():
            self._log("GUI", "Web UI zaten calisiyor.")
            return
        cmd = build_mode_command("web")
        self._web.start(cmd, cwd=app_root())

    def _stop_web(self) -> None:
        if not self._web.is_running():
            self._log("GUI", "Web UI zaten durdurulmus.")
            return
        self._web.stop()

    def _emergency_stop(self) -> None:
        if not messagebox.askyesno(
            "ACIL DURDUR",
            "Tum bot ve web arayuz surecleri durdurulacak!\n\n"
            "Devam edilsin mi?",
            icon="warning",
        ):
            return
        self._bot.stop()
        self._web.stop()
        self._log("ERROR", "ACIL DURDUR - Tum surecler sonlandirildi.")

    def _open_browser(self) -> None:
        env = read_env_file()
        url = env.get("WEB_PUBLIC_URL", "http://localhost:8085")
        try:
            webbrowser.open(url)
            self._log("GUI", f"Tarayici acildi: {url}")
        except Exception as e:
            self._log("ERROR", f"Tarayici acilamadi: {e}")

    # ───────────────────────── Log Management ─────────────────────────
    def _drain_log_queue(self) -> None:
        processed = 0
        try:
            while processed < 60:
                item = self._log_queue.get_nowait()
                if isinstance(item, tuple):
                    msg, tag = item
                else:
                    msg, tag = str(item), "GUI"
                self._append_log(msg, tag)
                processed += 1
        except queue.Empty:
            pass
        self.after(150, self._drain_log_queue)

    def _log(self, tag: str, msg: str) -> None:
        self._log_queue.put((msg, tag))

    def _append_log(self, message: str, tag: str = "GUI") -> None:
        msg_upper = message.upper()
        if "ERROR" in msg_upper or "HATA" in msg_upper or "EXCEPT" in msg_upper:
            tag = "ERROR"
        elif "WARN" in msg_upper or "UYARI" in msg_upper:
            tag = "WARN"

        line = message if message.endswith("\n") else message + "\n"

        # Ana log
        w = self._log_text
        w.configure(state="normal")
        w.insert("end", line, tag)
        # Limit
        line_count = int(w.index("end-1c").split(".")[0])
        if line_count > 3000:
            w.delete("1.0", f"{line_count - 2500}.0")
        w.configure(state="disabled")
        if self._autoscroll.get():
            w.see("end")

        # Ozet logu
        try:
            rw = self._recent_log
            rw.configure(state="normal")
            rw.insert("end", line)
            lc = int(rw.index("end-1c").split(".")[0])
            if lc > 25:
                rw.delete("1.0", f"{lc - 20}.0")
            rw.configure(state="disabled")
            rw.see("end")
        except Exception:
            pass

    # ───────────────────────── Settings ─────────────────────────
    def _load_settings_to_widgets(self) -> None:
        env = read_env_file()
        for key, label, typ, default in all_settings():
            if key not in self._setting_widgets:
                continue
            widget, wtype = self._setting_widgets[key]
            val = env.get(key, default)
            if wtype == "bool":
                widget.set(val.strip().lower() in ("1", "true", "yes", "on"))
            else:
                widget.delete(0, "end")
                widget.insert(0, val)
        self._log("GUI", f".env dosyasindan ayarlar yuklendi: {env_file_path()}")
        self._refresh_dashboard()

    def _save_settings(self) -> None:
        values: dict[str, str] = {}
        try:
            for key, label, typ, default in all_settings():
                if key not in self._setting_widgets:
                    continue
                widget, wtype = self._setting_widgets[key]
                if wtype == "bool":
                    values[key] = "true" if widget.get() else "false"
                elif wtype == "int":
                    txt = widget.get().strip()
                    if txt:
                        int(txt)  # validation
                    values[key] = txt
                elif wtype == "float":
                    txt = widget.get().strip()
                    if txt:
                        float(txt)  # validation
                    values[key] = txt
                else:
                    values[key] = widget.get().strip()
        except (ValueError, TypeError) as e:
            self._save_msg.config(text=f"Hata: {e}", fg=C["red"])
            self._log("ERROR", f"Ayar dogrulama hatasi: {e}")
            return

        try:
            write_env_file(values)
            self._save_msg.config(text="Kaydedildi!", fg=C["green"])
            self._log("GUI", f".env dosyasina kaydedildi: {env_file_path()}")
            self.after(3500, lambda: self._save_msg.config(text=""))
            self._refresh_dashboard()
        except Exception as e:
            self._save_msg.config(text=f"Hata: {e}", fg=C["red"])
            self._log("ERROR", f"Kaydetme hatasi: {e}")

    def _reset_settings(self) -> None:
        if not messagebox.askyesno(
            "Sifirla", "Tum ayarlar varsayilan degerlere sifirlansin mi?"
        ):
            return
        for key, label, typ, default in all_settings():
            if key not in self._setting_widgets:
                continue
            widget, wtype = self._setting_widgets[key]
            if wtype == "bool":
                widget.set(default.lower() in ("1", "true", "yes", "on"))
            else:
                widget.delete(0, "end")
                widget.insert(0, default)
        self._log("WARN", "Tum ayarlar varsayilanlara sifirlandi.")

    # ───────────────────────── Periodic Status ─────────────────────────
    def _periodic_status(self) -> None:
        # Bot durumu + LED
        if self._bot.is_running():
            self._cards["bot"].config(text=f"Calisiyor (PID {self._bot.pid()})", fg=C["green"])
            self._led.itemconfig(self._led_id, fill=C["green"])
            self._status_label.config(text="Bot Aktif", fg=C["green"])
        else:
            self._cards["bot"].config(text="Durduruldu", fg=C["red"])
            self._led.itemconfig(self._led_id, fill=C["red"])
            self._status_label.config(text="Bot Durdu", fg=C["muted"])

        if self._web.is_running():
            self._cards["web"].config(text=f"Acik (PID {self._web.pid()})", fg=C["green"])
        else:
            self._cards["web"].config(text="Kapali", fg=C["muted"])

        env = read_env_file()
        dry = env.get("BOT_DRY_RUN", "true").lower() in ("1", "true", "yes", "on")
        self._cards["mode"].config(
            text="DRY RUN" if dry else "CANLI",
            fg=C["yellow"] if dry else C["orange"],
        )
        self._cards["symbol"].config(
            text=env.get("BOT_SYMBOL", "---"), fg=C["accent2"]
        )

        env_path = env_file_path()
        if env_path.exists():
            self._cards["envfile"].config(text="Bulundu", fg=C["green"])
        else:
            self._cards["envfile"].config(text="Yok", fg=C["red"])

        # Surec olumu algila
        for p in (self._bot, self._web):
            if p._proc and p._proc.poll() is not None and p._proc.returncode not in (None, 0):
                pass  # cikti zaten loglandi

        self.after(1500, self._periodic_status)

    # ───────────────────────── Lifecycle ─────────────────────────
    def _on_close(self) -> None:
        running = []
        if self._bot.is_running():
            running.append("Bot")
        if self._web.is_running():
            running.append("Web UI")
        if running:
            if not messagebox.askyesno(
                "Cikis",
                "Su surecler calismaya devam ediyor:\n  - "
                + "\n  - ".join(running)
                + "\n\nKapatilsin ve cikis yapilsin mi?",
            ):
                return
        self._bot.stop()
        self._web.stop()
        self.destroy()


def main() -> None:
    app = AITraderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
