"""BI Platform RESTful Web Services istemcisi (yalnız stdlib).

Java SDK'sına bağlı değildir. Uçlar SAP kılavuzlarından alındı ve
laboratuvarda (BI 2025) ölçüldü; bkz. `webi_purge.py`.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

ZAMAN_ASIMI = 120


class RestError(Exception):
    """Sunucunun verdiği hata; `kod` HTTP kodudur (0 = bağlantı kurulamadı)."""

    def __init__(self, kod: int, mesaj: str):
        super().__init__(mesaj)
        self.kod = kod


def kok_adres(sunucu: str, port: int = 6405) -> str:
    """`SRV`, `SRV:6400`, `http://srv:8080` → `http://srv:<port>/biprws`.

    CMS adresindeki 6400 REST kapısı DEĞİLDİR; o yüzden portu yok sayılır.
    Tam adres (http/https) verilirse olduğu gibi kullanılır.
    """
    s = (sunucu or "").strip().rstrip("/")
    if re.match(r"https?://", s, re.I):
        return s if s.lower().endswith("/biprws") else s + "/biprws"
    ad = s.lstrip("@").split(":", 1)[0]
    return "http://%s:%d/biprws" % (ad, port)


def _hata_metni(govde: str) -> str:
    try:
        d = json.loads(govde)
        if isinstance(d, dict):
            ic = d.get("error") if isinstance(d.get("error"), dict) else d
            return str(ic.get("message") or ic.get("error_code") or govde)[:400]
    except ValueError:
        pass
    m = re.search(r"<message>(.*?)</message>", govde, re.S)
    return " ".join((m.group(1) if m else govde).split())[:400]


class RestClient:
    """Tek oturum. `with` ile kullanılır; çıkışta oturum her koşulda kapanır."""

    def __init__(self, sunucu: str, kullanici: str, parola: str,
                 auth: str = "secEnterprise", port: int = 6405):
        self.kok = kok_adres(sunucu, port)
        self._giris = {"userName": kullanici, "password": parola, "auth": auth}
        self._token = ""

    def __enter__(self) -> "RestClient":
        self.logon()
        return self

    def __exit__(self, *_a) -> None:
        self.logoff()

    # ------------------------------------------------------------- istekler
    def istek(self, metot: str, yol: str, govde=None, *, xml: str | None = None):
        """JSON yanıtı döndürür (yanıt boşsa `{}`)."""
        basliklar = {"Accept": "application/json"}
        veri = b"" if metot in ("PUT", "POST") else None
        if xml is not None:
            veri = xml.encode("utf-8")
            basliklar["Content-Type"] = "application/xml"
        elif govde is not None:
            veri = json.dumps(govde).encode("utf-8")
            basliklar["Content-Type"] = "application/json"
        elif veri is not None:
            # Gövdesiz PUT/POST'ta da tür şart: yazılmazsa urllib form türü
            # ekler ve sunucu "Unsupported media type" (RWS 00067) der.
            basliklar["Content-Type"] = "application/json"
        if self._token:
            basliklar["X-SAP-LogonToken"] = '"%s"' % self._token.strip('"')
        r = urllib.request.Request(self.kok + yol, data=veri, method=metot,
                                   headers=basliklar)
        try:
            with urllib.request.urlopen(r, timeout=ZAMAN_ASIMI) as y:
                metin = y.read().decode("utf-8", "replace")
                if yol == "/logon/long" and metot == "POST":
                    self._token = y.headers.get("X-SAP-LogonToken") or ""
        except urllib.error.HTTPError as e:
            raise RestError(e.code, _hata_metni(
                e.read().decode("utf-8", "replace")) or str(e)) from None
        except OSError as e:
            raise RestError(0, "%s adresine ulaşılamadı: %s"
                            % (self.kok, getattr(e, "reason", e))) from None
        if not metin.strip():
            return {}
        try:
            return json.loads(metin)
        except ValueError:
            return {"_ham": metin}

    # --------------------------------------------------------------- oturum
    def logon(self) -> None:
        d = self.istek("POST", "/logon/long", self._giris)
        self._token = self._token or str(d.get("logonToken") or "")
        if not self._token:
            raise RestError(0, "Sunucu oturum anahtarı vermedi.")

    def logoff(self) -> None:
        if self._token:
            try:
                self.istek("POST", "/logoff")
            except RestError:
                pass                     # oturum zaten düşmüş olabilir
            self._token = ""

    # ------------------------------------------------------------ CMS sorgusu
    def sorgu(self, sql: str, sayfa_boyu: int = 200) -> list[dict]:
        """CMS sorgusunu sayfalayarak çalıştırır; kayıtları sözlük verir."""
        out: list[dict] = []
        sayfa = 1
        while True:
            d = self.istek("POST", "/v1/cmsquery?page=%d&pagesize=%d"
                           % (sayfa, sayfa_boyu), {"query": sql})
            kayitlar = liste(d.get("entries"))
            out.extend(kayitlar)
            if len(kayitlar) < sayfa_boyu:
                return out
            sayfa += 1


def liste(x) -> list:
    """REST tek öğeyi bazen liste yerine nesne olarak verir."""
    if x is None or x == "":
        return []
    return x if isinstance(x, list) else [x]
