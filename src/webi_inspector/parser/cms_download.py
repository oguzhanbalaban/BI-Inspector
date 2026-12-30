"""CMS'ten WebI raporlarını .wid olarak indirme (BOE Java SDK köprüsü).

Java yardımcı programı (tools/cms-downloader/CmsDownloader.java) BOE Java SDK
ile CMS'e bağlanır ve raporları indirir. Bu modül onu çağırır, stdout'undaki
olay satırlarını ayrıştırıp ilerlemeyi bildirir.

Parola ASLA komut satırına yazılmaz — Java sürecine stdin üzerinden verilir,
böylece işlem listesinde/loglarda görünmez.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
import threading
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Callable, Optional

AUTH_TYPES = ["secEnterprise", "secLDAP", "secWinAD", "secSAPR3"]

# BOE kurulumunun bulunabileceği kök klasörler
_BOE_HINTS = [
    r"C:\Program Files (x86)\SAP BusinessObjects\SAP BusinessObjects Enterprise XI 4.0",
    r"C:\Program Files\SAP BusinessObjects\SAP BusinessObjects Enterprise XI 4.0",
    r"D:\SAP BusinessObjects\SAP BusinessObjects Enterprise XI 4.0",
    r"E:\SAP BusinessObjects\SAP BusinessObjects Enterprise XI 4.0",
]

# BOE kurulumu içindeki gömülü SAP JVM konumları (BO sunucularında Java
# PATH/JAVA_HOME'da olmaz ama kurulum kendi JVM'ini getirir — Java 8).
_BUNDLED_JVM_RELPATHS = [
    r"win64_x64\sapjvm\bin\java.exe",
    r"win64_x64\sapjvm\jre\bin\java.exe",
    r"win32_x86\sapjvm\bin\java.exe",
    r"win32_x86\sapjvm\jre\bin\java.exe",
    r"win64_x64\jdk\bin\java.exe",
    r"win32_x86\jdk\bin\java.exe",
    r"jdk\bin\java.exe",
    r"jre\bin\java.exe",
    r"sapjvm\bin\java.exe",
]


def boe_roots() -> list[str]:
    """Sistemdeki olası BOE kurulum köklerini bulur.

    Sıra: Ayarlar > ortam değişkenleri > bilinen kurulum yolları.
    """
    from . import settings

    roots: list[str] = []

    def add(p: str | None):
        if p and os.path.isdir(p) and p not in roots:
            roots.append(p)

    add(settings.get_path("boe_home"))
    for var in ("BOE_HOME", "BOBJ_HOME", "BUSINESSOBJECTS_HOME"):
        add(os.environ.get(var))
    for h in _BOE_HINTS:
        add(h)
    # Program Files altında "SAP BusinessObjects\...Enterprise..." ara
    bases = [os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
             "C:\\", "D:\\", "E:\\"]
    for base in bases:
        if not base or not os.path.isdir(base):
            continue
        sap = os.path.join(base, "SAP BusinessObjects")
        if not os.path.isdir(sap):
            continue
        try:
            for d in sorted(os.listdir(sap)):
                if "Enterprise" in d:
                    add(os.path.join(sap, d))
        except OSError:
            pass
    return roots


@dataclass
class DownloadResult:
    ok: bool = False
    downloaded: int = 0
    skipped: int = 0
    failed: int = 0
    total: int = 0
    outdir: str = ""
    errors: list[str] = field(default_factory=list)
    message: str = ""


@dataclass
class FolderInfo:
    path: str
    count: int          # bu klasör ve altındaki toplam WebI rapor sayısı
    depth: int
    folder_id: int = 0  # CMS SI_ID (lcm_cli si_ancestor sorgusu için)


@dataclass
class FolderListResult:
    ok: bool = False
    folders: list[FolderInfo] = field(default_factory=list)
    message: str = ""


# ---------------------------------------------------------------- ortam
def find_boe_lib() -> Optional[str]:
    """BOE Java SDK jar klasörünü (java/lib) bulur."""
    from . import settings

    s = settings.get_path("boe_java_lib")
    if s and os.path.isdir(s):
        return s
    env = os.environ.get("BOE_JAVA_LIB")
    if env and os.path.isdir(env):
        return env
    for base in boe_roots():
        lib = os.path.join(base, "java", "lib")
        if os.path.isdir(lib) and os.path.exists(os.path.join(lib, "cesession.jar")):
            return lib
    return None


_LCM_CLI_RELPATHS = [
    r"win64_x64\scripts\lcm_cli.bat",
    r"win32_x86\scripts\lcm_cli.bat",
]


def find_lcm_cli() -> Optional[str]:
    """Promotion Management komut satırı aracı lcm_cli.bat yolunu bulur.

    Sıra: LCM_CLI ortam değişkeni > BOE kurulumundaki win64_x64\\scripts.
    lcm_cli.bat bir SUNUCU bileşenidir; yalnız istemci araçları kurulu
    makinelerde bulunmaz.
    """
    from . import settings

    s = settings.get_path("lcm_cli")
    if s:
        return s
    env = os.environ.get("LCM_CLI")
    if env and os.path.exists(env):
        return env
    for base in boe_roots():
        for rel in _LCM_CLI_RELPATHS:
            cand = os.path.join(base, rel)
            if os.path.exists(cand):
                return cand
    return None


def find_sl_sdk() -> Optional[str]:
    """Semantic Layer SDK jar klasörünü bulur (universe içeriğini okumak için).

    Sıra: Ayarlar > SL_SDK_LIB ortam değişkeni > proje içi tools/slsdk/lib >
    BOE kurulumundaki 'SL SDK' klasörü.
    """
    from . import settings

    s = settings.get_path("sl_sdk_lib")
    if s and os.path.isdir(s):
        return s
    env = os.environ.get("SL_SDK_LIB")
    if env and os.path.isdir(env):
        return env
    # exe içine paketlenmiş ya da proje ağacındaki kopya
    cands = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cands.append(os.path.join(base, "slsdk_lib"))
    here = os.path.dirname(os.path.abspath(__file__))
    cands.append(os.path.abspath(
        os.path.join(here, "..", "..", "..", "tools", "slsdk", "lib")))
    for base in boe_roots():
        cands.append(os.path.join(base, "SL SDK", "java"))
        cands.append(os.path.join(base, "SL SDK", "eclipse", "plugins"))
    for c in cands:
        if os.path.isdir(c) and any(
                n.startswith("com.sap.sl.sdk.authoring") for n in os.listdir(c)):
            return c
    return None


# SL SDK'nin kullandığı XML ayrıştırıcısı. SDK'nın META-INF/services kaydı bu
# sınıfı işaret eder ama sınıfın kendisi 144 jar'lık SL SDK paketinde
# bulunmayabilir. Eksikse universe okuma daha şifre çözmeye gelmeden
# "No valid parser classes found in resource
#  /META-INF/services/org.xmlpull.v1.XmlPullParserFactory" ile düşer
# (2026-08-21 canlı CMS testi: 26/26 universe bu yüzden yerel okumada kaldı —
#  ayrıntı: docs/CMS-TEST-2026-08-21.md).
_XMLPULL_ENTRY = "org/xmlpull/mxp1/MXParserFactory.class"
_XMLPULL_HINTS = ("xpp3", "xmlpull", "kxml")
_xmlpull_cache: list = []      # boş = aranmadı; [yol] ya da [None] = sonuç


#: Data Access "Connection Server" jar'ları. SL SDK bir universe'ü açarken
#: veri bağlantısını çözmek için `CsService`yi kurar; o da
#: `com.sap.connectivity.cs.core.ConnectionServer` sınıfını ister. Bu sınıf
#: `<BOE>\java\lib` altında DEĞİL, `dataAccess\connectionServer\java\cs_core.jar`
#: içindedir. Eksikse SDK şunu verir (2026-08-26 canlı testi, 26/26 universe):
#:
#:   UnsupportedOperationException: csEX
#:     at ConnectionServer.getImplementation(...)
#:     at CsService.<init>(CsService.java:429)
#:   caused by ClassNotFoundException: com.sap.connectivity.cs.core.ConnectionServer
#:
#: Ayrıntı: docs/CMS-TEST-2026-08-26.md
_CS_ENTRY = "com/sap/connectivity/cs/core/ConnectionServer.class"
_cs_cache: list = []           # boş = aranmadı; [yol] ya da [None] = sonuç


#: Connection Server'ın YEREL (native) kütüphaneleri. Jar'lar ayağa kalksa
#: bile veri bağlantısını çözmek için `cs_jni.dll` ve bağımlılıkları gerekir.
#: Eksikse iki ayrı yüzle karşımıza çıkıyor (2026-08-26, 4. canlı test):
#:
#:   no cs_jni in java.library.path:[…]                    (yerel okuma)
#:   CSError: Interface requested not found : csOCA        (CMS'ten çekme)
#:   CSError: Specified network layer is invalid : ODBC
#:
#: ÖLÇÜLEN ÇÖZÜM — üçü birden gerekiyor, ikisi yetmiyor:
#:   1) -Djava.library.path=<BOE>\win64_x64        → cs_jni.dll bulunur
#:   2) PATH'e aynı klasör                         → BAĞIMLI dll'leri bulunur
#:      (yalnız 1 varken: "cs_jni.dll: Can't find dependent libraries")
#:   3) -Dbusinessobjects.connectivity.directory=<BOE>\dataAccess\connectionServer
#:      → cs.cfg / .prm dosyaları bulunur (özellik adı cs_core.jar'dan okundu)
#: Ayrıntı: docs/CMS-TEST-2026-08-26c.md
_CS_NATIVE = "cs_jni.dll"
_native_cache: list = []


def find_cs_native_dir(java_exe: Optional[str] = None) -> Optional[str]:
    """``cs_jni.dll``in bulunduğu mimari klasörünü döndürür (win64_x64 / win32_x86).

    Mimari JVM ile UYUŞMALI: 64-bit JVM 32-bit dll yükleyemez. Bu yüzden önce
    `java_exe` yolundaki mimari adı kullanılır; belirlenemezse 64-bit tercih
    edilir. ``CS_NATIVE_DIR`` ortam değişkeni her şeyin önüne geçer.
    """
    if _native_cache:
        return _native_cache[0]

    env = os.environ.get("CS_NATIVE_DIR")
    if env and os.path.exists(os.path.join(env, _CS_NATIVE)):
        _native_cache.append(env)
        return env

    jl = (java_exe or "").lower().replace("/", "\\")
    if "win64_x64" in jl:
        archs = ["win64_x64"]
    elif "win32_x86" in jl:
        archs = ["win32_x86"]
    else:
        archs = ["win64_x64", "win32_x86"]

    for base in boe_roots():
        for arch in archs:
            d = os.path.join(base, arch)
            if os.path.exists(os.path.join(d, _CS_NATIVE)):
                _native_cache.append(d)
                return d
    _native_cache.append(None)
    return None


def find_connection_server_dir() -> Optional[str]:
    """Connection Server jar'larının bulunduğu klasörü döndürür.

    Sıra: ``CS_JARS_DIR`` ortam değişkeni > her BOE kurulumunda
    ``dataAccess/connectionServer/java``. Klasör, ``cs_core.jar``ın gerçekten
    aradığımız sınıfı taşıdığı doğrulanarak seçilir.
    """
    if _cs_cache:
        return _cs_cache[0]

    cands = []
    env = os.environ.get("CS_JARS_DIR")
    if env:
        cands.append(env)
    for base in boe_roots():
        cands.append(os.path.join(base, "dataAccess", "connectionServer", "java"))

    for d in cands:
        if not os.path.isdir(d):
            continue
        try:
            jars = [n for n in os.listdir(d) if n.lower().endswith(".jar")]
        except OSError:
            continue
        # Önce cs_core.jar'ı dene; adı tutmazsa hepsini tara.
        jars.sort(key=lambda n: (0 if "cs_core" in n.lower() else 1, n))
        for n in jars:
            try:
                with zipfile.ZipFile(os.path.join(d, n)) as z:
                    if _CS_ENTRY in z.namelist():
                        _cs_cache.append(d)
                        return d
            except Exception:      # noqa: BLE001 — bozuk jar'ı atla
                continue
    _cs_cache.append(None)
    return None


def find_xmlpull_provider(sdk: Optional[str] = None,
                          boe_lib: Optional[str] = None) -> Optional[str]:
    """``org.xmlpull.mxp1.MXParserFactory`` sınıfını içeren jar'ı bulur.

    Sıra: ``XMLPULL_JAR`` ortam değişkeni > SL SDK klasörü > BOE ``java/lib``
    (ve ``external``) > BOE kurulumundaki diğer jar klasörleri.
    Bulunamazsa ``None``; sonuç süreç boyunca önbelleğe alınır.
    """
    if _xmlpull_cache:
        return _xmlpull_cache[0]

    env = os.environ.get("XMLPULL_JAR")
    if env and os.path.isfile(env):
        _xmlpull_cache.append(env)
        return env

    seen: set[str] = set()
    dirs: list[str] = []

    def add_dir(d: Optional[str]) -> None:
        if d and os.path.isdir(d) and d not in seen:
            seen.add(d)
            dirs.append(d)

    add_dir(sdk)
    add_dir(boe_lib)
    if boe_lib:
        add_dir(os.path.join(boe_lib, "external"))
    for base in boe_roots():
        add_dir(os.path.join(base, "java", "lib"))
        add_dir(os.path.join(base, "java", "lib", "external"))
        add_dir(os.path.join(base, "SL SDK", "java"))
        add_dir(os.path.join(base, "dataAccess", "connectionServer", "jars"))

    for d in dirs:
        try:
            names = [n for n in os.listdir(d) if n.lower().endswith(".jar")]
        except OSError:
            continue
        # Adı tanıdık olanları önce dene; 144 jar'ı baştan sona açmaktan hızlıdır.
        names.sort(key=lambda n: (0 if any(h in n.lower() for h in _XMLPULL_HINTS) else 1, n))
        for n in names:
            p = os.path.join(d, n)
            try:
                with zipfile.ZipFile(p) as z:
                    if _XMLPULL_ENTRY in z.namelist():
                        _xmlpull_cache.append(p)
                        return p
            except (OSError, zipfile.BadZipFile):
                continue

    _xmlpull_cache.append(None)
    return None


def find_java() -> Optional[str]:
    """java.exe yolunu bulur.

    Sıra: Ayarlar > BOE_JAVA_EXE > BOE gömülü SAP JVM > JAVA_HOME > PATH.

    BO sunucularında Java genelde PATH/JAVA_HOME üzerinde DEĞİLDİR; ancak BOE
    kurulumu kendi SAP JVM'ini (Java 8) getirir. SDK ile birlikte test edilmiş
    JVM olduğu için onu öncelikli tercih ediyoruz.
    """
    from . import settings

    s = settings.get_path("java_exe")
    if s:
        return s
    env = os.environ.get("BOE_JAVA_EXE")
    if env and os.path.exists(env):
        return env

    for base in boe_roots():
        for rel in _BUNDLED_JVM_RELPATHS:
            cand = os.path.join(base, rel)
            if os.path.exists(cand):
                return cand

    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = os.path.join(jh, "bin", "java.exe")
        if os.path.exists(cand):
            return cand

    from shutil import which
    return which("java")


def _helper_dir() -> Optional[str]:
    """Derlenmiş CmsDownloader.class klasörü (hem kaynak hem exe için)."""
    cands = []
    base = getattr(sys, "_MEIPASS", None)      # PyInstaller paketi
    if base:
        cands.append(os.path.join(base, "cms_downloader"))
    here = os.path.dirname(os.path.abspath(__file__))
    cands.append(os.path.abspath(
        os.path.join(here, "..", "..", "..", "tools", "cms-downloader", "build")))
    for c in cands:
        if os.path.exists(os.path.join(c, "CmsDownloader.class")):
            return c
    return None


def environment_status() -> tuple[bool, str]:
    """(hazır_mı, açıklama) — UI'da göstermek için. Eksikse ne yapılacağını söyler."""
    java = find_java()
    lib = find_boe_lib()
    helper = _helper_dir()
    if java and lib and helper:
        return True, f"Hazır — Java: {java}   ·   BOE SDK: {lib}"

    roots = boe_roots()
    lines = ["Eksik bileşen(ler) var:"]
    if not java:
        lines.append(
            "  • Java bulunamadı. BO sunucusunda BOE kendi SAP JVM'ini getirir; "
            "aranan konumlar: <BOE>\\win64_x64\\sapjvm\\bin\\java.exe (ve win32_x86). "
            "Farklı bir yerdeyse BOE_JAVA_EXE ortam değişkenine java.exe yolunu yazın."
        )
    if not lib:
        lines.append(
            "  • BOE Java SDK bulunamadı (java\\lib\\cesession.jar). "
            "Farklı bir yerdeyse BOE_JAVA_LIB ortam değişkenine o klasörü yazın."
        )
    if not helper:
        lines.append(
            "  • CmsDownloader.class yok — exe, BOE SDK'sı olmayan bir makinede "
            "derlenmiş olabilir. build.ps1'i BOE kurulu makinede çalıştırın."
        )
    lines.append("  Taranan BOE kökleri: "
                 + (", ".join(roots) if roots else "(hiç bulunamadı)"))
    return False, "\n".join(lines)


# ---------------------------------------------------------------- ortak
def _iptal_gozcusu(proc, cancel: Optional[Callable[[], bool]]) -> None:
    """İptal istenince süreci kapatır — süreç tek satır yazmasa bile.

    İptal yalnız çıktı satırı gelince okunuyordu; bağlanamayan yardımcı
    sessiz beklediği için "Durdur" etkisiz kalıyordu (ölçüldü, 29.12.2026).
    """
    if cancel is None:
        return

    def izle():
        while proc.poll() is None:
            if cancel():
                proc.kill()
                return
            time.sleep(0.3)
    threading.Thread(target=izle, daemon=True).start()


def _run_cmd(cmd: list[str], cfg: str, on_line: Callable[[str], None],
             cancel: Optional[Callable[[], bool]] = None,
             path_prepend: Optional[str] = None) -> Optional[str]:
    """Verilen Java komutunu çalıştırır; stdin'den cfg verir, stdout satırlarını iletir.

    `path_prepend` verilirse alt sürecin ``PATH``ının başına eklenir. Buna
    gerek var: ``System.loadLibrary`` bir DLL'i ``java.library.path`` ile
    bulur ama o DLL'in KENDİ bağımlılıklarını Windows ``PATH``ta arar. SAP'nin
    ``cs_jni.dll``i bu yüzden "Can't find dependent libraries" veriyordu —
    ölçülerek doğrulandı (bkz. docs/CMS-TEST-2026-08-26c.md).
    """
    env = None
    if path_prepend:
        env = dict(os.environ)
        env["PATH"] = path_prepend + os.pathsep + env.get("PATH", "")
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            errors="replace", bufsize=1, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001
        return f"Java başlatılamadı: {exc}"
    try:
        _iptal_gozcusu(proc, cancel)
        proc.stdin.write(cfg)
        proc.stdin.close()
        for line in proc.stdout:
            line = line.rstrip("\r\n")
            if not line:
                continue
            if cancel and cancel():
                proc.kill()
                return "Kullanıcı tarafından iptal edildi."
            on_line(line)
        if cancel and cancel():
            return "Kullanıcı tarafından iptal edildi."
        proc.wait(timeout=1800)
    except Exception as exc:  # noqa: BLE001
        return f"İşlem sırasında hata: {exc}"
    return None


def _run(cfg_lines: dict, on_line: Callable[[str], None],
         cancel: Optional[Callable[[], bool]] = None) -> Optional[str]:
    """Java yardımcısını çalıştırır, stdout satırlarını `on_line`'a verir.

    Hata olursa mesaj döndürür, yoksa None.
    """
    java, lib, helper = find_java(), find_boe_lib(), _helper_dir()
    if not (java and lib and helper):
        return environment_status()[1]

    classpath = f"{helper};{os.path.join(lib, '*')}"
    cmd = [java, "-Xmx512m", "-cp", classpath, "CmsDownloader"]
    cfg = "".join(f"{k}={v}\n" for k, v in cfg_lines.items())

    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001
        return f"Java başlatılamadı: {exc}"

    try:
        _iptal_gozcusu(proc, cancel)
        proc.stdin.write(cfg)
        proc.stdin.close()
        for line in proc.stdout:
            line = line.rstrip("\r\n")
            if not line:
                continue
            if cancel and cancel():
                proc.kill()
                return "Kullanıcı tarafından iptal edildi."
            on_line(line)
        if cancel and cancel():
            return "Kullanıcı tarafından iptal edildi."
        proc.wait(timeout=120)
    except Exception as exc:  # noqa: BLE001
        return f"İşlem sırasında hata: {exc}"
    return None


# ---------------------------------------------------------- bağlantı testi
def test_connection(cms: str, user: str, password: str, auth: str,
                    log: Optional[Callable[[str], None]] = None) -> tuple[bool, str]:
    """CMS oturumunu ve basit bir sorguyu doğrular. (ok, mesaj)"""
    infos: list[str] = []
    errors: list[str] = []
    done = {"v": False}

    def on_line(line: str):
        if line.startswith("INFO "):
            infos.append(line[5:])
            if log:
                log(line[5:])
        elif line.startswith("ERROR "):
            errors.append(line[6:])
            if log:
                log("HATA: " + line[6:])
        elif line.startswith("DONE "):
            done["v"] = True

    err = _run({"cms": cms, "user": user, "password": password, "auth": auth,
                "outdir": "-", "mode": "test"}, on_line)
    if err:
        return False, err
    if done["v"] and not errors:
        return True, "Bağlantı başarılı.\n" + "\n".join(infos[-2:])
    return False, (errors[0] if errors else "Bağlantı doğrulanamadı.")


# ---------------------------------------------------------- klasör listesi
def list_folders(cms: str, user: str, password: str, auth: str,
                 log: Optional[Callable[[str], None]] = None) -> FolderListResult:
    """CMS'teki WebI raporu içeren klasörleri (roll-up sayımla) listeler."""
    res = FolderListResult()
    errors: list[str] = []

    def on_line(line: str):
        if line.startswith("FOLDER "):
            # FOLDER <count> <folderId> <path>
            p = line.split(" ", 3)
            if len(p) >= 4:
                path = p[3]
                res.folders.append(FolderInfo(path=path, count=int(p[1]),
                                              depth=path.count("/"),
                                              folder_id=int(p[2])))
        elif line.startswith("INFO ") and log:
            log(line[5:])
        elif line.startswith("ERROR "):
            errors.append(line[6:])
            if log:
                log("HATA: " + line[6:])

    err = _run({"cms": cms, "user": user, "password": password, "auth": auth,
                "outdir": "-", "mode": "list"}, on_line)
    if err:
        res.message = err
        return res
    res.folders.sort(key=lambda f: f.path)
    res.ok = True
    res.message = f"{len(res.folders)} klasör listelendi."
    if errors and not res.folders:
        res.ok = False
        res.message = errors[0]
    return res


# ---------------------------------------------------------------- indirme
def download(cms: str, user: str, password: str, auth: str, outdir: str,
             folders: Optional[list[str]] = None,
             batch: int = 25, pause_ms: int = 2000, incremental: bool = True,
             threads: int = 1,
             ids: Optional[list[str]] = None,
             progress: Optional[Callable[[int, int, str], None]] = None,
             log: Optional[Callable[[str], None]] = None,
             cancel: Optional[Callable[[], bool]] = None) -> DownloadResult:
    """CMS'teki WebI raporlarını `outdir` altına .wid olarak indirir.

    Promotion Management / LCMBIAR yoluna hiç girmez: her raporun `SI_FILES`
    akışındaki `.wid` dosyası doğrudan alınır. Kazanç bayt sayısında değil —
    job kurulumu, bağımlılık çözümü ve sunucuda BIAR paketleme yok; üstelik
    **artımlı** (yalnız `SI_UPDATE_TS` değişenler) ve kesintiye dayanıklı.

    folders: yalnızca bu CMS klasörleri (ve altları) indirilir; None/boş → tümü.
    Öğeler klasör yolu (`str`) ya da `FolderInfo` olabilir.

    `threads`: eşzamanlı **oturum** sayısı. BOE oturumu thread-safe olmadığı
    için her thread kendi oturumunu açar; bedeli CMS'te o kadar eşzamanlı
    oturum ve o kat FRS yüküdür. 1 = eski seri davranış.

    Her thread kendi indirdiği `batch` rapordan sonra `pause_ms` ms duraklar.
    Duraklama **atlanan** raporları saymaz: artımlı koşuda hiçbir şey
    indirilmiyorsa beklemek de gerekmez.
    """
    res = DownloadResult(outdir=outdir)

    def on_line(line: str):
        if line.startswith("PROGRESS "):
            parts = line.split(" ", 3)
            if len(parts) >= 4 and progress:
                try:
                    progress(int(parts[1]), int(parts[2]), parts[3])
                except ValueError:
                    pass
        elif line.startswith("TOTAL "):
            try:
                res.total = int(line.split(" ", 1)[1])
            except ValueError:
                pass
        elif line.startswith("DONE "):
            p = line.split()
            if len(p) >= 4:
                res.downloaded, res.skipped, res.failed = int(p[1]), int(p[2]), int(p[3])
            res.ok = True
        elif line.startswith("ERROR "):
            res.errors.append(line[6:])
            if log:
                log("HATA: " + line[6:])
        elif line.startswith(("INFO ", "DEBUG ")) and log:
            log(line.split(" ", 1)[1] if " " in line else line)

    cfg = {
        "cms": cms, "user": user, "password": password, "auth": auth,
        "outdir": outdir, "mode": "download",
        "batch": str(batch), "pausems": str(pause_ms),
        "threads": str(max(1, min(8, int(threads or 1)))),
        "incremental": "true" if incremental else "false",
    }
    if folders:
        # Çağıranlar klasör ADI da `FolderInfo` nesnesi de verebilir. İki
        # arayüz de nesne veriyordu ve burada "|".join çöküyordu: klasör
        # seçip indirmek hiç çalışmıyordu (kod denetimi Y3, 18.12.2026).
        cfg["folders"] = "|".join(
            f if isinstance(f, str) else f.path for f in folders)
    if ids is not None:
        # Boş liste "tümü" demek OLMASIN: Java boş süzgeci "tümü" sayar.
        cfg["ids"] = "|".join(str(i) for i in ids) or "-"

    err = _run(cfg, on_line, cancel)
    if err and not res.ok:
        res.message = err
        return res

    if res.ok:
        res.message = (f"{res.downloaded} indirildi, {res.skipped} atlandı "
                       f"(değişmemiş), {res.failed} hatalı.")
    elif not res.message:
        res.message = ("İndirme tamamlanamadı. "
                       + (res.errors[0] if res.errors else "Bilinmeyen hata."))
    return res


# ==========================================================================
# Universe içeriğini okuma (Semantic Layer SDK)
# ==========================================================================
@dataclass
class UniverseStruct:
    """Bir universe'ün okunmuş yapısı: nesne→SQL ve tablo→kolon."""
    name: str = ""
    cms_path: str = ""
    data_foundation: str = ""
    error: str = ""
    source: str = ""      # "local" = arşivdeki .unx, "cms" = CMS'ten çekildi
    objects: list[dict] = field(default_factory=list)     # folder,name,kind,select,…
    tables: dict[str, list[str]] = field(default_factory=dict)
    table_infos: list[dict] = field(default_factory=list)   # şema diyagramı
    joins: list[dict] = field(default_factory=list)
    contexts: list[dict] = field(default_factory=list)
    settings: dict = field(default_factory=dict)
    parameters: list[dict] = field(default_factory=list)
    lovs: list[dict] = field(default_factory=list)
    navigation_paths: list[dict] = field(default_factory=list)
    aggregates: list[dict] = field(default_factory=list)
    views: list[dict] = field(default_factory=list)
    df_settings: dict = field(default_factory=dict)


@dataclass
class UniverseReadResult:
    ok: bool = False
    universes: list[UniverseStruct] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    message: str = ""


def _universe_helper_dir() -> Optional[str]:
    cands = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cands.append(os.path.join(base, "universe_reader"))
    here = os.path.dirname(os.path.abspath(__file__))
    cands.append(os.path.abspath(
        os.path.join(here, "..", "..", "..", "tools", "universe-reader", "build")))
    for c in cands:
        if os.path.exists(os.path.join(c, "UniverseReader.class")):
            return c
    return None


def universe_environment_status() -> tuple[bool, str]:
    """(hazır_mı, açıklama) — universe içeriği okuma ortamı."""
    java, lib, sdk = find_java(), find_boe_lib(), find_sl_sdk()
    helper = _universe_helper_dir()
    missing = []
    if not java:
        missing.append("Java bulunamadı")
    if not lib:
        missing.append("BOE Java SDK bulunamadı")
    if not sdk:
        missing.append("Semantic Layer SDK bulunamadı (Information Design Tool SDK "
                       "bileşeni; SL_SDK_LIB ile de belirtilebilir)")
    if not helper:
        missing.append("UniverseReader.class derlenmemiş")
    if missing:
        return False, "Eksik: " + "; ".join(missing)
    return True, f"Hazır — SL SDK: {sdk}"


def read_universes(cms: str, user: str, password: str, auth: str,
                   universes: Optional[list[str]] = None,
                   progress: Optional[Callable[[int, int, str], None]] = None,
                   log: Optional[Callable[[str], None]] = None,
                   cancel: Optional[Callable[[], bool]] = None,
                   local_files: Optional[list[str]] = None) -> UniverseReadResult:
    """Universe'lerin tablo/kolon ve nesne→SQL yapısını okur.

    İki kip vardır:

    * ``local_files`` verilirse (**yerel kip**) — LCMBIAR'dan çıkarılmış `.unx`
      dosyaları doğrudan okunur; dosyaların yeniden indirilmesi gerekmez.
    * Verilmezse CMS'teki universe'ler ``retrieveUniverse`` ile çekilir.

    **Her iki kipte de canlı CMS oturumu şarttır.** Sebebi ölçülerek
    doğrulandı: `.unx` içindeki `Cipher` akışı verinin kendisini değil yalnızca
    bir **anahtar kimliği** taşır; SDK ``SlSdkKeyProvider.retrieveKeyById()``
    ile asıl anahtarı CMS'ten ister, oturum yoksa ``SLS 11002`` verir.
    Yani şifre çözümü için CMS gerekir; **yeniden indirme gerekmez.**
    """
    res = UniverseReadResult()
    java, lib, sdk = find_java(), find_boe_lib(), find_sl_sdk()
    helper = _universe_helper_dir()
    if not (java and lib and sdk and helper):
        res.message = universe_environment_status()[1]
        return res

    import json
    import tempfile as _tf
    outfile = os.path.join(_tf.mkdtemp(prefix="unxread_"), "universes.json")
    parts = [helper, os.path.join(sdk, "*"), os.path.join(lib, "*")]
    # XmlPull ayrıştırıcısı EN BAŞA konur — sıralama kritiktir, ölçülerek
    # doğrulandı (bkz. docs/CMS-TEST-2026-08-26.md):
    #
    # SL SDK klasöründe `org.apache.felix.scr_*.jar` da `org.xmlpull.v1`
    # paketinin bir KOPYASINI taşıyor ve İMZALI. Joker (`*`) alfabetik
    # açıldığı için `org.apache.felix…` < `org.xmlpull…` ve paketi felix'in
    # imzası kilitliyor. Sonra gerçek ayrıştırıcı jar'ından `XmlSerializer`
    # yüklenmek istenince:
    #
    #   java.lang.SecurityException: class "org.xmlpull.v1.XmlSerializer"'s
    #   signer information does not match signer information of other
    #   classes in the same package
    #
    # xpp3 bu istisnayı yutup "No valid parser classes found …" diye
    # bildiriyor; hata sanki sınıf yokmuş gibi görünüyor, oysa sınıf orada.
    # Jar'ı başa alınca `org.xmlpull.v1` paketinin tamamı tek kaynaktan
    # gelir ve sorun ortadan kalkar.
    xmlpull = find_xmlpull_provider(sdk, lib)
    if xmlpull:
        parts.insert(0, xmlpull)
        if log:
            log(f"XmlPull ayrıştırıcısı (classpath başında): {xmlpull}")

    # Connection Server jar'ları: universe'ün veri bağlantısını çözmek için
    # SDK'nın kurduğu CsService bunları ister (bkz. _CS_ENTRY notu).
    csdir = find_connection_server_dir()
    if csdir:
        parts.append(os.path.join(csdir, "*"))
        if log:
            log(f"Connection Server jar'ları: {csdir}")
    elif log:
        log("UYARI: Connection Server jar'ları (cs_core.jar) bulunamadı — "
            "universe okuma 'csEX' ile düşebilir. Klasörü CS_JARS_DIR "
            "ortam değişkeniyle gösterebilirsiniz.")
    classpath = ";".join(parts)
    if not xmlpull and log:
        log("UYARI: XmlPull ayrıştırıcısı (org.xmlpull.mxp1.MXParserFactory) "
            "hiçbir jar'da bulunamadı — yerel .unx okuma bu yüzden düşebilir. "
            "Jar'ı XMLPULL_JAR ortam değişkeniyle gösterebilirsiniz.")
    # Connection Server'in YEREL kutuphaneleri. Ucu birden gerekiyor
    # (bkz. _CS_NATIVE notu); biri eksikse "csOCA bulunamadi" / "network
    # layer invalid : ODBC" ile duser.
    jvm_opts = ["-Xmx1g"]
    native = find_cs_native_dir(java)
    if native:
        jvm_opts.append("-Djava.library.path=" + native)
        if log:
            log(f"Connection Server yerel kütüphaneleri: {native}")
    elif log:
        log("UYARI: cs_jni.dll bulunamadı — universe okuma 'csOCA' / 'network "
            "layer invalid' ile düşebilir. Klasörü CS_NATIVE_DIR ile "
            "gösterebilirsiniz.")
    if csdir:
        # cs.cfg / .prm dosyalarinin koku: <BOE>\dataAccess\connectionServer
        jvm_opts.append("-Dbusinessobjects.connectivity.directory="
                        + os.path.dirname(csdir))
    cmd = [java] + jvm_opts + ["-cp", classpath, "UniverseReader"]

    mode = "local" if local_files else "read"
    cfg = (f"cms={cms}\nuser={user}\npassword={password}\nauth={auth}\n"
           f"outfile={outfile}\nmode={mode}\n")
    if local_files:
        cfg += "localfiles=" + "|".join(local_files) + "\n"
    elif universes:
        cfg += "universes=" + "|".join(universes) + "\n"

    def on_line(line: str):
        if line.startswith("PROGRESS "):
            p = line.split(" ", 3)
            if len(p) >= 4 and progress:
                try:
                    progress(int(p[1]), int(p[2]), p[3])
                except ValueError:
                    pass
        elif line.startswith("ERROR "):
            res.errors.append(line[6:])
            if log:
                log("HATA: " + line[6:])
        elif line.startswith(("INFO ", "TOTAL ", "DONE ")) and log:
            log(line)

    err = _run_cmd(cmd, cfg, on_line, cancel, path_prepend=native)
    if err:
        res.message = err
        return res

    if os.path.exists(outfile):
        try:
            with open(outfile, encoding="utf-8") as f:
                data = json.load(f)
            for u in data.get("universes", []):
                res.universes.append(UniverseStruct(
                    name=u.get("name", ""), cms_path=u.get("cmsPath", ""),
                    data_foundation=u.get("dataFoundation", ""),
                    error=u.get("error", ""), source=u.get("source", ""),
                    objects=u.get("objects", []), tables=u.get("tables", {}),
                    table_infos=u.get("tableInfos", []), joins=u.get("joins", []),
                    contexts=u.get("contexts", []),
                    settings=u.get("settings", {}),
                    parameters=u.get("parameters", []),
                    lovs=u.get("lovs", []),
                    navigation_paths=u.get("navigationPaths", []),
                    aggregates=u.get("aggregates", []),
                    views=u.get("views", []),
                    df_settings=u.get("dfSettings", {})))
            res.ok = True
            n_obj = sum(len(u.objects) for u in res.universes)
            n_tbl = sum(len(u.tables) for u in res.universes)
            n_ok = sum(1 for u in res.universes if u.objects or u.tables)
            n_cms = sum(1 for u in res.universes if u.source == "cms")
            res.message = (f"{n_ok}/{len(res.universes)} universe okundu — "
                           f"{n_obj} nesne, {n_tbl} tablo.")
            if n_cms:
                res.message += (f" ({n_cms} tanesi yerel .unx açılamadığı için "
                                "CMS'ten çekildi.)")
        except Exception as exc:  # noqa: BLE001
            res.message = f"Çıktı okunamadı: {exc}"
    elif not res.message:
        res.message = ("Universe yapısı okunamadı. "
                       + (res.errors[0] if res.errors else "Bilinmeyen hata."))
    return res


# ==========================================================================
# Promotion Management (lcm_cli.bat) ile LCMBIAR export
# ==========================================================================
@dataclass
class ExportResult:
    ok: bool = False
    exported: int = 0
    failed: int = 0
    total: int = 0
    outdir: str = ""
    files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    #: İş bitti ama sonuç EKSİK olabilir (ör. sorgu sınırı rapor kesti).
    #: Arayüz bunlar varken "başarılı" bildirimi yerine uyarı gösterir.
    warnings: list[str] = field(default_factory=list)
    message: str = ""


def lcm_environment_status() -> tuple[bool, str]:
    """(hazır_mı, açıklama) — LCMBIAR export için lcm_cli.bat denetimi.

    Klasör listelemek için ayrıca SDK (Java) gerekir; ama yalnız 'tümünü
    export' yeterliyse tek başına lcm_cli.bat yeter.
    """
    lcm = find_lcm_cli()
    if lcm:
        java, lib = find_java(), find_boe_lib()
        extra = ("" if (java and lib)
                 else "   ·   (Klasör seçimi için SDK gerekli — yalnız 'tümünü "
                      "export' kullanılabilir)")
        return True, f"Hazır — lcm_cli: {lcm}{extra}"
    roots = boe_roots()
    return False, (
        "lcm_cli.bat bulunamadı. Bu bir SUNUCU bileşenidir; genelde "
        "<BOE>\\win64_x64\\scripts\\lcm_cli.bat konumundadır. Farklı bir yerdeyse "
        "LCM_CLI ortam değişkenine tam yolu yazın.\n"
        "Taranan BOE kökleri: " + (", ".join(roots) if roots else "(bulunamadı)"))


# Türkçe harfleri ASCII karşılıklarına çevirir (NFKD bunları düşürdüğü için şart)
_TR_MAP = str.maketrans({
    "İ": "I", "ı": "i", "Ç": "C", "ç": "c", "Ğ": "G", "ğ": "g",
    "Ö": "O", "ö": "o", "Ş": "S", "ş": "s", "Ü": "U", "ü": "u",
    "Â": "A", "â": "a", "Î": "I", "î": "i", "Û": "U", "û": "u",
})


def _sanitize_name(s: str) -> str:
    """Dosya adını ASCII'ye indirger.

    lcm_cli (Java) properties dosyasını ISO-8859-1 okur; exportLocation içinde
    Türkçe karakter olursa dosya BOZUK adla ('ÃÂ°ETT…') oluşur ve bulunamaz.
    Bu yüzden çıktı dosya adları ASCII tutulur. Gerçek rapor/klasör adları
    zaten LCMBIAR indeksinden okunduğu için hiçbir bilgi kaybı olmaz.
    """
    import unicodedata
    r = s.translate(_TR_MAP)
    r = unicodedata.normalize("NFKD", r).encode("ascii", "ignore").decode("ascii")
    r = re.sub(r'[\\/:*?"<>|]', "_", r)
    r = re.sub(r"\s+", " ", r).strip().rstrip(".")
    return (r[:120] or "klasor")


_PROP_KACIS = {"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r",
               "\f": "\\f"}


def _esc_prop(value: str) -> str:
    """Bir metni Java `.properties` DEĞERİ olarak güvenle yazar.

    `Properties.load` dosyayı ISO-8859-1 okur ve ters bölüyü kaçış karakteri
    sayar. Bu yüzden:

    * ters bölü çiftlenir — yoksa `ALAN\\kullanici` Java'da `ALANkullanici`
      olur, `ALAN\\ugur` ise "Malformed \\uxxxx encoding" ile lcm_cli'yi
      düşürür (gerçek Java 8 ile ölçüldü, kod denetimi K2, 18.12.2026);
    * baştaki boşluk kaçırılır — Java ayraçtan sonraki boşlukları atar;
    * sekme ve satır sonu kaçırılır — satır sonu değeri bölüp dosyaya
      ikinci bir anahtar sokabilirdi;
    * ASCII dışı her karakter `\\uXXXX` olur; BMP dışındakiler (ör. emoji)
      Java'nın beklediği gibi UTF-16 vekil çifti olarak yazılır.

    Yalnız DEĞER içindir; anahtar adları için kullanılmaz (`=`, `:`, `#`
    ve `!` değerin içinde zararsızdır).
    """
    cikti: list[str] = []
    basta = True
    for c in value:
        if c in _PROP_KACIS:
            cikti.append(_PROP_KACIS[c])
        elif c == " " and basta:
            cikti.append("\\ ")
            continue                    # sonraki boşluk da "başta" sayılır
        elif " " <= c <= "~":
            cikti.append(c)
        else:
            birimler = c.encode("utf-16-be", "surrogatepass")
            cikti.extend("\\u%04x" % int.from_bytes(birimler[i:i + 2], "big")
                         for i in range(0, len(birimler), 2))
        basta = False
    return "".join(cikti)


def dedup_top_level(folders: list[FolderInfo]) -> list[FolderInfo]:
    """Seçili klasörlerden üst-düzey olanları tutar (iç içe olanları eler).

    Kullanıcı hem 'A' hem 'A/B' seçerse, A/B raporları iki dosyada tekrar
    etmesin diye yalnızca 'A' tutulur.
    """
    paths = sorted(folders, key=lambda f: f.path)
    kept: list[FolderInfo] = []
    for f in paths:
        if any(f.path == k.path or f.path.startswith(k.path + "/") for k in kept):
            continue
        kept.append(f)
    return kept


def build_export_query(folder_id: Optional[int], max_objects: int = 500) -> str:
    """lcm_cli exportQuery1 metnini üretir.

    Biçim, sahada çalışan bir job'dan birebir alındı:
        SELECT TOP 500 * FROM CI_INFOOBJECTS WHERE SI_ANCESTOR IN (6609)
    SI_ANCESTOR sayısaldır ve IN(...) ile TIRNAKSIZ verilir. Ek olarak yalnız
    WebI belgelerini ve zamanlanmış instance'ları dışlayan koşullar eklenir.
    """
    top = f"TOP {max_objects} " if max_objects and max_objects > 0 else ""
    where = "SI_KIND='Webi' AND SI_INSTANCE=0"
    if folder_id:
        where = f"SI_ANCESTOR IN ({folder_id}) AND " + where
    return f"SELECT {top}* FROM CI_INFOOBJECTS WHERE {where}"


def _write_props(cms: str, user: str, password: str, auth: str,
                 export_location: str, query: str,
                 include_dependencies: bool, options=None) -> str:
    """lcm_cli properties dosyası oluşturur, geçici dosya yolunu döndürür.

    NOT: lcm_cli parolayı properties DOSYASINDAN okur (aracın çalışma biçimi
    böyle). Dosya geçici konuma yazılır ve kullanımdan hemen sonra silinir.
    LCMBIAR parolası VERİLMEZ → çıktı şifresizdir (uygulama okuyabilsin).

    KRİTİK: `exportQueriesTotal` olmadan lcm_cli exportQuery satırlarını hiç
    işlemez; job hatasız (çıkış kodu 0) biter ama LCMBIAR üretilmez.
    """
    e = _esc_prop
    lines = [
        "action=export",
        f"exportLocation={e(export_location.replace(os.sep, '/'))}",
        f"LCM_CMS={e(cms)}",
        f"LCM_userName={e(user)}",
        f"LCM_password={e(password)}",
        f"LCM_authentication={e(auth)}",
        f"Source_CMS={e(cms)}",
        f"Source_userName={e(user)}",
        f"Source_password={e(password)}",
        f"Source_authentication={e(auth)}",
        "exportQueriesTotal=1",
        f"exportQuery1={e(query)}",
    ]
    # YETKİ/İÇERİK BAYRAKLARI BURADA DA SEÇİLEBİLİR (17.12.2026). Eskiden bu
    # yolda yalnız `exportDependencies` vardı: Promotion Manager ile indirilen
    # pakete yetki, grup ve yorum KOYULAMIYORDU.
    #
    # DİKKAT — `options` VERİLMEZSE HİÇBİR EK SATIR YAZILMAZ. lcm_cli'nin
    # yazılmayan bayraklar için varsayılanı ÖLÇÜLMEDİ; açıkça `false` yazmak
    # ölçülmemiş bir davranış değişikliği olurdu. Seçenek verilmedikçe bu yol
    # bire bir eskisi gibi çalışır.
    if options is not None:
        lines += options.export_lines(dependencies=include_dependencies)
    else:
        lines.append(
            f"exportDependencies={'true' if include_dependencies else 'false'}")
    fd, path = tempfile.mkstemp(suffix=".properties", prefix="lcmexp_")
    # ISO-8859-1 + \uXXXX kaçışı = Java .properties'in beklediği biçim
    with os.fdopen(fd, "w", encoding="latin-1") as f:
        f.write("\n".join(lines) + "\n")
    return path


def export_lcmbiar(cms: str, user: str, password: str, auth: str, outdir: str,
                   folders: Optional[list[FolderInfo]] = None,
                   include_dependencies: bool = False, max_objects: int = 500,
                   options=None, total_reports: int = 0,
                   progress: Optional[Callable[[int, int, str], None]] = None,
                   log: Optional[Callable[[str], None]] = None,
                   cancel: Optional[Callable[[], bool]] = None) -> ExportResult:
    """Promotion Management (lcm_cli.bat) ile WebI raporlarını LCMBIAR'a aktarır.

    folders verilirse HER KLASÖR İÇİN AYRI bir .lcmbiar üretilir (BO'yu tek
    büyük işle yormamak için — sizin istediğiniz parçalı yöntem). Verilmezse
    tüm WebI raporları tek dosyaya aktarılır.

    `max_objects` sorguya `TOP n` olarak girer ve fazlası SESSİZCE dışarıda
    kalır. Bu yüzden kesme her zaman `res.warnings` içine ve sonuç mesajına
    yazılır. `total_reports` (CMS'teki toplam WebI raporu, biliniyorsa)
    verilirse "tümü" kipinde kaç raporun dışarıda kaldığı da söylenir.
    """
    res = ExportResult(outdir=outdir)
    lcm = find_lcm_cli()
    if not lcm:
        res.message = lcm_environment_status()[1]
        return res
    os.makedirs(outdir, exist_ok=True)

    # Export hedeflerini kur: (etiket, çıktı_dosyası, sorgu)
    targets: list[tuple[str, str, str]] = []
    if folders:
        for f in dedup_top_level(folders):
            fname = _sanitize_name(f.path.replace("/", "__"))
            if max_objects and f.count > max_objects:
                res.warnings.append(
                    f"'{f.path}' içinde {f.count} rapor var ama sorgu sınırı "
                    f"TOP {max_objects}: {f.count - max_objects} rapor pakete "
                    f"GİRMEDİ.")
            targets.append((f.path, os.path.join(outdir, fname + ".lcmbiar"),
                            build_export_query(f.folder_id, max_objects)))
    else:
        targets.append(("Tüm WebI Raporları",
                        os.path.join(outdir, "Tum_WebI_Raporlari.lcmbiar"),
                        build_export_query(None, max_objects)))
        # "TÜMÜ" denmişken sınır rapor kesiyorsa bunu SÖYLE. Ölçülmedi ama
        # kod denetiminde bulundu (Y10, 18.12.2026): varsayılan sınır 500;
        # 3.200 raporlu sistemde iş "1 lcmbiar üretildi" diye bitiyordu.
        if max_objects and total_reports > max_objects:
            res.warnings.append(
                f"CMS'te {total_reports} WebI raporu var ama sorgu sınırı "
                f"TOP {max_objects}: {total_reports - max_objects} rapor "
                f"pakete GİRMEDİ. Hepsi için sınırı 'Sınırsız' yapın.")
        elif max_objects and not total_reports:
            res.warnings.append(
                f"Sorgu sınırı TOP {max_objects}: CMS'te bundan fazla WebI "
                f"raporu varsa fazlası pakete GİRMEDİ (toplam bilinmiyor; "
                f"klasörleri getirirseniz sayı görünür).")
    if log:
        for uyari in res.warnings:
            log("UYARI: " + uyari)

    res.total = len(targets)
    comspec = os.environ.get("COMSPEC", "cmd.exe")

    def _lcmbiars() -> dict[str, float]:
        try:
            return {os.path.join(outdir, n): os.path.getmtime(os.path.join(outdir, n))
                    for n in os.listdir(outdir) if n.lower().endswith(".lcmbiar")}
        except OSError:
            return {}

    for i, (label, outfile, query) in enumerate(targets, 1):
        if cancel and cancel():
            res.message = "Kullanıcı tarafından iptal edildi."
            break
        if log:
            log(f"[{i}/{len(targets)}] Export: {label}  →  {os.path.basename(outfile)}")
        before = _lcmbiars()
        props = _write_props(cms, user, password, auth, outfile, query,
                             include_dependencies, options)
        try:
            proc = subprocess.Popen(
                [comspec, "/c", lcm, "-lcmproperty", props,
                 "-traceLevel", "verbose"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                # LCMBIAR parolası sorulursa boş geç (şifresiz) — takılmayı önler
                proc.stdin.write("\n\n")
                proc.stdin.close()
            except Exception:
                pass
            for line in proc.stdout:
                line = line.rstrip("\r\n")
                if not line:
                    continue
                if log:
                    log("  " + line)
            proc.wait(timeout=3600)
            code = proc.returncode
        except Exception as exc:  # noqa: BLE001
            code = -1
            res.errors.append(f"{label}: {exc}")
            if log:
                log(f"  HATA: {exc}")
        finally:
            try:
                os.remove(props)   # parolalı geçici dosyayı hemen sil
            except OSError:
                pass

        produced = outfile if (os.path.exists(outfile)
                               and os.path.getsize(outfile) > 0) else None
        if not produced:
            # Beklenen adla bulunamadı: klasörde YENİ oluşan .lcmbiar var mı?
            # (lcm_cli adı farklı yazmış olabilir — yine de başarıdır.)
            after = _lcmbiars()
            fresh = [p for p, m in after.items()
                     if p not in before or m > before.get(p, 0)]
            fresh = [p for p in fresh if os.path.getsize(p) > 0]
            if fresh:
                produced = max(fresh, key=os.path.getmtime)
                if log:
                    log(f"  NOT: dosya farklı adla oluştu → "
                        f"{os.path.basename(produced)}")
        if produced:
            res.exported += 1
            res.files.append(produced)
        else:
            res.failed += 1
            msg = f"{label}: lcmbiar üretilemedi (çıkış kodu {code})."
            res.errors.append(msg)
            if log:
                log("  HATA: " + msg)
                if code == 0:
                    log("  İPUCU: lcm_cli hatasız bitti ama dosya yok — sorgu "
                        "hiç nesne döndürmemiş olabilir. Klasör ID'sini ve "
                        "kullanıcının o klasördeki görüntüleme yetkisini "
                        "kontrol edin. Ayrıntılı iz: "
                        "<BOE>\\Logging\\ altındaki LCMCLI trace dosyaları.")
        if progress:
            progress(i, len(targets), label)

    if not res.message:
        res.ok = res.exported > 0
        res.message = (f"{res.exported} lcmbiar üretildi"
                       + (f", {res.failed} başarısız" if res.failed else "") + ".")
        if res.warnings and res.exported:
            res.message += "\nDİKKAT: " + "\nDİKKAT: ".join(res.warnings)
    return res
