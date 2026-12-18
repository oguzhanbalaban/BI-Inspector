"""
.wid (Web Intelligence document) çözümleyici.

Bir .wid dosyası aslında bir ZIP arşividir. İçindeki akışlar (stream):

  Data/C3/DATAPROVIDERS/DP*/DP_Generic
      -> Sorgu adı (uint32 uzunluk + UTF-16LE ad, ofset 8'de)
      -> Universe adı/yolu (uzunluk-önekli UTF-8: "Satis.unx", "[Universes]/Finans/")
      -> QuerySpec XML (UTF-16LE): sorgudaki result object'ler ve filtreler

  Data/C3/Document_WDMGraph
      -> Nesnelerin nitelik (Dimension/Measure), veri tipi ve agregasyon
         bilgisini içeren ikili sözlük kayıtları.

Bu modül bu akışları ayrıştırıp Report/Query/WebiObject modellerini üretir.
DP_DSL akışı (ham SQL) SAP'ye özgü şifreli/sıkıştırılmış olduğundan okunmaz;
nesne listesi için gerekli değildir.
"""

from __future__ import annotations

import io
import json
import os
import re
import struct
import zipfile
from xml.etree import ElementTree as ET

from . import reportspec
from .models import (
    DIMENSION,
    MEASURE,
    Query,
    Report,
    WebiObject,
)

# ---------------------------------------------------------------------------
# WDMGraph ikili kayıtlarındaki tür kodları (tersine mühendislikle çıkarıldı)
# ---------------------------------------------------------------------------
# Kayıt kuyruğu: <5 x uint32> = (dtype, qualif, agg, scope, cube_id)
#   dtype : 4 -> String, 2 -> Number, 128 -> DateTime
#   qualif: 0 -> Measure, !=0 -> Dimension
#   agg   : measure agregasyon fonksiyonu (3 -> Sum, ...)
_DTYPE_MAP = {4: "String", 2: "Number", 128: "DateTime", 8: "Number"}
_AGG_MAP = {0: "-", 1: "Count", 2: "Average", 3: "Sum", 4: "Min", 5: "Max", 14: "—"}

_NOLOCALE = "_NoLocale_".encode("utf-16le")


def _is_wid_zip(z: zipfile.ZipFile) -> bool:
    names = z.namelist()
    return any(n.startswith("Data/C3/DATAPROVIDERS") for n in names) or any(
        n.endswith("Document_WDMGraph") for n in names
    )


def is_wid(path: str) -> bool:
    """Dosya bir WebI belgesi (.wid ZIP) mi?"""
    if not zipfile.is_zipfile(path):
        return False
    try:
        with zipfile.ZipFile(path) as z:
            return _is_wid_zip(z)
    except Exception:
        return False


def is_wid_bytes(data: bytes) -> bool:
    """Bellekteki baytlar bir WebI belgesi (.wid ZIP) mi?

    Not: Bazı .wid dosyaları ZIP başlığından (PK) önce sıfır dolgu içerir; bu
    yüzden 'PK' baytlarına bakmak yerine zipfile ile doğrularız.
    """
    if len(data) < 22:  # asgari bir ZIP (EOCD) boyutu
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return _is_wid_zip(z)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# DOCSPEC ayrıştırma -> belge içindeki rapor sekmelerinin adları
# ---------------------------------------------------------------------------
def _parse_report_tabs(docspec: bytes) -> list[str]:
    """Data/RE/DOCSPEC içinden rapor sekmesi (sheet) adlarını çıkarır.

    Her <REPORT ...> bloğu, doğrudan çocuğu olan
    <PLIST><PVAL NAME="name">{"l":"<ad>"}</PVAL> ile adlandırılır.
    """
    try:
        xml = docspec[8:].decode("utf-8", "replace")
    except Exception:
        return []
    tabs: list[str] = []
    pattern = re.compile(
        r'<REPORT\b[^>]*>\s*<PLIST>\s*<PVAL NAME="name">(\{[^<]*\})</PVAL>'
    )
    for m in pattern.finditer(xml):
        raw = m.group(1)
        try:
            name = json.loads(raw).get("l", raw)
        except Exception:
            name = raw
        tabs.append(name)
    return tabs


# ---------------------------------------------------------------------------
# DP_Generic ayrıştırma
# ---------------------------------------------------------------------------
def _read_dp_name(data: bytes) -> str:
    """DP_Generic başındaki (ofset 8) sorgu adını okur."""
    try:
        ln = struct.unpack_from("<I", data, 8)[0]
        if 0 < ln < 200:
            return data[12 : 12 + ln * 2].decode("utf-16le", "replace")
    except Exception:
        pass
    return ""


def _read_len_prefixed_ending_at(data: bytes, end: int, max_len: int = 200) -> str | None:
    """`end` konumunda biten uzunluk-önekli (u32 LE, bayt sayısı) stringi okur.

    Universe adları UTF-8 saklanır ve Türkçe karakter içerebilir
    (ör. "Arıza.unx", "Bütçe Planı.unx"); bu yüzden ASCII varsayımı
    yapmadan, uzunluk önekini geriye doğru arayarak çözeriz.
    """
    for length in range(5, max_len + 1):
        start = end - length
        if start < 4:
            break
        if struct.unpack_from("<I", data, start - 4)[0] == length:
            raw = data[start:end]
            if b"\x00" in raw:
                continue
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                return raw.decode("latin-1", "replace")
    return None


def _extract_universe(data: bytes) -> tuple[str, str, str]:
    """(tam_universe, dosya, klasör) döndürür. Uzunluk-önekli UTF-8 string arar."""
    uni_file = ""
    folder = ""
    # .unx / .unv ile biten uzunluk-önekli string (Türkçe karakter destekli)
    for m in re.finditer(rb"\.un[xv]", data):
        s = _read_len_prefixed_ending_at(data, m.end())
        if s and s.lower().endswith((".unx", ".unv")):
            uni_file = s
            break
    # "[Universes]..." klasör yolu — uzunluk öneki '[' işaretinin hemen önündedir
    for m in re.finditer(rb"\[Universes\]", data):
        start = m.start()
        if start < 4:
            continue
        length = struct.unpack_from("<I", data, start - 4)[0]
        if 11 <= length <= 300 and start + length <= len(data):
            raw = data[start:start + length]
            if b"\x00" in raw:
                continue
            try:
                folder = raw.decode("utf-8")
            except UnicodeDecodeError:
                folder = raw.decode("latin-1", "replace")
            break
    if folder and uni_file:
        full = folder.rstrip("/") + "/" + uni_file
    else:
        full = uni_file or folder
    return full, uni_file, folder


_DP_LONGNAME_SEP = " - ".encode("utf-16le")


def _extract_dp_longname_universe(data: bytes, dp_name: str) -> str:
    """DP uzun adından universe GÖRÜNEN adını çıkarır (son çare).

    WebI, veri sağlayıcının uzun adını '<sorgu adı> - <universe adı>' biçiminde
    uzunluk-önekli UTF-16 olarak saklar (ör. 'Satış - Butce',
    'STOK ANLIK - Depo'). Universe adı belgenin başka hiçbir okunabilir
    yerinde olmadığında buradan görünen ad elde edilir (.unx'siz kısa ad).
    """
    candidates: list[str] = []
    for m in re.finditer(re.escape(_DP_LONGNAME_SEP), data):
        k = m.start()
        # Ayraçtan geriye, uzunluk öneki ayracı kapsayan bir string arıyoruz
        while k >= 6 and m.start() - k <= 400:
            ln = struct.unpack_from("<I", data, k - 4)[0]
            end = k + ln * 2
            if 4 <= ln <= 200 and end <= len(data) and m.end() <= end:
                raw = data[k:end]
                try:
                    s = raw.decode("utf-16le")
                except UnicodeDecodeError:
                    s = ""
                if s and "\x00" not in s and s.isprintable() and " - " in s:
                    candidates.append(s)
                    break
            k -= 2
    for s in candidates:
        if dp_name and s.startswith(dp_name + " - "):
            return s[len(dp_name) + 3:].strip()
    if len(set(candidates)) == 1 and candidates:
        return candidates[0].split(" - ", 1)[1].strip()
    return ""


def _extract_queryspec_xml(data: bytes) -> str | None:
    start = data.find("<?xml".encode("utf-16le"))
    if start < 0:
        return None
    end_tag = "</queryspec:QuerySpec>".encode("utf-16le")
    end = data.find(end_tag, start)
    if end < 0:
        return None
    return data[start : end + len(end_tag)].decode("utf-16le", "replace")


def _parse_queryspec(
    xml: str,
) -> tuple[str, list[tuple[str, str]], list[str], set[str], set[str]]:
    """(sorgu_adı, [(identifier, name)], [filtreler], measure_idler, dimension_idler).

    Bazı belgelerde nitelik (Dimension/Measure) bilgisi WDMGraph'ta bulunmaz;
    QuerySpec'teki <groupingSets> bölümü measure/dimension kimliklerini
    doğrudan verir — bulunduğunda en güvenilir kaynaktır.
    """
    query_name = ""
    objects: list[tuple[str, str]] = []
    filters: list[str] = []
    meas_ids: set[str] = set()
    dim_ids: set[str] = set()
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        # Namespace'siz kaba geri dönüş
        for ident, name in re.findall(
            r'<resultObjects identifier="([^"]*)" name="([^"]*)"', xml
        ):
            objects.append((ident, name))
        m = re.search(r'<bOQuery name="([^"]*)"', xml)
        meas_ids = set(re.findall(r"<measuresIdentifiers>([^<]+)<", xml))
        dim_ids = set(re.findall(r"<groupByObjectsIdentifiers>([^<]+)<", xml))
        return (m.group(1) if m else ""), objects, filters, meas_ids, dim_ids

    xsi_type = "{http://www.w3.org/2001/XMLSchema-instance}type"
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        etype = (el.get(xsi_type) or "").split(":")[-1]
        if tag == "bOQuery":
            query_name = el.get("name", query_name)
        elif tag == "resultObjects":
            objects.append((el.get("identifier", ""), el.get("name", "")))
        elif tag == "measuresIdentifiers" and el.text:
            meas_ids.add(el.text.strip())
        elif tag == "groupByObjectsIdentifiers" and el.text:
            dim_ids.add(el.text.strip())
        elif etype == "ComparisonCondition" or tag == "ComparisonCondition":
            item = el.get("itemName")
            op = el.get("comparisonOperator")
            if item and op:
                # Prompt mu sabit değer mi olduğunu belirt
                kind = ""
                for child in el:
                    ctype = (child.get(xsi_type) or "").split(":")[-1]
                    if ctype == "QueryPromptOperand":
                        kind = " (prompt)"
                        break
                    if ctype == "ConstantOperand":
                        kind = " (sabit)"
                filters.append(f"{item} {op}{kind}")
    # filtreleri tekilleştir
    filters = list(dict.fromkeys(filters))
    return query_name, objects, filters, meas_ids, dim_ids


# ---------------------------------------------------------------------------
# Document_WDMGraph ayrıştırma -> nesne tür/nitelik sözlüğü
# ---------------------------------------------------------------------------
def _parse_wdmgraph(data: bytes) -> dict[str, dict]:
    """
    Nesne adından nitelik/veri tipi/agregasyon/açıklama bilgisine sözlük.
    Kayıt biçimi: _NoLocale_ x2 sonrası <u32 len><UTF16 ad> <sıfırlar>
    0a 00 00 00 00 <5 x u32>.
    """
    info: dict[str, dict] = {}
    name_re = re.compile(
        r"^[\w \-\.\(\)\?%/,:&+°ºİıÇçĞğÖöŞşÜü]+$"
    )
    last_object: str | None = None

    i = 0
    n = len(data)
    while True:
        i = data.find(_NOLOCALE, i)
        if i < 0:
            break
        p = i + len(_NOLOCALE)
        if p + 4 > n:
            break
        ln = struct.unpack_from("<I", data, p)[0]
        i += 2  # bir sonraki aramaya devam
        if not (0 < ln < 200) or p + 4 + ln * 2 > n:
            continue
        try:
            name = data[p + 4 : p + 4 + ln * 2].decode("utf-16le")
        except Exception:
            continue
        if name == "_NoLocale_" or not name_re.match(name):
            continue
        q = p + 4 + ln * 2
        tail = data[q : q + 48]
        m = re.match(rb"\x00*\x0a\x00\x00\x00\x00", tail)
        if not m:
            continue
        rest = tail[m.end() : m.end() + 20]
        if len(rest) < 20:
            continue
        dtype, qualif, agg, scope, cube = struct.unpack("<5I", rest)

        if (dtype, qualif, agg) == (0, 0, 0):
            # Açıklama kaydı -> önceki nesneye iliştir
            if last_object and last_object in info and not info[last_object]["description"]:
                info[last_object]["description"] = name.strip()
            continue

        qual = MEASURE if qualif == 0 else DIMENSION
        rec = {
            "qualification": qual,
            "data_type": _DTYPE_MAP.get(dtype, f"kod:{dtype}"),
            "aggregation": _AGG_MAP.get(agg, f"kod:{agg}") if qual == MEASURE else "",
            "description": info.get(name, {}).get("description", ""),
        }
        # Aynı ad birden çok sorguda geçebilir; ilk gerçek kaydı koru.
        if name not in info or info[name].get("qualification") is None:
            info[name] = rec
        last_object = name
    return info


def propagate_qualifications(reports) -> int:
    """Nitelik kaynağı bilinen nesnelerden, bilinmeyenlere kimlik bazında yayar.

    Aynı universe nesnesi (aynı identifier) her raporda aynı niteliktedir.
    WDMGraph/groupingSets'ten nitelik alınamayan belgelerdeki nesneler,
    diğer raporlarda güvenilir kaynakla belirlenmiş nitelikle güncellenir.
    Değişen nesne sayısını döndürür.
    """
    from collections import Counter

    votes: dict[str, Counter] = {}
    for r in reports:
        for q in r.queries:
            for o in q.objects:
                if o.qual_source and o.identifier:
                    votes.setdefault(o.identifier, Counter())[o.qualification] += 1
    best = {i: c.most_common(1)[0][0] for i, c in votes.items()}

    changed = 0
    for r in reports:
        for q in r.queries:
            for o in q.objects:
                if not o.qual_source and o.identifier in best:
                    if o.qualification != best[o.identifier]:
                        changed += 1
                    o.qualification = best[o.identifier]
                    o.qual_source = "vote"
    return changed


# ---------------------------------------------------------------------------
# Genel giriş noktası
# ---------------------------------------------------------------------------
def parse_wid(path: str, report_name: str | None = None) -> Report:
    """Tek bir .wid DOSYASINI Report modeline çözümler."""
    name = report_name or os.path.splitext(os.path.basename(path))[0]
    try:
        with open(path, "rb") as f:
            data = f.read()
    except Exception as exc:  # noqa: BLE001
        return Report(name=name, source_path=path, error=str(exc))
    return parse_wid_bytes(data, report_name=name, source_path=path)


_SAGLAYICI = re.compile(r"(?:^|/)DATAPROVIDERS/DP([^/]+)/DP_Generic$")


def saglayici_akislari(names) -> list[str]:
    """Belgedeki sorgu sağlayıcı akışları (`…/DPn/DP_Generic`), belge sırasıyla.

    Sağlayıcı numarası ONALTILIKTIR: `DP9`dan sonra `DPa` … `DPf`, `DP10`
    gelir. Ölçüldü (depodaki örnek arşiv): `DP0`–`DPf`, `DP12`–`DP17`,
    `DP1a`–`DP1e`. Eskiden dizinler `DP\\d+` ile seçiliyordu; harfli olanlar
    HİÇ okunmuyor, 48 sorgunun 15'i uyarısız kayboluyordu (kod denetimi K4,
    18.12.2026).

    Numarasını çözemediğimiz bir dizin ATILMAZ, sona eklenir: bilmediğimiz
    bir biçim yüzünden sorgu kaybetmektense sırasını bilmemek yeğdir.
    """
    bulunan = []
    for n in names:
        m = _SAGLAYICI.search(n)
        if not m:
            continue
        try:
            sira = (0, int(m.group(1), 16))
        except ValueError:
            sira = (1, 0)
        bulunan.append((sira, n))
    return [n for _, n in sorted(bulunan)]


def parse_wid_bytes(data: bytes, report_name: str,
                    source_path: str = "", folder: str = "") -> Report:
    """Bellekteki .wid BAYTLARINI Report modeline çözümler.

    (LCMBIAR arşivinden çıkarılan WID'ler için diske yazmadan kullanılır.)
    """
    cms_folder = folder  # raporun CMS klasör yolu (universe klasörüyle karışmasın)
    report = Report(name=report_name, source_path=source_path, folder=cms_folder)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            wdm_name = next((n for n in names if n.endswith("Document_WDMGraph")), None)
            obj_info = _parse_wdmgraph(z.read(wdm_name)) if wdm_name else {}

            # Belge içindeki rapor sekmelerinin adları
            docspec_name = next((n for n in names if n.endswith("RE/DOCSPEC")), None)
            if docspec_name:
                report.report_tabs = _parse_report_tabs(z.read(docspec_name))

            # --- Rapor içi katman: değişkenler + nesnelerin FİİLEN kullanımı ---
            # Sorguda çekilen nesne raporda kullanılmıyor olabilir; bunu ancak
            # DOCSPEC'teki (blok) ve değişken formüllerindeki göndermelere
            # bakarak ayırt edebiliriz. Ayrıntı: parser/reportspec.py
            try:
                kodlar: dict[str, str] = {}
                if wdm_name:
                    kodlar.update(reportspec.cube_codes(z.read(wdm_name)))
                for gen in saglayici_akislari(names):
                    kodlar.update(reportspec.provider_codes(z.read(gen)))

                kullanilan: list[str] = []
                cozulemeyen: list[str] = []
                if docspec_name:
                    for kod in sorted(reportspec.used_codes(z.read(docspec_name))):
                        ad = kodlar.get(kod)
                        if ad and ad not in kullanilan:
                            kullanilan.append(ad)
                        elif not ad:
                            cozulemeyen.append(kod)

                dv = next((n for n in names if n.endswith("C3/DocumentVariable")), None)
                if dv:
                    report.variables = reportspec.parse_variables(z.read(dv), kodlar)
                    for v in report.variables:
                        # Değişkenin dayandığı nesne de "kullanılıyor" sayılır
                        for ad in v.refs:
                            if ad not in kullanilan:
                                kullanilan.append(ad)
                        for kod in v.unresolved:
                            if kod not in cozulemeyen:
                                cozulemeyen.append(kod)
                report.used_objects = kullanilan
                report.unresolved_codes = cozulemeyen
            except Exception:  # noqa: BLE001 — rapor içi katman okunamazsa
                pass           # analizin geri kalanı çalışmaya devam etmeli

            for gen in saglayici_akislari(names):
                data = z.read(gen)
                # Gerçek sorgu (data provider) adı DP_Generic başındadır.
                # QuerySpec içindeki ad her zaman jenerik "query" olduğundan
                # onunla ÜZERİNE YAZMIYORUZ; yalnızca DP adı boşsa yedek olarak alırız.
                dp_name = _read_dp_name(data)
                q_name = dp_name or gen.split("/")[-2]
                full_uni, uni_file, uni_folder = _extract_universe(data)
                if not full_uni:
                    # Son çare: DP uzun adındaki universe görünen adı
                    full_uni = _extract_dp_longname_universe(data, dp_name)

                xml = _extract_queryspec_xml(data)
                objects: list[WebiObject] = []
                filters: list[str] = []
                if xml:
                    qs_name, obj_pairs, filters, meas_ids, dim_ids = _parse_queryspec(xml)
                    if not dp_name and qs_name:
                        q_name = qs_name
                    for ident, oname in obj_pairs:
                        meta = obj_info.get(oname, {})
                        # Nitelik önceliği: WDMGraph sözlüğü > QuerySpec groupingSets
                        qual = meta.get("qualification", "")
                        qual_src = "wdm" if qual else ""
                        if not qual:
                            if ident in meas_ids:
                                qual, qual_src = MEASURE, "qs"
                            elif ident in dim_ids:
                                qual, qual_src = DIMENSION, "qs"
                        objects.append(
                            WebiObject(
                                name=oname,
                                qualification=qual or DIMENSION,
                                data_type=meta.get("data_type", ""),
                                aggregation=meta.get("aggregation", ""),
                                identifier=ident,
                                description=meta.get("description", ""),
                                universe=full_uni,
                                query_name=q_name,
                                report_name=report_name,
                                folder=cms_folder,
                                qual_source=qual_src,
                            )
                        )
                report.queries.append(
                    Query(
                        name=q_name,
                        universe=full_uni,
                        universe_file=uni_file,
                        universe_folder=uni_folder,
                        objects=objects,
                        filters=filters,
                    )
                )
    except zipfile.BadZipFile:
        report.error = "Geçerli bir .wid (ZIP) dosyası değil."
    except Exception as exc:  # noqa: BLE001
        report.error = f"Çözümleme hatası: {exc}"

    return report
