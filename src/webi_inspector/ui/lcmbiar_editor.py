"""LCMBIAR / WID içerik görüntüleyici-düzenleyici.

Bir .lcmbiar (veya .biar/.wid) arşivinin içindeki akışları listeler; seçilen
raporu dışa aktarmayı ve arşivden rapor ÇIKARMAYI (silip yeniden paketleme)
sağlar. Amaç: büyük bir arşivden istenmeyen raporları ayıklayıp daha küçük bir
arşiv üretebilmek.

Not: Arşiv İÇERİĞİ (rapor tanımı) düzenlenmez — WebI belge biçimi SAP'ye özgü
ikili bir yapıdır ve elle değiştirmek raporu bozar. Bu yüzden burada yalnızca
güvenli işlemler sunulur: listeleme, dışa çıkarma, arşivden çıkarma.
"""

from __future__ import annotations

import io
import os
import shutil
import tkinter as tk
import zipfile
from tkinter import filedialog, messagebox, ttk

from ..parser import wid as wid_parser
from .i18n import t


def open_editor(master, app=None):
    """Düzenleyici penceresini açar."""
    path = filedialog.askopenfilename(
        title=t("ed.pick"),
        filetypes=[("LCMBIAR / BIAR / WID", "*.lcmbiar *.biar *.wid"),
                   (t("dlg.all_files"), "*.*")])
    if not path:
        return
    if not zipfile.is_zipfile(path):
        messagebox.showerror(t("ed.title"), t("ed.not_zip"))
        return
    _EditorWindow(master, path, app)


class _EditorWindow(tk.Toplevel):
    def __init__(self, master, path: str, app=None):
        super().__init__(master)
        self.path = path
        self.app = app
        self.title(t("ed.title") + " — " + os.path.basename(path))
        self.geometry("980x620")
        self.transient(master)

        top = ttk.Frame(self, padding=(12, 10))
        top.pack(fill="x")
        ttk.Label(top, text=path, font=("Segoe UI Semibold", 9)).pack(side="left")

        info = ttk.Frame(self, padding=(12, 0))
        info.pack(fill="x")
        self.info_var = tk.StringVar(value=t("ed.reading"))
        ttk.Label(info, textvariable=self.info_var,
                  style="Muted.TLabel").pack(side="left")

        # İçerik listesi
        body = ttk.Frame(self, padding=(12, 8))
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        cols = ("kind", "size", "entry")
        self.tv = ttk.Treeview(body, columns=cols, show="headings",
                               selectmode="extended")
        for c, title, w in (("kind", t("ed.col_kind"), 90),
                            ("size", t("ed.col_size"), 90),
                            ("entry", t("ed.col_entry"), 620)):
            self.tv.heading(c, text=title)
            self.tv.column(c, width=w, anchor="w" if c == "entry" else "e")
        vs = ttk.Scrollbar(body, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=vs.set)
        self.tv.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")

        bar = ttk.Frame(self, padding=(12, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text=t("ed.extract"),
                   command=self._extract).pack(side="left")
        ttk.Button(bar, text=t("ed.remove"),
                   command=self._remove).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text=t("common.close"), command=self.destroy).pack(side="right")

        self.entries: dict[str, str] = {}
        self._load()

    # ------------------------------------------------------------------ yükle
    def _load(self):
        self.tv.delete(*self.tv.get_children())
        self.entries.clear()
        wid_count = 0
        try:
            with zipfile.ZipFile(self.path) as z:
                for n in z.namelist():
                    if n.endswith("/"):
                        continue
                    try:
                        blob = z.read(n)
                    except Exception:
                        continue
                    kind = t("ed.kind_other")
                    if wid_parser.is_wid_bytes(blob):
                        kind = t("ed.kind_webi")
                        wid_count += 1
                    elif zipfile.is_zipfile(io.BytesIO(blob)):
                        kind = t("ed.kind_inner")
                    elif n.endswith(".xml"):
                        kind = t("ed.kind_xml")
                    elif n.endswith(".properties"):
                        kind = t("ed.kind_props")
                    item = self.tv.insert("", "end",
                                          values=(kind, f"{len(blob):,}", n))
                    self.entries[item] = n
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("ed.title"), t("ed.read_failed") + "\n" + str(exc))
            return
        self.info_var.set(
            f"{len(self.entries)} {t('ed.items')} · {wid_count} {t('ed.webi_reports')} · "
            f"{os.path.getsize(self.path):,}"
            + ("   " + t("ed.inner_hint") if wid_count == 0 else ""))

    # ---------------------------------------------------------------- işlemler
    def _selected(self) -> list[str]:
        return [self.entries[i] for i in self.tv.selection() if i in self.entries]

    def _extract(self):
        sel = self._selected()
        if not sel:
            messagebox.showinfo(t("ed.title"), t("ed.select_first"))
            return
        outdir = filedialog.askdirectory(title=t("ed.pick_outdir"))
        if not outdir:
            return
        n = 0
        try:
            with zipfile.ZipFile(self.path) as z:
                for entry in sel:
                    data = z.read(entry)
                    name = os.path.basename(entry) or entry.replace("/", "_")
                    with open(os.path.join(outdir, name), "wb") as f:
                        f.write(data)
                    n += 1
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("ed.title"), t("ed.extract_failed") + "\n" + str(exc))
            return
        messagebox.showinfo(t("ed.title"), str(n) + " " + t("ed.extracted") + "\n" + outdir)

    def _remove(self):
        sel = set(self._selected())
        if not sel:
            messagebox.showinfo(t("ed.title"), t("ed.select_remove"))
            return
        if not messagebox.askyesno(
                t("ed.title"), str(len(sel)) + " " + t("ed.remove_confirm")):
            return
        tmp = self.path + ".tmp"
        try:
            with zipfile.ZipFile(self.path) as src, \
                 zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
                for n in src.namelist():
                    if n in sel:
                        continue
                    dst.writestr(src.getinfo(n), src.read(n))
            shutil.copy2(self.path, self.path + ".bak")
            os.replace(tmp, self.path)
        except Exception as exc:  # noqa: BLE001
            try:
                os.remove(tmp)
            except OSError:
                pass
            messagebox.showerror(t("ed.title"), t("ed.remove_failed") + "\n" + str(exc))
            return
        messagebox.showinfo(t("ed.title"), str(len(sel)) + " " + t("ed.removed")
                            + " " + os.path.basename(self.path) + ".bak")
        self._load()
