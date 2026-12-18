"""«İçerik ve yetkiler» kutusu — her lcm_cli bayrağı için AYRI bir denetim.

Neden ayrı bir dosya: aynı kutu üç yerde lazım (göç paketleri, doğrudan göç,
geri yükleme) ve ileride dördüncüsü de gelebilir. Tek yerde dursun ki biri
eklendiğinde ötekiler geride kalmasın.

17.12.2026 talebi: "benzer her özellik için ayrıca bir buton ile dahil et /
dahil etme seçeneğim olmalı". Eskiden bu bayraklar tek parça bir demetti;
gereksizi istemeyince gerekli de eleniyordu.

`selectUser` / `selectGroup` dört değerli olduğu için onlar onay kutusu
değil **açılır liste**: ``all | none | excludeTP | onlyTP``. ``TP`` =
üçüncü taraf, yani AD / LDAP / SAP'tan gelen kimlikler. Değerler sunucuya
``lcm_cli.bat -help`` ile soruldu.
"""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QWidget

from . import tokens as T
from . import widgets as W
from ..parser.lcm_options import PRINCIPAL_MODES, ContentOptions
from ..ui.i18n import t

# Açılır listedeki sıra = PRINCIPAL_MODES sırası.
_MODE_KEYS = ("opt.mode_all", "opt.mode_none", "opt.mode_excludetp",
              "opt.mode_onlytp")

# (alan adı, etiket anahtarı, ipucu anahtarı, yalnız dışa aktarmada mı?)
_CHECKS = (
    ("dependencies", "opt.deps", "opt.deps_hint", True),
    ("security", "opt.security", "opt.security_hint", False),
    ("app_security", "opt.app_security", "opt.app_security_hint", False),
    ("top_security", "opt.top_security", "opt.top_security_hint", False),
    ("comments", "opt.comments", "", False),
    ("federation", "opt.federation", "", False),
    ("group_bi_prefs", "opt.group_bi", "opt.group_bi_hint", False),
)


class ContentOptionsBox(W.Card):
    """Seçenek kutusu. `mode="export"` hepsini, `"import"` yalnız içe
    aktarmada anlamı olanları gösterir.

    `exportDependencies`, `selectUser` ve `selectGroup` **dışa aktarma**
    anahtarlarıdır: pakete neyin KONDUĞUNU belirler. Geri yüklemede paketin
    içinde ne varsa odur, bu yüzden içe aktarma kipinde gösterilmezler —
    gösterilseydi hiçbir şey yapmayan üç denetim olurdu.
    """

    def __init__(self, mode: str = "export", parent: QWidget | None = None):
        super().__init__(t("opt.title"), flat=True, pad=T.SP.sm, parent=parent)
        self._mode = mode
        self.checks: dict[str, QCheckBox] = {}
        self.combos: dict[str, QComboBox] = {}
        varsayilan = ContentOptions()

        self.add(W.label(t("opt.hint"), "faint", wrap=True))

        for alan, etiket, ipucu, yalniz_disa in _CHECKS:
            if yalniz_disa and mode != "export":
                continue
            cb = QCheckBox(t(etiket))
            cb.setChecked(bool(getattr(varsayilan, alan)))
            self.checks[alan] = cb
            self.add(cb)
            if ipucu:
                self.add(W.label(t(ipucu), "faint", wrap=True))

        if mode == "export":
            grid = W.FormGrid(T.px(150))
            for alan, etiket in (("users", "opt.users"),
                                 ("groups", "opt.groups")):
                combo = QComboBox()
                for anahtar in _MODE_KEYS:
                    combo.addItem(t(anahtar))
                combo.setCurrentIndex(
                    PRINCIPAL_MODES.index(getattr(varsayilan, alan)))
                self.combos[alan] = combo
                grid.add(t(etiket), combo)
            grid.add_full(W.label(t("opt.principal_hint"), "faint", wrap=True))
            self.add(grid)
        else:
            self.add(W.label(t("opt.import_hint"), "faint", wrap=True))

    # ------------------------------------------------------------- değerler
    def values(self) -> ContentOptions:
        """Kutudaki seçimleri `ContentOptions`a çevirir.

        Gösterilmeyen alanlar varsayılanda kalır — içe aktarma kipinde
        `users`/`groups` zaten anlamsız.
        """
        o = ContentOptions()
        for alan, cb in self.checks.items():
            setattr(o, alan, cb.isChecked())
        for alan, combo in self.combos.items():
            setattr(o, alan, PRINCIPAL_MODES[max(0, combo.currentIndex())])
        return o

    def set_values(self, o: ContentOptions) -> None:
        for alan, cb in self.checks.items():
            cb.setChecked(bool(getattr(o, alan)))
        for alan, combo in self.combos.items():
            deger = getattr(o, alan)
            if deger in PRINCIPAL_MODES:
                combo.setCurrentIndex(PRINCIPAL_MODES.index(deger))

    def mirror(self, other: "ContentOptionsBox") -> None:
        """İki kutuyu birbirine bağlar: kullanıcı yöntem değiştirince
        girdiği değerler kaybolmasın (göç ve doğrudan göç aynı planlayıcıyı
        kullanıyor, ayrı widget kümeleri var)."""
        for alan, cb in self.checks.items():
            obur = other.checks.get(alan)
            if obur is not None:
                cb.toggled.connect(obur.setChecked)
                obur.toggled.connect(cb.setChecked)
        for alan, combo in self.combos.items():
            obur = other.combos.get(alan)
            if obur is not None:
                combo.currentIndexChanged.connect(obur.setCurrentIndex)
                obur.currentIndexChanged.connect(combo.setCurrentIndex)
