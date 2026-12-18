"""Analiz sonucunu (AnalysisResult) JSON'a çevirme ve geri yükleme.

Proje dosyası (.wiproj) içinde analiz sonucunun tamamı saklanır; böylece proje
açıldığında kaynak .wid/.lcmbiar dosyalarına gerek kalmadan tüm tablolar,
ağaçlar ve universe listesi yeniden oluşturulur.
"""

from __future__ import annotations

from .models import (AnalysisResult, Query, Report, UniverseInfo, WebiObject,
                     resolve_aliases)

# UniverseInfo'nun düz (skaler) alanları — ikisi de aynı listeyi kullandığı için
# yeni bir alan eklendiğinde yalnız burası güncellenir.
_UNI_FIELDS = ("name", "cuid", "folder", "data_foundation", "size", "encrypted",
               "description", "owner", "created", "updated", "kind",
               "archive", "entry", "content_error", "content_source")


def result_to_dict(res: AnalysisResult) -> dict:
    return {
        "source": res.source,
        "notes": list(res.notes),
        "connections": list(res.connections),
        "universe_defs": [
            dict({f: getattr(u, f) for f in _UNI_FIELDS},
                 connections=list(u.connections),
                 objects=[dict(o) for o in u.objects],
                 tables={k: list(v) for k, v in (u.tables or {}).items()},
                 table_infos=[dict(x) for x in u.table_infos],
                 joins=[dict(x) for x in u.joins],
                 contexts=[dict(x) for x in u.contexts],
                 settings=dict(u.settings),
                 parameters=[dict(x) for x in u.parameters],
                 lovs=[dict(x) for x in u.lovs],
                 navigation_paths=[dict(x) for x in u.navigation_paths],
                 aggregates=[dict(x) for x in u.aggregates],
                 views=[dict(x) for x in u.views],
                 df_settings=dict(u.df_settings))
            for u in res.universe_defs
        ],
        "reports": [
            {
                "name": r.name,
                "source_path": r.source_path,
                "folder": r.folder,
                "report_tabs": list(r.report_tabs),
                "universe_cuids": list(r.universe_cuids),
                "error": r.error,
                "queries": [
                    {
                        "name": q.name,
                        "universe": q.universe,
                        "universe_file": q.universe_file,
                        "universe_folder": q.universe_folder,
                        "filters": list(q.filters),
                        "objects": [
                            {
                                "name": o.name,
                                "qualification": o.qualification,
                                "data_type": o.data_type,
                                "aggregation": o.aggregation,
                                "identifier": o.identifier,
                                "description": o.description,
                                "universe": o.universe,
                                "query_name": o.query_name,
                                "report_name": o.report_name,
                                "folder": o.folder,
                                "qual_source": o.qual_source,
                            }
                            for o in q.objects
                        ],
                    }
                    for q in r.queries
                ],
            }
            for r in res.reports
        ],
    }


def dict_to_result(data: dict) -> AnalysisResult:
    res = AnalysisResult(source=data.get("source", ""),
                         notes=list(data.get("notes", [])),
                         connections=list(data.get("connections", [])))
    for ud in data.get("universe_defs", []):
        res.universe_defs.append(UniverseInfo(
            connections=list(ud.get("connections", [])),
            objects=[dict(o) for o in ud.get("objects", [])],
            tables={k: list(v) for k, v in (ud.get("tables") or {}).items()},
            table_infos=resolve_aliases(
                [dict(x) for x in ud.get("table_infos", [])]),
            joins=[dict(x) for x in ud.get("joins", [])],
            contexts=[dict(x) for x in ud.get("contexts", [])],
            settings=dict(ud.get("settings") or {}),
            parameters=[dict(x) for x in ud.get("parameters", [])],
            lovs=[dict(x) for x in ud.get("lovs", [])],
            navigation_paths=[dict(x) for x in ud.get("navigation_paths", [])],
            aggregates=[dict(x) for x in ud.get("aggregates", [])],
            views=[dict(x) for x in ud.get("views", [])],
            df_settings=dict(ud.get("df_settings") or {}),
            **{f: ud.get(f, UniverseInfo.__dataclass_fields__[f].default)
               for f in _UNI_FIELDS},
        ))
    for rd in data.get("reports", []):
        rep = Report(
            name=rd.get("name", ""),
            source_path=rd.get("source_path", ""),
            folder=rd.get("folder", ""),
            report_tabs=list(rd.get("report_tabs", [])),
            universe_cuids=list(rd.get("universe_cuids", [])),
            error=rd.get("error"),
        )
        for qd in rd.get("queries", []):
            q = Query(
                name=qd.get("name", ""),
                universe=qd.get("universe", ""),
                universe_file=qd.get("universe_file", ""),
                universe_folder=qd.get("universe_folder", ""),
                filters=list(qd.get("filters", [])),
            )
            for od in qd.get("objects", []):
                q.objects.append(WebiObject(
                    name=od.get("name", ""),
                    qualification=od.get("qualification", "Dimension"),
                    data_type=od.get("data_type", ""),
                    aggregation=od.get("aggregation", ""),
                    identifier=od.get("identifier", ""),
                    description=od.get("description", ""),
                    universe=od.get("universe", ""),
                    query_name=od.get("query_name", ""),
                    report_name=od.get("report_name", ""),
                    folder=od.get("folder", ""),
                    qual_source=od.get("qual_source", ""),
                ))
            rep.queries.append(q)
        res.reports.append(rep)
    return res
