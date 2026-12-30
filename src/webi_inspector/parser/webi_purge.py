"""WebI ANA raporlarının saklı verisini boşaltma (purge).

ÖLÇÜLDÜ — laboratuvar, BI 2025 (14.4), 29.12.2026, geçici kopyalar üzerinde:

* Purge SORGU başınadır: ``PUT documents/{id}/dataproviders/{dp}?purge=true``.
* Purge önce yalnız sunucu belleğindedir. Belge ``Unused`` yapılarak
  kaydedilmeden kapatılınca satır sayısı 147 → 0 → yine 147 oldu ve CMS
  kaydında HİÇBİR alan değişmedi. Deneme kipi ve hata yolu buna dayanır.
* Gövdesiz ``PUT documents/{id}`` kaydeder; satırlar kalıcı olarak 0 olur.
  7 sorgulu raporda dosya 419 KB → 102 KB.
* Kaydetme ``SI_UPDATE_TS``yi yeniler: fark kipi raporu "değişmiş" görür.
* Zamanlanmış kopyalar (instance) ve onların tarihleri değişmedi.

DOKUNULMAYANLAR (hep atlanır, sebebiyle listelenir):

* Yenilenemeyen sorgusu olan rapor (``@refreshable = false``): boşaltılan
  veri bir daha geri gelmez.
* Başka rapora veri kaynağı olan rapor (``SI_DOCUMENTS_OF_WID``). Kaynak
  boşalınca öteki raporun ne yaptığı ÖLÇÜLMEDİ; bu yüzden dokunulmaz.
  Ölçüldü: CMS bu listede SİLİNMİŞ raporları da tutuyor. Silinmiş olanla
  yetkimizin görmediği ayırt edilemediğinden ikisi de atlama sebebidir,
  ama açıklamada ayrı yazılır.
"""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from .rest_client import RestClient, RestError, liste

_BELGE = "/raylight/v1/documents/%s"
_KAPAT = "<document><state>Unused</state></document>"
_KISISEL_TURLER = {"favoritesfolder", "inbox"}
SAYFA = 500
#: Art arda bu kadar hata olursa durulur: sunucu düşmüş ya da oturum bitmiştir.
ARDISIK_HATA_SINIRI = 5

BEKLIYOR, DENENDI, TAMAM, BOS, ATLANDI, HATA = (
    "bekliyor", "deneme başarılı", "purge edildi", "zaten boş", "atlandı", "hata")


@dataclass
class Rapor:
    id: str
    ad: str
    cuid: str = ""
    klasor: str = ""
    tarih: str = ""
    kisisel: bool = False
    #: Bu raporu veri kaynağı olarak kullanan rapor sayısı
    kullanan: int = 0
    #: Bunlardan CMS'te görünmeyenler (silinmiş ya da yetki dışı)
    gorunmeyen: int = 0
    durum: str = BEKLIYOR
    not_: str = ""
    satir: int = 0
    yedek: str = ""


@dataclass
class PurgeSonucu:
    raporlar: list[Rapor] = field(default_factory=list)
    deneme: bool = True
    iptal: bool = False
    ok: bool = False
    message: str = ""
    rapor_yolu: str = ""

    def say(self, durum: str) -> int:
        return sum(1 for r in self.raporlar if r.durum == durum)


# ------------------------------------------------------------------ listeleme
def _hepsi(c: RestClient, alanlar: str, kosul: str) -> list[dict]:
    """SI_ID ile ilerler. CMS, TOP yazılmayan sorguyu sessizce 1000'de keser."""
    out: list[dict] = []
    son = 0
    while True:
        k = c.sorgu("SELECT TOP %d %s FROM CI_INFOOBJECTS WHERE %s AND SI_ID>%d"
                    " ORDER BY SI_ID ASC" % (SAYFA, alanlar, kosul, son), SAYFA)
        yeni = [x for x in k if int(x["SI_ID"]) > son]
        out.extend(yeni)
        if len(k) < SAYFA or not yeni:
            return out
        son = max(int(x["SI_ID"]) for x in yeni)


def _kimlikler(x) -> set[str]:
    """CMS nesne torbası ``{"SI_TOTAL": 2, "1": 5437, "2": 7389}`` → kimlikler."""
    if not isinstance(x, dict):
        return set()
    return {str(v) for k, v in x.items() if str(k).isdigit()}


def kaynak_notu(r: "Rapor") -> str:
    s = "%d rapora veri kaynağı" % r.kullanan
    if r.gorunmeyen:
        s += " (%d tanesi görünmüyor: silinmiş ya da yetki yok)" % r.gorunmeyen
    return s


def raporlari_listele(c: RestClient) -> list[Rapor]:
    """Yalnız ana raporlar: ``SI_KIND='Webi' AND SI_INSTANCE=0``."""
    klasor = {str(k["SI_ID"]): k for k in _hepsi(
        c, "SI_ID, SI_NAME, SI_PARENTID, SI_KIND",
        "SI_KIND IN ('Folder','FavoritesFolder','Inbox')")}
    out = []
    kullananlar: dict[str, set[str]] = {}
    for x in _hepsi(c, "SI_ID, SI_CUID, SI_NAME, SI_PARENTID, SI_UPDATE_TS,"
                       " SI_INSTANCE, SI_DOCUMENTS_OF_WID",
                    "SI_KIND='Webi' AND SI_INSTANCE=0"):
        # Sorgu zaten eliyor; ikinci kez bakmak bedava, yanılmak pahalı.
        if str(x.get("SI_INSTANCE")).lower() not in ("false", "0"):
            continue
        yol, kisisel, p, gorulen = [], False, str(x.get("SI_PARENTID") or ""), set()
        while p in klasor and p not in gorulen:
            gorulen.add(p)
            k = klasor[p]
            yol.append(str(k.get("SI_NAME") or ""))
            kisisel |= str(k.get("SI_KIND") or "").lower() in _KISISEL_TURLER
            p = str(k.get("SI_PARENTID") or "")
        if any(a.startswith("~WebIntelligence") for a in yol):
            continue                     # WebI'ın kendi otomatik kayıtları
        if not yol:
            # Klasörü okunamayan raporun kime ait olduğunu bilmiyoruz.
            yol, kisisel = ["(klasörü okunamadı)"], True
        kullananlar[str(x["SI_ID"])] = _kimlikler(x.get("SI_DOCUMENTS_OF_WID"))
        out.append(Rapor(
            id=str(x["SI_ID"]), ad=str(x.get("SI_NAME") or x["SI_ID"]),
            cuid=str(x.get("SI_CUID") or ""), klasor="/".join(reversed(yol)),
            tarih=str(x.get("SI_UPDATE_TS") or ""), kisisel=kisisel,
            kullanan=len(kullananlar[str(x["SI_ID"])])))
    tum = sorted(set().union(*kullananlar.values()), key=int) if kullananlar else []
    var: set[str] = set()
    for i in range(0, len(tum), 200):
        var |= {str(k["SI_ID"]) for k in c.sorgu(
            "SELECT TOP 200 SI_ID FROM CI_INFOOBJECTS WHERE SI_ID IN (%s)"
            % ",".join(tum[i:i + 200]), 200)}
    for r in out:
        r.gorunmeyen = len(kullananlar[r.id] - var)
    out.sort(key=lambda r: (r.kisisel, r.klasor.lower(), r.ad.lower()))
    return out


# ---------------------------------------------------------------- tek rapor
def _sorgular(c: RestClient, belge: str) -> list[dict]:
    d = c.istek("GET", _BELGE % belge + "/dataproviders")
    return liste((d.get("dataproviders") or {}).get("dataprovider"))


def _satir(dp: dict) -> int:
    if dp.get("rowCount") is None:
        raise RestError(0, "Sunucu satır sayısını bildirmedi (%s)." % dp.get("id"))
    return int(dp["rowCount"])


def rapor_purge(c: RestClient, r: Rapor, deneme: bool) -> None:
    """Tek raporu işler, sonucu `r` üzerine yazar. Yalnız bağlantı hatası fırlar.

    Kaydetme TEK yerdedir ve ancak bütün sorgular 0 satır okunduktan sonra
    çağrılır. Başka her çıkışta belge kaydedilmeden kapatılır.
    """
    if r.kullanan:
        r.durum, r.not_ = ATLANDI, kaynak_notu(r)
        return
    try:
        dpler = _sorgular(c, r.id)
        if not dpler:
            r.durum, r.not_ = ATLANDI, "sorgusu yok"
            return
        kalici = [str(d.get("name") or d["id"]) for d in dpler
                  if str(d.get("@refreshable")).lower() != "true"]
        if kalici:
            r.durum = ATLANDI
            r.not_ = "yenilenemeyen sorgu: " + ", ".join(kalici)
            return
        r.satir = sum(_satir(d) for d in dpler)
        if not r.satir:
            r.durum = BOS
            return
        for d in dpler:
            c.istek("PUT", _BELGE % r.id + "/dataproviders/%s?purge=true" % d["id"])
        kalan = sum(_satir(d) for d in _sorgular(c, r.id))
        if kalan:
            r.durum, r.not_ = HATA, "%d satır boşalmadı, kaydedilmedi" % kalan
            return
        if deneme:
            r.durum = DENENDI
            return
        # Listelendikten sonra biri raporu değiştirdiyse yedek ve karar eskidir.
        simdi = c.sorgu("SELECT SI_ID, SI_UPDATE_TS FROM CI_INFOOBJECTS"
                        " WHERE SI_ID=%s" % r.id)
        if not simdi or str(simdi[0].get("SI_UPDATE_TS") or "") != r.tarih:
            r.durum, r.not_ = ATLANDI, "listelendikten sonra değişmiş"
            return
        c.istek("PUT", _BELGE % r.id)                    # KAYDET
        r.durum = TAMAM
    except RestError as e:
        r.durum, r.not_ = HATA, str(e)
        if e.kod in (0, 401):
            raise
    finally:
        try:
            c.istek("PUT", _BELGE % r.id, xml=_KAPAT)    # kaydetmeden kapat
        except RestError:
            pass


# ------------------------------------------------------------------- toplu iş
def yedek_haritasi(klasor: str) -> dict[str, str]:
    """İndiricinin yazdığı manifest: CUID → var olan ve boş olmayan .wid yolu."""
    try:
        with open(os.path.join(klasor, "manifest.json"), encoding="utf-8") as fh:
            kayit = json.load(fh).get("reports") or []
    except (OSError, ValueError):
        return {}
    out = {}
    for k in kayit:
        yol = os.path.join(klasor, str(k.get("file") or ""))
        if k.get("cuid") and os.path.isfile(yol) and os.path.getsize(yol) > 0:
            out[k["cuid"]] = yol
    return out


def calistir(c: RestClient, raporlar: list[Rapor], *, deneme: bool = True,
             yedek_klasoru: str = "",
             yedekle: Optional[Callable[[list[Rapor], str], object]] = None,
             ilerleme: Optional[Callable[[int, int, str], None]] = None,
             log: Optional[Callable[[str], None]] = None,
             iptal: Optional[Callable[[], bool]] = None) -> PurgeSonucu:
    """Raporları sırayla işler. Bir raporun hatası ötekileri durdurmaz.

    `yedekle` verilirse gerçek purge'den önce çağrılır; yedeği diskte
    görünmeyen rapora DOKUNULMAZ. Deneme kipinde yedek alınmaz.
    """
    yaz = log or (lambda _s: None)
    dur = iptal or (lambda: False)
    res = PurgeSonucu(raporlar=raporlar, deneme=deneme)
    for r in raporlar:
        r.durum, r.not_, r.satir, r.yedek = BEKLIYOR, "", 0, ""

    if yedekle and not deneme:
        hedef = [r for r in raporlar if not r.kullanan]
        yaz("%d raporun yedeği alınıyor: %s" % (len(hedef), yedek_klasoru))
        yedekle(hedef, yedek_klasoru)
        harita = yedek_haritasi(yedek_klasoru)
        for r in hedef:
            r.yedek = harita.get(r.cuid, "")
            if not r.yedek:
                r.durum, r.not_ = ATLANDI, "yedeği alınamadı"

    ardisik = 0
    for i, r in enumerate(raporlar, 1):
        if dur():
            res.iptal = True
            break
        if r.durum == BEKLIYOR:
            try:
                rapor_purge(c, r, deneme)
            except RestError:
                pass                     # sonucu `r` üzerinde yazılı
            ardisik = ardisik + 1 if r.durum == HATA else 0
        yaz("%s [%s] %s%s" % (r.ad, r.id, r.durum, " — " + r.not_ if r.not_ else ""))
        if ilerleme:
            ilerleme(i, len(raporlar), r.ad)
        if ardisik >= ARDISIK_HATA_SINIRI:
            yaz("Art arda %d hata: işlem durduruldu." % ardisik)
            res.iptal = True
            break

    if yedek_klasoru and not deneme:
        res.rapor_yolu = _csv_yaz(res, yedek_klasoru)
    res.ok = not res.iptal and not res.say(HATA)
    res.message = ("%d %s · %d zaten boş · %d atlandı · %d hata" % (
        res.say(DENENDI if deneme else TAMAM), DENENDI if deneme else TAMAM,
        res.say(BOS), res.say(ATLANDI), res.say(HATA)))
    if res.iptal:
        res.message = "Yarıda kaldı: %s · %d işlenmedi" % (res.message,
                                                          res.say(BEKLIYOR))
    return res


def _csv_yaz(res: PurgeSonucu, klasor: str) -> str:
    yol = os.path.join(klasor, "purge-%s.csv" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    try:
        os.makedirs(klasor, exist_ok=True)
        with open(yol, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["SI_ID", "Rapor", "Klasör", "Sonuç", "Açıklama",
                        "Boşaltılan satır", "Yedek"])
            for r in res.raporlar:
                w.writerow([r.id, r.ad, r.klasor, r.durum, r.not_, r.satir, r.yedek])
    except OSError:
        return ""
    return yol
