# Behavioral Trading

Konfigurierbares Python-Werkzeug für technische Indikatoren, Cumulative Prospect Theory (CPT),
einen optionalen Fundamental-Snapshot, Long/Flat-Backtests und Monte-Carlo-Simulationen.
Der Ticker wird bei jedem Aufruf oder in einer Konfigurationsdatei angegeben.
Es gibt keinen voreingestellten Titel und keinen voreingestellten Einstiegskurs.

Das Projekt erzeugt Forschungsberichte und Prüfhinweise. Es stellt keine Brokerverbindung her
und führt keine Orders aus. Die aktuelle CPT-Skalierung ist experimentell; siehe die bekannten Einschränkungen.

## Installation

Python 3.10 oder neuer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

Für die Weiterentwicklung stattdessen `python -m pip install -e .` verwenden.

## Aufruf

```bash
python behavioral_trading.py --ticker MSFT
python behavioral_trading.py --ticker SAP.DE --period 10y --currency EUR
python behavioral_trading.py --ticker MSFT --entry-price 350 --shares 10
python behavioral_trading.py --ticker '^GSPC' --no-fundamentals
python behavioral_trading.py --ticker BTC-USD --no-fundamentals --mc-days 365
```

Nach der Installation ist auch `behavioral-trading --ticker MSFT` möglich.
`--help` zeigt die Optionen; `--version` zeigt die aktuelle Version.
Die Ticker sind ausschließlich Aufrufbeispiele.

Einstiegskurs und Stückzahl sind optional. Ohne Einstiegskurs wird keine persönliche Rendite ausgegeben.
Die Kurswährung kommt aus dem Anbieter-Snapshot oder aus `--currency`. Fehlt beides, zeigt der Bericht
ausdrücklich „Kurswährung unbekannt“. Es erfolgt keine Währungsumrechnung.
Gewinn-/Verlustbeträge enthalten weder Steuern noch tatsächliche individuelle Handelskosten.

Die Daten müssen mindestens 52 gültige Handelstage enthalten. Bei kurzer Historie fehlen längere
Indikatorfenster und der Bericht warnt vor eingeschränkter Aussagekraft; fünf Jahre sind die Voreinstellung.

## JSON-Konfiguration

```bash
cp config.example.json config.json
python behavioral_trading.py --config config.json
python behavioral_trading.py --config config.json --ticker SAP.DE --currency EUR
```

Kommandozeilenwerte überschreiben die JSON-Datei. Unbekannte Felder und ungültige Werte werden abgewiesen.
`config.json` und `config.local*.json` sind für persönliche Einstellungen vorgesehen und werden von Git ignoriert.
Zugangsdaten gehören ausschließlich in Umgebungsvariablen.

Wichtige Optionen:

| Option | Bedeutung | Standard |
| --- | --- | --- |
| `--ticker` | Ein einzelner Ticker bei Yahoo Finance | Pflichtangabe |
| `--period` | Länge der Kursdatenhistorie | `5y` |
| `--entry-price` | Persönlicher Referenz-Einstieg in Kurswährung | keiner |
| `--shares` | Stückzahl; benötigt Einstiegskurs | keine |
| `--currency` | Kurswährung überschreiben, keine Umrechnung | Anbieterangabe |
| `--drawdown-limit` | Auslöseschwelle als Anteil | `0.25` |
| `--cost-bps` | Kosten je Kauf/Verkauf in Basispunkten | `10` |
| `--mc-paths` | Anzahl simulierter Pfade | `10000` |
| `--mc-days` | Anzahl simulierter Handelssitzungen | `252` |
| `--seed` | Zufallsstartwert | `42` |
| `--no-fundamentals` | Fundamentalabruf deaktivieren | Abruf aktiv |
| `--output-dir` | Anderen Ausgabeordner verwenden | `output/<ticker>` |
| `--email` | E-Mail-Versand ausdrücklich aktivieren | aus |

## Ergebnisse

Pro Instrument werden elf Dateien mit bereinigtem Tickerpräfix geschrieben, zum Beispiel
`output/msft/msft_signal_report.txt`:

- Marktanalyse, technischer Backtest und Technik+CPT-Backtest als CSV
- Backtest-Vergleich, Fundamental-Snapshot und simulierte Endrenditen als CSV
- Textbericht und JSON-Metadaten mit Version, Instrument und verwendeter Konfiguration
- Drei PNG-Diagramme: Kursverlauf, Strategieentwicklung und simulierte Endrenditen

Ein erneuter Lauf mit demselben Ticker und Ausgabeordner ersetzt dessen Dateien.
Für getrennte Experimente unterschiedliche `--output-dir`-Pfade verwenden.
Ergebnisdaten und persönliche Konfigurationen werden nicht ins Repository aufgenommen.

## Optionaler E-Mail-Versand

Die Variablen aus `.env.example` in der eigenen Shell setzen:
`BT_SMTP_HOST`, `BT_SMTP_PORT`, `BT_SMTP_USER`, `BT_SMTP_PASSWORD`, `BT_EMAIL_TO` sowie optional `BT_EMAIL_FROM`.
Die Beispieldatei wird nicht automatisch geladen. Selbst bei gesetzten Variablen wird ohne `--email`
beziehungsweise `send_email: true` keine E-Mail versendet.

## Tests

```bash
python -m unittest discover -s tests -v
```

Die Tests verwenden synthetische Daten und senden keine E-Mails. Sie prüfen unter anderem
Signalverzögerung, Eröffnungskurs-Lücken, Drawdown-Ausstiege, CPT-Gewichte, RSI-Grenzfälle,
Quartalszuordnung und den vollständigen Berichtsablauf.
GitHub Actions führt die Tests zusätzlich unter Python 3.10, 3.12 und 3.13 aus.
Tests der Rechenregeln belegen keine wirtschaftliche Prognosequalität.

## Versionierung

Der Dateiname bleibt `behavioral_trading.py`. Die zentrale Versionsnummer steht in
`behavioral_trading.__version__`; Paketmetadaten, `--version`, Berichte und Laufmetadaten verwenden denselben Wert.
Version 3.3.0 beginnt das allgemeine Projekt und setzt die bisherige Versionsfolge fort.

```bash
python tools/bump_version.py patch  # 3.3.0 -> 3.3.1
# Alternativ: minor oder major
```

Danach den neuen Eintrag in `CHANGELOG.md` ergänzen, Tests ausführen, die Änderung committen
und einen passenden Tag wie `v3.3.1` setzen. Das Versionswerkzeug verändert nur die Versionsnummer
und das Changelog; es committet oder veröffentlicht nichts automatisch.

## Bekannte Einschränkungen und nächste Arbeit

- **CPT-Skalierung:** Die bisherigen rollierenden CPT-Rohwerte werden durch ihre rollierende
  Standardabweichung geteilt und auf ±1 begrenzt. Das kann zu langanhaltender Sättigung führen.
  Die Formel bleibt in 3.3.0 erhalten; die Überarbeitung samt Kalibrierung ist ausdrücklich offen.
- **Unterschiedliche Regeln:** Der aktuelle Prüfhinweis verwendet Technik, CPT und einen heutigen
  Fundamental-Snapshot. Die historischen Strategien verwenden Technik beziehungsweise Technik+CPT
  mit anderen Gewichten und Schwellen. Der Backtest bildet den aktuellen Prüfhinweis und die ATR-Schwelle nicht nach.
- **Drawdown:** Die Grenze wird am Schlusskurs geprüft. Ein Ausstieg erfolgt erst zur nächsten
  Eröffnung mit Kurslücken und Kosten. Deshalb kann der tatsächliche Drawdown größer ausfallen.
  Nach Auslösung gibt es im betreffenden Backtest keine Neueinstiege.
- **Fundamentaldaten:** Es wird nur der heutige Snapshot verwendet. Die Kriterien sind ein einfacher
  Aktien-Heuristikscore und nicht für alle Assetklassen sinnvoll. Für Indizes, Fonds oder Krypto
  kann der Abruf deaktiviert werden; fehlende Fundamentaldaten liefern einen neutralen Beitrag.
- **Monte Carlo:** Unabhängige normalverteilte einfache Tagesrenditen, unten auf −100 % begrenzt.
  Sprünge, Regimewechsel und Extremrisiken können unterschätzt werden. Es werden Kursrenditen des
  Instruments simuliert, keine zukünftigen Strategie-Signale. Kennzahlen des Backtests rechnen
  mit 252 Sitzungen pro Jahr, auch bei täglich gehandelten Instrumenten.
- **Daten und Einstieg:** Anbieterabdeckung und Datenqualität sind unterschiedlich. Die Kurse werden
  mit `auto_adjust=True` geladen. Ein persönlicher Einstieg muss auf dazu passender Kursbasis vorliegen.
- **Validierung:** Ein Kauf-und-Halten-Vergleich, Untersuchungen auf separaten Testzeiträumen und eine
  belastbare Modellkalibrierung stehen noch aus.

Für dieses Repository ist bisher keine Open-Source-Lizenz festgelegt.
