"""Anlık görüntü deposu — analizleri ortak, tarihli ve sorgulanabilir tutar.

Bugüne kadar bir analizin sonucu tek kişinin diskindeki bir `.wiproj`
dosyasında yaşıyordu. Ekipteki ikinci kişi analizi baştan çalıştırmak
zorundaydı; "geçen ay neydi" sorusunun cevabı yoktu; fark almak için birinin
iki dosyayı elle saklamış olması gerekiyordu.

Bu modül her analizi **tarihli bir anlık görüntü** olarak ortak bir SQLite
dosyasına yazar. Açtığı kapılar:

* **Geçmiş ve trend** — aynı ortam haftalarca kaydedilir, değişim izlenir
* **Fark** — dosya yolu yerine anlık görüntü numarasıyla (`fark --depo … 3 7`)
* **SQL ile sorgulama** — graf artık sorgulanabilir; `v_lineage` görünümü
  zincirin tamamını tek satırda verir
* **Ekipçe okuma** — dosya ağ paylaşımında durur, herkes okur
* **Power BI / DBeaver** doğrudan bağlanır: lineage'ın kendisi raporlanabilir

**Tasarım:** her anlık görüntü hem **tam JSON gövdesiyle** (birebir geri
yükleme, fark için) hem de **normalize tablolarla** (SQL sorgusu için)
saklanır. İkisi aynı yazma işleminde üretilir; JSON kaynak, tablolar türev.
Böylece sorgu kolaylığı için veri kaybı yaşanmaz.

Tk'ye ve üçüncü parti pakete bağımlı değildir (yalnız stdlib `sqlite3`), bu
yüzden CLI'dan ve zamanlanmış işlerden kullanılabilir.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from . import __version__
from .parser.models import AnalysisResult
from .parser.serialize import dict_to_result, result_to_dict

#: Şema sürümü — ileride göç gerekirse buradan anlaşılır
#: 2: PowerDesigner model anlık görüntüsü (model_snapshot / model_table /
#:    model_column / model_reference) eklendi. Bütün eklemeler `CREATE TABLE
#:    IF NOT EXISTS` olduğundan sürüm 1 deposu açıldığında kendiliğinden
#:    tamamlanır — eski dosyayı okumak için göç gerekmez.
SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Bir analiz çalıştırması
CREATE TABLE IF NOT EXISTS snapshot (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    taken_at      TEXT    NOT NULL,          -- ISO8601, UTC
    label         TEXT    NOT NULL DEFAULT '',
    source        TEXT    NOT NULL DEFAULT '',
    tool_version  TEXT    NOT NULL DEFAULT '',
    n_reports     INTEGER NOT NULL DEFAULT 0,
    n_objects     INTEGER NOT NULL DEFAULT 0,
    n_universes   INTEGER NOT NULL DEFAULT 0,
    n_with_content INTEGER NOT NULL DEFAULT 0,
    match_exact   INTEGER NOT NULL DEFAULT 0,
    match_probable INTEGER NOT NULL DEFAULT 0,
    match_none    INTEGER NOT NULL DEFAULT 0,
    payload       TEXT    NOT NULL           -- tam sonuç (JSON) — birebir geri yükleme
);

CREATE TABLE IF NOT EXISTS report (
    snapshot_id INTEGER NOT NULL,
    name        TEXT,
    folder      TEXT,
    n_objects   INTEGER,
    n_used      INTEGER,
    PRIMARY KEY (snapshot_id, name, folder)
);

-- Zincirin tamamı: rapor → sorgu → nesne → universe nesnesi
CREATE TABLE IF NOT EXISTS lineage (
    snapshot_id   INTEGER NOT NULL,
    report        TEXT,
    folder        TEXT,
    query         TEXT,
    object        TEXT,
    qualification TEXT,
    universe      TEXT,
    uni_folder    TEXT,
    uni_object    TEXT,
    select_sql    TEXT,
    confidence    TEXT,
    reason        TEXT,
    used_in_report INTEGER,                  -- 1 / 0 / NULL (bilinmiyor)
    variables     TEXT
);

-- universe nesnesi → tablo.kolon (kolon düzeyi etki için)
CREATE TABLE IF NOT EXISTS column_ref (
    snapshot_id INTEGER NOT NULL,
    universe    TEXT,
    uni_folder  TEXT,
    uni_object  TEXT,
    table_name  TEXT,
    column_name TEXT
);

CREATE TABLE IF NOT EXISTS finding (
    snapshot_id INTEGER NOT NULL,
    code        TEXT,
    severity    TEXT,
    universe    TEXT,
    target      TEXT,
    message     TEXT,
    hint        TEXT
);

-- PowerDesigner model anlık görüntüsü. Analiz anlık görüntüsünden AYRI
-- tutulur: model veri tabanı ekibinin takvimiyle, analiz BI ekibininkiyle
-- değişir; ikisini tek satıra bağlamak "bu modeli hangi analizle
-- karşılaştırdık" sorusunu değil, yanlış bir eşzamanlılık varsayımını üretir.
CREATE TABLE IF NOT EXISTS model_snapshot (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    taken_at     TEXT    NOT NULL,
    label        TEXT    NOT NULL DEFAULT '',
    source       TEXT    NOT NULL DEFAULT '',   -- okunan klasör/dosya
    tool_version TEXT    NOT NULL DEFAULT '',
    n_tables     INTEGER NOT NULL DEFAULT 0,
    n_columns    INTEGER NOT NULL DEFAULT 0,
    n_references INTEGER NOT NULL DEFAULT 0,
    n_files      INTEGER NOT NULL DEFAULT 0,
    payload      TEXT    NOT NULL               -- tam model (JSON)
);

CREATE TABLE IF NOT EXISTS model_table (
    model_id INTEGER NOT NULL,
    name     TEXT,
    label    TEXT,
    comment  TEXT,
    owner    TEXT,
    model    TEXT,
    n_columns INTEGER
);

CREATE TABLE IF NOT EXISTS model_column (
    model_id    INTEGER NOT NULL,
    table_name  TEXT,
    name        TEXT,
    label       TEXT,
    data_type   TEXT,
    length      TEXT,
    mandatory   INTEGER,
    primary_key INTEGER,
    comment     TEXT
);

CREATE TABLE IF NOT EXISTS model_reference (
    model_id     INTEGER NOT NULL,
    name         TEXT,
    parent_table TEXT,
    child_table  TEXT,
    cardinality  TEXT,
    joins        TEXT,
    model        TEXT
);

CREATE INDEX IF NOT EXISTS ix_mtable_snap  ON model_table (model_id, name);
CREATE INDEX IF NOT EXISTS ix_mcolumn_snap ON model_column (model_id, table_name, name);
CREATE INDEX IF NOT EXISTS ix_mref_snap    ON model_reference (model_id);

CREATE INDEX IF NOT EXISTS ix_lineage_snap  ON lineage (snapshot_id);
CREATE INDEX IF NOT EXISTS ix_lineage_obj   ON lineage (snapshot_id, universe, uni_object);
CREATE INDEX IF NOT EXISTS ix_colref_snap   ON column_ref (snapshot_id);
CREATE INDEX IF NOT EXISTS ix_colref_col    ON column_ref (snapshot_id, table_name, column_name);
CREATE INDEX IF NOT EXISTS ix_finding_snap  ON finding (snapshot_id, severity);

-- Zincirin tamamı tek satırda: kolondan rapora.
-- Power BI / DBeaver bu görünüme doğrudan bağlanabilir.
CREATE VIEW IF NOT EXISTS v_lineage AS
SELECT l.snapshot_id,
       c.table_name, c.column_name,
       l.universe, l.uni_folder, l.uni_object,
       l.query, l.report, l.folder AS cms_folder,
       l.qualification, l.confidence, l.used_in_report
FROM   lineage l
JOIN   column_ref c
  ON   c.snapshot_id = l.snapshot_id
 AND   c.universe    = l.universe
 AND   c.uni_folder  = l.uni_folder
 AND   c.uni_object  = l.uni_object;

-- Modelden rapora, tek satırda. LEFT JOIN bilerek: eşleşmeyen model kolonu
-- da satır üretir (report NULL) — "hangi kolona BI hiç dokunmuyor" sorusu
-- ancak böyle sorulabilir. Karşılaştırılacak analiz seçimi çağırana aittir
-- (`WHERE snapshot_id = …`), çünkü model ile analiz ayrı takvimlerde değişir.
CREATE VIEW IF NOT EXISTS v_model_lineage AS
SELECT mc.model_id,
       mc.table_name, mc.name AS column_name, mc.data_type, mc.comment,
       mc.mandatory, mc.primary_key,
       v.snapshot_id, v.universe, v.uni_folder, v.uni_object,
       v.query, v.report, v.cms_folder, v.confidence
FROM   model_column mc
LEFT JOIN v_lineage v
  ON   lower(v.table_name)  = lower(mc.table_name)
 AND   lower(v.column_name) = lower(mc.name);
"""


def open_store(path: str) -> sqlite3.Connection:
    """Depoyu açar (yoksa oluşturur) ve şemayı kurar."""
    klasor = os.path.dirname(os.path.abspath(path))
    if klasor and not os.path.isdir(klasor):
        os.makedirs(klasor, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)",
                 (str(SCHEMA_VERSION),))
    conn.commit()
    return conn


def save_snapshot(conn: sqlite3.Connection, result: AnalysisResult,
                  index=None, lint_report=None, label: str = "") -> int:
    """Analizi tarihli bir anlık görüntü olarak yazar; numarasını döndürür.

    `index` verilmezse burada kurulur (lineage tabloları onsuz doldurulamaz).
    """
    if index is None:
        from .parser import lineage as L
        index = L.build_index(result)

    s = index.stats
    icerikli = sum(1 for u in (result.universe_defs or ()) if u.objects)
    cur = conn.execute(
        "INSERT INTO snapshot (taken_at, label, source, tool_version, n_reports,"
        " n_objects, n_universes, n_with_content, match_exact, match_probable,"
        " match_none, payload) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"), label,
         result.source or "", __version__, len(result.reports or ()),
         len(result.all_objects), len(result.universe_defs or ()), icerikli,
         s["kesin"], s["olası"], s["yok"],
         json.dumps(result_to_dict(result), ensure_ascii=False)))
    sid = int(cur.lastrowid)

    conn.executemany(
        "INSERT OR REPLACE INTO report (snapshot_id, name, folder, n_objects, n_used)"
        " VALUES (?,?,?,?,?)",
        [(sid, r.name, r.folder or "", len(r.all_objects), len(r.used_objects or ()))
         for r in (result.reports or ())])

    conn.executemany(
        "INSERT INTO lineage (snapshot_id, report, folder, query, object,"
        " qualification, universe, uni_folder, uni_object, select_sql, confidence,"
        " reason, used_in_report, variables) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(sid, m.report.name, m.report.folder or "", m.query.name, m.obj.name,
          m.obj.qualification,
          m.universe.name if m.universe else "",
          (m.uni_object or {}).get("folder", ""),
          (m.uni_object or {}).get("name", ""),
          ((m.uni_object or {}).get("select", "") or "")[:2000],
          m.confidence, m.reason,
          None if m.used_in_report is None else int(m.used_in_report),
          ", ".join(m.used_by_variables))
         for m in index.matches])

    # ÖNEMLİ: `object_sql` anahtarları KIVRILMIŞ (karşılaştırma için). Tabloya
    # kıvrılmış hâli yazarsak `v_lineage` görünümündeki join tutmaz — `lineage`
    # tablosunda nesnenin ÖZGÜN yazımı duruyor. Bu yüzden kıvrılmış anahtarı
    # özgün yazıma geri çeviriyoruz.
    from .parser.textnorm import fold as _fold
    ozgun: dict[tuple[str, str, str], tuple[str, str]] = {}
    for uk, uni in index.universes.items():
        for o in uni.objects or ():
            klasor, ad = o.get("folder", "") or "", o.get("name", "") or ""
            ozgun[(uk, _fold(klasor), _fold(ad))] = (klasor, ad)

    satirlar = []
    for anahtar, an in index.object_sql.items():
        uni = index.universes.get(anahtar[0])
        if uni is None:
            continue
        klasor, ad = ozgun.get(anahtar, (anahtar[1], anahtar[2]))
        for r in an.refs:
            satirlar.append((sid, uni.name, klasor, ad, r.table, r.column))
    conn.executemany(
        "INSERT INTO column_ref (snapshot_id, universe, uni_folder, uni_object,"
        " table_name, column_name) VALUES (?,?,?,?,?,?)", satirlar)

    if lint_report is not None:
        conn.executemany(
            "INSERT INTO finding (snapshot_id, code, severity, universe, target,"
            " message, hint) VALUES (?,?,?,?,?,?,?)",
            [(sid, f.code, f.severity, f.universe, f.target, f.message, f.hint)
             for f in lint_report.findings])

    conn.commit()
    return sid


def list_snapshots(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    """En yeniden eskiye anlık görüntüler (gövde hariç)."""
    cur = conn.execute(
        "SELECT id, taken_at, label, source, n_reports, n_objects, n_universes,"
        " n_with_content, match_exact, match_probable, match_none"
        " FROM snapshot ORDER BY id DESC LIMIT ?", (limit,))
    return [dict(r) for r in cur.fetchall()]


def load_snapshot(conn: sqlite3.Connection, snapshot_id: int) -> AnalysisResult:
    """Anlık görüntüyü **birebir** geri yükler (JSON gövdesinden)."""
    row = conn.execute("SELECT payload FROM snapshot WHERE id = ?",
                       (snapshot_id,)).fetchone()
    if row is None:
        raise KeyError("anlık görüntü bulunamadı: %s" % snapshot_id)
    return dict_to_result(json.loads(row["payload"]))


def resolve_snapshot(conn: sqlite3.Connection, ref: str) -> int:
    """`3`, `son`, `sondan-1` ya da etiket → anlık görüntü numarası."""
    ref = (ref or "").strip()
    if ref.isdigit():
        return int(ref)
    if ref in ("son", "last"):
        row = conn.execute("SELECT id FROM snapshot ORDER BY id DESC LIMIT 1").fetchone()
    elif ref.startswith(("sondan-", "last-")) and ref.split("-", 1)[1].isdigit():
        n = int(ref.split("-", 1)[1])
        row = conn.execute(
            "SELECT id FROM snapshot ORDER BY id DESC LIMIT 1 OFFSET ?", (n,)).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM snapshot WHERE label = ? ORDER BY id DESC LIMIT 1",
            (ref,)).fetchone()
    if row is None:
        raise KeyError("anlık görüntü çözülemedi: %s" % ref)
    return int(row["id"])


def impact_of_column(conn: sqlite3.Connection, snapshot_id: int,
                     table: str, column: str) -> list[dict]:
    """Kolondan raporlara — SQL ile, indeks kurmadan."""
    cur = conn.execute(
        "SELECT DISTINCT universe, uni_folder, uni_object, query, report, cms_folder,"
        " confidence, used_in_report FROM v_lineage"
        " WHERE snapshot_id = ? AND lower(table_name) = lower(?)"
        "   AND lower(column_name) = lower(?)"
        " ORDER BY report, query", (snapshot_id, table, column))
    return [dict(r) for r in cur.fetchall()]


def trend(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """Anlık görüntüler arası değişim — "geçen aya göre ne oldu"."""
    kayitlar = list(reversed(list_snapshots(conn, limit)))
    out: list[dict] = []
    onceki: Optional[dict] = None
    for k in kayitlar:
        satir = dict(k)
        if onceki is not None:
            for alan in ("n_reports", "n_objects", "n_universes",
                         "match_exact", "match_none"):
                satir["d_" + alan] = k[alan] - onceki[alan]
        out.append(satir)
        onceki = k
    return out


# ---------------------------------------------------------------------------
# PowerDesigner model anlık görüntüleri
# ---------------------------------------------------------------------------
def _model_to_dict(model) -> dict:
    return {
        "tables": [
            {"name": t.name, "label": t.label, "comment": t.comment,
             "owner": t.owner, "model": t.model,
             "primary_key": list(t.primary_key or ()),
             "columns": [{"name": c.name, "label": c.label,
                          "data_type": c.data_type, "length": c.length,
                          "mandatory": c.mandatory, "primary_key": c.primary_key,
                          "comment": c.comment}
                         for c in (t.columns or ())]}
            for t in (model.tables or ())],
        "references": [
            {"name": r.name, "parent_table": r.parent_table,
             "child_table": r.child_table, "cardinality": r.cardinality,
             "joins": [list(j) for j in (r.joins or ())], "model": r.model}
            for r in (model.references or ())],
        "sources": [list(s) for s in (model.sources or ())],
        "errors": [list(e) for e in (model.errors or ())],
    }


def _dict_to_model(d: dict):
    from .parser.pdm import DataModel, ModelColumn, ModelReference, ModelTable
    m = DataModel()
    for t in d.get("tables") or ():
        mt = ModelTable(name=t.get("name", ""), label=t.get("label", ""),
                        comment=t.get("comment", ""), owner=t.get("owner", ""),
                        model=t.get("model", ""),
                        primary_key=list(t.get("primary_key") or ()))
        for c in t.get("columns") or ():
            mt.columns.append(ModelColumn(
                name=c.get("name", ""), label=c.get("label", ""),
                data_type=c.get("data_type", ""), length=c.get("length", ""),
                mandatory=bool(c.get("mandatory")),
                primary_key=bool(c.get("primary_key")),
                comment=c.get("comment", "")))
        m.tables.append(mt)
    for r in d.get("references") or ():
        m.references.append(ModelReference(
            name=r.get("name", ""), parent_table=r.get("parent_table", ""),
            child_table=r.get("child_table", ""),
            cardinality=r.get("cardinality", ""),
            joins=[tuple(j) for j in (r.get("joins") or ())],
            model=r.get("model", "")))
    m.sources = [tuple(s) for s in (d.get("sources") or ())]
    m.errors = [tuple(e) for e in (d.get("errors") or ())]
    return m


def save_model_snapshot(conn: sqlite3.Connection, model, source: str = "",
                        label: str = "") -> int:
    """Modeli tarihli bir anlık görüntü olarak yazar; numarasını döndürür."""
    n_kolon = sum(len(t.columns or ()) for t in (model.tables or ()))
    cur = conn.execute(
        "INSERT INTO model_snapshot (taken_at, label, source, tool_version,"
        " n_tables, n_columns, n_references, n_files, payload)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"), label,
         source, __version__, len(model.tables or ()), n_kolon,
         len(model.references or ()), len(model.sources or ()),
         json.dumps(_model_to_dict(model), ensure_ascii=False)))
    mid = int(cur.lastrowid)

    conn.executemany(
        "INSERT INTO model_table (model_id, name, label, comment, owner, model,"
        " n_columns) VALUES (?,?,?,?,?,?,?)",
        [(mid, t.name, t.label, t.comment, t.owner, t.model, len(t.columns or ()))
         for t in (model.tables or ())])
    conn.executemany(
        "INSERT INTO model_column (model_id, table_name, name, label, data_type,"
        " length, mandatory, primary_key, comment) VALUES (?,?,?,?,?,?,?,?,?)",
        [(mid, t.name, c.name, c.label, c.data_type, c.length,
          int(c.mandatory), int(c.primary_key), c.comment)
         for t in (model.tables or ()) for c in (t.columns or ())])
    conn.executemany(
        "INSERT INTO model_reference (model_id, name, parent_table, child_table,"
        " cardinality, joins, model) VALUES (?,?,?,?,?,?,?)",
        [(mid, r.name, r.parent_table, r.child_table, r.cardinality,
          ", ".join("%s→%s" % (a, b) for a, b in (r.joins or ())), r.model)
         for r in (model.references or ())])
    conn.commit()
    return mid


def list_model_snapshots(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    cur = conn.execute(
        "SELECT id, taken_at, label, source, n_tables, n_columns, n_references,"
        " n_files FROM model_snapshot ORDER BY id DESC LIMIT ?", (limit,))
    return [dict(r) for r in cur.fetchall()]


def load_model_snapshot(conn: sqlite3.Connection, model_id: int):
    row = conn.execute("SELECT payload FROM model_snapshot WHERE id = ?",
                       (model_id,)).fetchone()
    if row is None:
        raise KeyError("model anlık görüntüsü bulunamadı: %s" % model_id)
    return _dict_to_model(json.loads(row["payload"]))


def resolve_model_snapshot(conn: sqlite3.Connection, ref: str) -> int:
    """`3`, `son`, `sondan-1` ya da etiket → model anlık görüntü numarası."""
    ref = (ref or "").strip()
    if ref.isdigit():
        return int(ref)
    if ref in ("son", "last"):
        row = conn.execute(
            "SELECT id FROM model_snapshot ORDER BY id DESC LIMIT 1").fetchone()
    elif ref.startswith(("sondan-", "last-")) and ref.split("-", 1)[1].isdigit():
        n = int(ref.split("-", 1)[1])
        row = conn.execute(
            "SELECT id FROM model_snapshot ORDER BY id DESC LIMIT 1 OFFSET ?",
            (n,)).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM model_snapshot WHERE label = ? ORDER BY id DESC LIMIT 1",
            (ref,)).fetchone()
    if row is None:
        raise KeyError("model anlık görüntüsü çözülemedi: %s" % ref)
    return int(row["id"])
