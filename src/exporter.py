"""Export von Metis-Ergebnissen: Markdown, HTML, CSV-Paket und SQL-Dump."""

from __future__ import annotations

import csv
import html
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Final

from src.config import APP_FULL_NAME, APP_VERSION, COURSE_MODULE, runtime_environment
from src.database import (
    ALL_TABLES,
    DIMENSION_TABLES,
    TABLE_AUDIT,
    TABLE_DESCRIPTIONS,
    TABLE_FACT,
    TABLE_PRODUCT,
    TABLE_STORE,
    Database,
    TableSnapshot,
    format_value,
    get_full_ddl,
)
from src.etl_engine import ValidationCheck, validate_warehouse

AUDIT_COLUMNS: Final[tuple[str, ...]] = (
    "run_id",
    "batch_name",
    "executed_at",
    "table_name",
    "rows_read",
    "rows_inserted",
    "rows_updated",
    "rows_expired",
    "rows_unchanged",
    "duration_ms",
    "sql_summary",
)

RUN_SUMMARY_COLUMNS: Final[tuple[str, ...]] = (
    "run_id",
    "batch_name",
    "executed_at",
    "tabellen",
    "gelesen",
    "eingefügt",
    "aktualisiert",
    "historisiert",
    "unverändert",
    "dauer_ms",
)


def timestamp_slug() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def default_filename(extension: str) -> str:
    return f"metis_bericht_{timestamp_slug()}.{extension}"


def _md_cell(value: object) -> str:
    text = format_value(value)
    return text.replace("|", "\\|").replace("\n", " ")


def markdown_table(columns: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """Erzeugt eine GitHub-kompatible Markdown-Tabelle."""
    lines = [
        "| " + " | ".join(_md_cell(column) for column in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    if not rows:
        lines.append("| " + " | ".join("–" for _ in columns) + " |")
    for row in rows:
        lines.append("| " + " | ".join(_md_cell(value) for value in row) + " |")
    return "\n".join(lines)


class ReportExporter:
    """Erzeugt Berichte und technische Exporte aus der Metis-Datenbank."""

    def __init__(self, database: Database) -> None:
        self.db: Database = database

    # ------------------------------------------------------------ Datenbasis
    def audit_snapshot(self) -> TableSnapshot:
        full = self.db.fetch_table(TABLE_AUDIT)
        indices = [full.column_index(column) for column in AUDIT_COLUMNS]
        rows = tuple(tuple(row[index] for index in indices) for row in full.rows)
        return TableSnapshot(TABLE_AUDIT, AUDIT_COLUMNS, rows)

    def run_summary(self) -> TableSnapshot:
        cursor = self.db.connection.execute(
            """
            SELECT run_id, batch_name, MIN(executed_at), COUNT(*), SUM(rows_read),
                   SUM(rows_inserted), SUM(rows_updated), SUM(rows_expired),
                   SUM(rows_unchanged), ROUND(SUM(duration_ms), 3)
              FROM etl_audit_log
             GROUP BY run_id, batch_name
             ORDER BY run_id
            """
        )
        rows = tuple(tuple(row) for row in cursor.fetchall())
        return TableSnapshot("run_summary", RUN_SUMMARY_COLUMNS, rows)

    def validations(self) -> list[ValidationCheck]:
        return validate_warehouse(self.db)

    def metadata(self) -> list[tuple[str, str]]:
        entries: list[tuple[str, str]] = [
            ("Anwendung", APP_FULL_NAME),
            ("Erstellt am", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            ("Modul", COURSE_MODULE),
            ("Datenbank", str(self.db.path)),
        ]
        entries.extend(runtime_environment().items())
        return entries

    # ------------------------------------------------------------ Markdown
    def build_markdown(self) -> str:
        parts: list[str] = [
            "# Metis – ETL- & SCD-Bericht",
            "",
            f"> Automatisch erzeugt mit {APP_FULL_NAME} v{APP_VERSION}.",
            "",
            "## 1. Metadaten",
            "",
            markdown_table(("Eigenschaft", "Wert"), self.metadata()),
            "",
            "## 2. Statistik der ETL-Läufe",
            "",
            "### 2.1 Zusammenfassung je Lauf",
            "",
        ]
        summary = self.run_summary()
        parts += [markdown_table(summary.columns, summary.rows), "", "### 2.2 Audit-Log (etl_audit_log)", ""]
        audit = self.audit_snapshot()
        parts += [markdown_table(audit.columns, audit.rows), "", "## 3. Fachliche Validierung", ""]
        checks = self.validations()
        parts.append(
            markdown_table(
                ("Prüfung", "Ergebnis", "Detail"),
                [(check.name, "✅ bestanden" if check.passed else "❌ verletzt", check.detail) for check in checks],
            )
        )
        parts += ["", "## 4. Zieldimensionen", ""]
        for index, table in enumerate(DIMENSION_TABLES, start=1):
            snapshot = self.db.fetch_table(table)
            parts += [
                f"### 4.{index} `{table}` – {TABLE_DESCRIPTIONS[table]}",
                "",
                f"Anzahl Zeilen: **{len(snapshot.rows)}**",
                "",
                markdown_table(snapshot.columns, snapshot.rows),
                "",
            ]
        fact = self.db.fetch_table(TABLE_FACT)
        resolved = self.db.fact_sales_resolved()
        parts += [
            f"## 5. Faktentabelle `{TABLE_FACT}`",
            "",
            f"Anzahl Zeilen: **{len(fact.rows)}**",
            "",
            markdown_table(fact.columns, fact.rows),
            "",
            "### 5.1 Aufgelöste Surrogate Keys (Join mit den Dimensionen)",
            "",
            "Die Spalten `product_version`, `valid_from` und `valid_to` belegen, dass jeder Verkauf "
            "an die zum `order_date` gültige Produktversion gebunden ist.",
            "",
            markdown_table(resolved.columns, resolved.rows),
            "",
            "## 6. SQL-DDL",
            "",
            "```sql",
            get_full_ddl().rstrip(),
            "```",
            "",
        ]
        return "\n".join(parts)

    # ------------------------------------------------------------ HTML
    @staticmethod
    def _html_table(snapshot: TableSnapshot, table: str | None = None) -> str:
        columns = snapshot.columns
        current_index = columns.index("is_current") if "is_current" in columns else -1
        previous_index = columns.index("previous_region") if "previous_region" in columns else -1
        head = "".join(f"<th>{html.escape(column)}</th>" for column in columns)
        body: list[str] = []
        for row in snapshot.rows:
            css = ""
            if table == TABLE_PRODUCT and current_index >= 0:
                css = "row-active" if row[current_index] == 1 else "row-hist"
            elif table == TABLE_STORE and previous_index >= 0 and row[previous_index] is not None:
                css = "row-changed"
            cells: list[str] = []
            for index, value in enumerate(row):
                cell_css = "null" if value is None else ""
                if index == previous_index and value is not None:
                    cell_css = "prev"
                cells.append(f'<td class="{cell_css}">{html.escape(format_value(value))}</td>')
            body.append(f'<tr class="{css}">{"".join(cells)}</tr>')
        if not body:
            body.append(f'<tr><td colspan="{len(columns)}" class="null">keine Daten</td></tr>')
        return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"

    def build_html(self) -> str:
        sections: list[str] = []
        meta_rows = "".join(
            f"<tr><th>{html.escape(key)}</th><td>{html.escape(value)}</td></tr>"
            for key, value in self.metadata()
        )
        sections.append(f'<h2>1. Metadaten</h2><table class="meta">{meta_rows}</table>')
        sections.append("<h2>2. Statistik der ETL-Läufe</h2>")
        sections.append("<h3>2.1 Zusammenfassung je Lauf</h3>" + self._html_table(self.run_summary()))
        sections.append("<h3>2.2 Audit-Log (etl_audit_log)</h3>" + self._html_table(self.audit_snapshot()))
        check_rows = "".join(
            f'<tr class="{"ok" if check.passed else "fail"}"><td>{html.escape(check.name)}</td>'
            f'<td>{"bestanden" if check.passed else "verletzt"}</td><td>{html.escape(check.detail)}</td></tr>'
            for check in self.validations()
        )
        sections.append(
            "<h2>3. Fachliche Validierung</h2><table><thead><tr><th>Prüfung</th><th>Ergebnis</th>"
            f"<th>Detail</th></tr></thead><tbody>{check_rows}</tbody></table>"
        )
        sections.append(
            '<h2>4. Zieldimensionen</h2><div class="legend">'
            '<span class="chip chip-active">aktive Version (is_current = 1)</span>'
            '<span class="chip chip-hist">historisierte Version (is_current = 0)</span>'
            '<span class="chip chip-changed">SCD 3: Vorwert vorhanden</span></div>'
        )
        for index, table in enumerate(DIMENSION_TABLES, start=1):
            snapshot = self.db.fetch_table(table)
            sections.append(
                f"<h3>4.{index} <code>{table}</code> – {html.escape(TABLE_DESCRIPTIONS[table])}</h3>"
                f"<p>Anzahl Zeilen: <b>{len(snapshot.rows)}</b></p>{self._html_table(snapshot, table)}"
            )
        sections.append(
            f"<h2>5. Faktentabelle <code>{TABLE_FACT}</code></h2>"
            + self._html_table(self.db.fetch_table(TABLE_FACT), TABLE_FACT)
            + "<h3>5.1 Aufgelöste Surrogate Keys (Join mit den Dimensionen)</h3>"
            + self._html_table(self.db.fact_sales_resolved())
        )
        sections.append(f"<h2>6. SQL-DDL</h2><pre>{html.escape(get_full_ddl())}</pre>")
        generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Metis – ETL- &amp; SCD-Bericht</title>
<style>
  :root {{ --bg:#0F172A; --panel:#1E293B; --line:#334155; --text:#E2E8F0; --muted:#94A3B8;
           --sky:#38BDF8; --emerald:#10B981; --amber:#F59E0B; --rose:#F43F5E; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:32px 40px; background:var(--bg); color:var(--text);
         font:14px/1.5 "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif; }}
  header {{ border-bottom:2px solid var(--sky); padding-bottom:16px; margin-bottom:24px; }}
  header h1 {{ margin:0; font-size:28px; letter-spacing:2px; }}
  header h1 span {{ color:var(--sky); }}
  header p {{ margin:4px 0 0; color:var(--muted); }}
  h2 {{ color:var(--sky); margin-top:36px; border-left:4px solid var(--emerald); padding-left:10px; }}
  h3 {{ color:var(--text); margin-top:24px; }}
  code {{ color:var(--emerald); font-family:"Cascadia Code", "JetBrains Mono", Consolas, monospace; }}
  table {{ border-collapse:collapse; width:100%; margin:8px 0 16px; background:var(--panel);
          font-size:13px; }}
  th, td {{ border:1px solid var(--line); padding:6px 10px; text-align:left; vertical-align:top; }}
  thead th {{ background:#0B1222; color:var(--sky); font-weight:600; }}
  table.meta th {{ width:220px; background:#0B1222; color:var(--muted); }}
  tr.row-active td {{ background:rgba(16,185,129,0.14); }}
  tr.row-hist td {{ background:rgba(100,116,139,0.18); color:var(--muted); font-style:italic; }}
  tr.row-changed td {{ background:rgba(56,189,248,0.12); }}
  td.prev {{ color:var(--amber); font-weight:600; }}
  td.null {{ color:var(--muted); }}
  tr.ok td:nth-child(2) {{ color:var(--emerald); font-weight:600; }}
  tr.fail td:nth-child(2) {{ color:var(--rose); font-weight:600; }}
  pre {{ background:#020617; border:1px solid var(--line); padding:16px; overflow:auto;
        color:#CBD5E1; font-family:"Cascadia Code", "JetBrains Mono", Consolas, monospace; }}
  .legend {{ display:flex; gap:10px; flex-wrap:wrap; margin-bottom:8px; }}
  .chip {{ padding:3px 10px; border-radius:12px; font-size:12px; border:1px solid var(--line); }}
  .chip-active {{ background:rgba(16,185,129,0.25); }}
  .chip-hist {{ background:rgba(100,116,139,0.3); font-style:italic; }}
  .chip-changed {{ background:rgba(56,189,248,0.25); }}
  footer {{ margin-top:40px; color:var(--muted); font-size:12px; border-top:1px solid var(--line);
           padding-top:12px; }}
</style>
</head>
<body>
<header>
  <h1><span>METIS</span> – ETL- &amp; SCD-Bericht</h1>
  <p>{html.escape(APP_FULL_NAME)} v{APP_VERSION} · {html.escape(COURSE_MODULE)} · erstellt am {generated}</p>
</header>
{''.join(sections)}
<footer>Erzeugt mit {html.escape(APP_FULL_NAME)} v{APP_VERSION}.</footer>
</body>
</html>
"""

    # ------------------------------------------------------------ Dateien
    @staticmethod
    def _write_text(path: Path, content: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def export_markdown(self, path: Path) -> Path:
        return self._write_text(path, self.build_markdown())

    def export_html(self, path: Path) -> Path:
        return self._write_text(path, self.build_html())

    def export_csv_package(self, directory: Path) -> list[Path]:
        """Schreibt alle Tabellen als UTF-8-CSV (mit BOM für Excel) in einen neuen Unterordner."""
        target = directory / f"metis_csv_{timestamp_slug()}"
        target.mkdir(parents=True, exist_ok=True)
        snapshots: list[TableSnapshot] = [self.db.fetch_table(table) for table in ALL_TABLES]
        snapshots.append(self.db.fact_sales_resolved())
        written: list[Path] = []
        for snapshot in snapshots:
            path = target / f"{snapshot.table_name}.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(snapshot.columns)
                for row in snapshot.rows:
                    writer.writerow(["" if value is None else value for value in row])
            written.append(path)
        return written

    def build_sql_dump(self) -> str:
        header = [
            f"-- {APP_FULL_NAME} v{APP_VERSION} – vollständiger SQLite-SQL-Dump",
            f"-- Erstellt am {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"-- Quelle: {self.db.path}",
            f"-- SQLite {self.db.sqlite_version()}",
            "",
        ]
        return "\n".join(header) + "\n".join(self.db.iter_dump()) + "\n"

    def export_sql_dump(self, path: Path) -> Path:
        return self._write_text(path, self.build_sql_dump())

    def export_all(self, directory: Path) -> list[Path]:
        """Komplettpaket: Markdown, HTML, SQL-Dump und CSV-Ordner in einem Zeitstempel-Ordner."""
        target = directory / f"metis_export_{timestamp_slug()}"
        written = [
            self.export_markdown(target / "metis_bericht.md"),
            self.export_html(target / "metis_bericht.html"),
            self.export_sql_dump(target / "metis_dump.sql"),
        ]
        written.extend(self.export_csv_package(target))
        return written
