"""SQLite-Datenhaltung des Metis-Data-Warehouse (Star Schema + Audit-Log)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

TABLE_CUSTOMER: Final[str] = "dim_customer_scd1"
TABLE_PRODUCT: Final[str] = "dim_product_scd2"
TABLE_STORE: Final[str] = "dim_store_scd3"
TABLE_FACT: Final[str] = "fact_sales"
TABLE_AUDIT: Final[str] = "etl_audit_log"

DIMENSION_TABLES: Final[tuple[str, ...]] = (TABLE_CUSTOMER, TABLE_PRODUCT, TABLE_STORE)
DATA_TABLES: Final[tuple[str, ...]] = (*DIMENSION_TABLES, TABLE_FACT)
ALL_TABLES: Final[tuple[str, ...]] = (*DATA_TABLES, TABLE_AUDIT)

TABLE_DESCRIPTIONS: Final[dict[str, str]] = {
    TABLE_CUSTOMER: "SCD Typ 1 – Überschreiben ohne Historie",
    TABLE_PRODUCT: "SCD Typ 2 – Historisierung über Zeilenversionen",
    TABLE_STORE: "SCD Typ 3 – Vorwert in Zusatzspalte",
    TABLE_FACT: "Faktentabelle – zeitpunktgenaue Surrogate-Key-Bindung",
    TABLE_AUDIT: "ETL-Protokoll (Audit Trail)",
}

TABLE_SCD_TYPES: Final[dict[str, str]] = {
    TABLE_CUSTOMER: "SCD 1",
    TABLE_PRODUCT: "SCD 2",
    TABLE_STORE: "SCD 3",
    TABLE_FACT: "FAKT",
    TABLE_AUDIT: "AUDIT",
}

#: Attribute, deren Änderung die jeweilige SCD-Regel auslöst.
TRACKED_COLUMNS: Final[dict[str, tuple[str, ...]]] = {
    TABLE_CUSTOMER: ("email", "city"),
    TABLE_PRODUCT: ("category", "unit_price"),
    TABLE_STORE: ("current_region",),
}

TABLE_DDL: Final[dict[str, str]] = {
    TABLE_CUSTOMER: """CREATE TABLE IF NOT EXISTS dim_customer_scd1 (
    customer_sk     INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_bk     TEXT    NOT NULL UNIQUE,
    customer_name   TEXT    NOT NULL,
    email           TEXT    NOT NULL,
    city            TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);""",
    TABLE_PRODUCT: """CREATE TABLE IF NOT EXISTS dim_product_scd2 (
    product_sk      INTEGER PRIMARY KEY AUTOINCREMENT,
    product_bk      TEXT    NOT NULL,
    product_name    TEXT    NOT NULL,
    category        TEXT    NOT NULL,
    unit_price      REAL    NOT NULL,
    row_hash        TEXT    NOT NULL,
    valid_from      TEXT    NOT NULL,
    valid_to        TEXT    NOT NULL DEFAULT '9999-12-31',
    is_current      INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
    version         INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    CHECK (valid_from < valid_to),
    UNIQUE (product_bk, version)
);""",
    TABLE_STORE: """CREATE TABLE IF NOT EXISTS dim_store_scd3 (
    store_sk            INTEGER PRIMARY KEY AUTOINCREMENT,
    store_bk            TEXT    NOT NULL UNIQUE,
    store_name          TEXT    NOT NULL,
    current_region      TEXT    NOT NULL,
    previous_region     TEXT,
    region_changed_at   TEXT
);""",
    TABLE_FACT: """CREATE TABLE IF NOT EXISTS fact_sales (
    sales_sk        INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        TEXT    NOT NULL UNIQUE,
    order_date      TEXT    NOT NULL,
    customer_sk     INTEGER NOT NULL,
    product_sk      INTEGER NOT NULL,
    store_sk        INTEGER NOT NULL,
    quantity        INTEGER NOT NULL CHECK (quantity > 0),
    total_amount    REAL    NOT NULL,
    FOREIGN KEY (customer_sk) REFERENCES dim_customer_scd1 (customer_sk),
    FOREIGN KEY (product_sk)  REFERENCES dim_product_scd2 (product_sk),
    FOREIGN KEY (store_sk)    REFERENCES dim_store_scd3 (store_sk)
);""",
    TABLE_AUDIT: """CREATE TABLE IF NOT EXISTS etl_audit_log (
    log_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          INTEGER NOT NULL,
    batch_name      TEXT    NOT NULL,
    executed_at     TEXT    NOT NULL,
    table_name      TEXT    NOT NULL,
    rows_read       INTEGER NOT NULL DEFAULT 0,
    rows_inserted   INTEGER NOT NULL DEFAULT 0,
    rows_updated    INTEGER NOT NULL DEFAULT 0,
    rows_expired    INTEGER NOT NULL DEFAULT 0,
    rows_unchanged  INTEGER NOT NULL DEFAULT 0,
    duration_ms     REAL    NOT NULL DEFAULT 0,
    sql_summary     TEXT    NOT NULL DEFAULT ''
);""",
}

INDEX_DDL: Final[tuple[str, ...]] = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_product_current\n"
    "    ON dim_product_scd2 (product_bk) WHERE is_current = 1;",
    "CREATE INDEX IF NOT EXISTS ix_product_validity\n"
    "    ON dim_product_scd2 (product_bk, valid_from, valid_to);",
    "CREATE INDEX IF NOT EXISTS ix_fact_order_date\n"
    "    ON fact_sales (order_date);",
    "CREATE INDEX IF NOT EXISTS ix_audit_run\n"
    "    ON etl_audit_log (run_id);",
)

_ORDER_BY: Final[dict[str, str]] = {
    TABLE_CUSTOMER: "customer_sk",
    TABLE_PRODUCT: "product_bk, version",
    TABLE_STORE: "store_sk",
    TABLE_FACT: "sales_sk",
    TABLE_AUDIT: "log_id",
}

_DROP_ORDER: Final[tuple[str, ...]] = (
    TABLE_FACT,
    TABLE_AUDIT,
    TABLE_PRODUCT,
    TABLE_STORE,
    TABLE_CUSTOMER,
)


def get_full_ddl() -> str:
    """Gibt das vollständige, kopierbare DDL-Skript des Schemas zurück."""
    parts: list[str] = [
        "-- Metis Data Warehouse – SQLite DDL",
        "-- Star Schema mit SCD Typ 1, Typ 2 und Typ 3 sowie ETL-Audit-Log",
        "PRAGMA foreign_keys = ON;",
        "",
    ]
    for table in ALL_TABLES:
        parts.append(f"-- {table}: {TABLE_DESCRIPTIONS[table]}")
        parts.append(TABLE_DDL[table])
        parts.append("")
    parts.append("-- Indizes (u. a. genau eine aktive Version je Produkt-Business-Key)")
    parts.extend(INDEX_DDL)
    return "\n".join(parts) + "\n"


def format_value(value: object) -> str:
    """Einheitliche Textdarstellung von Datenbankwerten für UI und Export."""
    if value is None:
        return "NULL"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


@dataclass(frozen=True)
class TableSnapshot:
    """Unveränderlicher Tabellenstand (Spaltennamen + Zeilen)."""

    table_name: str
    columns: tuple[str, ...]
    rows: tuple[tuple[object, ...], ...]

    def column_index(self, column: str) -> int:
        return self.columns.index(column)

    def rows_by_key(self) -> dict[object, tuple[object, ...]]:
        """Zeilen indiziert über die erste Spalte (Surrogate Key)."""
        return {row[0]: row for row in self.rows}


@dataclass(frozen=True)
class ColumnInfo:
    """Strukturinformationen einer Tabellenspalte (aus ``PRAGMA table_info``)."""

    name: str
    data_type: str
    not_null: bool
    primary_key: bool
    references: str | None
    tracked: bool

    @property
    def marker(self) -> str:
        if self.primary_key:
            return "PK"
        if self.references:
            return "FK"
        if self.name.endswith("_bk") or self.name == "order_id":
            return "BK"
        return ""


class Database:
    """Kapselt die SQLite-Verbindung und das Star-Schema von Metis."""

    def __init__(self, path: Path) -> None:
        self.path: Path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection = sqlite3.connect(str(self.path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self.initialize()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    @staticmethod
    def sqlite_version() -> str:
        return sqlite3.sqlite_version

    def initialize(self) -> None:
        """Legt alle Tabellen und Indizes an (idempotent)."""
        with self._conn:
            for table in ALL_TABLES:
                self._conn.execute(TABLE_DDL[table])
            for statement in INDEX_DDL:
                self._conn.execute(statement)

    def reset(self) -> None:
        """Löscht alle Tabellen inklusive Sequenzen und legt das Schema neu an."""
        with self._conn:
            for table in _DROP_ORDER:
                self._conn.execute(f"DROP TABLE IF EXISTS {table}")
        self._conn.execute("VACUUM")
        self.initialize()

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def _validate_table(table: str) -> None:
        if table not in ALL_TABLES:
            raise ValueError(f"Unbekannte Tabelle: {table}")

    def fetch_table(self, table: str, newest_first: bool = False) -> TableSnapshot:
        self._validate_table(table)
        cursor = self._conn.execute(f"SELECT * FROM {table} ORDER BY {_ORDER_BY[table]}")
        columns = tuple(description[0] for description in cursor.description)
        rows = [tuple(row) for row in cursor.fetchall()]
        if newest_first:
            rows.reverse()
        return TableSnapshot(table, columns, tuple(rows))

    def snapshot(self, tables: Iterable[str] = DATA_TABLES) -> dict[str, TableSnapshot]:
        return {table: self.fetch_table(table) for table in tables}

    def row_count(self, table: str) -> int:
        self._validate_table(table)
        row = self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        return int(row[0])

    def is_empty(self) -> bool:
        return all(self.row_count(table) == 0 for table in ALL_TABLES)

    def table_columns(self, table: str) -> list[ColumnInfo]:
        self._validate_table(table)
        references: dict[str, str] = {
            str(row["from"]): f"{row['table']}.{row['to']}"
            for row in self._conn.execute(f"PRAGMA foreign_key_list({table})")
        }
        tracked = TRACKED_COLUMNS.get(table, ())
        return [
            ColumnInfo(
                name=str(row["name"]),
                data_type=str(row["type"]),
                not_null=bool(row["notnull"]),
                primary_key=bool(row["pk"]),
                references=references.get(str(row["name"])),
                tracked=str(row["name"]) in tracked,
            )
            for row in self._conn.execute(f"PRAGMA table_info({table})")
        ]

    def fact_sales_resolved(self) -> TableSnapshot:
        """Fakten inkl. aufgelöster Dimensionsversionen (Nachweis der SK-Bindung)."""
        cursor = self._conn.execute(
            """
            SELECT f.order_id,
                   f.order_date,
                   c.customer_bk,
                   p.product_bk,
                   f.product_sk,
                   p.version        AS product_version,
                   p.valid_from,
                   p.valid_to,
                   p.unit_price,
                   s.store_bk,
                   s.current_region AS store_region_aktuell,
                   f.quantity,
                   f.total_amount
              FROM fact_sales f
              JOIN dim_customer_scd1 c ON c.customer_sk = f.customer_sk
              JOIN dim_product_scd2  p ON p.product_sk  = f.product_sk
              JOIN dim_store_scd3    s ON s.store_sk    = f.store_sk
             ORDER BY f.order_date, f.order_id
            """
        )
        columns = tuple(description[0] for description in cursor.description)
        rows = tuple(tuple(row) for row in cursor.fetchall())
        return TableSnapshot("fact_sales_resolved", columns, rows)

    def customer_lookup(self) -> dict[str, tuple[str, str, str]]:
        """Business Key -> (Name, E-Mail, Stadt)."""
        return {
            str(row["customer_bk"]): (
                str(row["customer_name"]),
                str(row["email"]),
                str(row["city"]),
            )
            for row in self._conn.execute(
                "SELECT customer_bk, customer_name, email, city "
                "FROM dim_customer_scd1 ORDER BY customer_bk"
            )
        }

    def product_lookup(self) -> dict[str, tuple[str, str, float]]:
        """Business Key -> (Name, Kategorie, Preis) der jeweils aktiven Version."""
        return {
            str(row["product_bk"]): (
                str(row["product_name"]),
                str(row["category"]),
                float(row["unit_price"]),
            )
            for row in self._conn.execute(
                "SELECT product_bk, product_name, category, unit_price "
                "FROM dim_product_scd2 WHERE is_current = 1 ORDER BY product_bk"
            )
        }

    def store_lookup(self) -> dict[str, tuple[str, str]]:
        """Business Key -> (Name, aktuelle Region)."""
        return {
            str(row["store_bk"]): (str(row["store_name"]), str(row["current_region"]))
            for row in self._conn.execute(
                "SELECT store_bk, store_name, current_region "
                "FROM dim_store_scd3 ORDER BY store_bk"
            )
        }

    def product_categories(self) -> list[str]:
        return [
            str(row[0])
            for row in self._conn.execute(
                "SELECT DISTINCT category FROM dim_product_scd2 ORDER BY category"
            )
        ]

    def next_adhoc_order_id(self) -> str:
        """Nächste freie Auftragsnummer für Ad-hoc-Verkäufe (Präfix ``ADH-``)."""
        highest = 0
        for row in self._conn.execute(
            "SELECT order_id FROM fact_sales WHERE order_id LIKE 'ADH-%'"
        ):
            suffix = str(row[0])[4:]
            if suffix.isdigit():
                highest = max(highest, int(suffix))
        return f"ADH-{highest + 1:04d}"

    def iter_dump(self) -> Iterator[str]:
        return self._conn.iterdump()
