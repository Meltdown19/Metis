"""Deterministischer Testdatengenerator (Staging-Batches T1, T2, T3).

Jeder Batch bildet einen Ladezyklus ab. Der Stichtag (``batch_date``) ist der
Gültigkeitsbeginn der gelieferten Stammdatenstände; die im Batch enthaltenen
Verkäufe gehören zur Periode ab dem Stichtag. Ausnahme ist der bewusst
spät eintreffende Verkauf ``ORD-T3-001`` (Late Arriving Fact), dessen
Auftragsdatum vor dem T3-Stichtag liegt und deshalb an die damals gültige
Produktversion gebunden werden muss.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final


@dataclass(frozen=True)
class CustomerRecord:
    customer_bk: str
    customer_name: str
    email: str
    city: str
    note: str = ""


@dataclass(frozen=True)
class ProductRecord:
    product_bk: str
    product_name: str
    category: str
    unit_price: float
    note: str = ""


@dataclass(frozen=True)
class StoreRecord:
    store_bk: str
    store_name: str
    region: str
    note: str = ""


@dataclass(frozen=True)
class SalesRecord:
    order_id: str
    order_date: str
    customer_bk: str
    product_bk: str
    store_bk: str
    quantity: int
    note: str = ""


@dataclass(frozen=True)
class Batch:
    """Ein Staging-Lade-Batch mit Stammdaten- und Bewegungsdaten."""

    code: str
    title: str
    batch_date: str
    description: str
    customers: tuple[CustomerRecord, ...] = field(default_factory=tuple)
    products: tuple[ProductRecord, ...] = field(default_factory=tuple)
    stores: tuple[StoreRecord, ...] = field(default_factory=tuple)
    sales: tuple[SalesRecord, ...] = field(default_factory=tuple)

    @property
    def label(self) -> str:
        return f"Batch {self.code} ({self.batch_date} – {self.title})"

    @property
    def record_count(self) -> int:
        return len(self.customers) + len(self.products) + len(self.stores) + len(self.sales)


ENTITY_CUSTOMER: Final[str] = "Kunden (SCD 1)"
ENTITY_PRODUCT: Final[str] = "Produkte (SCD 2)"
ENTITY_STORE: Final[str] = "Standorte (SCD 3)"
ENTITY_SALES: Final[str] = "Verkäufe (Fakten)"
ENTITIES: Final[tuple[str, ...]] = (ENTITY_CUSTOMER, ENTITY_PRODUCT, ENTITY_STORE, ENTITY_SALES)

ENTITY_HEADERS: Final[dict[str, tuple[str, ...]]] = {
    ENTITY_CUSTOMER: ("customer_bk", "customer_name", "email", "city"),
    ENTITY_PRODUCT: ("product_bk", "product_name", "category", "unit_price"),
    ENTITY_STORE: ("store_bk", "store_name", "region"),
    ENTITY_SALES: ("order_id", "order_date", "customer_bk", "product_bk", "store_bk", "quantity"),
}


BATCH_T1: Final[Batch] = Batch(
    code="T1",
    title="Initial Load",
    batch_date="2026-01-15",
    description=(
        "Erstbefüllung des Data Warehouse: 4 Kunden, 4 Produkte, 3 Standorte "
        "und 5 Verkäufe der Periode Januar bis Mai 2026."
    ),
    customers=(
        CustomerRecord("CUST-1001", "Anna Schmidt", "anna.schmidt@example.de", "Berlin", "Neuanlage"),
        CustomerRecord("CUST-1002", "Lukas Weber", "lukas.weber@example.de", "Hamburg", "Neuanlage"),
        CustomerRecord("CUST-1003", "Mia Fischer", "mia.fischer@example.de", "München", "Neuanlage"),
        CustomerRecord("CUST-1004", "Jonas Becker", "jonas.becker@example.de", "Köln", "Neuanlage"),
    ),
    products=(
        ProductRecord("PROD-2001", "Industrie-Barcode-Scanner", "Hardware", 249.00, "Neuanlage (Version 1)"),
        ProductRecord("PROD-2002", "Palettenregal Standard", "Lagertechnik", 189.90, "Neuanlage (Version 1)"),
        ProductRecord("PROD-2003", "Versandkarton L (50er Pack)", "Verpackung", 39.90, "Neuanlage (Version 1)"),
        ProductRecord("PROD-2004", "Handhubwagen 2,5 t", "Fördertechnik", 349.00, "Neuanlage (Version 1)"),
    ),
    stores=(
        StoreRecord("STR-301", "Logistikzentrum Kassel", "Mitte", "Neuanlage"),
        StoreRecord("STR-302", "Filiale Hannover", "Nord", "Neuanlage"),
        StoreRecord("STR-303", "Filiale Nürnberg", "Süd", "Neuanlage"),
    ),
    sales=(
        SalesRecord("ORD-T1-001", "2026-01-20", "CUST-1001", "PROD-2001", "STR-301", 2, "bindet PROD-2001 v1"),
        SalesRecord("ORD-T1-002", "2026-02-03", "CUST-1002", "PROD-2002", "STR-302", 4, "bindet PROD-2002 v1"),
        SalesRecord("ORD-T1-003", "2026-02-17", "CUST-1003", "PROD-2003", "STR-303", 10, "bindet PROD-2003 v1"),
        SalesRecord("ORD-T1-004", "2026-03-09", "CUST-1004", "PROD-2004", "STR-301", 1, "bindet PROD-2004 v1"),
        SalesRecord("ORD-T1-005", "2026-04-22", "CUST-1001", "PROD-2002", "STR-302", 3, "bindet PROD-2002 v1"),
    ),
)

BATCH_T2: Final[Batch] = Batch(
    code="T2",
    title="Erste Stammdatenänderungen",
    batch_date="2026-06-01",
    description=(
        "SCD 1: E-Mail- bzw. Wohnortwechsel und ein Neukunde. SCD 2: Preis- und "
        "Kategorieänderung (Version 2), ein unverändertes und ein neues Produkt. "
        "SCD 3: zwei Regionswechsel, ein unveränderter Standort. 4 neue Verkäufe."
    ),
    customers=(
        CustomerRecord(
            "CUST-1001", "Anna Schmidt", "anna.schmidt@newmail.de", "Berlin",
            "SCD 1: E-Mail wird überschrieben",
        ),
        CustomerRecord(
            "CUST-1003", "Mia Fischer", "mia.fischer@example.de", "Frankfurt am Main",
            "SCD 1: Wohnort München → Frankfurt am Main",
        ),
        CustomerRecord("CUST-1005", "Lea Hoffmann", "lea.hoffmann@example.de", "Leipzig", "Neuanlage"),
    ),
    products=(
        ProductRecord(
            "PROD-2001", "Industrie-Barcode-Scanner", "Hardware", 249.00,
            "unverändert (idempotent, kein neuer Datensatz)",
        ),
        ProductRecord(
            "PROD-2002", "Palettenregal Standard", "Lagertechnik", 209.90,
            "SCD 2: Preis 189,90 → 209,90 (Version 2)",
        ),
        ProductRecord(
            "PROD-2003", "Versandkarton L (50er Pack)", "Verbrauchsmaterial", 39.90,
            "SCD 2: Kategorie Verpackung → Verbrauchsmaterial (Version 2)",
        ),
        ProductRecord("PROD-2005", "Etikettendrucker Thermo", "Hardware", 299.00, "Neuanlage (Version 1)"),
    ),
    stores=(
        StoreRecord("STR-301", "Logistikzentrum Kassel", "Süd-West", "SCD 3: Region Mitte → Süd-West"),
        StoreRecord("STR-302", "Filiale Hannover", "Nord-Ost", "SCD 3: Region Nord → Nord-Ost"),
        StoreRecord("STR-303", "Filiale Nürnberg", "Süd", "unverändert"),
    ),
    sales=(
        SalesRecord("ORD-T2-001", "2026-06-05", "CUST-1003", "PROD-2002", "STR-301", 2, "bindet PROD-2002 v2"),
        SalesRecord("ORD-T2-002", "2026-06-18", "CUST-1005", "PROD-2005", "STR-302", 1, "bindet PROD-2005 v1"),
        SalesRecord("ORD-T2-003", "2026-07-02", "CUST-1002", "PROD-2003", "STR-303", 20, "bindet PROD-2003 v2"),
        SalesRecord("ORD-T2-004", "2026-08-14", "CUST-1001", "PROD-2001", "STR-301", 1, "bindet PROD-2001 v1"),
    ),
)

BATCH_T3: Final[Batch] = Batch(
    code="T3",
    title="Zweite Änderungsrunde & Grenzfall-Test",
    batch_date="2026-11-01",
    description=(
        "SCD 1: weitere Adressänderung. SCD 2: dritte Preisstufe für PROD-2002 "
        "(Version 3). SCD 3: erneuter Regionswechsel von STR-301 – der "
        "T1-Wert 'Mitte' geht verloren. 3 Verkäufe inkl. eines spät eintreffenden "
        "Verkaufs (Late Arriving Fact)."
    ),
    customers=(
        CustomerRecord(
            "CUST-1002", "Lukas Weber", "lukas.weber@example.de", "Bremen",
            "SCD 1: Wohnort Hamburg → Bremen",
        ),
    ),
    products=(
        ProductRecord(
            "PROD-2002", "Palettenregal Standard", "Lagertechnik", 229.90,
            "SCD 2: Preis 209,90 → 229,90 (Version 3)",
        ),
    ),
    stores=(
        StoreRecord(
            "STR-301", "Logistikzentrum Kassel", "West",
            "SCD 3: Süd-West → West – 'Mitte' geht verloren (Grenze Typ 3)",
        ),
    ),
    sales=(
        SalesRecord(
            "ORD-T3-001", "2026-10-28", "CUST-1004", "PROD-2002", "STR-302", 5,
            "Late Arriving Fact: bindet PROD-2002 v2",
        ),
        SalesRecord("ORD-T3-002", "2026-11-03", "CUST-1002", "PROD-2002", "STR-301", 2, "bindet PROD-2002 v3"),
        SalesRecord("ORD-T3-003", "2026-11-10", "CUST-1005", "PROD-2004", "STR-303", 1, "bindet PROD-2004 v1"),
    ),
)

BATCHES: Final[tuple[Batch, ...]] = (BATCH_T1, BATCH_T2, BATCH_T3)
BATCHES_BY_CODE: Final[dict[str, Batch]] = {batch.code: batch for batch in BATCHES}


def get_batch(code: str) -> Batch:
    """Liefert einen Standard-Batch über seinen Code (``T1``, ``T2``, ``T3``)."""
    try:
        return BATCHES_BY_CODE[code]
    except KeyError as exc:
        raise ValueError(f"Unbekannter Batch: {code}") from exc


def staging_rows(batch: Batch, entity: str) -> list[tuple[str, ...]]:
    """Staging-Zeilen eines Batches als Text-Tupel (Spalten gemäß ``ENTITY_HEADERS`` + Hinweis)."""
    if entity == ENTITY_CUSTOMER:
        return [(r.customer_bk, r.customer_name, r.email, r.city, r.note) for r in batch.customers]
    if entity == ENTITY_PRODUCT:
        return [
            (r.product_bk, r.product_name, r.category, f"{r.unit_price:.2f}", r.note)
            for r in batch.products
        ]
    if entity == ENTITY_STORE:
        return [(r.store_bk, r.store_name, r.region, r.note) for r in batch.stores]
    if entity == ENTITY_SALES:
        return [
            (r.order_id, r.order_date, r.customer_bk, r.product_bk, r.store_bk, str(r.quantity), r.note)
            for r in batch.sales
        ]
    raise ValueError(f"Unbekannte Entität: {entity}")
