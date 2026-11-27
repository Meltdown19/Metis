"""ETL-Engine von Metis: Laden der Staging-Batches mit SCD Typ 1, 2 und 3.

Ladereihenfolge je Batch (eine Transaktion, bei Fehlern vollständiger Rollback):

1. ``dim_customer_scd1`` – SCD Typ 1 (Überschreiben)
2. ``dim_product_scd2``  – SCD Typ 2 (Versionierung über Zeilen, Hash-Vergleich)
3. ``dim_store_scd3``    – SCD Typ 3 (Vorwert in ``previous_region``)
4. ``fact_sales``        – Surrogate-Key-Lookup zum Auftragsdatum

Jeder Tabellenschritt wird mit Zeilenstatistik und Laufzeit in
``etl_audit_log`` protokolliert.
"""

from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Final

from src.config import HIGH_DATE
from src.database import (
    DATA_TABLES,
    TABLE_AUDIT,
    TABLE_CUSTOMER,
    TABLE_FACT,
    TABLE_PRODUCT,
    TABLE_STORE,
    Database,
    TableSnapshot,
    format_value,
)
from src.testdata import Batch, CustomerRecord, ProductRecord, SalesRecord, StoreRecord

STATUS_INSERT: Final[str] = "INSERT"
STATUS_UPDATE: Final[str] = "UPDATE"
STATUS_EXPIRE: Final[str] = "EXPIRE"

ADHOC_CODE: Final[str] = "AD-HOC"

BUSINESS_KEY_COLUMN: Final[dict[str, str]] = {
    TABLE_CUSTOMER: "customer_bk",
    TABLE_PRODUCT: "product_bk",
    TABLE_STORE: "store_bk",
    TABLE_FACT: "order_id",
}


class EtlError(RuntimeError):
    """Fehler während eines ETL-Laufs (der Lauf wurde zurückgerollt)."""


def compute_row_hash(category: str, unit_price: float) -> str:
    """SHA-256-Hash über die SCD-2-überwachten Attribute (normalisiert)."""
    payload = f"{category.strip()}|{round(unit_price, 2):.2f}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def batch_label(batch: Batch) -> str:
    """Wert für ``etl_audit_log.batch_name``."""
    return f"{batch.code} · {batch.title}"


def _validate_iso_date(value: str, field_name: str) -> str:
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise EtlError(f"Ungültiges Datum in {field_name}: '{value}' (erwartet JJJJ-MM-TT)") from exc


@dataclass
class TableLoadStats:
    """Zeilenstatistik eines Tabellenschritts innerhalb eines ETL-Laufs."""

    table_name: str
    rows_read: int = 0
    rows_inserted: int = 0
    rows_updated: int = 0
    rows_expired: int = 0
    rows_unchanged: int = 0
    rows_rejected: int = 0
    duration_ms: float = 0.0
    operations: dict[str, int] = field(default_factory=dict)

    def count(self, operation: str) -> None:
        self.operations[operation] = self.operations.get(operation, 0) + 1

    @property
    def sql_summary(self) -> str:
        parts = [f"{operation} ×{amount}" for operation, amount in self.operations.items()]
        if self.rows_unchanged:
            parts.append(f"unverändert ×{self.rows_unchanged}")
        if self.rows_rejected:
            parts.append(f"abgewiesen ×{self.rows_rejected}")
        return "; ".join(parts) if parts else "keine Operation"


@dataclass(frozen=True)
class RowDiff:
    """Unterschied einer Zeile zwischen zwei Tabellenständen."""

    table_name: str
    key: object
    business_key: str
    status: str
    changed_columns: tuple[str, ...]
    before: tuple[object, ...] | None
    after: tuple[object, ...] | None

    def describe(self, columns: tuple[str, ...]) -> str:
        if self.status == STATUS_INSERT or self.before is None or self.after is None:
            return "neuer Datensatz"
        changes: list[str] = []
        for column in self.changed_columns:
            index = columns.index(column)
            changes.append(
                f"{column}: {format_value(self.before[index])} → {format_value(self.after[index])}"
            )
        return ", ".join(changes)


def diff_snapshots(
    before: dict[str, TableSnapshot], after: dict[str, TableSnapshot]
) -> dict[str, dict[object, RowDiff]]:
    """Vergleicht zwei Tabellenstände zeilenweise über den Surrogate Key."""
    result: dict[str, dict[object, RowDiff]] = {}
    for table, after_snapshot in after.items():
        before_snapshot = before.get(table)
        before_rows = before_snapshot.rows_by_key() if before_snapshot else {}
        columns = after_snapshot.columns
        bk_column = BUSINESS_KEY_COLUMN.get(table)
        bk_index = columns.index(bk_column) if bk_column in columns else 0
        table_diffs: dict[object, RowDiff] = {}
        for key, row in after_snapshot.rows_by_key().items():
            previous = before_rows.get(key)
            if previous is None:
                table_diffs[key] = RowDiff(
                    table, key, str(row[bk_index]), STATUS_INSERT, columns, None, row
                )
                continue
            changed = tuple(
                column for index, column in enumerate(columns) if previous[index] != row[index]
            )
            if not changed:
                continue
            status = STATUS_UPDATE
            if table == TABLE_PRODUCT:
                current_index = columns.index("is_current")
                if previous[current_index] == 1 and row[current_index] == 0:
                    status = STATUS_EXPIRE
            table_diffs[key] = RowDiff(
                table, key, str(row[bk_index]), status, changed, previous, row
            )
        result[table] = table_diffs
    return result


@dataclass
class Comparison:
    """Vorher-/Nachher-Stand eines oder mehrerer ETL-Läufe."""

    label: str
    before: dict[str, TableSnapshot]
    after: dict[str, TableSnapshot]
    diffs: dict[str, dict[object, RowDiff]] = field(init=False)

    def __post_init__(self) -> None:
        self.diffs = diff_snapshots(self.before, self.after)

    def status_map(self, table: str) -> dict[object, RowDiff]:
        return self.diffs.get(table, {})

    def all_diffs(self) -> list[RowDiff]:
        return [diff for table in DATA_TABLES for diff in self.diffs.get(table, {}).values()]

    def counts(self) -> dict[str, int]:
        totals = {STATUS_INSERT: 0, STATUS_UPDATE: 0, STATUS_EXPIRE: 0}
        for diff in self.all_diffs():
            totals[diff.status] += 1
        return totals


@dataclass
class EtlRunResult:
    """Ergebnis eines ETL-Laufs (ein Batch)."""

    run_id: int
    batch_name: str
    batch_date: str
    executed_at: str
    stats: list[TableLoadStats]
    warnings: list[str]
    before: dict[str, TableSnapshot]
    after: dict[str, TableSnapshot]

    @property
    def total_duration_ms(self) -> float:
        return sum(stat.duration_ms for stat in self.stats)

    def total(self, attribute: str) -> int:
        return sum(int(getattr(stat, attribute)) for stat in self.stats)

    def summary(self) -> str:
        return (
            f"Lauf #{self.run_id} – {self.batch_name} (Stichtag {self.batch_date}): "
            f"gelesen {self.total('rows_read')}, eingefügt {self.total('rows_inserted')}, "
            f"aktualisiert {self.total('rows_updated')}, historisiert {self.total('rows_expired')}, "
            f"unverändert {self.total('rows_unchanged')}, abgewiesen {self.total('rows_rejected')} "
            f"in {self.total_duration_ms:.2f} ms"
        )


@dataclass(frozen=True)
class ValidationCheck:
    """Ergebnis einer fachlichen Konsistenzprüfung des Data Warehouse."""

    name: str
    passed: bool
    detail: str


class EtlEngine:
    """Führt Staging-Batches gegen das Metis-Data-Warehouse aus."""

    def __init__(self, database: Database) -> None:
        self.db: Database = database

    # ------------------------------------------------------------------ Batches
    def run_batch(self, batch: Batch) -> EtlRunResult:
        batch_date = _validate_iso_date(batch.batch_date, "batch_date")
        conn = self.db.connection
        before = self.db.snapshot()
        executed_at = datetime.now().isoformat(timespec="seconds")
        warnings: list[str] = []
        stats: list[TableLoadStats] = []
        name = batch_label(batch)
        try:
            with conn:
                run_id = self._next_run_id(conn)
                steps = (
                    (TABLE_CUSTOMER, batch.customers),
                    (TABLE_PRODUCT, batch.products),
                    (TABLE_STORE, batch.stores),
                    (TABLE_FACT, batch.sales),
                )
                for table, records in steps:
                    if not records:
                        continue
                    stat = TableLoadStats(table)
                    started = time.perf_counter()
                    if table == TABLE_CUSTOMER:
                        self._load_customers(conn, batch_date, batch.customers, stat, warnings)
                    elif table == TABLE_PRODUCT:
                        self._load_products(conn, batch_date, batch.products, stat, warnings)
                    elif table == TABLE_STORE:
                        self._load_stores(conn, batch_date, batch.stores, stat, warnings)
                    else:
                        self._load_sales(conn, batch.sales, stat, warnings)
                    stat.duration_ms = (time.perf_counter() - started) * 1000.0
                    self._write_audit(conn, run_id, name, executed_at, stat)
                    stats.append(stat)
        except sqlite3.Error as exc:
            raise EtlError(f"ETL-Lauf '{name}' abgebrochen und zurückgerollt: {exc}") from exc
        after = self.db.snapshot()
        return EtlRunResult(run_id, name, batch_date, executed_at, stats, warnings, before, after)

    def run_batches(self, batches: tuple[Batch, ...] | list[Batch]) -> list[EtlRunResult]:
        return [self.run_batch(batch) for batch in batches]

    @staticmethod
    def _next_run_id(conn: sqlite3.Connection) -> int:
        row = conn.execute(f"SELECT COALESCE(MAX(run_id), 0) + 1 FROM {TABLE_AUDIT}").fetchone()
        return int(row[0])

    @staticmethod
    def _write_audit(
        conn: sqlite3.Connection, run_id: int, batch_name: str, executed_at: str, stat: TableLoadStats
    ) -> None:
        conn.execute(
            """
            INSERT INTO etl_audit_log (
                run_id, batch_name, executed_at, table_name, rows_read, rows_inserted,
                rows_updated, rows_expired, rows_unchanged, duration_ms, sql_summary
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                batch_name,
                executed_at,
                stat.table_name,
                stat.rows_read,
                stat.rows_inserted,
                stat.rows_updated,
                stat.rows_expired,
                stat.rows_unchanged,
                round(stat.duration_ms, 3),
                stat.sql_summary,
            ),
        )

    # ------------------------------------------------------------ SCD Typ 1
    @staticmethod
    def _load_customers(
        conn: sqlite3.Connection,
        batch_date: str,
        records: tuple[CustomerRecord, ...],
        stat: TableLoadStats,
        warnings: list[str],
    ) -> None:
        for record in records:
            stat.rows_read += 1
            bk = record.customer_bk.strip()
            name = record.customer_name.strip()
            email = record.email.strip()
            city = record.city.strip()
            if not (bk and name and email and city):
                stat.rows_rejected += 1
                warnings.append(f"{TABLE_CUSTOMER}: Datensatz '{bk or '?'}' unvollständig – abgewiesen.")
                continue
            current = conn.execute(
                "SELECT customer_sk, customer_name, email, city, updated_at "
                "FROM dim_customer_scd1 WHERE customer_bk = ?",
                (bk,),
            ).fetchone()
            if current is None:
                conn.execute(
                    "INSERT INTO dim_customer_scd1 (customer_bk, customer_name, email, city, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (bk, name, email, city, batch_date),
                )
                stat.rows_inserted += 1
                stat.count("INSERT")
                continue
            if (current["customer_name"], current["email"], current["city"]) == (name, email, city):
                stat.rows_unchanged += 1
                continue
            if batch_date < str(current["updated_at"]):
                stat.rows_rejected += 1
                warnings.append(
                    f"{TABLE_CUSTOMER}: {bk} – Stichtag {batch_date} liegt vor dem letzten "
                    f"Update ({current['updated_at']}); veraltete Lieferung abgewiesen."
                )
                continue
            conn.execute(
                "UPDATE dim_customer_scd1 SET customer_name = ?, email = ?, city = ?, updated_at = ? "
                "WHERE customer_sk = ?",
                (name, email, city, batch_date, current["customer_sk"]),
            )
            stat.rows_updated += 1
            stat.count("UPDATE (Überschreiben)")

    # ------------------------------------------------------------ SCD Typ 2
    @staticmethod
    def _load_products(
        conn: sqlite3.Connection,
        batch_date: str,
        records: tuple[ProductRecord, ...],
        stat: TableLoadStats,
        warnings: list[str],
    ) -> None:
        for record in records:
            stat.rows_read += 1
            bk = record.product_bk.strip()
            name = record.product_name.strip()
            category = record.category.strip()
            price = round(float(record.unit_price), 2)
            if not (bk and name and category) or price < 0:
                stat.rows_rejected += 1
                warnings.append(f"{TABLE_PRODUCT}: Datensatz '{bk or '?'}' ungültig – abgewiesen.")
                continue
            row_hash = compute_row_hash(category, price)
            current = conn.execute(
                "SELECT product_sk, product_name, row_hash, valid_from, version "
                "FROM dim_product_scd2 WHERE product_bk = ? AND is_current = 1",
                (bk,),
            ).fetchone()
            if current is None:
                conn.execute(
                    "INSERT INTO dim_product_scd2 (product_bk, product_name, category, unit_price, "
                    "row_hash, valid_from, valid_to, is_current, version) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1)",
                    (bk, name, category, price, row_hash, batch_date, HIGH_DATE),
                )
                stat.rows_inserted += 1
                stat.count("INSERT (Version 1)")
                continue
            if current["row_hash"] == row_hash:
                if current["product_name"] != name:
                    conn.execute(
                        "UPDATE dim_product_scd2 SET product_name = ? WHERE product_sk = ?",
                        (name, current["product_sk"]),
                    )
                    stat.rows_updated += 1
                    stat.count("UPDATE (Typ-1-Attribut product_name)")
                else:
                    stat.rows_unchanged += 1
                continue
            if batch_date <= str(current["valid_from"]):
                stat.rows_rejected += 1
                warnings.append(
                    f"{TABLE_PRODUCT}: {bk} – Stichtag {batch_date} liegt nicht nach valid_from "
                    f"der aktiven Version ({current['valid_from']}); Änderung abgewiesen."
                )
                continue
            conn.execute(
                "UPDATE dim_product_scd2 SET valid_to = ?, is_current = 0 WHERE product_sk = ?",
                (batch_date, current["product_sk"]),
            )
            stat.rows_expired += 1
            stat.count("UPDATE (Version schließen)")
            conn.execute(
                "INSERT INTO dim_product_scd2 (product_bk, product_name, category, unit_price, "
                "row_hash, valid_from, valid_to, is_current, version) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
                (bk, name, category, price, row_hash, batch_date, HIGH_DATE, int(current["version"]) + 1),
            )
            stat.rows_inserted += 1
            stat.count("INSERT (neue Version)")

    # ------------------------------------------------------------ SCD Typ 3
    @staticmethod
    def _load_stores(
        conn: sqlite3.Connection,
        batch_date: str,
        records: tuple[StoreRecord, ...],
        stat: TableLoadStats,
        warnings: list[str],
    ) -> None:
        for record in records:
            stat.rows_read += 1
            bk = record.store_bk.strip()
            name = record.store_name.strip()
            region = record.region.strip()
            if not (bk and name and region):
                stat.rows_rejected += 1
                warnings.append(f"{TABLE_STORE}: Datensatz '{bk or '?'}' unvollständig – abgewiesen.")
                continue
            current = conn.execute(
                "SELECT store_sk, store_name, current_region, region_changed_at "
                "FROM dim_store_scd3 WHERE store_bk = ?",
                (bk,),
            ).fetchone()
            if current is None:
                conn.execute(
                    "INSERT INTO dim_store_scd3 (store_bk, store_name, current_region, "
                    "previous_region, region_changed_at) VALUES (?, ?, ?, NULL, NULL)",
                    (bk, name, region),
                )
                stat.rows_inserted += 1
                stat.count("INSERT")
                continue
            if current["current_region"] == region:
                if current["store_name"] != name:
                    conn.execute(
                        "UPDATE dim_store_scd3 SET store_name = ? WHERE store_sk = ?",
                        (name, current["store_sk"]),
                    )
                    stat.rows_updated += 1
                    stat.count("UPDATE (Typ-1-Attribut store_name)")
                else:
                    stat.rows_unchanged += 1
                continue
            changed_at = current["region_changed_at"]
            if changed_at is not None and batch_date < str(changed_at):
                stat.rows_rejected += 1
                warnings.append(
                    f"{TABLE_STORE}: {bk} – Stichtag {batch_date} liegt vor dem letzten "
                    f"Regionswechsel ({changed_at}); Änderung abgewiesen."
                )
                continue
            conn.execute(
                "UPDATE dim_store_scd3 SET previous_region = current_region, current_region = ?, "
                "region_changed_at = ?, store_name = ? WHERE store_sk = ?",
                (region, batch_date, name, current["store_sk"]),
            )
            stat.rows_updated += 1
            stat.count("UPDATE (current → previous)")

    # ------------------------------------------------------------ Fakten
    @staticmethod
    def _load_sales(
        conn: sqlite3.Connection,
        records: tuple[SalesRecord, ...],
        stat: TableLoadStats,
        warnings: list[str],
    ) -> None:
        for record in records:
            stat.rows_read += 1
            order_id = record.order_id.strip()
            try:
                order_date = _validate_iso_date(record.order_date, f"order_date von {order_id}")
            except EtlError as exc:
                stat.rows_rejected += 1
                warnings.append(f"{TABLE_FACT}: {exc} – abgewiesen.")
                continue
            if not order_id or record.quantity <= 0:
                stat.rows_rejected += 1
                warnings.append(f"{TABLE_FACT}: Auftrag '{order_id or '?'}' ungültig – abgewiesen.")
                continue
            if conn.execute("SELECT 1 FROM fact_sales WHERE order_id = ?", (order_id,)).fetchone():
                stat.rows_unchanged += 1
                continue
            customer = conn.execute(
                "SELECT customer_sk FROM dim_customer_scd1 WHERE customer_bk = ?",
                (record.customer_bk.strip(),),
            ).fetchone()
            product = conn.execute(
                "SELECT product_sk, unit_price FROM dim_product_scd2 "
                "WHERE product_bk = ? AND valid_from <= ? AND valid_to > ? "
                "ORDER BY version DESC LIMIT 1",
                (record.product_bk.strip(), order_date, order_date),
            ).fetchone()
            store = conn.execute(
                "SELECT store_sk FROM dim_store_scd3 WHERE store_bk = ?",
                (record.store_bk.strip(),),
            ).fetchone()
            missing: list[str] = []
            if customer is None:
                missing.append(f"Kunde {record.customer_bk}")
            if product is None:
                missing.append(f"Produktversion {record.product_bk} gültig am {order_date}")
            if store is None:
                missing.append(f"Standort {record.store_bk}")
            if customer is None or product is None or store is None:
                stat.rows_rejected += 1
                warnings.append(
                    f"{TABLE_FACT}: {order_id} – Lookup fehlgeschlagen ({', '.join(missing)}); abgewiesen."
                )
                continue
            total_amount = round(record.quantity * float(product["unit_price"]), 2)
            conn.execute(
                "INSERT INTO fact_sales (order_id, order_date, customer_sk, product_sk, store_sk, "
                "quantity, total_amount) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    order_id,
                    order_date,
                    customer["customer_sk"],
                    product["product_sk"],
                    store["store_sk"],
                    record.quantity,
                    total_amount,
                ),
            )
            stat.rows_inserted += 1
            stat.count("INSERT (SK-Lookup zum order_date)")


# ---------------------------------------------------------------- Hilfsfunktionen
def loaded_batch_codes(database: Database) -> set[str]:
    """Codes der bereits mindestens einmal geladenen Batches (laut Audit-Log)."""
    codes: set[str] = set()
    for row in database.connection.execute("SELECT DISTINCT batch_name FROM etl_audit_log"):
        codes.add(str(row[0]).split(" · ", 1)[0])
    return codes


def make_adhoc_batch(
    batch_date: str,
    title: str,
    *,
    customers: tuple[CustomerRecord, ...] = (),
    products: tuple[ProductRecord, ...] = (),
    stores: tuple[StoreRecord, ...] = (),
    sales: tuple[SalesRecord, ...] = (),
) -> Batch:
    """Erzeugt einen Ad-hoc-Batch für manuell eingespeiste Änderungen."""
    return Batch(
        code=ADHOC_CODE,
        title=title,
        batch_date=_validate_iso_date(batch_date, "Stichtag"),
        description="Manuell über die GUI eingespeiste Änderung.",
        customers=customers,
        products=products,
        stores=stores,
        sales=sales,
    )


def validate_warehouse(database: Database) -> list[ValidationCheck]:
    """Fachliche Konsistenzprüfungen für SCD 1, 2, 3 und die Faktentabelle."""
    conn = database.connection
    checks: list[ValidationCheck] = []

    duplicates = conn.execute(
        "SELECT customer_bk FROM dim_customer_scd1 GROUP BY customer_bk HAVING COUNT(*) > 1"
    ).fetchall()
    checks.append(
        ValidationCheck(
            "SCD 1: genau ein Datensatz je customer_bk (keine Historie)",
            not duplicates,
            "OK" if not duplicates else ", ".join(str(row[0]) for row in duplicates),
        )
    )

    bad_current = conn.execute(
        "SELECT product_bk, SUM(is_current) FROM dim_product_scd2 "
        "GROUP BY product_bk HAVING SUM(is_current) <> 1"
    ).fetchall()
    checks.append(
        ValidationCheck(
            "SCD 2: genau eine aktive Version (is_current = 1) je product_bk",
            not bad_current,
            "OK" if not bad_current else ", ".join(f"{row[0]} ({row[1]})" for row in bad_current),
        )
    )

    gaps: list[str] = []
    versions: dict[str, list[sqlite3.Row]] = {}
    for row in conn.execute(
        "SELECT product_bk, version, valid_from, valid_to, is_current, category, unit_price, row_hash "
        "FROM dim_product_scd2 ORDER BY product_bk, version"
    ):
        versions.setdefault(str(row["product_bk"]), []).append(row)
    hash_errors: list[str] = []
    for bk, rows in versions.items():
        for index, row in enumerate(rows):
            if row["version"] != index + 1:
                gaps.append(f"{bk}: Versionsnummer {row['version']} statt {index + 1}")
            if index + 1 < len(rows):
                if row["valid_to"] != rows[index + 1]["valid_from"] or row["is_current"] != 0:
                    gaps.append(f"{bk} v{row['version']}: Intervall nicht lückenlos")
            elif row["valid_to"] != HIGH_DATE or row["is_current"] != 1:
                gaps.append(f"{bk} v{row['version']}: letzte Version nicht offen ({HIGH_DATE})")
            if compute_row_hash(str(row["category"]), float(row["unit_price"])) != row["row_hash"]:
                hash_errors.append(f"{bk} v{row['version']}")
    checks.append(
        ValidationCheck(
            "SCD 2: lückenlose, überschneidungsfreie Gültigkeitsintervalle",
            not gaps,
            "OK" if not gaps else "; ".join(gaps),
        )
    )
    checks.append(
        ValidationCheck(
            "SCD 2: row_hash (SHA-256) konsistent mit category und unit_price",
            not hash_errors,
            "OK" if not hash_errors else ", ".join(hash_errors),
        )
    )

    scd3_errors = conn.execute(
        "SELECT store_bk FROM dim_store_scd3 WHERE "
        "(previous_region IS NOT NULL AND region_changed_at IS NULL) OR "
        "(previous_region IS NULL AND region_changed_at IS NOT NULL) OR "
        "previous_region = current_region"
    ).fetchall()
    checks.append(
        ValidationCheck(
            "SCD 3: previous_region / region_changed_at konsistent",
            not scd3_errors,
            "OK" if not scd3_errors else ", ".join(str(row[0]) for row in scd3_errors),
        )
    )

    wrong_binding = conn.execute(
        "SELECT f.order_id FROM fact_sales f JOIN dim_product_scd2 p ON p.product_sk = f.product_sk "
        "WHERE NOT (p.valid_from <= f.order_date AND f.order_date < p.valid_to)"
    ).fetchall()
    checks.append(
        ValidationCheck(
            "Fakten: product_sk verweist auf die zum order_date gültige Version",
            not wrong_binding,
            "OK" if not wrong_binding else ", ".join(str(row[0]) for row in wrong_binding),
        )
    )

    wrong_amount = conn.execute(
        "SELECT f.order_id FROM fact_sales f JOIN dim_product_scd2 p ON p.product_sk = f.product_sk "
        "WHERE ABS(f.total_amount - ROUND(f.quantity * p.unit_price, 2)) > 0.005"
    ).fetchall()
    checks.append(
        ValidationCheck(
            "Fakten: total_amount = quantity × unit_price der gebundenen Version",
            not wrong_amount,
            "OK" if not wrong_amount else ", ".join(str(row[0]) for row in wrong_amount),
        )
    )

    orphans = conn.execute("PRAGMA foreign_key_check(fact_sales)").fetchall()
    checks.append(
        ValidationCheck(
            "Fakten: referenzielle Integrität (PRAGMA foreign_key_check)",
            not orphans,
            "OK" if not orphans else f"{len(orphans)} verwaiste Referenz(en)",
        )
    )
    return checks
