"""Sol kenar çubuğu — gruplu gezinme (gizli sekme şeridinin yerine).

`app.py` içindeki `v_page` StringVar'ı sürer; Görünüm menüsü ve kenar çubuğu
aynı durumu paylaşır. Satırlar `tk.Frame`+`Label` ile çizilir (ttk butonlarında
sol vurgu şeridi yapılamıyor).
"""

from __future__ import annotations

import tkinter as tk

from . import theme as th
from .i18n import t

WIDTH = 246

# (grup başlığı, [(sayfa anahtarı, etiket)])
def groups():
    """Dile göre kurulur — dil değişince arayüz yeniden kurulduğu için yeterli."""
    return [
        (t("nav.start"), [("home", t("menu.view.home"))]),
        (t("nav.analysis"), [("objects", t("menu.view.objects")),
                             ("tree", t("menu.view.tree")),
                             ("universe", t("menu.view.universe")),
                             ("universes", t("uni.list_title")),
                             ("schema", t("menu.view.schema")),
                             ("df", t("tab.df").strip()),
                             ("impact", t("menu.view.impact"))]),
        (t("nav.source"), [("conn", t("page.conn")),
                           ("cms", t("page.cms")),
                           ("restore", t("page.restore"))]),
        (t("nav.record"), [("notes", t("page.notes"))]),
    ]


class Sidebar(tk.Frame):
    """on_select(key) çağırır; set_active(key) ve set_count(key, n) ile beslenir."""

    def __init__(self, master, on_select, on_settings=None):
        super().__init__(master, bg=th.BG, width=WIDTH)
        self.pack_propagate(False)
        self._on_select = on_select
        self._rows: dict[str, dict] = {}
        self._active: str | None = None

        brand = tk.Frame(self, bg=th.BG)
        brand.pack(fill="x", padx=th.SP_6, pady=(th.SP_6, th.SP_4))
        tk.Label(brand, text=t("app.title").upper().replace(" ", "\n", 1),
                 bg=th.BG, fg=th.TEXT,
                 font=th.f_head(17), justify="left", anchor="w").pack(anchor="w")
        tk.Label(brand, text=t("nav.brand_sub").upper(), bg=th.BG, fg=th.NEUTRAL_600,
                 font=th.f_label(8), anchor="w").pack(anchor="w", pady=(th.SP_1, 0))
        th.hairline(self).pack(fill="x")

        body = tk.Frame(self, bg=th.BG)
        body.pack(fill="both", expand=True, pady=th.SP_3)
        for title, items in groups():
            tk.Label(body, text=title.upper(), bg=th.BG, fg=th.NEUTRAL_600,
                     font=th.f_label(8), anchor="w").pack(
                fill="x", padx=th.SP_6, pady=(th.SP_2, th.SP_1))
            for key, label in items:
                self._add_row(body, key, label)

        th.hairline(self).pack(fill="x")
        foot = tk.Frame(self, bg=th.BG)
        foot.pack(fill="x", padx=th.SP_6, pady=th.SP_3)
        st = tk.Label(foot, text=t("menu.settings"), bg=th.BG, fg=th.NEUTRAL_700,
                      font=th.f_body(10), cursor="hand2", anchor="w")
        st.pack(anchor="w")
        if on_settings:
            st.bind("<Button-1>", lambda _e: on_settings())
            st.bind("<Enter>", lambda _e: st.configure(fg=th.ACCENT_700))
            st.bind("<Leave>", lambda _e: st.configure(fg=th.NEUTRAL_700))

    # ------------------------------------------------------------------ satır
    def _add_row(self, parent, key: str, label: str):
        row = tk.Frame(parent, bg=th.BG, cursor="hand2")
        row.pack(fill="x")
        bar = tk.Frame(row, bg=th.BG, width=3)
        bar.pack(side="left", fill="y")
        lbl = tk.Label(row, text=label, bg=th.BG, fg=th.TEXT, font=th.f_body(10),
                       anchor="w", padx=th.SP_4, pady=th.SP_2)
        lbl.pack(side="left", fill="x", expand=True)
        cnt = tk.Label(row, text="", bg=th.BG, fg=th.NEUTRAL_600,
                       font=th.f_body(9), padx=th.SP_4)
        cnt.pack(side="right")

        self._rows[key] = {"row": row, "bar": bar, "label": lbl, "count": cnt}

        def enter(_e=None):
            if self._active != key:
                self._paint(key, th.ACCENT_100, th.BG, th.TEXT)

        def leave(_e=None):
            if self._active != key:
                self._paint(key, th.BG, th.BG, th.TEXT)

        for w in (row, bar, lbl, cnt):
            w.bind("<Button-1>", lambda _e, k=key: self._on_select(k))
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)

    def _paint(self, key: str, bg: str, bar: str, fg: str):
        r = self._rows[key]
        r["row"].configure(bg=bg)
        r["bar"].configure(bg=bar)
        r["label"].configure(bg=bg, fg=fg)
        r["count"].configure(bg=bg)

    # ------------------------------------------------------------------- API
    def set_active(self, key: str):
        if key not in self._rows:
            return
        self._active = key
        for k in self._rows:
            if k == key:
                self._paint(k, th.ACCENT_100, th.ACCENT, th.ACCENT_900)
                self._rows[k]["label"].configure(font=th.f_body(10, "bold"))
            else:
                self._paint(k, th.BG, th.BG, th.TEXT)
                self._rows[k]["label"].configure(font=th.f_body(10))

    def set_count(self, key: str, value):
        if key in self._rows:
            self._rows[key]["count"].configure(
                text="" if value in (None, 0, "") else str(value))
