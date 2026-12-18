"""Üst özet şeridi ve alt durum çubuğu.

SummaryStrip — analiz istatistiklerini eşit hücrelerde canlı gösterir.
StatusBar    — durum metni + ilerleme çubuğu + sayaç, üstünde kırmızı hata şeridi.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme as th

# (anahtar, etiket)
CELLS = [
    ("reports", "Rapor"), ("queries", "Sorgu"), ("universes", "Universe"),
    ("objects", "Nesne"), ("dimensions", "Dimension"), ("measures", "Measure"),
    ("filters", "Etkin filtre"),
]


class SummaryStrip(tk.Frame):
    def __init__(self, master):
        super().__init__(master, bg=th.BG)
        th.hairline(self).pack(fill="x", side="bottom")
        body = tk.Frame(self, bg=th.BG)
        body.pack(fill="x")
        self._vals: dict[str, tk.Label] = {}
        for i, (key, label) in enumerate(CELLS):
            cell = tk.Frame(body, bg=th.BG)
            cell.grid(row=0, column=i, sticky="nsew")
            body.columnconfigure(i, weight=1, uniform="stat")
            tk.Label(cell, text=label.upper(), bg=th.BG, fg=th.NEUTRAL_600,
                     font=th.f_label(8), anchor="w").pack(
                fill="x", padx=th.SP_4, pady=(th.SP_3, 0))
            fg = th.MEASURE_FG if key == "measures" else (
                th.ACCENT_700 if key == "filters" else th.TEXT)
            val = tk.Label(cell, text="—", bg=th.BG, fg=fg, font=th.f_head(17),
                           anchor="w")
            val.pack(fill="x", padx=th.SP_4, pady=(0, th.SP_3))
            self._vals[key] = val
            if i < len(CELLS) - 1:
                tk.Frame(cell, bg=th.DIVIDER, width=1).place(
                    relx=1.0, rely=0, relheight=1.0, anchor="ne")

    def update_values(self, **kwargs):
        for key, val in kwargs.items():
            if key in self._vals:
                self._vals[key].configure(text="—" if val in (None, "") else str(val))

    def clear(self):
        for lbl in self._vals.values():
            lbl.configure(text="—")


class StatusBar(tk.Frame):
    """set_status(text, done, total) · show_error(msg) · clear_error()"""

    def __init__(self, master):
        super().__init__(master, bg=th.BG)

        self.err = tk.Frame(self, bg=th.DANGER)
        self.err_label = tk.Label(self.err, text="", bg=th.DANGER, fg="#ffffff",
                                  font=th.f_body(9), anchor="w",
                                  padx=th.SP_6, pady=th.SP_2)
        self.err_label.pack(side="left", fill="x", expand=True)
        close = tk.Label(self.err, text="KAPAT", bg=th.DANGER, fg="#ffffff",
                         font=th.f_label(8), padx=th.SP_4, cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.clear_error())

        th.hairline(self).pack(fill="x")
        bar = tk.Frame(self, bg=th.NEUTRAL_200)
        bar.pack(fill="x")
        self.text = tk.Label(bar, text="", bg=th.NEUTRAL_200, fg=th.NEUTRAL_800,
                             font=th.f_body(9), anchor="w",
                             padx=th.SP_6, pady=th.SP_2)
        self.text.pack(side="left")
        self.prog = ttk.Progressbar(bar, mode="determinate", length=220,
                                    maximum=100, value=0)
        self.prog.pack(side="left", padx=th.SP_4)
        self.count = tk.Label(bar, text="", bg=th.NEUTRAL_200, fg=th.NEUTRAL_700,
                              font=th.f_body(9))
        self.count.pack(side="left")
        self.right = tk.Label(bar, text="", bg=th.NEUTRAL_200, fg=th.NEUTRAL_700,
                              font=th.f_body(9), padx=th.SP_6)
        self.right.pack(side="right")

    def set_status(self, text: str, done: int | None = None,
                   total: int | None = None, right: str = ""):
        self.text.configure(text=text)
        if total:
            self.prog.configure(maximum=total, value=done or 0)
            self.count.configure(text=f"{done or 0} / {total}")
        elif done is None:
            self.count.configure(text="")
        self.right.configure(text=right)

    def set_progress(self, done: int, total: int, right: str = ""):
        self.set_status(self.text.cget("text"), done, total, right)

    def done(self, text: str, right: str = ""):
        self.prog.configure(maximum=100, value=100)
        self.count.configure(text="")
        self.text.configure(text=text)
        self.right.configure(text=right)

    def reset(self, text: str = ""):
        self.prog.configure(value=0)
        self.count.configure(text="")
        self.text.configure(text=text)

    def show_error(self, msg: str):
        self.err_label.configure(text=msg)
        if not self.err.winfo_manager():
            self.err.pack(fill="x", side="top", before=self.winfo_children()[1])

    def clear_error(self):
        if self.err.winfo_manager():
            self.err.pack_forget()
