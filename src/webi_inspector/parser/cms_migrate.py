"""CMS → CMS göç paketleyici: her klasör için ayrı LCMBIAR.

Amaç, bir BO 4.3 ortamındaki içeriği yeni bir BI 2025 ortamına **parça parça**
taşımaktır. Tek dev bir LCMBIAR üretmek iki sebepten kötüdür: bir hata tüm
paketi çöpe atar ve nerede durduğun belli olmaz. Bu modül onun yerine klasör
başına bir paket üretir; her paketi hedefe tek tek promote edersin, hangisinin
gittiği ve hangisinin kaldığı yazılı olarak durur.

Sahada ölçülerek doğrulanan kurallar (laboratuvar, BI 2025 Patch 14 — 15.12.2026)
--------------------------------------------------------------------------
Bu modüldeki her tuhaflığın bir sebebi var; hepsi canlı sistemde denendi:

1. **`SI_PARENT_ID` çalışmaz.** ``WHERE SI_PARENT_ID=5444`` sorgusu, klasörde
   10 rapor dururken "Query did not return any results" döner. Hata da vermez,
   sessizce boş geçer. Kullanılamaz.
2. **`SI_ANCESTOR IN (id)` çalışır ama özyinelemelidir** — alt klasörleri de
   kapsar. Yalnızca bununla klasör başına paket üretirsen iç içe klasörlerin
   içeriği her üst pakette tekrar eder.
3. **`Selected_CUIDS` işe yaramaz.** Tek başına verilince lcm_cli
   "Job export queries are missing." deyip çıkar; `exportQuery` ile birlikte
   verilince **sessizce yok sayılır** (aynı klasörde 12 CUID verildiği hâlde
   yine 37 nesne paketlendi, üstelik dosya boyutu filtresiz çalışmayla 1 bayt
   farklıydı). Yani daraltma için kullanılamaz.
4. **Çözüm: `SI_ID IN (a,b,c)`.** Klasörün doğrudan çocuklarının SI_ID'leri
   SDK ile okunur, sorguya tek tek yazılır. Ölçüldü: 12 ID verildi, tam 12
   nesne paketlendi. Klasör başına **tam ve tekrarsız** paketin tek yolu bu.
5. **`exportQueriesTotal` olmadan sorgular hiç işlenmez** — iş hatasız biter
   (çıkış kodu 0), ama LCMBIAR üretilmez.
6. **stdin'e iki boş satır yazılmazsa lcm_cli SONSUZA KADAR BEKLER.** İş
   bittikten sonra "Enter LCMBIAR Password:" sorar. Ölçüldü: 4,5 saat asılı
   kaldı. Boş satırlar şifresiz paket demektir (uygulamanın okuyabilmesi için
   zaten istediğimiz budur).
7. **Query Builder `<>` operatörünü reddeder** (FWB 00025). Tür dışlaması
   sorguda değil, Java/Python tarafında yapılır.
9. **`SI_RECURRING` süzgeci çalışır.** ``SI_INSTANCE=1 AND SI_RECURRING=1``
   ile ``…=0`` laboratuvarın gerçek durumunu (tek yinelenmeyen zamanlama)
   birebir verdi. Bu yüzden ağaç taraması **yalnız yinelenen** zamanlamaları
   toplar; bir raporun yüzlerce çalışmış kopyası pakete girmez.
10. Üretilen LCMBIAR **iç içe zip**tir: dış arşiv promotion job'ı, gerçek
   içerik `<jobCUID>.005` içindeki iç arşivdedir. ``biar.py`` bunu zaten çözer.

Paket sırası
------------
``00_iskelet.lcmbiar`` önce gelir: tüm klasör ağacı, kullanıcı grupları,
erişim seviyeleri ve üst düzey yetkiler. Hedefte önce bu import edilir ki
içerik paketleri doğru yapıya ve doğru miras zincirine insin. Ardından içerik
paketleri üstten alta (önce ebeveyn klasör) numaralı olarak gelir.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import lcm_run
from .lcm_options import ContentOptions, PRINCIPAL_MODES  # noqa: F401
from .cms_download import (
    _esc_prop,
    _sanitize_name,
    find_lcm_cli,
    lcm_environment_status,
    _run,
)

# lcm_cli properties dosyasında ortak olan export bayrakları.
# Hepsi 15.12.2026'da canlı sistemde doğrulandı: üretilen paketin iç
# indeksinde 142 io:Rights, 78 tekil yetki, 32 Denied ve kullanıcı grupları
# ile "Full Control" erişim seviyesi yer aldı.
# ARTIK TEK PARÇA DEĞİL. Her bayrak `lcm_options.ContentOptions` içinde ayrı
# bir alan; kullanıcı her birini tek tek açıp kapatabiliyor (17.12.2026).
# Sebep: gereksiz olanı istemeyince gerekli olan da eleniyordu — örneğin
# hedefte AD kimliği kurulmamışken grup taşımayıp klasör yetkisi taşımanın
# yolu yoktu. Aşağıdaki demet yalnız VARSAYILAN değerlerin okunabilir hâli;
# kod `ContentOptions().export_lines()` kullanır.
SECURITY_FLAGS = tuple(ContentOptions().export_lines())


# Göçte TAŞINMAMASI gereken klasörler. Her biri için sebep yazılı; bir
# tanesi ölçülerek bulundu.
#
# Bunlar varsayılan olarak atlanır çünkü hedef sistem onları kendisi kurar,
# kullanıcıya özeldir ya da taşınması zararlıdır. `skip_system=False` ile
# kapatılabilir; atlananlar her çalışmada rapora yazılır.
SKIP_FOLDERS: dict[str, str] = {
    # ÖLÇÜLDÜ (15.12.2026): 16 "nesne" için 134 MB. Promotion job'ların her
    # biri kendi dışa aktarım yükünü İÇİNDE taşıyor; yani bu klasörü
    # paketlemek geçmiş tüm göç paketlerini yeniden paketlemek demek.
    "LCM": "promotion job arşivi — her job kendi BIAR yükünü taşır (ölçüldü: 16 nesne = 134 MB)",
    "Monitoring": "izleme verisi — hedef sistem kendi üretir",
    "Probes": "izleme probları — hedef sistem kendi kurar",
    "Temporary Storage": "geçici dosyalar",
    "Internal Storage Folder": "BO iç deposu",
    "Inboxes": "kullanıcı gelen kutuları — kişiye özel",
    "User Folders": "kullanıcıların kişisel klasörleri — kişiye özel",
    "Personal Categories": "kişisel kategoriler — kişiye özel",
    "~WebIntelligence": "WebI çalışma klasörü — geçici",
    "Platform Search Scheduling": "arama indeksi zamanlaması — hedefte yeniden kurulur",
    "Notification Schedule": "bildirim zamanlaması — hedefte yeniden kurulur",
    "System Configuration Wizard": "kurulum sihirbazı artıkları",
    "Visual Difference": "Visual Difference uygulama nesneleri",
    "Workflow Assistant": "Workflow Assistant şablonları — ürünle birlikte gelir",
    "Data Federation": "data federation yapılandırması — ayrıca taşınır",
    "GDPRObjects": "GDPR sistem nesneleri",
    "Auditing": "denetim nesneleri — hedefte yeniden kurulur",
}


# Kullanıcının ÜRETTİĞİ içerik. Bir klasörde bunlardan biri varsa, sistem
# klasörü olsa bile ATLANMAZ.
#
# Sebebi: "hiçbir rapor kaçmasın" kuralı atlama listesinden önce gelir.
# Laboratuvarda bu tam olarak bir yerde fark yarattı: `~WebIntelligence`
# sistem klasörüdür ama içinde 5 gerçek `Webi` raporu çıktı. Liste körü
# körüne uygulansaydı o 5 rapor sessizce göçün dışında kalırdı.
CONTENT_KINDS: frozenset = frozenset({
    "Webi", "FullClient", "CrystalReport", "Publication",
    "Universe", "DSL.MetaDataFile", "CommonConnection", "DSL.Connection",
    "Analysis.Workspace", "AnalyticalReport", "Xcelsius", "FlashObject",
    "LumiraDocument", "Agnostic", "Pdf", "Excel", "Powerpoint", "Word",
})


def _tur_dokumu(nesneler: list) -> str:
    """`(id, ebeveyn, tür)` listesinin tür dökümü: ``Excel×2, Webi×2``."""
    sayim: dict = {}
    for _, _, tur in nesneler:
        sayim[tur] = sayim.get(tur, 0) + 1
    return ", ".join("%s×%d" % (k, v) for k, v in sorted(sayim.items()))


def has_content(kinds: dict) -> bool:
    """Klasörde kullanıcının ürettiği bir içerik var mı."""
    return any(k in CONTENT_KINDS and n > 0 for k, n in kinds.items())


def system_reason(path: str) -> Optional[str]:
    """Yol bir sistem klasörüne düşüyorsa sebebi, değilse None.

    `_skip_reason`'dan farkı: İÇERİK KURALINI UYGULAMAZ. "Bu klasör sistem
    klasörü mü?" sorusunun ham cevabıdır. Plan ekranı bununla satırları
    işaretler; kullanıcı içinde rapor olduğu için listeye giren bir sistem
    klasörünü görüp eleyebilsin diye.
    """
    for kok, sebep in SKIP_FOLDERS.items():
        if path == kok or path.startswith(kok + "/"):
            return sebep
    return None


def _skip_reason(path: str, kinds: Optional[dict] = None) -> Optional[str]:
    """Bu klasör atlanacaksa sebebini, değilse None döndürür.

    `kinds` verilir ve içinde gerçek içerik varsa, klasör atlama listesinde
    olsa bile None döner — içerik her zaman kazanır.
    """
    if kinds and has_content(kinds):
        return None
    return system_reason(path)


# ----------------------------------------------------------------- veri
@dataclass
class MigFolder:
    """CMS'teki bir klasör ve doğrudan içindekiler."""
    folder_id: int
    parent_id: int
    path: str
    child_folders: int = 0
    direct_objects: int = 0
    direct_instances: int = 0
    kinds: dict[str, int] = field(default_factory=dict)
    obj_ids: list[int] = field(default_factory=list)    # doğrudan çocuk nesneler
    inst_ids: list[int] = field(default_factory=list)   # o klasördeki zamanlamalar
    # CMS'teki SI_KIND. "Folder" ya da "FavoritesFolder" (kişisel klasör).
    folder_kind: str = "Folder"

    @property
    def is_leaf(self) -> bool:
        return self.child_folders == 0

    @property
    def depth(self) -> int:
        return self.path.count("/")


@dataclass
class MigTree:
    ok: bool = False
    folders: list[MigFolder] = field(default_factory=list)
    scanned: int = 0
    recurring: int = 0          # yinelenen (pending) zamanlama sayısı
    # Ebeveyni bilinen bir klasör OLMAYAN nesneler: (id, parent_id, kind).
    # Klasör paketlerine giremezler. Ölçüldü (15.12.2026): laboratuvarda 162
    # nesne tarandı, klasörlere 119'u atandı; aradaki fark hiçbir yerde
    # görünmüyordu. Kural "hiçbir rapor kaçmasın" olduğu için artık
    # bildiriliyorlar.
    orphans: list = field(default_factory=list)
    message: str = ""


@dataclass
class MigPackage:
    """Üretilecek tek bir LCMBIAR."""
    order: int
    kind: str                 # "iskelet" | "klasor"
    label: str                # kullanıcıya gösterilen ad (CMS yolu)
    filename: str             # yalnız dosya adı
    query: str
    folder_id: int = 0
    expected: int = 0         # beklenen nesne sayısı
    # Klasör bir sistem klasörüne düşüyorsa sebebi. Pakete YİNE DE girmiş
    # olabilir (içinde gerçek rapor varsa içerik kuralı onu kurtarır); bu alan
    # kullanıcının görüp eleyebilmesi için vardır.
    system_reason: str = ""
    folder_kind: str = "Folder"   # "FavoritesFolder" = kişisel klasör
    # çalışma sonucu
    # "kismi" = hedefe gitti ama bir kısım nesne taşınamadı (ayrıntı
    # `gitmeyen` alanında ve raporda). Bkz. cms_restore.is_sonucu.
    status: str = "bekliyor"  # bekliyor | tamam | kismi | hata | iptal | atlandi
    size: int = 0
    seconds: float = 0.0
    note: str = ""
    # Taşınamayan nesneler (cms_restore.NesneSonucu). lcm_cli bunları nesne
    # başına tek satır yazıyor; eskiden hiç okunmuyordu.
    gitmeyen: list = field(default_factory=list)


@dataclass
class MigResult:
    ok: bool = False
    outdir: str = ""
    packages: list[MigPackage] = field(default_factory=list)
    message: str = ""
    report_path: str = ""

    @property
    def done(self) -> int:
        """Hedefe ulaşan paketler. "kismi" de buraya girer: paket GİTTİ,
        yalnız içindeki bazı nesneler taşınamadı (ayrıntı raporda)."""
        return sum(1 for p in self.packages if p.status in ("tamam", "kismi"))

    @property
    def partial(self) -> int:
        return sum(1 for p in self.packages if p.status == "kismi")

    @property
    def failed(self) -> int:
        return sum(1 for p in self.packages if p.status == "hata")

    @property
    def pending(self) -> int:
        return sum(1 for p in self.packages if p.status in ("bekliyor", "iptal"))

    @property
    def skipped(self) -> int:
        """Üst klasörü hedefe taşınamadığı için DENENMEYEN paketler.

        `kind="atlanan"` olanlar sayılmaz: onlar plan aşamasında elenen
        sistem klasörleridir, zaten hiç gönderilmeyecekti. Burada sayılan,
        gönderilmesi planlanmışken üst klasörü düştüğü için vazgeçilen
        pakettir — mesajda ve raporda görünmesi şart, yoksa "3 paket
        taşındı" deyip 2 paketi sessizce yutarız.
        """
        return sum(1 for p in self.packages
                   if p.status == "atlandi"
                   and p.kind in ICERIK_TURLERI)

    @property
    def missing_objects(self) -> int:
        """Hiç taşınamayan nesne sayısı — kısmi paketler dâhil."""
        return sum(len(p.gitmeyen) for p in self.packages)

    @property
    def errors(self) -> list[str]:
        """Arayüzün beklediği hata listesi (DownloadResult ile aynı arayüz)."""
        return [f"{p.label}: {p.note}" for p in self.packages
                if p.status == "hata"]


# ------------------------------------------------------------ ağaç okuma
def satir_coz(line: str, byid: dict, orphans: Optional[list] = None) -> None:
    """Java yardımcısının TEK bir ağaç satırını `byid` sözlüğüne işler.

    `read_tree` ile testler arasında ortak: satır biçimini iki yerde ayrı ayrı
    yazmak, 8. sütun (klasör türü) eklenince birinin unutulması demekti.
    """
    if line.startswith("TFOLDER\t"):
        p = line.split("\t")
        if len(p) >= 7:
            try:
                fid = int(p[1])
            except ValueError:
                return
            byid[fid] = MigFolder(
                folder_id=fid, parent_id=_int(p[2]), child_folders=_int(p[3]),
                direct_objects=_int(p[4]), direct_instances=_int(p[5]),
                path=p[6],
                # 8. sütun (klasör türü) SONRADAN eklendi; eski çıktıda yok.
                folder_kind=(p[7].strip() if len(p) >= 8 and p[7].strip()
                             else "Folder"))
    elif line.startswith("TKIND\t"):
        p = line.split("\t")
        if len(p) >= 4 and _int(p[1]) in byid:
            byid[_int(p[1])].kinds[p[2]] = _int(p[3])
    elif line.startswith("TOID\t") or line.startswith("TINST\t"):
        p = line.split("\t")
        if len(p) >= 3 and _int(p[1]) in byid:
            vals = [_int(c) for c in p[2].split(",") if c.strip().isdigit()]
            target = (byid[_int(p[1])].obj_ids if p[0] == "TOID"
                      else byid[_int(p[1])].inst_ids)
            target.extend(vals)
    elif line.startswith("TORPHAN\t") and orphans is not None:
        p = line.split("\t")
        if len(p) >= 4:
            orphans.append((_int(p[1]), _int(p[2]), p[3].strip()))


def satirlari_coz(lines, orphans: Optional[list] = None) -> list:
    """Satır listesini yola göre sıralı `MigFolder` listesine çevirir."""
    byid: dict[int, MigFolder] = {}
    for ln in lines:
        satir_coz(ln, byid, orphans)
    return sorted(byid.values(), key=lambda f: f.path)


def read_tree(cms: str, user: str, password: str, auth: str,
              log: Optional[Callable[[str], None]] = None,
              cancel: Optional[Callable[[], bool]] = None) -> MigTree:
    """CMS'in TAM klasör ağacını ve her klasördeki nesneleri okur.

    `list_folders`'tan farkı: yalnız WebI içeren klasörleri değil, **bütün**
    klasörleri verir; Crystal, publication, Excel, Lumira — türü ne olursa
    olsun sayar ve CUID'lerini toplar. Göçte hiçbir şey dışarıda kalmamalı.
    """
    res = MigTree()
    byid: dict[int, MigFolder] = {}
    errors: list[str] = []

    def on_line(line: str):
        if line[:1] == "T":
            satir_coz(line, byid, res.orphans)
        elif line.startswith("INFO "):
            m = re.match(r"(\d+) nesne(?:, (\d+) yinelenen zamanlama)? tarandi",
                         line[5:])
            if m:
                res.scanned = int(m.group(1))
                res.recurring = int(m.group(2) or 0)
            if log:
                log(line[5:])
        elif line.startswith("ERROR "):
            errors.append(line[6:])
            if log:
                log("HATA: " + line[6:])

    err = _run({"cms": cms, "user": user, "password": password, "auth": auth,
                "outdir": "-", "mode": "tree"}, on_line, cancel)
    if err:
        res.message = err
        return res
    res.folders = sorted(byid.values(), key=lambda f: f.path)
    res.ok = bool(res.folders)
    if not res.ok:
        res.message = errors[0] if errors else "Klasör ağacı okunamadı."
        return res
    dolu = sum(1 for f in res.folders if f.direct_objects)
    res.message = (f"{len(res.folders)} klasör, {res.scanned} nesne tarandı; "
                   f"{dolu} klasörde doğrudan içerik var"
                   + (f", {res.recurring} yinelenen zamanlama bulundu"
                      if res.recurring else "") + ".")
    if res.orphans:
        icerikli = [o for o in res.orphans if o[2] in CONTENT_KINDS]
        res.message += (f" DİKKAT: {len(res.orphans)} nesnenin ebeveyni bir "
                        f"klasör değil"
                        + (f", {len(icerikli)} tanesi gerçek içerik"
                           if icerikli else "") + ".")
        if log:
            log(res.message.split("DİKKAT: ")[1])
    return res


def _int(s: str, default: int = 0) -> int:
    try:
        return int(s)
    except (TypeError, ValueError):
        return default


# Hedefe GERÇEKTEN nesne taşıyan paket türleri. Yeni bir tür eklenince
# BURAYA da eklenmeli: bu liste "paketlenecek içerik var mı?" kapısı, plan
# ekranındaki seçilebilirlik, sayaçlar ve rapor satırları tarafından
# kullanılır. Diğerleri (`atlanan`, `koksuz_bilgi`) yalnız bilgi taşır.
#
# ÖLÇÜLDÜ (17.12.2026): v2.4.0'da "klasor_yalniz" türü eklendi ama bu liste
# yoktu; karşılaştırma 14 ayrı yere `kind == "klasor"` diye dağılmıştı ve
# arayüz yeni kipte "Paketlenecek içerik bulunamadı" deyip durdu.
ICERIK_TURLERI = ("klasor", "koksuz", "klasor_yalniz")


def _sonuclandir(pkgs: list, atlanan: list) -> list:
    """Atlananları plana iliştirip döndürür (rapor bunu yazabilsin diye)."""
    if atlanan:
        pkgs.append(MigPackage(
            order=-1, kind="atlanan", label="", filename="", query="",
            note="\n".join(f"{p}\t{r}\t{d}" for p, r, d in atlanan),
            status="atlandi"))
    return pkgs


# --------------------------------------------------------------- planlama
def plan_packages(folders: list[MigFolder], skeleton: bool = True,
                  max_per_package: int = 200, include_schedules: bool = True,
                  only_paths: Optional[list[str]] = None,
                  family_only: bool = True,
                  folders_only: bool = False,
                  root: str = "", skip_system: bool = True,
                  orphans: Optional[list] = None,
                  exclude_paths: Optional[list] = None) -> list[MigPackage]:
    """Üretilecek paketleri import SIRASIYLA listeler.

    İçeriği olmayan klasörler için paket üretilmez — onlar zaten iskelet
    paketinde var. `max_per_package` büyük klasörleri parçalara böler; hem
    lcm_cli'yi yormamak hem de hedefe tek tek import ederken nerede kalındığını
    görebilmek için.

    `include_schedules` açıkken klasördeki raporların zamanlanmış örnekleri de
    aynı pakete yazılır. Bunların SI_ID'leri ağaç okumasında ayrıca toplanır;
    çünkü bir zamanlamanın ebeveyni KLASÖR DEĞİL, raporun kendisidir — klasör
    sorgusuyla asla gelmezler.

    `folders_only` (varsayılan KAPALI): HİÇ İÇERİK GÖNDERME — yalnız
    klasörler, üzerlerindeki yetkiler ve o yetkide adı geçen kullanıcı/
    gruplar. Boş ara klasörler de pakete girer (girmezlerse ağaçta delik
    kalır ve altındaki klasör `Parent Id referenced does not exist` alır).
    Kullanıcının tarifi: "önce klasör ve klasörlerdeki yetkiler ile ama
    tamamen içeriksiz olarak gönder, sonra içerikleri göndeririz."
    Bu kipte `exportDependencies=false` ZORLANIR (bkz. `_write_direct_props`);
    yoksa universe, bağlantı ve zamanlanmış örnekler id'leri sorguda olmasa
    bile gelir ve seçenek sessizce yalan söyler.

    `family_only` (varsayılan AÇIK): iskelet yalnız **seçilen klasör
    ailesini** kapsar — seçilenler, altları ve hedefte yerlerini bulmaları
    için gereken ataları. Kapatılırsa iskelete CMS'in tüm ağacı girer (eski
    davranış). Ölçüldü (saha, 17.12.2026): kullanıcı yalnız bir klasör
    seçmişken iskelete **746 klasör** giriyordu, çünkü seçim yalnız içerik
    paketlerine uygulanıyordu. Kullanıcının hiç seçmediği `~WebIntelligence`
    ve kişisel klasörler işin içinde görünüyordu.

    `root` verilirse yalnız o klasör ve altı paketlenir. Gerçek bir göçte bu
    neredeyse her zaman gerekir: CMS'te `Probes`, `Workflow Assistant`,
    `Monitoring`, `Temporary Storage` gibi taşınmaması gereken sistem
    klasörleri vardır ve kullanıcı içeriği genelde tek bir kökün altındadır.
    """
    kapsam = [f for f in folders
              if not root or f.path == root or f.path.startswith(root + "/")]
    atlanan: list[tuple[str, str, str]] = []
    if skip_system:
        tutulan = []
        for f in kapsam:
            sebep = _skip_reason(f.path, f.kinds)
            if sebep and f.obj_ids:
                dokum = ", ".join("%s×%d" % (k, n)
                                  for k, n in sorted(f.kinds.items()))
                atlanan.append((f.path, sebep, dokum))
            elif sebep:
                pass                      # boş sistem klasörü: sessizce atla
            else:
                tutulan.append(f)
        kapsam = tutulan
    pkgs: list[MigPackage] = []
    n = 0
    dusen_id: set = set()      # iskelete alınamayan klasörler
    if folders_only:
        # Bu kipin paketleri İSKELETİN TA KENDİSİDİR; aile kapanışı
        # (seçilenler + altları + ATALARI) olmadan hedefte üst klasör
        # bulunmaz ve her şey "Parent Id referenced does not exist" alır.
        # Kullanıcı "iskeletsiz" demiş olsa bile burada kapatılamaz.
        skeleton = True
    # DİKKAT: `sel` İSKELETTEN ÖNCE hesaplanır. Eskiden sonra hesaplanıyordu
    # ve iskelet kullanıcının seçimini HİÇ DİNLEMİYORDU: "yalnız Ar-Ge'yi
    # seç" denmiş olsa bile iskelete CMS'in tamamı giriyordu. sahada bu
    # 746 klasör demekti; kullanıcı hiç seçmediği `~WebIntelligence`
    # klasörlerini işin içinde görüyordu (17.12.2026).
    sel = set(only_paths) if only_paths else None
    if skeleton:
        # `root` verilince iskelet, kapsamdaki klasörlerin ID'leriyle kurulur.
        #
        # ÖNCE `SI_ANCESTOR IN (kökId)` kullanılıyordu ve ÇALIŞMIYORDU: bir
        # klasör kendi atası değildir, dolayısıyla alt klasörü olmayan bir kök
        # için sorgu BOŞ dönüyordu. Canlıda ölçüldü (15.12.2026): `IQ Lab`
        # (alt klasörsüz) için "Query did not return any results." → iskelet
        # paketi hiç üretilmedi. `SI_ID IN (...)` kökün kendisini de kapsar ve
        # zaten bu sistemde güvenilirliği kanıtlanmış tek biçimdir.
        #
        # İKİNCİ ÖLÇÜM (saha, 17.12.2026): kök VERİLMEYİNCE sorgu
        # ``SI_KIND='Folder'`` oluyordu ve bu İKİ ayrı şeyi bozuyordu:
        #   1. Kullanıcının elediği sistem klasörlerini (LCM, Monitoring,
        #      Inboxes, Report Samples…) yine de promote ediyordu — ekranda
        #      "1328 nesne" yazarken işe 1167 nesne gidiyordu, sayı tutmuyordu.
        #   2. ``FavoritesFolder`` ebeveynleri sorguya girmediği için
        #      altlarındaki klasörler yetim kalıyordu.
        # Artık her iki durumda da PLANDAKİ klasörlerin ID'si kullanılıyor.
        # Seçim varsa iskelet SEÇİLENLER + ALTLARI + ATALARI kadardır.
        # Atalar şart: hedefte `Kurum/Arge` yoksa altındaki
        # klasör "Parent Id referenced does not exist" verir.
        if sel and family_only:
            yol_map = {f.path: f for f in folders}
            gerekli: set = set()
            for f in kapsam:
                if not any(f.path == y or f.path.startswith(y + "/")
                           for y in sel):
                    continue
                gerekli.add(f.folder_id)
                yol = f.path
                while "/" in yol:
                    yol = yol.rsplit("/", 1)[0]
                    ata = yol_map.get(yol)
                    if ata is not None:
                        gerekli.add(ata.folder_id)
            iskelet_taban = [f for f in kapsam if f.folder_id in gerekli]
        else:
            iskelet_taban = kapsam
        tutulan_id = {f.folder_id for f in kapsam}
        elenen_id = {f.folder_id for f in folders
                     if f.folder_id not in tutulan_id
                     and (not root or f.path == root
                          or f.path.startswith(root + "/"))}
        iskelet_f, dusen = agac_kapanisi(iskelet_taban, elenen_id)
        for f in dusen:
            # İçeriği olanları BURADA yazma: aşağıdaki içerik döngüsü onları
            # "içeriği hedefe gönderilemez" diye, daha yararlı bir cümleyle
            # bildiriyor. İki kez listelemek kullanıcıyı yanıltır.
            if f.obj_ids:
                continue
            atlanan.append((
                f.path,
                "ebeveyni pakete girmiyor (kişisel/sistem klasörü altında) — "
                "iskelete alınamaz, yoksa 'Parent Id referenced does not "
                "exist' verir",
                "boş"))
        dusen_id = {f.folder_id for f in dusen}
        kapsam_id = [f.folder_id for f in iskelet_f]
        if kapsam_id:
            q = build_id_query(kapsam_id)
        else:
            q = ("SELECT * FROM CI_INFOOBJECTS WHERE SI_KIND='Folder' "
                 "AND SI_INSTANCE=0")
        # YALNIZ-KLASÖR kipinde ayrı bir iskelet paketi ÜRETİLMEZ: o kipin
        # paketleri zaten iskeletin ta kendisidir, sadece gruplara bölünmüş
        # hâli. İkisi birden üretilirse aynı klasörler iki kez gönderilir.
        if not folders_only:
            pkgs.append(MigPackage(
                order=0, kind="iskelet",
                label=("İskelet — klasör ağacı, gruplar, erişim seviyeleri, "
                       "yetkiler"),
                filename="00_iskelet.lcmbiar", query=q,
                expected=len(kapsam_id) or len(kapsam)))

    haric = set(exclude_paths or ())

    # ---------------------------------------- YALNIZ KLASÖRLER (içerik yok)
    if folders_only:
        # SEVİYE SEVİYE: bir işte YALNIZ AYNI DERİNLİKTEKİ klasörler olur.
        # Önce en üst klasörler gider; o iş bitince bir alt seviye. Böylece
        # her klasörün babası, kendisinden ÖNCEKİ bir işte hedefe yazılmış
        # olur — sıra işler arasında garanti edilir, lcm_cli'nin iş içindeki
        # kendi sırasına güvenilmez. (Kullanıcının baştan beri söylediği
        # kural: her şey sırasıyla.) `max_per_package=1` klasör başına tek iş
        # demektir.
        #
        # İçinde içerik olan SİSTEM klasörleri de burada elenir: normal göçte
        # "içerik kazanır" kuralı onları tutar, ama bu kipte içerik zaten
        # gönderilmiyor. Ölçüldü (saha 17.12.2026 16:15): kutu kapalıyken
        # pakete LCM, Promotion Jobs, Temporary Storage, Auditing girmişti.
        taban = iskelet_f
        if skip_system:
            taban = [f for f in taban if not system_reason(f.path)]
        sirali = sorted(taban, key=lambda x: (x.depth, x.path))
        boyut = max_per_package if max_per_package > 0 else 1000
        boyut = max(1, min(boyut, 1000))        # lcm_cli tavanı 1000
        seviyeler: dict = {}
        for f in sirali:
            seviyeler.setdefault(f.depth, []).append(f)
        for derinlik in sorted(seviyeler):
            uyeler = seviyeler[derinlik]
            parcalar = [uyeler[i:i + boyut]
                        for i in range(0, len(uyeler), boyut)]
            for pi, grup in enumerate(parcalar, 1):
                n += 1
                if len(grup) == 1:
                    ne = grup[0].path
                else:
                    ne = "%d klasör" % len(grup)
                pkgs.append(MigPackage(
                    order=n, kind="klasor_yalniz",
                    label=("Klasör + yetki (içerik yok) · seviye %d%s · %s"
                           % (derinlik + 1,
                              (" · parça %d/%d" % (pi, len(parcalar))
                               if len(parcalar) > 1 else ""), ne)),
                    # 5 hane: 1000+ işte `1000_` adı `999_`den önce
                    # sıralanmasın (geri yüklemede ebeveyn-önce sırası).
                    filename=f"{n:05d}_klasorler_s{derinlik + 1}_{pi}.lcmbiar",
                    query=build_id_query([f.folder_id for f in grup]),
                    folder_id=grup[0].folder_id if len(grup) == 1 else 0,
                    expected=len(grup)))
        if not pkgs:
            atlanan.append(("(seçim)", "seçilen kapsamda hiç klasör yok",
                            "boş"))
        return _sonuclandir(pkgs, atlanan)

    # Ebeveyn önce: yol derinliğine, sonra alfabetik
    for f in sorted(kapsam, key=lambda x: (x.depth, x.path)):
        if not f.obj_ids:
            continue
        # İskelete alınamayan klasörün İÇERİĞİ de gönderilemez: hedefte
        # yeri yoktur, lcm_cli "Parent Id referenced does not exist" verir.
        # Sessizce düşmesin — atlananlar listesine adıyla ve sayısıyla
        # girsin ki plan ekranında ve raporda görünsün.
        if f.folder_id in dusen_id:
            atlanan.append((
                f.path,
                "iskelete alınamadı (kişisel/sistem klasörü altında) — "
                "içeriği hedefe gönderilemez, ayrıca taşınmalı",
                ", ".join("%s×%d" % (k, n2) for k, n2 in sorted(f.kinds.items()))
                or "boş"))
            continue
        if sel is not None and f.path not in sel:
            continue
        if f.path in haric:
            continue
        ids = list(f.obj_ids)
        if include_schedules:
            ids += list(f.inst_ids)
        chunks = [ids[i:i + max_per_package]
                  for i in range(0, len(ids), max_per_package)]
        for ci, chunk in enumerate(chunks, 1):
            n += 1
            suffix = f"_p{ci}" if len(chunks) > 1 else ""
            base = _sanitize_name(f.path.replace("/", "__"))
            pkgs.append(MigPackage(
                order=n, kind="klasor",
                label=f.path + (f"  (parça {ci}/{len(chunks)})"
                                if len(chunks) > 1 else ""),
                filename=f"{n:02d}_{base}{suffix}.lcmbiar",
                query=build_id_query(chunk),
                folder_id=f.folder_id, expected=len(chunk),
                system_reason=system_reason(f.path) or "",
                folder_kind=f.folder_kind))
    # KOKSUZ NESNELER: ebeveyni bilinen bir klasör olmayanlar. Klasör
    # paketlerine giremezler. İçlerinde gerçek içerik varsa ayrı bir pakete
    # alınır (kural: hiçbir rapor kaçmasın); yoksa yalnız rapora yazılır.
    if orphans and not root:
        icerikli = [o for o in orphans if o[2] in CONTENT_KINDS]
        dokum_s = _tur_dokumu(orphans)
        if icerikli:
            # YALNIZ İÇERİK gider. Ölçüldü (saha, 18.12.2026): sorguya
            # köksüzlerin HEPSİ giriyordu ve plan hedefe `LCMJob`,
            # `LandscapeConnection`, `LicenseRestriction×2` gönderecekti —
            # kaynağın lisans kısıtı yeni sunucuya `forceOverride` ile
            # yazılacak bir şey değil. Dışarıda kalanlar notta adıyla durur.
            disarida = [o for o in orphans if o[2] not in CONTENT_KINDS]
            not_ = ("Bu nesnelerin ebeveyni bir klasör değil, bu yüzden "
                    "hiçbir klasör paketine girmiyorlar. Gerçek içerik "
                    "oldukları için ayrı paketlendiler: "
                    + _tur_dokumu(icerikli))
            if disarida:
                not_ += (". İçerik OLMAYAN %d köksüz nesne gönderilmiyor "
                         "(sistem nesnesi): %s"
                         % (len(disarida), _tur_dokumu(disarida)))
            n += 1
            pkgs.append(MigPackage(
                order=n, kind="koksuz",
                label="Köksüz nesneler — ebeveyni klasör değil (%s)"
                      % _tur_dokumu(icerikli),
                filename="%02d_koksuz.lcmbiar" % n,
                query=build_id_query([o[0] for o in icerikli]),
                expected=len(icerikli),
                note=not_))
        else:
            pkgs.append(MigPackage(
                order=-1, kind="koksuz_bilgi", label="", filename="", query="",
                status="atlandi",
                note="%d nesnenin ebeveyni bir klasör değil (%s). Hiçbiri "
                     "içerik türü olmadığı için paketlenmedi."
                     % (len(orphans), dokum_s)))
    return _sonuclandir(pkgs, atlanan)


def etkilenen_paketler(gitmeyen: list, bekleyen: list,
                       folder_paths: Optional[dict] = None) -> tuple[list, list]:
    """Taşınamayan KLASÖRLER yüzünden yerini bulamayacak paketler.

    Neden var — saha, 17.12.2026: iskelet 1167 nesnenin 1159'unu taşıdı,
    8'i düştü ve kod kalan **49 paketin tamamını** iptal etti. Oysa düşen
    8'in 6'sı kişisel klasör, 2'si hedefte zaten duran örnek klasörüydü;
    49 paketin hiçbiri onların altında değildi.

    Doğru kural: bir klasör taşınamadıysa yalnız **o klasörün altındaki**
    paketler etkilenir. Ötekiler gönderilmeye devam eder.
    """
    yollar: list[str] = []
    for n in gitmeyen:
        # DİKKAT: `hafif` bakılmaz. "Hedefte aynı adla var" (Report Samples)
        # iş için zararsızdır — klasör orada durur — ama ALTINDAKİ içerik
        # yine de gidemez: hedefteki klasörün CUID'i başkadır, rapor kendi
        # kaynak ebeveynini arar ve bulamaz. Bu yüzden o paketler de atlanır.
        if n.tur.strip().lower() != "folder":
            continue
        try:
            fid = int(str(n.nesne_id).strip())
        except (TypeError, ValueError):
            continue
        yol = (folder_paths or {}).get(fid)
        if yol:
            yollar.append(yol)
    etkilenen = [p for p in bekleyen
                 if any(p.label == y or p.label.startswith(y + "/")
                        for y in yollar)]
    return etkilenen, yollar


def agac_kapanisi(secili: list, dislanan_id) -> tuple[list, list]:
    """Seçililerden **ebeveyn zinciri de seçili** olanları ayırır.

    Neden var — saha, 17.12.2026, ölçüldü: iskelet paketi
    ``SI_KIND='Folder'`` ile kuruluyordu. Kullanıcıların kişisel klasörünün
    SI_KIND'i ``Folder`` DEĞİL, ``FavoritesFolder``. Sorgu çocuğu alıyor,
    ebeveyni almıyordu; lcm_cli de her biri için
    ``Failure : Parent Id referenced does not exist.`` yazıyordu.
    1167 nesnelik işte 8 hatanın 6'sı buydu (``~WebIntelligence`` ×5 ve bir
    kullanıcının kişisel klasörü). Pakette tek bir ``FavoritesFolder``
    satırı yoktu — sayıldı, sıfır.

    Kural basit ve kanıtlanabilir: **ELEME yüzünden dışarıda kalan bir
    klasörün altı da pakete girmez.** `dislanan_id` yalnız elenen klasörleri
    taşır; KAPSAM DIŞI kalanları (kullanıcı bir kök klasör seçtiyse onun
    üstündekileri) taşımaz — onlar hedefte zaten durur, kapsamın tepesi
    düşmemelidir.

    Düşenler çağırana bildirilir — sessizce yutulmazlar.
    """
    dislanan = set(dislanan_id or ())
    kalan = {f.folder_id: f for f in secili}
    dusen: list = []
    while True:
        at = [fid for fid, f in kalan.items() if f.parent_id in dislanan]
        if not at:
            break
        for fid in at:
            dusen.append(kalan.pop(fid))
            dislanan.add(fid)       # çocuğun çocuğu da düşsün
    return [f for f in secili if f.folder_id in kalan], dusen


def build_id_query(ids: list[int]) -> str:
    """Klasörün doğrudan nesnelerini TAM olarak getiren sorgu.

    Neden `SI_ID IN (...)` ve başka bir şey değil — hepsi 15.12.2026'da
    laboratuvarda denendi:

    ======================================  ==========================
    sorgu                                   sonuç (12 nesneli klasör)
    ======================================  ==========================
    ``SI_PARENT_ID=5434``                   0 nesne (sessiz başarısızlık)
    ``SI_PARENT_ID IN (5434)``              0 nesne
    ``SI_ANCESTOR IN (5434)``               37 nesne (alt klasörler dahil)
    ``SI_ANCESTOR IN (5434)`` + CUID süzgeci  37 nesne (süzgeç yok sayıldı)
    ``SI_ID IN (5437,5441,…)``              **12 nesne — doğru**
    ======================================  ==========================
    """
    return ("SELECT * FROM CI_INFOOBJECTS WHERE SI_ID IN ("
            + ",".join(str(i) for i in ids) + ")")


# ------------------------------------------------------------- çalıştırma
def _write_props(cms: str, user: str, password: str, auth: str,
                 outfile: str, log_file: str, pkg: MigPackage,
                 tmpdir: str, run_id: str = "",
                 options: Optional[ContentOptions] = None) -> str:
    """lcm_cli properties dosyası yazar; yolu döndürür.

    Parola bu dosyada DURMAK ZORUNDA (lcm_cli başka yoldan almıyor). Bu yüzden
    dosya çıktı klasörüne değil geçici bir yere yazılır ve kullanımdan hemen
    sonra silinir.
    """
    e = _esc_prop
    lines = [
        "action=export",
        f"exportLocation={e(outfile.replace(os.sep, '/'))}",
        f"LCM_CMS={e(cms)}",
        f"LCM_userName={e(user)}",
        f"LCM_password={e(password)}",
        f"LCM_authentication={e(auth)}",
        f"Source_CMS={e(cms)}",
        f"Source_userName={e(user)}",
        f"Source_password={e(password)}",
        f"Source_authentication={e(auth)}",
        "exportQueriesTotal=1",
        f"exportQuery1={e(pkg.query)}",
        # İŞ ADI BENZERSİZ OLMALI. Promotion job'ları CMS'te
        # "LCM/Promotion Jobs" altında kalıcı nesne olarak birikir ve BO aynı
        # ad + tür ikilisine izin VERMEZ. Sabit "GOC_01" kullanıldığında ilk
        # çalıştırma başarılı oluyor, İKİNCİSİ (çıktı klasörü farklı olsa
        # bile) şu hatayla düşüyordu — canlıda ölçüldü (15.12.2026):
        #
        #   The resources were not exported to the LCMBIAR file. (PRS 00029)
        #   Could not commit object 'GOC_01' because another object with the
        #   same name and type already exists under object 'Promotion Jobs'.
        #   (FWB 00026)
        #
        # Üstelik lcm_cli loga önce iyimser biçimde "Job has been created."
        # yazıyor; hata YALNIZ stdout'a gidiyor, bu yüzden log kesik görünüyor.
        f"jobName=GOC_{pkg.order:02d}" + (f"_{run_id}" if run_id else ""),
        f"logFileName={e(log_file.replace(os.sep, '/'))}",
        "consolelog=true",
    ]
    # İskelette bağımlılık istemiyoruz: amaç yapı + yetki, içerik değil.
    # Öteki bayrakların hepsini kullanıcı tek tek seçer (ContentOptions).
    secenek = options or ContentOptions()
    # İÇERİK YOK kipleri: iskelet ve yalnız-klasör paketlerinde bağımlılık
    # zorla kapalı — amaç yapı ve yetki, içerik değil.
    # Dosyalı dışa aktarımda hedefe YAZILMAZ (yalnız LCMBIAR üretilir), o
    # yüzden burada Override/forceOverride'ın bir anlamı yok; geri yüklerken
    # kullanıcı kendi seçer.
    iceriksiz = pkg.kind in ("iskelet", "klasor_yalniz")
    lines += secenek.export_lines(
        dependencies=False if iceriksiz else None)
    path = os.path.join(tmpdir, f"goc_{pkg.order:02d}.properties")
    with open(path, "w", encoding="latin-1") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _state_path(outdir: str) -> str:
    return os.path.join(outdir, "_durum.json")


def _load_state(outdir: str) -> dict:
    """Durum kaydını okur. Dosya yoksa `{}`; VAR AMA OKUNAMIYORSA
    `{"bozuk": True}` — çağıran bunu kullanıcıya söyler, sessizce "kayıt
    yok" saymaz."""
    try:
        with open(_state_path(outdir), encoding="utf-8") as f:
            veri = json.load(f)
    except OSError:
        return {}
    except ValueError:
        return {"bozuk": True}
    return veri if isinstance(veri, dict) else {"bozuk": True}


VARSAYILAN_CMS_PORTU = "6400"


def _cms_adresi(adres: str) -> str:
    """`sunucu[:port]` → karşılaştırılabilir biçim (küçük harf, port yazılı)."""
    a = (adres or "").strip().lower()
    if not a:
        return ""
    return a if ":" in a else a + ":" + VARSAYILAN_CMS_PORTU


def ayni_sistem_mi(kaynak: str, hedef: str) -> bool:
    """İki CMS adresi aynı sistemi mi gösteriyor?

    `srv`, `SRV:6400` ve ` srv:6400 ` aynıdır. Boş adres hiçbir şeye eşit
    değildir. Yalnız yazım karşılaştırılır; ad çözümlemesi yapılmaz (bir
    sunucunun IP'si ile adı farklı sayılır — o durumu yakalamak ağ sorgusu
    gerektirir ve yanlış alarm üretir).
    """
    k, h = _cms_adresi(kaynak), _cms_adresi(hedef)
    return bool(k) and k == h


def durum_baska_sisteme_mi_ait(state: dict, kaynak: str = "",
                               hedef: str = "") -> str:
    """Diskteki durum kaydı BAŞKA bir kaynak/hedef için mi tutulmuş?

    Öyleyse sebebini (insan okuyacak cümle), değilse boş metin döndürür.

    Neden var (kod denetimi, 18.12.2026 — yeniden üretilerek doğrulandı):
    durum yalnız paket dosya adına göre tutuluyordu. Aynı kayıt klasörüyle
    önce TEST hedefine, sonra CANLI hedefe göç başlatılınca ikinci koşu her
    işi "ATLANDI (daha önce taşındı)" diye geçti, lcm_cli'yi BİR KEZ BİLE
    çağırmadı ve "3 paket hedefe taşındı" dedi. Canlı sistem boş kaldı.

    Eski sürümlerin yazdığı kayıtta kaynak/hedef alanı YOKTUR; o kayıt
    eskisi gibi kabul edilir (süren bir göçün devamı bozulmasın).
    """
    def _ayni(a: str, b: str) -> bool:
        return _cms_adresi(a) == _cms_adresi(b)
    # DOSYALI DIŞA AKTARIMIN kaydı doğrudan göçün kaydı SAYILMAZ. İkisi de
    # aynı `_durum.json` adını kullanır ama "tamam" birinde "LCMBIAR diske
    # yazıldı", ötekinde "hedefe taşındı" demektir. Aynı klasöre önce paket
    # indirilip sonra doğrudan göç başlatılırsa her iş atlanırdı. Eski
    # kayıtta kip alanı yok; dışa aktarım kaydı dosya boyutundan tanınır
    # (doğrudan göç boyutu her zaman 0 yazar).
    if hedef:
        kip = state.get("kip")
        paketler = (state.get("paketler") or {}).values()
        if kip == "dosya" or (not kip and any(
                (b.get("durum") == "tamam" and (b.get("boyut") or 0) > 0)
                for b in paketler)):
            return ("bu klasördeki kayıt bir LCMBIAR İNDİRME işine ait, "
                    "hedefe taşıma işine değil")
    eski_k, eski_h = state.get("kaynak"), state.get("hedef")
    if hedef and eski_h and not _ayni(eski_h, hedef):
        return "bu klasördeki kayıt başka bir HEDEFE ait (%s)" % eski_h
    if kaynak and eski_k and not _ayni(eski_k, kaynak):
        return "bu klasördeki kayıt başka bir KAYNAĞA ait (%s)" % eski_k
    return ""


def _save_state(outdir: str, pkgs: list[MigPackage], kaynak: str = "",
                hedef: str = "") -> None:
    data = {"guncellendi": time.strftime("%Y-%m-%d %H:%M:%S"),
            # Kayıt HANGİ sistemler için tutuldu. Yalnız sunucu adı; parola
            # ya da kullanıcı adı ASLA yazılmaz.
            "kaynak": kaynak, "hedef": hedef,
            "kip": "dogrudan" if hedef else "dosya",
            # "beklenen" geri yükleme tarafı için de yazılıyor: paketleri
            # hedefe basan modül kullanıcıya dosya adını değil CMS yolunu ve
            # nesne sayısını göstersin diye (cms_restore.scan_packages).
            "paketler": {p.filename: {"durum": p.status, "boyut": p.size,
                                      "saniye": round(p.seconds, 1),
                                      "etiket": p.label, "beklenen": p.expected,
                                      "not": p.note}
                         for p in pkgs}}
    lcm_run.atomik_yaz(
        _state_path(outdir),
        lambda f: json.dump(data, f, ensure_ascii=False, indent=2))


def run_export(cms: str, user: str, password: str, auth: str, outdir: str,
               packages: list[MigPackage], resume: bool = True,
               timeout_s: int = 3600,
               options: Optional[ContentOptions] = None,
               progress: Optional[Callable[[int, int, str], None]] = None,
               log: Optional[Callable[[str], None]] = None,
               cancel: Optional[Callable[[], bool]] = None) -> MigResult:
    """Paketleri sırayla üretir. Tek başlatma, kaldığı yerden devam.

    `resume=True` ise önceki çalışmada üretilmiş ve hâlâ diskte duran paketler
    atlanır — kesilen bir göç baştan başlamaz.
    """
    res = MigResult(outdir=outdir, packages=packages)
    # Plan HER ZAMAN diske yazılır: iş saatler sürebiliyor, sonradan "ne
    # indirilecekti?" sorusunun cevabı çıktı klasöründe dursun. Arayüz bunu
    # ayrıca onaya sunar; konsol tarafında kayıt bu dosyadır.
    try:
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "GOC-PLANI.md"), "w",
                  encoding="utf-8") as _f:
            _f.write(plan_markdown(packages))
    except OSError:
        pass                      # plan yazılamadıysa iş yine de sürsün

    lcm = find_lcm_cli()
    if not lcm:
        res.message = lcm_environment_status()[1]
        return res
    os.makedirs(outdir, exist_ok=True)
    logs_dir = os.path.join(outdir, "_loglar")
    os.makedirs(logs_dir, exist_ok=True)

    lcm_run.eski_gecici_klasorleri_sil()     # önceki çökmenin artıkları
    tmpdir = tempfile.mkdtemp(prefix="gocprops_")

    # lcm_cli iş bitince LCMBIAR parolası sorar; cevapsız kalırsa asılır.
    stdin_file = os.path.join(tmpdir, "stdin.txt")
    with open(stdin_file, "w", encoding="ascii") as f:
        f.write("\n\n")

    state = _load_state(outdir) if resume else {}
    prev = state.get("paketler", {})
    # "atlanan" sözde-paket yalnız rapora bilgi taşır; iş listesinde yeri yok.
    isler = [p for p in packages
             if p.kind not in ("atlanan", "koksuz_bilgi")]
    # Her çalıştırma kendi kimliğini alır; iş adları böyle benzersiz kalır.
    run_id = time.strftime("%m%d_%H%M%S")
    total = len(isler)

    try:
        for i, pkg in enumerate(isler, 1):
            if cancel and cancel():
                for rest in isler[i - 1:]:
                    if rest.status == "bekliyor":
                        rest.status = "iptal"
                if log:
                    log("Kullanıcı iptal etti; kalanlar 'iptal' olarak işaretlendi.")
                break

            outfile = os.path.join(outdir, pkg.filename)
            if (resume and prev.get(pkg.filename, {}).get("durum") == "tamam"
                    and os.path.exists(outfile) and os.path.getsize(outfile) > 0):
                pkg.status = "tamam"
                pkg.size = os.path.getsize(outfile)
                pkg.note = "önceki çalışmadan devralındı"
                if log:
                    log(f"[{i}/{total}] ATLANDI (zaten var): {pkg.label}")
                if progress:
                    progress(i, total, pkg.label)
                continue

            if log:
                log(f"[{i}/{total}] {pkg.label}  →  {pkg.filename}"
                    + (f"  ({pkg.expected} nesne)" if pkg.expected else ""))
            log_file = os.path.join(logs_dir, pkg.filename + ".log")
            props = _write_props(cms, user, password, auth, outfile,
                                 log_file, pkg, tmpdir, run_id, options)
            t0 = time.monotonic()
            try:
                calisma = lcm_run.calistir(lcm, props, stdin_file, timeout_s,
                                           cancel)
            finally:
                try:
                    os.remove(props)      # parolalı dosyayı HEMEN sil
                except OSError:
                    pass
            pkg.seconds = time.monotonic() - t0
            stdout, code = calisma.stdout, calisma.code
            iptal_edildi = calisma.iptal
            if calisma.zaman_asimi:
                pkg.note = f"zaman aşımı ({timeout_s} sn)"
            elif calisma.hata:
                pkg.note = calisma.hata

            if iptal_edildi:
                # YARIM DOSYAYI SİL. Devam etme denetimi yalnız "dosya var ve
                # boyutu > 0" diye bakıyor; yarım kalmış bir paket bırakılırsa
                # sonraki çalıştırma onu TAMAMLANMIŞ sayar ve o klasör
                # sessizce eksik göç eder.
                try:
                    if os.path.exists(outfile):
                        os.remove(outfile)
                except OSError:
                    pass
                pkg.status = "iptal"
                pkg.note = "kullanıcı durdurdu — yarım dosya silindi"
                if log:
                    log("   durduruldu — yarım paket silindi")
            elif os.path.exists(outfile) and os.path.getsize(outfile) > 0:
                pkg.status = "tamam"
                pkg.size = os.path.getsize(outfile)
                if log:
                    log(f"   tamam — {pkg.size:,} bayt, {pkg.seconds:.0f} sn"
                        .replace(",", "."))
            else:
                pkg.status = "hata"
                if not pkg.note:
                    pkg.note = _diagnose(log_file, stdout, code)
                if log:
                    log(f"   HATA: {pkg.note}")
            _save_state(outdir, packages)
            write_report(outdir, packages, options)     # iş sürerken de
            if progress:
                progress(i, total, pkg.label)
    finally:
        # Klasör İÇİNDEKİLERLE silinir: iş Ctrl+C ile kesilse bile parolalı
        # .properties dosyası diskte kalmaz (kod denetimi Y1).
        shutil.rmtree(tmpdir, ignore_errors=True)

    _save_state(outdir, packages)
    res.report_path = write_report(outdir, packages, options)
    res.ok = res.done > 0 and res.failed == 0
    res.message = (f"{res.done} paket üretildi"
                   + (f", {res.failed} hata" if res.failed else "")
                   + (f", {res.pending} yarıda kaldı" if res.pending else "") + ".")
    return res


def _write_direct_props(kaynak: tuple, hedef: tuple, is_cms: tuple,
                        pkg: MigPackage, log_file: str, result_file: str,
                        tmpdir: str, run_id: str, overwrite: bool,
                        options: Optional[ContentOptions] = None) -> str:
    """Doğrudan (dosyasız) göç için lcm_cli properties dosyası yazar.

    `kaynak`, `hedef`, `is_cms` üçlüleri ``(cms, user, password, auth)``.

    Dosyalı yoldan tek farkı ``exportLocation``/``importLocation``ın HİÇ
    OLMAMASI: ikisi de verilmezse lcm_cli nesneleri kaynaktan okuyup doğrudan
    hedefe yazar, diskte LCMBIAR oluşmaz.

    Parola bu dosyada durmak zorunda (lcm_cli başka yoldan almıyor); bu yüzden
    dosya geçici klasöre yazılır ve kullanımdan hemen sonra silinir.
    """
    e = _esc_prop
    kc, ku, kp, ka = kaynak
    hc, hu, hp, ha = hedef
    jc, ju, jp, ja = is_cms
    lines = [
        "action=promote",
        # LCM_* = promotion job'ın OLUŞACAĞI sistem. Dosyalı dışa aktarımda
        # bu kaynaktı; doğrudan göçte varsayılan HEDEFTİR, çünkü gerçek bir
        # yükseltmede lcm_cli yeni sürümün sunucusunda bulunur ve SAP alt
        # sürümden üst sürüme göçü üst sürümün Promotion Management'ı ile
        # yapar. Çağıran bunu değiştirebilir.
        f"LCM_CMS={e(jc)}",
        f"LCM_userName={e(ju)}",
        f"LCM_password={e(jp)}",
        f"LCM_authentication={e(ja)}",
        f"Source_CMS={e(kc)}",
        f"Source_userName={e(ku)}",
        f"Source_password={e(kp)}",
        f"Source_authentication={e(ka)}",
        f"Destination_CMS={e(hc)}",
        f"Destination_userName={e(hu)}",
        f"Destination_password={e(hp)}",
        f"Destination_authentication={e(ha)}",
        "exportQueriesTotal=1",
        f"exportQuery1={e(pkg.query)}",
        # İş adı benzersiz olmalı; aynı ad ikinci kez FWB 00026 ile düşer.
        f"jobName=GOCD_{pkg.order:02d}" + (f"_{run_id}" if run_id else ""),
        f"logFileName={e(log_file.replace(os.sep, '/'))}",
        f"resultFileName={e(result_file.replace(os.sep, '/'))}",
        "consolelog=true",
        "renameObjects=false",          # adlar korunsun, "Rapor (1)" olmasın
        "Override=%s" % ("true" if overwrite else "false"),
    ]
    secenek = options or ContentOptions()
    # İÇERİK YOK kipleri: iskelet ve yalnız-klasör paketlerinde bağımlılık
    # zorla kapalı — amaç yapı ve yetki, içerik değil. Açık kalırsa universe,
    # bağlantı ve zamanlanmış örnekler id'leri sorguda olmasa bile gelir ve
    # "içerik yok" seçeneği sessizce yalan söyler.
    iceriksiz = pkg.kind in ("iskelet", "klasor_yalniz")
    lines += secenek.export_lines(
        dependencies=False if iceriksiz else None,
        # Kullanıcı "üzerine yaz"ı kapattıysa ad çakışmasında da ezmesin.
        force_override=None if overwrite else False)
    path = os.path.join(tmpdir, f"gocd_{pkg.order:02d}.properties")
    with open(path, "w", encoding="latin-1") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _onceki_gitmeyenler(taban: str):
    """Önceki koşuda KISMİ biten iş DEVRALINABİLİR mi?

    Devralınabiliyorsa gitmeyen nesnelerin listesini (hepsi kullanıcı/grup/
    erişim seviyesi), devralınamıyorsa ``None`` döndürür. ``None`` = "kanıt
    yetmiyor, işi yeniden gönder". Şüphede her zaman yeniden gönderilir:
    fazladan bir iş zaman kaybıdır, atlanan bir iş sessiz eksik göçtür.

    Devralınmayan durumlar:

    * sonuç dosyası yok ya da içinden nesne okunamıyor;
    * lcm_cli sorguyu 1000 nesnede KESMİŞ — kesilen nesnelerin dökümde izi
      olmaz, "gitmeyen" listesi boş ya da yalnız kullanıcı görünür;
    * dökümde gitmeyen nesne YOK (iş neden kısmi, açıklanamıyor);
    * gitmeyenlerden biri yetki/kimlik türü DEĞİL. "Hedefte aynı adla var"
      (FWB 00026) bir klasör için zararsızdır ama bir RAPOR için hedefteki
      eski içeriğin kaldığı anlamına gelir; o yüzden `hafif` değil, doğrudan
      tür listesi kullanılır.

    v2.5.1'de ilk üç denetim yoktu (kod denetiminde bulundu, 18.12.2026):
    ``all(n.hafif for n in [])`` boş listede True verdiği için kesilmiş bir
    iş "yalnız 0 kullanıcı gitmemişti" diye devralınabiliyordu.
    """
    from . import cms_restore as _geri
    result_file, log_file = taban + ".result", taban + ".log"
    if not os.path.isfile(result_file):
        return None
    try:
        with open(taban + ".stdout.txt", encoding="utf-8",
                  errors="replace") as f:
            stdout = f.read()
    except OSError:
        stdout = ""
    try:
        if _geri.kirpilma_var_mi(log_file, result_file, stdout):
            return None
        nesneler = _geri.nesne_sonuclari(log_file, result_file, stdout)
    except Exception:                                     # noqa: BLE001
        return None
    if not nesneler:
        return None
    gitmeyen = [n for n in nesneler if not n.ok]
    if not gitmeyen:
        return None
    if any((n.tur or "").strip().lower() not in _geri.GUVENLIK_TURLERI
           for n in gitmeyen):
        return None
    return gitmeyen


def run_direct(kaynak: tuple, hedef: tuple, workdir: str,
               packages: list[MigPackage], is_cms: Optional[tuple] = None,
               overwrite: bool = True, resume: bool = True,
               timeout_s: int = 7200, partial_ok: bool = True,
               allow_same: bool = False,
               options: Optional[ContentOptions] = None,
               folder_paths: Optional[dict] = None,
               progress: Optional[Callable[[int, int, str], None]] = None,
               log: Optional[Callable[[str], None]] = None,
               cancel: Optional[Callable[[], bool]] = None) -> MigResult:
    """Paketleri yerele indirmeden DOĞRUDAN hedef CMS'e taşır.

    `kaynak` ve `hedef`: ``(cms, user, password, auth)``. `is_cms` verilmezse
    promotion job hedef sistemde oluşturulur.

    `workdir` yalnız **kayıt** içindir: iş kayıtları, durum dosyası ve rapor
    oraya yazılır. LCMBIAR üretilmez — uygulamanın çalıştığı diskte rapor
    büyüklüğünde yer açılmaz. Bu yolun tüm sebebi budur.

    İskelet paketi düşerse kalanlara BAŞLANMAZ: klasör ağacı ve yetkiler
    kurulmadan içerik gönderilirse hedefte yapı ikiye bölünür ve toparlaması
    elle temizlik olur. Aynı kural geri yüklemede de geçerli.

    **"Partial Success" tek başına düşmek demek değildir** (saha, 17.12.2026).
    `selectUser=all` + `selectGroup=all` ACL'de adı geçen her kullanıcıyı ve
    grubu pakete sokar; hedefte AD kimliği kurulu değilse ya da önceden
    tanımlı erişim seviyesi zaten varsa lcm_cli o nesneleri atlayıp işi kısmen
    başarılı bitirir — klasör ağacı KURULMUŞ olmasına rağmen. Bu yüzden karar
    nesne dökümüne bakılarak verilir (`cms_restore.is_sonucu`): yapı/içerik
    nesnesi düştüyse durulur, yalnız yetki/kimlik nesnesi düştüyse devam
    edilir ve gitmeyenlerin hepsi log'a ve rapora yazılır. `partial_ok=False`
    eski katı davranışı geri getirir.
    """
    from . import cms_restore as _geri      # başarı tespiti orada ölçüldü

    res = MigResult(outdir=workdir, packages=packages)
    # KAYNAK = HEDEF KORUMASI. Hedef alanına kaynak sunucunun yazılması
    # (yapıştırma hatası) "üzerine yaz" açıkken kaynağın kendi üstüne
    # yazılması demektir. Bilerek yapılıyorsa (tek sunuculu laboratuvar)
    # çağıran `allow_same=True` verir; arayüz bunu kullanıcıya sorar.
    if not allow_same and ayni_sistem_mi(kaynak[0], hedef[0]):
        res.message = ("Kaynak ile hedef AYNI sistem (%s). Göç başlatılmadı. "
                       "Bilerek yapıyorsanız bunu açıkça onaylayın."
                       % hedef[0])
        return res
    if is_cms is None:
        is_cms = hedef
    try:
        os.makedirs(workdir, exist_ok=True)
        with open(os.path.join(workdir, "GOC-PLANI.md"), "w",
                  encoding="utf-8") as _f:
            _f.write(plan_markdown(packages))
    except OSError:
        pass

    lcm = find_lcm_cli()
    if not lcm:
        res.message = lcm_environment_status()[1]
        return res
    logs_dir = os.path.join(workdir, "_loglar_dogrudan")
    os.makedirs(logs_dir, exist_ok=True)

    lcm_run.eski_gecici_klasorleri_sil()     # önceki çökmenin artıkları
    tmpdir = tempfile.mkdtemp(prefix="gocdprops_")
    stdin_file = os.path.join(tmpdir, "stdin.txt")
    with open(stdin_file, "w", encoding="ascii") as f:
        f.write("\n\n")           # parola istemi gelirse asılmasın

    state = _load_state(workdir) if resume else {}
    bozuk = bool(state.get("bozuk"))
    baska = durum_baska_sisteme_mi_ait(state, kaynak[0], hedef[0])
    if baska:
        # Başka hedefe/kaynağa ait kayıt DEVRALINMAZ: her iş yeniden gider.
        state = {}
    prev = state.get("paketler", {})
    isler = [p for p in packages if p.kind not in ("atlanan", "koksuz_bilgi")]
    run_id = time.strftime("%m%d_%H%M%S")
    total = len(isler)
    if log:
        if bozuk:
            log("!!! DİKKAT: bu klasördeki durum kaydı (_durum.json) "
                "okunamadı. Hangi işlerin gittiği bilinmiyor — bütün işler "
                "baştan gönderilecek.")
        if baska:
            log("!!! DİKKAT: %s. Önceki kayıt DEVRALINMADI — bütün işler bu "
                "hedefe baştan gönderilecek." % baska)
        log(f"Doğrudan göç: {kaynak[0]}  →  {hedef[0]}")
        log(f"Promotion job'ı yürüten sistem: {is_cms[0]}")
        log("Yerele LCMBIAR YAZILMAYACAK; bu klasöre yalnız kayıt ve rapor "
            "düşecek: " + workdir)
        log("İçerik seçenekleri: " + (options or ContentOptions()).summary())

    try:
        for i, pkg in enumerate(isler, 1):
            if cancel and cancel():
                for rest in isler[i - 1:]:
                    if rest.status == "bekliyor":
                        rest.status = "iptal"
                if log:
                    log("Kullanıcı iptal etti; kalanlar 'iptal' işaretlendi.")
                break

            # Üst klasörü taşınamadığı için işaretlenmiş paket: denemeye
            # gerek yok, lcm_cli zaten "Parent Id ... does not exist" verir.
            if pkg.status == "atlandi":
                if log:
                    log(f"[{i}/{total}] ATLANDI: {pkg.label} — {pkg.note}")
                if progress:
                    progress(i, total, pkg.label)
                continue

            taban = os.path.join(logs_dir, "%02d" % pkg.order)
            log_file, result_file = taban + ".log", taban + ".result"
            onceki = prev.get(pkg.filename, {}).get("durum") if resume else ""
            if onceki == "tamam":
                pkg.status = "tamam"
                pkg.note = "önceki çalışmadan devralındı"
                if log:
                    log(f"[{i}/{total}] ATLANDI (daha önce taşındı): {pkg.label}")
                if progress:
                    progress(i, total, pkg.label)
                continue
            # KISMİ biten iş de devralınır — EĞER gitmeyenlerin hepsi
            # yetki/kimlik türündense (kullanıcı, grup, erişim seviyesi) ve iş
            # kesilmemişse. Kurallar `_onceki_gitmeyenler` içinde. Ölçüldü (saha 17-18.12.2026): 223 işin
            # 173'ü yalnız 2-5 kullanıcının `FWB 00026` hatası yüzünden
            # KISMİ bitti; içerikleri eksiksiz gitmişti. Eski kural yalnız
            # "tamam"ı atladığı için yeniden başlatma bu 173 işi (~6 saat)
            # baştan gönderecekti — ve aynı kullanıcı hatasını yine alacaktı.
            # Karar durum dosyasındaki söze değil DİSKTEKİ SONUÇ DOSYASINA
            # bakılarak verilir; dosya yoksa ya da bir klasör/rapor düşmüşse
            # iş yeniden gönderilir.
            if onceki == "kismi":
                eski_git = _onceki_gitmeyenler(taban)
                if eski_git:
                    pkg.status = "kismi"
                    pkg.gitmeyen = list(eski_git)
                    pkg.note = ("önceki çalışmadan devralındı — içerik "
                                "gitmişti, yalnız %d kullanıcı/grup gitmedi"
                                % len(eski_git))
                    if log:
                        log(f"[{i}/{total}] ATLANDI (daha önce taşındı; yalnız "
                            f"{len(eski_git)} kullanıcı/grup gitmemişti): "
                            f"{pkg.label}")
                    if progress:
                        progress(i, total, pkg.label)
                    continue

            if log:
                log(f"[{i}/{total}] {pkg.label}"
                    + (f"  ({pkg.expected} nesne)" if pkg.expected else ""))
            # ÖNCEKİ KOŞUNUN KAYITLARINI SİL. Ölçüldü (saha, 17.12.2026
            # 11:49): lcm_cli iş oluşturulamadığı için `.result` yazamadan
            # öldü; kod sabahki koşudan kalan dosyayı okuyup ekrana ONUN
            # 8 nesnesini bastı. Teşhis tamamen yanıltıcı oldu. Eski kanıt
            # yeni koşunun kanıtı gibi görünmemeli.
            for eski_dosya in (log_file, result_file, taban + ".stdout.txt"):
                try:
                    os.remove(eski_dosya)
                except OSError:
                    pass
            props = _write_direct_props(kaynak, hedef, is_cms, pkg, log_file,
                                        result_file, tmpdir, run_id, overwrite,
                                        options)
            t0 = time.monotonic()
            try:
                calisma = lcm_run.calistir(lcm, props, stdin_file, timeout_s,
                                           cancel)
            finally:
                try:
                    os.remove(props)      # parolalı dosyayı HEMEN sil
                except OSError:
                    pass
            pkg.seconds = time.monotonic() - t0
            stdout, code = calisma.stdout, calisma.code
            iptal_edildi = calisma.iptal
            if calisma.zaman_asimi:
                pkg.note = f"zaman aşımı ({timeout_s} sn)"
            elif calisma.hata:
                pkg.note = calisma.hata
            # KONSOL ÇIKTISINI DİSKE YAZ. lcm_cli nesne dökümünü çoğu kez
            # yalnız konsola basıyor; eskiden bu çıktı bellekte kalıp iş
            # bitince kayboluyordu. Hata incelemesinde en zengin kanıt budur.
            # Parola içermez: properties dosyasına yazılır, konsola değil.
            try:
                with open(taban + ".stdout.txt", "w", encoding="utf-8",
                          errors="replace") as _s:
                    _s.write(stdout or "")
            except OSError:
                pass

            if iptal_edildi:
                pkg.status = "iptal"
                pkg.note = "kullanıcı durdurdu"
                if log:
                    log("   durduruldu")
            else:
                # Başarı, DOSYA VARLIĞINDAN anlaşılamaz: burada dosya yok.
                # Ölçülmüş bitiş metinleri cms_restore'da; aynısı kullanılıyor.
                # Karar NESNE DÖKÜMÜNE bakılarak veriliyor: "Partial Success"
                # tek başına "göç başarısız" demek değildir.
                # Taşınamayan bir KLASÖR bütün göçü durdurmaz: yalnız
                # kendi altındaki paketleri etkiler (saha, 17.12.2026 —
                # 8 düşen nesne 49 paketi iptal ettirmişti). Raporu
                # gönderemeyen paket zaten kendi hatasını verir.
                # YALNIZ-KLASÖR işinde klasörün düşmesi ENGELLEYİCİDİR: o işin
                # tek amacı klasör kurmak, ve bir üst seviye kurulamadıysa alt
                # seviyeyi göndermek yalnız "babam yok" hatası üretir.
                # Ölçüldü (saha 17.12.2026 16:15): hiçbir klasör oluşmadığı
                # halde iş "299 nesne taşındı ... (yapı kuruldu)" diye
                # raporlanmış ve ikinci iş de gönderilip 357 hata almıştı.
                sonuc = _geri.is_sonucu(
                    log_file, result_file, stdout, code,
                    partial_ok=partial_ok,
                    engelleyici_mi=(None if pkg.kind == "klasor_yalniz"
                                    else _geri.klasor_engel_degil))
                pkg.gitmeyen = list(sonuc.gitmeyen)
                # ÖLÇÜLEN klasör sayımı: "başarılı" demek "oluştu" demek değil.
                k_olusan, k_vardi, k_dusen = _geri.klasor_sayimi(sonuc.nesneler)
                if log and (k_olusan or k_vardi or k_dusen):
                    log("   klasör: %d OLUŞTURULDU, %d hedefte zaten vardı, "
                        "%d yazılamadı" % (k_olusan, k_vardi, k_dusen))
                if sonuc.ok and sonuc.gitmeyen:
                    etkilenen, yollar = etkilenen_paketler(
                        # enumerate(..., 1) -> i zaten "bundan sonrakiler".
                        sonuc.gitmeyen, isler[i:], folder_paths)
                    for e in etkilenen:
                        e.status = "atlandi"
                        e.note = ("üst klasörü hedefe taşınamadı — "
                                  "önce o klasör kurulmalı")
                    if etkilenen and log:
                        log("   %d paket atlandı: üst klasörleri taşınamadı "
                            "(%s)" % (len(etkilenen),
                                      ", ".join(yollar[:3])))
                if sonuc.ok:
                    pkg.status = "kismi" if sonuc.kismi else "tamam"
                    adet = sonuc.tasinan or _geri._promoted_count(result_file)
                    pkg.size = 0
                    pkg.note = (sonuc.neden if sonuc.kismi
                                else (f"{adet} nesne taşındı" if adet
                                      else sonuc.durum))
                    if log:
                        log(f"   {'KISMİ' if sonuc.kismi else 'tamam'} — "
                            f"{pkg.note}, {pkg.seconds:.0f} sn")
                        for satir in _geri.gitmeyen_ozeti(sonuc.gitmeyen):
                            log("      ! " + satir)
                        if sonuc.kismi:
                            log("      (göç sürüyor — gitmeyenlerin tamamı "
                                "raporda)")
                else:
                    pkg.status = "hata"
                    pkg.note = pkg.note or (sonuc.neden + " — " if sonuc.neden
                                            else "") + _geri._diagnose(
                        log_file, result_file, stdout, code, sonuc.durum)
                    if log:
                        log(f"   HATA: {pkg.note}")
                        for satir in _geri.gitmeyen_ozeti(sonuc.engelleyici
                                                          or sonuc.gitmeyen):
                            log("      ! " + satir)
                    if pkg.kind in ("iskelet", "klasor_yalniz"):
                        yalniz = pkg.kind == "klasor_yalniz"
                        for rest in isler[i:]:
                            rest.status = "iptal"
                            rest.note = (
                                "üst seviyedeki klasör yazılamadığı için "
                                "başlanmadı" if yalniz else
                                "iskelet taşınamadığı için başlanmadı")
                        if log and yalniz:
                            log("   Bu seviyedeki klasörler yazılamadı — alt "
                                "seviyeler gönderilmedi (gönderilse yalnız "
                                "'üst klasör yok' hatası alırlardı). Yukarıdaki "
                                "sebebi giderip yeniden başlatın; tamamlanan "
                                "işler atlanır, kaldığı yerden devam eder.")
                        elif log:
                            log("   İskelet taşınamadı — klasör ağacı ve "
                                "yetkiler kurulmadan içerik gönderilmez. "
                                "Kalan paketlere başlanmadı.")
                        _save_state(workdir, packages, kaynak[0], hedef[0])
                        if progress:
                            progress(total, total, pkg.label)
                        break
            _save_state(workdir, packages, kaynak[0], hedef[0])
            # Rapor HER İŞTEN SONRA yazılır: saatler süren iş yarıda
            # kesilirse o ana kadarki döküm diskte durur.
            write_report(workdir, packages, options)
            if progress:
                progress(i, total, pkg.label)
    finally:
        # Klasör İÇİNDEKİLERLE silinir: iş Ctrl+C ile kesilse bile parolalı
        # .properties dosyası diskte kalmaz (kod denetimi Y1).
        shutil.rmtree(tmpdir, ignore_errors=True)

    _save_state(workdir, packages, kaynak[0], hedef[0])
    res.report_path = write_report(workdir, packages, options)
    # NET DURUM: "ne eksik?" sorusunun cevabı tek tek işlerde değil,
    # kayıtların BİRLİKTE okunmasındadır (aynı nesne iki işte düşebilir, bir
    # işte düşüp ötekinde geçebilir). Önceki koşulardan devralınan işlerin
    # kaydı da diskte durduğu için özet göçün bütününü kapsar.
    kayitlari_coz(workdir, log=log, ayrinti=False,
                  klasorler=("_loglar_dogrudan",))
    res.ok = res.done > 0 and res.failed == 0
    res.message = (f"{res.done} paket hedefe taşındı"
                   + (f" ({res.partial} tanesi eksiksiz değil)"
                      if res.partial else "")
                   + (f", {res.failed} hata" if res.failed else "")
                   + (f", {res.pending} yarıda kaldı" if res.pending else "")
                   + (f", {res.skipped} paket atlandı (üst klasörü taşınamadı)"
                      if res.skipped else "")
                   + "."
                   + (f" {res.missing_objects} nesne taşınamadı — raporda "
                      "adlarıyla duruyor." if res.missing_objects else ""))
    return res


LOG_KLASORLERI = ("_loglar_dogrudan", "_loglar_geri", "_loglar")


def kayitlari_coz(workdir: str,
                  log: Optional[Callable[[str], None]] = None,
                  ayrinti: bool = True,
                  klasorler: Optional[tuple] = None) -> tuple:
    """Diskte duran lcm_cli kayıtlarını okuyup TAŞINAMAYANLARI listeler.

    Biten (ya da yarıda kesilen) bir göçün kaydı `_loglar_dogrudan`,
    `_loglar_geri` ya da `_loglar` altında durur. Bu işlev o kayıtları
    yeniden okur; göçü tekrar çalıştırmaya gerek kalmaz.

    Neden var: 17.12.2026'da sahada 1326 nesnelik bir iskelet "Partial
    Success" döndü ve kullanıcının elinde yalnız ham kayıt kaldı. Kayıt
    zaten her şeyi yazıyordu; okuyacak bir şey yoktu.

    `ayrinti=False` iş başına dökümü ekrana basmaz, yalnız NET DURUM'u
    yazar (göç bitişinde yüzlerce işin satırı ekranı boğmasın diye; rapor
    dosyası her durumda eksiksizdir). `klasorler` okunacak kayıt
    klasörlerini daraltır.

    Döner: ``(okunan_nesne, tasinamayan_nesne, rapor_yolu)``.
    """
    from . import cms_restore as _geri

    dosyalar: list[str] = []
    for klasor in (klasorler or LOG_KLASORLERI):
        d = os.path.join(workdir, klasor)
        if not os.path.isdir(d):
            continue
        for ad in sorted(os.listdir(d)):
            if ad.endswith((".log", ".stdout.txt", ".result", ".sonuc.txt")):
                dosyalar.append(os.path.join(d, ad))
    if not dosyalar:
        return (0, 0, "")

    toplam: list = []
    gitmeyen: list = []
    # Aynı iş için .log + .stdout.txt birlikte okunur; nesne_sonuclari
    # yinelenenleri zaten eliyor.
    gruplar: dict[str, list[str]] = {}
    for yol in dosyalar:
        taban = os.path.basename(yol)
        for son in (".stdout.txt", ".sonuc.txt", ".result", ".log"):
            if taban.endswith(son):
                taban = taban[: -len(son)]
                break
        gruplar.setdefault(taban, []).append(yol)

    satirlar = ["# Taşınamayan nesneler", "",
                f"Okundu: {time.strftime('%d.%m.%Y %H:%M')}",
                f"Kayıt klasörü: `{workdir}`", ""]
    bolumler: list[str] = []
    isler: list = []           # net durum için: (iş, sorgu id'leri, nesneler)
    for taban in sorted(gruplar):
        metin = "\n".join(lcm_run.dosya_oku(y) for y in gruplar[taban])
        # Kayıtta nesne satırı yoksa (yalnız sonuç CSV'si kalmışsa) oradan
        # okunur — canlı göçün kullandığı aynı son çare.
        sonuc = next((y for y in gruplar[taban] if y.endswith(".result")), "")
        nesneler = _geri.nesne_sonuclari("", sonuc, metin)
        if not nesneler:
            continue
        isler.append((taban, _geri.sorgu_idleri(metin), nesneler))
        kotu = [n for n in nesneler if not n.ok]
        toplam += nesneler
        gitmeyen += kotu
        if log and ayrinti:
            log("%s — %d nesne okundu, %d tanesi gitmemiş"
                % (taban, len(nesneler), len(kotu)))
            for s in _geri.gitmeyen_ozeti(kotu):
                log("   ! " + s)
        if not kotu:
            continue
        bolumler += ["## `%s` — %d nesneden %d tanesi gitmedi"
                     % (taban, len(nesneler), len(kotu)), "",
                     "| Nesne | Tür | CUID | SAP'ın gerekçesi |",
                     "|---|---|---|---|"]
        for n in kotu:
            gerekce = " ".join((n.promosyon or n.cozum or "—").split())
            bolumler.append("| %s | %s | `%s` | %s |"
                            % (n.ad.replace("|", "/"), n.tur, n.cuid,
                               gerekce.replace("|", "/")))
        bolumler.append("")
    satirlar += [f"- Okunan nesne: **{len(toplam)}**",
                 f"- Taşınamayan: **{len(gitmeyen)}**", ""]
    if gitmeyen:
        yapi = [n for n in gitmeyen if not n.hafif]
        satirlar += [
            "Bunların %d tanesi yetki/kimlik nesnesi (kullanıcı, grup,"
            % (len(gitmeyen) - len(yapi)),
            "erişim seviyesi) — klasör ağacını ve içeriği etkilemez.",
            "%d tanesi yapı/içerik nesnesi; o paketler yeniden" % len(yapi),
            "denenmeli.", ""]
    else:
        satirlar += ["Kayıtlarda taşınamayan nesne yok.", ""]
    # NET DURUM en üstte: "ne eksik?" sorusunun cevabı iş başına dökümde
    # değil, işlerin birlikte okunmasındadır.
    net = _geri.net_durum_satirlari(_geri.net_durum(isler))
    if log:
        for s in net:
            log(s)
    satirlar += ["## Net durum", "", "```text"] + net + ["```", ""]
    satirlar += bolumler
    yol = os.path.join(workdir, "GOC-TASINAMAYANLAR.md")
    try:
        with open(yol, "w", encoding="utf-8") as f:
            f.write("\n".join(satirlar))
    except OSError:
        yol = ""
    return (len(toplam), len(gitmeyen), yol)


def _diagnose(log_file: str, stdout: str, code: int) -> str:
    """lcm_cli neden dosya üretmedi — logdan anlaşılabileni söyle."""
    text = stdout or ""
    try:
        with open(log_file, encoding="utf-8", errors="replace") as f:
            text += "\n" + f.read()
    except OSError:
        pass
    if "Job export queries are missing" in text:
        return "exportQuery eksik (Selected_CUIDS tek başına yetmez)."
    if "Query did not return any results" in text or "Job is empty" in text:
        return ("sorgu hiç nesne döndürmedi — klasör ID'si veya kullanıcının "
                "o klasördeki görüntüleme yetkisi kontrol edilmeli.")
    if "Not a valid query" in text:
        return "sorgu Query Builder tarafından reddedildi (FWB 00025)."
    # ÖNEMLİ: bu hata YALNIZ stdout'a gider. Log, commit'ten önce yazılan
    # iyimser "Job ... has been created." satırıyla biter, yani log'a bakıp
    # "neden kesildi?" diye sormak yanıltır.
    if ("FWB 00026" in text or "duplicate name" in text
            or "same name and type already exists" in text):
        return ("aynı adlı promotion job CMS'te zaten var (FWB 00026). "
                "İş adları artık her çalıştırmada benzersiz üretiliyor; bu "
                "hatayı görüyorsan CMC → LCM/Promotion Jobs altındaki eski "
                "GOC_* işleri silinebilir.")
    if "PRS 00029" in text:
        return ("lcm_cli kaynakları LCMBIAR'a yazamadı (PRS 00029) — tam "
                "sebep için paketin _loglar kaydına ve konsol çıktısına bak.")
    if "Enter LCMBIAR Password" in text and code != 0:
        return "LCMBIAR parola istemine takıldı."
    if code == -2:
        return "zaman aşımı."
    return f"lcm_cli dosya üretmedi (çıkış kodu {code})."


def plan_markdown(packages: list[MigPackage]) -> str:
    """İndirme BAŞLAMADAN önce gösterilecek plan metni.

    write_report() işin SONUNDA ne olduğunu anlatır; bu ise ÖNCESİNDE ne
    olacağını. Kullanıcı saatler sürecek ve sunucuda yer tüketecek bir işi
    neyin ineceğini görmeden başlatmak zorunda kalmasın diye var.
    """
    icerik = [p for p in packages if p.kind in ICERIK_TURLERI]
    atlanan = [p for p in packages if p.kind == "atlanan" and p.note]
    toplam = sum(p.expected for p in icerik)

    L = [
        "# Göç planı",
        "",
        f"Hazırlandı: {time.strftime('%d.%m.%Y %H:%M')}",
        "",
        f"- Üretilecek paket: **{len(icerik)}**",
        f"- Paketlenecek nesne: **{toplam}**",
        "",
        "Paketler hedefe **bu sırayla** import edilmeli. `00_iskelet` önce",
        "gelir: klasör ağacını, grupları ve üst düzey yetkileri o kurar.",
        "",
        "| # | Dosya | CMS klasörü | Nesne |",
        "|---|-------|-------------|-------|",
    ]
    for p in packages:
        if not p.filename:
            continue
        adet = p.expected if p.kind in ICERIK_TURLERI else ""
        L.append(f"| {p.order} | `{p.filename}` | {p.label} | {adet} |")

    if atlanan:
        L += ["", "## Taşınmayan sistem klasörleri", "",
              "Bu klasörler hedefte yeniden oluşur ya da taşınmaları anlamsızdır.",
              "**İçinde gerçek rapor olan klasör bu listeye girmez** — o paketlenir.",
              "", "| Klasör | Sebep |", "|--------|-------|"]
        for p in atlanan:
            for satir in p.note.split("\n"):
                parca = satir.split("\t")
                if len(parca) == 3:
                    L.append(f"| `{parca[0]}` | {parca[2]} |")
    L.append("")
    return "\n".join(L)


def write_report(outdir: str, packages: list[MigPackage],
                 options: Optional[ContentOptions] = None) -> str:
    """İnsan okuyacak göç raporu: ne gitti, ne kaldı, hangi sırayla import edilecek."""
    path = os.path.join(outdir, "GOC-RAPORU.md")
    done = [p for p in packages if p.status in ("tamam", "kismi")]
    kismi = [p for p in packages if p.status == "kismi"]
    bad = [p for p in packages if p.status == "hata"]
    rest = [p for p in packages if p.status in ("bekliyor", "iptal")]
    atlanan = [p for p in packages if p.kind == "atlanan" and p.note]
    toplam = sum(p.size for p in done)
    gitmeyen_var = [p for p in packages if p.gitmeyen]
    # Üst klasörü taşınamadığı için DENENMEYEN paketler. Plan aşamasında
    # elenen sistem klasörleri (kind="atlanan") buraya girmez.
    vazgecilen = [p for p in packages
                  if p.status == "atlandi"
                  and p.kind in ICERIK_TURLERI]

    L = [
        "# Göç paketi raporu",
        "",
        f"Üretildi: {time.strftime('%d.%m.%Y %H:%M')}",
        f"Klasör: `{outdir}`",
        "",
        f"- Üretilen paket: **{len(done)}**  ({toplam / 1048576:.1f} MB)",
        f"- Eksiksiz olmayan (kısmi): **{len(kismi)}**",
        f"- Hata: **{len(bad)}**",
        f"- Yarıda kalan: **{len(rest)}**",
        f"- Taşınamayan nesne: **{sum(len(p.gitmeyen) for p in packages)}**",
        f"- İçerik seçenekleri: {(options or ContentOptions()).summary()}",
    ]
    if vazgecilen:
        L.append("- Üst klasörü taşınamadığı için atlanan paket: **%d**"
                 % len(vazgecilen))
    L += [
        "",
        "## Hedefe import sırası",
        "",
        "Paketleri **bu sırayla** promote et. `00_iskelet` önce gelmeli:",
        "klasör ağacını, grupları ve üst düzey yetkileri o kurar; içerik",
        "paketleri ancak ondan sonra doğru yere ve doğru miras zincirine iner.",
        "",
        "| # | Dosya | CMS klasörü | Nesne | Boyut | Süre |",
        "|---|-------|-------------|-------|-------|------|",
    ]
    for p in done:
        L.append(f"| {p.order} | `{p.filename}` | {p.label} | {p.expected} | "
                 f"{p.size / 1048576:.1f} MB | {p.seconds:.0f} sn |")
    if bad:
        L += ["", "## Hata alanlar", "",
              "| Dosya | CMS klasörü | Sebep |", "|-------|-------------|-------|"]
        for p in bad:
            L.append(f"| `{p.filename}` | {p.label} | {p.note} |")
    if gitmeyen_var:
        L += ["", "## Taşınamayan nesneler", "",
              "lcm_cli bu nesneleri hedefe yazamadı. Gerekçe sütunu **SAP'ın",
              "kendi metnidir**, çevrilmedi. Çoğu zaman bunlar yetki/kimlik",
              "nesneleridir (kullanıcı, grup, erişim seviyesi): hedefte AD",
              "kimliği kurulu değilse ya da erişim seviyesi zaten varsa",
              "lcm_cli onları atlar. Klasör ağacı ve içerik yine de gider;",
              "yalnız bu nesneleri anan yetki satırları hedefte eksik kalır.",
              "",
              "Yapı ya da içerik nesnesi (Folder, Webi, Universe…) bu",
              "listedeyse göç **durdurulmuştur** — o paket tekrar denenmeli.",
              "",
              "| Paket | Nesne | Tür | CUID | SAP'ın gerekçesi |",
              "|-------|-------|-----|------|------------------|"]
        for p in gitmeyen_var:
            for n in p.gitmeyen:
                gerekce = " ".join((getattr(n, "promosyon", "")
                                    or getattr(n, "cozum", "")
                                    or "—").split()).replace("|", "/")
                L.append("| `%s` | %s | %s | `%s` | %s |"
                         % (p.filename, str(getattr(n, "ad", "")).replace("|", "/"),
                            getattr(n, "tur", ""), getattr(n, "cuid", ""),
                            gerekce))
    koksuz = [p for p in packages if p.kind in ("koksuz", "koksuz_bilgi")]
    if koksuz:
        L += ["", "## Köksüz nesneler", "",
              "Ebeveyni bilinen bir klasör olmayan nesneler. Bunlar hiçbir",
              "klasör paketine giremez; ayrıca ele alınmasalardı sessizce",
              "göçün dışında kalırlardı.", ""]
        for k in koksuz:
            L.append("- " + " ".join(k.note.split()))
    if atlanan:
        L += ["", "## Taşınmayan sistem klasörleri", "",
              "Bunlar bilerek atlandı: hedef sistem kendisi kurar, kullanıcıya",
              "özeldir ya da taşınması zararlıdır. Yine de istiyorsan",
              "`skip_system=False` (konsolda `--sistemi-de-al`) ile kapatabilirsin.",
              "",
              "Hiçbiri rapor değil — tür dökümü sütunu bunu görmen için",
              "var. İçinde gerçek bir rapor olan klasör, sistem klasörü olsa",
              "bile atlanmaz.",
              "",
              "| Klasör | İçindekiler | Neden |",
              "|--------|-------------|-------|"]
        for satir in atlanan[0].note.split("\n"):
            parca = satir.split("\t")
            if len(parca) == 3:
                L.append("| %s | `%s` | %s |" % (parca[0], parca[2], parca[1]))
    if vazgecilen:
        L += ["", "## Üst klasörü taşınamadığı için atlanan paketler", "",
              "Bu paketler DENENMEDİ. Hedefte üst klasörleri kurulmadığı",
              "için içerikleri zaten `Parent Id referenced does not exist`",
              "hatası verirdi. Önce o klasörü hedefte kur (ya da hedefte",
              "aynı adla duruyorsa CUID'i kaynaktakiyle eşitle), sonra",
              "aynı çıktı klasörünü seçip göçü yeniden başlat.",
              "",
              "| Dosya | CMS klasörü | Sebep |",
              "|-------|-------------|-------|"]
        for p in vazgecilen:
            L.append("| `%s` | %s | %s |"
                     % (p.filename, p.label.replace("|", "/"),
                        (p.note or "üst klasörü taşınamadı").replace("|", "/")))
    if rest:
        L += ["", "## Yarıda kalanlar", "",
              "Bunlar hiç denenmedi. Aynı çıktı klasörünü seçip tekrar",
              "başlatırsan üretilmiş paketler atlanır, yalnız bunlar denenir.",
              ""]
        for p in rest:
            L.append(f"- `{p.filename}` — {p.label}")
    L += ["", "---", "",
          "Paketler şifresizdir; WebI Inspector doğrudan açıp içeriğini",
          "doğrulayabilir. Yetki, grup ve erişim seviyeleri paketin içindedir",
          "(`includeSecurity`, `includeApplicationSecurity`,",
          "`includeTopLevelSecurity`, `selectUser=all`, `selectGroup=all`)."]
    metin = "\n".join(L) + "\n"
    return path if lcm_run.atomik_yaz(path, lambda f: f.write(metin)) else ""
