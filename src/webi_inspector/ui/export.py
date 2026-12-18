"""Nesne listesini Excel/CSV'ye aktarma."""

from __future__ import annotations

import csv

from ..parser.models import AnalysisResult, WebiObject

HEADERS = [
    ("folder", "Klasör"),
    ("report_name", "Rapor"),
    ("query_name", "Sorgu"),
    ("name", "Nesne"),
    ("qualification", "Tür"),
    ("data_type", "Veri Tipi"),
    ("aggregation", "Agregasyon"),
    ("universe", "Universe"),
    ("description", "Açıklama"),
]


def export_csv(objects: list[WebiObject], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([h[1] for h in HEADERS])
        for o in objects:
            w.writerow([getattr(o, key) for key, _ in HEADERS])


def export_xlsx(objects: list[WebiObject], path: str,
                result: AnalysisResult | None = None) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()

    # --- Sayfa 1: Nesneler
    ws = wb.active
    ws.title = "Nesneler"
    header_fill = PatternFill("solid", fgColor="0B5FA5")
    header_font = Font(bold=True, color="FFFFFF")
    meas_fill = PatternFill("solid", fgColor="FFF4E6")

    ws.append([h[1] for h in HEADERS])
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center")

    for o in objects:
        ws.append([getattr(o, key) for key, _ in HEADERS])
        if o.qualification == "Measure":
            for cell in ws[ws.max_row]:
                cell.fill = meas_fill

    widths = [26, 22, 16, 30, 12, 11, 12, 34, 50]
    for i, wdt in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = wdt
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{ws.max_row}"

    # --- Sayfa 2: Özet
    if result is not None:
        ws2 = wb.create_sheet("Özet")
        ws2.append(["Rapor", "Sorgu", "Universe", "Dimension", "Measure", "Toplam"])
        for cell in ws2[1]:
            cell.fill = header_fill
            cell.font = header_font
        for r in result.reports:
            for q in r.queries:
                ws2.append([r.name, q.name, q.universe,
                            len(q.dimensions), len(q.measures), len(q.objects)])
        for i, wdt in enumerate([22, 16, 34, 12, 10, 8], start=1):
            ws2.column_dimensions[get_column_letter(i)].width = wdt
        ws2.freeze_panes = "A2"

    wb.save(path)

# Excel/HTML rapor üreticileri Tk'siz `reporting` modülüne taşındı (CLI de
# kullanabilsin diye); buradan yeniden dışa veriliyor.
from ..reporting import (  # noqa: E402,F401  (geriye uyum)
    IMPACT_HEADERS,
    export_impact,
    export_lineage_report,
)


__all__ = ["export_csv", "export_xlsx", "export_impact",
           "export_lineage_report", "IMPACT_HEADERS"]
