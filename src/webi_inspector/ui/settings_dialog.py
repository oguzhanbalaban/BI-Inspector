"""Ayarlar penceresi — SAP/Java dosya yollarının elle tanımlanması.

Otomatik arama başarısız olduğunda (ör. BOE farklı bir sürücüde kurulu) burada
girilen yollar kullanılır. Her satırda 'Bul' ile mevcut otomatik tespit
sonucunu görebilir, 'Gözat' ile elle seçebilirsiniz.
"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..parser import settings as st
from .i18n import t


def open_settings(master, on_saved=None):
    _SettingsWindow(master, on_saved)


class _SettingsWindow(tk.Toplevel):
    def __init__(self, master, on_saved=None):
        super().__init__(master)
        self.on_saved = on_saved
        self.title(t("set.title"))
        self.geometry("900x520")
        self.transient(master)
        self.resizable(True, True)

        cur = st.load()

        head = ttk.Frame(self, padding=(16, 14, 16, 6))
        head.pack(fill="x")
        ttk.Label(head, text=t("set.header"),
                  font=("Segoe UI Semibold", 11)).pack(anchor="w")
        ttk.Label(head, style="Muted.TLabel", justify="left",
                  text=t("set.hint") + "\n" + t("set.saved_to") + " "
                       + st.settings_path()).pack(
            anchor="w", pady=(2, 0))

        body = ttk.Frame(self, padding=(16, 8))
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        self.vars: dict[str, tk.StringVar] = {}
        self.status: dict[str, ttk.Label] = {}
        for r, (key, _lbl, _dsc, kind) in enumerate(st.PATH_KEYS):
            label = t("path." + key + ".label")
            desc = t("path." + key + ".desc")
            ttk.Label(body, text=label,
                      font=("Segoe UI Semibold", 9)).grid(
                row=r * 3, column=0, sticky="w", pady=(8, 0))
            var = tk.StringVar(value=cur.get(key, ""))
            self.vars[key] = var
            ttk.Entry(body, textvariable=var).grid(
                row=r * 3, column=1, sticky="ew", padx=(10, 6), pady=(8, 0))
            btns = ttk.Frame(body)
            btns.grid(row=r * 3, column=2, sticky="w", pady=(8, 0))
            ttk.Button(btns, text=t("common.browse"),
                       command=lambda k=key, kd=kind: self._browse(k, kd)).pack(side="left")
            ttk.Button(btns, text=t("set.autodetect"),
                       command=lambda k=key: self._detect(k)).pack(side="left", padx=(4, 0))
            ttk.Label(body, text=desc, style="Muted.TLabel").grid(
                row=r * 3 + 1, column=1, columnspan=2, sticky="w", padx=(10, 0))
            lbl = ttk.Label(body, text="", style="Muted.TLabel")
            lbl.grid(row=r * 3 + 2, column=1, columnspan=2, sticky="w", padx=(10, 0))
            self.status[key] = lbl

        bar = ttk.Frame(self, padding=(16, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text=t("common.save"), style="Accent.TButton",
                   command=self._save).pack(side="right")
        ttk.Button(bar, text=t("common.cancel"), command=self.destroy).pack(side="right", padx=(0, 6))
        ttk.Button(bar, text=t("set.clear_all"),
                   command=self._clear_all).pack(side="left")
        ttk.Button(bar, text=t("set.refresh"),
                   command=self._refresh_status).pack(side="left", padx=(6, 0))

        self._refresh_status()

    # ------------------------------------------------------------- yardımcılar
    def _browse(self, key: str, kind: str):
        if kind == "dir":
            p = filedialog.askdirectory(title=t("set.pick_dir"), parent=self)
        else:
            p = filedialog.askopenfilename(title=t("set.pick_file"), parent=self)
        if p:
            self.vars[key].set(os.path.normpath(p))
            self._refresh_status()

    def _detect(self, key: str):
        """Bu ayar boşken uygulamanın bulacağı değeri gösterir/doldurur."""
        from ..parser import cms_download as cms
        found = {
            "lcm_cli": cms.find_lcm_cli,
            "java_exe": cms.find_java,
            "boe_java_lib": cms.find_boe_lib,
            "boe_home": lambda: (cms.boe_roots() or [None])[0],
            "export_dir": lambda: None,
        }.get(key, lambda: None)()
        if found:
            self.vars[key].set(found)
            self._refresh_status()
        else:
            messagebox.showinfo(t("menu.settings"),
                                t("set.not_detected"),
                                parent=self)

    def _clear_all(self):
        for v in self.vars.values():
            v.set("")
        self._refresh_status()

    def _refresh_status(self):
        for key, var in self.vars.items():
            p = var.get().strip()
            if not p:
                self.status[key].configure(text=t("set.empty"),
                                           foreground="#7b8794")
            elif os.path.exists(p):
                self.status[key].configure(text=t("set.found"), foreground="#2f6b45")
            else:
                self.status[key].configure(text=t("set.not_found"),
                                           foreground="#b3261e")

    def _save(self):
        data = st.load().copy()
        missing = []
        for key, var in self.vars.items():
            p = var.get().strip()
            if p:
                data[key] = p
                if not os.path.exists(p):
                    missing.append(f"{key}: {p}")
            else:
                data.pop(key, None)
        if missing and not messagebox.askyesno(
                t("menu.settings"),
                t("set.missing_confirm") + "\n\n" + "\n".join(missing)
                + "\n\n" + t("set.save_anyway"), parent=self):
            return
        ok, info = st.save(data)
        if not ok:
            messagebox.showerror(t("menu.settings"),
                                 t("set.save_failed") + "\n" + info, parent=self)
            return
        if self.on_saved:
            self.on_saved()
        messagebox.showinfo(t("menu.settings"),
                            t("set.saved") + "\n" + info, parent=self)
        self.destroy()
