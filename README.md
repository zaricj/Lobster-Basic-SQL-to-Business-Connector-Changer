# Lobster Data Eingangsagent 'Basic SQL' zu 'Business Connector' Migration

## Übersicht

Dieses Skript automatisiert die Umstellung des Eingangsagenten in Phase 1 von Lobster-Profilen.

Über die Weboberfläche von Lobster Data werden die definierten Profile geöffnet und der Eingangsagent **„Basic SQL“** durch **„Business Connector“** ersetzt. Dabei werden sowohl der **DB Alias** als auch das **SQL Statement** aus dem bestehenden Agenten übernommen.

Ziel der Migration ist die Ablösung des Eingangsagenten **„Basic SQL“** durch **„Business Connector“**. In Hochverfügbarkeitsumgebungen schreibt „Basic SQL“ die erzeugten Dateien auf ein Netzlaufwerk, was zu einer deutlich langsameren Verarbeitung in Phase 1 führen kann. Durch die Umstellung auf „Business Connector“ wird dieser Engpass vermieden und die Performance der Verarbeitung verbessert.

---

## Vorteile der Migration

- Automatisierte Umstellung bestehender Profile
- Verringerung manueller Anpassungsaufwände
- Verbesserte Performance in Hochverfügbarkeitsumgebungen
- Vermeidung langsamer Schreibzugriffe auf Netzlaufwerke
- Automatische Backup-Erstellung vor und nach jeder Migration
- Zentrale Protokollierung aller Änderungen und Fehler

---

## Funktionen

Das Skript führt folgende Schritte automatisiert aus:

| Schritt | Beschreibung |
|----------|-------------|
| 1 | Anmeldung an der konfigurierten Lobster-Data-Instanz über die Weboberfläche. |
| 2 | Laden der zu bearbeitenden Profile aus der CSV-Datei. |
| 3 | Öffnen des jeweiligen Profils und Wechsel zu Phase 1. |
| 4 | Auslesen des aktuell konfigurierten DB Alias sowie des SQL Statements aus dem Eingangsagenten Basic SQL. |
| 5 | Validierung der ausgelesenen Werte. Enthält der DB Alias oder das SQL Statement ein `@`, wird das Profil übersprungen und protokolliert. |
| 6 | Erstellung eines ersten Backups des Profils über Save & Backup. |
| 7 | Erneutes Öffnen des Profils nach erfolgreicher Sicherung. |
| 8 | Austausch des Eingangsagenten Basic SQL durch Business Connector. |
| 9 | Erzeugung einer Business Connector Konfigurationsdatei mit dem Profilname, der erste Buchstabe wird mit G ersetzt (`G_Profilname.properties`). |
| 10 | Speicherung der Konfigurationsdatei im Zielverzeichnis. |
| 11 | Automatisches Eintragen des DB Alias sowie des Konfigurationspfads in den neuen Business Connector. |
| 12 | Zwischenspeicherung des Profils. |
| 13 | Wechsel zu Phase 3 und Anpassung der Trennzeichen aller Eingangsknoten auf Semikolon (`;`). |
| 14 | Erstellung eines abschließenden Backups über Save & Backup. |
| 15 | Fortsetzung mit dem nächsten Profil bis alle Einträge verarbeitet wurden. |
| 16 | Logout aus Lobster Data. |

---

## Sicherheitsmechanismen

- Automatische Erkennung gesperrter Profile (*Entry is locked*)
- Vorabvalidierung von DB-Alias und SQL-Statement
- Initiales Backup vor jeder Änderung
- Abschluss-Backup nach erfolgreicher Migration
- Fehlerprotokollierung pro Profil
- Fortsetzung der Verarbeitung bei Einzelfehlern
- Geordneter Logout bei Benutzerabbruch (*KeyboardInterrupt*)

---

## Voraussetzungen

### Python

Empfohlen: Python 3.13+

### Installierte Pakete

`pip install playwright python-dotenv`

Zusätzlich muss der Playwright-Browser installiert sein:

`playwright install firefox`

---

## Konfiguration

### Zentrale Konstanten

Die wichtigsten Einstellungen befinden sich im oberen Bereich der Datei main:

## Zentrale Konstanten

| Konstante | Beschreibung |
|------------|------------|
| `LOBSTER_URL` | URL der Lobster-Instanz |
| `CSV_FILENAME` | Name der CSV-Datei mit den zu migrierenden Profilen |
| `SQL_CONFIG_FOLDER_DIR` | Zielverzeichnis für die automatisch erzeugten Business-Connector-Konfigurationsdateien (`.properties`) |
| `LOBSTER_SQL_REL_DIR` | Relativer Pfad zur SQL-Konfigurationsdatei, der im Business Connector des Profils hinterlegt wird |
| `MULTI_FILE_RUN` | Steuert, ob alle CSV-Dateien im Datenverzeichnis automatisch verarbeitet werden (`True`) oder nur die in `CSV_FILENAME` konfigurierte Datei (`False`) |
| `SKIP_PROFILES_WITH_SQL_PLACEHOLDERS` | Überspringt Profile, deren DB Alias oder SQL Statement SQL-Platzhalter (`@`) enthalten, um eine fehlerhafte Migration zu vermeiden |

Diese Werte sollten vor dem ersten Einsatz geprüft und gegebenenfalls an die Zielumgebung angepasst werden.

### .env Datei

Speicherort: env/.env

Die .env Datei enthält die Zugansdaten für einen Lobster Benutzer und muss folgeden Variablen enthalten:

```text
LOB_USER=myuser
LOB_PASS=mypassword
```

---

## CSV-Eingabedatei

Die CSV-Datei muss im Ordner data/ liegen.

Mindestens folgende Spalten werden benötigt (Trennzeichen ist '**;**'):

```text
ProfileName;ProfileEditURL
Profile_A;http://nesist02/_data/...
Profile_B;http://nesist02/_data/...
Profile_C;http://nesist02/_data/...
```

---

## Logging & Fehlerprotokollierung

### Hauptlog

Logs werden in der Konsole sowie in folgender Datei gespeichert:

logs/main.log

### Fehlerhafte Profile

Sollte ein Profil gesperrt sein, nicht laden oder ein unerwarteter Fehler auftreten, wird der Eintrag in folgender CSV-Datei protokolliert:

`./data/Failed/<CSV_NAME>_Failed_Profiles.csv`

```text
Struktur der Fehler-CSV:
ProfileName;Reason;ProfileEditURL
```
