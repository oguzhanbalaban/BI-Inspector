"""Data Foundation görüntüleyici — Information Design Tool'un düzenine sadık.

IDT FARKI: Şema Diyagramı sayfası join grafiğinden **kendi yerleşimini
üretir** (yıldız düzeni). Burası ise `.unx` içinde saklı **gerçek IDT
konumlarını** kullanır: `TableView.getX()/getY()/getWidth()`. Yani tabloları
IDT'de nereye bıraktıysanız burada da orada duruyor.

GÖRÜNÜMLER: bir data foundation'da bir **Master View** ve istenirse
adlandırılmış görünümler bulunur; her görünüm tabloların bir alt kümesini
kendi yerleşimiyle taşır. Sekmeler bunu birebir yansıtır.

BAĞLANTI ÇİZGİLERİ: IDT gibi **kutu kenarından kutu kenarına** çizilir —
merkezden merkeze değil. Böylece çizgi kutunun altından geçip karışmaz.
Uçlara kardinalite işareti konur: `1` tarafına kısa çizgi, `N` tarafına
kargaayağı (crow's foot).
"""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import font as tkfont

from . import theme as th
from .i18n import t
from .schema import resolve_overlaps

HEAD_H = 24          # tablo başlığı yüksekliği
ROW_H = 17           # kolon satırı
PAD_Y = 8
MIN_W = 150
MAX_COLS = 40        # IDT tabloyu tam açar; çok uzun tablolarda sınır
FOOT = 9             # kargaayağı uzunluğu
MARGIN = 26          # çakışma çözmede kutular arası en az boşluk

#: Kolon gösterim kipleri — açılır listeden seçilir
MODE_ALL, MODE_KEYS, MODE_NONE = "all", "keys", "none"

_KIND_ICON = {"database": "▦", "derived": "⚙", "alias": "↗", "federated": "⇄"}


def _card_ends(code: str) -> tuple[str, str]:
    """Kardinalite kodunu (sol_uç, sağ_uç) işaretlerine çevirir."""
    c = (code or "").upper()
    return {"C1_1": ("1", "1"), "C1_N": ("1", "N"),
            "CN_1": ("N", "1"), "CN_N": ("N", "N")}.get(c, ("", ""))


def _edge_point(x, y, w, h, tx, ty):
    """(tx,ty) yönünde kutunun KENARINDAKİ noktayı verir.

    Merkezden hedefe çizilen doğrunun dikdörtgeni kestiği yer; çizgiler
    kutunun içinden başlamasın diye gerekli.
    """
    cx, cy = x + w / 2, y + h / 2
    dx, dy = tx - cx, ty - cy
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return cx, cy
    # Hangi kenara daha önce çarpıyor?
    sx = (w / 2) / abs(dx) if dx else float("inf")
    sy = (h / 2) / abs(dy) if dy else float("inf")
    k = min(sx, sy)
    return cx + dx * k, cy + dy * k


class DataFoundationCanvas(tk.Canvas):
    """Bir data foundation görünümünü IDT konumlarıyla çizer."""

    def __init__(self, master, on_select=None, **kw):
        super().__init__(master, bg="white", highlightthickness=0, **kw)
        self.on_select = on_select
        self._scale = 1.0
        self._tables: dict = {}      # ad -> TableInfo
        self._joins: list = []
        self._pos: dict = {}         # ad -> (x, y) o anki konum
        self._base: dict = {}        # ad -> (x, y) IDT konumu / sürüklenen son yer
        self._wid: dict = {}         # ad -> IDT genişliği
        self._selected = ""
        self._drag = None
        self._col_mode = MODE_ALL
        self._fonts: dict = {}       # (aile, boyut, kalın) -> tkfont.Font

        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", self._on_wheel)

    # --------------------------------------------------------- yazı ölçüsü
    def _font(self, size: int, bold: bool = False):
        """Ölçülebilir font nesnesi (önbellekli).

        Metni kutuya sığdırmak için gerçek piksel genişliği gerekiyor;
        `tkfont.Font.measure()` bunu verir. Karakter sayısına göre kırpmak
        yanlış sonuç veriyordu (i ile W aynı sayılmaz).
        """
        aile = th.f_body(10)[0]
        k = (aile, size, bold)
        f = self._fonts.get(k)
        if f is None:
            f = tkfont.Font(family=aile, size=size,
                            weight="bold" if bold else "normal")
            self._fonts[k] = f
        return f

    @staticmethod
    def _fit(metin: str, genislik: float, f) -> str:
        """Metni verilen piksel genişliğine sığacak şekilde kırpar."""
        if genislik <= 4 or not metin:
            return ""
        if f.measure(metin) <= genislik:
            return metin
        u = f.measure("…")
        if genislik <= u:
            return ""
        alt, ust = 0, len(metin)
        while alt < ust:
            orta = (alt + ust + 1) // 2
            if f.measure(metin[:orta]) + u <= genislik:
                alt = orta
            else:
                ust = orta - 1
        return metin[:alt] + "…" if alt else ""

    def _visible_columns(self, ti: dict) -> list:
        """Kip'e göre gösterilecek kolonlar."""
        cols = ti.get("columns") or []
        if self._col_mode == MODE_NONE:
            return []
        if self._col_mode == MODE_KEYS:
            anahtar = [c for c in cols if c.get("primaryKey")]
            # PK tanımlı değilse ad kalıbından tahmin etme — yanıltıcı olur;
            # boş dönmek "bu tabloda PK yok" bilgisini dürüstçe gösterir.
            return anahtar[:MAX_COLS]
        return cols[:MAX_COLS]

    def set_column_mode(self, mode: str):
        """Kolon kipini değiştirir ve yerleşimi tazeler.

        Kip kutu YÜKSEKLİĞİNİ değiştirir: "tüm kolonlar"a geçince kutular
        uzayıp alttakinin üstüne binebilir. Bu yüzden önce taban (IDT ya da
        sürüklenmiş) konumlara dönülür, sonra binme varsa çözülür.
        """
        self._col_mode = mode
        self._relayout()

    # ------------------------------------------------------------- veri
    def render(self, uni, view: dict | None):
        """Verilen görünümü çizer. `view` None ise boş bırakır."""
        self._pos, self._wid, self._tables, self._joins = {}, {}, {}, []
        self._base = {}
        if uni is None or not view:
            self._draw()
            return
        tumu = {ti.get("name", ""): ti for ti in (uni.table_infos or [])}
        for tv in view.get("tables") or []:
            ad = tv.get("name", "")
            if not ad:
                continue
            # Görünümde olup tanımı gelmemiş tablo olabilir; boş kabukla göster
            self._tables[ad] = tumu.get(ad, {"name": ad, "columns": []})
            self._pos[ad] = (float(tv.get("x", 0)), float(tv.get("y", 0)))
            self._base[ad] = self._pos[ad]
            self._wid[ad] = max(MIN_W, float(tv.get("w", 0) or MIN_W))
        # Yalnız bu görünümdeki tablolar arasındaki join'ler
        self._joins = [j for j in (uni.joins or [])
                       if j.get("left") in self._pos and j.get("right") in self._pos]
        # IDT konumları çoğu zaman düzgündür; ama kaydedilmemişse hepsi (0,0)
        # gelir ya da farklı ölçekten gelip binebilir. Bindiği ÖLÇÜLÜRSE
        # düzeltilir — binmiyorsa IDT yerleşimine hiç dokunulmaz.
        self._relayout()

    def _relayout(self):
        """Taban konumlara dön, sonra yalnız üst üste binenleri ayır."""
        for ad, xy in self._base.items():
            if ad in self._pos:
                self._pos[ad] = xy
        self.arrange(only_if_overlapping=True)

    def arrange(self, only_if_overlapping: bool = False):
        """Üst üste binen kutuları ayırır; IDT düzenini olabildiğince korur.

        Şema sayfasındaki gibi baştan yerleşim KURMAZ — mevcut (IDT ya da
        kullanıcının sürüklediği) konumlardan başlayıp yalnız binmeyi giderir.
        """
        if not self._pos:
            self._draw()
            return
        boyut = {n: self._size(n) for n in self._pos}
        if only_if_overlapping and not self._overlapping(boyut):
            self._draw()
            return
        resolve_overlaps(self._pos, boyut, margin=MARGIN)
        # Çözülen düzen artık TABANDIR; kolon kipi değişince buraya dönülür,
        # her seferinde ham IDT konumlarına geri sıçramaz.
        self._base.update(self._pos)
        self._draw()

    def _overlapping(self, boyut: dict) -> bool:
        adlar = list(self._pos)
        for i in range(len(adlar)):
            a = adlar[i]
            ax, ay = self._pos[a]
            aw, ah = boyut[a]
            for k in range(i + 1, len(adlar)):
                b = adlar[k]
                bx, by = self._pos[b]
                bw, bh = boyut[b]
                if (min(ax + aw, bx + bw) - max(ax, bx) > 0
                        and min(ay + ah, by + bh) - max(ay, by) > 0):
                    return True
        return False

    def set_selected(self, name: str):
        self._selected = name
        self._draw()

    # ------------------------------------------------------------ ölçü
    def _size(self, ad: str) -> tuple[float, float]:
        ti = self._tables.get(ad) or {}
        n = len(self._visible_columns(ti))
        return self._wid.get(ad, MIN_W), HEAD_H + n * ROW_H + PAD_Y

    # ------------------------------------------------------------ çizim
    def _draw(self):
        self.delete("all")
        s = self._scale
        if not self._tables:
            self.create_text(24, 24, anchor="nw", fill=th.NEUTRAL_600,
                             font=th.f_body(10), text=t("df.empty"))
            self.configure(scrollregion=(0, 0, 400, 200))
            return

        # --- join'ler: kenardan kenara, uçlarda kardinalite işareti ---
        for j in self._joins:
            a, b = j["left"], j["right"]
            ax, ay = self._pos[a]
            bx, by = self._pos[b]
            aw, ah = self._size(a)
            bw, bh = self._size(b)
            p1 = _edge_point(ax, ay, aw, ah, bx + bw / 2, by + bh / 2)
            p2 = _edge_point(bx, by, bw, bh, ax + aw / 2, ay + ah / 2)
            x1, y1, x2, y2 = p1[0] * s, p1[1] * s, p2[0] * s, p2[1] * s

            dis = (j.get("outerType") or "").upper() not in ("", "NO_OUTER", "NONE")
            self.create_line(x1, y1, x2, y2,
                             fill=th.MEASURE_BORDER if dis else th.ACCENT_600,
                             width=max(1, int(1.5 * s)),
                             dash=(6, 3) if dis else None, tags=("join",))
            sol, sag = _card_ends(j.get("cardinality", ""))
            self._end_marker(x1, y1, x2, y2, sol, s)
            self._end_marker(x2, y2, x1, y1, sag, s)
            if j.get("shortcut"):
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                self.create_text(mx, my - 8 * s, text="⇢",
                                 font=th.f_label(max(7, int(9 * s))),
                                 fill=th.ACCENT_700, tags=("join",))

        # --- tablolar: IDT konumunda ---
        for ad, ti in self._tables.items():
            x, y = self._pos[ad]
            bw, bh = self._size(ad)
            X, Y, W, H = x * s, y * s, bw * s, bh * s
            secili = (ad == self._selected)
            tag = ("tbl", "t:" + ad)
            self.create_rectangle(X, Y, X + W, Y + H, fill="white",
                                  outline=th.ACCENT if secili else th.NEUTRAL_400,
                                  width=2 if secili else 1, tags=tag)
            tur = (ti.get("kind") or "database").lower()
            self.create_rectangle(X, Y, X + W, Y + HEAD_H * s,
                                  fill=th.ACCENT_200 if tur == "database"
                                  else th.MEASURE_BG,
                                  outline=th.NEUTRAL_400, tags=tag)
            # Yazılar ÖLÇEKLE küçülür ve kutuya ölçülerek sığdırılır.
            # Uzaklaşınca metin okunmaz hâle gelir; o noktada hiç çizmemek
            # üst üste binmiş bulanıklıktan iyidir (IDT de böyle davranır).
            # Punto ölçekle küçülür ama 6'nın altına inmez; onun yerine kutu
            # okunamayacak kadar küçüldüğünde yazı HİÇ çizilmez. Böylece ne
            # taşma ne de birbirine giren bulanık metin olur.
            bas_pt = max(6, int(round(9 * s)))
            if W >= 30 and H >= 12:
                bf = self._font(bas_pt, True)
                self.create_text(
                    X + 6 * s, Y + HEAD_H * s / 2, anchor="w",
                    text=self._fit(f'{_KIND_ICON.get(tur, "▦")} {ad}', W - 12 * s, bf),
                    font=bf, fill=th.TEXT, tags=tag)

            if ROW_H * s < 6.5:
                continue                      # bu uzaklıkta kolon satırı okunmaz
            kol_pt = max(5, int(round(8 * s)))
            tip_pt = max(5, int(round(7 * s)))
            tf = self._font(tip_pt)
            for i, c in enumerate(self._visible_columns(ti)):
                cy = Y + (HEAD_H + i * ROW_H) * s + ROW_H * s / 2
                pk = c.get("primaryKey")
                cf = self._font(kol_pt, bool(pk))
                tip = str(c.get("dataType", "") or "")
                tip_w = tf.measure(tip) + 8 * s if tip else 0
                ad_w = W - 14 * s - tip_w      # ad ile tip çakışmasın
                metin = self._fit(("🔑 " if pk else "") + str(c.get("name", "")),
                                  ad_w, cf)
                if metin:
                    self.create_text(X + 8 * s, cy, anchor="w", text=metin, font=cf,
                                     fill=th.TEXT if c.get("visible", True)
                                     else th.NEUTRAL_500, tags=tag)
                if tip and tip_w < W * 0.6:
                    self.create_text(X + W - 6 * s, cy, anchor="e", text=tip,
                                     font=tf, fill=th.NEUTRAL_600, tags=tag)

        bbox = self.bbox("all")
        if bbox:
            m = 50
            self.configure(scrollregion=(bbox[0] - m, bbox[1] - m,
                                         bbox[2] + m, bbox[3] + m))

    def _end_marker(self, x, y, tx, ty, kind: str, s: float):
        """Join ucuna kardinalite işareti: `1` çizgi, `N` kargaayağı."""
        if not kind:
            return
        a = math.atan2(ty - y, tx - x)
        L = FOOT * s
        if kind == "1":
            # doğrultuya dik kısa çizgi (IDT'deki "bir" ucu)
            px, py = x + L * math.cos(a), y + L * math.sin(a)
            self.create_line(px - L * math.sin(a) / 1.6, py + L * math.cos(a) / 1.6,
                             px + L * math.sin(a) / 1.6, py - L * math.cos(a) / 1.6,
                             fill=th.ACCENT_800, width=max(1, int(1.6 * s)),
                             tags=("join",))
        else:
            # kargaayağı: uçtan üç kısa çizgi
            for d in (-0.42, 0.0, 0.42):
                self.create_line(x, y,
                                 x + L * 1.7 * math.cos(a + d),
                                 y + L * 1.7 * math.sin(a + d),
                                 fill=th.ACCENT_800, width=max(1, int(1.3 * s)),
                                 tags=("join",))

    # --------------------------------------------------------- etkileşim
    def _table_at(self, x, y) -> str:
        for item in self.find_overlapping(x - 1, y - 1, x + 1, y + 1):
            for tag in self.gettags(item):
                if tag.startswith("t:"):
                    return tag[2:]
        return ""

    def _on_press(self, e):
        x, y = self.canvasx(e.x), self.canvasy(e.y)
        ad = self._table_at(x, y)
        if ad:
            self._selected = ad
            self._drag = (ad, x, y, self._pos[ad])
            self.config(cursor="fleur")
            self._draw()
            if self.on_select:
                self.on_select(ad)
        else:
            self._drag = None
            self.scan_mark(e.x, e.y)

    def _on_drag(self, e):
        if self._drag is None:
            self.scan_dragto(e.x, e.y, gain=1)
            return
        ad, sx, sy, (px, py) = self._drag
        x, y = self.canvasx(e.x), self.canvasy(e.y)
        self._pos[ad] = (px + (x - sx) / self._scale, py + (y - sy) / self._scale)
        self._draw()

    def _on_release(self, _e):
        if self._drag:
            ad = self._drag[0]
            # Elle bırakılan yer artık TABAN konumdur: kolon kipi değişince
            # ya da yeniden çizimde kullanıcının düzeni geri gelsin.
            self._base[ad] = self._pos.get(ad, self._base.get(ad, (0.0, 0.0)))
        self._drag = None
        self.config(cursor="")

    def _on_wheel(self, e):
        if e.state & 0x0004:
            self._zoom(1.1 if e.delta > 0 else 0.9)
        else:
            self.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def _zoom(self, k):
        self._scale = max(0.25, min(3.0, self._scale * k))
        self._draw()

    def zoom_in(self):
        self._zoom(1.2)

    def zoom_out(self):
        self._zoom(1 / 1.2)

    def zoom_reset(self):
        self._scale = 1.0
        self._draw()

    def zoom_fit(self):
        self._scale = 1.0
        self._draw()
        bbox = self.bbox("all")
        if not bbox:
            return
        gw, gh = max(1, self.winfo_width()), max(1, self.winfo_height())
        w, h = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
        self._scale = max(0.25, min(3.0, min(gw / w, gh / h) * 0.95))
        self._draw()
        self.xview_moveto(0)
        self.yview_moveto(0)
