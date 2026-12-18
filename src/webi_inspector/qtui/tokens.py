"""Tasarım belirteçleri — renk, tipografi, aralık, köşe, yükseklik.

TEK KAYNAK. Arayüzün hiçbir yerinde ham piksel ya da ham renk kodu yazılmaz;
hepsi buradan okunur. Görünümü değiştirmek için tek dosya yeter.

TASARIM YÖNÜ — "ölçü aleti"
    Bu bir web sayfası değil, bir enstrüman paneli. İş: opak bir CMS'i
    okunabilir kılmak ve binlerce nesneyi kaybetmeden taşımak. O yüzden:
    kesinlik, sakinlik, gece yarısı bir sunucu konsolunda okunabilirlik.

    Vurgu rengi PETROL (koyu teal). Sebebi var: danışman bütün gün BI Launch
    Pad ve CMC'ye bakıyor, ikisi de mavi-gri. Aynı maviyi kullanan bir araç
    onların içinde KAYBOLUR. Petrol aynı sıcaklık ailesinde kalır (ciddi
    durur) ama kendi kimliğini korur.

    Ölçü (measure) nesnelerinin sıcak rengi KORUNUYOR — kullanıcının açık
    isteği, ve içerik anlamı taşıyor: ölçü = sayı = sıcak, boyut = serin.

ÖLÇEKLENME
    `scale` 0.85 ile 1.60 arasında. Bütün piksel değerleri ve punto boyları
    bu çarpanla üretilir, yani arayüzün TAMAMI büyüyüp küçülür — yalnız yazı
    değil. Qt'nin kendi DPI farkındalığı bunun ÜSTÜNE biner; ikisi çakışmaz
    çünkü Qt mantıksal piksel verir, biz mantıksal pikseli ölçekleriz.
"""

from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------- ölçek
SCALE_MIN, SCALE_MAX = 0.85, 1.60
SCALE_STEPS = (0.85, 1.00, 1.15, 1.30, 1.45, 1.60)

_scale = 1.0


def scale() -> float:
    return _scale


def set_scale(value: float) -> float:
    """Ölçeği sınırlar içine kırpıp saklar; uygulanan değeri döndürür."""
    global _scale
    _scale = max(SCALE_MIN, min(SCALE_MAX, round(float(value), 2)))
    return _scale


def px(n: float) -> int:
    """Mantıksal pikseli ölçekle. En az 1 px — hairline kaybolmasın."""
    v = n * _scale
    return max(1, int(round(v))) if n else 0


def pxf(value: float) -> float:
    """Ölçeklenmiş KESİRLİ piksel — `px()` tam sayıya yuvarlar ve kırpar.

    Sahne geometrisi (diyagram düğümleri, IDT koordinatları) kesirli ölçü
    ister: 1 piksellik yuvarlama hatası 40 tablolu bir şemada gözle görülür
    kaymaya dönüşüyor.
    """
    return float(value) * _scale



def pt(n: float) -> int:
    """Punto boyunu ölçekle."""
    return max(6, int(round(n * _scale)))


# ------------------------------------------------------------------ aralıklar
# 4 tabanlı ölçek. Adlar boyutu değil NİYETİ anlatır, böylece yeniden
# ayarlamak tek yerden olur.
class SP:
    hair = 1      # ayırıcı çizgi
    tight = 2     # ikonla metin arası
    xs = 4        # rozet içi
    sm = 8        # kontrol içi dikey
    md = 12       # alan satırları arası
    lg = 16       # kart içi dolgu
    xl = 24       # bölüm arası
    xxl = 36      # sayfa üst boşluğu


# ---------------------------------------------------------------------- köşe
# Köşe yarıçapı HİYERARŞİ taşır: büyük yüzey = büyük yarıçap. Her şeye aynı
# yarıçapı vermek (yaygın hata) her şeyi aynı önemde gösterir.
class R:
    none = 0
    ctl = 4       # düğme, giriş kutusu, onay kutusu
    card = 8      # kart, panel
    sheet = 12    # diyalog, açılır pencere
    pill = 999    # rozet, sayaç


# ------------------------------------------------------------------ yükseklik
# Üç basamak, ikisinden fazlası yok: zemin → panel → kontrol. Her kartın
# altına aynı yumuşak gölgeyi koymak (yaygın hata) derinliği yok eder.
class ROW:
    compact = 24
    cozy = 30
    comfy = 38


# --------------------------------------------------------------------- renkler
@dataclass(frozen=True)
class Palette:
    name: str
    dark: bool

    canvas: str          # uygulama zemini
    surface: str         # kart / panel / tablo gövdesi
    surface_alt: str     # tablo başlığı, iç gömme alan
    surface_hi: str      # üzerine gelince
    rail: str            # sol gezinme zemini
    line: str            # hairline
    line_strong: str     # giriş kutusu kenarı

    ink: str             # ana metin
    ink_2: str           # ikincil metin
    ink_3: str           # soluk / etiket
    ink_on_accent: str

    accent: str          # birincil eylem, seçim, odak
    accent_hover: str
    accent_press: str
    accent_tint: str     # seçili satır, hafif zemin
    accent_line: str     # vurgulu kenar

    ok: str
    warn: str
    danger: str
    danger_tint: str
    info: str

    measure_bg: str      # ölçü satırı — kullanıcı isteğiyle korunan sıcak renk
    measure_fg: str
    measure_line: str

    shadow: str


LIGHT = Palette(
    name="light", dark=False,
    canvas="#EDF1F4",
    surface="#FFFFFF",
    surface_alt="#F5F8FA",
    surface_hi="#EEF4F5",
    rail="#E4EAEF",
    line="#DCE3E9",
    line_strong="#BFCAD4",
    ink="#111A21",
    ink_2="#44535F",
    ink_3="#75838F",
    ink_on_accent="#FFFFFF",
    accent="#0B6E70",
    accent_hover="#0D8183",
    accent_press="#085457",
    accent_tint="#E2F1F1",
    accent_line="#9FCBCC",
    ok="#1C6B43",
    warn="#8A5A00",
    danger="#A32820",
    danger_tint="#FBEAE8",
    info="#1F5C96",
    measure_bg="#FDF3E9",
    measure_fg="#8A4B13",
    measure_line="#D3A06A",
    shadow="rgba(16, 32, 40, 0.10)",
)

DARK = Palette(
    name="dark", dark=True,
    canvas="#0C1317",
    surface="#141E23",
    surface_alt="#1A262C",
    surface_hi="#203037",
    rail="#101A1F",
    line="#243640",
    line_strong="#354A55",
    ink="#E4EDF1",
    ink_2="#A9BCC5",
    ink_3="#7A8E99",
    ink_on_accent="#04191A",
    accent="#38B2B0",
    accent_hover="#4CC6C3",
    accent_press="#2A9492",
    accent_tint="#15312F",
    accent_line="#2C6866",
    ok="#4FB37C",
    warn="#D3A14A",
    danger="#E5736A",
    danger_tint="#331B19",
    info="#6BA9E0",
    measure_bg="#2C1F12",
    measure_fg="#E3B075",
    measure_line="#6A4A24",
    shadow="rgba(0, 0, 0, 0.45)",
)

_palette = LIGHT


def palette() -> Palette:
    return _palette


def set_theme(name: str) -> Palette:
    global _palette
    _palette = DARK if str(name).lower().startswith("d") else LIGHT
    return _palette


def is_dark() -> bool:
    return _palette.dark


# -------------------------------------------------------------------- yazı tipi
# Windows 11'in kendi optik boy ailesi. Display/Text/Small gerçekten FARKLI
# çizimlerdir — Display daha sıkı ve rafine, Small daha açık ve okunaklı.
# Çoğu uygulama bu ekseni hiç kullanmaz; kullanmak görünür bir incelik katar.
FAM_DISPLAY = ('"Segoe UI Variable Display Semib", "Segoe UI Variable Display",'
               ' "Segoe UI Semibold", "Segoe UI", sans-serif')
FAM_TEXT = ('"Segoe UI Variable Text", "Segoe UI", sans-serif')
FAM_SMALL = ('"Segoe UI Variable Small", "Segoe UI", sans-serif')
# Tanımlayıcılar (SI_ID, CUID, yol, lcm_cli kaydı) gerçekten makine jetonu;
# burada eşaralık bir SÜSLEME değil, BİLGİ.
FAM_MONO = '"Cascadia Mono", "Consolas", monospace'


@dataclass(frozen=True)
class TypeRole:
    family: str
    size: float          # punto
    weight: int
    spacing: float = 0.0   # harf aralığı (px, ölçeklenmez — optik düzeltme)
    line: float = 1.35


TYPE: dict[str, TypeRole] = {
    # ad               aile         punto  ağırlık  aralık  satır
    "display":  TypeRole(FAM_DISPLAY, 21, 600, -0.3, 1.20),
    "title":    TypeRole(FAM_DISPLAY, 15, 600, -0.2, 1.25),
    "subtitle": TypeRole(FAM_DISPLAY, 12, 600,  0.0, 1.30),
    "body":     TypeRole(FAM_TEXT,    10, 400,  0.0, 1.45),
    "body_em":  TypeRole(FAM_TEXT,    10, 600,  0.0, 1.45),
    "small":    TypeRole(FAM_SMALL,    9, 400,  0.0, 1.40),
    "label":    TypeRole(FAM_SMALL,    9, 600,  0.1, 1.30),
    "mono":     TypeRole(FAM_MONO,     9, 400,  0.0, 1.50),
    "mono_em":  TypeRole(FAM_MONO,     9, 600,  0.0, 1.50),
    "metric":   TypeRole(FAM_DISPLAY, 18, 600, -0.4, 1.10),
}


def font_css(role: str) -> str:
    """QSS parçası — bir rolün yazı tipi bildirimi."""
    r = TYPE[role]
    out = [f"font-family: {r.family};", f"font-size: {pt(r.size)}pt;",
           f"font-weight: {r.weight};"]
    if r.spacing:
        out.append(f"letter-spacing: {r.spacing}px;")
    return " ".join(out)


# ------------------------------------------------------------------ yoğunluk
_density = "cozy"


def density() -> str:
    return _density


def set_density(name: str) -> str:
    global _density
    _density = name if name in ("compact", "cozy", "comfy") else "cozy"
    return _density


def row_height() -> int:
    return px(getattr(ROW, _density))
