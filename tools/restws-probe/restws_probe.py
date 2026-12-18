"""RESTful Web Services sondası — WebI raporlarını *veri taşımadan* okumak
mümkün mü, ölçerek söyler.

NEDEN VAR
=========
Bugün rapor yapısı iki yoldan geliyor ve ikisi de raporun **tamamını**
indiriyor: Promotion Manager (LCMBIAR) ve doğrudan `.wid` indirme. Ölçüldü —
36,7 MB'lık gerçek bir arşivde akışların **%68,5'i raporun içinde saklanan
sonuç verisi**, uygulamanın okuduğu ise **%5,1**.

SAP'nin RESTful Web Services'i (`/biprws/raylight/v1`) rapor yapısını XML/JSON
olarak verir: sorgular, nesneler, nitelikler, değişkenler. **Veri gelmez.**
Kavramsal olarak aradığımız hızlanma budur.

Bu betik onu *denemez*, **ÖLÇER**: uç var mı, yetki yetiyor mu, bir belge
kaç saniyede okunuyor, ve tüm envanter için tahmini süre ne.

ÇALIŞTIRMA
==========
    python restws_probe.py --host sapbo.kurum.local --user Administrator
    (parola sorulur; ekrana yazılmaz, diske YAZILMAZ, komut satırına GİRMEZ)

    --port 6405        RESTful WS portu (varsayılan 6405)
    --auth secEnterprise | secLDAP | secWinAD
    --ornek 25         kaç belge örneklenip ölçülecek
    --json rapor.json  ölçümü dosyaya da yaz
    --https            TLS kullan (port genelde 6405 ya da 8443)

Yalnız **stdlib** kullanır: iş makinesine bir şey kurmanız gerekmez.
Yalnız OKUR (GET); hiçbir şeyi değiştirmez.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import random
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from xml.etree import ElementTree as ET

if hasattr(sys.stdout, "buffer"):
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace", write_through=True)

ZAMAN_ASIMI = 30


class Sonda:
    def __init__(self, host, port, user, password, auth, https=False):
        sema = "https" if https else "http"
        self.kok = "%s://%s:%d/biprws" % (sema, host, port)
        self.user, self.password, self.auth = user, password, auth
        self.token = None
        self.olcum = {"kok": self.kok, "adimlar": []}
        # Kurum içi sunucularda öz-imzalı sertifika olağan; sonda yalnız OKUR
        # ve parolayı zaten kendi açtığı bağlantıda taşır. Doğrulamayı
        # kapatmak bilinçli bir gevşetmedir ve rapora yazılır.
        self._ctx = ssl._create_unverified_context() if https else None
        self.https = https

    # ------------------------------------------------------------ altyapı
    def _iste(self, yol, metot="GET", govde=None, kabul="application/xml"):
        url = self.kok + yol
        veri = govde.encode("utf-8") if govde else None
        r = urllib.request.Request(url, data=veri, method=metot)
        r.add_header("Accept", kabul)
        if govde:
            r.add_header("Content-Type", "application/xml")
        if self.token:
            r.add_header("X-SAP-LogonToken", self.token)
        t = time.perf_counter()
        try:
            if self._ctx is not None:
                yanit = urllib.request.urlopen(r, timeout=ZAMAN_ASIMI, context=self._ctx)
            else:
                yanit = urllib.request.urlopen(r, timeout=ZAMAN_ASIMI)
            with yanit as y:
                icerik = y.read().decode("utf-8", "replace")
                return y.status, icerik, time.perf_counter() - t
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace"), time.perf_counter() - t
        except Exception as e:                        # noqa: BLE001
            return 0, "%s: %s" % (type(e).__name__, e), time.perf_counter() - t

    def _adim(self, ad, ok, ayrinti, sure=None):
        self.olcum["adimlar"].append(
            {"adim": ad, "ok": bool(ok), "ayrinti": ayrinti,
             "sure_sn": round(sure, 3) if sure is not None else None})
        isaret = "✔" if ok else "✘"
        s = "  (%.2f sn)" % sure if sure is not None else ""
        print("%s %-38s %s%s" % (isaret, ad, ayrinti, s))
        return ok

    # -------------------------------------------------------------- adımlar
    def port_acik(self, host, port):
        t = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=8):
                return self._adim("Port erişilebilir", True, "%s:%d" % (host, port),
                                  time.perf_counter() - t)
        except Exception as e:                        # noqa: BLE001
            return self._adim("Port erişilebilir", False,
                              "%s:%d — %s  (RESTful WS servisi kapalı olabilir)"
                              % (host, port, e), time.perf_counter() - t)

    def kok_var(self):
        kod, govde, sure = self._iste("/logon/long")
        # 200 = logon şablonu döner; 401/405 de "uç var" demektir
        ok = kod in (200, 401, 403, 405)
        return self._adim("RESTful WS kökü yanıt veriyor", ok,
                          "HTTP %s" % (kod or govde[:60]), sure)

    def logon(self):
        govde = ("<attrs xmlns=\"http://www.sap.com/rws/bip\">"
                 "<attr name=\"userName\" type=\"string\">%s</attr>"
                 "<attr name=\"password\" type=\"string\">%s</attr>"
                 "<attr name=\"auth\" type=\"string\" "
                 "possibilities=\"secEnterprise,secLDAP,secWinAD,secSAPR3\">%s</attr>"
                 "</attrs>" % (_esc(self.user), _esc(self.password), _esc(self.auth)))
        kod, yanit, sure = self._iste("/logon/long", "POST", govde)
        if kod != 200:
            return self._adim("Oturum açma", False,
                              "HTTP %s — %s" % (kod, _kisa(yanit)), sure)
        try:
            kok = ET.fromstring(yanit)
            for a in kok.iter():
                if a.tag.endswith("attr") and a.attrib.get("name") == "logonToken":
                    self.token = a.text
        except ET.ParseError:
            pass
        if not self.token:                            # bazı sürümler başlıkta döner
            self.token = _basliktan_token(yanit)
        return self._adim("Oturum açma", bool(self.token),
                          "token alındı" if self.token else "token yok", sure)

    def belge_sayimi(self):
        kod, yanit, sure = self._iste("/raylight/v1/documents?limit=1&offset=0")
        if kod != 200:
            return self._adim("Belge listesi (raylight)", False,
                              "HTTP %s — %s" % (kod, _kisa(yanit)), sure), []
        toplam = None
        for m in ("total", "totalCount"):
            i = yanit.find("<%s>" % m)
            if i >= 0:
                j = yanit.find("</%s>" % m, i)
                toplam = yanit[i + len(m) + 2:j].strip()
                break
        self._adim("Belge listesi (raylight)", True,
                   "erişim var" + (" · toplam %s belge" % toplam if toplam else ""), sure)
        self.olcum["belge_toplam"] = toplam
        return True, []

    def belgeleri_getir(self, sinir=500):
        """Sayfalayarak belge kimliklerini toplar (yalnız üst veri)."""
        kimlikler, offset, t0 = [], 0, time.perf_counter()
        while len(kimlikler) < sinir:
            kod, yanit, _ = self._iste(
                "/raylight/v1/documents?limit=50&offset=%d" % offset)
            if kod != 200:
                break
            try:
                kok = ET.fromstring(yanit)
            except ET.ParseError:
                break
            bulunan = 0
            for d in kok.iter():
                if d.tag.endswith("document"):
                    kid = ad = None
                    for c in d:
                        if c.tag.endswith("}id") or c.tag == "id":
                            kid = (c.text or "").strip()
                        elif c.tag.endswith("}name") or c.tag == "name":
                            ad = (c.text or "").strip()
                    if kid:
                        kimlikler.append((kid, ad or ""))
                        bulunan += 1
            if not bulunan:
                break
            offset += 50
        self._adim("Belge kimlikleri sayfalandı", bool(kimlikler),
                   "%d belge" % len(kimlikler), time.perf_counter() - t0)
        return kimlikler

    def belge_olc(self, kimlikler, ornek):
        """Örnek belgelerde dataproviders + dataobjects okuyup süre ölçer."""
        if not kimlikler:
            return
        sec = random.sample(kimlikler, min(ornek, len(kimlikler)))
        sureler, bayt, turler, nesne_toplam, hata = [], 0, {}, 0, 0
        print()
        print("  --- örnek belgeler ---")
        for kid, ad in sec:
            t = time.perf_counter()
            kod, yanit, _ = self._iste("/raylight/v1/documents/%s/dataproviders" % kid)
            if kod != 200:
                hata += 1
                print("     ✘ %-40s HTTP %s" % ((ad or kid)[:40], kod))
                continue
            bayt += len(yanit)
            dp_kimlikleri = _dp_kimlikleri(yanit)
            for dp in dp_kimlikleri:
                k2, y2, _ = self._iste(
                    "/raylight/v1/documents/%s/dataproviders/%s" % (kid, dp))
                if k2 == 200:
                    bayt += len(y2)
                    tur = _etiket_degeri(y2, "dataSourceType") or "?"
                    turler[tur] = turler.get(tur, 0) + 1
                    nesne_toplam += y2.count("<expression")
            sureler.append(time.perf_counter() - t)
            print("     ✔ %-40s %d sağlayıcı  %.2f sn"
                  % ((ad or kid)[:40], len(dp_kimlikleri), sureler[-1]))

        if not sureler:
            self._adim("Örnek ölçüm", False, "hiçbir belge okunamadı")
            return
        ort = sum(sureler) / len(sureler)
        self.olcum.update({
            "ornek_belge": len(sureler),
            "ortalama_sn": round(ort, 3),
            "toplam_bayt": bayt,
            "belge_basina_kb": round(bayt / len(sureler) / 1024, 1),
            "kaynak_turleri": turler,
            "okunan_nesne": nesne_toplam,
            "hatali": hata,
        })
        print()
        self._adim("Örnek ölçüm", True,
                   "%d belge · ortalama %.2f sn · belge başına %.1f KB"
                   % (len(sureler), ort, bayt / len(sureler) / 1024))
        if turler:
            print("     veri kaynağı türleri: %s"
                  % ", ".join("%s=%d" % kv for kv in sorted(turler.items())))
            if "fhsql" in turler:
                print("     ⚠ fhsql (serbest SQL) sağlayıcı VAR — bunlar universe "
                      "kullanmaz, izlenemezler")

    def logoff(self):
        if self.token:
            self._iste("/logoff", "POST", "<attrs/>")


# ---------------------------------------------------------------- yardımcı
def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _kisa(s, n=110):
    return " ".join((s or "").split())[:n]


def _basliktan_token(yanit):
    for satir in (yanit or "").splitlines():
        if "logonToken" in satir and ">" in satir:
            try:
                return satir.split(">", 1)[1].split("<", 1)[0].strip()
            except Exception:                         # noqa: BLE001
                return None
    return None


def _etiket_degeri(xml, etiket):
    i = xml.find("<%s>" % etiket)
    if i < 0:
        return None
    j = xml.find("</%s>" % etiket, i)
    return xml[i + len(etiket) + 2:j].strip() if j > i else None


def _dp_kimlikleri(xml):
    out = []
    try:
        kok = ET.fromstring(xml)
    except ET.ParseError:
        return out
    for d in kok.iter():
        if d.tag.endswith("dataprovider"):
            for c in d:
                if c.tag.endswith("}id") or c.tag == "id":
                    if c.text:
                        out.append(c.text.strip())
                    break
    return out


def main(argv=None):
    p = argparse.ArgumentParser(
        description="SAP BO RESTful Web Services fizibilite sondası (yalnız okur)")
    p.add_argument("--host", required=True, help="BO sunucu adı (CMS ile aynı olabilir)")
    p.add_argument("--port", type=int, default=6405, help="RESTful WS portu (6405)")
    p.add_argument("--user", required=True)
    p.add_argument("--auth", default="secEnterprise")
    p.add_argument("--ornek", type=int, default=10, help="kaç belge örneklenecek")
    p.add_argument("--sinir", type=int, default=200, help="kaç belge kimliği toplanacak")
    p.add_argument("--https", action="store_true")
    p.add_argument("--json", metavar="DOSYA")
    a = p.parse_args(argv)

    # Parola: sorulur. Komut satırına GİRMEZ (işlem listesinde görünürdü),
    # diske YAZILMAZ. Betik bittiğinde bellekten başka yerde durmaz.
    pwd = os.environ.get("BO_PASSWORD") or getpass.getpass("Parola: ")

    print("=" * 78)
    print("SAP BO RESTful Web Services — fizibilite sondası")
    print("=" * 78)
    s = Sonda(a.host, a.port, a.user, pwd, a.auth, a.https)
    print("kök: %s" % s.kok)
    if s.https:
        print("NOT: TLS sertifikası DOĞRULANMIYOR (kurum içi öz-imzalı sertifika varsayımı)")
    print()

    t0 = time.perf_counter()
    try:
        if not s.port_acik(a.host, a.port):
            print()
            print("Port kapalı. Kontrol listesi için betiğin başındaki belgeye ve")
            print("docs/RESTFUL-WS.md dosyasına bakın.")
            return 2
        if not s.kok_var():
            print()
            print("Port açık ama /biprws yanıt vermiyor: RESTful WS uygulaması")
            print("(WACS ya da Tomcat üzerinde) dağıtılmamış olabilir.")
            return 2
        if not s.logon():
            print()
            print("Oturum açılamadı. Kullanıcı/parola/auth türünü ve bu kullanıcının")
            print("'RESTful Web Service' erişim hakkını kontrol edin.")
            return 2
        s.belge_sayimi()
        kimlikler = s.belgeleri_getir(a.sinir)
        s.belge_olc(kimlikler, a.ornek)
    finally:
        s.logoff()

    s.olcum["toplam_sn"] = round(time.perf_counter() - t0, 2)
    print()
    print("=" * 78)
    ort = s.olcum.get("ortalama_sn")
    if ort:
        for n in (500, 1000, 2000):
            print("  %4d belge için kaba tahmin: %5.1f dakika (tek akış, %.2f sn/belge)"
                  % (n, n * ort / 60, ort))
        print()
        print("  Bunu .wid indirme süresiyle KARŞILAŞTIRIN: uygulamadaki")
        print("  CMS ▸ İndir adımında aynı sayıda rapor ne kadar sürüyor?")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(s.olcum, fh, ensure_ascii=False, indent=1)
        print("  JSON yazıldı: %s" % a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
