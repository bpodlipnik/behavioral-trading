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

Die Daten müssen mindestens 201 gültige Handelstage enthalten. Zuerst werden SMA200 und das vollständige
CPT-Fenster aufgebaut; die erste gemeinsame gültige Zeile ist der Startkapital-Anker. Die erste Order
kann zur nächsten Eröffnung ausgeführt werden. Weniger als 252 auswertbare Sitzungen nach dieser
Anlaufphase führen zu einer Warnung; fünf Jahre Historie sind die Voreinstellung.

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

Pro Instrument werden zwölf Dateien mit bereinigtem Tickerpräfix geschrieben, zum Beispiel
`output/msft/msft_signal_report.txt`:

- Marktanalyse sowie technischer, Technik+CPT- und Kaufen-und-Halten-Backtest als CSV
- Backtest-Vergleich, Fundamental-Snapshot und simulierte Endrenditen als CSV
- Textbericht und JSON-Metadaten mit Version, Instrument und verwendeter Konfiguration
- Drei PNG-Diagramme: Kursverlauf, Strategieentwicklung und simulierte Endrenditen

Ein erneuter Lauf mit demselben Ticker und Ausgabeordner ersetzt dessen Dateien.
Für getrennte Experimente unterschiedliche `--output-dir`-Pfade verwenden.
Ergebnisdaten und persönliche Konfigurationen werden nicht ins Repository aufgenommen.

## CPT-Skalierung und historischer Vergleich ab 3.4.0

Die CPT-Bewertung enthält Wahrscheinlichkeitsgewichte und Verlustaversion wie bisher. Die normierte
Score-Skala wird jetzt direkt aus den nichtnegativen gewichteten Gewinn- und Verlustwerten gebildet:

```text
CPT-Score = (Gewinnwert - Verlustwert) / (Gewinnwert + Verlustwert)
```

Bei zwei Nullwerten ist der Score null. Bei nichtverschwindenden Gewinn- und Verlustbeiträgen liegt
er zwischen −1 und +1. Ausschließlich Gewinne beziehungsweise Verluste dürfen weiterhin +1 oder −1
ergeben. Die Verlustaversion bleibt erhalten: Gleich große Gewinne und Verluste müssen deshalb keinen
neutralen Score ergeben. Diese projektspezifische Normalisierung ist keine empirische Kalibrierung.
Sie beseitigt die frühere Division durch eine kleine Standardabweichung mit anschließendem Abschneiden.

Es werden jeweils 126 vollständige Tagesrenditen bis einschließlich des aktuellen Schlusskurses verwendet.
Ein darauf beruhendes Signal wird frühestens zur nächsten Eröffnung gehandelt. Vor vollständigem Fenster
bleibt der CPT-Wert leer. Die Marktanalyse enthält `CPT_GAIN_VALUE`, `CPT_LOSS_VALUE`, `CPT_RAW`, `CPT`
und `CPT_READY`, damit die Berechnung nachvollziehbar bleibt.

Alle drei Vergleichskurven nutzen denselben Zeitraum nach vollständiger SMA200-/CPT-Anlaufphase und
dieselben Kosten pro Kauf/Verkauf. Kaufen und Halten kauft zur ersten möglichen Eröffnung und verwendet
keine Drawdown-Abschaltung. Offene Schlusspositionen werden zum letzten Schlusskurs bewertet, ohne
eine zusätzliche Verkaufsorder zu erfinden. Die Benchmark zeigt somit eine andere Halteregel bei
gleichem Start, Ende und Kostenansatz.

Der Vergleich enthält zusätzlich `Exposure`, `Entries`, `Exits`, `Completed Trades`, `Open Position`,
`Drawdown Stop Trigger`, `Drawdown Stop Exit`, Start-/Enddatum und Sitzungszahlen. Investitionsquote
bedeutet hier: Anteil der auswertbaren Sitzungen mit Long-Position nach der Eröffnungsorder; der
Startkapital-Anker ist ausgenommen. Übernacht-Kurslücken bleiben der zuvor gehaltenen Position zugeordnet.
Auch Volatilität und Sharpe verwenden nur echte Auswertungssitzungen. Bei weniger als zwei solchen
Renditen bleiben beide Kennzahlen leer beziehungsweise als „nicht schätzbar“ gekennzeichnet.
Die täglichen CSVs enthalten Positionswechsel, tatsächliche Kosten als Anteil des Vorabendkapitals und
den dauerhaften Abschaltungsstatus. Ein abgeschlossener Trade ist ein Einstieg mit späterem Ausstieg;
eine offene Schlussposition zählt nicht als abgeschlossen.

Der **Snapshot-Hybridscore ist kein historisch validiertes Handelssystem**. Er kombiniert weiterhin
50 % Technik, 30 % CPT und 20 % heutigen Fundamental-Snapshot mit einer ATR-Prüfung. In der Marktanalyse
steht `SNAPSHOT_HYBRID` ausschließlich in der jüngsten Zeile. Die alte historische `HYBRID`-Spalte entfällt,
damit heutige Fundamentaldaten nicht rückwirkend als historische Beobachtungen erscheinen.
Die historischen Strategien verwenden reine Technik oder 65 % Technik + 35 % CPT und die dokumentierten
Long/Flat-Schwellen. Fundamentaldaten werden weiterhin nicht rückwirkend eingespielt.

Der Fundamental-Snapshot benennt fehlende Kennzahlen und die Abdeckung seiner vier Bausteine:
Umsatzvergleich, Nettoergebnisvergleich, Free Cash Flow und nutzbares positives Forward-KGV. Fehlende
Bausteine bleiben neutral; vorhandene Beiträge werden nicht auf volle Abdeckung hochgerechnet.

Durch die neue CPT-Skala und den gemeinsamen Start nach der Anlaufphase sind Kennzahlen aus 3.4.0
nicht direkt mit früheren Berichten vergleichbar. Gewichte und Handelsschwellen wurden nicht nachträglich
auf eine höhere Rendite der beobachteten Instrumente angepasst.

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
Quartalszuordnung und den vollständigen Berichtsablauf. Hinzu kommen gemischte CPT-Verteilungen,
unterschiedliche Renditeskalen, zeitliche Kausalität, vollständige Anlaufphasen, gemeinsame Vergleichszeiträume,
Benchmark-Kosten, Handelszählung und Abschaltungsdaten.
GitHub Actions führt die Tests zusätzlich unter Python 3.10, 3.12 und 3.13 aus.
Tests der Rechenregeln belegen keine wirtschaftliche Prognosequalität.

## Versionierung

Der Dateiname bleibt `behavioral_trading.py`. Die zentrale Versionsnummer steht in
`behavioral_trading.__version__`; Paketmetadaten, `--version`, Berichte und Laufmetadaten verwenden denselben Wert.
Version 3.3.0 begann das allgemeine Projekt; Version 3.4.0 überarbeitet CPT und den Strategievergleich.

```bash
python tools/bump_version.py patch  # 3.4.0 -> 3.4.1
# Alternativ: minor oder major
```

Danach den neuen Eintrag in `CHANGELOG.md` ergänzen, Tests ausführen, die Änderung committen
und einen passenden Tag wie `v3.4.1` setzen. Das Versionswerkzeug verändert nur die Versionsnummer
und das Changelog; es committet oder veröffentlicht nichts automatisch.

## Bekannte Einschränkungen und nächste Arbeit

- **CPT-Modell:** Die neue normierte Gewinn-/Verlustbalance beseitigt die bisherige skalierungsbedingte
  Sättigung. CPT-Parameter, Gewichte und Handelsschwellen bleiben eine unkalibrierte Forschungshypothese.
  Die neue Formel belegt keine höhere Rendite oder bessere Prognose.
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
- **Validierung:** Der Kauf-und-Halten-Vergleich ist vorhanden. Untersuchungen auf separaten, bei der
  Modellentwicklung unbenutzten Testzeiträumen und eine belastbare Modellkalibrierung stehen noch aus.

Für dieses Repository ist bisher keine Open-Source-Lizenz festgelegt.
