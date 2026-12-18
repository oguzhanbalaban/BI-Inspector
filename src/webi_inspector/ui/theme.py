"""Görsel tema — Industry: çelik mavisi vurgu, açık teknik zemin, kare köşe.

Tüm renk/font/aralık değerleri BURADA durur; `app.py` yalnızca `apply_theme()`
çağırır. Görünümü değiştirmek için tek dosya yeter.

Font: Barlow Condensed (başlık) + Barlow (gövde). Kurumsal makinelerde font
kurulumu genelde yasaktır; bu yüzden ttf dosyaları `ui/assets/fonts/` altına
gömülür ve Windows'ta AddFontResourceExW(FR_PRIVATE) ile YALNIZ bu sürece
yüklenir — kurulum ya da yönetici hakkı gerekmez. Başarısız olursa Segoe UI'ya
düşer, arayüz bozulmaz.
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import font as tkfont, ttk

# --------------------------------------------------------------------- renkler
BG = "#f2f2f3"            # zemin
TEXT = "#1d1f20"          # ana metin
ACCENT = "#5980a6"        # tek vurgu (çelik mavisi)

ACCENT_100 = "#eef6ff"    # açık tint — hover, seçili satır
ACCENT_200 = "#d6ebff"
ACCENT_300 = "#b5d9fd"
ACCENT_400 = "#94bce3"
ACCENT_600 = "#597ea3"    # basılı durum
ACCENT_700 = "#416180"    # vurgu rengiyle metin
ACCENT_800 = "#2c455d"    # tablo başlığı
ACCENT_900 = "#1d2d3d"

NEUTRAL_100 = "#f5f5f8"
NEUTRAL_200 = "#e7e7ea"   # durum çubuğu zemini
NEUTRAL_300 = "#d4d4d7"
NEUTRAL_400 = "#b7b7ba"
NEUTRAL_500 = "#98989b"
NEUTRAL_600 = "#7a7a7d"   # soluk metin
NEUTRAL_700 = "#5d5d60"
NEUTRAL_800 = "#424244"

DIVIDER = "#d5d6d7"       # hairline kenarlık (metnin %16'sı)
DANGER = "#b3261e"        # hata şeridi
OK = "#416180"            # "bulundu" / başarı — palet dışına çıkmaz

# Measure satırları (kullanıcı isteğiyle korunan tek sıcak renk)
MEASURE_BG = "#fdf3e9"
MEASURE_FG = "#8a4b13"
MEASURE_BORDER = "#d3a06a"

# ------------------------------------------------------------------- aralıklar
# Industry ölçeği (0.85×) — piksel değerlerini elle yazmayın, bunları kullanın.
SP_1, SP_2, SP_3, SP_4, SP_6, SP_8 = 3, 7, 10, 14, 20, 27

ROW_HEIGHT = 40           # "ferah" tablo satırı
ROW_HEIGHT_COMPACT = 30

# ---------------------------------------------------------------------- fontlar
FONT_HEADING = "Barlow Condensed"
FONT_BODY = "Barlow"
_FALLBACK_HEADING = "Segoe UI Semibold"
_FALLBACK_BODY = "Segoe UI"

_FONT_FILES = (
    "Barlow-Regular.ttf",
    "Barlow-Medium.ttf",
    "Barlow-SemiBold.ttf",
    "BarlowCondensed-SemiBold.ttf",
    "BarlowCondensed-Bold.ttf",
)


def _assets_dir() -> str:
    """PyInstaller'da _MEIPASS, kaynaktan çalıştırmada paket klasörü."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cand = os.path.join(base, "webi_inspector", "ui", "assets", "fonts")
        if os.path.isdir(cand):
            return cand
        return os.path.join(base, "assets", "fonts")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "assets", "fonts")


def load_bundled_fonts() -> bool:
    """Gömülü ttf'leri bu sürece yükler (kurulum gerekmez). Windows'a özgü."""
    folder = _assets_dir()
    if os.name != "nt" or not os.path.isdir(folder):
        return False
    try:
        import ctypes
        FR_PRIVATE = 0x10
        add = ctypes.windll.gdi32.AddFontResourceExW
        loaded = 0
        for name in _FONT_FILES:
            p = os.path.join(folder, name)
            if os.path.exists(p) and add(ctypes.c_wchar_p(p), FR_PRIVATE, 0):
                loaded += 1
        return loaded > 0
    except Exception:  # noqa: BLE001 — font yüklenemezse tema yine kurulur
        return False


def resolve_fonts(root: tk.Misc) -> tuple[str, str]:
    """(başlık, gövde) — gömülü aile yoksa Segoe UI'ya düşer."""
    load_bundled_fonts()
    try:
        families = set(tkfont.families(root))
    except Exception:  # noqa: BLE001
        families = set()
    heading = FONT_HEADING if FONT_HEADING in families else _FALLBACK_HEADING
    body = FONT_BODY if FONT_BODY in families else _FALLBACK_BODY
    return heading, body


# ---------------------------------------------------------------- simge fontu
# Windows'un kendi simge fontu. 11'de "Segoe Fluent Icons", 10 / Server
# 2016-2019'da "Segoe MDL2 Assets"; kod noktaları büyük ölçüde ortak, o
# yüzden E700-E9FF aralığından seçiyoruz. İkisi de yoksa ICON boş kalır ve
# çağıran taraf yazıya (01, 02 ...) düşer — kutu kutu kare göstermeyiz.
_ICON_ADAYLARI = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
ICON: str = ""


def resolve_icon_font(root: tk.Misc) -> str:
    """Varsa Windows simge fontunun adını verir, yoksa boş dize."""
    try:
        families = set(tkfont.families(root))
    except Exception:  # noqa: BLE001
        return ""
    for ad in _ICON_ADAYLARI:
        if ad in families:
            return ad
    return ""


def f_icon(size: int = 18) -> tuple:
    return (ICON or B, size)


# Sürüm boyunca sabit kalan font demeti (apply_theme doldurur)
H: str = _FALLBACK_HEADING
B: str = _FALLBACK_BODY


def f_body(size: int = 10, weight: str = "normal") -> tuple:
    return (B, size, weight) if weight != "normal" else (B, size)


def f_head(size: int = 16) -> tuple:
    return (H, size, "bold")


def f_label(size: int = 8) -> tuple:
    """Büyük harf, harf aralıklı küçük etiket (Tk'de aralık yok — büyük harf yeter)."""
    return (B, size)


# -------------------------------------------------------------- onay kutusu
# Tk'nin "clam" teması onay kutusunu kendi çiziyor ve ortasına bir ÇARPI
# koyuyor — Windows 95 görünümünün en belirgin kalıntısı. Yerine 16x16
# görüntüler üretip indicator elemanını onlarla değiştiriyoruz. Dış
# bağımlılık yok: PhotoImage'a piksel yazıyoruz.
#
# Tik işareti 3 kat büyük çizilip küçültülüyor (kenar yumuşatma). Zemin
# rengi BİLİNDİĞİ için (seçiliyse ACCENT, değilse beyaz) harmanlama doğru
# çıkıyor; yalnız dışardaki 1 px pay saydam bırakılıyor.
_ONAY_GORUNTU: list = []        # çöp toplayıcı resimleri silmesin diye


def _harman(on: str, arka: str, oran: float) -> str:
    a = (int(on[1:3], 16), int(on[3:5], 16), int(on[5:7], 16))
    b = (int(arka[1:3], 16), int(arka[3:5], 16), int(arka[5:7], 16))
    return "#%02x%02x%02x" % tuple(
        int(round(b[i] + (a[i] - b[i]) * oran)) for i in range(3))


def _onay_resmi(master: tk.Misc, dolgu: str, kenar: str,
                tik: str | None) -> tk.PhotoImage:
    N, K, SS = 16, 3, 3                     # boyut, kenar payı, süper örnekleme
    img = tk.PhotoImage(master=master, width=N, height=N)

    # Tik işaretinin kapsama oranını süper örneklemeyle çıkar.
    kapsam = [[0.0] * N for _ in range(N)]
    if tik:
        # İki kollu tik: (4,8)->(7,11)->(12,5) — 1.6 px kalınlık.
        kollar = (((4.0, 8.5), (6.8, 11.2)), ((6.8, 11.2), (12.0, 5.0)))
        kalin = 1.7 / 2.0
        for sy in range(N * SS):
            for sx in range(N * SS):
                px, py = (sx + 0.5) / SS, (sy + 0.5) / SS
                for (x1, y1), (x2, y2) in kollar:
                    dx, dy = x2 - x1, y2 - y1
                    uzun = dx * dx + dy * dy
                    tt = max(0.0, min(1.0, ((px - x1) * dx +
                                            (py - y1) * dy) / uzun))
                    mx, my = x1 + tt * dx, y1 + tt * dy
                    if (px - mx) ** 2 + (py - my) ** 2 <= kalin * kalin:
                        kapsam[sy // SS][sx // SS] += 1.0 / (SS * SS)
                        break

    satirlar = []
    for y in range(N):
        hucre = []
        for x in range(N):
            if x < K - 2 or y < K - 2 or x > N - (K - 1) or y > N - (K - 1):
                hucre.append(dolgu)         # pay — sonra saydam yapılır
            elif (x in (K - 2, N - (K - 1)) or y in (K - 2, N - (K - 1))):
                hucre.append(kenar)
            else:
                o = min(1.0, kapsam[y][x])
                hucre.append(_harman(tik, dolgu, o) if o > 0 else dolgu)
        satirlar.append("{" + " ".join(hucre) + "}")
    img.put(" ".join(satirlar))

    for y in range(N):                      # payı saydam yap
        for x in range(N):
            if x < K - 2 or y < K - 2 or x > N - (K - 1) or y > N - (K - 1):
                img.transparency_set(x, y, True)
    return img


def _kendi_onay_kutusu(style: ttk.Style, master: tk.Misc) -> None:
    """Çarpılı clam göstergesini kendi 16x16 görüntülerimizle değiştirir."""
    try:
        bos = _onay_resmi(master, "#ffffff", NEUTRAL_400, None)
        uzerinde = _onay_resmi(master, "#ffffff", ACCENT, None)
        secili = _onay_resmi(master, ACCENT, ACCENT, "#ffffff")
        sec_uzerinde = _onay_resmi(master, ACCENT_600, ACCENT_600, "#ffffff")
        sonuk = _onay_resmi(master, NEUTRAL_100, NEUTRAL_300, None)
        sonuk_secili = _onay_resmi(master, NEUTRAL_300, NEUTRAL_300,
                                   NEUTRAL_100)
        _ONAY_GORUNTU.extend((bos, uzerinde, secili, sec_uzerinde, sonuk,
                              sonuk_secili))
        try:
            style.element_create(
                "Industry.Checkbutton.indicator", "image", bos,
                ("disabled", "selected", sonuk_secili),
                ("disabled", sonuk),
                ("active", "selected", sec_uzerinde),
                ("selected", secili),
                ("active", uzerinde),
                border=0, sticky="", padding=0)
        except tk.TclError:
            # Dil değişince tema yeniden kuruluyor; eleman zaten var demektir.
            # Düzeni yine de uygulamalıyız, yoksa çarpılı gösterge geri gelir.
            pass
        style.layout("TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("Industry.Checkbutton.indicator",
                 {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "w",
                                       "children": [
                                           ("Checkbutton.label",
                                            {"sticky": "nswe"})]})]})])
        style.configure("TCheckbutton", padding=(0, 2))
    except tk.TclError:
        pass        # göstergeyi kuramazsak clam'inkiyle devam — çökmeyiz


def _disk_kapsami(N: int, SS: int, cx: float, cy: float, r: float) -> list:
    """Her pikselin dairenin içinde kalan oranı (süper örnekleme)."""
    kap = [[0.0] * N for _ in range(N)]
    r2, birim = r * r, 1.0 / (SS * SS)
    for sy in range(N * SS):
        py = (sy + 0.5) / SS
        for sx in range(N * SS):
            px = (sx + 0.5) / SS
            if (px - cx) ** 2 + (py - cy) ** 2 <= r2:
                kap[sy // SS][sx // SS] += birim
    return kap


def _radyo_resmi(master: tk.Misc, zemin: str, dolgu: str, kenar: str,
                 nokta: str | None) -> tk.PhotoImage:
    """Yuvarlak gösterge. Daire kenarı ZEMİNLE harmanlanarak yumuşatılır."""
    N, SS, c = 16, 4, 8.0
    dis = _disk_kapsami(N, SS, c, c, 7.0)
    ic = _disk_kapsami(N, SS, c, c, 5.7)
    pt = _disk_kapsami(N, SS, c, c, 2.7) if nokta else None
    img = tk.PhotoImage(master=master, width=N, height=N)
    satirlar = []
    for y in range(N):
        hucre = []
        for x in range(N):
            renk = zemin
            if dis[y][x] > 0:
                renk = _harman(kenar, renk, min(1.0, dis[y][x]))
            if ic[y][x] > 0:
                renk = _harman(dolgu, renk, min(1.0, ic[y][x]))
            if pt and pt[y][x] > 0:
                renk = _harman(nokta, renk, min(1.0, pt[y][x]))
            hucre.append(renk)
        satirlar.append("{" + " ".join(hucre) + "}")
    img.put(" ".join(satirlar))
    for y in range(N):
        for x in range(N):
            if dis[y][x] <= 0:
                img.transparency_set(x, y, True)
    return img


def _kendi_radyo(style: ttk.Style, master: tk.Misc) -> None:
    """clam'in yassı radyo göstergesini yumuşatılmış daireyle değiştirir."""
    try:
        bos = _radyo_resmi(master, BG, "#ffffff", NEUTRAL_400, None)
        uzerinde = _radyo_resmi(master, BG, "#ffffff", ACCENT, None)
        secili = _radyo_resmi(master, BG, ACCENT, ACCENT, "#ffffff")
        sec_uzerinde = _radyo_resmi(master, BG, ACCENT_600, ACCENT_600,
                                    "#ffffff")
        sonuk = _radyo_resmi(master, BG, NEUTRAL_100, NEUTRAL_300, None)
        sonuk_secili = _radyo_resmi(master, BG, NEUTRAL_300, NEUTRAL_300,
                                    NEUTRAL_100)
        _ONAY_GORUNTU.extend((bos, uzerinde, secili, sec_uzerinde, sonuk,
                              sonuk_secili))
        try:
            style.element_create(
                "Industry.Radiobutton.indicator", "image", bos,
                ("disabled", "selected", sonuk_secili),
                ("disabled", sonuk),
                ("active", "selected", sec_uzerinde),
                ("selected", secili),
                ("active", uzerinde),
                border=0, sticky="", padding=0)
        except tk.TclError:
            pass
        style.layout("TRadiobutton", [
            ("Radiobutton.padding", {"sticky": "nswe", "children": [
                ("Industry.Radiobutton.indicator",
                 {"side": "left", "sticky": ""}),
                ("Radiobutton.focus", {"side": "left", "sticky": "w",
                                       "children": [
                                           ("Radiobutton.label",
                                            {"sticky": "nswe"})]})]})])
        style.configure("TRadiobutton", padding=(0, 2))
    except tk.TclError:
        pass


# ------------------------------------------------------------------ tema kurulum
def apply_theme(style: ttk.Style, master: tk.Misc) -> None:
    """Tüm ttk stillerini Industry paletine göre kurar."""
    global H, B, ICON
    H, B = resolve_fonts(master)
    ICON = resolve_icon_font(master)

    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    master.configure(bg=BG)

    style.configure("TFrame", background=BG)
    style.configure("Surface.TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT, font=f_body(10))
    style.configure("Muted.TLabel", background=BG, foreground=NEUTRAL_600,
                    font=f_body(9))
    style.configure("Kicker.TLabel", background=BG, foreground=NEUTRAL_600,
                    font=f_label(8))
    style.configure("H1.TLabel", background=BG, foreground=TEXT, font=f_head(22))
    style.configure("H2.TLabel", background=BG, foreground=TEXT, font=f_head(16))
    style.configure("Stat.TLabel", background=BG, foreground=TEXT, font=f_head(17))
    style.configure("StatMeasure.TLabel", background=BG, foreground=MEASURE_FG,
                    font=f_head(17))

    # Butonlar — hepsi kare köşe, hairline kenar; tek dolu nesne birincil buton
    style.configure("TButton", font=f_body(10), padding=(SP_4, SP_2),
                    background=BG, foreground=TEXT, relief="flat",
                    borderwidth=1, bordercolor=DIVIDER, darkcolor=BG,
                    lightcolor=BG, focuscolor=ACCENT)
    style.map("TButton",
              background=[("pressed", ACCENT_200), ("active", ACCENT_100)],
              bordercolor=[("active", ACCENT_400)])

    style.configure("Accent.TButton", font=f_body(10, "bold"),
                    padding=(SP_6, SP_2), background=ACCENT, foreground="#ffffff",
                    bordercolor=ACCENT, darkcolor=ACCENT, lightcolor=ACCENT,
                    relief="flat", borderwidth=1)
    # "disabled" EN BAŞTA olmalı: ttk eşleşen İLK kuralı uygular. Eskiden
    # kapalı durum için hiç kural yoktu, bu yüzden sönük bir vurgu düğmesi
    # (örn. paket seçilmeden "Yükle") tıklanabilir görünüyordu.
    style.map("Accent.TButton",
              background=[("disabled", NEUTRAL_300), ("pressed", ACCENT_700),
                          ("active", ACCENT_600), ("!disabled", ACCENT)],
              foreground=[("disabled", NEUTRAL_600), ("!disabled", "#ffffff")],
              bordercolor=[("disabled", NEUTRAL_300), ("active", ACCENT_600),
                           ("!disabled", ACCENT)],
              darkcolor=[("disabled", NEUTRAL_300)],
              lightcolor=[("disabled", NEUTRAL_300)])

    style.configure("TMenubutton", font=f_body(10), padding=(SP_3, SP_2),
                    background=BG, foreground=TEXT, bordercolor=DIVIDER,
                    relief="flat", arrowcolor=NEUTRAL_600)
    style.map("TMenubutton", background=[("active", ACCENT_100)],
              bordercolor=[("active", ACCENT_400)])

    style.configure("TCheckbutton", background=BG, foreground=TEXT,
                    font=f_body(10), focuscolor=ACCENT)
    style.map("TCheckbutton", background=[("active", BG)],
              indicatorcolor=[("selected", ACCENT)])
    style.configure("TRadiobutton", background=BG, foreground=TEXT,
                    font=f_body(10), focuscolor=ACCENT)
    style.map("TRadiobutton", background=[("active", BG)])
    _kendi_onay_kutusu(style, master)
    _kendi_radyo(style, master)

    # Girdiler — kare, hairline; odakta vurgu kenarı
    for name in ("TEntry", "TCombobox"):
        style.configure(name, fieldbackground=BG, background=BG, foreground=TEXT,
                        bordercolor=DIVIDER, lightcolor=DIVIDER, darkcolor=DIVIDER,
                        insertcolor=TEXT, arrowcolor=NEUTRAL_600, padding=6)
        style.map(name,
                  bordercolor=[("focus", ACCENT)],
                  lightcolor=[("focus", ACCENT)],
                  darkcolor=[("focus", ACCENT)],
                  fieldbackground=[("readonly", BG)])

    # Tablolar — ferah satır, büyük harf başlık, hairline satır çizgisi
    style.configure("Treeview", font=f_body(10), rowheight=ROW_HEIGHT,
                    background=BG, foreground=TEXT, fieldbackground=BG,
                    borderwidth=0, relief="flat")
    style.map("Treeview",
              background=[("selected", ACCENT_100)],
              foreground=[("selected", ACCENT_900)])
    style.configure("Treeview.Heading", font=(B, 9), background=BG,
                    foreground=ACCENT_800, relief="flat",
                    padding=(SP_3, SP_2), bordercolor=TEXT, borderwidth=1)
    style.map("Treeview.Heading", background=[("active", ACCENT_100)])

    # Sekmesiz notebook (gezinme sol kenar çubuğundan yapılır)
    style.layout("Tabless.TNotebook.Tab", [])
    style.configure("Tabless.TNotebook", background=BG, borderwidth=0, tabmargins=0)

    # Görünen sekme şeridi (universe detayında kullanılır)
    style.configure("TNotebook", background=BG, borderwidth=0,
                    tabmargins=(0, SP_2, 0, 0))
    style.configure("TNotebook.Tab", font=f_body(9), padding=(SP_4, SP_2),
                    background=BG, foreground=NEUTRAL_600, borderwidth=0)
    style.map("TNotebook.Tab",
              background=[("selected", BG)],
              foreground=[("selected", ACCENT_900)])

    style.configure("Horizontal.TProgressbar", troughcolor=BG,
                    bordercolor=NEUTRAL_400, background=ACCENT,
                    lightcolor=ACCENT, darkcolor=ACCENT, thickness=10)

    # KAYDIRMA ÇUBUKLARI — ok düğmeleri kaldırıldı. clam'in varsayılan
    # düzeni trough'un iki ucuna birer ok koyuyor; 1995 Windows'u gibi
    # duruyordu ve kimse o oklara basmıyor. Yalnız başparmak kalınca çubuk
    # inceliyor ve modern görünüyor. Düzeni elle yazmak şart: oklar birer
    # ELEMAN, renk ayarıyla gizlenemiyorlar.
    style.layout("Vertical.TScrollbar", [
        ("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.layout("Horizontal.TScrollbar", [
        ("Horizontal.Scrollbar.trough", {"sticky": "ew", "children": [
            ("Horizontal.Scrollbar.thumb",
             {"expand": "1", "sticky": "nswe"})]})])
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar", background=NEUTRAL_300,
                        troughcolor=BG, bordercolor=BG, arrowcolor=NEUTRAL_600,
                        lightcolor=NEUTRAL_300, darkcolor=NEUTRAL_300,
                        relief="flat", width=11)
        style.map(f"{orient}.TScrollbar",
                  background=[("pressed", ACCENT), ("active", NEUTRAL_500)],
                  lightcolor=[("pressed", ACCENT), ("active", NEUTRAL_500)],
                  darkcolor=[("pressed", ACCENT), ("active", NEUTRAL_500)])

    style.configure("TPanedwindow", background=BG)
    style.configure("TSeparator", background=DIVIDER)


def tag_tables(tree: ttk.Treeview) -> None:
    """Tablolarda ortak satır etiketleri (measure vurgusu korunur)."""
    tree.tag_configure("measure", background=MEASURE_BG, foreground=MEASURE_FG)
    tree.tag_configure("folder", font=f_body(10, "bold"))
    tree.tag_configure("dim", foreground=TEXT)
    tree.tag_configure("filter", foreground=NEUTRAL_700)
    tree.tag_configure("tab", foreground=ACCENT_700)
    tree.tag_configure("hascontent", foreground=ACCENT_700)


def hairline(parent: tk.Misc, orient: str = "h") -> tk.Frame:
    """1 piksel ayırıcı — Industry'nin çizgi diliyle."""
    if orient == "h":
        return tk.Frame(parent, bg=DIVIDER, height=1)
    return tk.Frame(parent, bg=DIVIDER, width=1)
