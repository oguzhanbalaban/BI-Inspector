"""lcm_cli'yi çalıştırmanın TEK yeri.

Dışa aktarma, doğrudan göç ve geri yükleme aynı aracı aynı biçimde sürer:
parolalı bir `.properties` dosyası yazılır, `cmd /c lcm_cli.bat` başlatılır,
iptal ve zaman aşımı gözetilerek beklenir, çıktı okunur. Bu döngü eskiden
üç yerde kopyaydı ve aynı dört kusur üçünde de ayrı ayrı duruyordu (kod
denetimi, 18.12.2026 — Y1, Y2, O1, O4). Kurallar artık burada, bir kez:

1. **Geçici klasör her çıkışta silinir.** Parola `.properties` dosyasında
   durmak zorunda (lcm_cli başka yoldan almıyor). `gecici_klasor` bir bağlam
   yöneticisidir; normal bitiş, hata, iptal ve Ctrl+C'nin hepsinde klasörü
   içindekilerle birlikte siler. Süreç zorla öldürülürse (oturum kapanması)
   kalan artığı bir sonraki iş `eski_gecici_klasorleri_sil` ile süpürür.

2. **Durdurma yalnız BİZİM süreç ağacımızı öldürür.** `cmd.exe`yi öldürmek
   yetmez: `lcm_cli.bat`in başlattığı java hayatta kalır (ölçüldü: 4,5 saat
   asılı kaldı). Eskiden bunun çaresi komut satırında `LCMCLI` geçen HER
   java'yı öldürmekti — aynı sunucuda başka bir yöneticinin ya da zamanlanmış
   bir görevin işi dâhil. Artık yalnız başlattığımız `cmd.exe`nin torunları
   hedeflenir (`taskkill /T`). `taskkill /IM java.exe` ASLA kullanılmaz: BO
   sunucusunun kendi süreçleri de java'dır.

3. **Çıktı doğru kod sayfasıyla okunur.** Ölçüldü (saha, 17.12.2026):
   lcm_cli Türkçe Windows'ta cp1254 yazıyor (`İ` = DD), sonuç
   dosyasını ise UTF-8. Her şeyi UTF-8 sanmak adları bozuyordu.

4. **Zaman aşımında çıktı atılmaz.** O ana kadar yazılanlar teşhisin tek
   kaynağıdır.
"""

from __future__ import annotations

import contextlib
import locale
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import IO, Callable, Iterator, Optional

# Bu uygulamanın %TEMP% altında açtığı parolalı klasörlerin önekleri.
GECICI_ONEKLER = ("gocprops_", "gocdprops_", "geriprops_")
# Tek dosya olarak açılan (eski indirme yolu) parolalı properties dosyası.
GECICI_DOSYA_ONEKI, GECICI_DOSYA_SONEKI = "lcmexp_", ".properties"
# Bu kadar süredir dokunulmamış klasör "artık" sayılır. Çalışan bir iş her
# pakette klasöre yazar ve tek paketin zaman aşımı en çok 2 saattir; 6 saat
# bu yüzden çalışan bir işin klasörüne asla dokunmaz.
ARTIK_YASI_SN = 6 * 3600

_PENCERESIZ = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class LcmCalisma:
    """Tek bir lcm_cli çalıştırmasının sonucu."""
    stdout: str = ""
    code: int = 0            # -1 başlatılamadı · -2 zaman aşımı · -3 iptal
    iptal: bool = False
    zaman_asimi: bool = False
    hata: str = ""           # başlatma/bekleme sırasında alınan istisna


# ---------------------------------------------------------- geçici klasör
@contextlib.contextmanager
def gecici_klasor(onek: str) -> Iterator[str]:
    """Parolalı dosyalar için geçici klasör; HER çıkışta içindekilerle silinir."""
    d = tempfile.mkdtemp(prefix=onek)
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _en_yeni_degisiklik(yol: str) -> float:
    zamanlar = [os.path.getmtime(yol)]
    if os.path.isdir(yol):
        for ad in os.listdir(yol):
            zamanlar.append(os.path.getmtime(os.path.join(yol, ad)))
    return max(zamanlar)


def eski_gecici_klasorleri_sil(simdi: Optional[float] = None) -> int:
    """Önceki bir çökmeden kalan parolalı geçici klasör/dosyaları siler.

    Yalnız bu uygulamanın öneklerini taşıyan ve `ARTIK_YASI_SN`dan uzun
    süredir dokunulmamış olanlar silinir; çalışan başka bir işin klasörüne
    dokunulmaz. Kaç öğe silindiğini döndürür. Hata sessizce geçilir: süpürme
    yapılamadı diye iş durmamalı.
    """
    simdi = time.time() if simdi is None else simdi
    kok = tempfile.gettempdir()
    try:
        adlar = os.listdir(kok)
    except OSError:
        return 0
    silinen = 0
    for ad in adlar:
        klasor_mu = ad.startswith(GECICI_ONEKLER)
        dosya_mi = (ad.startswith(GECICI_DOSYA_ONEKI)
                    and ad.endswith(GECICI_DOSYA_SONEKI))
        if not (klasor_mu or dosya_mi):
            continue
        yol = os.path.join(kok, ad)
        try:
            if os.path.islink(yol) or klasor_mu != os.path.isdir(yol):
                continue
            if simdi - _en_yeni_degisiklik(yol) < ARTIK_YASI_SN:
                continue
            if klasor_mu:
                shutil.rmtree(yol, ignore_errors=True)
            else:
                os.remove(yol)
        except OSError:
            continue
        if not os.path.exists(yol):
            silinen += 1
    return silinen


def atomik_yaz(yol: str, yaz: Callable[[IO[str]], None]) -> bool:
    """Dosyayı BÖLÜNMEZ biçimde yazar: ya eski hâli kalır ya yenisi olur.

    Önce aynı klasörde geçici bir dosyaya yazılır, diske boşaltılır, sonra
    tek adımda yerine konur. Doğrudan üzerine yazmak, yazma yarıda kesilirse
    (disk dolması, sürecin öldürülmesi) elde bozuk bir dosya bırakıyordu;
    bozuk durum kaydı "kayıt yok" sayılıp saatlerce süren göçün bütün
    işleri baştan gönderiliyordu (kod denetimi Y9, 18.12.2026).

    Yazılabildiyse True. Hata durumunda eski dosyaya DOKUNULMAZ.
    """
    gecici = yol + ".tmp"
    try:
        with open(gecici, "w", encoding="utf-8") as f:
            yaz(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, yol)
        return True
    except OSError:
        try:
            os.remove(gecici)
        except OSError:
            pass
        return False


# ---------------------------------------------------------------- çıktı
def cikti_coz(ham: bytes, ansi: Optional[str] = None) -> str:
    """lcm_cli'nin yazdığı baytları metne çevirir; kod sayfasını DENEYEREK bulur.

    Sıra: UTF-8 (katı) → makinenin ANSI kod sayfası → cp1254 → UTF-8 (bozuk
    baytlar işaretlenerek). UTF-8 önce denenir çünkü geçerli UTF-8 olan bir
    cp1254 metin pratikte yoktur; tersi (UTF-8'i cp1254 sanmak) ise her zaman
    "başarılı" olur ve harfleri bozar.

    `ansi` verilmezse bu makinenin kod sayfası kullanılır: uygulama lcm_cli
    ile aynı makinede çalışır, Java da çıktısını o kod sayfasıyla yazar.
    """
    if not ham:
        return ""
    adaylar = ["utf-8"]
    if ansi is None:
        ansi = locale.getpreferredencoding(False) or ""
    if ansi and ansi.lower().replace("-", "") not in ("utf8", "cp65001"):
        adaylar.append(ansi)
    adaylar.append("cp1254")
    for kod in adaylar:
        try:
            return ham.decode(kod)
        except (UnicodeDecodeError, LookupError):
            continue
    return ham.decode("utf-8", errors="replace")


def dosya_oku(yol: str) -> str:
    """Bir lcm_cli kayıt/sonuç dosyasını `cikti_coz` ile okur; yoksa boş."""
    try:
        with open(yol, "rb") as f:
            return cikti_coz(f.read())
    except OSError:
        return ""


# --------------------------------------------------------------- süreç
def _taskkill() -> str:
    """`taskkill.exe`nin TAM yolu — PATH'ten çözülmez (sahte exe'ye karşı)."""
    kok = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    return os.path.join(kok, "System32", "taskkill.exe")


def surec_agacini_oldur(proc) -> None:
    """`proc`u ve başlattığı bütün süreçleri öldürür — başka hiçbir şeyi değil."""
    pid = getattr(proc, "pid", 0)
    if os.name == "nt" and isinstance(pid, int) and pid > 0:
        try:
            # /T: torunlar da (lcm_cli.bat'in başlattığı java). Önce ağaç,
            # sonra kök: kök ölürse çocukların bağı kopar ve /T onları bulamaz.
            subprocess.run([_taskkill(), "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=30,
                           creationflags=_PENCERESIZ, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


def _kalan_cikti(proc) -> bytes:
    """Öldürülen sürecin o ana kadar yazdığı çıktı (teşhis için)."""
    try:
        return proc.communicate(timeout=10)[0] or b""
    except (subprocess.SubprocessError, OSError, ValueError):
        return b""


def calistir(lcm: str, props: str, stdin_file: str, timeout_s: float,
             cancel: Optional[Callable[[], bool]] = None) -> LcmCalisma:
    """`lcm_cli.bat -lcmproperty <props>` çalıştırır ve bitmesini bekler.

    `stdin_file` iki boş satır içeren dosyadır: lcm_cli iş sonunda LCMBIAR
    parolası sorar ve cevapsız kalırsa SONSUZA KADAR bekler (ölçüldü).

    Saniyede bir `cancel` sorulur. İptalde ve zaman aşımında yalnız bu
    çağrının başlattığı süreç ağacı öldürülür ve o ana kadarki çıktı yine
    döndürülür. Ctrl+C gibi bir kesinti de süreç ağacını öldürür, sonra
    yukarı iletilir. Beklenen hatalar istisna olarak DEĞİL, sonuçta
    (`code=-1`, `hata`) döner.
    """
    sonuc = LcmCalisma()
    comspec = os.environ.get("COMSPEC", "cmd.exe")
    try:
        with open(stdin_file, "rb") as sin:
            proc = subprocess.Popen(
                [comspec, "/c", lcm, "-lcmproperty", props],
                stdin=sin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=_PENCERESIZ)
            try:
                ham = _bekle(proc, timeout_s, cancel, sonuc)
            except BaseException:
                surec_agacini_oldur(proc)
                raise
        sonuc.stdout = cikti_coz(ham)
        if sonuc.iptal:
            sonuc.code = -3
        elif sonuc.zaman_asimi:
            sonuc.code = -2
        else:
            sonuc.code = proc.returncode
    except Exception as exc:  # noqa: BLE001 — çağırana sonuç olarak döner
        sonuc.stdout, sonuc.code, sonuc.hata = str(exc), -1, str(exc)
    return sonuc


def _bekle(proc, timeout_s: float, cancel, sonuc: LcmCalisma) -> bytes:
    """Süreç bitene, iptal edilene ya da süresi dolana kadar bekler."""
    son = time.monotonic() + timeout_s
    while True:
        try:
            return proc.communicate(timeout=1.0)[0] or b""
        except subprocess.TimeoutExpired:
            if cancel and cancel():
                sonuc.iptal = True
            elif time.monotonic() > son:
                sonuc.zaman_asimi = True
            else:
                continue
            surec_agacini_oldur(proc)
            return _kalan_cikti(proc)
