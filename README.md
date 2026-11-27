# Metis – BI ETL & SCD Workbench

Metis ist ein prototypisches Business-Intelligence- und ETL-Werkzeug zur Demonstration und
Validierung von **Slowly Changing Dimensions (SCD Typ 1, Typ 2 und Typ 3)**. Die Anwendung entstand
für einen wissenschaftlichen Projektbericht im Modul **Business Intelligence (IWBI02)**.

- Desktop-GUI mit PySide6 (Qt 6), Dark/Slate-Theme, programmatisch gezeichnetem Splash Screen
- Lokales Data Warehouse in SQLite (`metis_dwh.db`), keine externen Server
- Star Schema mit je einer Dimension pro SCD-Typ, Faktentabelle und ETL-Audit-Log
- Drei deterministische Lade-Batches (T1 → T2 → T3) und Ad-hoc-Änderungen über ein Formular
- Vorher-/Nachher-Vergleich, fachliche Validierungsprüfungen und Exporte (Markdown, HTML, CSV, SQL)
- Keine schweren Abhängigkeiten: Datenverarbeitung ausschließlich mit der Python-Standardbibliothek

---

## Installation

Voraussetzung: **Python 3.11 oder neuer**.

```bash
git clone https://github.com/Meltdown19/Metis.git
cd Metis
python -m venv .venv

# Linux / macOS
source .venv/bin/activate
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

## Start

```bash
python main.py
```

Beim Start erscheint für 5 Sekunden das Startbild, danach öffnet sich das Hauptfenster. Die
Datenbank `metis_dwh.db` wird im Projekt-Stammverzeichnis angelegt (im kompilierten Zustand neben
der ausführbaren Datei). Exporte landen standardmäßig im Ordner `exports/`.

### Selbsttest

```bash
python main.py --smoke-test
```

Der Selbsttest startet die GUI ohne Splash-Wartezeit gegen eine temporäre Datenbank, lädt T1 → T3,
prüft die Idempotenz von T3, spielt eine Ad-hoc-Preisänderung ein, rendert alle Tabs und den
About-Dialog, erzeugt alle Exporte und führt die fachlichen Validierungen aus. Exit-Code `0` heißt
bestanden. Auf Servern ohne Display vorher `QT_QPA_PLATFORM=offscreen` setzen.

## Bedienung

1. **Datenbank initialisieren:** geschieht automatisch beim Start. `DB zurücksetzen` stellt den
   leeren Ausgangszustand wieder her.
2. **Batches ausführen:** `Batch T1 laden`, `Batch T2 laden`, `Batch T3 laden` oder
   `Alle Batches (T1 → T3)`.
3. **Ergebnisse prüfen:** Tab 3 zeigt die Zieltabellen mit Statusfarben (grün = INSERT,
   amber = UPDATE SCD 1, blau = UPDATE SCD 3, grau = historisiert). Tab 4 zeigt den Stand vor und
   nach dem letzten Lauf, die Änderungsdetails, das Audit-Log und die Validierungsprüfungen.
4. **Exportieren:** über `Exportieren...` im Header oder die Buttons in Tab 5.

Eigene Szenarien (Preisänderung, Regionswechsel, Adressänderung, zusätzlicher Verkauf) lassen sich in
Tab 2 über das Formular *Ad-hoc-Änderung einspeisen* testen.

---

## Kompilierung (PyInstaller)

Beide Skripte legen bei Bedarf eine `.venv` an, installieren die Abhängigkeiten und führen
`pyinstaller --noconfirm --onefile --windowed --name Metis main.py` aus.

| Plattform | Befehl | Ergebnis |
| --- | --- | --- |
| Linux | `./build_linux.sh` | `dist/Metis` |
| Windows | `build_windows.bat` | `dist\Metis.exe` |

Das Linux-Binary benötigt auf dem Zielsystem die üblichen Qt-Laufzeitbibliotheken für X11/Wayland
(z. B. unter Debian/Ubuntu `libxcb-cursor0`, `libxkbcommon-x11-0`, `libegl1`).

### GitHub Actions

`.github/workflows/build.yml` läuft bei jedem Push auf `main` (und manuell über *Run workflow*):

- **Windows** (`windows-latest`): Selbsttest, PyInstaller-Build, Selbsttest der `.exe`,
  Artefakt **`Metis-windows.exe`**
- **Linux** (`ubuntu-22.04`, für breite glibc-Kompatibilität): Selbsttest, PyInstaller-Build,
  Selbsttest des Binaries, Artefakt **`Metis-linux`**

Die Artefakte stehen in der Übersicht des jeweiligen Workflow-Laufs unter *Artifacts* zum Download
bereit (GitHub liefert sie als ZIP aus).

---

## Git-Workflow

Entwickelt wird ausschließlich auf dem Branch `main`:

```bash
git pull origin main
# Änderungen vornehmen
git add <dateien>
git commit -m "Kurze, aussagekräftige Beschreibung"
git push origin main
```

Jeder Push auf `main` stößt den Build beider Plattformen an. Laufzeitdaten (`*.db`, `exports/`),
Build-Ordner (`build/`, `dist/`, `*.spec`) und virtuelle Umgebungen sind per `.gitignore`
ausgeschlossen.

---

## Architektur

```
Metis/
├── .github/workflows/build.yml   CI: Windows-.exe und Linux-Binary
├── build_linux.sh / build_windows.bat
├── main.py                       Einstieg: QApplication, Theme, Splash (5 s), Hauptfenster, --smoke-test
└── src/
    ├── config.py                 Version, Repo-URL, PyInstaller-sichere Pfade, Laufzeitumgebung
    ├── database.py               SQLite-Verbindung, DDL, Snapshots, Lookups
    ├── testdata.py               Staging-Datensätze der Batches T1, T2, T3
    ├── etl_engine.py             SCD-1/2/3-Laderegeln, Fakten-Lookup, Audit-Log, Diff, Validierung
    ├── exporter.py               Markdown, HTML, CSV-Paket, SQL-Dump
    └── ui/
        ├── styles.py             Farbpalette, Qt-Stylesheet, Palette
        ├── splash.py             QPainter-Startbild mit Würfel-Logo und Fortschrittsbalken
        ├── about_dialog.py       Versionsinfo, Hilfe, SCD-Kurzreferenz
        └── main_window.py        Header-Leiste und die fünf Tabs
```

Die Schichten sind getrennt: `database`, `testdata`, `etl_engine` und `exporter` importieren kein Qt
und lassen sich ohne GUI verwenden. Die Oberfläche in `src/ui` greift nur über diese Module auf die
Daten zu.

### Pfadregel für PyInstaller

`src/config.py` bestimmt das Arbeitsverzeichnis so:

- kompiliert (`sys.frozen`): `Path(sys.executable).resolve().parent`
- Entwicklung: Projekt-Stammverzeichnis

So landet `metis_dwh.db` nie im temporären `_MEIPASS`-Ordner, der beim Beenden gelöscht wird.

### Datenmodell (Star Schema)

| Tabelle | Typ | Regel |
| --- | --- | --- |
| `dim_customer_scd1` | SCD 1 | Änderungen an Name, E-Mail oder Stadt überschreiben den Datensatz (`UPDATE`). |
| `dim_product_scd2` | SCD 2 | Ändert sich `category` oder `unit_price` (SHA-256 `row_hash`), wird die aktive Version geschlossen (`valid_to = Stichtag`, `is_current = 0`) und Version `n + 1` eingefügt. |
| `dim_store_scd3` | SCD 3 | Bei Regionswechsel wandert `current_region` nach `previous_region`, `region_changed_at` wird gesetzt. |
| `fact_sales` | Fakt | `product_sk` verweist auf die Version mit `valid_from <= order_date < valid_to`; `total_amount = quantity × unit_price` dieser Version. |
| `etl_audit_log` | Audit | Eine Zeile je Tabelle und Lauf: gelesen, eingefügt, aktualisiert, historisiert, unverändert, Dauer in ms, SQL-Zusammenfassung. |

Jeder Batch läuft in einer Transaktion; bei einem Fehler wird der gesamte Lauf zurückgerollt.
Wiederholte Läufe desselben Batches sind idempotent. Lieferungen, deren Stichtag vor der letzten
Änderung liegt, werden als veraltet abgewiesen und in `sql_summary` vermerkt.

### Testdaten-Szenario

| Batch | Stichtag | Inhalt |
| --- | --- | --- |
| T1 – Initial Load | 2026-01-15 | 4 Kunden, 4 Produkte, 3 Standorte, 5 Verkäufe |
| T2 – Erste Änderungen | 2026-06-01 | SCD 1: E-Mail- und Wohnortwechsel, 1 Neukunde. SCD 2: Preisänderung `PROD-2002`, Kategorieänderung `PROD-2003` (je Version 2), `PROD-2001` unverändert, `PROD-2005` neu. SCD 3: `STR-301` Mitte → Süd-West, `STR-302` Nord → Nord-Ost, `STR-303` unverändert. 4 Verkäufe. |
| T3 – Zweite Runde | 2026-11-01 | SCD 1: `CUST-1002` Hamburg → Bremen. SCD 2: `PROD-2002` Version 3. SCD 3: `STR-301` Süd-West → West, der T1-Wert „Mitte“ geht verloren. 3 Verkäufe, davon `ORD-T3-001` als Late Arriving Fact (bindet Version 2). |

Nach T1 → T3 enthält das Data Warehouse 5 Kunden, 8 Produktversionen (5 aktiv), 3 Standorte und
12 Verkäufe.

---

## Lizenz

GNU General Public License v3.0, siehe [LICENSE](LICENSE). PySide6 wird unter der LGPL v3 genutzt.
