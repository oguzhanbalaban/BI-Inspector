"""CMS sihirbazı — bağlan, klasör seç, indir ya da taşı.

DÖRT YÖNTEM
    direct  Hızlı kopya: raporları doğrudan okur. Zamanlama/yetki taşımaz.
    lcm     Tek LCMBIAR: Promotion Management ile tek paket.
    goc     Göç paketleri: klasör başına bir LCMBIAR, parça parça.
    gocd    Doğrudan göç: kaynaktan hedef CMS'e, YEREL DOSYA ÜRETMEDEN.

    Dördüncüsü v1.12.0'da vardı ama "Göç paketleri"nin altında bir onay
    kutusuydu; sayfanın adı "CMS'ten İndir", düğmenin adı "İndir"di. Her
    tabela "indirme" derken kimse orada "indirme yapma" seçeneği aramaz.
    Artık kendi başına bir yöntem.

DÜZEN
    Adım 3 bir AYRAÇLA ikiye bölünür: üstte ayarlar (kendi içinde kaydırılır),
    altta iş kaydı. Oran kullanıcının elinde ve iş kaydı büyük payla açılır —
    eski sürümdeki "log en altta çük kadar bir yerde" şikâyetinin sebebi
    Tk'nin ağırlık davranışıydı; burada ayraç o tuzağı tamamen ortadan
    kaldırıyor. İlerleme ve düğmeler ayracın DIŞINDA, hep görünür.
"""

from __future__ import annotations

import os
import time
from dataclasses import replace
from typing import Callable

from PySide6.QtCore import QDateTime, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDateTimeEdit, QFileDialog, QLineEdit,
    QMessageBox, QProgressBar, QSizePolicy, QSpinBox, QStackedWidget,
    QTreeWidgetItem, QWidget,
)

from .. import tokens as T
from .. import widgets as W
from ..content_opts import ContentOptionsBox
from ..logpane import LogPane
from ..trees import CheckTree
from ...ui.i18n import t
from .plan_dialog import PlanDialog


# ------------------------------------------------------------------- işçiler
class FolderWorker(QThread):
    """Klasör ağacını okur."""

    logged = Signal(str)
    done = Signal(object)

    def __init__(self, creds, parent=None):
        super().__init__(parent)
        self._creds = creds

    def run(self):
        from ...parser import cms_download as cms
        host, user, pwd, auth = self._creds
        res = cms.list_folders(cms=host, user=user, password=pwd, auth=auth,
                               log=self.logged.emit)
        self.done.emit(res)


class JobWorker(QThread):
    """İndirme / göç işini yürütür.

    PLAN ONAYI: iş parçacığından pencere açılamaz. `need_plan` sinyali
    BlockingQueuedConnection ile arayüz iş parçacığına gider, orada pencere
    açılır, kullanıcı karar verene kadar bu iş parçacığı bekler. Kararı
    `plan_answer` alanından okur.
    """

    logged = Signal(str)
    progressed = Signal(int, int, str)
    done = Signal(object)
    need_plan = Signal(object, object)

    def __init__(self, mode: str, settings: dict, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.s = settings
        self.plan_answer: list | None = None
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def cancelled(self) -> bool:
        return self._cancel

    # -- yardımcılar -------------------------------------------------------
    def _log(self, m):
        self.logged.emit(str(m))

    def _prog(self, done, total, name):
        self.progressed.emit(int(done or 0), int(total or 0), str(name or ""))

    def _ask_plan(self, packages, tree):
        self.plan_answer = None
        self.need_plan.emit(packages, tree)     # bloklayan bağlantı
        return self.plan_answer

    # -- akış --------------------------------------------------------------
    def run(self):
        try:
            self.done.emit(self._run())
        except Exception as exc:                # noqa: BLE001 — kullanıcıya göster
            from ...parser import cms_migrate as mig
            r = mig.MigResult(outdir=self.s.get("outdir", ""))
            r.message = str(exc)
            self.done.emit(r)

    def _run(self):
        from ...parser import cms_download as cms
        s = self.s
        host, user, pwd, auth = s["creds"]
        folders = s.get("folders") or None

        if self.mode == "direct":
            return cms.download(
                cms=host, user=user, password=pwd, auth=auth,
                outdir=s["outdir"], folders=folders,
                batch=s["batch"], pause_ms=s["pause"],
                incremental=s["incremental"], threads=s["threads"],
                progress=self._prog, log=self._log, cancel=self.cancelled)
        if self.mode == "lcm":
            return cms.export_lcmbiar(
                cms=host, user=user, password=pwd, auth=auth,
                outdir=s["outdir"], folders=folders,
                include_dependencies=s["deps"], max_objects=s["max_objects"],
                options=s.get("options"),
                total_reports=s.get("total_reports", 0),
                progress=self._prog, log=self._log, cancel=self.cancelled)
        return self._migrate()

    def _migrate(self):
        """Göç: ağacı oku → planla → onay al → sırayla taşı."""
        from ...parser import cms_migrate as mig
        s = self.s
        host, user, pwd, auth = s["creds"]
        outdir = s["outdir"]
        plan_only = bool(s.get("plan_only"))

        # Eşik için "koşunun başlangıcı" ağaç okunmadan ÖNCE alınır: tarama
        # sürerken değişen nesne bir sonraki koşunun aralığında kalmalı.
        baslangic_ms = int(time.time() * 1000)
        hedef_cms = s["target"][0] if s.get("to_target") else ""
        self._log(t("cms.goc_reading_tree"))
        tree = mig.read_tree(host, user, pwd, auth, log=self._log,
                             cancel=self.cancelled)
        if not tree.ok:
            r = mig.MigResult(outdir=outdir)
            r.message = tree.message
            return r
        self._log("--- " + tree.message)

        # 2. adımdaki liste yalnız WebI'li klasörleri gösterir; seçilen
        # klasörün listede görünmeyen alt klasörleri de kapsama alınır.
        secili, _eklenen = mig.kapsam_genislet(
            [f.path for f in (s.get("folders") or [])],
            s.get("listed") or [], tree.folders, self._log)

        # "YALNIZ DEĞİŞENLER" kipi: plan, eşikten sonra değişenlerle kurulur.
        # Kip kapalıysa `secim` ağacın kendisidir (aktif=False).
        secim = mig.fark_uygula(tree, s.get("since_ms"), self._log)
        if not secim.ok:
            r = mig.MigResult(outdir=outdir)
            r.message = secim.message
            return r
        if secim.bos:
            mig.fark_bos_kosu(outdir, host, hedef_cms, baslangic_ms,
                              kaydet=not plan_only)
            r = mig.MigResult(outdir=outdir)
            r.ok = True
            r.message = t("cms.delta_none")
            return r

        chunk = s.get("chunk") or 10 ** 9           # 0 = bölme
        packages = mig.plan_packages(
            secim.folders, skeleton=s["skeleton"], max_per_package=chunk,
            include_schedules=s["schedules"], skip_system=not s["system"],
            orphans=secim.orphans,
            family_only=s.get("family_only", True),
            folders_only=s.get("folders_only", False),
            only_paths=secili or None,
            skeleton_ids=secim.iskelet_idleri,
            app_ids=secim.evren_idleri)
        mig.fark_plani_isle(secim, packages, self._log, s.get("options"))
        # "Yalniz klasorler ve yetkiler" kipinde nesne duzeyi yetkiler
        # kapaliysa kip adinin YARISI gerceklesmiyor. Sessiz kalma.
        # (17.12.2026 ekran goruntusu: kullanici butun kutulari kapatmisti,
        # includeSecurity dahil; klasorler gidecek, yetkiler gitmeyecekti.)
        if s.get("folders_only"):
            _o = s.get("options")
            if _o is not None and not _o.security:
                self._log("!!! " + t("cms.folders_only_nosec"))
        content = [p for p in packages if p.kind in mig.ICERIK_TURLERI]
        # Değişenler kipinde yalnız KLASÖR değişmiş olabilir (yetki, ad):
        # iskelet paketi tek başına geçerli bir iştir. Değişenlerin hepsi
        # seçilen kapsamın dışındaysa bu hata değil, bilgidir.
        durum = mig.fark_plan_durumu(packages, secim)
        if durum != "var" and not plan_only:
            r = mig.MigResult(outdir=outdir)
            r.ok = durum == "kapsam_disi"
            r.message = t({"kapsam_disi": "cms.delta_out_of_scope"}.get(
                durum, "cms.goc_nothing"))
            # Taşınacak iş yok ama koşu başarılı: kayıt ilerler (yoksa aynı
            # kapsam dışı değişiklikler her koşuda yeniden listelenir).
            mig.fark_bos_kosu(outdir, host, hedef_cms, baslangic_ms,
                              kaydet=r.ok)
            return r
        self._log(t("cms.goc_planned") % (len(packages),
                                          sum(p.expected for p in content)))
        for p in packages:
            self._log(f"   {p.filename}   {p.label}")

        approved = self._ask_plan(packages, replace(
            tree, folders=secim.folders, orphans=secim.orphans))
        if approved is None:
            r = mig.MigResult(outdir=outdir)
            r.ok = True
            r.message = t("cms.plan_cancelled")
            return r
        dropped = len(content) - len(
            [p for p in approved if p.kind in mig.ICERIK_TURLERI])
        if dropped > 0:
            self._log(t("cms.goc_dropped") % dropped)

        if not outdir:
            r = mig.MigResult(outdir="")
            r.message = t("cms.need_target")
            return r

        # Fark koşusu KENDİ klasörüne yazar: asıl göçün durum kaydı ve
        # `NN.result` dosyalarıyla karışırsa işler "daha önce taşındı" diye
        # atlanır. Kip kapalıysa klasör değişmez.
        kayit_kok = outdir
        outdir = mig.fark_kayit_klasoru(kayit_kok, secim, baslangic_ms,
                                        self._log)

        if s["to_target"]:
            # DOĞRUDAN HEDEFE: yerele LCMBIAR inmez, disk şişmez.
            res = mig.run_direct(
                (host, user, pwd, auth), s["target"], outdir, approved,
                overwrite=s["overwrite"], resume=True, options=s.get("options"),
                allow_same=bool(s.get("allow_same")),
                folder_paths={f.folder_id: f.path for f in tree.folders},
                progress=self._prog, log=self._log, cancel=self.cancelled)
        else:
            res = mig.run_export(host, user, pwd, auth, outdir, approved,
                                 resume=True, options=s.get("options"),
                                 progress=self._prog,
                                 log=self._log, cancel=self.cancelled)
        mig.fark_kapanisi(
            kayit_kok, host, hedef_cms, baslangic_ms, res, secim,
            eksiltildi=mig.plandan_cikarildi(packages, approved),
            log=self._log)
        if res.report_path:
            self._log(t("cms.goc_report") % res.report_path)
        return res


# --------------------------------------------------------------------- sayfa
class CmsPage(W.Page):
    """Üç adımlı sihirbaz."""

    analyzed = Signal(str)          # indirilen klasörü analiz et

    def __init__(self, *, on_status: Callable | None = None,
                 get_connection: Callable[[], dict] | None = None,
                 parent=None):
        super().__init__(t("cms.page_title"), parent=parent, scroll=True)
        self._on_status = on_status or (lambda *_a, **_k: None)
        self._get_conn = get_connection or (lambda: {})
        self._folders: list = []
        self._worker: QThread | None = None
        self._job: JobWorker | None = None
        self._downloaded_dir = ""

        self.rail = W.StepRail([t("cms.step1"), t("cms.step2"), t("cms.step3")])
        self.rail.picked.connect(self.show_step)
        self.add(self.rail)

        from ...parser import cms_download as cms
        ok, msg = cms.lcm_environment_status()
        self.env_ok = ok
        self.env = W.Banner(msg.replace("\n", "   ·   "),
                            "ok" if ok else "warn")
        self.add(self.env)

        self.steps = QStackedWidget(self)
        self.steps.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.add(self.steps)
        self.body.setStretchFactor(self.steps, 1)
        # Dort yontem BİRBİRİNİ DIŞLAR. Her kart kendi ebeveyninde durdugu
        # icin Qt'nin kendiliginden dislamasi calismiyordu: iki yontem ayni
        # anda secili kalabiliyordu ve method() ilk eslesen anahtari
        # donduruyordu. Tek dogruluk kaynagi artik bu grup.
        self.method_group = QButtonGroup(self)
        self.method_group.setExclusive(True)

        self._build_step1()
        self._build_step2()
        self._build_step3()
        self._build_commands()
        self.show_step(1)
        self._method_changed()

    # =================================================== adım 1: bağlan =====
    def _build_step1(self):
        inner = QWidget(self)
        lay = W.vbox(inner, gap=T.SP.lg, margins=(0, T.SP.sm, 0, T.SP.lg))

        from ...parser import cms_download as cms
        from ...parser import settings as st

        card = W.Card(t("cms.step1"), t("cms.save_conn_hint"))
        grid = W.FormGrid()
        self.host = QLineEdit(st.get("cms_host"))
        self.user = QLineEdit(st.get("cms_user"))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.auth = QComboBox()
        self.auth.addItems(list(cms.AUTH_TYPES))
        saved_auth = st.get("cms_auth")
        if saved_auth in cms.AUTH_TYPES:
            self.auth.setCurrentText(saved_auth)
        grid.add(t("cms.host"), self.host)
        grid.add(t("cms.user"), self.user)
        grid.add(t("cms.password"), self.password)
        grid.add(t("cms.auth"), self.auth)

        outrow = QWidget()
        ol = W.hbox(outrow, gap=T.SP.sm)
        self.outdir = QLineEdit(st.get("export_dir"))
        ol.addWidget(self.outdir, 1)
        ol.addWidget(W.button(t("common.browse"), "", "folder_open",
                              self._pick_outdir))
        grid.add(t("cms.target"), outrow)
        card.add(grid)
        lay.addWidget(card)

        opts = W.Card(t("menu.settings"))
        g2 = W.FormGrid()
        self.top_limit = QComboBox()
        self.top_limit.addItems(["200", "500", "1000", "5000",
                                 t("cms.unlimited")])
        self.top_limit.setCurrentText("500")
        g2.add(t("cms.top_limit"), self.top_limit)
        self.deps = QCheckBox(t("cms.deps"))
        g2.add_full(self.deps)
        g2.add_full(W.label(t("cms.deps_hint"), "faint", wrap=True))
        opts.add(g2)
        lay.addWidget(opts)

        # Promotion Manager ile indirmede de yetki/içerik seçimi yapılabilir.
        # Eskiden bu yolda yalnız "bağımlılıklar" vardı; indirilen pakete
        # yetki, grup ve yorum koymanın yolu yoktu.
        self.lcm_opts = ContentOptionsBox("export", inner)
        lay.addWidget(self.lcm_opts)
        # "Bağımlılıklar" bu adımda İKİ yerde görünüyor (üstteki ayar ve bu
        # kutu). İkisi TEK DEĞERDİR: eskiden ayrıydılar, varsayılanları
        # zıttı ve dosyaya üstteki yazılırken ekranda bu kutu işaretli
        # görünüyordu (kod denetimi O18, 18.12.2026). Başlangıç değeri
        # üstteki ayarınkidir (kapalı: analiz için küçük paket).
        _bag = self.lcm_opts.checks.get("dependencies")
        if _bag is not None:
            _bag.setChecked(self.deps.isChecked())
            _bag.toggled.connect(self.deps.setChecked)
            self.deps.toggled.connect(_bag.setChecked)

        self.conn_note = W.Banner(t("cms.save_conn_hint"), "info")
        lay.addWidget(self.conn_note)
        lay.addStretch(1)
        self.steps.addWidget(inner)

    def _pick_outdir(self):
        d = QFileDialog.getExistingDirectory(self, t("cms.target"),
                                             self.outdir.text().strip())
        if d:
            self.outdir.setText(d)

    def save_connection(self):
        """Bağlantı bilgilerini kalıcı ayarlara yazar — PAROLA HARİÇ."""
        from ...parser import settings as st
        data = st.load().copy()
        data["cms_host"] = self.host.text().strip()
        data["cms_user"] = self.user.text().strip()
        data["cms_auth"] = self.auth.currentText()
        if self.outdir.text().strip():
            data["export_dir"] = self.outdir.text().strip()
        ok, info = st.save(data)
        if ok:
            self.conn_note.set_text(
                f"{t('cms.save_conn_ok')} — {data['cms_host']} · "
                f"{data['cms_user']} · {data['cms_auth']}   "
                f"{t('cms.save_conn_nopass')}")
            self.conn_note.set_tone("ok")
            self._on_status(f"{t('cms.saved_status')} {info}")
            W.Toast(self.window(), t("cms.save_conn_ok"))
        else:
            self.conn_note.set_text(t("cms.save_conn_fail") + " " + info)
            self.conn_note.set_tone("danger")

    # ================================================ adım 2: klasör seç ====
    def _build_step2(self):
        box = QWidget(self)
        lay = W.vbox(box, gap=T.SP.sm, margins=(0, T.SP.sm, 0, 0))
        head = W.hbox(gap=T.SP.sm)
        head.addWidget(W.label(t("cms.folders_hint"), "faint", wrap=True), 1)
        head.addWidget(W.button(t("cms.fetch_folders"), "primary", "refresh",
                                self.fetch_folders))
        lay.addLayout(head)

        self.folder_tree = CheckTree([t("cms.col_folder"), t("cms.col_reports")],
                                     [420, 90], box)
        self.folder_tree.checked_changed.connect(self._folders_picked)
        lay.addWidget(self.folder_tree, 1)

        bar = W.hbox(gap=T.SP.sm)
        bar.addWidget(W.button(t("cms.select_all"), "", "check",
                               lambda: self.folder_tree.check_all(True)))
        bar.addWidget(W.button(t("cms.clear_sel"), "", "close",
                               lambda: self.folder_tree.check_all(False)))
        self.folder_count = W.label("", "faint")
        bar.addWidget(self.folder_count)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.steps.addWidget(box)

    def _folders_picked(self, n: int):
        self.folder_count.setText(
            f"{n} {t('cms.scope_folders')}" if n else t("cms.scope_all"))
        self.rail.set_state(2, self.folder_count.text(), bool(self._folders))

    def selected_folders(self) -> list:
        return self.folder_tree.checked_payloads()

    # ===================================================== adım 3: yöntem ===
    def _build_step3(self):
        box = QWidget(self)
        lay = W.vbox(box, gap=T.SP.md, margins=(0, T.SP.sm, 0, 0))

        # AYRAÇ YOK. Denendi ve bırakıldı: ayraç üstteki ayar bölmesini kendi
        # en az boyunun ALTINA indirebiliyor, kaydırılan bir metin etiketi de
        # tek satır yükseklik bildirdiği için yöntem açıklamaları yarıdan
        # kesiliyordu. Sayfanın kendisi kaydığı için ayraca gerek de yok:
        # ayarlar akışta, iş kaydı altında ve en az 260 piksel.
        inner = QWidget(box)
        il = W.vbox(inner, gap=T.SP.md, margins=(0, 0, 0, 0))

        self.methods: dict[str, W.MethodCard] = {}
        mcard = W.Card(t("cms.method_title"), flat=True, pad=T.SP.sm)
        for key, title_key, hint_key in (
                ("direct", "cms.method_direct", "cms.method_direct_hint"),
                ("lcm", "cms.method_lcm", "cms.method_lcm_hint"),
                ("goc", "cms.method_goc", "cms.method_goc_hint"),
                ("gocd", "cms.method_gocd", "cms.method_gocd_hint")):
            card = W.MethodCard(key, t(title_key), t(hint_key), inner)
            card.picked.connect(lambda _k=key: self._method_changed())
            self.method_group.addButton(card.radio)
            self.methods[key] = card
            mcard.add(card)
        il.addWidget(mcard)

        self._build_direct_body(self.methods["direct"])
        # "Göç paketleri" ve "Doğrudan göç" AYNI planlayıcıyı kullanır, bu
        # yüzden aynı ayarlara ihtiyaç duyarlar. İki ayrı widget kümesi var
        # ama ikisi de aynı değerleri okur/yazar: yöntem değişince kullanıcının
        # girdiği değerler kaybolmaz.
        self.goc_opts = self._build_goc_body(self.methods["goc"])
        self.gocd_opts = self._build_goc_body(self.methods["gocd"])
        self._build_target_body(self.methods["gocd"])

        lay.addWidget(inner)

        # --- iş kaydı ------------------------------------------------------
        self.log = LogPane(t("cms.joblog"), parent=box)
        self.log.setMinimumHeight(T.px(260))
        lay.addWidget(self.log, 1)

        # --- ilerleme ------------------------------------------------------
        self.progress = QProgressBar(box)
        self.progress.setTextVisible(True)
        self.progress.setFormat("%v / %m")
        self.progress.setVisible(False)
        lay.addWidget(self.progress)

        self.steps.addWidget(box)
        self.methods["direct"].set_checked(True)

    def _build_direct_body(self, card: W.MethodCard):
        grid = W.FormGrid(120)
        self.threads = QSpinBox()
        self.threads.setMaximumWidth(T.px(110))
        self.threads.setRange(1, 8)
        self.threads.setValue(1)
        self.batch = QSpinBox()
        self.batch.setMaximumWidth(T.px(110))
        self.batch.setRange(1, 500)
        self.batch.setValue(25)
        self.pause = QSpinBox()
        self.pause.setMaximumWidth(T.px(110))
        self.pause.setRange(0, 60000)
        self.pause.setSingleStep(250)
        self.pause.setValue(2000)
        grid.add(t("cms.threads"), self.threads)
        grid.add(t("cms.batch"), self.batch)
        grid.add(t("cms.pause"), self.pause)
        self.incremental = QCheckBox(t("cms.incremental"))
        self.incremental.setChecked(True)
        grid.add_full(self.incremental)
        grid.add_full(W.label(t("cms.threads_hint"), "faint", wrap=True))
        card.body.addWidget(grid)

    def _build_goc_body(self, card: W.MethodCard) -> QWidget:
        box = QWidget()
        lay = W.vbox(box, gap=T.SP.sm)
        skeleton = QCheckBox(t("cms.goc_skeleton"))
        skeleton.setChecked(True)
        schedules = QCheckBox(t("cms.goc_schedules"))
        schedules.setChecked(True)
        system = QCheckBox(t("cms.goc_system"))
        chunk = QSpinBox()
        chunk.setMaximumWidth(T.px(110))
        chunk.setRange(0, 100000)
        chunk.setSingleStep(50)
        chunk.setValue(200)
        family = QCheckBox(t("cms.family_only"))
        family.setChecked(True)
        yalniz = QCheckBox(t("cms.folders_only"))
        for w in (skeleton, family, schedules, system):
            lay.addWidget(w)
        lay.addWidget(W.label(t("cms.family_only_hint"), "faint", wrap=True))
        lay.addWidget(yalniz)
        lay.addWidget(W.label(t("cms.folders_only_hint"), "faint", wrap=True))
        # YALNIZ DEĞİŞENLER: tam göçten sonra, geçişe kadar kaynakta değişen
        # nesneleri hedefe yetiştirmek için. Tarih kaynak sistemdeki "son
        # değişim" ile karşılaştırılır.
        fark = QCheckBox(t("cms.delta"))
        fark_tarih = QDateTimeEdit()
        fark_tarih.setDisplayFormat("dd.MM.yyyy HH:mm")
        fark_tarih.setCalendarPopup(True)
        fark_tarih.setMaximumWidth(T.px(190))
        fark_tarih.setDateTime(QDateTime.currentDateTime().addDays(-1))
        fark_tarih.setEnabled(False)
        fark.toggled.connect(fark_tarih.setEnabled)
        fark.toggled.connect(lambda acik: acik and self._fark_onerisini_yaz())
        frow = W.hbox(gap=T.SP.sm)
        frow.addWidget(fark)
        frow.addWidget(fark_tarih)
        frow.addStretch(1)
        lay.addLayout(frow)
        lay.addWidget(W.label(t("cms.delta_hint"), "faint", wrap=True))
        # "Yalniz klasorler" acikken iskelet/zamanlama kutularinin anlami yok:
        # o kipte zaten hic icerik gitmiyor. Kullaniciyi celiskili bir secimle
        # bas basa birakma.
        def _yalniz_degisti(acik):
            for w in (skeleton, schedules):
                w.setEnabled(not acik)
        yalniz.toggled.connect(_yalniz_degisti)
        row = W.hbox(gap=T.SP.sm)
        row.addWidget(W.label(t("cms.goc_chunk"), "body"))
        row.addWidget(chunk)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(W.label(t("cms.goc_hint"), "faint", wrap=True))

        # Yetki/içerik bayraklarının HER BİRİ ayrı denetim. Eskiden tek
        # parçaydı: gereksizi istemeyince gerekli de eleniyordu.
        opts = ContentOptionsBox("export", box)
        lay.addWidget(opts)
        card.body.addWidget(box)

        # İki küme aynı değerleri paylaşsın.
        if not hasattr(self, "_goc_widgets"):
            self._goc_widgets = []
            self._goc_opt_boxes = []
        self._goc_widgets.append((skeleton, family, yalniz, schedules, system,
                                  chunk, fark, fark_tarih))
        self._goc_opt_boxes.append(opts)
        if len(self._goc_widgets) == 2:
            a, b = self._goc_widgets
            for wa, wb in zip(a, b):
                if isinstance(wa, QCheckBox):
                    wa.toggled.connect(wb.setChecked)
                    wb.toggled.connect(wa.setChecked)
                elif isinstance(wa, QDateTimeEdit):
                    wa.dateTimeChanged.connect(wb.setDateTime)
                    wb.dateTimeChanged.connect(wa.setDateTime)
                else:
                    wa.valueChanged.connect(wb.setValue)
                    wb.valueChanged.connect(wa.setValue)
            self._goc_opt_boxes[0].mirror(self._goc_opt_boxes[1])
        return box

    def _build_target_body(self, card: W.MethodCard):
        from ...parser import cms_download as cms
        box = QWidget()
        lay = W.vbox(box, gap=T.SP.sm)
        lay.addWidget(W.hair())
        lay.addWidget(W.label(t("cms.target_title"), "label"))
        grid = W.FormGrid(120)
        self.t_host = QLineEdit()
        self.t_user = QLineEdit("Administrator")
        self.t_pass = QLineEdit()
        self.t_pass.setEchoMode(QLineEdit.Password)
        self.t_auth = QComboBox()
        self.t_auth.addItems(list(cms.AUTH_TYPES))
        grid.add(t("cms.goc_thost"), self.t_host)
        grid.add(t("cms.goc_tuser"), self.t_user)
        grid.add(t("cms.goc_tpass"), self.t_pass)
        grid.add(t("cms.goc_tauth"), self.t_auth)
        self.overwrite = QCheckBox(t("cms.goc_overwrite"))
        self.overwrite.setChecked(True)
        grid.add_full(self.overwrite)
        grid.add_full(W.label(t("cms.goc_target_hint"), "faint", wrap=True))
        lay.addWidget(grid)
        card.body.addWidget(box)

    def method(self) -> str:
        for key, card in self.methods.items():
            if card.is_checked():
                return key
        return "direct"

    def _method_changed(self):
        mode = self.method()
        for card in self.methods.values():
            card.restyle()
        if hasattr(self, "btn_go"):
            # Düğme ne yaptığını söylesin: doğrudan göçte hiçbir şey İNMEZ.
            # "İndir" yazan bir düğme bu özelliğin hiç bulunamamasının
            # sebeplerinden biriydi.
            self.btn_go.setText(t("cms.move") if mode == "gocd"
                                else t("cms.download"))
        self.rail.set_state(3, {"direct": t("cms.method_direct"),
                                "lcm": t("cms.method_lcm"),
                                "goc": t("cms.method_goc"),
                                "gocd": t("cms.method_gocd")}[mode])

    # ===================================================== komut çubuğu =====
    def _build_commands(self):
        self.btn_go = W.button(t("cms.download"), "primary", "download",
                               self.start)
        self.add_command(self.btn_go)
        self.btn_stop = W.button(t("cms.stop"), "danger", "stop", self.stop)
        self.btn_stop.setEnabled(False)
        self.add_command(self.btn_stop)
        self.btn_plan = W.button(t("cms.plan_only"), "", "list_check",
                                 self.plan_only, tip=t("cms.plan_only_hint"))
        self.add_command(self.btn_plan)
        self.btn_analyze = W.button(t("cms.analyze_downloaded"), "", "table",
                                    self._analyze)
        self.btn_analyze.setEnabled(False)
        self.add_command(self.btn_analyze)
        # Biten bir göçün kaydını YENİDEN okur: hangi nesne gitmemiş, SAP'ın
        # gerekçesiyle. Göçü tekrar çalıştırmaya gerek yok.
        self.add_command(W.button(t("cms.read_logs"), "", "search",
                                  self._read_logs, tip=t("cms.read_logs_hint")))
        self.command_stretch()
        self.add_command(W.button(t("cms.save_conn"), "", "save",
                                  self.save_connection))

    # ============================================================ akış ======
    def show_step(self, n: int):
        n = max(1, min(3, int(n)))
        self.steps.setCurrentIndex(n - 1)
        self.rail.set_current(n)
        self.set_subtitle({1: t("cms.step1"), 2: t("cms.step2"),
                           3: t("cms.step3")}[n])

    @property
    def running(self) -> bool:
        return (self._job is not None and self._job.isRunning()) or \
               (self._worker is not None and self._worker.isRunning())

    def creds(self):
        """(host, user, pwd, auth) — eksikse uyarıp None döndürür."""
        host = self.host.text().strip()
        user = self.user.text().strip()
        if not host or not user:
            QMessageBox.information(self, t("app.title"),
                                    t("cms.need_host_user"))
            return None
        if not self.env_ok:
            from ...parser import cms_download as cms
            QMessageBox.critical(self, t("app.title"),
                                 cms.lcm_environment_status()[1])
            return None
        return host, user, self.password.text(), self.auth.currentText()

    def apply_connection(self, values: dict):
        """Bağlantı sayfasından gelen bilgileri alanlara yazar."""
        if values.get("host"):
            self.host.setText(values["host"])
        if values.get("user"):
            self.user.setText(values["user"])
        if values.get("auth"):
            self.auth.setCurrentText(values["auth"])
        if values.get("password"):
            self.password.setText(values["password"])

    # ------------------------------------------------------- klasör okuma
    def fetch_folders(self):
        if self.running:
            return
        creds = self.creds()
        if not creds:
            return
        self.folder_tree.clear()
        self._folders = []
        self.log.write(t("cms.fetching"))
        self._worker = FolderWorker(creds, self)
        self._worker.logged.connect(self.log.write)
        self._worker.done.connect(self._folders_done)
        self._worker.start()

    def _folders_done(self, res):
        if not res.ok:
            self.log.write("--- " + res.message)
            QMessageBox.critical(self, t("app.title"), res.message)
            return
        self._folders = list(res.folders)
        nodes: dict[str, QTreeWidgetItem] = {}
        for f in sorted(res.folders, key=lambda x: x.path):
            parent_path = f.path.rsplit("/", 1)[0] if "/" in f.path else ""
            parent = nodes.get(parent_path)
            leaf = f.path.split("/")[-1]
            node = self.folder_tree.add_node(parent, [leaf, str(f.count)], f)
            node.setToolTip(0, f.path)
            node.setExpanded(f.depth == 0)
            nodes[f.path] = node
        self.log.write(f"--- {len(res.folders)} {t('cms.folders_listed')}")
        self.rail.set_state(2, f"{len(res.folders)} {t('cms.col_folder')}", True)
        self.show_step(2)

    # ---------------------------------------------------------- iş başlat
    def _settings(self, plan_only: bool = False) -> dict | None:
        creds = self.creds()
        if not creds:
            return None
        outdir = self.outdir.text().strip()
        mode = self.method()
        if not outdir and not plan_only:
            QMessageBox.information(self, t("app.title"), t("cms.need_target"))
            return None
        to_target = (mode == "gocd")
        if to_target and not (self.t_host.text().strip()
                              and self.t_user.text().strip()):
            # Eksikse iş saatlerce koştuktan SONRA değil, şimdi dursun.
            QMessageBox.information(self, t("app.title"),
                                    t("cms.goc_need_target"))
            return None
        top = self.top_limit.currentText()
        (skeleton, family, yalniz, schedules, system, chunk,
         fark, fark_tarih) = self._goc_widgets[0]
        # Göç yöntemleri kendi kutusunu, LCM indirme kendi kutusunu kullanır.
        secenek = (self._goc_opt_boxes[0].values() if mode in ("goc", "gocd")
                   else self.lcm_opts.values())
        return {
            "options": secenek,
            "creds": creds, "outdir": outdir,
            "folders": self.selected_folders(),
            "threads": self.threads.value(), "batch": self.batch.value(),
            "pause": self.pause.value(),
            "incremental": self.incremental.isChecked(),
            "deps": self.deps.isChecked(),
            "max_objects": 0 if top == t("cms.unlimited") else int(top),
            "skeleton": skeleton.isChecked(),
            "family_only": family.isChecked(),
            "folders_only": yalniz.isChecked(),
            # Yalnız göç yöntemlerinde anlamlı; kapalıysa None = tam göç.
            "since_ms": (fark_tarih.dateTime().toMSecsSinceEpoch()
                         if fark.isChecked() and mode in ("goc", "gocd")
                         else None),
            # 2. adımda LİSTELENEN klasör yolları (yalnız WebI'li olanlar):
            # seçimin listede görünmeyen alt klasörlere genişletilmesi için.
            "listed": [f.path for f in self._folders],
            "schedules": schedules.isChecked(),
            "system": system.isChecked(), "chunk": chunk.value(),
            "to_target": to_target, "overwrite": self.overwrite.isChecked(),
            "target": (self.t_host.text().strip(), self.t_user.text().strip(),
                       self.t_pass.text(), self.t_auth.currentText()),
            "plan_only": plan_only,
            "allow_same": False,
            # CMS'teki toplam WebI raporu: klasör listesi getirildiyse üst
            # düzey klasörlerin (alt klasörler dâhil) sayılarının toplamı.
            "total_reports": sum(f.count for f in self._folders
                                 if getattr(f, "depth", 0) == 0),
        }

    def _fark_onerisini_yaz(self) -> None:
        """Önceki başarılı fark koşusu varsa tarihi ondan önerir.

        Öneri = o koşunun başlangıcı − 1 saat (saat farkına karşı pay). Kayıt
        yoksa ya da başka bir kaynak/hedefe aitse alan olduğu gibi kalır.
        """
        from ...parser import cms_migrate as mig
        outdir = self.outdir.text().strip()
        if not outdir:
            return
        hedef = (self.t_host.text().strip()
                 if self.method() == "gocd" else "")
        oneri = mig.fark_onerisi(outdir, self.host.text().strip(), hedef)
        mesaj = "cms.delta_suggested"
        if oneri is None:
            # İLK fark koşusu: tam göçün kayıtlarındaki en eski iş kaydından.
            oneri = mig.fark_ilk_onerisi(outdir)
            mesaj = "cms.delta_suggested_first"
        if oneri is None:
            return
        an = QDateTime.fromMSecsSinceEpoch(int(oneri))
        alan = self._goc_widgets[0][7]
        # İki yöntemin kutuları aynalı: işaret ikisinde de tetiklenir. Tarih
        # zaten yazılmışsa ikinci kez yazma ve kayda ikinci satır düşürme.
        if alan.dateTime() == an:
            return
        alan.setDateTime(an)
        self.log.write(t(mesaj) % mig.tarih_yaz(oneri))

    def _fark_tarih_onayi(self, s: dict) -> bool:
        """İLK fark koşusunda tarihi kullanıcıya onaylatır. Devam = True.

        Önceki başarılı fark koşusunun kaydı yoksa tarih ya kullanıcının
        yazdığı ya da tam göç kayıtlarından ÖNERİLEN değerdir; yanlışsa
        aradaki değişiklikler sessizce kaçar ve kayıt ilerlediği için bir
        daha hiç aranmaz. Bu yüzden ilk koşuda tarih açıkça gösterilip
        sorulur. Kip kapalıyken ve sonraki koşularda sorulmaz.
        """
        if s.get("since_ms") is None:
            return True
        from ...parser import cms_migrate as mig
        hedef = s["target"][0] if s.get("to_target") else ""
        if mig.fark_onerisi(s["outdir"], s["creds"][0], hedef) is not None:
            return True
        from ..dialogs import base as dlg
        return dlg.ask(self, t("cms.delta_first_confirm")
                       % mig.tarih_yaz(s["since_ms"]))

    def _ayni_sistem_onayi(self, s: dict) -> bool:
        """Kaynak = hedef ise kullanıcıya sorar. Devam edilecekse True.

        Hedef alanına kaynak sunucunun yazılması en olası yapıştırma
        hatasıdır; "üzerine yaz" açıkken sistemin kendi üstüne yazılması
        demektir. Tek sunuculu laboratuvarda bilerek yapılabildiği için
        yasak değil, AÇIK ONAYA bağlıdır (varsayılan cevap Hayır).
        """
        from ...parser import cms_migrate as mig
        if not s.get("to_target"):
            return True
        if not mig.ayni_sistem_mi(s["creds"][0], s["target"][0]):
            return True
        from ..dialogs import base as dlg
        if not dlg.ask(self, t("cms.same_system") % s["target"][0],
                       danger=True):
            return False
        s["allow_same"] = True
        return True

    def start(self):
        if self.running:
            return
        s = self._settings()
        if s is None or not self._ayni_sistem_onayi(s) \
                or not self._fark_tarih_onayi(s):
            return
        mode = self.method()
        scope = (f"{len(s['folders'])} {t('cms.scope_folders')}"
                 if s["folders"] else t("cms.scope_all"))
        self.show_step(3)
        self.log.write(f"{t('cms.export_start')} {s['creds'][0]} → "
                       f"{s['outdir'] or '—'}  ({scope})")
        if mode == "direct":
            self.log.write(t("cms.method_direct_start")
                           % (s["threads"], s["batch"], s["pause"]))
        self._launch(mode, s)

    def plan_only(self):
        """CMS'i tarar, planı gösterir — hiçbir şey indirmez.

        Kullanıcı: "o klasör ve obje analizi indirme esnasında değil ayrı bir
        buton olarak bağımsız yapılabilmeli." Plan penceresinden "Başlat"a
        basılırsa göç buradan devam eder; ikinci bir tarama gerekmez.
        """
        if self.running:
            return
        s = self._settings(plan_only=True)
        if s is None or not self._ayni_sistem_onayi(s) \
                or not self._fark_tarih_onayi(s):
            return
        self.show_step(3)
        self.log.write(t("cms.plan_only") + " — " + s["creds"][0])
        self._launch("goc" if not s["to_target"] else "gocd", s)

    def _launch(self, mode: str, s: dict):
        self._job = JobWorker(mode, s, self)
        self._job.logged.connect(self.log.write)
        self._job.progressed.connect(self._on_progress)
        self._job.done.connect(self._finish)
        # Bloklayan bağlantı: işçi, kullanıcı plan penceresini kapatana kadar
        # bekler. Tek yol bu — Qt pencereleri yalnız arayüz iş parçacığında.
        self._job.need_plan.connect(self._show_plan, Qt.BlockingQueuedConnection)
        self._set_busy(True)
        self._scroll_to_log()
        self._job.start()

    def _scroll_to_log(self):
        """İş başlayınca kullanıcı kaydırmak zorunda kalmasın."""
        area = getattr(self, "area", None)
        if area is not None:
            area.ensureWidgetVisible(self.log, 0, T.px(T.SP.md))

    def _show_plan(self, packages, tree):
        s = self._job.s if self._job is not None else {}
        hedef = s["target"][0] if s.get("to_target") else ""
        dlg = PlanDialog(packages, tree, self.window(), hedef=hedef,
                         ustune_yaz=s.get("overwrite"))
        dlg.exec()
        if self._job is not None:
            self._job.plan_answer = dlg.accepted_packages

    def stop(self):
        """Çalışan işi durdurur.

        Bayrağı indirmek yetiyor: ağaç taraması ve paket döngüsü bu bayrağı
        `cancel` olarak soruyor. Paket döngüsü saniyede bir baktığı için
        çalışan lcm_cli de kesiliyor ve yarım kalan paket siliniyor — yarım
        dosya bırakılsa sonraki çalıştırma onu tamamlanmış sanardı.
        """
        if self._job is None or not self._job.isRunning():
            return
        self._job.cancel()
        self.btn_stop.setEnabled(False)
        self.btn_stop.setText(t("cms.stopping"))
        self.log.write("--- " + t("cms.stop_requested"))

    def _set_busy(self, on: bool):
        self.btn_go.setEnabled(not on)
        self.btn_plan.setEnabled(not on)
        self.btn_stop.setEnabled(on)
        self.btn_stop.setText(t("cms.stop"))
        self.progress.setVisible(on)
        if on:
            self.progress.setRange(0, 0)        # belirsiz, iş başlayana kadar

    def _on_progress(self, done: int, total: int, name: str):
        if total:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
        self.set_metric(f"{done}/{total}" if total else "")
        self._on_status(f"{t('status.downloading')} {name}", done, total)

    def _finish(self, res):
        self._set_busy(False)
        self.progress.setVisible(False)
        self.btn_go.setText(t("cms.move") if self.method() == "gocd"
                            else t("cms.download"))
        self.log.write("--- " + res.message)
        if getattr(res, "errors", None):
            self.log.write(f"({len(res.errors)} {t('cms.errors_above')})")
        self._on_status(res.message)
        ilk = (res.message or "").splitlines()[0] if res.message else ""
        # İş bitti ama sonuç EKSİK: yeşil "başarılı" bildirimi verilmez.
        # (uyarı var, bazı öğeler hatalı ya da bazı paketler kısmi.)
        eksik = any(bool(getattr(res, alan, None))
                    for alan in ("warnings", "failed", "partial"))
        if res.ok:
            # Doğrudan göçte yerele hiçbir paket inmez; "indirilen klasörü
            # analiz et" orada boş bir klasörü açmaya çalışırdı.
            direct_move = (self.method() == "gocd")
            outdir = getattr(res, "outdir", "")
            if outdir and not direct_move:
                self._downloaded_dir = outdir
                self.btn_analyze.setEnabled(True)
            if eksik:
                W.Toast(self.window(), ilk, "warn")
                QMessageBox.warning(self, t("app.title"), res.message)
            else:
                W.Toast(self.window(), ilk, "ok")
                QMessageBox.information(self, t("app.title"), res.message)
        else:
            W.Toast(self.window(), ilk, "danger")
            QMessageBox.critical(self, t("app.title"), res.message)
        self.rail.set_state(3, ilk[:60], res.ok and not eksik)

    def _analyze(self):
        if self._downloaded_dir:
            self.analyzed.emit(self._downloaded_dir)

    def _read_logs(self):
        """Biten bir göçün kaydını yeniden okur: ne gitmemiş, neden?

        lcm_cli taşınamayan her nesneyi kayda yazıyor. Göç bittikten sonra
        (ya da yarıda kaldıktan sonra) bu kaydı okumak için işi tekrar
        çalıştırmak gerekmesin diye var.
        """
        from ...parser import cms_migrate as mig
        d = (self.outdir.text().strip()
             or self._downloaded_dir)
        if not d or not os.path.isdir(d):
            QMessageBox.information(self, t("app.title"), t("cms.need_target"))
            return
        self.show_step(3)
        self.log.write(t("cms.read_logs_start") % d)
        okunan, gitmeyen, yol = mig.kayitlari_coz(d, log=self.log.write)
        if not okunan:
            self.log.write(t("cms.read_logs_none"))
            QMessageBox.information(self, t("app.title"),
                                    t("cms.read_logs_none"))
            return
        ozet = t("cms.read_logs_done") % (okunan, gitmeyen)
        self.log.write(ozet)
        if yol:
            self.log.write(t("cms.goc_report") % yol)
        QMessageBox.information(self, t("app.title"),
                                ozet + (("\n\n" + yol) if yol else ""))

    # ------------------------------------------------------------ görünüm
    def restyle(self):
        super().restyle()
        self.log.restyle()
        self.env.set_tone("ok" if self.env_ok else "warn")
