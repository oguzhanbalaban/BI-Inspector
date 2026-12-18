"""
.biar / .lcmbiar arşiv çözümleyici.

LCMBIAR (SAP BO Promotion Management) yapısı — iç içe ZIP:

  dosya.lcmbiar (dış ZIP)
    ├─ BusinessObjects.xml        (dış indeks: klasörler + LCMJob)
    ├─ <LCMJobCUID>.001..00N      (biri iç BIAR ZIP'idir)
    └─ meta-info.properties
         │
         └─ <LCMJobCUID>.005 (iç BIAR ZIP)
              ├─ BusinessObjects.xml   (iç indeks: klasörler + Webi nesneleri)
              ├─ <WebiCUID>.001        (HAM .wid baytları — bir ZIP!)
              └─ meta-info.properties

Bu çözümleyici (biar-manager, wiiisdom/biar-manager mantığıyla) tüm arşiv
seviyelerinde gezinir, ham .wid baytlarını bulur ve mevcut WID çözümleyicisine
verir. BusinessObjects.xml indeksinden ayrıca GERÇEK rapor adı ve CMS klasör
yolu elde edilir — bunlar .wid dosyasının içinde bulunmaz.

Not: Bazı "güvenli" (şifreli) LCMBIAR varyantlarında iç BIAR yerine yüksek
entropili şifreli bir akış bulunur; böyle bir durumda WID bulunamaz ve
kullanıcıya açıklayıcı bir not döndürülür.
"""

from __future__ import annotations

import io
import math
import os
import re
import zipfile
from collections import Counter

from .models import AnalysisResult, Report, UniverseInfo
from . import unimap
from . import wid as wid_parser

_MAX_DEPTH = 6


def is_biar(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    return ext in (".biar", ".lcmbiar")


def _entropy(sample: bytes) -> float:
    if not sample:
        return 0.0
    counts = Counter(sample)
    total = len(sample)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())


# ---------------------------------------------------------------------------
# BusinessObjects.xml indeksi -> CUID sözlüğü ve klasör yolu çözümü
# ---------------------------------------------------------------------------
def _parse_index(xml_bytes: bytes) -> dict[str, dict]:
    """CUID -> {name, parent_cuid, kind, universe_cuids} sözlüğü döndürür."""
    try:
        xml = xml_bytes.decode("utf-8", "replace")
    except Exception:
        return {}
    index: dict[str, dict] = {}
    for m in re.finditer(
        r'<io:InfoObject xsi:type="([^"]+)">(.*?)</io:InfoObject>', xml, re.S
    ):
        kind, body = m.group(1), m.group(2)
        cuid = re.search(r"<io:CUID>([^<]+)</io:CUID>", body)
        name = re.search(r"<io:Name>([^<]*)</io:Name>", body)
        parent = re.search(r"<io:ParentCUID>([^<]+)</io:ParentCUID>", body)
        desc = re.search(r"<io:Description>([^<]*)</io:Description>", body)
        owner = re.search(r"<io:Owner>([^<]*)</io:Owner>", body)
        created = re.search(r"<io:CreationTime>([^<]*)</io:CreationTime>", body)
        updated = re.search(r"<io:UpdateTime>([^<]*)</io:UpdateTime>", body)
        spec = re.search(r"<io:SpecificKind>([^<]*)</io:SpecificKind>", body)
        # Raporun bağlı olduğu universe CUID'leri (SI_DSL_UNIVERSE ilişkisi)
        uni_cuids: list[str] = []
        rel = re.search(
            r'nameID="SI_DSL_UNIVERSE">(.*?)</io:CustomRelation>', body, re.S
        )
        if rel:
            uni_cuids = re.findall(r"<io:Item>([^<]+)</io:Item>", rel.group(1))
        if cuid:
            index[cuid.group(1)] = {
                "name": name.group(1) if name else "",
                "parent_cuid": parent.group(1) if parent else "",
                "kind": kind,
                "universe_cuids": uni_cuids,
                "description": desc.group(1) if desc else "",
                "owner": owner.group(1) if owner else "",
                "created": created.group(1) if created else "",
                "updated": updated.group(1) if updated else "",
                "specific_kind": spec.group(1) if spec else "",
                "path_folders": _path_folders(body),
            }
    return index


# Klasör nesnesinin kendi taşıdığı ata listesi. Yalnız `fo:Folder` nesnelerinde
# bulunur (3 gerçek arşivde ölçüldü: 39 klasörün 39'unda var, 9 Webi ve 3
# LCMJob nesnesinin hiçbirinde yok).
#
# İki tuzağı var, ikisi de ölçülerek bulundu:
#   1. Sıra TERSTİR — en derin ata başta, kök sonda.
#   2. Son öğe klasör değil, CMS sunucusudur (`ObjectType` 13, ör.
#      "BOSUNUCU.alan.yerel:6400"). Yalnız `ObjectType == 1` klasördür.
# Bu ikisi uygulandığında zincir yürüyüşüyle 39/39 birebir aynı sonucu verir —
# yani bağımsız ikinci kaynaktır, zincir koptuğunda devreye girebilir.
_KOK_ADLARI = ("Root Folder", "Kök Klasör")


def _path_folders(body: str) -> list[str]:
    pm = re.search(r"<[a-z]+:Path>(.*?)</[a-z]+:Path>", body, re.S)
    if not pm:
        return []
    ogeler: list[str] = []
    for pf in re.finditer(r"<io:PathFolder>(.*?)</io:PathFolder>", pm.group(1), re.S):
        tip = re.search(r"<io:ObjectType>([^<]*)</io:ObjectType>", pf.group(1))
        nm = re.search(r"<io:Name>([^<]*)</io:Name>", pf.group(1))
        if tip and tip.group(1) == "1" and nm and nm.group(1) not in _KOK_ADLARI:
            ogeler.append(nm.group(1))
    ogeler.reverse()                       # tuzak 1: ters saklanıyor
    return ogeler


# Üst klasör zinciri indekste yoksa yol "" çıkardı — ve "" ekranda *kökte duran*
# raporla aynı görünüyordu. İkisi çok farklı şey: biri "kökte", öbürü "bilmiyoruz".
BILINMEYEN_KLASOR = "(klasör yolu arşivde yok)"


def _folder_path(index: dict[str, dict], parent_cuid: str) -> str:
    """parent_cuid'den köke doğru yürüyerek CMS klasör yolunu kurar.

    Zincir kopabilir: promotion yalnız raporu taşımışsa üst klasör nesneleri
    arşivde olmaz. O durumda son ulaşılan klasörün kendi `fo:Path` listesi
    yolun geri kalanını tamamlar. Hiçbiri yoksa boş dönmek yerine
    `BILINMEYEN_KLASOR` döner — "kökte" demek, bilmediğimizi söylemekten kötüdür.
    """
    if not parent_cuid:
        return ""                          # gerçekten kökte
    parts: list[str] = []
    seen: set[str] = set()
    cur = parent_cuid
    node: dict = {}
    koke_ulasildi = False
    while cur and cur in index and cur not in seen:
        seen.add(cur)
        node = index[cur]
        nm = node.get("name", "")
        if nm in _KOK_ADLARI:
            # Kök klasöre varıldı: yol tamam. Kökün kendi ParentCUID'i CMS
            # nesnesini gösterir ve hiçbir arşivde bulunmaz — bunu "kopuk
            # zincir" saymak bütün yolları yanlışlıkla eksik işaretlerdi.
            koke_ulasildi = True
            break
        if nm:
            parts.append(nm)
        cur = node.get("parent_cuid", "")

    if not seen:
        # Üst klasörün kendisi bile arşivde yok — tamamlayacak dayanak yok.
        return BILINMEYEN_KLASOR

    parts.reverse()
    if cur and not koke_ulasildi and cur not in seen:
        # Zincir kopmuş (cur dolu ama indekste yok). Son düğümün kendi ata
        # listesi varsa başa ekle; yoksa yol eksik olduğunu söylesin.
        atalar = node.get("path_folders") or []
        if atalar:
            parts = atalar + parts
        else:
            parts.insert(0, "…")
    return "/".join(parts)


# ---------------------------------------------------------------------------
# İç içe ZIP'lerde gezinerek indeksleri ve WID'leri toplama
# ---------------------------------------------------------------------------
def _collect_indexes(z: zipfile.ZipFile, merged: dict[str, dict], depth: int = 0) -> None:
    """Tüm zip seviyelerindeki BusinessObjects.xml indekslerini TEK sözlükte birleştirir.

    Büyük promotion'larda iç BIAR birden çok parçaya (.005, .006, .007...) bölünür;
    indeks yalnızca parçalardan birindedir. WID hangi parçadaysa olsun, adı/klasörü
    ancak birleşik indeksle çözülebilir.
    """
    if depth > _MAX_DEPTH:
        return
    for entry in z.namelist():
        if entry.endswith("/"):
            continue
        if os.path.basename(entry) == "BusinessObjects.xml":
            try:
                for cuid, meta in _parse_index(z.read(entry)).items():
                    old = merged.get(cuid)
                    if old is None:
                        merged[cuid] = meta
                    else:
                        # Boş alanları doldurarak birleştir
                        for k, v in meta.items():
                            if v and not old.get(k):
                                old[k] = v
            except Exception:
                pass
            continue
        try:
            blob = z.read(entry)
        except Exception:
            continue
        if len(blob) < 22 or not zipfile.is_zipfile(io.BytesIO(blob)):
            continue
        if wid_parser.is_wid_bytes(blob):
            continue  # WID içinde indeks olmaz
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as inner:
                _collect_indexes(inner, merged, depth + 1)
        except zipfile.BadZipFile:
            continue


def _collect_wids(z: zipfile.ZipFile, reports: list[Report],
                  index: dict[str, dict], depth: int = 0) -> None:
    if depth > _MAX_DEPTH:
        return
    for entry in z.namelist():
        if entry.endswith("/"):
            continue
        try:
            blob = z.read(entry)
        except Exception:
            continue
        # ZIP mi? (WID ve iç BIAR ZIP'tir; .wid'ler PK'dan önce sıfır dolgu
        # içerebildiğinden imza yerine zipfile ile doğrularız.)
        if len(blob) < 22 or not zipfile.is_zipfile(io.BytesIO(blob)):
            continue

        if wid_parser.is_wid_bytes(blob):
            base = os.path.basename(entry)
            # Dosya adı = <CUID>.<sıra:3 hane>. CUID'in kendisi de nokta içerebilir
            # (ör. "AbnOuwTkmXRCrpA6Pq.a8ww"), bu yüzden yalnızca sondaki .NNN
            # ekini ayırıyoruz — ilk noktadan bölmüyoruz.
            m = re.match(r"(.+)\.\d{3}$", base)
            cuid = m.group(1) if m else os.path.splitext(base)[0]
            meta = index.get(cuid, {})
            name = meta.get("name") or cuid
            folder = _folder_path(index, meta.get("parent_cuid", "")) if meta else ""
            rep = wid_parser.parse_wid_bytes(blob, report_name=name,
                                             source_path=entry, folder=folder)
            rep.universe_cuids = meta.get("universe_cuids", [])
            reports.append(rep)
        else:
            # WID değil ama ZIP -> iç BIAR olabilir, içine in
            try:
                with zipfile.ZipFile(io.BytesIO(blob)) as inner:
                    _collect_wids(inner, reports, index, depth + 1)
            except zipfile.BadZipFile:
                continue


def _fill_missing_universes(reports: list[Report]) -> tuple[int, list[str]]:
    """Universe adı çözülemeyen sorguları çapraz eşlemeyle doldurur.

    Bazı belgelerde universe referansı yalnızca şifreli DP_DSL akışında bulunur
    ve DP_Generic'ten okunamaz. Sırasıyla şu kaynaklar kullanılır:

    1) Nesne kimliği oylaması: QuerySpec'teki nesne kimlikleri (identifier)
       universe'e özgüdür. Universe'ü BİLİNEN sorgulardan kimlik -> universe
       haritası kurulur; boş sorgular SORGU BAZINDA doldurulur.
    2) SI_DSL_UNIVERSE ilişkisi: indeks, raporun universe CUID'lerini verir.
       Tek universe'lü raporlarda CUID -> ad eşlemesiyle doldurulur.
    3) Kalıcı eşleme dosyası (universe_map.json): önceki analizlerde öğrenilen
       ya da kullanıcının elle eklediği CUID -> ad kayıtları.

    (doldurulan sorgu sayısı, çözülemeyen CUID listesi) döndürür.
    """
    from collections import Counter

    def authoritative(u: str) -> bool:
        """Tam universe kaydı mı? (.unx/.unv yolu — görünen addan daha zengin)"""
        return bool(u) and not u.startswith("(") and (
            ".un" in u.lower() or u.startswith("[Universes]"))

    def known(u: str) -> bool:
        return bool(u) and not u.startswith("(")

    # 1) kimlik -> universe oyları (yalnız TAM adlı sorgulardan — görünen adlar
    #    böylece tam yola YÜKSELTİLEBİLİR, asla tersine bozulmaz)
    ident_votes: dict[str, Counter] = {}
    # 2) CUID -> universe adı oyları (tek-universe'lü raporlardan;
    #    tam adlar görünen adlara tercih edilir)
    auth_cuid: dict[str, Counter] = {}
    disp_cuid: dict[str, Counter] = {}
    for r in reports:
        names = {q.universe for q in r.queries if known(q.universe)}
        if len(r.universe_cuids) == 1 and len(names) == 1:
            nm = next(iter(names))
            target = auth_cuid if authoritative(nm) else disp_cuid
            target.setdefault(r.universe_cuids[0], Counter())[nm] += 1
        for q in r.queries:
            if not authoritative(q.universe):
                continue
            for o in q.objects:
                if o.identifier:
                    ident_votes.setdefault(o.identifier, Counter())[q.universe] += 1
    ident_uni = {i: c.most_common(1)[0][0] for i, c in ident_votes.items()}
    # Öncelik: tam adlar > görünen adlar > kalıcı eşleme dosyası
    learned = unimap.load_map()
    cuid_name = {**learned,
                 **{c: v.most_common(1)[0][0] for c, v in disp_cuid.items()},
                 **{c: v.most_common(1)[0][0] for c, v in auth_cuid.items()}}
    # Bu analizde öğrenilenleri kalıcı dosyaya yaz
    unimap.save_learned({c: cuid_name[c]
                         for c in set(auth_cuid) | set(disp_cuid)})

    filled = 0
    unresolved: set[str] = set()
    for r in reports:
        for q in r.queries:
            if authoritative(q.universe):
                continue  # tam kayıt — dokunma
            # Nesne kimliği oylaması (tam ada yükseltme / doldurma)
            votes = Counter()
            for o in q.objects:
                u = ident_uni.get(o.identifier)
                if u:
                    votes[u] += 1
            if votes:
                label = votes.most_common(1)[0][0]
            elif known(q.universe):
                continue  # görünen ad var, daha iyisi yok — koru
            elif len(r.universe_cuids) == 1:
                cuid = r.universe_cuids[0]
                label = cuid_name.get(cuid)
                if not label:
                    unresolved.add(cuid)
                    label = f"(çözülemedi — CUID: {cuid})"
            else:
                for c in r.universe_cuids:
                    if c not in cuid_name:
                        unresolved.add(c)
                label = "(belirlenemedi — çok universe'lü rapor)"
            if label and label != q.universe:
                q.universe = label
                for o in q.objects:
                    o.universe = label
                filled += 1
    return filled, sorted(unresolved)


def _collect_universes(z: zipfile.ZipFile, index: dict[str, dict],
                       depth: int = 0, trail: str = "") -> list[UniverseInfo]:
    """Arşivdeki universe (.unx) nesnelerinin şifresiz üst verisini toplar.

    Bağımlılıklı export'larda (exportDependencies=true) universe'ler de arşive
    girer. İçerikleri şifreli olduğu için tablo/kolon okunamaz; ama ad, CMS
    klasörü, CUID, kullandığı veri bağlantısı ve data foundation dosya adı
    okunabilir. CUID→ad eşlemesi, raporların universe adını KESİN çözer.
    """
    out: list[UniverseInfo] = []
    if depth > _MAX_DEPTH:
        return out
    for entry in z.namelist():
        if entry.endswith("/"):
            continue
        try:
            blob = z.read(entry)
        except Exception:
            continue
        if len(blob) < 22 or not zipfile.is_zipfile(io.BytesIO(blob)):
            continue
        if wid_parser.is_wid_bytes(blob):
            continue

        base = os.path.basename(entry)
        m = re.match(r"(.+)\.\d{3}$", base)
        cuid = m.group(1) if m else ""
        meta = index.get(cuid) or {}
        is_universe = "Universe" in (meta.get("kind") or "")

        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as inner:
                names = inner.namelist()
                # .unx imzası: içinde .dfx/.blx bulunur
                if any(n.endswith((".dfx", ".blx")) for n in names):
                    dfx = next((n for n in names if n.endswith(".dfx")), "")
                    cns = [os.path.splitext(os.path.basename(n))[0]
                           for n in names if n.endswith(".cns")]
                    out.append(UniverseInfo(
                        name=meta.get("name") or os.path.splitext(base)[0],
                        cuid=cuid,
                        entry=(trail + "!" if trail else "") + entry,
                        folder=_folder_path(index, meta.get("parent_cuid", "")),
                        connections=cns,
                        data_foundation=os.path.basename(dfx),
                        size=len(blob),
                        encrypted=True,
                        description=meta.get("description", ""),
                        owner=meta.get("owner", ""),
                        created=meta.get("created", ""),
                        updated=meta.get("updated", ""),
                        kind=meta.get("specific_kind", ""),
                    ))
                elif not is_universe:
                    # iç BIAR olabilir -> içine in
                    out.extend(_collect_universes(
                        inner, index, depth + 1,
                        (trail + "!" if trail else "") + entry))
        except zipfile.BadZipFile:
            continue
    return out


def _unresolved_note(unresolved: list[str]) -> str:
    lines = "\n".join(f"    {c}" for c in unresolved)
    return (
        "Aşağıdaki universe CUID'leri hiçbir kaynakta adla eşleşmedi "
        "(universe adı yalnızca şifreli DP_DSL akışında saklanıyor ve bu "
        "universe'ü adıyla kullanan başka rapor arşivde yok):\n"
        f"{lines}\n\n"
        "KALICI ÇÖZÜM: CMC/BI Launchpad'de bu CUID'i aratıp universe adını "
        "bulun ve şu dosyaya bir kez ekleyin — sonraki tüm analizlerde "
        "otomatik çözülür:\n"
        f"    {unimap.map_path()}\n"
        'Örnek satır:  "<CUID>": "[Universes]/<Klasör>/<UniverseAdı>.unx"\n\n'
        "İPUCU: Tek dosya yerine iki arşivin de bulunduğu KLASÖRÜ analiz "
        "ederseniz, dosyalar arası çapraz eşleme daha fazla raporu çözer."
    )


def parse_biar(path: str) -> AnalysisResult:
    """Bir .biar/.lcmbiar dosyasını çözümler; içindeki tüm WID'leri çıkarır."""
    result = AnalysisResult(source=path)
    if not zipfile.is_zipfile(path):
        result.notes.append("Dosya geçerli bir BIAR/ZIP arşivi değil.")
        return result

    with zipfile.ZipFile(path) as z:
        # 1. faz: tüm parçalardaki indeksleri birleştir (çok parçalı iç BIAR desteği)
        merged_index: dict[str, dict] = {}
        _collect_indexes(z, merged_index)
        # 2. faz: WID'leri birleşik indeksle çıkar
        _collect_wids(z, result.reports, merged_index)
        # 3. faz: arşivdeki universe'ler + veri bağlantıları (varsa)
        result.universe_defs = _collect_universes(z, merged_index)
        for u in result.universe_defs:
            u.archive = path
        result.connections = sorted({
            m.get("name", "") for m in merged_index.values()
            if "DataConnection" in (m.get("kind") or "") and m.get("name")})

        # Universe bulunduysa CUID→ad eşlemesi KESİNDİR: rapor olsun ya da
        # olmasın kalıcı eşleme dosyasına yaz, tahmine gerek bırakma.
        if result.universe_defs:
            unimap.save_learned({u.cuid: u.name
                                 for u in result.universe_defs if u.cuid})
            result.notes.append(
                f"Arşivde {len(result.universe_defs)} universe bulundu "
                "('Universe' sayfasında listelenir); CUID→ad eşlemeleri kalıcı "
                "eşleme dosyasına yazıldı (sonraki analizlerde tahmine gerek "
                "kalmaz).\n"
                "NOT: Universe İÇERİĞİ (tablo/kolon ve nesne→SQL eşlemesi) SAP "
                "tarafından CMS anahtarıyla şifrelendiği için çevrimdışı "
                "okunamaz; bunun için CMS'e bağlanmak gerekir.")

        if result.reports:
            result.reports.sort(key=lambda r: (r.folder, r.name))
            result.notes.append(
                f"Arşivden {len(result.reports)} WebI raporu çıkarıldı."
            )
            filled, unresolved = _fill_missing_universes(result.reports)
            if filled:
                result.notes.append(
                    f"{filled} sorgunun universe adı belge içinde saklanmadığından, "
                    "çapraz eşleme (nesne kimliği oylaması + SI_DSL_UNIVERSE indeks "
                    "ilişkisi + kalıcı eşleme dosyası) kullanılarak belirlendi."
                )
            if unresolved:
                result.notes.append(_unresolved_note(unresolved))
            qfixed = wid_parser.propagate_qualifications(result.reports)
            if qfixed:
                result.notes.append(
                    f"{qfixed} nesnenin Dimension/Measure niteliği, aynı nesneyi "
                    "kullanan diğer raporlardan (kimlik eşleşmesiyle) belirlendi."
                )
            return result

        # WID bulunamadı — şifreli (güvenli) LCMBIAR olabilir mi?
        payloads = [n for n in z.namelist() if re.search(r"\.\d{3}$", n)]
        high_entropy = False
        if payloads:
            biggest = max(payloads, key=lambda n: z.getinfo(n).file_size)
            try:
                sample = z.read(biggest)[:200_000]
                high_entropy = _entropy(sample) > 7.5 and b"PK\x03\x04" not in sample
            except Exception:
                pass
        if high_entropy:
            result.notes.append(
                "⚠ Bu LCMBIAR/BIAR arşivinde okunabilir WebI raporu bulunamadı ve "
                "veri akışı YÜKSEK ENTROPİLİ (şifreli 'güvenli' promotion çıktısı "
                "olabilir). Bu durumda içerik SAP BOE anahtarı olmadan çözülemez.\n\n"
                "ÖNERİ: Promotion job'ını şifresiz (güvenli olmayan) dışa aktarın ya "
                "da raporları doğrudan .wid olarak alın."
            )
        elif result.universe_defs:
            # Yalnızca universe içeren arşiv — bu bir HATA DEĞİL, geçerli bir
            # durumdur (universe-only promotion). "Boş" gibi gösterme.
            result.notes.append(
                "Bu arşiv yalnızca universe içeriyor, WebI raporu yok. "
                "Universe bilgileri 'Universe' sayfasında listelenmiştir."
            )
        else:
            result.notes.append(
                "Arşiv içinde WebI raporu (.wid) veya universe (.unx) bulunamadı."
            )
    return result


def extract_universe(archive: str, entry: str, out_dir: str,
                     filename: str = "") -> str:
    """Arşivdeki bir `.unx`'i diske çıkarır ve dosya yolunu döndürür.

    `entry`, `UniverseInfo.entry` alanındaki iç içe ZIP yoludur; parçalar
    `!` ile ayrılır (ör. ``job.005!ABC.001``). Semantic Layer SDK dosya
    yolu istediği için içerik belleğe değil diske yazılır.
    """
    parts = [p for p in entry.split("!") if p]
    if not parts:
        raise ValueError("boş arşiv yolu")
    with zipfile.ZipFile(archive) as z:
        blob = z.read(parts[0])
    for part in parts[1:]:
        with zipfile.ZipFile(io.BytesIO(blob)) as inner:
            blob = inner.read(part)
    os.makedirs(out_dir, exist_ok=True)
    if filename:
        stem = os.path.splitext(filename)[0]
    else:
        name = os.path.basename(parts[-1])
        m = re.match(r"(.+)\.\d{3}$", name)
        stem = m.group(1) if m else os.path.splitext(name)[0]
    path = os.path.join(out_dir, _safe_filename(stem) + ".unx")
    with open(path, "wb") as f:
        f.write(blob)
    return path


def _safe_filename(name: str) -> str:
    """Dosya adı olarak kullanılamayacak karakterleri temizler."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned[:80] or "universe"
