"""QSS üretimi — belirteçlerden tam bir stil sayfası kurar.

Burada ham renk/piksel YOK; her şey `tokens`'tan gelir. Tema ya da ölçek
değişince `apply(app)` yeniden çağrılır, arayüzün tamamı anında döner.

NEDEN KENDİ STİLİMİZ:
    Qt'nin Windows yerel stili tablolarda ve kaydırma çubuklarında hâlâ
    1990'ların kabartmalı görünümünü verir. Asıl fark kaydırma çubuğunda:
    ince, oksuz, yuvarlatılmış bir çubuk tek başına "eski program" hissinin
    büyük kısmını siler. Bu yüzden Fusion tabanına kendi QSS'imizi koyuyoruz.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

from . import tokens as T


def qcolor(css: str) -> QColor:
    """'#rrggbb' ya da 'rgba(r, g, b, a)' → QColor."""
    s = css.strip()
    if s.startswith("rgba"):
        parts = [p.strip() for p in s[s.index("(") + 1:s.rindex(")")].split(",")]
        r, g, b = (int(float(p)) for p in parts[:3])
        a = int(round(float(parts[3]) * 255)) if len(parts) > 3 else 255
        return QColor(r, g, b, a)
    return QColor(s)


def _first_family(css_list: str) -> str:
    """QSS aile listesinden sistemde KURULU ilk aileyi seçer."""
    have = set(QFontDatabase.families())
    for raw in css_list.split(","):
        name = raw.strip().strip('"').strip("'")
        if name in have:
            return name
    return "Segoe UI"


def ui_font(role: str = "body") -> QFont:
    """Bir rolün QFont karşılığı — QSS dışında (ör. çizim) gerekir."""
    r = T.TYPE[role]
    f = QFont(_first_family(r.family))
    f.setPointSize(T.pt(r.size))
    f.setWeight(QFont.Weight(r.weight))
    if r.spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, r.spacing)
    return f


def mono_font(em: bool = False) -> QFont:
    return ui_font("mono_em" if em else "mono")


# --------------------------------------------------------------------- palet
def _apply_qpalette(app) -> None:
    """QSS'in erişemediği yerler (yerel diyaloglar, seçim rengi) için palet."""
    p = T.palette()
    pal = QPalette()
    pal.setColor(QPalette.Window, qcolor(p.canvas))
    pal.setColor(QPalette.WindowText, qcolor(p.ink))
    pal.setColor(QPalette.Base, qcolor(p.surface))
    pal.setColor(QPalette.AlternateBase, qcolor(p.surface_alt))
    pal.setColor(QPalette.Text, qcolor(p.ink))
    pal.setColor(QPalette.PlaceholderText, qcolor(p.ink_3))
    pal.setColor(QPalette.Button, qcolor(p.surface))
    pal.setColor(QPalette.ButtonText, qcolor(p.ink))
    pal.setColor(QPalette.Highlight, qcolor(p.accent))
    pal.setColor(QPalette.HighlightedText, qcolor(p.ink_on_accent))
    pal.setColor(QPalette.ToolTipBase, qcolor(p.surface))
    pal.setColor(QPalette.ToolTipText, qcolor(p.ink))
    pal.setColor(QPalette.Link, qcolor(p.accent))
    pal.setColor(QPalette.BrightText, qcolor(p.danger))
    for grp in (QPalette.Disabled,):
        pal.setColor(grp, QPalette.WindowText, qcolor(p.ink_3))
        pal.setColor(grp, QPalette.Text, qcolor(p.ink_3))
        pal.setColor(grp, QPalette.ButtonText, qcolor(p.ink_3))
    app.setPalette(pal)


# ----------------------------------------------------------------------- QSS
def stylesheet() -> str:
    p = T.palette()
    S, R = T.SP, T.R
    f = T.font_css
    sx = T.px

    # Sık kullanılan ölçüler — her birini bir kez hesapla.
    ctl_h = sx(30)            # düğme / giriş kutusu yüksekliği
    ctl_pad = sx(S.md)
    rad = sx(R.ctl)
    rad_card = sx(R.card)
    hair = max(1, sx(1))
    row_h = T.row_height()
    bar_w = sx(10)            # kaydırma çubuğu kalınlığı
    bar_min = sx(28)          # tutamağın en kısa boyu

    return f"""
/* ====================================================== taban ============ */
* {{
    outline: 0;
}}
QWidget {{
    background: transparent;
    color: {p.ink};
    {f('body')}
}}
QMainWindow, QDialog {{
    background: {p.canvas};
}}
QWidget:disabled {{
    color: {p.ink_3};
}}
QToolTip {{
    background: {p.surface};
    color: {p.ink};
    border: {hair}px solid {p.line_strong};
    border-radius: {rad}px;
    padding: {sx(S.sm)}px {sx(S.md)}px;
    {f('small')}
}}

/* ================================================= yüzey sınıfları ======= */
/* Üç basamak: zemin → panel → kontrol. İkisinden fazla derinlik yok. */
QFrame#Canvas      {{ background: {p.canvas}; }}
QFrame#Surface     {{ background: {p.surface};
                      border: {hair}px solid {p.line};
                      border-radius: {rad_card}px; }}
QFrame#SurfaceFlat {{ background: {p.surface};
                      border: {hair}px solid {p.line}; }}
QFrame#Inset       {{ background: {p.surface_alt};
                      border: {hair}px solid {p.line};
                      border-radius: {rad}px; }}
QFrame#Rail        {{ background: {p.rail}; border: 0; }}
QFrame#Hair        {{ background: {p.line}; border: 0; max-height: {hair}px;
                      min-height: {hair}px; }}
QFrame#HairV       {{ background: {p.line}; border: 0; max-width: {hair}px;
                      min-width: {hair}px; }}

/* ================================================== metin rolleri ======== */
QLabel#Display  {{ {f('display')}  color: {p.ink}; }}
QLabel#Title    {{ {f('title')}    color: {p.ink}; }}
QLabel#Subtitle {{ {f('subtitle')} color: {p.ink}; }}
QLabel#Muted    {{ {f('body')}     color: {p.ink_2}; }}
QLabel#Faint    {{ {f('small')}    color: {p.ink_3}; }}
QLabel#Label    {{ {f('label')}    color: {p.ink_3}; }}
QLabel#Metric   {{ {f('metric')}   color: {p.ink}; }}
QLabel#Mono     {{ {f('mono')}     color: {p.ink_2}; }}
QLabel#Danger   {{ {f('body')}     color: {p.danger}; }}
QLabel#Ok       {{ {f('body')}     color: {p.ok}; }}
QLabel#Warn     {{ {f('body')}     color: {p.warn}; }}
QLabel:disabled {{ color: {p.ink_3}; }}

/* ====================================================== düğmeler ========= */
QPushButton {{
    background: {p.surface};
    color: {p.ink};
    border: {hair}px solid {p.line_strong};
    border-radius: {rad}px;
    padding: 0 {ctl_pad}px;
    min-height: {ctl_h}px;
    {f('body')}
}}
QPushButton:hover   {{ background: {p.surface_hi}; border-color: {p.accent_line}; }}
QPushButton:pressed {{ background: {p.accent_tint}; }}
QPushButton:focus   {{ border: {sx(2)}px solid {p.accent}; }}
QPushButton:disabled {{
    background: {p.surface_alt}; color: {p.ink_3}; border-color: {p.line};
}}
QPushButton:default {{ border-color: {p.accent_line}; }}

QPushButton[kind="primary"] {{
    background: {p.accent}; color: {p.ink_on_accent};
    border: {hair}px solid {p.accent};
    {f('body_em')}
}}
QPushButton[kind="primary"]:hover   {{ background: {p.accent_hover};
                                       border-color: {p.accent_hover}; }}
QPushButton[kind="primary"]:pressed {{ background: {p.accent_press};
                                       border-color: {p.accent_press}; }}
QPushButton[kind="primary"]:focus   {{ border: {sx(2)}px solid {p.ink}; }}
QPushButton[kind="primary"]:disabled {{
    background: {p.surface_alt}; color: {p.ink_3}; border-color: {p.line};
}}

QPushButton[kind="danger"] {{
    background: {p.surface}; color: {p.danger};
    border: {hair}px solid {p.danger};
}}
QPushButton[kind="danger"]:hover   {{ background: {p.danger_tint}; }}
QPushButton[kind="danger"]:pressed {{ background: {p.danger};
                                      color: {p.surface}; }}
/* Sönük "Durdur" düğmesi kırmızı çerçevesiyle tıklanabilir görünüyordu. */
QPushButton[kind="danger"]:disabled {{
    background: {p.surface_alt}; color: {p.ink_3}; border-color: {p.line};
}}

QPushButton[kind="ghost"] {{
    background: transparent; border-color: transparent; color: {p.ink_2};
}}
QPushButton[kind="ghost"]:hover   {{ background: {p.surface_hi};
                                     color: {p.ink}; }}
QPushButton[kind="ghost"]:disabled, QPushButton[kind="icon"]:disabled {{
    background: transparent; border-color: transparent; color: {p.ink_3};
}}
QPushButton[kind="ghost"]:pressed {{ background: {p.accent_tint}; }}

/* İkon düğmesi — kare, yalnız simge taşır */
QPushButton[kind="icon"] {{
    background: transparent; border-color: transparent;
    min-width: {ctl_h}px; max-width: {ctl_h}px; padding: 0;
}}
QPushButton[kind="icon"]:hover   {{ background: {p.surface_hi};
                                    border-color: {p.line}; }}
QPushButton[kind="icon"]:checked {{ background: {p.accent_tint};
                                    border-color: {p.accent_line}; }}

/* ================================================ giriş denetimleri ===== */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox,
QDateTimeEdit {{
    background: {p.surface};
    color: {p.ink};
    border: {hair}px solid {p.line_strong};
    border-radius: {rad}px;
    padding: 0 {sx(S.sm)}px;
    min-height: {ctl_h}px;
    selection-background-color: {p.accent};
    selection-color: {p.ink_on_accent};
}}
QPlainTextEdit, QTextEdit {{ padding: {sx(S.sm)}px; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QDateTimeEdit:focus {{
    border: {sx(2)}px solid {p.accent};
    padding: 0 {sx(S.sm) - 1}px;
}}
QPlainTextEdit:focus, QTextEdit:focus {{ padding: {sx(S.sm) - 1}px; }}
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled,
QSpinBox:disabled, QDateTimeEdit:disabled {{
    background: {p.surface_alt}; color: {p.ink_3}; border-color: {p.line};
}}
QLineEdit:read-only {{ background: {p.surface_alt}; color: {p.ink_2}; }}
QLineEdit#Mono, QPlainTextEdit#Mono {{ {f('mono')} }}

QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    background: transparent;
    border: 0;
    border-left: {hair}px solid {p.line};
    width: {sx(18)}px;
    margin: {sx(3)}px {sx(2)}px;
}}
QSpinBox::up-button   {{ subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url(wi:caret-up); width: {sx(9)}px; height: {sx(9)}px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url(wi:caret-down); width: {sx(9)}px; height: {sx(9)}px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background: {p.surface_hi};
}}

/* Takvimli tarih alanı: açılır liste gibi tek ok. */
QDateTimeEdit::drop-down {{
    border: 0; width: {sx(22)}px; subcontrol-position: center right;
}}
QDateTimeEdit::down-arrow {{
    image: url(wi:caret-down); width: {sx(10)}px; height: {sx(10)}px;
}}

/* -------------------------------------------------------- açılır liste -- */
QComboBox {{
    background: {p.surface};
    color: {p.ink};
    border: {hair}px solid {p.line_strong};
    border-radius: {rad}px;
    padding: 0 {sx(S.sm)}px;
    min-height: {ctl_h}px;
}}
QComboBox:hover  {{ border-color: {p.accent_line}; }}
QComboBox:focus  {{ border: {sx(2)}px solid {p.accent};
                    padding: 0 {sx(S.sm) - 1}px; }}
QComboBox:disabled {{ background: {p.surface_alt}; color: {p.ink_3};
                      border-color: {p.line}; }}
QComboBox::drop-down {{
    border: 0; width: {sx(22)}px; subcontrol-position: center right;
}}
QComboBox::down-arrow {{
    image: url(wi:caret-down); width: {sx(10)}px; height: {sx(10)}px;
}}
QComboBox QAbstractItemView {{
    background: {p.surface};
    color: {p.ink};
    border: {hair}px solid {p.line_strong};
    border-radius: {rad}px;
    padding: {sx(S.xs)}px;
    selection-background-color: {p.accent_tint};
    selection-color: {p.ink};
    outline: 0;
}}
QComboBox QAbstractItemView::item {{
    min-height: {row_h}px; padding: 0 {sx(S.sm)}px;
    border-radius: {sx(3)}px;
}}

/* ------------------------------------------------- onay / seçim kutusu -- */
QCheckBox, QRadioButton {{
    spacing: {sx(S.sm)}px;
    color: {p.ink};
    padding: {sx(3)}px 0;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: {sx(16)}px; height: {sx(16)}px;
    border: {max(1, sx(1.5))}px solid {p.line_strong};
    background: {p.surface};
}}
QCheckBox::indicator {{ border-radius: {sx(3)}px; }}
QRadioButton::indicator {{ border-radius: {sx(8)}px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {p.accent};
}}
QCheckBox::indicator:checked {{
    background: {p.accent}; border-color: {p.accent};
    image: url(wi:check);
}}
QCheckBox::indicator:indeterminate {{
    background: {p.accent}; border-color: {p.accent};
    image: url(wi:dash);
}}
QRadioButton::indicator:checked {{
    background: {p.accent}; border-color: {p.accent};
    image: url(wi:dot);
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background: {p.surface_alt}; border-color: {p.line};
}}
QCheckBox:disabled, QRadioButton:disabled {{ color: {p.ink_3}; }}

/* ================================================ kaydırma çubuğu ======== */
/* İnce, oksuz, yalnız gerektiğinde göze çarpan. Tek başına "eski program"
   hissinin büyük kısmını siler. */
QScrollBar:vertical {{
    background: transparent; width: {bar_w + sx(4)}px; margin: 0;
}}
QScrollBar:horizontal {{
    background: transparent; height: {bar_w + sx(4)}px; margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {p.line_strong};
    min-height: {bar_min}px;
    border-radius: {bar_w // 2}px;
    margin: {sx(2)}px;
}}
QScrollBar::handle:horizontal {{
    background: {p.line_strong};
    min-width: {bar_min}px;
    border-radius: {bar_w // 2}px;
    margin: {sx(2)}px;
}}
QScrollBar::handle:hover {{ background: {p.ink_3}; }}
QScrollBar::handle:pressed {{ background: {p.accent}; }}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0; height: 0; border: 0; background: transparent;
}}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ border: 0; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

/* ====================================================== tablolar ========= */
QTableView, QTreeView, QListView {{
    background: {p.surface};
    alternate-background-color: {p.surface_alt};
    color: {p.ink};
    border: {hair}px solid {p.line};
    border-radius: {rad_card}px;
    gridline-color: {p.line};
    selection-background-color: {p.accent_tint};
    selection-color: {p.ink};
    outline: 0;
}}
QTableView {{ gridline-color: transparent; }}
QTableView::item, QTreeView::item, QListView::item {{
    padding: 0 {sx(S.sm)}px;
    border: 0;
    min-height: {row_h}px;
}}
QTableView::item:selected, QTreeView::item:selected,
QListView::item:selected {{
    background: {p.accent_tint}; color: {p.ink};
}}
QTableView::item:hover, QTreeView::item:hover {{
    background: {p.surface_hi};
}}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:has-children:closed {{ image: url(wi:caret-right); }}
QTreeView::branch:has-children:open   {{ image: url(wi:caret-down); }}

QHeaderView {{ background: transparent; border: 0; }}
QHeaderView::section {{
    background: {p.surface_alt};
    color: {p.ink_2};
    border: 0;
    border-bottom: {hair}px solid {p.line_strong};
    border-right: {hair}px solid {p.line};
    padding: {sx(S.sm)}px {sx(S.sm)}px;
    {f('label')}
}}
QHeaderView::section:last {{ border-right: 0; }}
QHeaderView::section:hover {{ background: {p.surface_hi}; color: {p.ink}; }}
QHeaderView::section:vertical {{
    border-bottom: {hair}px solid {p.line};
    border-right: {hair}px solid {p.line_strong};
}}
QHeaderView::up-arrow   {{ image: url(wi:caret-up);
                           width: {sx(9)}px; height: {sx(9)}px; }}
QHeaderView::down-arrow {{ image: url(wi:caret-down);
                           width: {sx(9)}px; height: {sx(9)}px; }}
QTableCornerButton::section {{
    background: {p.surface_alt};
    border: 0; border-bottom: {hair}px solid {p.line_strong};
}}

/* ======================================================== sekmeler ======= */
QTabWidget::pane {{
    border: {hair}px solid {p.line};
    border-radius: {rad_card}px;
    background: {p.surface};
    top: -{hair}px;
}}
QTabWidget::tab-bar {{ left: 0; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent;
    color: {p.ink_2};
    border: 0;
    border-bottom: {sx(2)}px solid transparent;
    padding: {sx(S.sm)}px {sx(S.md)}px;
    margin-right: {sx(2)}px;
    {f('body')}
}}
QTabBar::tab:hover    {{ color: {p.ink}; background: {p.surface_hi};
                         border-top-left-radius: {rad}px;
                         border-top-right-radius: {rad}px; }}
QTabBar::tab:selected {{ color: {p.accent};
                         border-bottom-color: {p.accent};
                         {f('body_em')} }}
QTabBar::tab:disabled {{ color: {p.ink_3}; }}

/* ======================================================== ayraç ========== */
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: {sx(9)}px; }}
QSplitter::handle:vertical   {{ height: {sx(9)}px; }}
QSplitter::handle:hover   {{ background: {p.accent_tint}; }}
QSplitter::handle:pressed {{ background: {p.accent_line}; }}

/* ====================================================== ilerleme ========= */
QProgressBar {{
    background: {p.surface_alt};
    border: {hair}px solid {p.line};
    border-radius: {sx(5)}px;
    height: {sx(10)}px;
    text-align: center;
    color: {p.ink_2};
}}
QProgressBar::chunk {{
    background: {p.accent};
    border-radius: {sx(4)}px;
    margin: {hair}px;
}}

/* ======================================================= menüler ========= */
QMenuBar {{
    background: {p.rail};
    color: {p.ink};
    border-bottom: {hair}px solid {p.line};
    padding: {sx(2)}px {sx(S.sm)}px;
}}
QMenuBar::item {{
    background: transparent;
    padding: {sx(5)}px {sx(S.md)}px;
    border-radius: {rad}px;
}}
QMenuBar::item:selected {{ background: {p.accent_tint}; color: {p.ink}; }}
QMenuBar::item:pressed  {{ background: {p.accent_line}; }}
QMenu {{
    background: {p.surface};
    color: {p.ink};
    border: {hair}px solid {p.line_strong};
    border-radius: {rad_card}px;
    padding: {sx(S.xs)}px;
}}
QMenu::item {{
    padding: {sx(7)}px {sx(S.xl)}px {sx(7)}px {sx(S.lg)}px;
    border-radius: {rad}px;
    min-width: {sx(150)}px;
}}
QMenu::item:selected {{ background: {p.accent_tint}; color: {p.ink}; }}
QMenu::item:disabled {{ color: {p.ink_3}; }}
QMenu::separator {{
    height: {hair}px; background: {p.line};
    margin: {sx(S.xs)}px {sx(S.sm)}px;
}}
QMenu::indicator {{
    width: {sx(14)}px; height: {sx(14)}px; left: {sx(5)}px;
}}
QMenu::indicator:checked {{ image: url(wi:check); }}
QMenu::right-arrow {{
    image: url(wi:caret-right); width: {sx(9)}px; height: {sx(9)}px;
    subcontrol-position: center right; right: {sx(S.sm)}px;
}}

/* ===================================================== grup kutusu ======= */
QGroupBox {{
    background: {p.surface};
    border: {hair}px solid {p.line};
    border-radius: {rad_card}px;
    margin-top: {sx(S.md)}px;
    padding: {sx(S.lg)}px;
    {f('body')}
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: {sx(S.md)}px;
    padding: 0 {sx(S.xs)}px;
    color: {p.ink_3};
    {f('label')}
}}

/* ====================================================== durum çubuğu ===== */
QStatusBar {{
    background: {p.rail};
    color: {p.ink_2};
    border-top: {hair}px solid {p.line};
    {f('small')}
}}
QStatusBar::item {{ border: 0; }}
"""


# ---------------------------------------------------------------- uygulama
def apply(app, theme: str | None = None, scale: float | None = None,
          density: str | None = None) -> None:
    """Temayı/ölçeği ayarlar ve stil sayfasını uygular."""
    if theme is not None:
        T.set_theme(theme)
    if scale is not None:
        T.set_scale(scale)
    if density is not None:
        T.set_density(density)

    from . import icons
    icons.install_resources()          # url(wi:…) adresleri bu sayede çözülür

    app.setStyle("Fusion")             # tutarlı taban; QSS üstüne biner
    _apply_qpalette(app)
    app.setFont(ui_font("body"))
    app.setStyleSheet(icons.resolve_qss(stylesheet()))
