"""BI-Inspector kurulum programı — tek dosyalık `Kurulum.exe`.

NEDEN AYRI BİR KURULUM PROGRAMI?

Klasör (onedir) sürümünde `BI-Inspector.exe` yanındaki `_internal`
klasörü olmadan çalışmaz; kullanıcı yalnız exe'yi kopyalayınca
"Failed to load Python DLL" alır. Tek dosya (onefile) sürümü bu sorunu
çözer ama HER AÇILIŞTA kendini `%TEMP%\\_MEIxxxxx` altına açar ve
Symantec oradaki `python313.dll`'i silebilir.

Bu kurulum programı ikisinin de iyi yanını alır: taşınan **tek dosyadır**,
ama uygulamayı gerçek bir klasöre kurar; kurulduktan sonra uygulama
çalışma anında temp'e hiç dokunmaz — yani antivirüsün sileceği bir şey
kalmaz.

Uygulamanın tamamı bu exe'nin içine `payload.zip` olarak gömülüdür
(PyInstaller `--add-data`).

Kullanım:
    Kurulum.exe          arayüzle kur
    Kurulum.exe /S       sessiz kur (varsayılan konuma)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import zipfile
from tkinter import filedialog, messagebox, ttk

APP_NAME = "BI-Inspector"
APP_TITLE = "BI-Inspector"
#: Uygulamanın ÖNCEKİ adları. Bu adlarla kurulmuş sürüm yeni kurulumda
#: kaldırılır: yerinde bırakılırsa masaüstünde iki uygulama olur ve hangisinin
#: güncel olduğu anlaşılmaz.
ESKI_ADLAR = ("WebiRaporAnaliz",)
PAYLOAD = "payload.zip"

#: Kurulumun varsayılan hedefi. Program Files DEĞİL — oraya yazmak yönetici
#: hakkı ister; kurumsal makinelerde çoğu kullanıcıda o hak yok.
DEFAULT_TARGET = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", APP_NAME)

CREATE_NO_WINDOW = 0x08000000


def resource(name: str) -> str:
    """PyInstaller ile gömülmüş dosyanın çalışma anındaki yolu."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def installed_at(target: str) -> bool:
    """`target` gerçekten bizim (GÜNCEL adlı) kurulumumuz mu?"""
    return os.path.exists(os.path.join(target, f"{APP_NAME}.exe"))


def bizim_kurulum(target: str) -> bool:
    """`target` bu uygulamanın — güncel ya da eski adlı — kurulumu mu?

    Bir klasör ancak içinde uygulamanın exe'si varsa silinir; yalnız ADI
    tutan bir klasör (kullanıcının kendi dosyaları olabilir) silinmez.
    """
    return any(os.path.isfile(os.path.join(target, ad + ".exe"))
               for ad in (APP_NAME,) + ESKI_ADLAR)


def find_existing() -> str:
    """Kurulu bir sürüm varsa klasörünü döndürür, yoksa boş dize.

    Önce varsayılan konuma bakar; bulunamazsa masaüstü/Başlat menüsündeki
    kısayolun hedefinden çözer (kullanıcı başka bir klasöre kurmuş olabilir).
    """
    if installed_at(DEFAULT_TARGET):
        return DEFAULT_TARGET
    for folder in (os.path.join(os.path.expanduser("~"), "Desktop"),
                   os.path.join(os.environ.get("APPDATA", ""), "Microsoft",
                                "Windows", "Start Menu", "Programs")):
        link = os.path.join(folder, f"{APP_NAME}.lnk")
        if not os.path.exists(link):
            continue
        tgt = kisayol_hedefi(link)
        if tgt:
            folder_of = os.path.dirname(tgt)
            if installed_at(folder_of):
                return folder_of
    return ""


def kisayol_hedefi(link: str) -> str:
    """Bir `.lnk` kısayolunun gösterdiği dosya; çözülemezse boş dize."""
    ps = (f"$ws = New-Object -ComObject WScript.Shell; "
          f"$ws.CreateShortcut('{link}').TargetPath")
    res = _run_hidden(["powershell", "-NoProfile", "-ExecutionPolicy",
                       "Bypass", "-Command", ps])
    return (res.stdout or "").strip()


def _kisayol_klasorleri() -> list[str]:
    return [os.path.join(os.path.expanduser("~"), "Desktop"),
            os.path.join(os.environ.get("APPDATA", ""), "Microsoft",
                         "Windows", "Start Menu", "Programs")]


def _ayni_klasor(a: str, b: str) -> bool:
    duz = lambda p: os.path.normcase(os.path.abspath(p)).rstrip("\\/")  # noqa: E731
    return bool(a) and bool(b) and duz(a) == duz(b)


def eski_kurulumlari_kaldir(kokler=None, kisayol_klasorleri=None,
                            durdur=None, hedef_coz=None,
                            koru: str = "") -> list[str]:
    """ESKİ ADLI kurulumu ve kısayollarını kaldırır; silinen yolları döndürür.

    Bakılan yerler: varsayılan kurulum kökü ve eski kısayolların gösterdiği
    klasör (kullanıcı başka yere kurmuş olabilir). Klasör yalnız
    `bizim_kurulum` doğrularsa silinir. `koru` yeni kurulumun yapıldığı
    klasördür ve ASLA silinmez (kullanıcı yeni sürümü eski klasörün içine
    kurmuş olabilir). Öteki parametreler test içindir; verilmezse gerçek
    konumlar kullanılır.
    """
    kokler = kokler if kokler is not None else [os.path.dirname(DEFAULT_TARGET)]
    klasorler = (kisayol_klasorleri if kisayol_klasorleri is not None
                 else _kisayol_klasorleri())
    durdur = durdur or (lambda ad: _run_hidden(
        ["taskkill", "/f", "/im", ad + ".exe"]))
    hedef_coz = hedef_coz or kisayol_hedefi
    silinen: list[str] = []
    for ad in ESKI_ADLAR:
        kisayollar = [os.path.join(k, ad + ".lnk") for k in klasorler if k]
        kisayollar = [k for k in kisayollar if os.path.isfile(k)]
        adaylar = [os.path.join(kok, ad) for kok in kokler]
        for kisayol in kisayollar:
            hedef = hedef_coz(kisayol)
            if hedef:
                adaylar.append(os.path.dirname(hedef))
        kurulumlar = []
        for aday in adaylar:
            if aday not in kurulumlar and os.path.isdir(aday) \
                    and bizim_kurulum(aday) and not _ayni_klasor(aday, koru):
                kurulumlar.append(aday)
        if not kurulumlar and not kisayollar:
            continue
        durdur(ad)                      # dosyalar kilitli kalmasın
        for klasor in kurulumlar:
            shutil.rmtree(klasor, ignore_errors=True)
            if not os.path.exists(klasor):
                silinen.append(klasor)
        for kisayol in kisayollar:
            try:
                os.remove(kisayol)
                silinen.append(kisayol)
            except OSError:
                pass                    # kısayol kalırsa kurulum yine geçerli
    return silinen


def installed_version(target: str) -> str:
    """Kurulu sürümün tarihi (exe'nin değiştirilme zamanı) — kıyaslama için."""
    exe = os.path.join(target, f"{APP_NAME}.exe")
    if not os.path.exists(exe):
        return ""
    import datetime
    ts = datetime.datetime.fromtimestamp(os.path.getmtime(exe))
    return ts.strftime("%d.%m.%Y %H:%M")


def _run_hidden(args: list[str]) -> subprocess.CompletedProcess:
    """Konsol penceresi açmadan bir komut çalıştırır."""
    return subprocess.run(args, capture_output=True, text=True,
                          creationflags=CREATE_NO_WINDOW, check=False)


def stop_running_app() -> None:
    """Çalışan sürümü kapatır; yoksa sessizce geçer (dosyalar kilitli kalmasın)."""
    _run_hidden(["taskkill", "/f", "/im", f"{APP_NAME}.exe"])


def install(target: str, progress=None) -> None:
    """Gömülü arşivi `target` klasörüne açar.

    Var olan kurulumun üzerine yazar; ama klasörü ancak **bizim kurulumumuz
    olduğu doğrulanırsa** siler (kullanıcının başka bir klasörü yanlışlıkla
    silinmesin diye).
    """
    zip_path = resource(PAYLOAD)
    if not os.path.exists(zip_path):
        raise FileNotFoundError("Kurulum paketi bozuk: payload.zip bulunamadı.")

    stop_running_app()

    if os.path.isdir(target):
        if bizim_kurulum(target):
            if progress:
                progress(0, 1, "Önceki sürüm kaldırılıyor…")
            shutil.rmtree(target, ignore_errors=True)
        elif os.listdir(target):
            raise RuntimeError(
                f"'{target}' klasörü dolu ve içinde {APP_NAME}.exe yok.\n"
                "Yanlış bir klasörü silmemek için kurulum durduruldu.\n"
                "Boş ya da önceki kurulumun bulunduğu bir klasör seçin.")
    os.makedirs(target, exist_ok=True)

    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        total = len(names)
        for i, member in enumerate(names, 1):
            # Arşivin kökündeki "BI-Inspector/" önekini at: dosyalar
            # doğrudan hedefe açılsın, iç içe klasör oluşmasın.
            z.extract(member, target)
            if progress and (i % 40 == 0 or i == total):
                progress(i, total, f"Dosyalar açılıyor… {i}/{total}")
    _flatten(target)

    exe = os.path.join(target, f"{APP_NAME}.exe")
    if not os.path.exists(exe):
        raise RuntimeError("Kurulum eksik: uygulama dosyası açılamadı.")
    dll = os.path.join(target, "_internal", "python313.dll")
    if not os.path.exists(dll):
        raise RuntimeError(
            "Kurulum eksik: _internal\\python313.dll açılamadı.\n"
            "Antivirüs silmiş olabilir — kurumsal BT'den bu klasör için "
            "istisna isteyin.")


def _flatten(target: str) -> None:
    """ZIP kökündeki tek `BI-Inspector/` klasörünü bir seviye yukarı taşır."""
    inner = os.path.join(target, APP_NAME)
    if not os.path.isdir(inner):
        return
    for item in os.listdir(inner):
        src, dst = os.path.join(inner, item), os.path.join(target, item)
        if os.path.exists(dst):
            shutil.rmtree(dst, ignore_errors=True) if os.path.isdir(dst) else os.remove(dst)
        shutil.move(src, dst)
    os.rmdir(inner)


def make_shortcuts(target: str) -> list[str]:
    """Masaüstü ve Başlat menüsü kısayollarını oluşturur; oluşanları döndürür.

    Kısayol yazmak için COM gerekiyor; pywin32 bağımlılığı eklemek yerine
    Windows'ta zaten bulunan PowerShell'in WScript.Shell'i kullanılıyor.
    """
    exe = os.path.join(target, f"{APP_NAME}.exe")
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    startmenu = os.path.join(os.environ.get("APPDATA", ""),
                             "Microsoft", "Windows", "Start Menu", "Programs")
    made = []
    for folder in (desktop, startmenu):
        if not folder or not os.path.isdir(folder):
            continue
        link = os.path.join(folder, f"{APP_NAME}.lnk")
        ps = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$l = $ws.CreateShortcut('{link}'); "
            f"$l.TargetPath = '{exe}'; "
            f"$l.WorkingDirectory = '{target}'; "
            f"$l.Description = 'SAP BO WebI rapor ve universe analizi'; "
            "$l.Save()"
        )
        res = _run_hidden(["powershell", "-NoProfile", "-ExecutionPolicy",
                           "Bypass", "-Command", ps])
        if res.returncode == 0 and os.path.exists(link):
            made.append(link)
    return made


def write_uninstaller(target: str) -> None:
    """Kurulumu geri almak için `Kaldir.cmd` yazar."""
    desktop_lnk = os.path.join(os.path.expanduser("~"), "Desktop", f"{APP_NAME}.lnk")
    start_lnk = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                             "Start Menu", "Programs", f"{APP_NAME}.lnk")
    script = (
        "@echo off\n"
        f"echo {APP_TITLE} kaldiriliyor...\n"
        f"taskkill /f /im {APP_NAME}.exe >nul 2>&1\n"
        f'del "{desktop_lnk}" 2>nul\n'
        f'del "{start_lnk}" 2>nul\n'
        "rem Klasoru bu betik icinden silemeyiz (betik onun icinde calisiyor);\n"
        "rem ayri bir surece devret. NOT: 'timeout' stdin yonlendirilmisse\n"
        "rem 'Input redirection is not supported' verip cikiyor; 'ping' her\n"
        "rem ortamda calisir.\n"
        f'start "" /b cmd /c "ping -n 3 127.0.0.1 >nul & rmdir /s /q "{target}""\n'
        "exit\n"
    )
    # newline="" : Python metin kipinde "\n" -> "\r\n" cevirir; asagida zaten
    # satir sonlarini kendimiz yaziyoruz, yoksa dosyada "\r\r\n" olusur.
    with open(os.path.join(target, "Kaldir.cmd"), "w", encoding="ascii",
              errors="replace", newline="\r\n") as f:
        f.write(script)


# --------------------------------------------------------------------- arayüz
class SetupWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_TITLE} — Kurulum")
        self.geometry("620x360")
        self.resizable(False, False)
        self._busy = False

        pad = {"padx": 20}
        # Kurulu bir sürüm varsa GÜNCELLEME kipine geç: aynı klasöre kur,
        # kullanıcı hedefi yeniden seçmek zorunda kalmasın.
        self.existing = find_existing()
        self.is_update = bool(self.existing)

        title = (f"{APP_TITLE} güncelleme" if self.is_update
                 else f"{APP_TITLE} kurulumu")
        tk.Label(self, text=title,
                 font=("Segoe UI Semibold", 14)).pack(anchor="w", pady=(18, 2), **pad)

        if self.is_update:
            desc = ("Bu bilgisayarda kurulu bir sürüm bulundu; üzerine "
                    f"güncellenecek.\nKurulu sürüm: {installed_version(self.existing)}"
                    "\nAyarlarınız ve projeleriniz korunur (uygulama klasöründe "
                    "değil, %APPDATA% altında tutulur).")
        else:
            desc = ("Uygulama aşağıdaki klasöre kurulacak, masaüstüne ve Başlat "
                    "menüsüne kısayol eklenecek. Yönetici hakkı gerekmez.")
        tk.Label(self, justify="left", fg="#555", wraplength=580,
                 text=desc).pack(anchor="w", **pad)

        row = tk.Frame(self)
        row.pack(fill="x", pady=(14, 4), **pad)
        self.v_target = tk.StringVar(value=self.existing or DEFAULT_TARGET)
        tk.Entry(row, textvariable=self.v_target).pack(
            side="left", fill="x", expand=True)
        tk.Button(row, text="Değiştir…", command=self._pick).pack(side="left", padx=(8, 0))

        self.pbar = ttk.Progressbar(self, mode="determinate")
        self.pbar.pack(fill="x", pady=(14, 6), **pad)
        self.v_status = tk.StringVar(value="Kuruluma hazır.")
        tk.Label(self, textvariable=self.v_status, anchor="w",
                 fg="#555").pack(fill="x", **pad)

        btns = tk.Frame(self)
        btns.pack(side="bottom", fill="x", pady=16, **pad)
        self.btn_install = tk.Button(
            btns, text=("  Güncelle  " if self.is_update else "  Kur  "),
            command=self._start, default="active")
        self.btn_install.pack(side="right")
        tk.Button(btns, text="  Kapat  ", command=self._close).pack(
            side="right", padx=(0, 8))

    def _pick(self):
        p = filedialog.askdirectory(title="Kurulum klasörü seçin")
        if p:
            self.v_target.set(os.path.join(p, APP_NAME)
                              if os.path.basename(p) != APP_NAME else p)

    def _close(self):
        if self._busy:
            return
        self.destroy()

    def _start(self):
        if self._busy:
            return
        self._busy = True
        self.btn_install.config(
            state="disabled",
            text=("  Güncelleniyor…  " if self.is_update else "  Kuruluyor…  "))
        target = self.v_target.get().strip()
        threading.Thread(target=self._work, args=(target,), daemon=True).start()

    def _work(self, target: str):
        try:
            def progress(done, total, msg):
                self.after(0, lambda: (self.pbar.config(maximum=total, value=done),
                                       self.v_status.set(msg)))

            install(target, progress)
            eski_kurulumlari_kaldir(koru=target)
            self.after(0, lambda: self.v_status.set("Kısayollar oluşturuluyor…"))
            links = make_shortcuts(target)
            write_uninstaller(target)
            self.after(0, lambda: self._done(target, len(links)))
        except Exception as exc:  # noqa: BLE001
            self.after(0, lambda e=exc: self._failed(e))

    def _done(self, target: str, n_links: int):
        self._busy = False
        self.pbar.config(value=self.pbar["maximum"])
        self.v_status.set("Güncelleme tamamlandı." if self.is_update
                          else "Kurulum tamamlandı.")
        self.btn_install.config(
            state="normal",
            text=("  Güncelle  " if self.is_update else "  Kur  "))
        verb = "güncellendi" if self.is_update else "kuruldu"
        msg = (f"{APP_TITLE} {verb}.\n\n{target}\n\n"
               + (f"{n_links} kısayol oluşturuldu.\n\n" if n_links else "")
               + "Şimdi açılsın mı?")
        if messagebox.askyesno(verb.capitalize(), msg, parent=self):
            os.startfile(os.path.join(target, f"{APP_NAME}.exe"))  # noqa: S606
        self.destroy()

    def _failed(self, exc: Exception):
        self._busy = False
        self.btn_install.config(
            state="normal",
            text=("  Güncelle  " if self.is_update else "  Kur  "))
        self.v_status.set("Kurulum başarısız.")
        messagebox.showerror("Kurulum başarısız", str(exc), parent=self)


def main() -> int:
    silent = any(a.lower() in ("/s", "-s", "--silent") for a in sys.argv[1:])
    if silent:
        # Sessiz kipte de kurulu sürüm varsa onun üzerine güncelle
        target = find_existing() or DEFAULT_TARGET
        for i, a in enumerate(sys.argv[1:]):
            if a.lower() in ("/d", "-d", "--dir") and i + 2 <= len(sys.argv[1:]):
                target = sys.argv[i + 2]
        try:
            install(target)
            eski_kurulumlari_kaldir(koru=target)
            make_shortcuts(target)
            write_uninstaller(target)
            print(f"Kuruldu/guncellendi: {target}")
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"HATA: {exc}", file=sys.stderr)
            return 1
    SetupWindow().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
