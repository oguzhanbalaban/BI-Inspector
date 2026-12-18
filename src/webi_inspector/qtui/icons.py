"""Çizilen simge seti — yazı tipine BAĞLI DEĞİL.

NEDEN KENDİ ÇİZİMİMİZ:
    Önceki sürümde simgeler Segoe Fluent Icons / MDL2 Assets kod
    noktalarıydı. Kurulu exe'de Tk o kod noktalarını bulamayıp CJK
    yedeklemesine düşüyor, kullanıcıya "Çince gibi" bir glif gösteriyordu
    (16.12.2026'da bildirildi). Yazı tipi yoksa simge de yok demektir; o
    yüzden simgeler artık vektör olarak BURADA çiziliyor. Hiçbir makinede
    hiçbir yazı tipi kurulu olmasa bile aynı görünür.

GEOMETRİ:
    24x24 kutu, 2 birim çizgi, yuvarlak uç ve köşe. Bu, çizgi-simge
    geleneğinin standart ölçüsü; tüm setin optik ağırlığı böylece eşit olur.
    Her simge bir "çizim programı" olarak tanımlanır:
        ("p", [(x, y), ...])        çoklu çizgi
        ("pc", [(x, y), ...])       kapalı çoklu çizgi
        ("c", cx, cy, r)            çember (çizgi)
        ("cf", cx, cy, r)           dolu çember
        ("a", x, y, w, h, b, u)     yay — başlangıç ve uzunluk (derece)
        ("r", x, y, w, h, rad)      yuvarlatılmış dikdörtgen
        ("rf", x, y, w, h, rad)     dolu yuvarlatılmış dikdörtgen
"""

from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from . import tokens as T

BOX = 24.0

# --------------------------------------------------------------- tanımlar
_D: dict[str, list] = {
    # ---- gezinme -------------------------------------------------------
    "home": [("p", [(3, 11), (12, 3.5), (21, 11)]),
             ("p", [(5.5, 9.5), (5.5, 20.5), (18.5, 20.5), (18.5, 9.5)]),
             ("p", [(9.5, 20.5), (9.5, 14), (14.5, 14), (14.5, 20.5)])],
    # Tablo: başlık satırı + gövde — "nesne listesi"
    "table": [("r", 3, 4, 18, 16, 2),
              ("p", [(3, 9), (21, 9)]),
              ("p", [(9, 9), (9, 20)]),
              ("p", [(15, 9), (15, 20)]),
              ("p", [(3, 14.5), (21, 14.5)])],
    # Ağaç: kök → dallar
    "tree": [("p", [(4, 5), (9, 5)]),
             ("p", [(6.5, 5), (6.5, 19), (11, 19)]),
             ("p", [(6.5, 12), (11, 12)]),
             ("r", 11, 3, 9, 4, 1),
             ("r", 11, 10, 9, 4, 1),
             ("r", 11, 17, 9, 4, 1)],
    # Katman: universe = üst üste semantik katmanlar
    "layers": [("pc", [(12, 3), (21, 7.5), (12, 12), (3, 7.5)]),
               ("p", [(3, 12), (12, 16.5), (21, 12)]),
               ("p", [(3, 16.5), (12, 21), (21, 16.5)])],
    # Şema: yıldız düzen — merkez olgu tablosu + boyutlar
    "schema": [("r", 9, 9.5, 6, 5, 1),
               ("r", 2.5, 2.5, 5, 4, 1),
               ("r", 16.5, 2.5, 5, 4, 1),
               ("r", 2.5, 17.5, 5, 4, 1),
               ("r", 16.5, 17.5, 5, 4, 1),
               ("p", [(7.5, 6), (9.6, 9.8)]),
               ("p", [(16.5, 6), (14.4, 9.8)]),
               ("p", [(7.5, 18), (9.6, 14.2)]),
               ("p", [(16.5, 18), (14.4, 14.2)])],
    # Veri temeli: ızgara + gerçek konumlar
    "foundation": [("r", 3, 4, 7.5, 6, 1),
                   ("r", 13.5, 4, 7.5, 6, 1),
                   ("r", 3, 14, 7.5, 6, 1),
                   ("r", 13.5, 14, 7.5, 6, 1),
                   ("p", [(10.5, 7), (13.5, 7)]),
                   ("p", [(10.5, 17), (13.5, 17)]),
                   ("p", [(6.75, 10), (6.75, 14)])],
    # Etki: akış / soy ağacı
    "impact": [("c", 5, 12, 2.4),
               ("c", 19, 6, 2.4),
               ("c", 19, 18, 2.4),
               ("p", [(7.2, 11), (16.8, 6.8)]),
               ("p", [(7.2, 13), (16.8, 17.2)])],
    # Fiş: bağlantı
    "plug": [("p", [(9, 2.5), (9, 7)]),
             ("p", [(15, 2.5), (15, 7)]),
             ("p", [(6, 7), (18, 7), (18, 12), (6, 12), (6, 7)]),
             ("p", [(12, 12), (12, 16)]),
             ("a", 7.5, 14.5, 9, 9, 180, 180)],
    "download": [("p", [(12, 3), (12, 14.5)]),
                 ("p", [(7.5, 10.5), (12, 15), (16.5, 10.5)]),
                 ("p", [(4, 17), (4, 20.5), (20, 20.5), (20, 17)])],
    "upload": [("p", [(12, 15), (12, 3.5)]),
               ("p", [(7.5, 8), (12, 3.5), (16.5, 8)]),
               ("p", [(4, 17), (4, 20.5), (20, 20.5), (20, 17)])],
    "note": [("p", [(5, 3.5), (15, 3.5), (19, 7.5), (19, 20.5), (5, 20.5), (5, 3.5)]),
             ("p", [(14.5, 3.5), (14.5, 8), (19, 8)]),
             ("p", [(8.5, 12), (15, 12)]),
             ("p", [(8.5, 16), (13, 16)])],

    # ---- eylemler ------------------------------------------------------
    "file": [("p", [(6, 3.5), (15, 3.5), (19, 7.5), (19, 20.5), (6, 20.5), (6, 3.5)]),
             ("p", [(14.5, 3.5), (14.5, 8), (19, 8)])],
    "folder": [("p", [(3, 6.5), (9.5, 6.5), (11.5, 9), (21, 9), (21, 19.5),
                      (3, 19.5), (3, 6.5)])],
    "folder_open": [("p", [(3, 6.5), (9.5, 6.5), (11.5, 9), (19, 9)]),
                    ("p", [(3, 6.5), (3, 19.5), (21, 19.5), (23, 12), (5, 12),
                           (3, 19.5)])],
    "folder_new": [("p", [(3, 6.5), (9.5, 6.5), (11.5, 9), (21, 9), (21, 13)]),
                   ("p", [(3, 6.5), (3, 19.5), (13, 19.5)]),
                   ("p", [(17.5, 14.5), (17.5, 21.5)]),
                   ("p", [(14, 18), (21, 18)])],
    "play": [("pc", [(7.5, 4.5), (19.5, 12), (7.5, 19.5)])],
    "stop": [("rf", 6.5, 6.5, 11, 11, 1.5)],
    "pause": [("rf", 7.5, 5.5, 3.5, 13, 1), ("rf", 13, 5.5, 3.5, 13, 1)],
    "refresh": [("a", 4, 4, 16, 16, 60, 250),
                ("p", [(20, 4.5), (20, 10), (14.5, 10)])],
    "search": [("c", 10.5, 10.5, 6.5), ("p", [(15.3, 15.3), (20.5, 20.5)])],
    "filter": [("p", [(3.5, 5), (20.5, 5), (14, 12.5), (14, 19.5), (10, 21),
                      (10, 12.5), (3.5, 5)])],
    "save": [("p", [(4, 4.5), (16, 4.5), (20, 8.5), (20, 20, ), (4, 20), (4, 4.5)]),
             ("p", [(7.5, 4.5), (7.5, 10), (15.5, 10), (15.5, 4.5)]),
             ("r", 7.5, 13.5, 9, 6.5, 1)],
    "export": [("p", [(12, 14.5), (12, 3)]),
               ("p", [(8, 7), (12, 3), (16, 7)]),
               ("p", [(5, 13), (5, 20.5), (19, 20.5), (19, 13)])],
    "copy": [("r", 8.5, 8.5, 12, 12, 2),
             ("p", [(5.5, 15.5), (3.5, 15.5), (3.5, 3.5), (15.5, 3.5), (15.5, 5.5)])],
    "trash": [("p", [(4, 6.5), (20, 6.5)]),
              ("p", [(9.5, 6.5), (9.5, 4), (14.5, 4), (14.5, 6.5)]),
              ("p", [(6.5, 6.5), (7.5, 20.5), (16.5, 20.5), (17.5, 6.5)]),
              ("p", [(10.5, 10.5), (10.5, 17)]),
              ("p", [(13.5, 10.5), (13.5, 17)])],
    "settings": [("c", 12, 12, 3.2),
                 ("p", [(12, 2.5), (12, 5.5)]), ("p", [(12, 18.5), (12, 21.5)]),
                 ("p", [(2.5, 12), (5.5, 12)]), ("p", [(18.5, 12), (21.5, 12)]),
                 ("p", [(5.3, 5.3), (7.4, 7.4)]),
                 ("p", [(16.6, 16.6), (18.7, 18.7)]),
                 ("p", [(18.7, 5.3), (16.6, 7.4)]),
                 ("p", [(7.4, 16.6), (5.3, 18.7)])],
    "check": [("p", [(4.5, 12.5), (9.5, 17.5), (19.5, 6.5)])],
    "close": [("p", [(6, 6), (18, 18)]), ("p", [(18, 6), (6, 18)])],
    "plus": [("p", [(12, 4.5), (12, 19.5)]), ("p", [(4.5, 12), (19.5, 12)])],
    "minus": [("p", [(4.5, 12), (19.5, 12)])],
    "dash": [("p", [(6, 12), (18, 12)])],
    "dot": [("cf", 12, 12, 4)],
    "caret_down": [("p", [(5, 9), (12, 16), (19, 9)])],
    "caret_up": [("p", [(5, 15), (12, 8), (19, 15)])],
    "caret_right": [("p", [(9, 5), (16, 12), (9, 19)])],
    "caret_left": [("p", [(15, 5), (8, 12), (15, 19)])],
    "arrow_right": [("p", [(3.5, 12), (20, 12)]),
                    ("p", [(14, 6), (20, 12), (14, 18)])],
    "external": [("p", [(13, 4, ), (20, 4), (20, 11)]),
                 ("p", [(20, 4), (11, 13)]),
                 ("p", [(17, 14.5), (17, 20), (4, 20), (4, 7), (9.5, 7)])],
    "eye": [("a", 2, 6.5, 20, 11, 0, 180), ("a", 2, 6.5, 20, 11, 180, 180),
            ("c", 12, 12, 3)],
    "wrap": [("p", [(4, 6), (20, 6)]),
             ("p", [(4, 12), (16.5, 12)]),
             ("a", 13.5, 12, 6, 7, 270, 180),
             ("p", [(16.5, 19), (9, 19)]),
             ("p", [(11.5, 16.5), (9, 19), (11.5, 21.5)])],
    "info": [("c", 12, 12, 9), ("p", [(12, 11), (12, 16.5)]), ("cf", 12, 7.8, 1.1)],
    "warning": [("p", [(12, 3.5), (21.5, 20), (2.5, 20), (12, 3.5)]),
                ("p", [(12, 9.5), (12, 14.5)]), ("cf", 12, 17.3, 1.1)],
    "error": [("c", 12, 12, 9), ("p", [(8.5, 8.5), (15.5, 15.5)]),
              ("p", [(15.5, 8.5), (8.5, 15.5)])],
    "success": [("c", 12, 12, 9), ("p", [(7.8, 12.2), (10.8, 15.2), (16.4, 8.8)])],
    "lock": [("r", 5, 10.5, 14, 10, 2),
             ("a", 8, 4.5, 8, 11, 0, 180),
             ("cf", 12, 15.5, 1.3)],
    "clock": [("c", 12, 12, 9), ("p", [(12, 6.8), (12, 12), (16, 14.2)])],
    "database": [("a", 4, 3, 16, 5, 0, 360),
                 ("p", [(4, 5.5), (4, 18.5)]), ("p", [(20, 5.5), (20, 18.5)]),
                 ("a", 4, 16, 16, 5, 180, 180),
                 ("a", 4, 9.5, 16, 5, 180, 180)],
    "package": [("p", [(12, 3), (20.5, 7.5), (20.5, 16.5), (12, 21),
                       (3.5, 16.5), (3.5, 7.5), (12, 3)]),
                ("p", [(3.5, 7.5), (12, 12), (20.5, 7.5)]),
                ("p", [(12, 12), (12, 21)])],
    "shuffle": [("p", [(3.5, 6.5), (8, 6.5), (16, 17.5), (20.5, 17.5)]),
                ("p", [(17.5, 14.5), (20.5, 17.5), (17.5, 20.5)]),
                ("p", [(3.5, 17.5), (8, 17.5), (10.5, 14)]),
                ("p", [(13.5, 10), (16, 6.5), (20.5, 6.5)]),
                ("p", [(17.5, 3.5), (20.5, 6.5), (17.5, 9.5)])],
    "scale": [("p", [(3.5, 9), (3.5, 3.5), (9, 3.5)]),
              ("p", [(15, 3.5), (20.5, 3.5), (20.5, 9)]),
              ("p", [(20.5, 15), (20.5, 20.5), (15, 20.5)]),
              ("p", [(9, 20.5), (3.5, 20.5), (3.5, 15)])],
    "contrast": [("c", 12, 12, 9),
                 ("a", 3, 3, 18, 18, 90, 180)],
    "list_check": [("p", [(9, 6.5), (20.5, 6.5)]),
                   ("p", [(9, 12), (20.5, 12)]),
                   ("p", [(9, 17.5), (20.5, 17.5)]),
                   ("p", [(3.5, 6.5), (5, 8), (6.5, 5)]),
                   ("cf", 4.8, 12, 1.2), ("cf", 4.8, 17.5, 1.2)],
}

# Eski Tk adlarıyla köprü — ana sayfa kartları bu adları kullanıyordu.
_ALIAS = {
    "ice_aktar": "file", "indir": "download", "tablo": "table",
    "katman": "layers", "akis": "impact", "balon": "note",
    "klasor_yeni": "folder_new", "klasor_acik": "folder_open",
    "yukle": "upload", "baglan": "plug",
}

_cache: dict[tuple, QPixmap] = {}
_res_dir: str | None = None


def names() -> list[str]:
    return sorted(_D)


def _build_path(spec: list) -> tuple[QPainterPath, QPainterPath]:
    """(çizgi yolu, dolgu yolu) döndürür."""
    stroke, fill = QPainterPath(), QPainterPath()
    for cmd in spec:
        kind = cmd[0]
        if kind in ("p", "pc"):
            pts = cmd[1]
            stroke.moveTo(*pts[0])
            for x, y in pts[1:]:
                stroke.lineTo(x, y)
            if kind == "pc":
                stroke.closeSubpath()
        elif kind == "c":
            _, cx, cy, r = cmd
            stroke.addEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        elif kind == "cf":
            _, cx, cy, r = cmd
            fill.addEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        elif kind == "a":
            _, x, y, w, h, start, span = cmd
            stroke.arcMoveTo(QRectF(x, y, w, h), start)
            stroke.arcTo(QRectF(x, y, w, h), start, span)
        elif kind == "r":
            _, x, y, w, h, rad = cmd
            stroke.addRoundedRect(QRectF(x, y, w, h), rad, rad)
        elif kind == "rf":
            _, x, y, w, h, rad = cmd
            fill.addRoundedRect(QRectF(x, y, w, h), rad, rad)
    return stroke, fill


def pixmap(name: str, size: int, color: str, ratio: float = 1.0,
           width: float = 2.0) -> QPixmap:
    """Simgeyi piksel haritasına çizer. `ratio` cihaz piksel oranı."""
    key = (name, size, color, round(ratio, 2), width)
    hit = _cache.get(key)
    if hit is not None:
        return hit

    spec = _D.get(_ALIAS.get(name, name))
    if spec is None:
        spec = _D["info"]

    dim = max(1, int(round(size * ratio)))
    pm = QPixmap(dim, dim)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)

    pr = QPainter(pm)
    pr.setRenderHint(QPainter.Antialiasing, True)
    k = dim / BOX
    pr.scale(k, k)
    col = QColor(color)
    pen = QPen(col)
    pen.setWidthF(width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCosmetic(False)
    stroke, fill = _build_path(spec)
    pr.setPen(pen)
    pr.setBrush(Qt.NoBrush)
    pr.drawPath(stroke)
    if not fill.isEmpty():
        pr.setPen(Qt.NoPen)
        pr.setBrush(col)
        pr.drawPath(fill)
    pr.end()

    _cache[key] = pm
    return pm


def icon(name: str, size: int = 18, color: str | None = None,
         width: float = 2.0, states: bool = True) -> QIcon:
    """QIcon. `states=False` ise bütün durumlarda aynı renk kullanılır —
    renkli zeminli düğmelerde şart, yoksa üzerine gelince vurgu rengi
    vurgu zemininin üstünde kaybolur."""
    p = T.palette()
    base = color or p.ink_2
    s = T.px(size)
    ic = QIcon()
    hot = base if not states else p.accent
    off = base if not states else p.ink_3
    for ratio in (1.0, 2.0):
        ic.addPixmap(pixmap(name, s, base, ratio, width), QIcon.Normal, QIcon.Off)
        ic.addPixmap(pixmap(name, s, hot, ratio, width), QIcon.Active, QIcon.Off)
        ic.addPixmap(pixmap(name, s, hot, ratio, width), QIcon.Normal, QIcon.On)
        ic.addPixmap(pixmap(name, s, off, ratio, width),
                     QIcon.Disabled, QIcon.Off)
    return ic


def accent_icon(name: str, size: int = 18, width: float = 2.0) -> QIcon:
    return icon(name, size, T.palette().accent, width)


def size_hint(n: int = 18) -> QSize:
    s = T.px(n)
    return QSize(s, s)


# ------------------------------------------------------- QSS için kaynaklar
# QSS'teki `image: url(wi:check)` gerçek bir dosya ister. Qt'nin kaynak
# sistemi .qrc derlemesi gerektirdiğinden simgeler geçici klasöre PNG olarak
# yazılıp adresleri QSS içinde değiştiriliyor. Tema/ölçek değişince
# yeniden yazılır.
_QSS_GLYPHS = {
    "check": ("check", "on_accent", 2.4),
    "dash": ("dash", "on_accent", 2.4),
    "dot": ("dot", "on_accent", 2.0),
    "caret-down": ("caret_down", "ink_2", 2.2),
    "caret-up": ("caret_up", "ink_2", 2.2),
    "caret-right": ("caret_right", "ink_2", 2.2),
    "caret-left": ("caret_left", "ink_2", 2.2),
}


def install_resources() -> None:
    global _res_dir
    if _res_dir is None:
        _res_dir = tempfile.mkdtemp(prefix="wi-icons-")
    p = T.palette()
    renk = {"on_accent": p.ink_on_accent, "ink_2": p.ink_2, "ink": p.ink,
            "accent": p.accent}
    for slug, (name, role, w) in _QSS_GLYPHS.items():
        pm = pixmap(name, T.px(32), renk[role], 1.0, w)
        pm.save(os.path.join(_res_dir, slug + ".png"), "PNG")


def resolve_qss(css: str) -> str:
    """`url(wi:ad)` adreslerini gerçek dosya adresleriyle değiştirir."""
    if _res_dir is None:
        install_resources()
    out = css
    for slug in _QSS_GLYPHS:
        path = os.path.join(_res_dir or "", slug + ".png").replace("\\", "/")
        out = out.replace(f"url(wi:{slug})", f"url('{path}')")
    return out
