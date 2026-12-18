"""Universe şema diyagramı — tablolar, join'ler, yıldız düzeni, sürükleme.

VERİ NEREDEN GELİYOR: `UniverseReader` data foundation'dan tabloları
(`tableInfos`), join'leri (`joins`) ve context'leri (`contexts`) çıkarır.
Bunlar ancak **İçeriği Oku (CMS)** yapıldıktan sonra dolar.

YERLEŞİM iki aşamalıdır:

1. **Yıldız yerleşimi** — join grafiği bağlı bileşenlere ayrılır; her bileşende
   en çok join'e sahip tablo merkeze, komşuları çevresine halka biçiminde.
2. **Çakışma çözme** — kutular gerçek boyutlarıyla ele alınıp üst üste binenler
   itilerek ayrılır (IDT'nin data foundation "auto arrange"ine benzer davranış).
   Bu adım olmadan kolonlar açıkken kutular birbirinin üstüne biniyordu.

Kullanıcı bir tabloyu sürüklerse konumu **elle sabitlenir** (`_manual`); yeniden
çizimlerde korunur. "Otomatik Düzenle" bu sabitlemeleri temizleyip 1+2'yi
yeniden çalıştırır.
"""

from __future__ import annotations

import math
import tkinter as tk

from . import theme as th
from .i18n import t

BOX_W = 250          # tablo kutusu genişliği (kolon adı + tip sığsın diye geniş)
ROW_H = 19           # kolon satırı yüksekliği — ferah
HEAD_H = 30          # başlık yüksekliği
PAD_Y = 10           # kutu alt boşluğu
MAX_COLS = 12        # kutuda gösterilecek en çok kolon
MARGIN = 34          # çakışma çözmede kutular arası en az boşluk
GAP = 90             # bileşenler arası boşluk

#: Kardinalite kodları → okunur etiket (SAP enum adları)
CARD_LABEL = {
    "C1_1": "1—1", "C1_N": "1—N", "CN_1": "N—1", "CN_N": "N—N",
    "CUNKNOWN": "?",
}

_KIND_BADGE = {
    "database": "", "derived": "⚙", "alias": "↗", "federated": "⇄",
}


def cardinality_label(code: str) -> str:
    return CARD_LABEL.get((code or "").upper(), (code or "").replace("C", "") or "?")


def build_graph(uni) -> tuple[dict, list]:
    """(tablo adı → TableInfo, join listesi) — yalnız iki ucu da bilinen join'ler."""
    tables = {ti.get("name", ""): ti for ti in (uni.table_infos or []) if ti.get("name")}
    joins = [j for j in (uni.joins or [])
             if j.get("left") in tables and j.get("right") in tables]
    return tables, joins


def box_size(ti: dict, show_cols: bool) -> tuple[float, float]:
    """Bir tablo kutusunun (genişlik, yükseklik) ölçüsü — yerleşim bunu kullanır."""
    if not show_cols:
        return BOX_W, HEAD_H + 8
    n = min(len(ti.get("columns") or []), MAX_COLS)
    extra = ROW_H if len(ti.get("columns") or []) > MAX_COLS else 0
    return BOX_W, HEAD_H + n * ROW_H + extra + PAD_Y


def resolve_overlaps(pos: dict, size: dict, rounds: int = 220,
                     margin: float = MARGIN) -> None:
    """Üst üste binen kutuları iterek ayırır (yerinde değiştirir).

    Basit ama kararlı: her turda çakışan çiftler bulunup en küçük eksende
    birbirinden uzaklaştırılır. IDT'nin auto-arrange'i gibi ızgaraya
    oturtmaz — yıldız biçimini korur, yalnız binmeyi giderir.
    """
    adlar = list(pos)
    for _ in range(rounds):
        carpisma = False
        for i in range(len(adlar)):
            a = adlar[i]
            ax, ay = pos[a]
            aw, ah = size[a]
            for k in range(i + 1, len(adlar)):
                b = adlar[k]
                bx, by = pos[b]
                bw, bh = size[b]
                # eksen bazlı örtüşme miktarı
                ox = min(ax + aw, bx + bw) - max(ax, bx) + margin
                oy = min(ay + ah, by + bh) - max(ay, by) + margin
                if ox <= 0 or oy <= 0:
                    continue
                carpisma = True
                if ox < oy:                     # yatayda ayır (daha az itme)
                    d = ox / 2 + 1
                    if ax < bx:
                        pos[a] = (ax - d, ay)
                        pos[b] = (bx + d, by)
                    else:
                        pos[a] = (ax + d, ay)
                        pos[b] = (bx - d, by)
                else:                           # dikeyde ayır
                    d = oy / 2 + 1
                    if ay < by:
                        pos[a] = (ax, ay - d)
                        pos[b] = (bx, by + d)
                    else:
                        pos[a] = (ax, ay + d)
                        pos[b] = (bx, by - d)
        if not carpisma:
            return


#: Eski ad — Data Foundation sayfası da bu çözücüyü kullanıyor
_resolve_overlaps = resolve_overlaps


def layout(tables: dict, joins: list, show_cols: bool = True) -> dict:
    """Tablo adı → (x, y) sol üst köşe. Yıldız düzeni + çakışma çözme."""
    size = {n: box_size(ti, show_cols) for n, ti in tables.items()}
    komsu: dict[str, set] = {n: set() for n in tables}
    for j in joins:
        komsu[j["left"]].add(j["right"])
        komsu[j["right"]].add(j["left"])

    yerler: dict[str, tuple[float, float]] = {}
    gorulen: set[str] = set()
    bilesenler: list[list[str]] = []
    for n in tables:
        if n in gorulen or not komsu[n]:
            continue
        yigin, grup = [n], []
        gorulen.add(n)
        while yigin:
            k = yigin.pop()
            grup.append(k)
            for m in komsu[k]:
                if m not in gorulen:
                    gorulen.add(m)
                    yigin.append(m)
        bilesenler.append(grup)
    bilesenler.sort(key=len, reverse=True)

    ox, oy, satir_h = 0.0, 0.0, 0.0
    for grup in bilesenler:
        merkez = max(grup, key=lambda n: (len(komsu[n]), -len(n)))
        halka1 = sorted(komsu[merkez])
        kalan = [n for n in grup if n != merkez and n not in halka1]

        # Yarıçap: komşu sayısı VE kutu yüksekliği ile büyür — kolonlar açıkken
        # kutular uzadığı için sabit yarıçap yetmiyordu.
        ort_h = sum(size[n][1] for n in halka1) / max(1, len(halka1))
        cevre = sum(max(size[n][0], size[n][1]) + MARGIN for n in halka1)
        r = max(260.0, cevre / (2 * math.pi), ort_h * 1.4)

        genislik = 2 * r + BOX_W * 2
        yukseklik = 2 * r + ort_h * 2 + 120
        cx, cy = ox + genislik / 2, oy + yukseklik / 2

        mw, mh = size[merkez]
        yerler[merkez] = (cx - mw / 2, cy - mh / 2)
        for i, n in enumerate(halka1):
            a = -math.pi / 2 + 2 * math.pi * i / max(1, len(halka1))
            w, h = size[n]
            yerler[n] = (cx + r * math.cos(a) - w / 2, cy + r * math.sin(a) - h / 2)
        for i, n in enumerate(kalan):
            ebeveyn = next((p for p in komsu[n] if p in yerler), merkez)
            px, py = yerler[ebeveyn]
            a = 2 * math.pi * i / max(1, len(kalan))
            yerler[n] = (px + (BOX_W + 110) * math.cos(a),
                         py + (size[n][1] + 90) * math.sin(a))

        ox += genislik + GAP
        satir_h = max(satir_h, yukseklik)
        if ox > 3200:
            ox, oy, satir_h = 0.0, oy + satir_h + GAP, 0.0

    # Bağlantısız tablolar: en alta ızgara
    yalniz = sorted(n for n in tables if not komsu[n])
    if yalniz:
        base_y = (max((y + size[n][1] for n, (x, y) in yerler.items()), default=0.0)
                  + GAP)
        sut = 6
        yuk = max(size[n][1] for n in yalniz) + MARGIN
        for i, n in enumerate(yalniz):
            yerler[n] = ((BOX_W + MARGIN) * (i % sut), base_y + yuk * (i // sut))

    resolve_overlaps(yerler, size)
    return yerler


class SchemaCanvas(tk.Canvas):
    """Şemayı çizer. Tablo tıklanınca `on_select(ad)`; sürüklenince taşınır."""

    def __init__(self, master, on_select=None, **kw):
        super().__init__(master, bg="white", highlightthickness=0, **kw)
        self.on_select = on_select
        self._scale = 1.0
        self._tables: dict = {}
        self._joins: list = []
        self._pos: dict = {}
        self._manual: set[str] = set()      # kullanıcının elle taşıdıkları
        self._selected = ""
        self._show_cols = True
        self._drag = None                   # (tablo, başlangıç fare, başlangıç konum)

        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Button-4>", lambda e: self._zoom(1.1))
        self.bind("<Button-5>", lambda e: self._zoom(0.9))

    # ------------------------------------------------------------- veri
    def render(self, uni, context_name: str = "", show_cols: bool = True,
               keep_positions: bool = False):
        """Universe'ü çizer.

        `keep_positions` yalnız kolon göster/gizle gibi görünüm değişimlerinde
        True verilir; kullanıcının elle taşıdığı kutular yerinde kalsın diye.
        """
        eski_pos, eski_manual = dict(self._pos), set(self._manual)
        self._show_cols = show_cols
        self._tables, joins = build_graph(uni) if uni is not None else ({}, [])

        if context_name and uni is not None:
            ctx = next((c for c in (uni.contexts or [])
                        if c.get("name") == context_name), None)
            if ctx:
                izin = set(ctx.get("joins") or [])
                joins = [j for j in joins if j.get("id") in izin]
        self._joins = joins

        if not self._tables:
            self._pos, self._manual = {}, set()
            self._draw()
            return
        self._pos = layout(self._tables, joins, show_cols)
        if keep_positions:
            self._manual = {n for n in eski_manual if n in self._pos}
            for n in self._manual:
                self._pos[n] = eski_pos[n]
        else:
            self._manual = set()
        self._draw()

    def auto_sort(self):
        """Elle taşımaları unutup yerleşimi baştan kurar (IDT auto-arrange gibi)."""
        if not self._tables:
            return
        self._manual = set()
        self._pos = layout(self._tables, self._joins, self._show_cols)
        self._draw()
        self.zoom_fit()

    def set_selected(self, name: str):
        self._selected = name
        self._draw()

    # ------------------------------------------------------------ çizim
    def _size(self, name: str) -> tuple[float, float]:
        return box_size(self._tables[name], self._show_cols)

    def _draw(self):
        self.delete("all")
        if not self._tables:
            self.create_text(24, 24, anchor="nw", fill=th.NEUTRAL_600,
                             font=th.f_body(10), text=t("schema.empty"))
            self.configure(scrollregion=(0, 0, 400, 200))
            return
        s = self._scale
        derece = {n: 0 for n in self._tables}
        for j in self._joins:
            derece[j["left"]] += 1
            derece[j["right"]] += 1

        # --- join çizgileri (kutuların altında kalsın diye önce) ---
        for j in self._joins:
            a, b = self._pos.get(j["left"]), self._pos.get(j["right"])
            if not a or not b:
                continue
            aw, ah = self._size(j["left"])
            bw, bh = self._size(j["right"])
            x1, y1 = (a[0] + aw / 2) * s, (a[1] + ah / 2) * s
            x2, y2 = (b[0] + bw / 2) * s, (b[1] + bh / 2) * s
            dis = (j.get("outerType") or "").upper() not in ("", "NO_OUTER", "NONE")
            self.create_line(x1, y1, x2, y2,
                             fill=th.MEASURE_BORDER if dis else th.ACCENT_400,
                             width=max(1, int(1.6 * s)),
                             dash=(5, 3) if dis else None, tags=("join",))
            etiket = cardinality_label(j.get("cardinality", ""))
            if j.get("shortcut"):
                etiket += " ⇢"
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            self.create_text(mx, my, text=etiket, font=th.f_label(max(7, int(9 * s))),
                             fill=th.ACCENT_700, tags=("join",))

        # --- tablo kutuları ---
        for name, ti in self._tables.items():
            p = self._pos.get(name)
            if not p:
                continue
            bw, bh = self._size(name)
            x, y, w, h = p[0] * s, p[1] * s, bw * s, bh * s
            secili = (name == self._selected)
            merkez = derece.get(name, 0) >= 3
            tag = ("tbl", "t:" + name)
            self.create_rectangle(
                x, y, x + w, y + h,
                fill=th.ACCENT_100 if merkez else "white",
                outline=th.ACCENT if secili else th.DIVIDER,
                width=3 if secili else 1, tags=tag)
            self.create_rectangle(x, y, x + w, y + HEAD_H * s,
                                  fill=th.ACCENT_800 if merkez else th.NEUTRAL_200,
                                  outline="", tags=tag)
            rozet = _KIND_BADGE.get(ti.get("kind", ""), "")
            baslik = (rozet + " " if rozet else "") + name
            if derece.get(name):
                baslik += f"  ({derece[name]})"
            if name in self._manual:
                baslik = "📌 " + baslik
            self.create_text(x + 10 * s, y + HEAD_H * s / 2, anchor="w",
                             text=baslik[:32],
                             fill="white" if merkez else th.TEXT,
                             font=th.f_body(max(7, int(10 * s)), "bold"), tags=tag)
            if not self._show_cols:
                continue

            cols = ti.get("columns") or []
            # Ad ve veri tipi ayrı sütunlarda: ad solda kırpılır, tip sağda —
            # böylece uzun adlarda üst üste binmiyor.
            tip_x = x + w - 10 * s
            ad_max = 24
            for i, c in enumerate(cols[:MAX_COLS]):
                cy = y + (HEAD_H + 5 + i * ROW_H) * s + ROW_H * s / 2
                pk = c.get("primaryKey")
                ad = ("🔑 " if pk else "") + str(c.get("name", ""))
                if len(ad) > ad_max:
                    ad = ad[:ad_max - 1] + "…"
                tip = str(c.get("dataType", "") or "")
                if not c.get("nullable", True):
                    tip += " *"
                self.create_text(x + 10 * s, cy, anchor="w", text=ad,
                                 font=th.f_body(max(6, int(9 * s)),
                                                "bold" if pk else "normal"),
                                 fill=th.TEXT if c.get("visible", True) else th.NEUTRAL_500,
                                 tags=tag)
                if tip:
                    self.create_text(tip_x, cy, anchor="e", text=tip[:14],
                                     font=th.f_label(max(6, int(8 * s))),
                                     fill=th.NEUTRAL_600, tags=tag)
            if len(cols) > MAX_COLS:
                cy = y + (HEAD_H + 5 + MAX_COLS * ROW_H) * s + ROW_H * s / 2
                self.create_text(x + 10 * s, cy, anchor="w",
                                 text=f"… {len(cols) - MAX_COLS} {t('schema.more')}",
                                 font=th.f_label(max(6, int(8 * s))),
                                 fill=th.NEUTRAL_600, tags=tag)

        bbox = self.bbox("all")
        if bbox:
            m = 60
            self.configure(scrollregion=(bbox[0] - m, bbox[1] - m,
                                         bbox[2] + m, bbox[3] + m))

    # --------------------------------------------------------- etkileşim
    def _table_at(self, x: float, y: float) -> str:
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
            self.scan_mark(e.x, e.y)        # boşluğa basıldıysa kaydır

    def _on_drag(self, e):
        if self._drag is None:
            self.scan_dragto(e.x, e.y, gain=1)
            return
        ad, sx, sy, (px, py) = self._drag
        x, y = self.canvasx(e.x), self.canvasy(e.y)
        self._pos[ad] = (px + (x - sx) / self._scale, py + (y - sy) / self._scale)
        self._manual.add(ad)
        self._draw()

    def _on_release(self, _e):
        self._drag = None
        self.config(cursor="")

    def _on_wheel(self, e):
        if e.state & 0x0004:                 # Ctrl basılı
            self._zoom(1.1 if e.delta > 0 else 0.9)
        else:
            self.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def _zoom(self, k: float):
        self._scale = max(0.3, min(2.5, self._scale * k))
        self._draw()

    def zoom_in(self):
        self._zoom(1.2)

    def zoom_out(self):
        self._zoom(1 / 1.2)

    def zoom_fit(self):
        """Tüm şemayı görünür alana sığdırır."""
        self._scale = 1.0
        self._draw()
        bbox = self.bbox("all")
        if not bbox:
            return
        gw, gh = max(1, self.winfo_width()), max(1, self.winfo_height())
        w, h = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
        self._scale = max(0.3, min(2.5, min(gw / w, gh / h) * 0.95))
        self._draw()
        self.xview_moveto(0)
        self.yview_moveto(0)


def to_mermaid(uni, context_name: str = "", only: set | None = None) -> str:
    """Şemayı Mermaid ER diyagramı olarak döker (belgeye yapıştırmak için).

    `only` verilirse yalnız o tablolar yazılır — Data Foundation sayfası
    böylece tek bir görünümü dışa aktarabiliyor.
    """
    tables, joins = build_graph(uni)
    if only is not None:
        tables = {n: ti for n, ti in tables.items() if n in only}
        joins = [j for j in joins if j["left"] in tables and j["right"] in tables]
    if context_name:
        ctx = next((c for c in (uni.contexts or [])
                    if c.get("name") == context_name), None)
        if ctx:
            izin = set(ctx.get("joins") or [])
            joins = [j for j in joins if j.get("id") in izin]

    def gu(s: str) -> str:                    # Mermaid güvenli tanımlayıcı
        out = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in s)
        return out or "T"

    satir = ["erDiagram"]
    for name, ti in tables.items():
        satir.append(f"    {gu(name)} {{")
        for c in (ti.get("columns") or []):
            tip = gu(str(c.get("dataType") or "unknown"))
            ad = gu(str(c.get("name") or ""))
            son = ' PK "birincil anahtar"' if c.get("primaryKey") else ""
            satir.append(f"        {tip} {ad}{son}")
        satir.append("    }")
    kod = {"C1_1": "||--||", "C1_N": "||--o{", "CN_1": "}o--||", "CN_N": "}o--o{"}
    for j in joins:
        rel = kod.get((j.get("cardinality") or "").upper(), "}o--o{")
        etiket = (j.get("expression") or j.get("cardinality") or "join")
        etiket = etiket.replace('"', "'")[:60]
        satir.append(f'    {gu(j["left"])} {rel} {gu(j["right"])} : "{etiket}"')
    return "\n".join(satir)
