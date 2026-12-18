"""Diyagram tuvali — şema ve veri temeli çizimlerinin ortak tabanı.

NEDEN QGraphicsScene, BITMAP TUVAL DEĞİL
    Eski Tk sürümü her yeniden çizimde `canvas.delete("all")` yapıp bütün
    dikdörtgenleri ve yazıları ölçek çarpanıyla yeniden kuruyordu. İki sonucu
    vardı: (1) yakınlaştırınca yazılar pikselleşiyor, (2) 300 tablolu bir data
    foundation'da her tekerlek tıkırtısı binlerce tuval nesnesini yeniden
    yaratıyordu. Qt'nin sahne grafiğinde geometri SAHNE BİRİMİNDE bir kez
    kurulur, yakınlaştırma yalnız bir dönüşüm matrisidir: her ölçekte vektör
    keskinliği, taşımada yalnız kirlenen dikdörtgenin yeniden çizimi.

SAHNE BİRİMİ
    1 sahne birimi = `T.px(1)`, yani arayüz ölçeğiyle birlikte büyür. `.unx`
    içinden gelen GERÇEK IDT konumları da aynı çarpanla ölçeklenir
    (`scale_point`), yoksa ölçek 1.60'ta kutular büyür ama konumlar yerinde
    kalıp üst üste binerdi.

YAZI TİPİ GLİFİ YOK
    Kutulardaki rozetler (türetilmiş tablo, alias, federated) ve birincil
    anahtar işareti emoji/dingbat DEĞİL. 16.12.2026'da kurulu exe'de Segoe
    Fluent glifleri bulunamayıp CJK yedeklemesine düşmüştü; burada her işaret
    ya `icons` setinden çizilir ya da doğrudan QPainterPath'tir.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen,
    QPolygonF, QTransform,
)
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsScene, QGraphicsView, QSizePolicy,
    QStyleOptionGraphicsItem, QWidget,
)

from . import icons
from . import tokens as T
from . import widgets as W
from .style import ui_font
from ..ui import i18n
from ..ui.i18n import t

# --------------------------------------------------------------------- metin
i18n.register({
    "diag.zoom_in": {"tr": "Yakınlaştır", "en": "Zoom in"},
    "diag.zoom_out": {"tr": "Uzaklaştır", "en": "Zoom out"},
    "diag.zoom_fit": {"tr": "Ekrana sığdır", "en": "Fit to view"},
    "diag.zoom_reset": {"tr": "Gerçek boyut (%100)", "en": "Actual size (100%)"},
    "diag.image": {"tr": "Görüntü", "en": "Image"},
    "diag.image_title": {"tr": "Diyagramı görüntü olarak kaydet",
                         "en": "Save diagram as image"},
    "diag.image_png": {"tr": "PNG görüntüsü", "en": "PNG image"},
    "diag.image_svg": {"tr": "SVG çizimi (vektör)", "en": "SVG drawing (vector)"},
    "diag.saved": {"tr": "Diyagram kaydedildi:", "en": "Diagram saved:"},
    "diag.save_error": {"tr": "Diyagram kaydedilemedi:",
                        "en": "Could not save diagram:"},
    "diag.hint": {
        "tr": "Boşluğu sürükleyerek kaydırın  ·  Ctrl + tekerlek yakınlaştırır  "
              "·  kutuları sürükleyerek taşıyın",
        "en": "Drag the background to pan  ·  Ctrl + wheel zooms  ·  drag a box "
              "to move it"},
    "diag.pinned": {"tr": "elle taşındı — Otomatik Düzenle sıfırlar",
                    "en": "moved by hand — Auto Arrange resets it"},
    "diag.hub": {"tr": "merkez tablo", "en": "hub table"},
    "diag.joins_n": {"tr": "join", "en": "joins"},
    "diag.outer": {"tr": "dış join", "en": "outer join"},
    "diag.inherited_label": {"tr": "Devralma", "en": "Inheritance"},
    "diag.contexts_n": {"tr": "context", "en": "contexts"},
    "diag.image_hint": {"tr": "PNG iki kat çözünürlükte, SVG sınırsız ölçeklenir.",
                        "en": "PNG is rendered at 2x, SVG scales without limit."},
})


# ------------------------------------------------------------------ yardımcı
def qcolor(css: str, alpha: float = 1.0) -> QColor:
    """Belirteç rengini QColor'a çevirir.

    `style._qcolor` aynı işi yapıyor ama özel; çizim tarafı belirteçleri ham
    kullanmak zorunda olduğundan burada kendi dönüştürücümüz var.
    """
    s = (css or "").strip()
    if s.startswith("rgba"):
        parts = [p.strip() for p in s[s.index("(") + 1:s.rindex(")")].split(",")]
        r, g, b = (int(float(p)) for p in parts[:3])
        a = float(parts[3]) if len(parts) > 3 else 1.0
        col = QColor(r, g, b, int(round(a * 255)))
    else:
        col = QColor(s)
    if alpha < 1.0:
        col.setAlphaF(col.alphaF() * alpha)
    return col


def scale_point(x: float, y: float) -> tuple[float, float]:
    """IDT'den gelen ham konumu sahne birimine çevirir."""
    k = T.scale()
    return x * k, y * k


_FONTS: dict[tuple[str, float], QFont] = {}


def diagram_font(role: str) -> QFont:
    """Rol yazı tipi — çizimde her kare çağrıldığı için önbellekli."""
    key = (role, T.scale())
    f = _FONTS.get(key)
    if f is None:
        f = ui_font(role)
        _FONTS[key] = f
    return f


def strip_glyph(text: str) -> str:
    """Ortak metin tablosundaki süs glifini (⬇ ⬆ ⇄ …) baştan atar.

    NEDEN: metinler Tk döneminden kalma ok önekleri taşıyor. Qt arayüzünde
    düğme simgesi `icons` setinden ÇİZİLİYOR; metinde bir de glif kalınca hem
    iki simge yan yana görünüyor hem de yazı tipi o glifi bulamazsa kutucuk
    çıkıyor (16.12.2026'da kurulu exe'de yaşanan CJK yedeklemesi).
    """
    s = (text or "").strip()
    while s and not (s[0].isalnum() or s[0] in "(["):
        s = s[1:].lstrip()
    return s or (text or "").strip()


def elide(text: str, width: float, fm: QFontMetricsF) -> str:
    """Metni verilen SAHNE genişliğine sığdırır (ölçülerek, karakter sayarak değil).

    Tk sürümündeki `_fit` ile aynı iş: "i" ile "W" aynı sayılmaz.
    """
    if width <= 0 or not text:
        return ""
    if fm.horizontalAdvance(text) <= width:
        return text
    return fm.elidedText(text, Qt.ElideRight, width)


# OKUNABİLİRLİK EŞİKLERİ — EKRAN pikseli cinsinden.
# Burada bilerek `T.px()` KULLANILMIYOR: bunlar yerleşim ölçüsü değil, GÖZÜN
# sınırı. Arayüz ölçeği 1.45'e çıkınca kutular da yazılar da büyür; eşiği de
# büyütmek "ölçeği artırdım ama diyagram boşaldı" sonucunu veriyordu. Ekranda
# bu kadar pikselden incesi zaten okunmaz; çizmemek bulanık lapadan iyidir
# (IDT de böyle davranır, Tk sürümünde de 6.5 piksellik aynı eşik vardı).
MIN_ROW_PX = 7.0        # bir kolon satırının en az ekran yüksekliği
MIN_BOX_W_PX = 30.0     # kutunun en az ekran genişliği (başlık için)
MIN_BOX_H_PX = 12.0     # kutunun en az ekran yüksekliği

#: Tablo türü → `icons` setindeki çizim. Tk'deki ⚙ ↗ ⇄ ▦ glifleri yerine.
KIND_ICON = {
    "database": "database",
    "derived": "settings",
    "alias": "external",
    "federated": "shuffle",
}

#: Kardinalite kodları → okunur etiket (SAP enum adları)
CARD_LABEL = {
    "C1_1": "1—1", "C1_N": "1—N", "CN_1": "N—1", "CN_N": "N—N",
    "CUNKNOWN": "?",
}


def cardinality_label(code: str) -> str:
    return CARD_LABEL.get((code or "").upper(), (code or "").replace("C", "") or "?")


def card_ends(code: str) -> tuple[str, str]:
    """Kardinalite kodunu (sol_uç, sağ_uç) işaretlerine çevirir."""
    c = (code or "").upper()
    return {"C1_1": ("1", "1"), "C1_N": ("1", "N"),
            "CN_1": ("N", "1"), "CN_N": ("N", "N")}.get(c, ("", ""))


def is_outer(join: dict) -> bool:
    """Join dış (outer) mı? Boş/NO_OUTER/NONE dışındaki her değer dıştır."""
    return (join.get("outerType") or "").upper() not in ("", "NO_OUTER", "NONE")


# ------------------------------------------------------------------ graf/dökme
# NEDEN KOPYA: bu dört işlev eski `ui/schema.py` içinde duruyor ama o modül
# `import tkinter` ile başlıyor. Qt arayüzünün Tk'ye hiç bağımlı olmaması için
# saf mantık buraya taşındı; Tk sayfası kendi kopyasıyla yedek olarak yaşıyor.
def build_graph(uni) -> tuple[dict, list]:
    """(tablo adı → TableInfo, join listesi) — yalnız iki ucu da bilinen join'ler."""
    tables = {ti.get("name", ""): ti
              for ti in (getattr(uni, "table_infos", None) or []) if ti.get("name")}
    joins = [j for j in (getattr(uni, "joins", None) or [])
             if j.get("left") in tables and j.get("right") in tables]
    return tables, joins


def context_filter(uni, context_name: str, joins: list) -> list:
    """Bir context seçiliyse yalnız o context'e ait join'leri bırakır."""
    if not context_name or uni is None:
        return joins
    ctx = next((c for c in (getattr(uni, "contexts", None) or [])
                if c.get("name") == context_name), None)
    if not ctx:
        return joins
    izin = set(ctx.get("joins") or [])
    return [j for j in joins if j.get("id") in izin]


def to_mermaid(uni, context_name: str = "", only: set | None = None) -> str:
    """Şemayı Mermaid ER diyagramı olarak döker (belgeye yapıştırmak için).

    `only` verilirse yalnız o tablolar yazılır — Veri Temeli sayfası böylece
    tek bir görünümü dışa aktarabiliyor.
    """
    tables, joins = build_graph(uni)
    if only is not None:
        tables = {n: ti for n, ti in tables.items() if n in only}
        joins = [j for j in joins if j["left"] in tables and j["right"] in tables]
    joins = context_filter(uni, context_name, joins)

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


# ------------------------------------------------------------------ veri yapıları
@dataclass
class ColumnRow:
    """Kutuda bir kolon satırı."""
    name: str
    data_type: str = ""
    primary_key: bool = False
    visible: bool = True
    nullable: bool = True
    calculated: bool = False


@dataclass
class NodeSpec:
    """Bir tablo kutusu — konumu, içeriği ve vurgu durumu."""
    name: str
    kind: str = "database"
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0           # 0 → ölçülerdeki varsayılan genişlik
    columns: list[ColumnRow] = field(default_factory=list)
    hidden_count: int = 0        # kutuya sığmayan kolon sayısı ("… N kolon daha")
    degree: int = 0              # bu tabloya bağlı join sayısı
    hub: bool = False            # merkez tablo (yıldızın göbeği)
    pinned: bool = False         # kullanıcı elle taşıdı
    tooltip: str = ""


@dataclass
class EdgeSpec:
    """İki kutu arasındaki join."""
    left: str
    right: str
    cardinality: str = ""
    outer: str = ""
    shortcut: bool = False
    tooltip: str = ""


@dataclass(frozen=True)
class Metrics:
    """Kutu geometrisi — hepsi sahne birimi (yani `T.px`) cinsinden.

    İki sayfa farklı ölçü kullanıyor: şema kutuları geniş ve ferah (üretilmiş
    yerleşim yer sıkıntısı çekmez), veri temeli kutuları IDT'nin kendi dar
    ölçüsünde (gerçek konumlar o ölçüye göre kaydedilmiş).
    """
    width: float
    head_h: float
    row_h: float
    pad_x: float
    pad_top: float
    pad_bottom: float
    max_cols: int

    def height(self, rows: int) -> float:
        return self.head_h + self.pad_top + rows * self.row_h + self.pad_bottom


def schema_metrics() -> Metrics:
    """Şema diyagramı ölçüleri (Tk: BOX_W 250 · HEAD_H 30 · ROW_H 19)."""
    return Metrics(width=T.px(250), head_h=T.px(30), row_h=T.px(19),
                   pad_x=T.px(10), pad_top=T.px(5), pad_bottom=T.px(5),
                   max_cols=12)


def foundation_metrics() -> Metrics:
    """Veri temeli ölçüleri (Tk: MIN_W 150 · HEAD_H 24 · ROW_H 17)."""
    return Metrics(width=T.px(150), head_h=T.px(24), row_h=T.px(17),
                   pad_x=T.px(6), pad_top=0, pad_bottom=T.px(8),
                   max_cols=40)


def node_size(spec: NodeSpec, m: Metrics) -> tuple[float, float]:
    """Kutunun (genişlik, yükseklik) ölçüsü — yerleşim hesabı bunu kullanır."""
    rows = len(spec.columns) + (1 if spec.hidden_count else 0)
    return (spec.width or m.width), m.height(rows)


# ------------------------------------------------------------ yerleşim motoru
# Çakışma çözmede kutular arası en az boşluk ve bileşenler arası açıklık.
# `T.SP` gibi ÖLÇEKLENMEMİŞ sayılardır; kullanırken `T.px()` ile geçirilir
# (yerleşimin tamamı arayüz ölçeğiyle birlikte büyüsün diye).
SCHEMA_MARGIN = 34
FOUNDATION_MARGIN = 26
COMPONENT_GAP = 90


def resolve_overlaps(pos: dict, size: dict, rounds: int = 220,
                     margin: float = SCHEMA_MARGIN) -> None:
    """Üst üste binen kutuları iterek ayırır (yerinde değiştirir).

    Basit ama kararlı: her turda çakışan çiftler bulunup en küçük eksende
    birbirinden uzaklaştırılır. IDT'nin auto-arrange'i gibi ızgaraya oturtmaz
    — yıldız biçimini (ya da veri temelinde IDT düzenini) korur, yalnız binmeyi
    giderir.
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


def overlapping(pos: dict, size: dict) -> bool:
    """Herhangi iki kutu üst üste biniyor mu?"""
    adlar = list(pos)
    for i in range(len(adlar)):
        a = adlar[i]
        ax, ay = pos[a]
        aw, ah = size[a]
        for k in range(i + 1, len(adlar)):
            b = adlar[k]
            bx, by = pos[b]
            bw, bh = size[b]
            if (min(ax + aw, bx + bw) - max(ax, bx) > 0
                    and min(ay + ah, by + bh) - max(ay, by) > 0):
                return True
    return False


def star_layout(size: dict, joins: Sequence[dict], margin: float = SCHEMA_MARGIN,
                box_w: float = 0.0) -> dict:
    """Tablo adı → (x, y) sol üst köşe. Yıldız düzeni + çakışma çözme.

    Join grafiği bağlı bileşenlere ayrılır; her bileşende en çok join'e sahip
    tablo merkeze, komşuları çevresine halka biçiminde dizilir. Bağlantısız
    tablolar en alta ızgaraya konur.
    """
    box_w = box_w or (max((w for w, _h in size.values()), default=0.0) or 1.0)
    komsu: dict[str, set] = {n: set() for n in size}
    for j in joins:
        if j["left"] in komsu and j["right"] in komsu:
            komsu[j["left"]].add(j["right"])
            komsu[j["right"]].add(j["left"])

    yerler: dict[str, tuple[float, float]] = {}
    gorulen: set[str] = set()
    bilesenler: list[list[str]] = []
    for n in size:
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

    gap = COMPONENT_GAP * T.scale()
    satir_genislik = box_w * 13           # Tk'deki 3200 px sınırının ölçekli hâli
    ox, oy, satir_h = 0.0, 0.0, 0.0
    for grup in bilesenler:
        merkez = max(grup, key=lambda n: (len(komsu[n]), -len(n)))
        halka1 = sorted(komsu[merkez])
        kalan = [n for n in grup if n != merkez and n not in halka1]

        # Yarıçap komşu sayısı VE kutu yüksekliğiyle büyür — kolonlar açıkken
        # kutular uzadığı için sabit yarıçap yetmiyordu.
        ort_h = sum(size[n][1] for n in halka1) / max(1, len(halka1))
        cevre = sum(max(size[n][0], size[n][1]) + margin for n in halka1)
        r = max(box_w * 1.04, cevre / (2 * math.pi), ort_h * 1.4)

        genislik = 2 * r + box_w * 2
        yukseklik = 2 * r + ort_h * 2 + gap * 1.33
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
            yerler[n] = (px + (box_w + gap * 1.22) * math.cos(a),
                         py + (size[n][1] + gap) * math.sin(a))

        ox += genislik + gap
        satir_h = max(satir_h, yukseklik)
        if ox > satir_genislik:
            ox, oy, satir_h = 0.0, oy + satir_h + gap, 0.0

    # Bağlantısız tablolar: en alta ızgara
    yalniz = sorted(n for n in size if not komsu[n])
    if yalniz:
        base_y = (max((y + size[n][1] for n, (x, y) in yerler.items()), default=0.0)
                  + gap)
        sut = 6
        yuk = max(size[n][1] for n in yalniz) + margin
        for i, n in enumerate(yalniz):
            yerler[n] = ((box_w + margin) * (i % sut), base_y + yuk * (i // sut))

    resolve_overlaps(yerler, size, margin=margin)
    return yerler


# ------------------------------------------------------------------ çizim: kutu
class TableNode(QGraphicsItem):
    """Bir tablo kutusu. Sürüklenebilir, seçilebilir, her ölçekte keskin."""

    def __init__(self, spec: NodeSpec, metrics: Metrics, variant: str = "schema"):
        super().__init__()
        self.spec = spec
        self.m = metrics
        self.variant = variant
        self._w, self._h = node_size(spec, metrics)
        self.edges: list[JoinEdge] = []
        self._press_pos: QPointF | None = None
        self.setFlags(QGraphicsItem.ItemIsMovable
                      | QGraphicsItem.ItemIsSelectable
                      | QGraphicsItem.ItemSendsGeometryChanges)
        self.setCursor(Qt.SizeAllCursor)
        self.setZValue(10)
        self.setPos(spec.x, spec.y)
        if spec.tooltip:
            self.setToolTip(spec.tooltip)

    # -- geometri -------------------------------------------------------
    @property
    def name(self) -> str:
        return self.spec.name

    def size(self) -> tuple[float, float]:
        return self._w, self._h

    def boundingRect(self) -> QRectF:
        # Seçim halkası kutunun dışına taştığı için pay bırakılır.
        pad = T.px(4)
        return QRectF(-pad, -pad, self._w + 2 * pad, self._h + 2 * pad)

    def center(self) -> QPointF:
        return self.pos() + QPointF(self._w / 2, self._h / 2)

    def rect_scene(self) -> QRectF:
        return QRectF(self.pos().x(), self.pos().y(), self._w, self._h)

    # -- olaylar ---------------------------------------------------------
    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            for e in self.edges:
                e.refresh()
        elif change == QGraphicsItem.ItemSelectedHasChanged:
            # Seçili kutu en üste gelsin; kalabalık şemada kenarlığı kaybolmasın
            self.setZValue(20 if value else 10)
            self.update()
        return super().itemChange(change, value)

    def mousePressEvent(self, e):
        self._press_pos = QPointF(self.pos())
        sc = self.scene()
        if isinstance(sc, DiagramScene):
            sc.node_clicked.emit(self.spec.name)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        sc = self.scene()
        if (isinstance(sc, DiagramScene) and self._press_pos is not None
                and self.pos() != self._press_pos):
            sc.node_moved.emit(self.spec.name, self.pos().x(), self.pos().y())
        self._press_pos = None

    # -- çizim ------------------------------------------------------------
    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget=None):
        p = T.palette()
        s = self.spec
        lod = QStyleOptionGraphicsItem.levelOfDetailFromTransform(
            painter.worldTransform())
        secili = self.isSelected()
        painter.setRenderHint(QPainter.Antialiasing, True)

        body = QRectF(0, 0, self._w, self._h)
        rad = T.px(T.R.ctl)

        # --- gövde ---------------------------------------------------------
        if self.variant == "schema":
            dolgu = qcolor(p.accent_tint if s.hub else p.surface)
            kenar = qcolor(p.accent if secili else p.line)
        else:
            dolgu = qcolor(p.surface)
            kenar = qcolor(p.accent if secili else p.line_strong)
        kalem = QPen(kenar, T.px(2.5) if secili else T.px(1))
        kalem.setJoinStyle(Qt.RoundJoin)
        painter.setPen(kalem)
        painter.setBrush(dolgu)
        painter.drawRoundedRect(body, rad, rad)

        # --- başlık şeridi -------------------------------------------------
        head = QRectF(0, 0, self._w, self.m.head_h)
        yol = QPainterPath()
        yol.addRoundedRect(body, rad, rad)
        kirp = QPainterPath()
        kirp.addRect(head)
        painter.save()
        painter.setClipPath(yol.intersected(kirp))
        if self.variant == "schema":
            bas_bg = p.accent if s.hub else p.surface_alt
            bas_fg = p.ink_on_accent if s.hub else p.ink
        else:
            tur = (s.kind or "database").lower()
            bas_bg = p.accent_tint if tur == "database" else p.measure_bg
            bas_fg = p.ink
        painter.setPen(Qt.NoPen)
        painter.setBrush(qcolor(bas_bg))
        painter.drawRect(head)
        painter.restore()
        # Başlık ile gövde arasındaki saç teli — iki alanı ayırır
        painter.setPen(QPen(qcolor(p.accent_line if (self.variant == "schema"
                                                     and s.hub) else p.line),
                            T.px(1)))
        painter.drawLine(QPointF(T.px(1), self.m.head_h),
                         QPointF(self._w - T.px(1), self.m.head_h))

        # Çok uzaktan yazı okunmaz (bkz. MIN_* eşikleri)
        if lod * self._w < MIN_BOX_W_PX or lod * self._h < MIN_BOX_H_PX:
            return

        # --- başlık içeriği -------------------------------------------------
        x = self.m.pad_x
        ic_w = self._w - 2 * self.m.pad_x
        ikon = KIND_ICON.get((s.kind or "database").lower(), "table")
        ik_boy = min(self.m.head_h * 0.52, T.px(14))
        if ic_w > ik_boy * 3:
            self._draw_icon(painter, ikon,
                            QRectF(x, (self.m.head_h - ik_boy) / 2, ik_boy, ik_boy),
                            bas_fg, lod)
            x += ik_boy + T.px(T.SP.xs)
            ic_w = self._w - self.m.pad_x - x

        sag_metin = ""
        if s.degree:
            sag_metin = f"({s.degree})"
        bas_font = diagram_font("body_em")
        fm = QFontMetricsF(bas_font)
        if sag_metin:
            ic_w -= fm.horizontalAdvance(sag_metin) + T.px(T.SP.sm)
        if s.pinned:
            ic_w -= T.px(T.SP.md)

        painter.setFont(bas_font)
        painter.setPen(QPen(qcolor(bas_fg)))
        painter.drawText(QRectF(x, 0, max(0.0, ic_w), self.m.head_h),
                         Qt.AlignVCenter | Qt.AlignLeft,
                         elide(s.name, max(0.0, ic_w), fm))
        if sag_metin:
            painter.setFont(diagram_font("label"))
            painter.setPen(QPen(qcolor(bas_fg, 0.75)))
            painter.drawText(
                QRectF(0, 0, self._w - self.m.pad_x
                       - (T.px(T.SP.md) if s.pinned else 0), self.m.head_h),
                Qt.AlignVCenter | Qt.AlignRight, sag_metin)
        if s.pinned:
            # Elle taşınmış kutu: küçük dolu nokta (emoji raptiye yerine)
            painter.setPen(Qt.NoPen)
            painter.setBrush(qcolor(p.warn))
            d = T.px(4)
            painter.drawEllipse(QPointF(self._w - self.m.pad_x / 2 - d / 2,
                                        self.m.head_h / 2), d / 2, d / 2)

        # --- kolon satırları --------------------------------------------------
        if not s.columns and not s.hidden_count:
            return
        if lod * self.m.row_h < MIN_ROW_PX:
            return                        # bu uzaklıkta satır okunmaz

        ad_font = diagram_font("body")
        ad_font_pk = diagram_font("body_em")
        tip_font = diagram_font("small")
        fm_ad = QFontMetricsF(ad_font)
        fm_pk = QFontMetricsF(ad_font_pk)
        fm_tip = QFontMetricsF(tip_font)
        pk_mark = T.px(7)                 # birincil anahtar işaretinin yeri

        y = self.m.head_h + self.m.pad_top
        for c in s.columns:
            satir = QRectF(0, y, self._w, self.m.row_h)
            tip = c.data_type or ""
            if self.variant == "schema" and tip and not c.nullable:
                tip += " *"               # NOT NULL — Tk'deki yıldız
            tip_w = (fm_tip.horizontalAdvance(tip) + T.px(T.SP.sm)) if tip else 0.0
            ad_x = self.m.pad_x + (pk_mark if c.primary_key else 0)
            ad_w = self._w - ad_x - self.m.pad_x - tip_w

            if c.primary_key:
                # Anahtar işareti: küçük baklava (🔑 emojisi yerine, glif bağımsız)
                painter.setPen(Qt.NoPen)
                painter.setBrush(qcolor(p.accent))
                d = T.px(5)
                cx, cy = self.m.pad_x + d / 2, y + self.m.row_h / 2
                rhomb = QPainterPath()
                rhomb.moveTo(cx, cy - d / 2)
                rhomb.lineTo(cx + d / 2, cy)
                rhomb.lineTo(cx, cy + d / 2)
                rhomb.lineTo(cx - d / 2, cy)
                rhomb.closeSubpath()
                painter.drawPath(rhomb)

            renk = p.ink if c.visible else p.ink_3
            painter.setFont(ad_font_pk if c.primary_key else ad_font)
            painter.setPen(QPen(qcolor(renk)))
            metin = elide(c.name, ad_w, fm_pk if c.primary_key else fm_ad)
            if metin:
                painter.drawText(QRectF(ad_x, y, max(0.0, ad_w), self.m.row_h),
                                 Qt.AlignVCenter | Qt.AlignLeft, metin)
            if tip and tip_w < self._w * 0.62:
                painter.setFont(tip_font)
                painter.setPen(QPen(qcolor(p.ink_3)))
                painter.drawText(
                    QRectF(0, y, self._w - self.m.pad_x, self.m.row_h),
                    Qt.AlignVCenter | Qt.AlignRight,
                    elide(tip, self._w * 0.5, fm_tip))
            y = satir.bottom()

        if s.hidden_count:
            painter.setFont(tip_font)
            painter.setPen(QPen(qcolor(p.ink_3)))
            painter.drawText(
                QRectF(self.m.pad_x, y, self._w - 2 * self.m.pad_x, self.m.row_h),
                Qt.AlignVCenter | Qt.AlignLeft,
                f"… {s.hidden_count} {t('schema.more')}")

    @staticmethod
    def _draw_icon(painter: QPainter, name: str, rect: QRectF, color: str,
                   lod: float) -> None:
        """Simgeyi O ANKİ yakınlaştırmaya göre çözünürlükte çizer.

        Sabit boyda bir pixmap'i büyütmek bulanıklaşır; `icons.pixmap` zaten
        önbellekli olduğundan ölçeği basamaklara yuvarlayıp (en çok birkaç
        giriş) her yakınlaştırmada keskin simge alıyoruz.
        """
        kademe = max(0.5, min(6.0, round(lod * 4) / 4))
        boy = max(6, int(round(rect.width() * kademe)))
        pm = icons.pixmap(name, boy, color, 1.0, 2.0)
        painter.drawPixmap(rect, pm, QRectF(pm.rect()))


# ----------------------------------------------------------------- çizim: join
class JoinEdge(QGraphicsItem):
    """İki kutu arasındaki join çizgisi.

    İki biçim var ve ikisi de korunuyor:
      * `center`  — şema diyagramı: merkezden merkeze, orta noktada
                    kardinalite etiketi (Tk SchemaCanvas davranışı).
      * `edge`    — veri temeli: kutu KENARINDAN kenara, uçlarda IDT'nin
                    kardinalite işaretleri (bir ucu çizgi, N ucu kargaayağı).
    """

    def __init__(self, spec: EdgeSpec, a: TableNode, b: TableNode,
                 mode: str = "center"):
        super().__init__()
        self.spec = spec
        self.a, self.b = a, b
        self.mode = mode
        self._p1 = QPointF()
        self._p2 = QPointF()
        self._rect = QRectF()
        self.setZValue(-1)
        # Çizgi fare almaz: boşluğa basıp kaydırmayı engellemesin. İpucu
        # (tooltip) yine görünür, onu sahne kendi arıyor.
        self.setAcceptedMouseButtons(Qt.NoButton)
        if spec.tooltip:
            self.setToolTip(spec.tooltip)
        a.edges.append(self)
        b.edges.append(self)
        self.refresh()

    # -- geometri -------------------------------------------------------
    def refresh(self) -> None:
        self.prepareGeometryChange()
        ar, br = self.a.rect_scene(), self.b.rect_scene()
        if self.mode == "edge":
            self._p1 = _edge_point(ar, br.center())
            self._p2 = _edge_point(br, ar.center())
        else:
            self._p1 = ar.center()
            self._p2 = br.center()
        pad = T.px(26)                    # etiket hapı + kargaayağı payı
        self._rect = QRectF(self._p1, self._p2).normalized().adjusted(
            -pad, -pad, pad, pad)
        self.update()

    def boundingRect(self) -> QRectF:
        return self._rect

    # -- çizim ------------------------------------------------------------
    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget=None):
        p = T.palette()
        dis = bool(self.spec.outer)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self.mode == "edge":
            temel = p.accent
        else:
            temel = p.accent_line
        kalem = QPen(qcolor(p.measure_line if dis else temel), T.px(1.5))
        kalem.setCapStyle(Qt.RoundCap)
        if dis:
            # Dış join kesik çizgi — Tk'deki dash (5,3)/(6,3) karşılığı
            kalem.setDashPattern([4.0, 3.0])
        painter.setPen(kalem)
        painter.drawLine(self._p1, self._p2)

        lod = QStyleOptionGraphicsItem.levelOfDetailFromTransform(
            painter.worldTransform())
        if self.mode == "edge":
            sol, sag = card_ends(self.spec.cardinality)
            self._end_marker(painter, self._p1, self._p2, sol)
            self._end_marker(painter, self._p2, self._p1, sag)
            if self.spec.shortcut and lod * T.px(9) > MIN_ROW_PX:
                orta = (self._p1 + self._p2) / 2
                _draw_shortcut(painter, QPointF(orta.x(), orta.y() - T.px(8)),
                               self._p2 - self._p1, p.accent)
            return

        # --- şema: orta noktada kardinalite etiketi ------------------------
        etiket = cardinality_label(self.spec.cardinality)
        font = diagram_font("label")
        fm = QFontMetricsF(font)
        if lod * fm.height() < MIN_ROW_PX:
            return                        # etiket okunmayacak kadar küçük
        tw = fm.horizontalAdvance(etiket)
        th_ = fm.height()
        ek = T.px(11) if self.spec.shortcut else 0
        orta = (self._p1 + self._p2) / 2
        hap = QRectF(orta.x() - (tw + ek) / 2 - T.px(T.SP.xs),
                     orta.y() - th_ / 2 - T.px(1),
                     tw + ek + T.px(2 * T.SP.xs), th_ + T.px(2))
        # Etiket çizginin üstünde durduğu için arkasına yüzey rengi konur;
        # yoksa yoğun şemada rakamlar çizgilerin içinde kayboluyordu.
        painter.setPen(QPen(qcolor(p.accent_line if not dis else p.measure_line),
                            T.px(1)))
        painter.setBrush(qcolor(p.surface))
        r = hap.height() / 2
        painter.drawRoundedRect(hap, r, r)
        painter.setFont(font)
        painter.setPen(QPen(qcolor(p.accent if not dis else p.measure_fg)))
        painter.drawText(QRectF(hap.left(), hap.top(), tw + T.px(2 * T.SP.xs),
                                hap.height()),
                         Qt.AlignCenter, etiket)
        if self.spec.shortcut:
            _draw_shortcut(painter,
                           QPointF(hap.right() - T.px(7), hap.center().y()),
                           QPointF(1.0, 0.0), p.accent)

    def _end_marker(self, painter: QPainter, uc: QPointF, obur: QPointF,
                    kind: str) -> None:
        """Join ucuna kardinalite işareti: `1` çizgi, `N` kargaayağı."""
        if not kind:
            return
        p = T.palette()
        a = math.atan2(obur.y() - uc.y(), obur.x() - uc.x())
        L = T.px(9)
        painter.setBrush(Qt.NoBrush)
        if kind == "1":
            # doğrultuya dik kısa çizgi (IDT'deki "bir" ucu)
            painter.setPen(QPen(qcolor(p.accent), T.px(1.6), Qt.SolidLine,
                                Qt.RoundCap))
            px_, py = uc.x() + L * math.cos(a), uc.y() + L * math.sin(a)
            painter.drawLine(
                QPointF(px_ - L * math.sin(a) / 1.6, py + L * math.cos(a) / 1.6),
                QPointF(px_ + L * math.sin(a) / 1.6, py - L * math.cos(a) / 1.6))
        else:
            # kargaayağı: uçtan üç kısa çizgi
            painter.setPen(QPen(qcolor(p.accent), T.px(1.3), Qt.SolidLine,
                                Qt.RoundCap))
            for d in (-0.42, 0.0, 0.42):
                painter.drawLine(uc, QPointF(uc.x() + L * 1.7 * math.cos(a + d),
                                             uc.y() + L * 1.7 * math.sin(a + d)))


def _edge_point(rect: QRectF, hedef: QPointF) -> QPointF:
    """`hedef` yönünde dikdörtgenin KENARINDAKİ nokta.

    Merkezden hedefe çizilen doğrunun dikdörtgeni kestiği yer; çizgiler
    kutunun içinden başlamasın diye gerekli.
    """
    c = rect.center()
    dx, dy = hedef.x() - c.x(), hedef.y() - c.y()
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return c
    sx = (rect.width() / 2) / abs(dx) if dx else float("inf")
    sy = (rect.height() / 2) / abs(dy) if dy else float("inf")
    k = min(sx, sy)
    return QPointF(c.x() + dx * k, c.y() + dy * k)


def _draw_shortcut(painter: QPainter, at: QPointF, yon: QPointF,
                   color: str) -> None:
    """Kısayol join işareti — kesik gövdeli küçük ok (⇢ glifi yerine çizim)."""
    a = math.atan2(yon.y(), yon.x()) if (yon.x() or yon.y()) else 0.0
    L = T.px(9)
    painter.setBrush(Qt.NoBrush)
    kalem = QPen(qcolor(color), T.px(1.4), Qt.SolidLine, Qt.RoundCap)
    painter.setPen(kalem)
    ux, uy = math.cos(a), math.sin(a)
    bas = QPointF(at.x() - ux * L / 2, at.y() - uy * L / 2)
    son = QPointF(at.x() + ux * L / 2, at.y() + uy * L / 2)
    painter.drawLine(bas, QPointF(bas.x() + ux * L * 0.35, bas.y() + uy * L * 0.35))
    painter.drawLine(QPointF(bas.x() + ux * L * 0.55, bas.y() + uy * L * 0.55), son)
    ok = QPainterPath()
    k = T.px(3.2)
    ok.moveTo(son)
    ok.lineTo(son.x() - ux * k * 1.6 - uy * k, son.y() - uy * k * 1.6 + ux * k)
    ok.lineTo(son.x() - ux * k * 1.6 + uy * k, son.y() - uy * k * 1.6 - ux * k)
    ok.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.setBrush(qcolor(color))
    painter.drawPath(ok)


# ----------------------------------------------------------------------- sahne
class DiagramScene(QGraphicsScene):
    node_clicked = Signal(str)
    node_moved = Signal(str, float, float)


@dataclass
class DiagramModel:
    """Tuvale verilen tam içerik — kutular, join'ler ve ölçüler."""
    nodes: list[NodeSpec] = field(default_factory=list)
    edges: list[EdgeSpec] = field(default_factory=list)
    metrics: Metrics = field(default_factory=schema_metrics)
    variant: str = "schema"          # schema | foundation

    @property
    def edge_mode(self) -> str:
        return "center" if self.variant == "schema" else "edge"


# ------------------------------------------------------------------ görüntüleyici
class DiagramView(QGraphicsView):
    """Diyagram görüntüleyici — kaydırma, yakınlaştırma, sürükleme, dışa aktarma.

    KAYDIRMA/YAKINLAŞTIRMA SÖZLEŞMESİ (Tk sürümüyle aynı refleksler):
        * boşluğu sürükle → kaydır (el imleci)
        * tekerlek        → dikey kaydır,  Shift+tekerlek → yatay
        * Ctrl+tekerlek   → farenin ALTINDAKİ noktayı sabit tutarak yakınlaştır
        * kutuyu sürükle  → kutuyu taşı (konum sayfaya bildirilir)
        * çift tıklama    → ekrana sığdır
    """

    selected = Signal(str)
    moved = Signal(str, float, float)
    zoomed = Signal(float)

    def __init__(self, *, min_zoom: float = 0.25, max_zoom: float = 3.0,
                 empty_text: str = "", parent=None):
        super().__init__(parent)
        self.min_zoom, self.max_zoom = min_zoom, max_zoom
        self._empty = empty_text
        self._nodes: dict[str, TableNode] = {}
        self._edges: list[JoinEdge] = []
        self._model = DiagramModel(nodes=[], edges=[])
        self._panning = False
        self._pan_from = None

        sc = DiagramScene(self)
        sc.node_clicked.connect(self.selected.emit)
        sc.node_moved.connect(self.moved.emit)
        self.setScene(sc)

        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                            | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setViewportUpdateMode(QGraphicsView.BoundingRectViewportUpdate)
        self.setOptimizationFlag(QGraphicsView.DontSavePainterState, True)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(T.px(260), T.px(200))
        self.setFocusPolicy(Qt.StrongFocus)
        self.restyle()

    # -- içerik -----------------------------------------------------------
    def set_model(self, model: DiagramModel) -> None:
        """Sahneyi baştan kurar. Seçim, mümkünse korunur."""
        onceki = self.selected_name()
        sc = self.scene()
        sc.clear()                      # clear() nesneleri de siler
        self._nodes, self._edges = {}, []
        self._model = model
        for spec in model.nodes:
            node = TableNode(spec, model.metrics, model.variant)
            sc.addItem(node)
            self._nodes[spec.name] = node
        for e in model.edges:
            a, b = self._nodes.get(e.left), self._nodes.get(e.right)
            if a is None or b is None:
                continue
            edge = JoinEdge(e, a, b, model.edge_mode)
            sc.addItem(edge)
            self._edges.append(edge)
        self._sync_scene_rect()
        if onceki in self._nodes:
            self._nodes[onceki].setSelected(True)
        self.viewport().update()

    def clear(self) -> None:
        self.set_model(DiagramModel(nodes=[], edges=[],
                                    metrics=self._model.metrics,
                                    variant=self._model.variant))

    def node_positions(self) -> dict[str, tuple[float, float]]:
        return {n: (it.pos().x(), it.pos().y()) for n, it in self._nodes.items()}

    def node_names(self) -> list[str]:
        return list(self._nodes)

    def node(self, name: str) -> TableNode | None:
        return self._nodes.get(name)

    def set_pinned(self, name: str, on: bool = True) -> None:
        """Kutuyu "elle taşındı" olarak imler — sahneyi baştan kurmadan."""
        it = self._nodes.get(name)
        if it is not None and it.spec.pinned != on:
            it.spec.pinned = on
            it.update()

    def select(self, name: str) -> None:
        self.scene().clearSelection()
        it = self._nodes.get(name)
        if it is not None:
            it.setSelected(True)

    def selected_name(self) -> str:
        for n, it in self._nodes.items():
            if it.isSelected():
                return n
        return ""

    def center_on_node(self, name: str) -> None:
        it = self._nodes.get(name)
        if it is not None:
            self.centerOn(it.center())

    def set_empty_text(self, text: str) -> None:
        self._empty = text
        self.viewport().update()

    #: Diyagramın çevresindeki nefes payı. Sahne dikdörtgeni ile "sığdır"
    #: hedefi AYNI payı kullanır; farklı olsaydı tam sığdırdıktan hemen sonra
    #: bir kaydırma çubuğu belirip "sığmadı" izlenimi veriyordu.
    def _margin(self) -> float:
        return float(T.px(T.SP.xl))

    def _sync_scene_rect(self) -> None:
        r = self.scene().itemsBoundingRect()
        m = self._margin()
        self.scene().setSceneRect(r.adjusted(-m, -m, m, m)
                                  if not r.isEmpty() else QRectF())

    def content_rect(self) -> QRectF:
        r = self.scene().itemsBoundingRect()
        if r.isEmpty():
            return r
        m = self._margin()
        return r.adjusted(-m, -m, m, m)

    # -- yakınlaştırma -------------------------------------------------------
    def zoom(self) -> float:
        return self.transform().m11()

    def set_zoom(self, k: float) -> None:
        k = max(self.min_zoom, min(self.max_zoom, k))
        self.setTransform(QTransform().scale(k, k))
        self.zoomed.emit(k)

    def _apply(self, factor: float) -> None:
        hedef = max(self.min_zoom, min(self.max_zoom, self.zoom() * factor))
        oran = hedef / max(1e-6, self.zoom())
        if abs(oran - 1.0) < 1e-6:
            return
        self.scale(oran, oran)
        self.zoomed.emit(self.zoom())

    def zoom_in(self) -> None:
        self._center_anchor(lambda: self._apply(1.2))

    def zoom_out(self) -> None:
        self._center_anchor(lambda: self._apply(1 / 1.2))

    def zoom_reset(self) -> None:
        self.set_zoom(1.0)

    def zoom_fit(self) -> None:
        """Tüm diyagramı görünür alana sığdırır."""
        r = self.content_rect()
        if r.isEmpty():
            self.set_zoom(1.0)
            return
        self._sync_scene_rect()
        self.fitInView(r, Qt.KeepAspectRatio)
        k = self.zoom()
        if k < self.min_zoom or k > self.max_zoom:
            self.set_zoom(k)
            self.centerOn(r.center())
        else:
            self.zoomed.emit(k)

    def _center_anchor(self, fn) -> None:
        """Düğmeyle yakınlaştırma GÖRÜNÜM MERKEZİNİ sabit tutar; farenin değil."""
        eski = self.transformationAnchor()
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        try:
            fn()
        finally:
            self.setTransformationAnchor(eski)

    # -- fare / klavye ---------------------------------------------------
    def _node_at(self, pos) -> TableNode | None:
        for it in self.items(pos):
            if isinstance(it, TableNode):
                return it
        return None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._node_at(e.position().toPoint()):
            super().mousePressEvent(e)
            return
        if e.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._panning = True
            self._pan_from = e.position().toPoint()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._panning and self._pan_from is not None:
            now = e.position().toPoint()
            d = now - self._pan_from
            self._pan_from = now
            hb, vb = self.horizontalScrollBar(), self.verticalScrollBar()
            hb.setValue(hb.value() - d.x())
            vb.setValue(vb.value() - d.y())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._panning:
            self._panning = False
            self._pan_from = None
            self.viewport().unsetCursor()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if not self._node_at(e.position().toPoint()):
            self.zoom_fit()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)

    def wheelEvent(self, e):
        mods = e.modifiers()
        if mods & Qt.ControlModifier:
            self._apply(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)
            e.accept()
            return
        if mods & Qt.ShiftModifier:
            hb = self.horizontalScrollBar()
            hb.setValue(hb.value() - e.angleDelta().y())
            e.accept()
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_in()
        elif e.key() in (Qt.Key_Minus, Qt.Key_Underscore):
            self.zoom_out()
        elif e.key() == Qt.Key_0:
            self.zoom_reset()
        elif e.key() == Qt.Key_F:
            self.zoom_fit()
        else:
            super().keyPressEvent(e)
            return
        e.accept()

    # -- görünüm ------------------------------------------------------------
    def restyle(self) -> None:
        p = T.palette()
        self.scene().setBackgroundBrush(qcolor(p.surface))
        self.setStyleSheet(
            f"QGraphicsView{{background:{p.surface};"
            f"border:{max(1, T.px(1))}px solid {p.line};"
            f"border-radius:{T.px(T.R.card)}px;}}")
        self.scene().update()
        self.viewport().update()

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        if not self._nodes:
            return
        p = T.palette()
        lod = self.zoom()
        step = T.px(28)
        if lod < 0.45 or step <= 0:
            return                       # bu uzaklıkta ızgara gürültüye döner
        # Hafif nokta ızgarası — IDT'nin tuvali gibi mekân duygusu verir,
        # çizgi ızgarası ise join çizgileriyle yarışırdı.
        sol = math.floor(rect.left() / step) * step
        ust = math.floor(rect.top() / step) * step
        sayi = (max(0.0, rect.right() - sol) / step + 1) * \
               (max(0.0, rect.bottom() - ust) / step + 1)
        if sayi > 20000:
            return
        kalem = QPen(qcolor(p.line))
        kalem.setCosmetic(True)          # nokta her yakınlaştırmada 1 px kalır
        kalem.setWidth(max(1, int(round(min(2.0, lod)))))
        painter.setPen(kalem)
        noktalar = QPolygonF()
        x = sol
        while x < rect.right():
            y = ust
            while y < rect.bottom():
                noktalar.append(QPointF(x, y))
                y += step
            x += step
        if not noktalar.isEmpty():
            painter.drawPoints(noktalar)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._nodes or not self._empty:
            return
        p = T.palette()
        pr = QPainter(self.viewport())
        pr.setRenderHint(QPainter.TextAntialiasing, True)
        pr.setFont(diagram_font("body"))
        pr.setPen(QPen(qcolor(p.ink_3)))
        pr.drawText(self.viewport().rect(), Qt.AlignCenter, self._empty)
        pr.end()

    # -- dışa aktarma ----------------------------------------------------
    def export_image(self, path: str, scale: float = 2.0) -> None:
        """Uzantıya göre PNG ya da SVG yazar. Hata durumunda istisna fırlatır."""
        if path.lower().endswith(".svg"):
            self.export_svg(path)
        else:
            self.export_png(path, scale)

    def export_png(self, path: str, scale: float = 2.0) -> None:
        r = self.content_rect()
        if r.isEmpty():
            raise ValueError(self._empty or t("schema.empty"))
        w = max(1, int(math.ceil(r.width() * scale)))
        h = max(1, int(math.ceil(r.height() * scale)))
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(qcolor(T.palette().surface))
        pr = QPainter(img)
        pr.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                          | QPainter.SmoothPixmapTransform)
        self.scene().render(pr, QRectF(0, 0, w, h), r)
        pr.end()
        if not img.save(path, "PNG"):
            raise OSError(path)

    def export_svg(self, path: str) -> None:
        from PySide6.QtSvg import QSvgGenerator

        r = self.content_rect()
        if r.isEmpty():
            raise ValueError(self._empty or t("schema.empty"))
        gen = QSvgGenerator()
        gen.setFileName(path)
        gen.setSize(QSize(max(1, int(math.ceil(r.width()))),
                          max(1, int(math.ceil(r.height())))))
        gen.setViewBox(QRectF(0, 0, r.width(), r.height()))
        gen.setTitle(t("app.title"))
        pr = QPainter(gen)
        pr.setRenderHint(QPainter.Antialiasing, True)
        pr.fillRect(QRectF(0, 0, r.width(), r.height()),
                    qcolor(T.palette().surface))
        self.scene().render(pr, QRectF(0, 0, r.width(), r.height()), r)
        pr.end()


# ------------------------------------------------------------- yakınlaştırma şeridi
class ZoomBar(QWidget):
    """Yakınlaştırma denetimleri — iki sayfa da aynısını kullanıyor."""

    def __init__(self, view: DiagramView, parent=None):
        super().__init__(parent)
        self.view = view
        # Sabit genişlik: yanındaki öge (sekme şeridi, ipucu) esnediğinde
        # artan yer düğmelere dağılıp şerit dağılmasın.
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        lay = W.hbox(self, gap=T.SP.xs)
        self.btn_out = W.icon_button("minus", t("diag.zoom_out"), view.zoom_out)
        self.btn_in = W.icon_button("plus", t("diag.zoom_in"), view.zoom_in)
        self.btn_fit = W.icon_button("scale", t("diag.zoom_fit"), view.zoom_fit)
        self.btn_reset = W.icon_button("refresh", t("diag.zoom_reset"),
                                       view.zoom_reset)
        self.pct = W.label("100%", "faint")
        self.pct.setAlignment(Qt.AlignCenter)
        self.pct.setFixedWidth(T.px(44))
        self.pct.setToolTip(t("diag.zoom_reset"))
        for w in (self.btn_out, self.pct, self.btn_in, self.btn_fit,
                  self.btn_reset):
            lay.addWidget(w)
        view.zoomed.connect(self._show)
        self._show(view.zoom())

    def _show(self, k: float) -> None:
        self.pct.setText(f"%{k * 100:.0f}" if i18n.get_language() == "tr"
                         else f"{k * 100:.0f}%")


# ------------------------------------------------------------------ özet şeridi
class StatStrip(QWidget):
    """Diyagram altındaki özet satırı — simge + sayı, aralarında nokta.

    Tk sürümü "🗃️ 12 tablo · 🔗 9 join …" diye emoji kullanıyordu; burada
    simgeler çizili, yani hiçbir yazı tipi kurulu olmasa bile görünür.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lay = W.hbox(self, gap=T.SP.sm)
        self._items: list[tuple[str, str]] = []

    def set_items(self, items: Sequence[tuple[str, str]]) -> None:
        """items: (simge adı ya da "", metin) çiftleri."""
        self._items = [(ic, str(tx)) for ic, tx in items if str(tx)]
        self._rebuild()

    def text(self) -> str:
        """Özetin düz metin hâli — durum çubuğuna ve kayda yazmak için."""
        return "   ·   ".join(tx for _ic, tx in self._items)

    def _rebuild(self) -> None:
        # Düzen TAMAMEN boşaltılır (esneme payı dahil); yoksa her tazelemede
        # bir addStretch daha birikir ve şerit yavaşça sola kayar.
        while self._lay.count():
            item = self._lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        p = T.palette()
        for i, (ic, tx) in enumerate(self._items):
            if i:
                self._lay.addWidget(W.label("·", "faint"))
            if ic:
                lb = W.label("", "faint")
                lb.setPixmap(icons.pixmap(ic, T.px(13), p.ink_3,
                                          self.devicePixelRatioF()))
                self._lay.addWidget(lb)
            self._lay.addWidget(W.label(tx, "muted"))
        self._lay.addStretch(1)

    def restyle(self) -> None:
        self._rebuild()


# --------------------------------------------------------------- ayrıntı panosu
class TableDetail(QWidget):
    """Seçili tablonun TÜM üst verisi — iki diyagram sayfası da aynısını gösterir.

    Tk'de bu kod `_schema_select` ve `_df_select` olarak iki kez yazılmıştı ve
    ikisi birbirinden ufak farklarla ayrılıyordu (biri `signed` bayrağını,
    öbürü `calculated` bayrağını ve kolon ifadesini gösteriyordu). Burada
    BİRLEŞİMİ gösteriliyor: hiçbir bilgi kaybolmuyor, iki sayfa aynı şeyi
    anlatıyor.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = W.vbox(self, gap=T.SP.sm)
        self.title = W.label(t("schema.pick_table"), "subtitle", wrap=True)
        lay.addWidget(self.title)
        self.kv = W.KeyValueView(t("schema.field"), t("unidet.col_value"),
                                 key_width=170)
        lay.addWidget(self.kv, 1)

    # -- içerik -----------------------------------------------------------
    def clear_table(self) -> None:
        self.kv.clear()
        self.title.setText(t("schema.pick_table"))

    def show_table(self, uni, name: str) -> None:
        kv = self.kv
        kv.clear()
        if not name or uni is None:
            self.title.setText(t("schema.pick_table"))
            return
        self.title.setText(name)
        ti = next((x for x in (getattr(uni, "table_infos", None) or [])
                   if x.get("name") == name), None)
        if ti is None:
            # Görünümde olup tanımı okunamamış tablo (veri temelinde olur)
            kv.pair(t("schema.grp_table"), t("df.no_def"))
            return

        genel = kv.group(t("schema.grp_table"))
        for etiket, deger in (
                (t("schema.kind"), ti.get("kind", "")),
                ("Owner", ti.get("owner", "")),
                ("Qualifier", ti.get("qualifier", "")),
                (t("unicol.desc"), ti.get("description", "")),
                (t("schema.alias_of"), ti.get("aliasOf", "")),
                (t("schema.pk"), ", ".join(ti.get("primaryKey") or []))):
            kv.pair(etiket, deger, genel)
        if ti.get("inherited"):
            kv.pair(t("diag.inherited_label"), t("df.inherited"), genel)
        if ti.get("expression"):
            kv.pair(t("schema.expression"), ti["expression"], genel, mono=True)

        cols = ti.get("columns") or []
        kol = kv.group(f'{t("unidet.col_table")}  ({len(cols)})')
        for c in cols:
            bayrak = []
            if c.get("primaryKey"):
                bayrak.append("PK")
            if not c.get("nullable", True):
                bayrak.append("NOT NULL")
            if c.get("calculated"):
                bayrak.append(t("df.calculated"))
            if not c.get("visible", True):
                bayrak.append(t("schema.hidden"))
            if c.get("signed"):
                bayrak.append("signed")
            deger = str(c.get("dataType", "") or "")
            if bayrak:
                deger += "  [" + ", ".join(bayrak) + "]"
            node = kv.pair(str(c.get("name", "")), deger, kol)
            if c.get("primaryKey"):
                # Emoji anahtar yerine kalın yazı — glif bağımsız, aynı vurgu
                node.setFont(0, ui_font("body_em"))
            if c.get("expression"):
                kv.pair(t("schema.expression"), c["expression"], node, mono=True)

        ilgili = [j for j in (getattr(uni, "joins", None) or [])
                  if j.get("left") == name or j.get("right") == name]
        if ilgili:
            jn = kv.group(f'{t("schema.joins")}  ({len(ilgili)})')
            for j in ilgili:
                digeri = j["right"] if j["left"] == name else j["left"]
                etiket = cardinality_label(j.get("cardinality", ""))
                if is_outer(j):
                    etiket += f'  ({j["outerType"]})'
                node = kv.pair(f"{etiket}  {digeri}", j.get("expression", ""), jn)
                if j.get("shortcut"):
                    kv.pair(t("schema.shortcut"), "", node)

    def restyle(self) -> None:
        self.kv.setHeaderLabels([t("schema.field"), t("unidet.col_value")])
