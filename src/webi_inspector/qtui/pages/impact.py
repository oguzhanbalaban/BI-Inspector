"""Etki Analizi sayfası — «bunu değiştirsem ne kırılır?»

Beş görünüm tek sayfada (eski Tk sürümündeki beş sekmenin karşılığı):

**Etki** — bir kolon, tablo ya da universe nesnesi seçilir; etkilenen universe
nesneleri → sorgular → raporlar → klasörler gösterilir. Hem TABLO hem AĞAÇ
olarak: tablo sıralanır/süzülür/dışa aktarılır, ağaç zinciri olduğu gibi
gösterir. İkisi aynı veriyi gösterir, kullanıcı hangisiyle düşünüyorsa onu
seçer.

**Sağlık Denetimi** — indeksin yan ürünü bulgular (eşleşmeyen rapor nesneleri,
ölü universe nesneleri, şemada olmayan kolonlar, çözülemeyen SQL) ve universe
kalite denetimi. Eski sürümde bunlar ayrı ayrı açılıp kapanan ağaç kökleriydi;
burada TEK tabloda, «Önem» ve «Bulgu türü» sütunlarıyla. Kazanç: bütün
bulgular önem sırasına göre sıralanabiliyor, süzülebiliyor ve tek tuşla dışa
aktarılabiliyor — eskiden her kökü tek tek açmak gerekiyordu.

**Karşılaştırma** — şu anki analizi daha önce kaydedilmiş bir .wiproj/.wiuni
ile karşılaştırır; var olan raporları kıracak değişiklikler önce gelir.

**Arama** — envanterin tamamında arama.

**Model** — PowerDesigner fiziksel modeli; kapsam, tutarsızlıklar ve iki model
sürümü arasındaki fark.

İKİ TASARIM KARARI, ikisi de canlıda yaşanmış sorunlardan:

1. AĞIR İŞ ARKA PLANDA. Lineage indeksi kurmak universe SQL'lerini
   ayrıştırmayı gerektirir; büyük arşivde saniyeler sürer. Eski sürüm bunu
   arayüz ipliğinde yapıyor, pencere donuyor ve Windows "yanıt vermiyor"
   diyordu. Burada her ağır iş bir `_Job` ipliğinde çalışır; komut çubuğunda
   geçen süreyle birlikte bir ilerleme çubuğu ve ÇALIŞAN bir İptal durur.
   İptal, işi öldürmez (ayrıştırıcılar kesilemez) ama sonucu ATAR ve arayüzü
   hemen serbest bırakır — kullanıcı asla kilitli kalmaz.

2. BOŞ LİSTE YANILTICIDIR. "Etki yok" ile "ölçemedik" aynı şey değildir.
   Universe içeriği okunmamışsa liste boş çıkar; bu durumda sayfa susmaz,
   şerit açar ve ne yapılacağını söyler.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFrame, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSplitter,
    QStackedWidget, QStyledItemDelegate, QStyleOptionViewItem, QTabWidget,
    QTreeWidgetItem, QWidget,
)

from .. import icons
from .. import tokens as T
from .. import widgets as W
from ..style import ui_font
from ..table import Column, DataTable
from ..trees import BaseTree
from ...parser import lineage as L
from ...parser.models import AnalysisResult
from ...ui import i18n
from ...ui.i18n import t

# Hedef türleri — eski arayüzle birebir aynı değerler
KOLON, TABLO, NESNE = "column", "table", "object"


# --------------------------------------------------------------- metinler
# Yalnız bu sayfada geçen yeni metinler. Ortak tablodaki (`imp.*`, `col.*`,
# `common.*`) anahtarlar EZİLMEZ — `register` var olanı atlar.
i18n.register({
    "imp2.subtitle": {
        "tr": "Bir kolonu, tabloyu ya da universe nesnesini değiştirmeden önce "
              "neyin kırılacağını görün.",
        "en": "See what breaks before you change a column, a table or a "
              "universe object."},
    "imp2.rebuild": {"tr": "Lineage indeksini yeniden kur",
                     "en": "Rebuild the lineage index"},
    "imp2.index_done": {"tr": "Lineage indeksi hazır.",
                        "en": "Lineage index ready."},
    "imp2.cancelled": {"tr": "İş iptal edildi — sonuç atıldı.",
                       "en": "Job cancelled — result discarded."},
    "imp2.busy": {"tr": "Bir iş sürüyor; bitmesini bekleyin ya da iptal edin.",
                  "en": "A job is running; wait for it or cancel it."},
    "imp2.elapsed": {"tr": "%d sn", "en": "%ds"},
    "imp2.failed": {"tr": "İş tamamlanamadı:", "en": "The job failed:"},

    # --- sütunlar ---
    "imp2.col_target": {"tr": "Hedef", "en": "Target"},
    "imp2.col_uses": {"tr": "Nesne", "en": "Objects"},
    "imp2.col_state": {"tr": "Durum", "en": "State"},
    "imp2.col_affected": {"tr": "Etkilenen", "en": "Affected"},
    "imp2.col_variables": {"tr": "Değişkenler", "en": "Variables"},
    "imp2.col_note": {"tr": "Not", "en": "Note"},
    "imp2.col_severity": {"tr": "Önem", "en": "Severity"},
    "imp2.col_group": {"tr": "Bulgu türü", "en": "Finding type"},
    "imp2.col_hint": {"tr": "İpucu", "en": "Hint"},
    "imp2.col_code": {"tr": "Kod", "en": "Code"},
    "imp2.col_message": {"tr": "İleti", "en": "Message"},
    "imp2.col_risk": {"tr": "Risk", "en": "Risk"},
    "imp2.col_table": {"tr": "Tablo", "en": "Table"},
    "imp2.col_column": {"tr": "Kolon", "en": "Column"},
    "imp2.col_usage": {"tr": "BI", "en": "BI"},

    # --- durum/önem etiketleri (rozet olarak çizilir) ---
    "imp2.sev_high": {"tr": "yüksek", "en": "high"},
    "imp2.sev_med": {"tr": "orta", "en": "medium"},
    "imp2.sev_low": {"tr": "düşük", "en": "low"},
    "imp2.sev_info": {"tr": "bilgi", "en": "info"},
    "imp2.sev_all": {"tr": "Tüm önemler", "en": "All severities"},
    "imp2.group_all": {"tr": "Tüm bulgu türleri", "en": "All finding types"},
    "imp2.conf_exact": {"tr": "kesin", "en": "exact"},
    "imp2.conf_probable": {"tr": "olası", "en": "probable"},
    "imp2.conf_none": {"tr": "eşleşmedi", "en": "unmatched"},
    "imp2.conf_unused": {"tr": "kullanılmıyor", "en": "unused"},
    "imp2.risk_risky": {"tr": "riskli", "en": "risky"},
    "imp2.risk_other": {"tr": "diğer", "en": "other"},

    # --- süzgeç / sayaç ---
    "imp2.filter_rows": {"tr": "Bu tabloda ara", "en": "Search this table"},
    "imp2.rows": {"tr": "%d / %d satır", "en": "%d / %d rows"},
    "imp2.view_table": {"tr": "Tablo", "en": "Table"},
    "imp2.view_tree": {"tr": "Ağaç", "en": "Tree"},

    # --- ölçütler ---
    "imp2.stat_exact": {"tr": "kesin eşleşme", "en": "exact matches"},
    "imp2.stat_probable": {"tr": "olası", "en": "probable"},
    "imp2.stat_unmatched": {"tr": "eşleşmedi", "en": "unmatched"},
    "imp2.stat_rate": {"tr": "eşleşme oranı", "en": "match rate"},
    "imp2.stat_high": {"tr": "yüksek önem", "en": "high severity"},
    "imp2.stat_med": {"tr": "orta önem", "en": "medium severity"},
    "imp2.stat_low": {"tr": "düşük önem", "en": "low severity"},
    "imp2.stat_skipped": {"tr": "denetlenmedi", "en": "not checked"},

    # --- boş durumlar ---
    # KISA TUTULUYOR: boş ekranın gövdesi ortalanmış, sarmalanan bir
    # etikettir; uzun metin dar bir sütuna sıkışıp okunmaz oluyor. Ayrıntı
    # zaten kartın altbaşlığında duruyor, burada tek cümle yeter.
    "imp2.summary_title": {"tr": "Özet", "en": "Summary"},
    "imp2.empty_target_title": {"tr": "Hedef listesi boş",
                                "en": "The target list is empty"},
    "imp2.empty_target_body": {
        "tr": "Universe içeriği okununca hedefler burada listelenir.",
        "en": "Targets appear here once universe content is read."},
    "imp2.empty_impact_title": {"tr": "Soldan bir hedef seçin",
                                "en": "Pick a target on the left"},
    "imp2.empty_impact_body": {"tr": "Sonra “Etkiyi Göster”e basın.",
                               "en": "Then press “Show Impact”."},
    "imp2.empty_health_title": {"tr": "Denetim henüz çalıştırılmadı",
                                "en": "The check has not run yet"},
    "imp2.empty_health_body": {"tr": "“Denetimi Çalıştır”a basın.",
                               "en": "Press “Run Check”."},
    "imp2.empty_diff_title": {"tr": "Karşılaştırma yapılmadı",
                              "en": "No comparison yet"},
    "imp2.empty_diff_body": {"tr": "Bir .wiproj / .wiuni dosyası seçin.",
                             "en": "Pick a .wiproj / .wiuni file."},
    "imp2.empty_search_title": {"tr": "Arama yapılmadı", "en": "No search yet"},
    "imp2.empty_search_body": {"tr": "Aranacak metni yazıp Enter'a basın.",
                               "en": "Type what to look for and press Enter."},
    "imp2.empty_model_title": {"tr": "Model yüklenmedi", "en": "No model loaded"},
    "imp2.empty_model_body": {"tr": "Bir .pdm klasörü seçin.",
                              "en": "Pick a folder of .pdm files."},
    "imp2.empty_model_find_title": {"tr": "Tutarsızlık bulunamadı",
                                    "en": "No inconsistency found"},
    "imp2.empty_model_find_body": {"tr": "Model ile universe'ler uyumlu.",
                                   "en": "Model and universes agree."},
    "imp2.empty_none_body": {"tr": "Başka bir hedef deneyin.",
                             "en": "Try another target."},

    # --- model farkı / dışa aktarma ---
    "imp2.model_diff_section": {"tr": "Model sürüm farkı",
                                "en": "Model version difference"},
    "imp2.model_cols_section": {"tr": "Model kolonları", "en": "Model columns"},
    # Kart BAŞLIĞI sarmalanmaz; uzun başlık kartın en az genişliğini şişirip
    # 900 piksellik ekranda sayfayı yatay kaydırmaya zorluyordu. Uzun açıklama
    # alt başlığa indi (o sarmalanıyor).
    "imp2.model_legend": {"tr": "● BI kullanıyor · ○ kullanmıyor",
                          "en": "● used by BI · ○ unused"},
    "imp2.model_find_short": {"tr": "Tutarsızlıklar", "en": "Inconsistencies"},
    "imp2.export_csv": {"tr": "CSV", "en": "CSV"},
    "imp2.export_csv_tip": {"tr": "Görünen tabloyu CSV olarak kaydet",
                            "en": "Save the visible table as CSV"},
    "imp2.csv_saved": {"tr": "CSV kaydedildi:", "en": "CSV saved:"},
    "imp2.nothing_csv": {"tr": "Bu tabloda kaydedilecek satır yok.",
                         "en": "No rows to save in this table."},
    "imp2.why": {"tr": "Neden eşleşti?", "en": "Why did it match?"},
    "imp2.why_none": {
        "tr": "Kanıt zinciri yalnız bir rapor kullanımı olan satırlar için "
              "gösterilebilir.",
        "en": "The evidence chain is only available for rows with a report "
              "usage."},
    "imp2.health_running": {"tr": "Sağlık denetimi çalışıyor…",
                            "en": "Running the health check…"},
    "imp2.export_running": {"tr": "Rapor yazılıyor…", "en": "Writing report…"},
    "imp2.search_running": {"tr": "Aranıyor…", "en": "Searching…"},
    "imp2.model_diff_running": {"tr": "Model sürümleri karşılaştırılıyor…",
                                "en": "Comparing model versions…"},
})


# ------------------------------------------------------------------- tonlar
# Önem derecesi → palet tonu. Renkler DOĞRUDAN `T.palette()`ten okunur, yani
# açık ve koyu temada ayrı ayrı ayarlanmış değerler kullanılır; burada ham
# renk kodu YOK.
_SEV_TONE = {"yüksek": "danger", "orta": "warn", "düşük": "info"}


def _tone_colors(tone: str) -> tuple[str, str, str]:
    """(zemin, yazı, kenar) — rozet çizimi için."""
    p = T.palette()
    table = {
        "ok": (p.surface_alt, p.ok, p.line),
        "warn": (p.surface_alt, p.warn, p.line_strong),
        "danger": (p.danger_tint, p.danger, p.danger),
        "info": (p.surface_alt, p.info, p.line),
        "accent": (p.accent_tint, p.accent, p.accent_line),
        "muted": (p.surface_alt, p.ink_3, p.line),
    }
    return table.get(tone, (p.surface_alt, p.ink_2, p.line))


def _tone_ink(tone: str) -> str:
    """Yalnız yazı rengi — satır içi uyarılar için."""
    p = T.palette()
    return {"ok": p.ok, "warn": p.warn, "danger": p.danger, "info": p.info,
            "accent": p.accent, "muted": p.ink_3}.get(tone, p.ink)


# ------------------------------------------------------------ satır kayıtları
# Tablolar bu küçük kayıtları gösterir. Ayrı kayıt sınıfları, çizim ile
# çözümlemeyi ayırıyor: hesap arka planda yapılıp hazır satır listesi
# gönderiliyor, arayüz ipliği yalnız gösteriyor.
@dataclass
class _TargetRow:
    label: str
    uses: int
    a: str = ""          # tablo ya da universe adı
    b: str = ""          # kolon ya da nesne adı


@dataclass
class _ImpactRow:
    uni: str
    kind: str
    query: str
    report: str
    folder: str
    state: str
    variables: str
    note: str
    tone: str = "ok"            # «Durum» rozetinin tonu
    note_tone: str = ""         # «Not» sütununun yazı tonu
    match: object = None        # ObjectMatch — kanıt zinciri için


@dataclass
class _FindRow:
    sev: str
    group: str
    what: str
    detail: str
    hint: str = ""
    code: str = ""
    tone: str = "info"


@dataclass
class _DiffRow:
    risk: str
    change: str
    detail: str
    affected: str
    tone: str = "muted"


@dataclass
class _HitRow:
    kind: str
    label: str
    context: str
    detail: str


@dataclass
class _ModelColRow:
    mark: str
    table: str
    column: str
    uses: int


# ------------------------------------------------------------- rozet çizici
class _TonePill(QStyledItemDelegate):
    """Bir sütunu rozet gibi çizer — önem/durum/risk için.

    NEDEN ÇİZİM: `DataTable` satır tonu olarak yalnız 'measure' ve 'muted'
    biliyor; sağlık bulgularında dört ton gerekiyor (yüksek/orta/düşük/bilgi).
    Temel dosyaya dokunmamak için renklendirme burada, bir çizici ile yapılıyor.
    Renkler her boyamada `T.palette()`ten okunur, böylece tema değişince
    tazelemeye gerek kalmaz.
    """

    def __init__(self, table: DataTable, parent=None):
        super().__init__(parent or table)
        self._table = table

    def _row(self, index):
        src = self._table.proxy.mapToSource(index)
        return self._table.model_.row_at(src.row())

    def paint(self, painter: QPainter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        super().paint(painter, opt, index)          # zemin + seçim
        if not text:
            return
        row = self._row(index)
        bg, fg, ln = _tone_colors(getattr(row, "tone", "") or "muted")

        rect = option.rect.adjusted(T.px(T.SP.xs), T.px(2),
                                    -T.px(T.SP.xs), -T.px(2))
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(QColor(bg))
        pen = QPen(QColor(ln))
        pen.setWidth(max(1, T.px(1)))
        painter.setPen(pen)
        painter.drawRoundedRect(rect, T.px(T.R.ctl), T.px(T.R.ctl))
        painter.setPen(QColor(fg))
        painter.setFont(ui_font("label"))
        painter.drawText(rect, Qt.AlignCenter, text)
        painter.restore()

    def sizeHint(self, option, index) -> QSize:
        s = super().sizeHint(option, index)
        return QSize(s.width() + T.px(T.SP.md), max(s.height(), T.px(22)))


class _ToneText(QStyledItemDelegate):
    """Sütun yazısını satırın tonuyla boyar (uyarı satırları için)."""

    def __init__(self, table: DataTable, attr: str = "note_tone", parent=None):
        super().__init__(parent or table)
        self._table = table
        self._attr = attr

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        src = self._table.proxy.mapToSource(index)
        row = self._table.model_.row_at(src.row())
        tone = getattr(row, self._attr, "") if row is not None else ""
        if tone:
            col = QColor(_tone_ink(tone))
            option.palette.setColor(option.palette.ColorRole.Text, col)
            option.palette.setColor(option.palette.ColorRole.HighlightedText, col)


# ------------------------------------------------------------------- ölçüt
class _Stat(QFrame):
    """Tek bir sayı + altında ne olduğu. Sağlık özetinin yapı taşı."""

    def __init__(self, caption: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Inset")
        lay = W.vbox(self, gap=0,
                     margins=(T.SP.md, T.SP.sm, T.SP.md, T.SP.sm))
        self.value_label = W.label("—", "metric")
        self.caption_label = W.label(caption, "label")
        self.caption_label.setWordWrap(True)
        lay.addWidget(self.value_label)
        lay.addWidget(self.caption_label)
        self._text, self._tone = "—", "muted"
        self.restyle()

    def set_value(self, text: str, tone: str = "muted"):
        self._text, self._tone = str(text), tone
        self.value_label.setText(self._text)
        self.restyle()

    def restyle(self):
        self.value_label.setStyleSheet(
            f"color:{_tone_ink(self._tone)};background:transparent;border:0;"
            f"{T.font_css('metric')}")


# ------------------------------------------------------------ esnek tablolar
# NEDEN: `QTableView`in kendi boy isteği satır sayısıyla büyür. O isteği
# olduğu gibi yukarı taşımak, pencere kocaman olsa bile sayfayı kaydırmaya
# zorluyor — kart alta taşıyor, ekranın yarısı boş kalıyor. İstediğimiz
# davranış şu: YER VARSA tablo esneyip boşluğu doldursun, yer YOKSA en az
# boyuna inip SAYFA kaysın. Bunun için boy isteğini en aza sabitliyoruz;
# esneme zaten boyut ilkesinden (Expanding) geliyor.
class _FlexTable(DataTable):
    def sizeHint(self) -> QSize:                       # noqa: D102
        return QSize(T.px(360), T.px(240))

    def minimumSizeHint(self) -> QSize:                # noqa: D102
        return QSize(T.px(200), T.px(160))


class _FlexTree(BaseTree):
    def sizeHint(self) -> QSize:                       # noqa: D102
        return QSize(T.px(360), T.px(240))

    def minimumSizeHint(self) -> QSize:                # noqa: D102
        return QSize(T.px(200), T.px(160))


# -------------------------------------------------------------- tablo yuvası
class _Slot(QStackedWidget):
    """Tablo ile boş-durum ekranını birlikte taşır.

    Boş tablo «veri yok» demez, yalnız boş görünür. Burada boşken ne
    yapılacağını söyleyen bir ekran gösteriliyor; satır gelince tabloya
    geçiliyor.
    """

    def __init__(self, table: QWidget, icon_name: str, title: str,
                 body: str = "", parent=None):
        super().__init__(parent)
        self.table = table
        self._icon = icon_name
        self.empty = W.EmptyState(icon_name, title, body)
        self.addWidget(self.empty)
        self.addWidget(table)
        self.setMinimumHeight(T.px(240))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def sizeHint(self) -> QSize:                       # noqa: D102
        return QSize(T.px(360), T.px(240))

    def minimumSizeHint(self) -> QSize:                # noqa: D102
        return QSize(T.px(200), T.px(160))

    def show_table(self, on: bool = True):
        self.setCurrentIndex(1 if on else 0)

    def set_empty(self, title: str, body: str = ""):
        """Boş ekran metnini duruma göre değiştirir (ör. sonuç çıkmadıysa)."""
        self.empty.deleteLater()
        self.empty = W.EmptyState(self._icon, title, body)
        self.insertWidget(0, self.empty)


# ---------------------------------------------------------------- arka plan
class _Job(QThread):
    """Tek bir ağır iş. Sonucu kendinde de tutar.

    `ok`/`err` kuyruğa alınmış işaretlerdir; worker ipliği ASLA bir denetime
    dokunmaz. Sonuç ayrıca `result` alanında durur: `index()` eşzamanlı
    çağrıldığında `wait()` edip oradan okuyabilsin diye (işaret ancak olay
    döngüsüne dönünce işlenir).
    """

    ok = Signal(object)
    err = Signal(str)

    def __init__(self, fn: Callable, parent=None):
        super().__init__(parent)
        self._fn = fn
        self.result = None
        self.cancelled = False

    def run(self):                                   # noqa: D102
        try:
            res = self._fn()
        except Exception as exc:                     # noqa: BLE001
            self.err.emit("%s: %s" % (type(exc).__name__, exc))
        else:
            self.result = res
            self.ok.emit(res)


# ------------------------------------------------------------- yardımcılar
def _pad_segmented(seg: W.Segmented) -> None:
    """Bölümlü denetimin düğmelerini KALIN yazıya göre genişletir.

    `Segmented` seçili düğmeyi yarı kalın yazıya çeviriyor ama genişlik
    normal yazıya göre hesaplanmış kalıyor; seçili metnin baş harfi kırpılıyor
    (açık ve koyu temada da aynı). Temel dosyayı değiştirmeden, düğmelere
    kalın ölçüye göre en az genişlik veriyoruz.
    """
    fm = QFontMetrics(ui_font("body_em"))
    for b in seg.findChildren(QPushButton):
        b.setMinimumWidth(fm.horizontalAdvance(b.text()) + T.px(T.SP.xl))


def _conf_label(conf: str) -> str:
    return {L.KESIN: t("imp2.conf_exact"),
            L.OLASI: t("imp2.conf_probable")}.get(conf, t("imp2.conf_none"))


def _conf_tone(conf: str) -> str:
    return {L.KESIN: "ok", L.OLASI: "warn"}.get(conf, "danger")


def _uni_object_label(uni_name: str, uo: dict) -> str:
    folder = uo.get("folder", "")
    return "%s ▸ %s%s" % (uni_name, (folder + "\\") if folder else "",
                          uo.get("name", ""))


def _action_mark(action: str) -> str:
    """Eklendi/silindi/değişti işareti — eski arayüzdeki simgelerin aynısı."""
    return {"eklendi": "＋", "silindi": "－"}.get(action, "~")


def _health_rows(ix, result) -> tuple[list[_FindRow], dict, object]:
    """Sağlık bulgularını ARKA PLANDA hazırlar — hiçbir denetime dokunmaz.

    Dönüş: (satırlar, eşleşme istatistiği, lint raporu).
    """
    from ...parser import lint as _lint

    rows: list[_FindRow] = []

    def section(group: str, tone: str, hint: str, items):
        sev = {"danger": t("imp2.sev_high"), "warn": t("imp2.sev_med"),
               "info": t("imp2.sev_info")}.get(tone, t("imp2.sev_info"))
        for what, detail in items:
            rows.append(_FindRow(sev=sev, group=group, what=what,
                                 detail=detail, hint=hint, tone=tone))

    section(t("imp.h_unmatched"), "danger", t("imp.h_unmatched_hint"),
            [("%s ▸ %s" % (m.report.name, m.obj.name), m.reason)
             for m in ix.unmatched])

    section(t("imp.h_uncertain"), "warn", t("imp.h_uncertain_hint"),
            [("%s ▸ %s" % (m.report.name, m.obj.name), m.reason)
             for m in ix.matches if m.confidence == L.OLASI])

    section(t("imp.h_dead"), "warn", t("imp.h_dead_hint"),
            [(_uni_object_label(u.name, o), o.get("kind", ""))
             for u, o in ix.unused_objects()])

    section(t("imp.h_orphan"), "danger", t("imp.h_orphan_hint"),
            [("%s ▸ %s" % (u.name, o.get("name", "")), str(r))
             for u, o, r in ix.orphan_columns()])

    # Sorguda çekilip raporda kullanılmayanlar — sorguyu boş yere ağırlaştırır
    section(t("imp.h_fetched_unused"), "warn", t("imp.h_fetched_unused_hint"),
            [("%s ▸ %s ▸ %s" % (m.report.name, m.query.name, m.obj.name),
              m.obj.qualification) for m in ix.unused_in_report()])

    # Rapor değişkenleri: neye dayandığı ve çözülemeyen göndermeler
    degiskenler = []
    for rep, v in ix.report_variables():
        detay = ", ".join(getattr(v, "refs", ()) or ())
        coz = getattr(v, "unresolved", ()) or ()
        if coz:
            detay += ("  " if detay else "") + t("imp.var_unresolved") % ", ".join(coz)
        degiskenler.append(("%s ▸ %s" % (rep.name, v.name), detay))
    section(t("imp.h_variables"), "info", t("imp.h_variables_hint"), degiskenler)

    section(t("imp.h_unparsed"), "warn", t("imp.h_unparsed_hint"),
            [(x, "") for x in ix.unparsed])

    # --- universe kalite denetimi (lint) ---
    rapor = _lint.check(result, ix)
    titles = {_lint.YUKSEK: t("imp.h_lint_high"), _lint.ORTA: t("imp.h_lint_med"),
              _lint.DUSUK: t("imp.h_lint_low")}
    sev_text = {_lint.YUKSEK: t("imp2.sev_high"), _lint.ORTA: t("imp2.sev_med"),
                _lint.DUSUK: t("imp2.sev_low")}
    for onem in (_lint.YUKSEK, _lint.ORTA, _lint.DUSUK):
        for f in rapor.by_severity(onem):
            rows.append(_FindRow(
                sev=sev_text[onem], group=titles[onem],
                what="%s ▸ %s" % (f.universe, f.target),
                detail=f.message, hint=f.hint or t("imp.h_lint_hint"),
                code=f.code, tone=_SEV_TONE.get(onem, "info")))

    return rows, ix.stats, rapor


# =============================================================== sayfa
class ImpactPage(W.Page):
    """Etki analizi + sağlık denetimi + karşılaştırma + arama + model."""

    def __init__(self, on_status: Callable[[str], None] | None = None,
                 parent=None):
        super().__init__(t("tab.impact").strip(), t("imp2.subtitle"),
                         parent=parent)
        self._on_status = on_status or (lambda _m: None)

        self._result: Optional[AnalysisResult] = None
        self._index: Optional[L.LineageIndex] = None
        self._index_for = None                # indeksin kurulduğu sonuç nesnesi
        self._impact: Optional[L.Impact] = None
        self._targets: list[_TargetRow] = []
        #: Yüklenen PowerDesigner modeli (`parser.pdm.DataModel`).
        #: Ad KORUNUYOR: app.py veri sözlüğü aktarırken `_model`'e bakıyor.
        self._model = None
        self._model_targets: list[tuple[str, str]] = []
        self._health_done = False
        self._job: Optional[_Job] = None
        self._job_label = ""
        self._job_start = 0.0

        self.add_header_action(
            W.icon_button("refresh", t("imp2.rebuild"), self._rebuild_index))

        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.body.addWidget(self.tabs, 1)

        self._build_impact_tab()
        self._build_health_tab()
        self._build_diff_tab()
        self._build_search_tab()
        self._build_model_tab()
        self._build_commands()
        self._apply_tab_icons()
        # Sinyal sekmeler ve komut cubugu kurulduktan SONRA bagli: sekme
        # eklerken Qt currentChanged yayiyor ve _tab_changed henuz var olmayan
        # cmd_stack'e bakiyordu.
        self.tabs.currentChanged.connect(self._tab_changed)
        self._tab_changed(self.tabs.currentIndex())

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

        # Uygulama kapanırken süren bir iş varsa Qt "çalışan iplik yok
        # edildi" diye düşer. Çıkışta işi işaretleyip kısa süre bekliyoruz.
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._stop_jobs)

        self._set_enabled_for_result()

    # ------------------------------------------------------------ kurulum
    def _table(self, columns, tag_of=None) -> DataTable:
        tbl = _FlexTable(columns, tag_of, self)
        tbl.setMinimumHeight(T.px(220))
        tbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # Esneyen sütunların EN AZ genişliği olmazsa, dar bir bölmede sıfıra
        # kadar ezilip yalnız "…" gösteriyorlar — en önemli sütun kayboluyor.
        tbl.horizontalHeader().setMinimumSectionSize(T.px(80))
        return tbl

    @staticmethod
    def _hide_columns(table: DataTable, *keys: str):
        """Varsayılanda gizlenen sütunlar — başlığa sağ tıklayınca geri gelir.

        Dar bölmede sekiz sütun okunmaz oluyor; en sık bakılan altısı açık
        kalıyor, ötekiler bir tık uzakta duruyor (hiçbiri kaybolmuyor).
        """
        hh = table.horizontalHeader()
        for i, c in enumerate(table.model_.columns()):
            if c.key in keys:
                hh.setSectionHidden(i, True)

    def _filter_box(self, table: DataTable, count_label) -> QLineEdit:
        """Tabloya bağlı arama kutusu — her tabloda aynı davranış."""
        box = QLineEdit(self)
        box.setPlaceholderText(t("imp2.filter_rows"))
        box.setClearButtonEnabled(True)

        def apply_(text: str):
            table.set_term(text)
            self._refresh_count(table, count_label)

        box.textChanged.connect(apply_)
        return box

    @staticmethod
    def _refresh_count(table: DataTable, label_):
        label_.setText(t("imp2.rows") % (table.visible_count(),
                                         table.total_count()))

    # ---------------------------------------------------------- 1) etki
    def _build_impact_tab(self):
        page = QWidget(self)
        lay = W.vbox(page, gap=T.SP.md,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))

        # --- ne değişecek? ---
        pick = W.Card(t("imp.what"))
        row = W.hbox(gap=T.SP.md)
        self.kind = W.Segmented([(KOLON, t("imp.kind_column")),
                                 (TABLO, t("imp.kind_table")),
                                 (NESNE, t("imp.kind_object"))], KOLON)
        self.kind.changed.connect(lambda _k: self._fill_targets())
        _pad_segmented(self.kind)
        row.addWidget(self.kind)
        self.target_search = QLineEdit(page)
        self.target_search.setPlaceholderText(t("imp.search").rstrip(":"))
        self.target_search.setClearButtonEnabled(True)
        self.target_search.textChanged.connect(lambda _s: self._target_timer.start())
        row.addWidget(self.target_search, 1)
        pick.add_layout(row)

        # Yazdıkça süzmek doğru his veriyor ama her tuşta 20 000 anahtarı
        # taramak takılma yapar; kısa bir bekleme vuruşları birleştiriyor.
        self._target_timer = QTimer(self)
        self._target_timer.setSingleShot(True)
        self._target_timer.setInterval(180)
        self._target_timer.timeout.connect(self._fill_targets)

        self.warn_banner = W.Banner("", "warn")
        self.warn_banner.setVisible(False)
        pick.add(self.warn_banner)
        lay.addWidget(pick)

        # --- hedefler | sonuç ---
        split = QSplitter(Qt.Horizontal, page)
        split.setChildrenCollapsible(False)

        left = W.Card(t("imp2.col_target"))
        self.target_count = W.label("", "faint")
        left.head.layout().insertWidget(1, self.target_count)
        self.target_table = self._table([
            Column("label", t("imp2.col_target"), 260, stretch=True),
            Column("uses", t("imp2.col_uses"), 70, align="right"),
        ])
        self.target_table.setMinimumWidth(T.px(220))
        self.target_table.row_activated.connect(lambda _r: self._run_impact())
        self.target_filter = self._filter_box(self.target_table,
                                              self.target_count)
        left.add(self.target_filter)
        self.target_slot = _Slot(self.target_table, "tree",
                                 t("imp2.empty_target_title"),
                                 t("imp2.empty_target_body"))
        left.add(self.target_slot)
        split.addWidget(left)

        right = W.Card(t("imp.col_what"))
        self.impact_summary = W.label(t("imp.hint"), "muted", wrap=True)
        right.add(self.impact_summary)

        tools = W.hbox(gap=T.SP.sm)
        self.impact_view = W.Segmented([("table", t("imp2.view_table")),
                                        ("tree", t("imp2.view_tree"))], "table")
        self.impact_view.changed.connect(
            lambda k: self.impact_stack.setCurrentIndex(0 if k == "table" else 1))
        _pad_segmented(self.impact_view)
        tools.addWidget(self.impact_view)
        self.impact_count = W.label("", "faint")
        tools.addWidget(self.impact_count)
        tools.addStretch(1)
        tools.addWidget(W.button(t("imp2.why"), "ghost", "eye",
                                 self._explain_selected))
        right.add_layout(tools)

        # Sütun sırası bilinçli: ÖNCE ne etkilendiği ve DURUMU — rozet ilk
        # ekranda görünsün. Ayrıntı sütunları sağda kalır, gerekirse başlığa
        # sağ tıklayıp gizlenir.
        self.impact_table = self._table([
            Column("uni", t("imp.col_what"), 220, stretch=True),
            Column("state", t("imp2.col_state"), 92, align="center"),
            Column("report", t("col.report"), 170, stretch=True),
            Column("query", t("col.query"), 110),
            Column("folder", t("col.folder"), 130),
            Column("kind", t("col.qualification"), 80),
            Column("variables", t("imp2.col_variables"), 110),
            Column("note", t("imp2.col_note"), 150),
        ])
        self._hide_columns(self.impact_table, "folder", "kind")
        self._pill(self.impact_table, "state")
        self._tone_text(self.impact_table, "note")
        self.impact_table.row_activated.connect(
            lambda _r: self._explain_selected())
        self.impact_filter = self._filter_box(self.impact_table,
                                              self.impact_count)
        right.add(self.impact_filter)

        # Ağaç görünümü: universe nesnesi → sorgu → rapor → değişken.
        # Eski arayüzün zinciri birebir korunuyor.
        self.impact_tree = _FlexTree([t("imp.col_what"), t("imp.col_detail")],
                                     [430, 320], self)
        self.impact_tree.setMinimumHeight(T.px(220))
        self.impact_tree.itemDoubleClicked.connect(
            lambda *_a: self._explain_selected(from_tree=True))

        self.impact_stack = QStackedWidget(right)
        self.impact_slot = _Slot(self.impact_table, "impact",
                                 t("imp2.empty_impact_title"),
                                 t("imp2.empty_impact_body"))
        self.impact_stack.addWidget(self.impact_slot)
        self.impact_stack.addWidget(self.impact_tree)
        self.impact_stack.setMinimumHeight(T.px(240))
        right.add(self.impact_stack)
        split.addWidget(right)

        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 6)
        split.setSizes([T.px(280), T.px(760)])
        lay.addWidget(split, 1)

        self.tabs.addTab(page, t("imp.tab_impact").strip())

    def _pill(self, table: DataTable, key: str):
        """Bir sütunu rozet olarak çizdirir."""
        for i, c in enumerate(table.model_.columns()):
            if c.key == key:
                table.setItemDelegateForColumn(i, _TonePill(table))
                return

    def _tone_text(self, table: DataTable, key: str, attr: str = "note_tone"):
        for i, c in enumerate(table.model_.columns()):
            if c.key == key:
                table.setItemDelegateForColumn(i, _ToneText(table, attr))
                return

    # -------------------------------------------------------- 2) sağlık
    def _build_health_tab(self):
        page = QWidget(self)
        lay = W.vbox(page, gap=T.SP.md,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))

        stats = W.Card(t("imp2.summary_title"))
        self.stat_exact = _Stat(t("imp2.stat_exact"))
        self.stat_prob = _Stat(t("imp2.stat_probable"))
        self.stat_unmatched = _Stat(t("imp2.stat_unmatched"))
        self.stat_rate = _Stat(t("imp2.stat_rate"))
        self.stat_high = _Stat(t("imp2.stat_high"))
        self.stat_med = _Stat(t("imp2.stat_med"))
        self.stat_low = _Stat(t("imp2.stat_low"))
        self.stat_skipped = _Stat(t("imp2.stat_skipped"))
        # İKİ SATIR, DÖRDER ÖLÇÜT: üst satır EŞLEŞME, alt satır KALİTE
        # DENETİMİ. Sekizi yan yana dizmek 900 piksellik bir ekranda sayfayı
        # yatay kaydırmaya zorluyordu; üstelik iki ayrı ölçüm tek sıra gibi
        # okunuyordu.
        for grup in ((self.stat_exact, self.stat_prob, self.stat_unmatched,
                      self.stat_rate),
                     (self.stat_high, self.stat_med, self.stat_low,
                      self.stat_skipped)):
            strip = W.hbox(gap=T.SP.sm)
            for s in grup:
                strip.addWidget(s, 1)
            stats.add_layout(strip)
        self.health_summary = W.label(t("imp.hint"), "muted", wrap=True)
        stats.add(self.health_summary)
        lay.addWidget(stats)

        card = W.Card(t("imp.tab_health").strip())
        tools = W.hbox(gap=T.SP.sm)
        # Anahtar = GÖSTERİLEN metin: süzgeç «Önem» sütunundaki metinle
        # eşleşiyor. Sabit Türkçe anahtar yazsaydık arayüz İngilizceye
        # alındığında süzgeç sessizce boş sonuç verirdi.
        self.health_sev = W.Segmented(
            [("", t("common.all")),
             (t("imp2.sev_high"), t("imp2.sev_high")),
             (t("imp2.sev_med"), t("imp2.sev_med")),
             (t("imp2.sev_low"), t("imp2.sev_low")),
             (t("imp2.sev_info"), t("imp2.sev_info"))], "")
        self.health_sev.setToolTip(t("imp2.sev_all"))
        self.health_sev.changed.connect(self._health_filter_sev)
        _pad_segmented(self.health_sev)
        tools.addWidget(self.health_sev)
        self.health_group = QComboBox(page)
        self.health_group.addItem(t("imp2.group_all"), "")
        self.health_group.setMaximumWidth(T.px(280))
        self.health_group.currentIndexChanged.connect(
            lambda _i: self._health_filter_group())
        tools.addWidget(self.health_group)
        tools.addStretch(1)
        self.health_count = W.label("", "faint")
        tools.addWidget(self.health_count)
        card.add_layout(tools)

        self.health_table = self._table([
            Column("sev", t("imp2.col_severity"), 92, align="center"),
            Column("group", t("imp2.col_group"), 180),
            Column("what", t("imp.col_finding"), 320, stretch=True),
            Column("detail", t("imp.col_detail"), 300, stretch=True),
            Column("hint", t("imp2.col_hint"), 200),
            Column("code", t("imp2.col_code"), 150, mono=True),
        ])
        # Denetim kodu test/otomasyon içindir; eski arayüz hiç göstermiyordu.
        # Sütun duruyor, yalnız varsayılanda kapalı.
        self._hide_columns(self.health_table, "code")
        self._pill(self.health_table, "sev")
        self.health_filter = self._filter_box(self.health_table,
                                              self.health_count)
        card.add(self.health_filter)
        self.health_slot = _Slot(self.health_table, "list_check",
                                 t("imp2.empty_health_title"),
                                 t("imp2.empty_health_body"))
        card.add(self.health_slot)
        lay.addWidget(card, 1)

        self.tabs.addTab(page, t("imp.tab_health").strip())

    def _health_filter_sev(self, key: str):
        self.health_table.set_column_term("sev", key)
        self._refresh_count(self.health_table, self.health_count)

    def _health_filter_group(self):
        self.health_table.set_column_term(
            "group", self.health_group.currentData() or "")
        self._refresh_count(self.health_table, self.health_count)

    # --------------------------------------------------- 3) karşılaştırma
    def _build_diff_tab(self):
        page = QWidget(self)
        lay = W.vbox(page, gap=T.SP.md,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))

        card = W.Card(t("imp.tab_diff").strip(), t("imp.diff_hint"))
        self.diff_summary = W.label("", "muted", wrap=True)
        card.add(self.diff_summary)
        self.diff_banner = W.Banner("", "warn")
        self.diff_banner.setVisible(False)
        card.add(self.diff_banner)

        tools = W.hbox(gap=T.SP.sm)
        self.diff_count = W.label("", "faint")
        self.diff_table = self._table([
            Column("risk", t("imp2.col_risk"), 92, align="center"),
            Column("change", t("imp.col_change"), 300, stretch=True),
            Column("detail", t("imp.col_detail"), 300, stretch=True),
            Column("affected", t("imp.col_affected"), 260),
        ])
        self._pill(self.diff_table, "risk")
        self.diff_filter = self._filter_box(self.diff_table, self.diff_count)
        tools.addWidget(self.diff_filter, 1)
        tools.addWidget(self.diff_count)
        card.add_layout(tools)
        self.diff_slot = _Slot(self.diff_table, "shuffle",
                               t("imp2.empty_diff_title"),
                               t("imp2.empty_diff_body"))
        card.add(self.diff_slot)
        lay.addWidget(card, 1)

        self.tabs.addTab(page, t("imp.tab_diff").strip())

    # ---------------------------------------------------------- 4) arama
    def _build_search_tab(self):
        page = QWidget(self)
        lay = W.vbox(page, gap=T.SP.md,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))

        card = W.Card(t("imp.tab_search").strip(), t("imp.search_hint"))
        row = W.hbox(gap=T.SP.sm)
        self.q = QLineEdit(page)
        self.q.setPlaceholderText(t("common.search"))
        self.q.setClearButtonEnabled(True)
        self.q.returnPressed.connect(self._run_search)
        row.addWidget(self.q, 1)
        row.addWidget(W.button(t("imp.search_go"), "primary", "search",
                               self._run_search))
        card.add_layout(row)
        self.search_summary = W.label("", "muted", wrap=True)
        card.add(self.search_summary)

        tools = W.hbox(gap=T.SP.sm)
        self.search_count = W.label("", "faint")
        self.search_table = self._table([
            Column("kind", t("col.qualification"), 140),
            Column("label", t("imp.col_hit"), 300, stretch=True),
            Column("context", t("imp.col_where"), 280, stretch=True),
            Column("detail", t("imp.col_detail"), 300, stretch=True),
        ])
        self.search_filter = self._filter_box(self.search_table,
                                              self.search_count)
        tools.addWidget(self.search_filter, 1)
        tools.addWidget(self.search_count)
        card.add_layout(tools)
        self.search_slot = _Slot(self.search_table, "search",
                                 t("imp2.empty_search_title"),
                                 t("imp2.empty_search_body"))
        card.add(self.search_slot)
        lay.addWidget(card, 1)

        self.tabs.addTab(page, t("imp.tab_search").strip())

    # ---------------------------------------------------------- 5) model
    def _build_model_tab(self):
        page = QWidget(self)
        lay = W.vbox(page, gap=T.SP.md,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))

        head = W.Card(t("imp.tab_model").strip(), t("imp.model_hint"))
        self.model_summary = W.label("", "muted", wrap=True)
        self.model_summary.setVisible(False)       # model gelince dolar
        head.add(self.model_summary)
        lay.addWidget(head)

        split = QSplitter(Qt.Horizontal, page)
        split.setChildrenCollapsible(False)

        left = W.Card(t("imp2.model_cols_section"), t("imp2.model_legend"))
        self.model_col_count = W.label("", "faint")
        left.head.layout().insertWidget(1, self.model_col_count)
        self.model_table = self._table([
            Column("mark", t("imp2.col_usage"), 44, align="center"),
            Column("table", t("imp2.col_table"), 170),
            Column("column", t("imp2.col_column"), 170, stretch=True),
            Column("uses", t("imp2.col_uses"), 70, align="right"),
        ], tag_of=lambda r: "" if r.uses else "muted")
        self.model_table.setMinimumWidth(T.px(240))
        self.model_table.row_activated.connect(lambda _r: self._model_impact())
        self.model_q = QLineEdit(page)
        self.model_q.setPlaceholderText(t("imp.search"))
        self.model_q.setClearButtonEnabled(True)
        self.model_q.textChanged.connect(lambda _s: self._model_timer.start())
        left.add(self.model_q)
        self._model_timer = QTimer(self)
        self._model_timer.setSingleShot(True)
        self._model_timer.setInterval(180)
        self._model_timer.timeout.connect(self._fill_model_columns)
        self.model_col_slot = _Slot(self.model_table, "foundation",
                                    t("imp2.empty_model_title"),
                                    t("imp2.empty_model_body"))
        left.add(self.model_col_slot)
        split.addWidget(left)

        right = W.Card(t("imp2.model_find_short"), t("imp.model_findings"))
        self.model_find_count = W.label("", "faint")
        right.head.layout().insertWidget(1, self.model_find_count)
        self.model_find_table = self._table([
            Column("sev", t("imp2.col_severity"), 92, align="center"),
            Column("what", t("imp.col_finding"), 200, stretch=True),
            Column("detail", t("imp2.col_message"), 280, stretch=True),
            Column("hint", t("imp2.col_hint"), 200),
        ])
        self._pill(self.model_find_table, "sev")
        self.model_find_filter = self._filter_box(self.model_find_table,
                                                  self.model_find_count)
        right.add(self.model_find_filter)
        self.model_find_slot = _Slot(self.model_find_table, "list_check",
                                     t("imp2.empty_model_find_title"),
                                     t("imp2.empty_model_find_body"))
        right.add(self.model_find_slot)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 6)
        split.setSizes([T.px(380), T.px(700)])
        lay.addWidget(split, 1)

        # Sürüm farkı KENDİ kartında: eski arayüzde aynı ağaca yazılıyor ve
        # tutarsızlık listesinin üstünü siliyordu. Artık ikisi yan yana durur.
        self.model_diff_card = W.Card(t("imp2.model_diff_section"))
        self.model_diff_summary = W.label("", "muted", wrap=True)
        self.model_diff_card.add(self.model_diff_summary)
        self.model_diff_banner = W.Banner("", "warn")
        self.model_diff_banner.setVisible(False)
        self.model_diff_card.add(self.model_diff_banner)
        self.model_diff_count = W.label("", "faint")
        self.model_diff_table = self._table([
            Column("risk", t("imp2.col_risk"), 92, align="center"),
            Column("change", t("imp.col_change"), 300, stretch=True),
            Column("detail", t("imp.col_detail"), 340, stretch=True),
            Column("affected", t("imp.col_affected"), 240),
        ])
        self._pill(self.model_diff_table, "risk")
        self.model_diff_filter = self._filter_box(self.model_diff_table,
                                                  self.model_diff_count)
        drow = W.hbox(gap=T.SP.sm)
        drow.addWidget(self.model_diff_filter, 1)
        drow.addWidget(self.model_diff_count)
        self.model_diff_card.add_layout(drow)
        self.model_diff_card.add(self.model_diff_table)
        self.model_diff_card.setVisible(False)
        lay.addWidget(self.model_diff_card)

        self.tabs.addTab(page, t("imp.tab_model").strip())

    # ------------------------------------------------------- komut çubuğu
    def _build_commands(self):
        """Eylemler SABİT çubukta ve sekmeye göre değişir.

        Gerekçe `Page` belgesinde: uzun bir işte düğmenin ekrandan çıkması
        kabul edilemez. Düğmeler kaydırma alanının dışında, her zaman görünür.
        """
        self.cmd_stack = QStackedWidget(self.command_bar)

        def rowbox(*buttons) -> QWidget:
            host = QWidget(self.cmd_stack)
            lay = W.hbox(host, gap=T.SP.sm)
            for b in buttons:
                lay.addWidget(b)
            lay.addStretch(1)
            return host

        self.btn_run = W.button(t("imp.run"), "primary", "play",
                                self._run_impact)
        self.btn_export = W.button(t("imp.export"), "", "export",
                                   self._export_impact)
        self.btn_health = W.button(t("imp.refresh"), "primary", "list_check",
                                   self._refresh_health)
        self.btn_full = W.button(t("imp.full_report"), "", "export",
                                 self._export_report)
        self.btn_diff = W.button(t("imp.diff_pick"), "primary", "shuffle",
                                 self._run_diff)
        self.btn_search = W.button(t("imp.search_go"), "primary", "search",
                                   self._run_search)
        self.btn_model = W.button(t("imp.model_pick"), "primary", "folder_open",
                                  self._pick_model)
        self.btn_model_diff = W.button(t("imp.model_diff"), "", "shuffle",
                                       self._model_diff)
        self.btn_model_diff.setEnabled(False)

        csv_tip = t("imp2.export_csv_tip")
        self._csv_buttons = []
        rows = []
        for extra in ((self.btn_run, self.btn_export), (self.btn_health, self.btn_full),
                      (self.btn_diff,), (self.btn_search,),
                      (self.btn_model, self.btn_model_diff)):
            csv = W.button(t("imp2.export_csv"), "ghost", "save",
                           self._export_csv, csv_tip)
            self._csv_buttons.append(csv)
            rows.append(rowbox(*extra, csv))
        for r in rows:
            self.cmd_stack.addWidget(r)
        self.add_command(self.cmd_stack)
        self.command_stretch()

        # --- iş göstergesi ---
        self.busy_label = W.label("", "faint")
        self.add_command(self.busy_label)
        self.busy_bar = QProgressBar(self.command_bar)
        self.busy_bar.setRange(0, 0)                 # belirsiz süre
        self.busy_bar.setTextVisible(False)
        self.busy_bar.setFixedWidth(T.px(120))
        self.busy_bar.setVisible(False)
        self.add_command(self.busy_bar)
        self.btn_cancel = W.button(t("common.cancel"), "danger", "stop",
                                   self._cancel_job)
        self.btn_cancel.setVisible(False)
        self.add_command(self.btn_cancel)

    def _apply_tab_icons(self):
        p = T.palette()
        for i, name in enumerate(("impact", "list_check", "shuffle", "search",
                                  "schema")):
            self.tabs.setTabIcon(i, icons.icon(name, 16, p.ink_2))
            self.tabs.setIconSize(icons.size_hint(16))

    def _tab_changed(self, index: int):
        # İlk sekme eklenirken de tetiklenir; o anda komut çubuğu henüz
        # kurulmamış olabilir.
        if not hasattr(self, "cmd_stack"):
            return
        self.cmd_stack.setCurrentIndex(max(0, min(index, 4)))
        # Sağlık sekmesi ilk açılışta kendi kendine çalışsın: kullanıcıdan
        # "denetimi çalıştır"ı bulmasını beklemek gereksiz bir adım.
        if index == 1 and not self._health_done and self._result is not None:
            self._refresh_health()

    # ----------------------------------------------------------- veri akışı
    def set_result(self, result: Optional[AnalysisResult]) -> None:
        """Yeni analiz sonucu — indeks geçersiz, tembel yeniden kurulur."""
        self._result = result
        self._index = None
        self._index_for = None
        self._impact = None
        self._health_done = False
        self._targets = []

        self.target_table.set_rows([])
        self.target_slot.show_table(False)
        self.impact_table.set_rows([])
        self.impact_tree.clear()
        self.impact_slot.show_table(False)
        self.health_table.set_rows([])
        self.health_slot.show_table(False)
        self.impact_summary.setText(t("imp.hint"))
        self.health_summary.setText(t("imp.hint"))
        self.warn_banner.setVisible(False)
        self.set_metric("")
        for s in (self.stat_exact, self.stat_prob, self.stat_unmatched,
                  self.stat_rate, self.stat_high, self.stat_med,
                  self.stat_low, self.stat_skipped):
            s.set_value("—", "muted")
        self._set_enabled_for_result()

        # Yüklü model KORUNUR; yalnız kapsamı yeni analize göre hesaplanır.
        if self._model is not None:
            self._refresh_model()

    def _set_enabled_for_result(self):
        on = self._result is not None
        for b in (self.btn_run, self.btn_export, self.btn_health, self.btn_full,
                  self.btn_diff, self.btn_search):
            b.setEnabled(on)
        self.btn_model_diff.setEnabled(on and self._model is not None)

    def index(self) -> Optional[L.LineageIndex]:
        """İndeksi (gerekirse kurarak) döndürür — ESZAMANLI.

        Dışarıdan (ör. depoya kaydet, veri sözlüğü) böyle çağrılıyor; sayfa
        kendi içinde `_with_index` ile arka plan sürümünü kullanır.
        """
        if self._index is not None or self._result is None:
            return self._index
        job = self._job
        if job is not None and job.isRunning() and self._job_label == "index":
            job.wait()                   # süren işi ikinci kez yapma
            if isinstance(job.result, L.LineageIndex):
                self._store_index(job.result)
                return self._index
        self._on_status(t("imp.building"))
        self._store_index(L.build_index(self._result))
        self._on_status(t("status.ready"))
        return self._index

    def _store_index(self, ix) -> None:
        self._index = ix
        self._index_for = self._result
        s = ix.stats if ix is not None else None
        if s:
            # İçeriği OKUNMUŞ tek bir universe yoksa eşleşme oranı
            # ÖLÇÜLEMEZ; başlıkta "%0" yazmak "hiçbir nesne eşleşmedi"
            # gibi okunuyor — oysa soru hiç sorulamamış durumda.
            olculur = any(u.objects for u in ix.universes.values())
            self.set_metric("%.0f%%" % (100.0 * s["oran"]) if olculur else "")

    def refresh(self) -> None:
        """Sayfa görünür olduğunda çağrılır."""
        if self._result is None:
            return
        if not self._targets:
            self._with_index(self._fill_targets)

    def on_show(self) -> None:
        """Qt kabuğunun sayfa gösterildi kancası."""
        self.refresh()

    def model(self):
        """Yüklü PowerDesigner modeli (ya da None)."""
        return self._model

    # ------------------------------------------------------------ arka plan
    def _with_index(self, then: Callable[[], None]) -> None:
        """İndeks hazırsa hemen, değilse ARKA PLANDA kurup sonra çalıştırır."""
        if self._result is None:
            return
        if self._index is not None and self._index_for is self._result:
            then()
            return
        hedef = self._result

        def build():
            return L.build_index(hedef)

        def keep(ix):
            # İptal edilse bile indeksi SAKLA: kurulmuş bir indeksi atmak
            # kullanıcıya ikinci kez bekleme ödetir. Yalnız bu arada sonuç
            # değiştiyse at.
            if hedef is self._result:
                self._store_index(ix)

        self._start_job("index", t("imp.building"), build,
                        on_ok=lambda _ix: then(), on_any=keep)

    def _start_job(self, label: str, status: str, fn: Callable,
                   on_ok: Callable, on_err: Callable | None = None,
                   on_any: Callable | None = None) -> bool:
        """Ağır işi iplikte başlatır. Aynı anda tek iş."""
        if self._job is not None and self._job.isRunning():
            W.Toast(self.window(), t("imp2.busy"), "warn")
            return False
        job = _Job(fn, self)
        self._job = job
        self._job_label = label
        self._job_start = time.monotonic()

        def finish_ok(res, j=job):
            if on_any is not None:
                try:
                    on_any(res)
                except Exception:                    # noqa: BLE001
                    pass
            mine = self._job is j
            if mine:
                self._busy_off()
            if j.cancelled:
                return
            on_ok(res)

        def finish_err(msg: str, j=job):
            if self._job is j:
                self._busy_off()
            if j.cancelled:
                return
            if on_err is not None:
                on_err(msg)
            else:
                self._error(t("imp2.failed"), msg)

        job.ok.connect(finish_ok)
        job.err.connect(finish_err)
        job.finished.connect(job.deleteLater)
        self._busy_on(status)
        job.start()
        return True

    def _busy_on(self, status: str):
        self.busy_label.setText(status)
        self.busy_bar.setVisible(True)
        self.btn_cancel.setVisible(True)
        self._on_status(status)
        self._timer.start()

    def _busy_off(self):
        self._timer.stop()
        self._job = None
        self._job_label = ""
        self.busy_label.setText("")
        self.busy_bar.setVisible(False)
        self.btn_cancel.setVisible(False)
        self._on_status(t("status.ready"))

    def _tick(self):
        """Geçen süre — işin yaşadığını göstermek sabrı uzatır."""
        if self._job is None:
            return
        sn = int(time.monotonic() - self._job_start)
        base = self.busy_label.text().split("  ·  ")[0]
        self.busy_label.setText("%s  ·  %s" % (base, t("imp2.elapsed") % sn))

    def _stop_jobs(self):
        """Çıkışta: süren işi iptal işaretle ve kısa bir süre bekle."""
        job = self._job
        if job is not None and job.isRunning():
            job.cancelled = True
            job.wait(3000)

    def _cancel_job(self):
        """İş iptali: iplik bitene kadar çalışır ama SONUÇ ATILIR.

        Ayrıştırıcılar kesilemiyor; kullanıcının beklemek zorunda kalmaması
        için arayüz hemen serbest bırakılıyor.
        """
        job = self._job
        if job is None:
            return
        job.cancelled = True
        self._busy_off()
        self._on_status(t("imp2.cancelled"))
        W.Toast(self.window(), t("imp2.cancelled"), "warn")

    # ------------------------------------------------------------- hedefler
    def _fill_targets(self) -> None:
        ix = self._index
        if ix is None:
            self._with_index(self._fill_targets)
            return
        ara = (self.target_search.text() or "").strip()
        araf = L.fold(ara)
        tur = self.kind.value()
        rows: list[_TargetRow] = []

        if tur == KOLON:
            for anahtar in sorted(ix.by_column):
                tablo, _, kolon = anahtar.partition(".")
                if araf and araf not in anahtar:
                    continue
                rows.append(_TargetRow(
                    label="%s.%s" % (tablo.upper(), kolon.upper()),
                    uses=len(ix.by_column.get(anahtar, ())),
                    a=tablo, b=kolon))
        elif tur == TABLO:
            for tablo in sorted(ix.by_table):
                if araf and araf not in tablo:
                    continue
                rows.append(_TargetRow(label=tablo.upper(),
                                       uses=len(ix.by_table.get(tablo, ())),
                                       a=tablo, b=""))
        else:
            for _uk, uni in sorted(ix.universes.items()):
                for uo in uni.objects or ():
                    ad = uo.get("name", "")
                    klasor = uo.get("folder", "")
                    gor = "%s ▸ %s%s" % (uni.name,
                                         (klasor + "\\") if klasor else "", ad)
                    if araf and araf not in L.fold(gor):
                        continue
                    anahtar = (L.universe_key(uni.name), L.fold(klasor),
                               L.fold(ad))
                    rows.append(_TargetRow(
                        label=gor, uses=len(ix.by_object.get(anahtar, ())),
                        a=uni.name, b=ad))

        self._targets = rows
        self.target_table.set_rows(rows)
        self.target_slot.show_table(bool(rows))
        self._refresh_count(self.target_table, self.target_count)
        self.impact_summary.setText(
            t("imp.targets") % (len(rows), t("imp.kind_" + tur).lower()))

        # BOŞ LİSTE YANILTICIDIR. Kolon/tablo hedefleri yalnız içeriği OKUNMUŞ
        # universe'lerden gelir; okunmamışsa liste boş kalır ve kullanıcı bunu
        # "etki yok" sanabilir. Doğrusu: "bu analiz bu soruyu cevaplayamaz".
        icerikli = sum(1 for u in ix.universes.values() if u.objects)
        if not rows and not ara:
            if not ix.universes:
                self._warn(t("imp.no_universe"), "danger")
            elif not icerikli:
                self._warn(t("imp.no_content") % len(ix.universes), "danger")
            else:
                self._warn("")
        elif icerikli < len(ix.universes):
            # Kısmi kapsam: liste dolu ama eksik — sessiz kalmak yanıltır
            self._warn(t("imp.partial_coverage") % (icerikli,
                                                    len(ix.universes)))
        else:
            self._warn("")

    def _warn(self, text: str, tone: str = "warn"):
        self.warn_banner.setVisible(bool(text))
        if text:
            self.warn_banner.set_tone(tone)
            self.warn_banner.set_text(text)

    # ---------------------------------------------------------------- etki
    def _run_impact(self) -> None:
        ix = self._index
        if ix is None:
            self._with_index(self._run_impact)
            return
        row = self.target_table.current_row()
        if row is None:
            rows = self.target_table.visible_rows()
            if not rows:
                return
            row = rows[0]
        tur = self.kind.value()
        if tur == KOLON:
            imp = ix.impact_of_column(row.a, row.b)
        elif tur == TABLO:
            imp = ix.impact_of_table(row.a)
        else:
            imp = ix.impact_of_object(row.a, row.b)
        self._impact = imp
        self._render_impact(row.label, imp)

    def _render_impact(self, baslik: str, imp: L.Impact) -> None:
        self.impact_summary.setText("%s  →  %s" % (baslik, imp.summary()))
        # SQL'i çözülemeyen nesne varsa liste EKSİK olabilir; susmak yanıltır.
        self._warn((t("imp.partial") % len(imp.partial)) if imp.partial else "")

        rows: list[_ImpactRow] = []
        for uni, uo in imp.uni_objects:
            klasor = uo.get("folder", "")
            uni_label = _uni_object_label(uni.name, uo)
            kind = uo.get("kind", "") or uo.get("dataType", "")
            # Eski arayüzdeki eşleştirme ölçütü birebir korunuyor: aynı nesne
            # örneği ya da aynı klasör+ad.
            kullanim = [m for m in imp.matches
                        if m.uni_object is uo or (
                            m.uni_object is not None
                            and L.fold(m.uni_object.get("name", ""))
                            == L.fold(uo.get("name", ""))
                            and L.fold(m.uni_object.get("folder", ""))
                            == L.fold(klasor))]
            if not kullanim:
                rows.append(_ImpactRow(
                    uni=uni_label, kind=kind, query="", report="", folder="",
                    state=t("imp2.conf_unused"), variables="",
                    note=t("imp.no_report"), tone="warn", note_tone="warn"))
                continue
            for m in kullanim:
                not_ = t("imp.not_used") if m.used_in_report is False else ""
                rows.append(_ImpactRow(
                    uni=uni_label, kind=kind, query=m.query.name,
                    report=m.report.name, folder=m.report.folder or "",
                    state=_conf_label(m.confidence),
                    variables=", ".join("ƒ " + v for v in m.used_by_variables),
                    note=not_, tone=_conf_tone(m.confidence),
                    note_tone="danger" if not_ else "", match=m))

        self.impact_table.set_rows(rows)
        self.impact_slot.show_table(bool(rows))
        if not rows:
            self.impact_slot.set_empty(t("imp.none"), t("imp2.empty_none_body"))
        self._refresh_count(self.impact_table, self.impact_count)
        self._build_impact_tree(imp)

    def _build_impact_tree(self, imp: L.Impact) -> None:
        """Ağaç görünümü — universe nesnesi ▸ sorgu ▸ rapor ▸ değişken."""
        tree = self.impact_tree
        tree.clear()
        if not imp.uni_objects:
            QTreeWidgetItem(tree, [t("imp.none"), ""])
            return
        for uni, uo in imp.uni_objects:
            klasor = uo.get("folder", "")
            kok = QTreeWidgetItem(
                tree, [_uni_object_label(uni.name, uo),
                       uo.get("kind", "") or uo.get("dataType", "")])
            tree.mark_group(kok)
            tree.mark_tone(kok, "accent")
            kok.setExpanded(True)

            kullanim = [m for m in imp.matches
                        if m.uni_object is uo or (
                            m.uni_object is not None
                            and L.fold(m.uni_object.get("name", ""))
                            == L.fold(uo.get("name", ""))
                            and L.fold(m.uni_object.get("folder", ""))
                            == L.fold(klasor))]
            if not kullanim:
                bos = QTreeWidgetItem(kok, [t("imp.no_report"), ""])
                tree.mark_tone(bos, "warn")
                continue

            sorgular: dict[tuple, QTreeWidgetItem] = {}
            for m in kullanim:
                anahtar = (id(m.report), id(m.query))
                if anahtar not in sorgular:
                    dugum = QTreeWidgetItem(kok, [m.query.name, t("imp.query")])
                    dugum.setExpanded(True)
                    sorgular[anahtar] = dugum
                rapor = QTreeWidgetItem(sorgular[anahtar],
                                        [m.report.name, m.report.folder or ""])
                rapor.setData(0, Qt.UserRole + 1, m)     # kanıt zinciri için
                if m.confidence != L.KESIN:
                    tree.mark_tone(rapor, "warn")
                for vn in m.used_by_variables:
                    QTreeWidgetItem(rapor, ["ƒ " + vn, t("imp.variable")])
                if m.used_in_report is False:
                    uyari = QTreeWidgetItem(rapor, [t("imp.not_used"), ""])
                    tree.mark_tone(uyari, "danger")

    # ------------------------------------------------------ sağlık denetimi
    def _refresh_health(self) -> None:
        if self._result is None:
            return
        ix = self._index
        if ix is None:
            self._with_index(self._refresh_health)
            return
        sonuc = self._result
        self._start_job("health", t("imp2.health_running"),
                        lambda: _health_rows(ix, sonuc),
                        on_ok=self._render_health)

    def _render_health(self, payload) -> None:
        rows, stats, lint_report = payload
        self._health_done = True
        self.health_table.set_rows(rows)
        self.health_slot.show_table(bool(rows))
        self._refresh_count(self.health_table, self.health_count)

        # Bulgu türü süzgecini gerçek gruplarla doldur
        gruplar: list[str] = []
        for r in rows:
            if r.group not in gruplar:
                gruplar.append(r.group)
        self.health_group.blockSignals(True)
        self.health_group.clear()
        self.health_group.addItem(t("imp2.group_all"), "")
        for g in gruplar:
            self.health_group.addItem(g, g)
        self.health_group.blockSignals(False)

        ozet = t("imp.match_rate") % (stats["kesin"], stats["olası"],
                                      stats["yok"], 100.0 * stats["oran"])
        if lint_report.skipped:
            ozet += "   ·   " + t("imp.lint_skipped") % len(lint_report.skipped)
        self.health_summary.setText(ozet + "   ·   " + lint_report.summary())

        c = lint_report.counts()
        from ...parser import lint as _lint
        self.stat_exact.set_value(stats["kesin"], "ok")
        self.stat_prob.set_value(stats["olası"], "warn")
        self.stat_unmatched.set_value(stats["yok"],
                                      "danger" if stats["yok"] else "ok")
        self.stat_rate.set_value("%.0f%%" % (100.0 * stats["oran"]), "accent")
        self.stat_high.set_value(c[_lint.YUKSEK],
                                 "danger" if c[_lint.YUKSEK] else "ok")
        self.stat_med.set_value(c[_lint.ORTA], "warn" if c[_lint.ORTA] else "ok")
        self.stat_low.set_value(c[_lint.DUSUK], "info")
        self.stat_skipped.set_value(len(lint_report.skipped),
                                    "warn" if lint_report.skipped else "muted")

    # --------------------------------------------------------- karşılaştırma
    def _run_diff(self) -> None:
        if self._result is None:
            self._info(t("imp.diff_no_current"))
            return
        yol, _ = QFileDialog.getOpenFileName(
            self, t("imp.diff_pick"), "",
            "WebI (*.wiproj *.wiuni);;" + t("dlg.all_files") + " (*.*)")
        if not yol:
            return
        yeni = self._result

        def work():
            import json
            from ...parser import diff as _diff
            from ...parser.serialize import dict_to_result
            with open(yol, encoding="utf-8") as fh:
                onceki = dict_to_result(json.load(fh))
            return _diff.compare(onceki, yeni)

        self._start_job("diff", t("imp.diff_running"), work,
                        on_ok=self._render_diff,
                        on_err=lambda msg: self._error(t("imp.diff_fail"), msg))

    def _render_diff(self, rapor) -> None:
        self.diff_summary.setText(rapor.summary())
        self.diff_banner.setVisible(not rapor.impact_measurable
                                    and bool(rapor.changes))
        if not rapor.impact_measurable:
            self.diff_banner.set_tone("warn")
            self.diff_banner.set_text(t("imp.model_diff_unmeasured"))
        rows = self._diff_rows(rapor)
        self.diff_table.set_rows(rows)
        self.diff_slot.show_table(bool(rows))
        if not rows:
            self.diff_slot.set_empty(t("imp.diff_same"), t("imp.diff_hint"))
        self._refresh_count(self.diff_table, self.diff_count)

    @staticmethod
    def _diff_rows(rapor, with_universe: bool = True) -> list[_DiffRow]:
        """Değişiklikleri satıra çevirir; riskli olanlar başta.

        Eski arayüzde riskli/diğer iki ayrı ağaç köküydü. Burada sıralama aynı
        işi görüyor ve üstüne «Risk» sütunu süzülebiliyor.
        """
        rows: list[_DiffRow] = []
        for c in sorted(rapor.changes, key=lambda x: (not x.risky,)):
            hedef = ("%s ▸ %s" % (c.universe, c.target)) if with_universe \
                else c.target
            rows.append(_DiffRow(
                risk=t("imp2.risk_risky") if c.risky else t("imp2.risk_other"),
                change="%s %s" % (_action_mark(c.action), hedef),
                detail=c.detail,
                affected=", ".join(c.affected),
                tone="danger" if c.risky else "muted"))
        return rows

    # ---------------------------------------------------------------- arama
    def _run_search(self) -> None:
        if self._result is None:
            self.search_summary.setText(t("imp.diff_no_current"))
            return
        sonuc, soru = self._result, self.q.text()
        if not (soru or "").strip():
            return

        def work():
            from ...parser import search as _search
            res = _search.search(sonuc, soru)
            gruplar = res.by_kind()
            rows = [_HitRow(kind=tur, label=h.label, context=h.context,
                            detail=h.detail)
                    for tur in _search.SIRA for h in gruplar.get(tur, ())]
            return res, rows

        self._start_job("search", t("imp2.search_running"), work,
                        on_ok=self._render_search)

    def _render_search(self, payload) -> None:
        res, rows = payload
        self.search_summary.setText(res.summary())
        self.search_table.set_rows(rows)
        self.search_slot.show_table(bool(rows))
        if not rows:
            self.search_slot.set_empty(t("empty.filtered.title"),
                                       t("empty.filtered.body"))
        self._refresh_count(self.search_table, self.search_count)

    # ---------------------------------------------------------------- model
    def _pick_model(self) -> None:
        yol = QFileDialog.getExistingDirectory(self, t("imp.model_pick"))
        if not yol:
            return

        def work():
            from ...parser import pdm as _pdm
            return _pdm.parse_path(yol)

        def ok(model):
            if not model.tables:
                self._info(t("imp.model_empty"))
                return
            self._model = model
            self.btn_model_diff.setEnabled(True)
            self._refresh_model()

        self._start_job("model", t("imp.model_loading"), work, on_ok=ok,
                        on_err=lambda m: self._error(t("imp.model_fail"), m))

    def _refresh_model(self) -> None:
        """Model yüklendikten sonra kapsam + tutarsızlıkları gösterir."""
        if self._model is None:
            return
        if self._result is not None and self._index is None:
            self._with_index(self._refresh_model)
            return
        ix, model, sonuc = self._index, self._model, self._result

        ozet = model.summary()
        if ix is not None:
            from ...parser import pdm as _pdm
            ozet += "  ·  " + _pdm.match_columns(model,
                                                 ix.by_column.keys()).summary()
        self.model_summary.setText(ozet)
        self.model_summary.setVisible(True)
        self._fill_model_columns()

        if ix is None:
            return

        def work():
            from ...parser import lint as _lint
            rapor = _lint.check_model(model, ix, sonuc)
            sev_text = {_lint.YUKSEK: t("imp2.sev_high"),
                        _lint.ORTA: t("imp2.sev_med"),
                        _lint.DUSUK: t("imp2.sev_low")}
            rows = []
            for onem in (_lint.YUKSEK, _lint.ORTA, _lint.DUSUK):
                for f in rapor.by_severity(onem):
                    rows.append(_FindRow(
                        sev=sev_text[onem], group=f.code,
                        what="%s ▸ %s" % (f.universe, f.target),
                        detail=f.message, hint=f.hint, code=f.code,
                        tone=_SEV_TONE.get(onem, "info")))
            return rows

        def ok(rows):
            self.model_find_table.set_rows(rows)
            self.model_find_slot.show_table(bool(rows))
            self._refresh_count(self.model_find_table, self.model_find_count)

        self._start_job("model_lint", t("imp2.health_running"), work, on_ok=ok)

    def _fill_model_columns(self) -> None:
        """Model kolonlarını, BI'da kaç yerde kullanıldığıyla listeler."""
        if self._model is None:
            return
        ix = self._index
        ara = L.fold((self.model_q.text() or "").strip())
        rows: list[_ModelColRow] = []
        for tbl in self._model.tables:
            for c in tbl.columns:
                anahtar = "%s.%s" % (L.fold(tbl.name), L.fold(c.name))
                if ara and ara not in anahtar:
                    continue
                n = len(ix.by_column.get(anahtar, ())) if ix else 0
                # Dolu daire = BI kullanıyor. Simge değil METİN: tabloda
                # sıralanabilir ve kopyalanabilir kalsın.
                rows.append(_ModelColRow(mark="●" if n else "○",
                                         table=tbl.name, column=c.name,
                                         uses=n))
        self._model_targets = [(r.table, r.column) for r in rows]
        self.model_table.set_rows(rows)
        self.model_col_slot.show_table(bool(rows))
        self._refresh_count(self.model_table, self.model_col_count)

    def _model_impact(self) -> None:
        """Seçili model kolonundan raporlara in — Etki sekmesine geçer."""
        row = self.model_table.current_row()
        ix = self._index
        if row is None:
            return
        if ix is None:
            self._with_index(self._model_impact)
            return
        imp = ix.impact_of_column(row.table, row.column)
        if not imp.uni_objects:
            self._info(t("imp.model_unused") % ("%s.%s" % (row.table,
                                                           row.column)))
            return
        self._impact = imp
        self.kind.set_value(KOLON)
        self._render_impact("%s.%s" % (row.table, row.column), imp)
        self.tabs.setCurrentIndex(0)

    def _model_diff(self) -> None:
        """Yüklü modeli BAŞKA bir sürümüyle karşılaştırır.

        Universe farkı "BI'da ne değişti" der; bu ondan öncesini söyler:
        veri tabanı tarafında ne değişecek ve hangi rapora çarpacak.
        """
        if self._model is None:
            self._info(t("imp.model_need_first"))
            return
        yol = QFileDialog.getExistingDirectory(self, t("imp.model_diff_pick"))
        if not yol:
            return
        model, ix = self._model, self.index()

        def work():
            from ...parser import diff as _diff, pdm as _pdm
            oteki = _pdm.parse_path(yol)
            if not oteki.tables:
                return None
            # Seçilen klasör ESKİ sürüm sayılır; ekranda duran model YENİ olan.
            return _diff.compare_models(oteki, model, ix)

        def ok(rapor):
            if rapor is None:
                self._info(t("imp.model_empty"))
                return
            self._render_model_diff(rapor)

        self._start_job("model_diff", t("imp2.model_diff_running"), work,
                        on_ok=ok,
                        on_err=lambda m: self._error(t("imp.model_fail"), m))

    def _render_model_diff(self, rapor) -> None:
        self.model_diff_card.setVisible(True)
        self.model_diff_summary.setText(rapor.summary())
        # "Riskli değişiklik yok" ile "riski ölçemedik" aynı şey değildir;
        # universe içeriği okunmamışsa bunu açıkça söylüyoruz.
        olcusuz = not rapor.impact_measurable
        self.model_diff_banner.setVisible(olcusuz)
        if olcusuz:
            self.model_diff_banner.set_tone("warn")
            self.model_diff_banner.set_text(t("imp.model_diff_unmeasured"))
        # Eski arayüz etkilenen raporları AYRINTI metnine ekliyordu, çünkü
        # ağaçta ayrı sütun yoktu. Burada kendi sütunu var; aynı listeyi iki
        # kez yazmak gürültü olurdu.
        rows = self._diff_rows(rapor, with_universe=False)
        self.model_diff_table.set_rows(rows)
        if not rows:
            self.model_diff_summary.setText(t("imp.diff_same"))
        self._refresh_count(self.model_diff_table, self.model_diff_count)

    # ------------------------------------------------- "neden bu eşleşti?"
    def _explain_selected(self, from_tree: bool = False) -> None:
        """Seçili rapor satırının kanıt zincirini ayrı pencerede gösterir."""
        m = None
        if from_tree or self.impact_view.value() == "tree":
            it = self.impact_tree.currentItem()
            if it is not None:
                m = it.data(0, Qt.UserRole + 1)
        else:
            row = self.impact_table.current_row()
            m = getattr(row, "match", None) if row is not None else None
        ix = self._index
        if m is None or ix is None:
            W.Toast(self.window(), t("imp2.why_none"), "warn")
            return

        dlg = QDialog(self.window())
        dlg.setWindowTitle(t("imp.why_title") % m.obj.name)
        dlg.resize(T.px(860), T.px(560))
        lay = W.vbox(dlg, gap=T.SP.md,
                     margins=(T.SP.xl, T.SP.lg, T.SP.xl, T.SP.lg))
        lay.addWidget(W.label(t("imp.why_hint"), "faint", wrap=True))
        lay.addWidget(W.hair())

        view = W.KeyValueView(t("imp.col_what"), t("imp.col_detail"), 210, dlg)
        p = T.palette()
        grup = None
        for baslik, deger in ix.explain(m):
            alt = baslik.startswith(" ")
            metin = baslik.strip()
            uyari = ("⚠" in baslik) or ("HAYIR" in str(deger))
            if alt and grup is not None:
                it = view.pair(metin, deger, grup,
                               mono=metin in ("identifier", "çözülmüş"))
            else:
                grup = view.group(metin)
                grup.setText(1, str(deger))
                it = grup
            if uyari:
                it.setForeground(0, QColor(p.danger))
                it.setForeground(1, QColor(p.danger))
        view.expand_all_items(True)
        lay.addWidget(view, 1)

        close = W.button(t("common.close"), "primary", "close", dlg.accept)
        row = W.hbox(gap=T.SP.sm)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        dlg.exec()

    # --------------------------------------------------------- dışa aktarma
    def _export_impact(self) -> None:
        if self._impact is None:
            self._info(t("imp.nothing_export"))
            return
        yol, _ = QFileDialog.getSaveFileName(
            self, t("imp.export"), "etki-analizi.xlsx",
            "Excel (*.xlsx);;HTML (*.html)")
        if not yol:
            return
        imp = self._impact

        def work():
            from ...reporting import export_impact
            export_impact(imp, yol)
            return yol

        self._start_job("export", t("imp2.export_running"), work,
                        on_ok=lambda p: self._info(t("imp.exported") % p),
                        on_err=lambda m: self._error(t("imp.export_fail"), m))

    def _export_report(self) -> None:
        """Lineage + denetim raporunun tamamını tek Excel dosyasına yazar."""
        if self._result is None:
            self._info(t("imp.diff_no_current"))
            return
        ix = self._index
        if ix is None:
            self._with_index(self._export_report)
            return
        yol, _ = QFileDialog.getSaveFileName(
            self, t("imp.full_report"), "lineage-denetim-raporu.xlsx",
            "Excel (*.xlsx)")
        if not yol:
            return
        sonuc = self._result

        def work():
            from ...parser import lint as _lint
            from ...reporting import export_lineage_report
            export_lineage_report(ix, yol, _lint.check(sonuc, ix))
            return yol

        self._start_job("export", t("imp2.export_running"), work,
                        on_ok=lambda p: self._info(t("imp.exported") % p),
                        on_err=lambda m: self._error(t("imp.export_fail"), m))

    def _active_table(self) -> DataTable:
        """Komut çubuğundaki CSV düğmesi hangi tabloya bakıyor?"""
        i = self.tabs.currentIndex()
        if i == 0:
            return self.impact_table
        if i == 1:
            return self.health_table
        if i == 2:
            return self.diff_table
        if i == 3:
            return self.search_table
        return (self.model_diff_table
                if self.model_diff_card.isVisible()
                and self.model_diff_table.total_count()
                else self.model_find_table)

    def _export_csv(self) -> None:
        table = self._active_table()
        if not table.visible_count():
            self._info(t("imp2.nothing_csv"))
            return
        yol, _ = QFileDialog.getSaveFileName(
            self, t("dlg.save_csv"), "etki-analizi.csv", "CSV (*.csv)")
        if not yol:
            return
        n = table.export_csv(yol)
        W.Toast(self.window(),
                "%s %s (%d)" % (t("imp2.csv_saved"), os.path.basename(yol), n))

    # ------------------------------------------------------------- iletiler
    def _info(self, text: str) -> None:
        QMessageBox.information(self.window(), t("app.title"), text)

    def _error(self, head: str, detail: str) -> None:
        QMessageBox.critical(self.window(), t("app.title"),
                             "%s\n%s" % (head, detail))

    def _rebuild_index(self) -> None:
        """İndeksi zorla yeniden kurar — CMS'ten içerik okunduktan sonra."""
        if self._result is None:
            return
        self._index = None
        self._index_for = None
        self._health_done = False
        self._with_index(lambda: (self._fill_targets(),
                                  W.Toast(self.window(), t("imp2.index_done"))))

    # -------------------------------------------------------------- görünüm
    def restyle(self) -> None:
        super().restyle()
        self._apply_tab_icons()
        for s in (self.stat_exact, self.stat_prob, self.stat_unmatched,
                  self.stat_rate, self.stat_high, self.stat_med,
                  self.stat_low, self.stat_skipped):
            s.restyle()
        for tbl in (self.target_table, self.impact_table, self.health_table,
                    self.diff_table, self.search_table, self.model_table,
                    self.model_find_table, self.model_diff_table):
            tbl.refresh_metrics()
        self.impact_tree.refresh_metrics()
