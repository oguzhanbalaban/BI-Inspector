"""Uygulamanın KENDİ çizdiği simgeler — hiçbir yazı tipine bağlı değil.

NEDEN VAR
---------
Simgeler önce "Segoe Fluent Icons" özel alan (PUA, U+E000–U+F8FF) kod
noktalarıyla basılıyordu. Geliştirme makinesinde doğru görünüyor; kullanıcının
kurulu sürümünde ise şu geldi:

    "CMS'ten indir butonunun logosu niye japonca mı çince mi ne olduğu
     belirsiz bir dilde bir ikona sahip?"

Sebebi Tk'nin yazı tipi yedeklemesi. İstenen aile çözülemezse (PyInstaller
kendi Tcl/Tk'sini taşır ve aile adlarını her zaman aynı çözmez) Tk kod
noktasını BAŞKA bir yazı tipinde arar. PUA aralığını en çok dolduran yazı
tipleri CJK yazı tipleridir; sonuç, düğmenin üzerinde rastgele bir Çince/Japonca
karaktere benzeyen glif olur. Kurulu yazı tipini denetlemek bu riski azaltır
ama bitirmez: aynı kod noktası iki yazı tipinde iki ayrı resimdir.

Bu yüzden simgeler artık çizilir. Çıktı her makinede birebir aynıdır, yazı
tipi kurulu olmasa da çalışır ve rengi temayla değişir.

NASIL
-----
Her simge 24×24'lük bir koordinat uzayında birkaç çizgi parçası (ve gerekirse
daire) ile tanımlanır. Rasterleştirme UZAKLIK ALANI yöntemiyle yapılır: bir
pikselin merkezi en yakın parçaya ne kadar uzaksa kapsaması o kadar azalır.
Tk tuvali kenar yumuşatma yapmadığı için (çizgiler tırtıklı çıkar) ve PIL gibi
bir bağımlılık eklemek istemediğimiz için bu yol seçildi; aynı yöntem onay
kutusu ve radyo göstergelerinde de kullanılıyor.
"""

from __future__ import annotations

import tkinter as tk

# Çizilen resimler modül düzeyinde tutulmalı: Tk PhotoImage'e yalnız Python
# tarafı referans veriyor, bırakılırsa çöp toplayıcı siler ve düğmede boş kutu
# kalır. (Aynı tuzağa onay kutusu göstergelerinde bir kez düşüldü.)
_SAKLA: list = []
_ONBELLEK: dict = {}

# --- simge tanımları ---------------------------------------------------
# "c": çizgi zincirleri (her biri nokta listesi), "d": daireler (x, y, r)
# Koordinatlar 24×24 kutusunda; sol üst (0,0).
_SIMGELER: dict[str, dict] = {
    # Dosya + içeri ok: "aç / içe aktar"
    "ice_aktar": {"c": [
        [(6, 3), (14, 3), (19, 8), (19, 21), (6, 21), (6, 3)],
        [(14, 3), (14, 8), (19, 8)],
        [(12.5, 11), (12.5, 17.5)],
        [(9.3, 14.3), (12.5, 17.5), (15.7, 14.3)],
    ]},
    # Aşağı ok + tepsi: "indir"
    "indir": {"c": [
        [(12, 3.5), (12, 14.5)],
        [(7.5, 10), (12, 14.5), (16.5, 10)],
        [(4.5, 17), (4.5, 20.5), (19.5, 20.5), (19.5, 17)],
    ]},
    # Izgara: "tablo / analiz"
    "tablo": {"c": [
        [(4, 5), (20, 5), (20, 19), (4, 19), (4, 5)],
        [(4, 9.7), (20, 9.7)],
        [(4, 14.3), (20, 14.3)],
        [(12, 5), (12, 19)],
    ]},
    # Üst üste eşkenar dörtgenler: "katmanlar / universe"
    "katman": {"c": [
        [(12, 3), (21, 8), (12, 13), (3, 8), (12, 3)],
        [(3, 12), (12, 17), (21, 12)],
        [(3, 16), (12, 21), (21, 16)],
    ]},
    # Düğümler + bağlantılar: "etki analizi"
    "akis": {"c": [
        [(7.4, 7.0), (16.6, 11.3)],
        [(7.4, 17.0), (16.6, 12.7)],
    ], "d": [(5, 6, 2.3), (5, 18, 2.3), (19, 12, 2.3)]},
    # Konuşma balonu: "notlar"
    "balon": {"c": [
        [(4, 5), (20, 5), (20, 16), (12.5, 16), (8.5, 20.5), (8.5, 16),
         (4, 16), (4, 5)],
        [(7.5, 9), (16.5, 9)],
        [(7.5, 12.4), (13.5, 12.4)],
    ]},
    # Klasör + artı: "yeni proje"
    "klasor_yeni": {"c": [
        [(3, 19.5), (3, 5.5), (9, 5.5), (11, 8.5), (21, 8.5), (21, 19.5),
         (3, 19.5)],
        [(16.3, 11.8), (16.3, 17.2)],
        [(13.6, 14.5), (19, 14.5)],
    ]},
    # Açık klasör: "projeyi aç"
    "klasor_acik": {"c": [
        [(3, 19.5), (3, 5.5), (9, 5.5), (11, 8.5), (19, 8.5), (19, 11.5)],
        [(5.5, 19.5), (8.5, 11.5), (22, 11.5), (19, 19.5), (5.5, 19.5)],
    ]},
    # Hedefe ok: "geri yükle / hedefe taşı"
    "yukle": {"c": [
        [(12, 20.5), (12, 9.5)],
        [(7.5, 14), (12, 9.5), (16.5, 14)],
        [(4.5, 7), (4.5, 3.5), (19.5, 3.5), (19.5, 7)],
    ]},
    # Fiş + kablo: "bağlan"
    "baglan": {"c": [
        [(9, 3.5), (9, 8)], [(15, 3.5), (15, 8)],
        [(5.5, 8), (18.5, 8), (18.5, 12), (5.5, 12), (5.5, 8)],
        [(12, 12), (12, 16)],
        [(12, 16), (12, 20.5)],
    ], "d": [(12, 18.4, 2.1)]},
}

_KALINLIK = 1.7          # 24 birimlik uzayda çizgi kalınlığı


def _parcalar(tanim: dict):
    """Zincirleri (x1,y1,x2,y2) parçalarına açar."""
    out = []
    for zincir in tanim.get("c", ()):
        for i in range(len(zincir) - 1):
            (x1, y1), (x2, y2) = zincir[i], zincir[i + 1]
            out.append((x1, y1, x2, y2))
    return out


def _uzaklik(px, py, x1, y1, x2, y2) -> float:
    """Noktadan parçaya en kısa uzaklık."""
    dx, dy = x2 - x1, y2 - y1
    uzun = dx * dx + dy * dy
    if uzun <= 1e-9:
        return ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
    tt = ((px - x1) * dx + (py - y1) * dy) / uzun
    tt = 0.0 if tt < 0.0 else (1.0 if tt > 1.0 else tt)
    qx, qy = x1 + tt * dx, y1 + tt * dy
    return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5


def _harman(on: str, arka: str, oran: float) -> str:
    """İki #rrggbb rengi `oran` kadar karıştırır (0 = arka, 1 = ön)."""
    o = int(on[1:3], 16), int(on[3:5], 16), int(on[5:7], 16)
    a = int(arka[1:3], 16), int(arka[3:5], 16), int(arka[5:7], 16)
    return "#%02x%02x%02x" % tuple(
        int(round(a[i] + (o[i] - a[i]) * oran)) for i in range(3))


def _yorumlayici(master) -> int:
    """Widget'in bağlı olduğu Tcl yorumlayıcısının kimliği.

    NEDEN GEREKLİ: PhotoImage bir yorumlayıcıya aittir. Testler arka arkaya
    birden çok Tk kökü kurup yıkıyor; önbellekte kalan eski resim yeni kökte
    `image "pyimageN" doesn\'t exist` hatası veriyordu. Anahtar yorumlayıcıyı
    da içerince her kök kendi resmini üretir.
    """
    try:
        return master.tk.interpaddr()
    except Exception:                       # noqa: BLE001
        return 0


def resim(ad: str, boyut: int, renk: str, zemin: str, master=None):
    """Simgeyi `boyut`×`boyut` bir PhotoImage olarak döndürür.

    `zemin` saydamlık yerine kullanılır: Tk'nin PhotoImage'inde piksel başına
    alfa yok, bu yüzden kenar yumuşatma rengi zemine karıştırarak yapılır.
    Simgenin üstüne konduğu yüzeyin rengi verilmelidir.

    `master` verilirse resim o widget'in yorumlayıcısında üretilir; birden çok
    Tk kökü olan ortamlarda (testler) şart.
    """
    anahtar = (_yorumlayici(master) if master is not None else 0,
               ad, boyut, renk, zemin)
    if anahtar in _ONBELLEK:
        return _ONBELLEK[anahtar]
    tanim = _SIMGELER.get(ad)
    if tanim is None:
        return None
    parcalar = _parcalar(tanim)
    daireler = tanim.get("d", ())
    try:
        img = (tk.PhotoImage(width=boyut, height=boyut, master=master)
               if master is not None
               else tk.PhotoImage(width=boyut, height=boyut))
    except tk.TclError:
        return None               # Tk yok / kök yıkılmış: simgesiz devam et
    olcek = 24.0 / boyut          # piksel → simge uzayı
    yari = _KALINLIK / 2.0
    bant = olcek                  # kenar yumuşatma bandı = 1 piksel

    satirlar = []
    for py in range(boyut):
        uy = (py + 0.5) * olcek
        hucre = []
        for px in range(boyut):
            ux = (px + 0.5) * olcek
            d = 1e9
            for (x1, y1, x2, y2) in parcalar:
                u = _uzaklik(ux, uy, x1, y1, x2, y2)
                if u < d:
                    d = u
                    if d <= 0.0:
                        break
            for (cx, cy, r) in daireler:
                u = abs(((ux - cx) ** 2 + (uy - cy) ** 2) ** 0.5 - r)
                if u < d:
                    d = u
            kapsam = (yari - d) / bant + 0.5
            if kapsam <= 0.0:
                hucre.append(zemin)
            elif kapsam >= 1.0:
                hucre.append(renk)
            else:
                hucre.append(_harman(renk, zemin, kapsam))
        satirlar.append("{" + " ".join(hucre) + "}")
    img.put(" ".join(satirlar), to=(0, 0))
    _SAKLA.append(img)
    _ONBELLEK[anahtar] = img
    return img


def temizle():
    """Tema/dil değişiminde önbelleği boşaltır (renkler değişmiş olabilir)."""
    _ONBELLEK.clear()
    del _SAKLA[:]
