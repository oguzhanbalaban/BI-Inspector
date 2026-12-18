"""Göç paketlerini HEDEF CMS'e geri yükler (lcm_cli ``action=promote``).

`cms_migrate.py` klasör başına birer LCMBIAR üretir; bu modül o paketleri
hedef sistemde sırayla içe aktarır. Tek başlatma, kaldığı yerden devam,
durdurulabilir — dışa aktarmanın aynısı.

**SIRA ÖNEMLİ.** `00_iskelet` ÖNCE gitmelidir. İskelet paketinde klasörler
ve yetkiler var; onlar gidince hedefte klasörler KAYNAKTAKİ CUID'lerle
oluşur. İçerik paketleri sonra gelince raporlar o klasörlerin altına
oturur. İskelet atlanırsa LCM klasörleri içerik paketlerinden türetir;
hedefte aynı adla elle açılmış bir klasör varsa ikisi AYRI nesne olur ve
ağaç ikiye bölünür. Dosya adları (`00_`, `01_`, …) sıralamayı zaten
veriyor, bu yüzden paketler ada göre sıralanır.

lcm_cli anahtarları 16.12.2026'da sunucuya sorularak alındı (``lcm_cli.bat
-help``), ezberden yazılmadı::

    -action                  export or promote
    -importLocation          biar file path
    -Destination_CMS/_userName/_password/_authentication
    -Override / -forceOverride / -renameObjects
    -includeSecurity / -includeApplicationSecurity / -includeTopLevelSecurity

Aynı çıktıda **``-jobName`` yalnız export sorgu işleri içindir** yazıyor;
dışa aktarmadaki "aynı adlı promotion job" (FWB 00026) tuzağı burada yok.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import lcm_run
from .cms_download import _esc_prop, find_lcm_cli, lcm_environment_status
from .lcm_options import ContentOptions, PRINCIPAL_MODES  # noqa: F401

# İçe aktarmada hedefe NE GİDECEĞİNİ söyleyen bayraklar. Dışa aktarmada
# pakete neyi koyduysak burada da açık olmalı; biri kapalı kalırsa paketin
# içindeki yetkiler sessizce uygulanmaz.
# ARTIK TEK PARÇA DEĞİL: her bayrak `lcm_options.ContentOptions` içinde ayrı
# bir alan, kullanıcı tek tek seçiyor (17.12.2026). Aşağıdaki demet yalnız
# varsayılanın okunabilir hâli. `renameObjects` seçeneğe bağlı değil: adların
# korunması göçün temel kuralı ("Rapor (1)" istemiyoruz).
IMPORT_FLAGS = tuple(ContentOptions().import_lines()) + ("renameObjects=false",)

# İskelet paketi: dosya adı bununla başlıyorsa en başa alınır.
SKELETON_PREFIX = "00_iskelet"


@dataclass
class ImpPackage:
    """Hedefe yüklenecek tek bir LCMBIAR."""
    order: int
    filename: str
    path: str
    label: str = ""
    size: int = 0
    expected: int = 0
    # "kismi" = yüklendi ama bir kısım nesne gitmedi (ayrıntı `gitmeyen`de).
    status: str = "bekliyor"     # bekliyor | tamam | kismi | hata | iptal
    seconds: float = 0.0
    note: str = ""
    gitmeyen: list = field(default_factory=list)   # NesneSonucu listesi

    @property
    def is_skeleton(self) -> bool:
        return self.filename.startswith(SKELETON_PREFIX)


@dataclass
class ImpResult:
    ok: bool = False
    indir: str = ""
    packages: list[ImpPackage] = field(default_factory=list)
    message: str = ""
    report_path: str = ""

    @property
    def done(self) -> int:
        """Hedefe giden paketler; "kismi" de sayılır (paket gitti, içindeki
        bazı nesneler gitmedi — ayrıntı raporda)."""
        return sum(1 for p in self.packages if p.status in ("tamam", "kismi"))

    @property
    def partial(self) -> int:
        return sum(1 for p in self.packages if p.status == "kismi")

    @property
    def failed(self) -> int:
        return sum(1 for p in self.packages if p.status == "hata")

    @property
    def pending(self) -> int:
        return sum(1 for p in self.packages
                   if p.status in ("bekliyor", "iptal"))

    @property
    def missing_objects(self) -> int:
        return sum(len(p.gitmeyen) for p in self.packages)


# --------------------------------------------------------------- tarama
def scan_packages(indir: str) -> list[ImpPackage]:
    """Klasördeki LCMBIAR'ları yükleme sırasına dizer.

    Sıra: önce `00_iskelet`, sonra dosya adına göre. Dışa aktarma adları
    `NN_` ile başlattığı için ad sırası = klasör sırası.
    """
    if not os.path.isdir(indir):
        return []
    adlar = sorted(f for f in os.listdir(indir)
                   if f.lower().endswith(".lcmbiar"))
    adlar.sort(key=lambda a: (0 if a.startswith(SKELETON_PREFIX) else 1, a))

    # Dışa aktarma durumu varsa etiketleri ve beklenen nesne sayılarını
    # oradan alalım: kullanıcı dosya adı değil, CMS yolunu tanır.
    etiket: dict[str, tuple[str, int]] = {}
    durum = os.path.join(indir, "_durum.json")
    if os.path.exists(durum):
        try:
            with open(durum, encoding="utf-8") as f:
                veri = json.load(f)
            for ad, bilgi in (veri.get("paketler") or {}).items():
                etiket[ad] = (bilgi.get("etiket") or "",
                              int(bilgi.get("beklenen") or 0))
        except (OSError, ValueError):
            pass

    out = []
    for i, ad in enumerate(adlar, 1):
        yol = os.path.join(indir, ad)
        lbl, bek = etiket.get(ad, ("", 0))
        out.append(ImpPackage(order=i, filename=ad, path=yol,
                              label=lbl or ad,
                              size=os.path.getsize(yol), expected=bek))
    return out


def plan_markdown(packages: list[ImpPackage], hedef: str = "") -> str:
    """Yükleme başlamadan önce "ne olacak" metni."""
    satir = ["# Geri yükleme planı", ""]
    if hedef:
        satir.append(f"**Hedef CMS:** `{hedef}`")
        satir.append("")
    toplam = sum(p.size for p in packages)
    satir.append(f"**{len(packages)} paket** · {toplam / 1048576:.1f} MB")
    satir.append("")
    iskelet = [p for p in packages if p.is_skeleton]
    if iskelet:
        satir.append("İskelet paketi ilk sırada — klasör ağacı ve yetkiler "
                     "önce kurulur, içerik sonra onların altına oturur.")
    else:
        satir.append("> ⚠ **İskelet paketi (`00_iskelet…`) yok.** Klasörler "
                     "içerik paketlerinden türetilecek; hedefte aynı adla "
                     "elle açılmış klasör varsa ağaç ikiye bölünebilir.")
    satir.append("")
    satir.append("| # | Dosya | Klasör | Boyut | Nesne |")
    satir.append("|---|---|---|---:|---:|")
    for p in packages:
        satir.append(f"| {p.order} | `{p.filename}` | {p.label} | "
                     f"{p.size / 1048576:.2f} MB | "
                     f"{p.expected or '—'} |")
    satir.append("")
    return "\n".join(satir)


# ------------------------------------------------------------ properties
def _write_props(cms: str, user: str, password: str, auth: str,
                 pkg: ImpPackage, log_file: str, result_file: str,
                 tmpdir: str, overwrite: bool = True,
                 options: Optional[ContentOptions] = None) -> str:
    """lcm_cli properties dosyası yazar; yolu döndürür.

    Parola bu dosyada DURMAK ZORUNDA (lcm_cli başka yoldan almıyor), bu
    yüzden dosya geçici klasöre yazılır ve kullanımdan HEMEN SONRA silinir —
    asla paket klasörüne değil.
    """
    e = _esc_prop
    lines = [
        "action=promote",
        f"importLocation={e(pkg.path.replace(os.sep, '/'))}",
        # LCM_* = işi yürüten merkezi CMS, Destination_* = hedef.
        # Tek sistemde ikisi de aynı makinedir.
        f"LCM_CMS={e(cms)}",
        f"LCM_userName={e(user)}",
        f"LCM_password={e(password)}",
        f"LCM_authentication={e(auth)}",
        f"Destination_CMS={e(cms)}",
        f"Destination_userName={e(user)}",
        f"Destination_password={e(password)}",
        f"Destination_authentication={e(auth)}",
        f"Override={'true' if overwrite else 'false'}",
        f"logFileName={e(log_file.replace(os.sep, '/'))}",
        f"resultFileName={e(result_file.replace(os.sep, '/'))}",
        "consolelog=true",
    ]
    # Override kapaliysa forceOverride da kapansin (ayni gerekce).
    lines += (options or ContentOptions()).import_lines(
        force_override=None if overwrite else False)
    lines.append("renameObjects=false")   # adlar korunsun
    path = os.path.join(tmpdir, f"geri_{pkg.order:02d}.properties")
    with open(path, "w", encoding="latin-1") as f:
        f.write("\n".join(lines) + "\n")
    return path


# ----------------------------------------------------------------- durum
def _state_path(indir: str) -> str:
    return os.path.join(indir, "_geri_durum.json")


def _load_state(indir: str) -> dict:
    """Bkz. cms_migrate._load_state: okunamayan kayıt `{"bozuk": True}`."""
    try:
        with open(_state_path(indir), encoding="utf-8") as f:
            veri = json.load(f)
    except OSError:
        return {}
    except ValueError:
        return {"bozuk": True}
    return veri if isinstance(veri, dict) else {"bozuk": True}


def _save_state(indir: str, pkgs: list[ImpPackage], hedef: str = "") -> None:
    veri = {"zaman": time.strftime("%Y-%m-%d %H:%M:%S"),
            # Kayıt HANGİ hedef için tutuldu (yalnız sunucu adı). Aynı paket
            # klasörü önce TEST'e sonra CANLI'ya yüklenirse ikinci yükleme
            # "zaten yüklendi" deyip hiçbir şey yapmıyordu (kod denetimi,
            # 18.12.2026). Bkz. cms_migrate.durum_baska_sisteme_mi_ait.
            "hedef": hedef,
            "paketler": {p.filename: {"durum": p.status, "sure": p.seconds,
                                      "not": p.note} for p in pkgs}}
    lcm_run.atomik_yaz(
        _state_path(indir),
        lambda f: json.dump(veri, f, ensure_ascii=False, indent=1))


# ----------------------------------------------------------------- teşhis
# İŞARETLER CANLIDA ÖLÇÜLDÜ (16.12.2026, laboratuvar / BI 2025). Başarılı bir
# içe aktarmanın çıktısı şöyle:
#
#   Promotion Management successfully ended
#   > Job status  : Success
#   - IQ Lab (Folder,5932,Ae7c…,Regular instance); Status -> Resolution
#     Status=Mapped(IQ Lab), …, Promotion Status=No errors detected
#
# DİKKAT: her başarılı nesne satırında **"No errors detected"** yazıyor.
# "error" sözcüğünü aramak her başarılı işi hata saydırır — ilk yazdığım
# desen tam olarak bunu yapıyordu. O yüzden yalnız lcm_cli'nin kendi
# BİTİŞ cümlesine ve "Job status" satırına bakılır.
_BITIS_BASARILI = re.compile(r"Promotion Management successfully ended", re.I)
_BITIS_HATALI = re.compile(r"Promotion Management ended with error", re.I)
_IS_DURUMU = re.compile(r"Job status\s*[:=]\s*([A-Za-z ]+)", re.I)


def _diagnose(log_file: str, result_file: str, stdout: str, code: int,
              is_durumu: str = "") -> str:
    """Hatanın insanca karşılığı. lcm_cli hatayı çoğu kez YALNIZ stdout'a yazar."""
    metin = (stdout or "") + "\n" + _oku(result_file) + "\n" + _oku(log_file)
    if code == -3:
        return "kullanıcı durdurdu"
    if code == -2:
        return "zaman aşımı"
    d = metin.lower()
    if "incorrect function" in d:
        # ÖLÇÜLDÜ (16.12.2026): lcm_cli içe aktarmada LCMBIAR parolasını
        # STANDART GİRDİDEN okuyor ("Getting sensitive data from standard
        # input"). stdin'e NUL verilirse 1 saniyede "Incorrect function"
        # deyip düşüyor. Bu yüzden gerçek bir boş satır dosyası veriyoruz.
        return ("lcm_cli standart girdiyi okuyamadı — paket parolası "
                "istemine cevap verilemedi")
    if is_durumu and is_durumu.lower().startswith("partial"):
        # Kullanıcıyı dosyaya havale ETME: lcm_cli hangi nesnenin gitmediğini
        # zaten yazmış, oku ve söyle (saha, 17.12.2026 — 1326 nesnelik bir
        # iskelet için "ayrıntı: 00.result" denmişti, hiçbir işe yaramadı).
        gitmeyen = [n for n in nesne_sonuclari(log_file, result_file, stdout)
                    if not n.ok]
        if gitmeyen:
            adlar = "; ".join("%s (%s)" % (n.ad, n.tur) for n in gitmeyen[:3])
            if len(gitmeyen) > 3:
                adlar += "; +%d" % (len(gitmeyen) - 3)
            return (f"kısmen başarılı ({is_durumu}) — {len(gitmeyen)} nesne "
                    f"gitmedi: {adlar}")
        return (f"kısmen başarılı ({is_durumu}) — nesne dökümü okunamadı, "
                f"ayrıntı: {os.path.basename(log_file)}")
    if "invalid user name or password" in d or "fwm 00006" in d:
        return "hedef CMS kullanıcı adı ya da parolası yanlış"
    if "unable to connect" in d or "fwm 20030" in d:
        return "hedef CMS'e bağlanılamadı (ad/port ya da sunucu kapalı)"
    if "not have sufficient rights" in d or "fwb 00020" in d:
        return ("hedefteki kullanıcının yetkisi yetmiyor — içe aktarma "
                "için hedef klasörlerde 'Add objects' ve 'Edit' gerekir")
    if "lcmbiar" in d and "password" in d and "incorrect" in d:
        return "LCMBIAR parolalı; parola gerekiyor"
    if "no such file" in d or "cannot find" in d:
        return "paket dosyası bulunamadı ya da okunamadı"
    # lcm_cli bir Java istisnasını ÇIPLAK satır olarak basıyor ve hiçbir
    # hata kodu/metni vermiyor. Ölçüldü (saha, 17.12.2026 11:49):
    #   while trying to invoke the method ...IInfoObject.getID() of a null
    #   object loaded from local variable 'promotionJobsObject'
    #   Promotion Management ended with error
    # Bunu "lcm_cli 1 koduyla döndü — bkz. 00.log" diye geçiştirmek
    # kullanıcıyı dosyaya havale etmek olur; satırı okuyup söyle.
    if _BITIS_HATALI.search(metin):
        ham = _java_hatasi(metin)
        if ham:
            if "promotionjobsobject" in ham.lower():
                # SEBEBINI BILMIYORUZ. Burada bir zamanlar "en sık sebebi
                # aşırı uzun exportQuery" yazıyordu; o hipotez laboratuvarda
                # ÇÜRÜTÜLDÜ (5645 karakterlik sorgu action=promote ile
                # sorunsuz çalıştı) ve kullanıcıyı üç koşu boyunca yanlış
                # yöne sürdü. Ölçülen tek şey ÇÖKME NOKTASI: lcm_cli Central
                # CMS'e giriyor, "Selecting promote action." yazıyor ve
                # Source CMS girişine HİÇ gelmeden ölüyor — yani sorgu
                # okunuyor ama CMS'e hiç gönderilmiyor. Tahmin yazma.
                return ("lcm_cli, Central CMS'te promotion job'ını "
                        "oluşturamadan hata ile bitti. Sorgu CMS'e hiç "
                        "gönderilmedi — yani sorgunun içeriği, uzunluğu ve "
                        "paketleme ile İLGİSİ YOK. Sebep bilinmiyor; hedef "
                        "sistemin kendi durumuna bakılmalı (CMC → Promotion "
                        "Management açılıyor mu, LCM servisini taşıyan APS "
                        "çalışıyor mu). Ham satır: " + ham)
            return "lcm_cli hata ile bitti: " + ham
        return ("lcm_cli hata ile bitti — ayrıntı: %s"
                % os.path.basename(log_file))
    if code:
        return f"lcm_cli {code} koduyla döndü — bkz. {os.path.basename(log_file)}"
    return "bilinmeyen hata — log dosyasına bakın"


def _java_hatasi(metin: str) -> str:
    """`Promotion Management ended with error` satırının HEMEN ÜSTÜNDEKİ
    açıklama satırı. lcm_cli istisnayı orada, çıplak metin olarak basıyor."""
    satirlar = [l.strip() for l in (metin or "").splitlines()]
    for i, l in enumerate(satirlar):
        if _BITIS_HATALI.search(l):
            for onceki in reversed(satirlar[max(0, i - 6):i]):
                if (onceki and not onceki.startswith("---")
                        and "INFO:" not in onceki
                        and "WARNING:" not in onceki):
                    return onceki[:300]
            break
    return ""


def basari_durumu(log_file: str, result_file: str, stdout: str,
                  code: int) -> tuple[bool, str]:
    """(başarılı mı, iş durumu metni).

    lcm_cli "N nesne aktarıldı" diye bir SAYI YAZMIYOR — ölçüldü. Bunun
    yerine sonuç dosyası satır başına bir nesne tutan CSV'dir; sayı oradan
    gelir (`_promoted_count`).
    """
    metin = (stdout or "") + "\n" + _oku(log_file)
    durum = ""
    m = _IS_DURUMU.search(metin)
    if m:
        durum = m.group(1).strip()
    if code != 0:
        return False, durum
    if _BITIS_HATALI.search(metin):
        return False, durum or "ended with error"
    if durum and durum.lower() not in ("success", "successful"):
        # "Partial Success" burada yakalanır: iş bitti ama nesnelerin bir
        # kısmı gitmedi. Bunu BAŞARI saymak sessiz eksik göç demektir.
        return False, durum
    return bool(_BITIS_BASARILI.search(metin)), durum or "Success"


def _promoted_count(result_file: str) -> int:
    """Sonuç dosyasındaki nesne sayısı (satır başına bir nesne, CSV)."""
    metin = _oku(result_file)
    return sum(1 for s in metin.splitlines() if s.strip().startswith('"'))


# ------------------------------------------------- nesne bazlı sonuç
# "Partial Success" dönen bir işte HANGİ nesnenin gitmediği yalnız lcm_cli'nin
# nesne satırlarından anlaşılır. Biçim ÖLÇÜLDÜ (16.12.2026, laboratuvar / BI
# 2025) — nesne başına tek satır, log dosyasında ve konsolda:
#
#   - IQ Lab (Folder,5932,Ae7c7i20.EtFl8DBpzzH0i4,Regular instance); Status ->
#     Resolution Status=Mapped(IQ Lab), Dependency Status=All the required
#     dependencies are included., Commit Status=Commit is not required.,
#     Promotion Status=No errors detected
#
# Eskiden bu satırlar HİÇ OKUNMUYORDU: kullanıcıya "ayrıntı: 00.result" denip
# 1326 satırlık dosya bırakılıyordu (saha, 17.12.2026). Artık gitmeyen her
# nesne adıyla, türüyle ve SAP'ın kendi gerekçesiyle rapora yazılıyor.
_NESNE_SATIRI = re.compile(
    r"^\s*-\s+(?P<ad>.*)\((?P<ic>[^()]*)\)\s*;\s*(?P<kuyruk>.*)$")

# "Anahtar=değer, Anahtar=değer" — değerin içinde virgül de nokta da olabilir,
# o yüzden ayırıcı virgül değil "virgül + yeni anahtar"dır.
_ALAN = re.compile(
    r"(?P<k>[A-Za-z][A-Za-z ]*?)\s*=\s*"
    r"(?P<v>.*?)(?=,\s*[A-Za-z][A-Za-z ]*\s*=|$)")

# DİKKAT — KODDAKİ EN ESKİ TUZAK: başarılı HER nesne satırında "No errors
# detected" yazar. "error" sözcüğünü aramak her başarılı işi hata saydırır.
# Bu yüzden önce İYİ işaretlere bakılır, kötü sözcük aranmaz.
# İkisi de `str.startswith` ile kullanılır (bkz. durum_ok).
_PROMOSYON_IYI = ("no errors detected", "no error", "success")
_COMMIT_IYI = ("commit is successful", "commit is not required",
               "committed security only")
_COZUM_KOTU = ("not promoted", "failed", "failure", "not copied", "skipped")

# Yetki/kimlik tarafına ait türler. Bunların gitmemesi İÇERİK göçünü
# durdurmaz: klasör ağacı yine kurulur, yalnız o nesneyi anan yetki satırı
# hedefte eksik kalır. Gerçek bir göçte bu neredeyse kaçınılmazdır, çünkü
# `selectUser=all` + `selectGroup=all` ACL'de adı geçen her kullanıcıyı ve
# grubu pakete sokar; hedefte AD kimliği kurulu değilse ya da önceden
# tanımlı erişim seviyesi zaten varsa lcm_cli onları atlar.
#
# Liste POZİTİFTİR: tanımadığımız tür ENGELLEYİCİ sayılır. Yanılırsak göç
# durur — sessizce eksik gitmez.
GUVENLIK_TURLERI = frozenset({
    "user", "users", "usergroup", "usergroups", "group", "groups",
    "accesslevel", "accesslevels", "customaccesslevel", "customrole",
    "role", "alias", "right", "rights", "securityright",
})


KLASOR_TURLERI = frozenset({"folder", "favoritesfolder"})


@dataclass
class NesneSonucu:
    """lcm_cli'nin tek bir nesne için yazdığı sonuç satırı."""
    ad: str = ""
    tur: str = ""
    nesne_id: str = ""
    cuid: str = ""
    cozum: str = ""          # Resolution Status (Mapped/New/Overwritten…)
    promosyon: str = ""      # Promotion Status (SAP'ın kendi gerekçesi)
    ok: bool = True
    satir: str = ""          # ham satır — rapora olduğu gibi girer

    @property
    def zaten_var(self) -> bool:
        """Hedefte AYNI ADLA bir nesne olduğu için mi düştü?

        Ölçüldü (saha, 17.12.2026): hedefteki BI 2025 kurulumu kendi
        `Report Samples` klasörünü yaratmış, CUID'i kaynaktakinden farklı.
        lcm_cli bunu `Could not commit object 'Report Samples' because
        another object with the same name and type already exists under
        object 'Root Folder'. (FWB 00026)` diye bildiriyor.

        Bu bir EKSİK değil: klasör hedefte DURUYOR. Göçü durdurmaz.
        """
        m = self.promosyon.strip().lower()
        return ("already exists" in m and "same name" in m) or (
            "duplicate name" in m)

    @property
    def hafif(self) -> bool:
        """Gitmemesi göçü durdurmayan bir nesne mi?

        * yetki/kimlik türleri (kullanıcı, grup, erişim seviyesi) — her
          zaman hafif;
        * hedefte aynı adla zaten duran bir KLASÖR — klasör orada duruyor.

        Aynı adla duran bir RAPOR ya da UNIVERSE hafif DEĞİLDİR: hedefteki
        nesne başka kimlikli, eski bir nesnedir; kaynaktaki gitmemiştir.
        Eskiden `zaten_var` her tür için hafif sayılıyordu ve böyle bir iş
        "hiçbiri göçü engellemiyor" diye geçiyordu (kod denetimi K3,
        18.12.2026).
        """
        tur = self.tur.strip().lower()
        if tur in GUVENLIK_TURLERI:
            return True
        return self.zaten_var and tur in KLASOR_TURLERI


def durum_ok(commit: str, promosyon: str, cozum: str = "") -> bool:
    """Nesne hedefe yazıldı mı? Yalnız lcm_cli'nin DURUM ALANLARINA bakar.

    ÖLÇÜLDÜ (saha, 17.12.2026 — üç koşu, 2090 satır). Alanların aldığı
    değerlerin TAMAMI şunlar:

        commit durumu                   hata/promosyon durumu
        Commit is not required.         No errors detected
        Commit is successful.           No errors detected
        Committed security only         No errors detected
        Commit attempted and failed.    Failure : <SAP'ın gerekçesi>

    Kural bu yüzden KONUM bazlıdır: metnin *başına* bakılır, içinde sözcük
    aranmaz. Eskiden "success" / "no error" sözcüğü **bütün satırda**
    aranıyordu; nesne adı da satırın içinde olduğu için adı `Customer
    Success KPI` olan ve düşen rapor başarılı sayılıyordu (kod denetimi K1).

    Tanınmayan bir durum metni DÜŞTÜ sayılır: yanılırsak iş "hata" görünür
    ve yeniden denenir; öbür yönde yanılmak sessiz eksik göçtür.
    """
    p = (promosyon or "").strip().lower()
    c = (commit or "").strip().lower()
    if p.startswith("failure") or "failed" in c:
        return False
    if p.startswith(_PROMOSYON_IYI):
        return True
    if p:
        return False                    # tanınmayan metin: güvenli taraf
    if c:
        return c.startswith(_COMMIT_IYI)
    # Hiçbir durum alanı yok: yalnız çözünürlükten karar ver (eski biçim).
    z = (cozum or "").strip().lower()
    if not z:
        return True            # bilgi yok; iş durumuna ayrıca bakılıyor
    return not any(k in z for k in _COZUM_KOTU)


def _nesne_ok(alanlar: dict) -> bool:
    return durum_ok(alanlar.get("commit status", ""),
                    alanlar.get("promotion status", ""),
                    alanlar.get("resolution status", ""))


def _satirlari_birlestir(metin: str) -> list[str]:
    """Nesne satırı loga sarılarak yazıldıysa parçaları birleştirir."""
    cikti: list[str] = []
    for ham in (metin or "").splitlines():
        s = ham.rstrip()
        if not s.strip():
            continue
        yeni = s.lstrip().startswith("-") or s.lstrip().startswith(">")
        if not yeni and cikti and "Status" in cikti[-1] and "=" in s:
            cikti[-1] = cikti[-1] + " " + s.strip()
        else:
            cikti.append(s)
    return cikti


def nesne_sonuclari(log_file: str, result_file: str,
                    stdout: str = "") -> list[NesneSonucu]:
    """Nesne başına sonuç dökümü. Boş liste = lcm_cli döküm yazmamış."""
    gorulen: set[tuple] = set()
    cikti: list[NesneSonucu] = []
    for kaynak in ((stdout or ""), _oku(log_file)):
        for satir in _satirlari_birlestir(kaynak):
            m = _NESNE_SATIRI.match(satir)
            if not m:
                continue
            ic = [p.strip() for p in m.group("ic").split(",")]
            if len(ic) < 2:
                continue        # "- bir şey (açıklama)" gibi düz metin
            alanlar = {k.strip().lower(): v.strip()
                       for k, v in _ALAN.findall(m.group("kuyruk"))}
            if not alanlar:
                continue
            n = NesneSonucu(
                ad=m.group("ad").strip(), tur=ic[0],
                nesne_id=ic[1] if len(ic) > 1 else "",
                cuid=ic[2] if len(ic) > 2 else "",
                cozum=alanlar.get("resolution status", ""),
                promosyon=alanlar.get("promotion status", ""),
                satir=" ".join(satir.split()))
            n.ok = _nesne_ok(alanlar)
            anahtar = (n.ad, n.tur, n.cuid or n.nesne_id)
            if anahtar in gorulen:
                continue
            gorulen.add(anahtar)
            cikti.append(n)
        if cikti:
            break               # stdout doluysa logu bir daha taramaya gerek yok
    if not cikti:
        return _csv_sonuclari(result_file)
    # Kayıtta GÖRÜNMEYEN nesneler sonuç CSV'sinden tamamlanır. Ölçüldü (saha,
    # 18.12.2026): adında satır sonu olan rapor kayda iki satıra bölünerek
    # yazılıyor, nesne satırı deseni tutmuyor ve nesne hiç okunmuyordu
    # (128.822 nesnede 1). CSV adı tırnak içinde taşır; iki kaynak kalan
    # 128.821 nesnede durum ve tür olarak birebir aynıydı.
    bilinen = {n.cuid or n.nesne_id for n in cikti}
    for n in _csv_sonuclari(result_file):
        kimlik = n.cuid or n.nesne_id
        if kimlik and kimlik not in bilinen:
            bilinen.add(kimlik)
            n.ad = " ".join(n.ad.split())
            cikti.append(n)
    return cikti


# Sonuç CSV'sinde açık hata metni. "No errors detected" tuzağı yüzünden
# bunlara ancak İYİ işaretler bulunamadıktan sonra bakılır.
_CSV_KOTU = ("could not", "cannot", "can not", "failed", "failure",
             "not promoted", "insufficient", "denied", "unable", "error")
_CSV_BASLIK = ("object name", "name", "nesne", "object")


def _csv_sonuclari(result_file: str) -> list[NesneSonucu]:
    """Sonuç CSV'sinden nesne dökümü — log'da nesne satırı yoksa son çare.

    Sütun düzeni ölçülmedi, bu yüzden sütun sırasına değil İÇERİĞE bakılır:
    ilk alan ad, ikinci alan tür sayılır, başarısızlık yalnız **açık bir
    hata metni** varsa işaretlenir. Yanlış "başarılı" demesin diye
    `is_sonucu` ayrıca açıklanamayan kısmi başarıyı hata sayar.
    """
    metin = _oku(result_file)
    if not metin.strip():
        return []
    cikti: list[NesneSonucu] = []
    try:
        satirlar = list(csv.reader(io.StringIO(metin)))
    except csv.Error:
        return []
    for alanlar in satirlar:
        if not alanlar or not (alanlar[0] or "").strip():
            continue
        if alanlar[0].strip().lower() in _CSV_BASLIK:
            continue                     # başlık satırı
        duz = " | ".join(a.strip() for a in alanlar)
        al = lambda i: alanlar[i].strip() if len(alanlar) > i else ""  # noqa: E731,B023
        # Sütun düzeni ÖLÇÜLDÜ (saha 17.12.2026, 2090 satırın hepsi 9 alan):
        #   ad, tür, SI_ID, CUID, örnek tipi, ÇÖZÜNÜRLÜK (Mapped/Copied/…),
        #   bağımlılık, COMMIT durumu, HATA metni
        if len(alanlar) >= 9:
            ok = durum_ok(al(7), al(8), al(5))
            cozum = al(5)
        else:
            # Ölçülmemiş (kısa) biçim: sütun adı bilinmiyor, içeriğe bakılır
            # — ama AD, TÜR, ID ve CUID sütunları hariç; nesne adı sonucu
            # etkilememeli.
            kuyruk = " | ".join(a.strip() for a in alanlar[4:]).lower()
            iyi = any(i in kuyruk for i in _PROMOSYON_IYI)
            ok = iyi or not any(k in kuyruk for k in _CSV_KOTU)
            cozum = alanlar[-1].strip()
        cikti.append(NesneSonucu(
            ad=al(0), tur=al(1), nesne_id=al(2), cuid=al(3), cozum=cozum,
            promosyon="" if ok else alanlar[-1].strip(),
            ok=ok, satir=duz))
    return cikti


@dataclass
class IsSonucu:
    """Bir paketin sonucu: yalnız 'oldu/olmadı' değil, NE olmadığı."""
    ok: bool = False
    durum: str = ""                  # Success | Partial Success | …
    kismi: bool = False              # gitti ama bir kısmı eksik
    nesneler: list = field(default_factory=list)
    gitmeyen: list = field(default_factory=list)
    engelleyici: list = field(default_factory=list)   # yapı/içerik düştü
    hafif: list = field(default_factory=list)         # yetki/kimlik düştü
    tasinan: int = 0
    neden: str = ""
    # lcm_cli sorgu basina 1000 nesnede kesince log'a tek satir dusuyor ve
    # sonuc dosyasinda kesilen nesnelerin IZI BILE OLMUYOR. (kirpilan, toplam)
    kirpilma: tuple = ()


_KIRPILMA = re.compile(
    r"returned\s+([\d.,]+)\s+objects?,\s*but\s+only\s+the\s+first\s+"
    r"([\d.,]+)\s+will\s+be\s+added", re.I)


def kirpilma_var_mi(log_file: str, result_file: str, stdout: str) -> tuple:
    """lcm_cli sorguyu 1000 nesnede kesmiş mi? (dönen, eklenen) ya da ().

    ÖLÇÜLDÜ (saha, 17.12.2026 10:22). lcm_cli log'una şunu yazdı:

        Query 1 returned 1.265 objects, but only the first 1.000 will be
        added to the promotion job. To add all objects turn off limit query
        batch size option or use TOP clause in query.

    265 klasör işe HİÇ girmedi; sonuç dosyasında satırları bile yok, iş
    "Partial Success" bile demedi ve paket BAŞARILI sayıldı. Gerçek bir
    göçte bu, raporların bir kısmının hedefte hiç oluşmaması ve kimsenin
    fark etmemesi demektir.

    Çare `limitQueryBatchSize=false` (ContentOptions.unlimited_batch) ama bu
    okuyucu yine de duruyor: bayrak onurlandırılmazsa sessiz kalmasın.

    Sayılar Avrupa biçiminde geliyor ("1.265"), ayraçlar atılır.
    """
    for metin in (_oku(log_file), stdout or "", _oku(result_file)):
        m = _KIRPILMA.search(metin or "")
        if m:
            def _say(x):
                return int(x.replace(".", "").replace(",", ""))
            try:
                return (_say(m.group(1)), _say(m.group(2)))
            except ValueError:
                return ()
    return ()


def klasor_engel_degil(n) -> bool:
    """Varsayılan engelleyicilik kuralı: taşınamayan KLASÖR göçü durdurmaz.

    Ölçüldü (saha, 17.12.2026): 1167 nesnelik iskelet işinde 8 klasör düştü
    ve kod kalan 49 paketin tamamını iptal etti. Oysa 8'in 5'i kişisel
    `~WebIntelligence`, 1'i bir kullanıcının kişisel klasörü, 2'si hedefte
    zaten duran örnek klasörleriydi. Hiçbiri gönderilecek içeriğin altında
    değildi.

    Klasörün eksikliği sessiz kalmaz: altındaki paket zaten kendi
    `Parent Id referenced does not exist` hatasını verir ve raporda görünür.
    Bir rapor ya da universe düştüyse karar değişmez — o gerçek eksiktir.
    """
    if n.hafif:
        return False
    return n.tur.strip().lower() != "folder"


def is_sonucu(log_file: str, result_file: str, stdout: str, code: int,
              partial_ok: bool = True, engelleyici_mi=None) -> IsSonucu:
    """İşin sonucunu NESNE DÖKÜMÜNE bakarak değerlendirir.

    ``Partial Success`` tek başına "göç başarısız" demek değildir; gerçek bir
    göçte iskelet paketi neredeyse her zaman kısmen başarılı döner. Karar
    hangi nesnenin gitmediğine bakılarak verilir:

    * yapı/içerik nesnesi (Folder, Webi, Universe…) düştüyse → **durulur**;
    * yalnız yetki/kimlik nesnesi düştüyse → **devam edilir**, hepsi yazılır;
    * döküm hiç okunamadıysa ya da hiçbir nesne gitmediyse → **durulur**
      (kanıt yokken devam etmek sessiz eksik göç demektir).

    `partial_ok=False` eski katı davranışı geri getirir.
    """
    ok, durum = basari_durumu(log_file, result_file, stdout, code)
    s = IsSonucu(ok=ok, durum=durum)
    s.nesneler = nesne_sonuclari(log_file, result_file, stdout)
    s.gitmeyen = [n for n in s.nesneler if not n.ok]
    s.tasinan = len(s.nesneler) - len(s.gitmeyen)
    # KIRPILMA KONTROLU ERKEN DONUSTEN ONCE: lcm_cli kesince isi BASARILI
    # bitiriyor (ok=True, durum="Success"), yani asagidaki "partial" dali hic
    # calismaz. Olculdu: saha 10:22'de 265 klasor boyle kayboldu.
    s.kirpilma = kirpilma_var_mi(log_file, result_file, stdout)
    if s.kirpilma:
        donen, eklenen = s.kirpilma
        s.kismi = True
        s.neden = ("lcm_cli sorguyu KESTI: %d nesne dondu, yalniz ilk %d'i "
                   "ise alindi — %d nesne hic gonderilmedi ve sonuc "
                   "dokumunde izi yok (limitQueryBatchSize=false ile "
                   "kalkar)" % (donen, eklenen, donen - eklenen))
        return s
    if ok or not durum.lower().startswith("partial"):
        return s
    # `engelleyici_mi` verilirse kararı o verir. Göç tarafı bunu, GİDECEK
    # paketlerin altında mı diye bakan bir süzgeçle doldurur: hedefte zaten
    # duran ya da hiçbir paketin altında olmayan bir klasörün düşmesi
    # kalan 49 paketi iptal ettirmemeli (saha, 17.12.2026).
    karar = engelleyici_mi if engelleyici_mi else (lambda n: not n.hafif)
    s.engelleyici = [n for n in s.gitmeyen if karar(n)]
    s.hafif = [n for n in s.gitmeyen if n not in s.engelleyici]
    if not s.nesneler:
        s.neden = ("nesne dökümü okunamadı — hangi nesnenin gitmediği "
                   "belirlenemedi")
    elif not s.gitmeyen:
        # lcm_cli "bir kısmı gitmedi" diyor ama dökümdeki her nesne başarılı
        # görünüyor: ELİMİZDE KANIT YOK. Devam etmek, neyin eksik olduğunu
        # bilmeden göçü sürdürmek olur — tam da yasaklanan şey.
        s.neden = ("iş kısmen başarılı ama dökümde gitmeyen nesne yok — "
                   "eksiğin ne olduğu belirlenemedi")
    elif s.tasinan == 0:
        s.neden = "hiçbir nesne taşınamadı"
    elif s.engelleyici:
        s.neden = "%d yapı/içerik nesnesi taşınamadı" % len(s.engelleyici)
    elif not partial_ok:
        s.neden = "%d nesne taşınamadı (katı kip)" % len(s.gitmeyen)
    else:
        s.ok, s.kismi = True, True
        s.neden = ("%d nesne taşındı; %d nesne gitmedi ama hiçbiri "
                   "göçü engellemiyor" % (s.tasinan, len(s.hafif)))
    return s


_ZINCIR = re.compile(
    r"Parent Id referenced does not exist"
    r"|Parent Id references missing object"
    r"|SI_PARENTID", re.I)
_COP_KUTUSU = re.compile(
    r"Recycle Bin|property SI_GUID .{0,80}is not unique", re.I | re.S)

GERI_DONUSUM_IPUCU = (
    "ÇÖZÜM: bu nesneler HEDEFİN GERİ DÖNÜŞÜM KUTUSUNDA duruyor (önceki bir "
    "denemede oluşturulup silinmiş). Kutuda durdukça aynı nesne yeniden "
    "yazılamaz. Hedef CMC → Recycle Bin → ilgili nesneleri kalıcı silin, "
    "sonra göçü yeniden başlatın.")


def zincirleme_mi(n) -> bool:
    """Bu nesne KENDİ hatası yüzünden değil, EBEVEYNİ düştüğü için mi düştü?

    ÖLÇÜLDÜ (saha, 17.12.2026 16:15): 188 + 357 klasör düştü ve ekran 545
    hata gösterdi. Gerçek hata yalnız ÜÇ nesnedeydi (iki kök klasör ve
    `BI Platform Auditing`); kalan 542 satır onların altındaki
    klasörlerin "babam yok" demesiydi:

        Parent Id referenced does not exist.
        Parent Id references missing object
        Object not found (15968) ... Parent Id references missing object
        The property list(s) 'SI_PARENTID' committed on the object ...

    Bu ayrım yapılmayınca sebep yanlış yerde arandı ("lcm_cli sırayı
    bozuyor" sanıldı). Oysa lcm_cli babayı ÖNCE yazmayı denemiş, baba başka
    bir sebepten reddedilmişti.
    """
    return bool(_ZINCIR.search(n.promosyon or ""))


def geri_donusum_mu(n) -> bool:
    """Nesne hedefin Geri Dönüşüm Kutusu'nda durduğu için mi yazılamadı?

    ÖLÇÜLDÜ (aynı koşu). lcm_cli iki biçimde söylüyor:

        The object you are trying to promote may be available in the
        Recycle Bin. Delete the object from the Recycle Bin and try again.

        The property SI_GUID of info object with id number 15968 is not
        unique. Table = 'dbo.CMS_InfoObjects7'. Column = 'SI_GUID'.

    İkincisi aynı durumun veritabanı yüzü: silinen nesne kutuda GUID'ini
    koruyor, CUID eşlemesine girmiyor (o yüzden `Mapped` değil `Copied`
    görünüyor) ama yeniden yazılmak istenince GUID çakışıyor.
    """
    return bool(_COP_KUTUSU.search(n.promosyon or ""))


def kok_ve_zincir(gitmeyen: list) -> tuple[list, list]:
    """Gitmeyenleri (kök sebepler, zincirleme düşenler) diye ayırır."""
    kok = [n for n in gitmeyen if not zincirleme_mi(n)]
    zincir = [n for n in gitmeyen if zincirleme_mi(n)]
    return kok, zincir


# Ekrana basılan sebep metninin tavanı. 220 idi ve SAP'ın cümlesi tam sebebin
# başladığı yerde kesiliyordu ("... with id number '23' because…" — saha,
# 18.12.2026); kullanıcı sebebi görmek için dosya açmak zorunda kalıyordu.
_GEREKCE_TAVANI = 600
_ORNEK_SAYISI = 3
_AD_VE_SAYI = re.compile(r"'[^']*'|\d+")


def _gerekce(n) -> str:
    """Nesnenin düşme sebebi: tek satır, tavanı aşarsa kırpılmış."""
    metin = " ".join((n.promosyon or n.cozum or "sebep yazılmamış").split())
    if len(metin) > _GEREKCE_TAVANI:
        metin = metin[:_GEREKCE_TAVANI - 1] + "…"
    return metin


def _sebebe_gore(nesneler: list) -> list[list]:
    """Nesneleri AYNI sebebi paylaşanlar bir arada olacak şekilde gruplar.

    Sebep cümlesinde yalnız nesne adı ve numaralar değişir; onlar silinince
    kalan kalıp anahtardır. Sıra korunur: ilk görülen sebep ilk grup.
    """
    gruplar: dict = {}
    for n in nesneler:
        kalip = _AD_VE_SAYI.sub("#", _gerekce(n))
        gruplar.setdefault(kalip, []).append(n)
    return list(gruplar.values())


def gitmeyen_ozeti(gitmeyen: list, en_fazla: int = 6) -> list[str]:
    """Gitmeyen nesneleri log'a basılacak satırlara çevirir.

    KÖK SEBEPLER ÖNCE. Zincirleme düşenler tek satırda sayılır: 545 satırlık
    "Parent Id" listesi asıl üç hatayı gömüyordu (saha, 17.12.2026).
    """
    kok, zincir = kok_ve_zincir(gitmeyen)
    satirlar = []
    if kok and zincir:
        satirlar.append("ASIL SEBEP %d nesnede; kalan %d nesne onların "
                        "ALTINDA olduğu için düştü:" % (len(kok), len(zincir)))
    gruplar = _sebebe_gore(kok or gitmeyen)
    for grup in gruplar[:en_fazla]:
        ilk = grup[0]
        if len(grup) == 1:
            satirlar.append("%s (%s) — %s" % (ilk.ad, ilk.tur, _gerekce(ilk)))
            continue
        satirlar.append("%d nesne AYNI SEBEPLE gitmedi — %s"
                        % (len(grup), _gerekce(ilk)))
        ornek = ", ".join("%s (%s)" % (n.ad, n.tur)
                          for n in grup[:_ORNEK_SAYISI])
        if len(grup) > _ORNEK_SAYISI:
            ornek += " … ve %d nesne daha" % (len(grup) - _ORNEK_SAYISI)
        satirlar.append("   bunlar: " + ornek)
    kalan = sum(len(g) for g in gruplar[en_fazla:])
    if kalan:
        satirlar.append("… ve başka sebeplerle %d nesne daha (tamamı raporda)"
                        % kalan)
    if kok and zincir:
        satirlar.append("+ %d klasör/nesne yalnız üst klasörü yazılamadığı "
                        "için düştü (kök sebep giderilince kendiliğinden "
                        "geçer)" % len(zincir))
    elif zincir and not kok:
        satirlar.append("(hepsi 'üst klasör hedefte yok' hatası — üst "
                        "klasörü taşıyan paket önce gitmeli)")
    if any(geri_donusum_mu(n) for n in gitmeyen):
        satirlar.append(GERI_DONUSUM_IPUCU)
    return satirlar


# ------------------------------------------------------- net durum (çok iş)
# Neden var — saha, 18.12.2026: 456 iş bitmişti, ekranda dördü "HATA"
# görünüyordu ve ne kadar içeriğin eksik olduğu bilinmiyordu. Kayıtlar elle
# sayılınca çıkan: sorgulara konan 5.838 nesnenin HEPSİ geçmişti; düşen 59
# nesnenin tamamı lcm_cli'nin BAĞIMLILIK diye kendiliğinden eklediği
# nesnelerdi (geçmiş yayın çıktıları ve bir paylaşılan öge), ve aynı nesne iki
# işte düştüğü için iki kez sayılıyordu. İş başına döküm bu soruyu
# yanıtlayamaz; işlerin birlikte okunması gerekir.
_SORGU_IDLERI = re.compile(r"SI_ID\s+IN\s*\(([\d,\s]+)\)", re.I)
_GORUNMEYEN_TAVANI = 20


def sorgu_idleri(metin: str) -> set:
    """lcm_cli kaydındaki iş sorgusunun istediği SI_ID'ler.

    Bunlar işin KENDİ nesneleridir; sonuç dosyasındaki geri kalan her şeyi
    lcm_cli bağımlılık olarak eklemiştir.
    """
    idler: set = set()
    for m in _SORGU_IDLERI.finditer(metin or ""):
        idler.update(p for p in re.split(r"[,\s]+", m.group(1)) if p)
    return idler


@dataclass
class NetDurum:
    """Birden çok işin kaydı birlikte okununca çıkan tekil sayım."""
    is_sayisi: int = 0
    istenen: int = 0               # sorgulara konan tekil nesne
    gecen: int = 0                 # bunlardan en az bir işte geçen
    kendi_dusen: list = field(default_factory=list)       # NesneSonucu
    gorunmeyen: list = field(default_factory=list)        # (iş, SI_ID)
    bagimlilik_dusen: list = field(default_factory=list)  # NesneSonucu
    sonradan_gecen: int = 0        # bir işte düşüp başka işte geçen


def net_durum(isler: list) -> NetDurum:
    """`[(iş adı, sorgu id'leri, [NesneSonucu])]` → tekil net durum.

    Bir nesne hangi işte olursa olsun BİR KEZ geçtiyse eksik değildir; iki
    işte düştüyse tek eksiktir. Kullanıcı/grup/erişim seviyesi bu sayımın
    dışındadır (içeriği etkilemezler, ayrıca raporlanırlar). Hiç nesnesi
    okunamayan iş (sürüyor ya da kaydı yarım) sayıma girmez — yoksa bütün
    nesneleri "sonuç satırı yok" diye eksik görünürdü.
    """
    istenen: set = set()
    gecen: set = set()
    guvenlik: set = set()
    dusen: dict = {}
    satirsiz: list = []
    okunan_is = 0
    for ad, birincil, nesneler in isler:
        if not nesneler:
            continue
        okunan_is += 1
        gorulen = set()
        for n in nesneler:
            kimlik = n.nesne_id or n.cuid
            if not kimlik:
                continue
            gorulen.add(kimlik)
            if (n.tur or "").strip().lower() in GUVENLIK_TURLERI:
                guvenlik.add(kimlik)
            elif n.ok:
                gecen.add(kimlik)
            else:
                dusen.setdefault(kimlik, n)
        istenen |= set(birincil)
        satirsiz += [(ad, k) for k in sorted(set(birincil) - gorulen)]
    istenen -= guvenlik
    hic = {k: n for k, n in dusen.items() if k not in gecen}
    gorunmeyen, sayilan = [], set()
    for ad, k in satirsiz:
        if k in gecen or k in dusen or k in guvenlik or k in sayilan:
            continue
        sayilan.add(k)
        gorunmeyen.append((ad, k))
    return NetDurum(
        is_sayisi=okunan_is, istenen=len(istenen),
        gecen=len(istenen & gecen),
        kendi_dusen=[n for k, n in hic.items() if k in istenen],
        gorunmeyen=gorunmeyen,
        bagimlilik_dusen=[n for k, n in hic.items() if k not in istenen],
        sonradan_gecen=len(set(dusen) & gecen))


def _tur_sayimi(nesneler: list) -> str:
    sayim: dict = {}
    for n in nesneler:
        sayim[n.tur] = sayim.get(n.tur, 0) + 1
    return ", ".join("%s×%d" % (k, v) for k, v in
                     sorted(sayim.items(), key=lambda x: (-x[1], x[0])))


def net_durum_satirlari(nd: NetDurum) -> list[str]:
    """Net durumu ekrana ve rapora yazılacak satırlara çevirir."""
    s = ["NET DURUM — %d işin kaydı birlikte okundu (her nesne bir kez "
         "sayılır)" % nd.is_sayisi]
    if nd.istenen:
        s.append("İşlerin kendi nesneleri (sorguya konanlar): %d nesne — "
                 "giden %d, gitmeyen %d, sonuç satırı olmayan %d"
                 % (nd.istenen, nd.gecen, len(nd.kendi_dusen),
                    len(nd.gorunmeyen)))
    else:
        s.append("İş sorguları kayıtta bulunamadı; kendi nesnesi / bağımlılık "
                 "ayrımı yapılamadı (aşağıdakilerin hepsi tek listede).")
    if nd.kendi_dusen:
        s.append("GİTMEYEN KENDİ NESNELERİ — gerçek eksik (%s):"
                 % _tur_sayimi(nd.kendi_dusen))
        s += ["   ! " + x for x in gitmeyen_ozeti(nd.kendi_dusen)]
    if nd.gorunmeyen:
        liste = "; ".join("iş %s → SI_ID %s" % g
                          for g in nd.gorunmeyen[:_GORUNMEYEN_TAVANI])
        if len(nd.gorunmeyen) > _GORUNMEYEN_TAVANI:
            liste += " … ve %d nesne daha" % (len(nd.gorunmeyen)
                                              - _GORUNMEYEN_TAVANI)
        s.append("SONUÇ SATIRI OLMAYAN — sorguda vardı, lcm_cli sonucunu hiç "
                 "yazmadı (kaynakta silinmiş ya da işe alınmamış olabilir): "
                 + liste)
    if nd.bagimlilik_dusen:
        baslik = ("Bağımlılık olarak gelip hiçbir işte geçemeyen: %d nesne "
                  "(%s). Bunlar sorguda YOKTU; lcm_cli kendisi ekledi:"
                  if nd.istenen else
                  "Hiçbir işte geçemeyen: %d nesne (%s):")
        s.append(baslik % (len(nd.bagimlilik_dusen),
                           _tur_sayimi(nd.bagimlilik_dusen)))
        s += ["   ! " + x for x in gitmeyen_ozeti(nd.bagimlilik_dusen)]
    elif nd.istenen:
        s.append("Bağımlılık olarak gelen nesnelerde eksik yok.")
    if nd.sonradan_gecen:
        s.append("%d nesne bir işte düştü ama başka bir işte geçti — eksik "
                 "değil." % nd.sonradan_gecen)
    s.append("(Kullanıcı, grup ve erişim seviyesi hataları bu özetin "
             "dışındadır.)")
    return s


def klasor_sayimi(nesneler: list) -> tuple[int, int, int]:
    """(oluşturulan, zaten var olan, düşen) KLASÖR sayıları.

    `Commit is not required` "kuruldu" DEMEK DEĞİLDİR, "hedefte zaten vardı"
    demektir. Klasörün gerçekten OLUŞTUĞU yalnız `Copied` + başarılı
    satırdan anlaşılır. Ölçüldü: 10:22 koşusunda 993 klasör "başarılı"
    göründü ve hedefte TEK KLASÖR oluşmamıştı; 16:15 koşusunda 146
    "başarılı" satırın hepsi kullanıcı/gruptu.
    """
    def _klasor(n):
        return (n.tur or "").strip().lower() in KLASOR_TURLERI
    olusan = sum(1 for n in nesneler if _klasor(n) and n.ok
                 and (n.cozum or "").startswith("Copied"))
    vardi = sum(1 for n in nesneler if _klasor(n) and n.ok
                and (n.cozum or "").startswith("Mapped"))
    dusen = sum(1 for n in nesneler if _klasor(n) and not n.ok)
    return olusan, vardi, dusen


# ------------------------------------------------------------------ iş
def run_import(cms: str, user: str, password: str, auth: str, indir: str,
               packages: list[ImpPackage], resume: bool = True,
               overwrite: bool = True, timeout_s: int = 3600,
               partial_ok: bool = True,
               options: Optional[ContentOptions] = None,
               progress: Optional[Callable[[int, int, str], None]] = None,
               log: Optional[Callable[[str], None]] = None,
               cancel: Optional[Callable[[], bool]] = None) -> ImpResult:
    """Paketleri hedef CMS'e sırayla yükler. Durdurulabilir, devam edebilir."""
    res = ImpResult(indir=indir, packages=packages)

    # Plan HER ZAMAN diske yazılır — ortam bozuksa bile kullanıcı ne
    # olacağını görsün (dışa aktarmada bu ders ölçülerek alındı).
    try:
        os.makedirs(indir, exist_ok=True)
        with open(os.path.join(indir, "GERI-YUKLEME-PLANI.md"), "w",
                  encoding="utf-8") as f:
            f.write(plan_markdown(packages, cms))
    except OSError:
        pass

    lcm = find_lcm_cli()
    if not lcm:
        res.message = lcm_environment_status()[1]
        return res
    if not packages:
        res.message = "Klasörde .lcmbiar dosyası yok."
        return res

    logs_dir = os.path.join(indir, "_loglar_geri")
    os.makedirs(logs_dir, exist_ok=True)
    if log:
        log("İçerik seçenekleri: " + (options or ContentOptions()).summary())

    lcm_run.eski_gecici_klasorleri_sil()     # önceki çökmenin artıkları
    tmpdir = tempfile.mkdtemp(prefix="geriprops_")
    # lcm_cli iş sonunda LCMBIAR parolası sorabiliyor; cevapsız kalırsa asılır.
    stdin_file = os.path.join(tmpdir, "stdin.txt")
    with open(stdin_file, "w", encoding="ascii") as f:
        f.write("\n\n")

    state = _load_state(indir) if resume else {}
    if state.get("bozuk") and log:
        log("!!! DİKKAT: bu klasördeki durum kaydı (_geri_durum.json) "
            "okunamadı. Hangi paketlerin yüklendiği bilinmiyor — hepsi "
            "baştan yüklenecek.")
    from .cms_migrate import durum_baska_sisteme_mi_ait
    baska = durum_baska_sisteme_mi_ait(state, hedef=cms)
    if baska:
        state = {}
        if log:
            log("!!! DİKKAT: %s. Önceki kayıt DEVRALINMADI — bütün paketler "
                "bu hedefe baştan yüklenecek." % baska)
    prev = state.get("paketler", {})
    total = len(packages)

    try:
        for i, pkg in enumerate(packages, 1):
            if cancel and cancel():
                for rest in packages[i - 1:]:
                    if rest.status == "bekliyor":
                        rest.status = "iptal"
                if log:
                    log("Kullanıcı durdurdu; kalanlar 'iptal' işaretlendi.")
                break

            if resume and prev.get(pkg.filename, {}).get("durum") == "tamam":
                pkg.status = "tamam"
                pkg.note = "önceki çalışmadan devralındı"
                if log:
                    log(f"[{i}/{total}] ATLANDI (zaten yüklendi): {pkg.label}")
                if progress:
                    progress(i, total, pkg.label)
                continue

            if log:
                log(f"[{i}/{total}] {pkg.filename}  →  {pkg.label}"
                    + ("   [İSKELET — klasörler ve yetkiler]"
                       if pkg.is_skeleton else ""))
            log_file = os.path.join(logs_dir, pkg.filename + ".log")
            res_file = os.path.join(logs_dir, pkg.filename + ".sonuc.txt")
            # Önceki koşunun kayıtlarını sil: lcm_cli erken ölürse eski
            # dosya yeni koşunun kanıtı sanılır (göç tarafında ölçüldü,
            # saha 17.12.2026 11:49 — teşhis tamamen yanıltıcı oldu).
            for _eski in (log_file, res_file, log_file + ".stdout.txt"):
                try:
                    os.remove(_eski)
                except OSError:
                    pass
            props = _write_props(cms, user, password, auth, pkg, log_file,
                                 res_file, tmpdir, overwrite, options)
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
            # Konsol çıktısını diske yaz: nesne dökümü çoğu kez yalnız orada.
            try:
                with open(log_file + ".stdout.txt", "w", encoding="utf-8",
                          errors="replace") as _s:
                    _s.write(stdout or "")
            except OSError:
                pass

            if iptal_edildi:
                pkg.status = "iptal"
                pkg.note = ("kullanıcı durdurdu — hedefte YARIM kalmış "
                            "olabilir, bu paketi yeniden yükleyin")
                if log:
                    log("   durduruldu — bu paket yeniden yüklenmeli")
            else:
                # Karar nesne dökümüne bakılarak verilir: "Partial Success"
                # tek başına "yüklenemedi" demek değildir. Bkz. is_sonucu.
                sonuc = is_sonucu(log_file, res_file, stdout, code,
                                  partial_ok=partial_ok,
                                  engelleyici_mi=klasor_engel_degil)
                is_durumu = sonuc.durum
                pkg.gitmeyen = list(sonuc.gitmeyen)
                if sonuc.ok:
                    pkg.status = "kismi" if sonuc.kismi else "tamam"
                    n = sonuc.tasinan or _promoted_count(res_file)
                    if sonuc.kismi:
                        pkg.note = sonuc.neden
                    elif n:
                        pkg.note = f"{n} nesne"
                    if log:
                        log(f"   {'KISMİ' if sonuc.kismi else 'tamam'} — "
                            f"{pkg.seconds:.0f} sn"
                            + (f", {n} nesne" if n else ""))
                        for satir in gitmeyen_ozeti(sonuc.gitmeyen):
                            log("      ! " + satir)
                else:
                    pkg.status = "hata"
                    if not pkg.note:
                        pkg.note = ((sonuc.neden + " — ") if sonuc.neden else "") \
                            + _diagnose(log_file, res_file, stdout, code,
                                        is_durumu)
                    if log:
                        log(f"   HATA: {pkg.note}")
                        for satir in gitmeyen_ozeti(sonuc.engelleyici
                                                    or sonuc.gitmeyen):
                            log("      ! " + satir)
                    # İSKELET DÜŞERSE DUR. Klasörler kurulmadan içerik
                    # yüklenirse ağaç yanlış yerde oluşur ve geri alması
                    # elle temizlik demektir.
                    if pkg.is_skeleton:
                        for rest in packages[i:]:
                            rest.status = "iptal"
                            rest.note = "iskelet yüklenemediği için başlanmadı"
                        if log:
                            log("   İSKELET YÜKLENEMEDİ — kalan paketlere "
                                "BAŞLANMADI (klasörler yanlış yerde oluşmasın)")
                        _save_state(indir, packages, cms)
                        if progress:
                            progress(i, total, pkg.label)
                        break
            _save_state(indir, packages, cms)
            write_report(indir, packages, cms, options)   # iş sürerken de
            if progress:
                progress(i, total, pkg.label)
    finally:
        # Klasör İÇİNDEKİLERLE silinir: iş Ctrl+C ile kesilse bile parolalı
        # .properties dosyası diskte kalmaz (kod denetimi Y1).
        shutil.rmtree(tmpdir, ignore_errors=True)

    _save_state(indir, packages, cms)
    res.report_path = write_report(indir, packages, cms, options)
    res.ok = res.done > 0 and res.failed == 0
    res.message = (f"{res.done} paket yüklendi"
                   + (f" ({res.partial} tanesi eksiksiz değil)"
                      if res.partial else "")
                   + (f", {res.failed} hata" if res.failed else "")
                   + (f", {res.pending} yapılmadı" if res.pending else "")
                   + "."
                   + (f" {res.missing_objects} nesne taşınamadı — raporda "
                      "adlarıyla duruyor." if res.missing_objects else ""))
    return res


def _oku(yol: str) -> str:
    """lcm_cli kayıt/sonuç dosyasını okur (kod sayfası: `lcm_run.cikti_coz`)."""
    return lcm_run.dosya_oku(yol)


# ----------------------------------------------------------------- rapor
def write_report(indir: str, packages: list[ImpPackage],
                 hedef: str = "",
                 options: Optional[ContentOptions] = None) -> str:
    """Ne yüklendi, ne kaldı — tek dosyada."""
    yol = os.path.join(indir, "GERI-YUKLEME-RAPORU.md")
    tamam = [p for p in packages if p.status in ("tamam", "kismi")]
    kismi = [p for p in packages if p.status == "kismi"]
    hata = [p for p in packages if p.status == "hata"]
    kalan = [p for p in packages if p.status in ("bekliyor", "iptal")]
    gitmeyen_var = [p for p in packages if p.gitmeyen]
    s = ["# Geri yükleme raporu", "",
         f"**Zaman:** {time.strftime('%Y-%m-%d %H:%M:%S')}  "]
    if hedef:
        s.append(f"**Hedef CMS:** `{hedef}`  ")
    s += [f"**Paket klasörü:** `{indir}`", "",
          f"- ✅ yüklendi: **{len(tamam)}**",
          f"- ⚠ eksiksiz değil (kısmi): **{len(kismi)}**",
          f"- ❌ hata: **{len(hata)}**",
          f"- ⏳ yapılmadı: **{len(kalan)}**",
          f"- taşınamayan nesne: **{sum(len(p.gitmeyen) for p in packages)}**",
          f"- içerik seçenekleri: {(options or ContentOptions()).summary()}",
          ""]
    s.append("| # | Dosya | Klasör | Durum | Süre | Not |")
    s.append("|---|---|---|---|---:|---|")
    for p in packages:
        isaret = {"tamam": "✅", "kismi": "⚠", "hata": "❌"}.get(p.status, "⏳")
        s.append(f"| {p.order} | `{p.filename}` | {p.label} | "
                 f"{isaret} {p.status} | {p.seconds:.0f} sn | {p.note} |")
    s.append("")
    if gitmeyen_var:
        s += ["## Taşınamayan nesneler", "",
              "Gerekçe sütunu **SAP'ın kendi metnidir**. Yetki/kimlik",
              "nesneleri (kullanıcı, grup, erişim seviyesi) hedefte zaten",
              "varsa ya da AD kimliği kurulu değilse lcm_cli onları atlar;",
              "klasör ağacı ve içerik yine de gider. Listede bir klasör ya",
              "da rapor varsa o paket **yeniden yüklenmeli**.", "",
              "| Paket | Nesne | Tür | CUID | SAP'ın gerekçesi |",
              "|---|---|---|---|---|"]
        for p in gitmeyen_var:
            for n in p.gitmeyen:
                gerekce = " ".join((getattr(n, "promosyon", "")
                                    or getattr(n, "cozum", "")
                                    or "—").split()).replace("|", "/")
                s.append("| `%s` | %s | %s | `%s` | %s |"
                         % (p.filename,
                            str(getattr(n, "ad", "")).replace("|", "/"),
                            getattr(n, "tur", ""), getattr(n, "cuid", ""),
                            gerekce))
        s.append("")
    if hata or kalan:
        s += ["## Yeniden denemek için", "",
              "Aynı komutu/düğmeyi yeniden çalıştırın: tamamlananlar "
              "atlanır, yalnız hata alan ve yapılmayan paketler denenir.",
              "Ayrıntılı günlükler `_loglar_geri` klasöründe.", ""]
    metin = "\n".join(s)
    return yol if lcm_run.atomik_yaz(yol, lambda f: f.write(metin)) else ""
