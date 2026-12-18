"""WebI rapor çözümleme paketi.

analyze_path(path) -> AnalysisResult
    Girdi bir .wid dosyası, .wid içeren bir klasör veya bir .biar/.lcmbiar
    arşivi olabilir. Uygun çözümleyiciyi seçip tek bir AnalysisResult döndürür.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Optional

from .models import (
    ATTRIBUTE,
    DIMENSION,
    MEASURE,
    AnalysisResult,
    Query,
    Report,
    WebiObject,
)
from . import wid as wid_parser
from . import biar as biar_parser

__all__ = [
    "analyze_path",
    "AnalysisResult",
    "Report",
    "Query",
    "WebiObject",
    "DIMENSION",
    "MEASURE",
    "ATTRIBUTE",
]


_REPORT_NAME_NOTE = (
    "Not: WebI belge adı (CMS'teki ad) .wid dosyasının içinde saklanmaz; "
    "rapor adı olarak dosya adı kullanılır. Düzgün bir dışa aktarmada dosya adı "
    "zaten belge adına eşittir. Belge içindeki rapor sekmesi adları 'Rapor Ağacı' "
    "sekmesinde her raporun altında listelenir."
)


ProgressFn = Optional[Callable[[int, int], None]]


def _find_wids(folder: str) -> list[str]:
    out: list[str] = []
    for root, _dirs, files in os.walk(folder):
        for f in files:
            if f.lower().endswith(".wid"):
                out.append(os.path.join(root, f))
    return sorted(out)


def _apply_manifest(folder: str, reports: list[Report]) -> bool:
    """CMS'ten indirme sonrası oluşan manifest.json varsa gerçek ad/klasörü uygular.

    Dosya adı diskte sadeleştirilmiş olabileceğinden (ör. '/' -> '_'), CMS'teki
    tam ad ve klasör yolu manifest'ten alınır.
    """
    import json

    mpath = os.path.join(folder, "manifest.json")
    if not os.path.exists(mpath):
        return False
    try:
        with open(mpath, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return False

    by_file: dict[str, dict] = {}
    for rec in data.get("reports", []):
        rel = str(rec.get("file", "")).replace("\\", "/").lower()
        if rel:
            by_file[rel] = rec

    applied = 0
    for r in reports:
        try:
            rel = os.path.relpath(r.source_path, folder).replace("\\", "/").lower()
        except ValueError:
            continue
        rec = by_file.get(rel)
        if not rec:
            continue
        r.name = rec.get("name") or r.name
        r.folder = rec.get("folder") or r.folder
        for q in r.queries:
            for o in q.objects:
                o.report_name = r.name
                o.folder = r.folder
        applied += 1
    return applied > 0


def _find_biars(folder: str) -> list[str]:
    out: list[str] = []
    for root, _dirs, files in os.walk(folder):
        for f in files:
            if f.lower().endswith((".biar", ".lcmbiar")):
                out.append(os.path.join(root, f))
    return sorted(out)


def _parse_many(wids: list[str], progress: ProgressFn = None) -> list[Report]:
    """Birden çok .wid dosyasını paralel (I/O bağımlı) çözümler, sırayı korur."""
    results: list[Report | None] = [None] * len(wids)
    total = len(wids)
    if total == 1:
        r = wid_parser.parse_wid(wids[0])
        if progress:
            progress(1, 1)
        return [r]

    done = 0
    workers = min(8, (os.cpu_count() or 4) * 2)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        fut_to_idx = {ex.submit(wid_parser.parse_wid, wp): i for i, wp in enumerate(wids)}
        for fut in as_completed(fut_to_idx):
            i = fut_to_idx[fut]
            try:
                results[i] = fut.result()
            except Exception as exc:  # noqa: BLE001
                results[i] = Report(name=os.path.basename(wids[i]),
                                    source_path=wids[i], error=str(exc))
            done += 1
            if progress:
                progress(done, total)
    return [r for r in results if r is not None]


def analyze_path(path: str, progress: ProgressFn = None) -> AnalysisResult:
    """Verilen yolu türüne göre çözümler.

    progress(done, total) verilirse çözümleme ilerlemesi bildirilir.
    """
    path = os.path.abspath(path)

    if not os.path.exists(path):
        res = AnalysisResult(source=path)
        res.notes.append(f"Yol bulunamadı: {path}")
        return res

    # Klasör -> içindeki tüm .wid + .biar/.lcmbiar dosyaları (çapraz eşlemeli)
    if os.path.isdir(path):
        result = AnalysisResult(source=path)
        wids = _find_wids(path)
        biars = _find_biars(path)
        if not wids and not biars:
            result.notes.append("Klasörde .wid veya .biar/.lcmbiar dosyası bulunamadı.")
            return result

        total = len(wids) + len(biars)
        done = 0

        if wids:
            def wid_progress(d, _t):
                if progress:
                    progress(done + d, total)
            result.reports.extend(_parse_many(wids, wid_progress))
            done += len(wids)
            result.notes.append(f"{len(wids)} adet .wid dosyası çözümlendi.")
            # CMS'ten indirilmişse manifest.json gerçek ad/klasörü verir
            if _apply_manifest(path, result.reports):
                result.notes.append(
                    "manifest.json bulundu — rapor adları ve CMS klasör yolları "
                    "doğrudan CMS'ten alınan bilgiyle eşlendi."
                )
            else:
                result.notes.append(_REPORT_NAME_NOTE)

        for bp in biars:
            sub = biar_parser.parse_biar(bp)
            result.reports.extend(sub.reports)
            base = os.path.basename(bp)
            for n in sub.notes:
                if "çıkarıldı" in n:
                    result.notes.append(f"{base}: {n}")
            done += 1
            if progress:
                progress(done, total)

        # KLASÖR GENELİ çapraz eşleme: bir arşivde çözülemeyen universe/nitelik,
        # klasördeki DİĞER dosyalardan çözülür (arşiv içi eşlemenin üstüne).
        if biars:
            filled, unresolved = biar_parser._fill_missing_universes(result.reports)
            if unresolved:
                result.notes.append(biar_parser._unresolved_note(unresolved))
        wid_parser.propagate_qualifications(result.reports)
        return result

    ext = os.path.splitext(path)[1].lower()

    # BIAR / LCMBIAR
    if biar_parser.is_biar(path):
        return biar_parser.parse_biar(path)

    # Tek .wid
    if ext == ".wid" or wid_parser.is_wid(path):
        result = AnalysisResult(source=path)
        result.reports.append(wid_parser.parse_wid(path))
        if progress:
            progress(1, 1)
        result.notes.append(_REPORT_NAME_NOTE)
        return result

    # Bilinmeyen — ZIP ise BIAR gibi dene
    result = AnalysisResult(source=path)
    result.notes.append(
        "Desteklenmeyen dosya türü. Lütfen bir .wid dosyası, .wid içeren bir "
        "klasör ya da .biar/.lcmbiar dosyası seçin."
    )
    return result
