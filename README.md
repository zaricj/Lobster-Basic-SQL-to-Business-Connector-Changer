# Lobster Data Eingangsagent „Basic SQL“ zu „Business Connector“ Migration

## Übersicht

Dieses Skript automatisiert die Umstellung des Eingangsagenten in **Phase 1** von Lobster Data Profilen.

Über die Weboberfläche von Lobster Data werden die definierten Profile geöffnet und der Eingangsagent **„Basic SQL“** durch **„Business Connector“** ersetzt. Dabei werden der **DB Alias**, das **SQL-Statement** sowie ein eventuell gesetzter **Ersatzwert für leere Ergebnismengen (`empty.0`)** aus dem bestehenden Agenten übernommen.

Ziel der Migration ist die Ablösung von **„Basic SQL“** durch **„Business Connector“**. In Hochverfügbarkeitsumgebungen schreibt „Basic SQL“ die erzeugten Dateien auf ein Netzlaufwerk, was zu einer deutlich langsameren Verarbeitung in Phase 1 führen kann. Durch die Umstellung auf „Business Connector“ wird dieser Engpass vermieden und die Performance verbessert.

---

## Vorteile der Migration

- Vollständig automatisierte Umstellung bestehender Profile (inkl. Single- und Multi-CSV-Modus)
- Deutliche Reduzierung manueller Anpassungsaufwände
- Verbesserte Performance in Hochverfügbarkeitsumgebungen
- Vermeidung langsamer Schreibzugriffe auf Netzlaufwerke
- Automatische SQL-Aufbereitung (Umwandlung von `--`-Kommentaren in `/* ... */`, Latin-1-Bereinigung)
- Automatische Backup-Erstellung vor und nach jeder Migration
- Zentrale Protokollierung aller Änderungen sowie übersprungener/fehlerhafter Profile

---

## Ablauf & Funktionen

Das Skript führt folgende Schritte automatisiert aus:

| Schritt | Beschreibung |
| :--- | :--- |
| 1 | Prüfung, ob die Hostnamen der ersten 10 Einträge in der CSV-Datei mit `LOBSTER_URL` übereinstimmen. |
| 2 | Anmeldung an der konfigurierten Lobster-Data-Instanz über die Weboberfläche (inkl. Wegklicken eventueller News-Popups). |
| 3 | Laden der zu bearbeitenden Profile aus einer oder mehreren CSV-Dateien (`data/`). |
| 4 | Öffnen des jeweiligen Profils, Prüfung auf Sperrung (*Entry is locked*) und Wechsel zu **Phase 1**. |
| 5 | Prüfung, ob das Profil bereits den **Business Connector** nutzt (falls ja: Überspringen mit Info-Log). |
| 6 | Auslesen von DB Alias, vollständigem SQL-Statement (direkt aus dem Ace-Editor) und ggf. dem *Replacement value* (Kommata werden durch Semikola ersetzt). |
| 7 | **Validierung:** Profile werden übersprungen und protokolliert, wenn das SQL `SELECT count(*) FROM pingtable` lautet oder ein `@`-Platzhalter im DB Alias bzw. (sofern aktiviert) im SQL-Statement enthalten ist. |
| 8 | Erstellung eines ersten Backups über **Save & backup & close** und erneutes Öffnen des Profils. |
| 9 | Austausch des Eingangsagenten **Basic SQL** durch **Business Connector**. |
| 10 | Erzeugung der Konfigurationsdatei (`G<Profilname_ab_Zeichen_2>.properties`, ISO-8859-1 kodiert). Zeilenkommentare (`--`) werden in Blockkommentare (`/* ... */`) umgewandelt und Sonderzeichen für Latin-1 bereinigt. |
| 11 | Speicherung der `.properties`-Datei im serverabhängigen Zielverzeichnis (`nesisnct01`, `nesis002` oder `nesisd02`). |
| 12 | Eintragen des DB Alias und des relativen Konfigurationspfads (`./conf/SQL/...`) im neuen Business Connector. |
| 13 | Wechsel zu **Phase 3** und Anpassung der Trennzeichen (*Delimiter column/row*) aller Eingangsknoten von `,` auf `;` per Batch-Verarbeitung. |
| 14 | Erstellung eines abschließenden Backups über **Save & backup & close**. |
| 15 | Fortsetzung mit dem nächsten Profil bis alle Einträge verarbeitet wurden, danach geordneter Logout aus Lobster Data. |

---

## Sicherheitsmechanismen

- **Server-Abgleich:** Verhindert versehentliche Läufe auf dem falschen System (Abgleich der ersten 10 Profile mit `LOBSTER_URL`).
- **Automatische Erkennung gesperrter Profile:** Dialoge wie *Entry is locked* werden erkannt, geschlossen und übersprungen.
- **Bereits migrierte Profile:** Profile, die schon den *Business Connector* nutzen, werden automatisch übersprungen.
- **Vorabvalidierung:** Prüfung auf `@`-Platzhalter im DB Alias / SQL sowie auf `SELECT count(*) FROM pingtable` **vor** dem Anlegen eines Backups oder dem Schreiben von Dateien.
- **Doppeltes Backup:** Initiales Backup vor jeder Änderung und Abschluss-Backup nach erfolgreicher Migration.
- **Fehlertoleranz:** Einzelfehler unterbrechen nicht den gesamten Batch-Lauf, sondern werden sauber protokolliert.
- **Sicherer Logout:** Im `finally`-Block wird sichergestellt, dass der Benutzer auch bei Fehlern abgemeldet wird (inkl. Retry-Logik).

---

## Voraussetzungen & Installation

- **Python:** Version `3.13` oder höher (empfohlen: `3.14`)
- **Browser:** Standardmäßig nutzt das Skript **Microsoft Edge** (`channel="msedge"`). Alternativ kann in `main.py` auf **Firefox** umgestellt werden.

### Option A: Mit `uv` (Empfohlen)

Das Projekt ist für die Nutzung mit [`uv`](https://docs.astral.sh/uv/) konfiguriert (`pyproject.toml` und `uv.lock` sind vorhanden).

1. **Abhängigkeiten synchronisieren:**
   ```bash
   uv sync
   ```
2. **Playwright-Browser installieren** *(nur nötig, falls nicht der lokal installierte MS Edge genutzt wird, z. B. bei Umstellung auf Firefox)*:
   ```bash
   uv run playwright install firefox
   ```
3. **Skript ausführen:**
   ```bash
   uv run main.py
   ```

### Option B: Mit klassischem `pip`

1. **Virtuelle Umgebung erstellen und aktivieren:**
   ```bash
   python -m venv .venv
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   ```
2. **Abhängigkeiten installieren:**
   ```bash
   pip install playwright python-dotenv
   ```
3. **Playwright Firefox Browser installieren** *(nur nötig bei Nutzung von Firefox statt lokalem MS Edge)*:
   ```bash
   playwright install firefox
   ```
4. **Skript ausführen:**
   ```bash
   python main.py
   ```

---

## Konfiguration

### Zentrale Konstanten (`consts.py`)

Die wichtigsten Einstellungen sind in der Datei `consts.py` ausgelagert und sollten vor dem ersten Einsatz geprüft werden:

| Konstante | Beschreibung |
| :--- | :--- |
| `LOBSTER_URL` | Basis-URL der Ziel-Lobster-Instanz (z. B. `http://nesisnct01`). Bestimmt auch automatisch das UNC-Zielverzeichnis für die `.properties`-Dateien. |
| `CSV_FILENAME` | Pfad/Name der CSV-Datei für den Einzeldatei-Modus (`MULTI_FILE_RUN = False`). |
| `DATA_DIR` | Verzeichnis, in dem die CSV-Dateien liegen (Standard: `data/`). |
| `ENV_FILEPATH` | Pfad zur `.env`-Datei mit den Zugangsdaten (Standard: `env/.env`). |
| `LOBSTER_SQL_REL_DIR` | Relativer Pfad zur SQL-Konfigurationsdatei, der im Business Connector des Profils eingetragen wird (z. B. `./conf/SQL`). |
| `MULTI_FILE_RUN` | `True` verarbeitet automatisch alle `*.csv`-Dateien im `DATA_DIR`, `False` nur die in `CSV_FILENAME` angegebene Datei. |
| `SKIP_PROFILES_WITH_SQL_PLACEHOLDERS` | Überspringt Profile, deren SQL-Statement `@`-Platzhalter enthält (`True` empfohlen). |
| `LATIN1_REPLACEMENTS` | Mapping für Sonderzeichen, die vor dem Speichern in ISO-8859-1 durch kompatible Zeichen ersetzt werden. |

### Zielverzeichnisse für `.properties`-Dateien

Das Zielverzeichnis wird in `main.py` automatisch anhand des Hostnamens aus `LOBSTER_URL` ermittelt:

| Hostname | Zielverzeichnis |
| :--- | :--- |
| `nesisnct01` | `\\cifs-is\lobster_data$\TEST\conf\SQL` |
| `nesis002` | `\\nesis002\d$\hub\conf\SQL` |
| `nesisd02` | `\\nesisd02\d$\Lobster_data\conf\SQL` |

### `.env`-Datei

Speicherort: `env/.env`

Enthält die Zugangsdaten für den Lobster-Benutzer:

```env
LOB_USER=myuser
LOB_PASS=mypassword
```

---

## CSV-Eingabedatei

Die CSV-Datei(en) müssen im Ordner `data/` liegen (UTF-8, Trennzeichen: **`;`**).

Mindestens folgende Spalten werden benötigt:

```csv
ProfileName;ProfileEditURL
Profile_A;http://nesisnct01/_data/...
Profile_B;http://nesisnct01/_data/...
Profile_C;http://nesisnct01/_data/...
```

---

## Logging & Fehlerprotokollierung

### Hauptlog

Alle Meldungen werden parallel in der Konsole sowie in folgender Datei gespeichert:
- `logs/main.log`

### Fehlerhafte & übersprungene Profile

Sollte ein Profil gesperrt sein, nicht laden, übersprungen werden oder einen unerwarteten Fehler werfen, wird es in folgender CSV-Datei protokolliert:
- `./data/Failed/<CSV_NAME>_Failed_Profiles.csv`

Struktur der Fehler-CSV (Trennzeichen: `;`):
```csv
ProfileName;Reason;ProfileEditURL
```