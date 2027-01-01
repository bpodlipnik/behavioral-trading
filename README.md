# Behavioral Trading

Eine getrennte, nicht persönlich kalibrierte Portfoliovariante befindet sich unter
[`research/`](research/README.md). Sie untersucht explizite CPT-Präferenzen und Portfoliogewichte;
das bestehende Handelssystem und seine Prüfprotokolle werden dadurch nicht verändert.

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
| `--validate` | Chronologische Rückprüfung zusätzlich ausgeben | aus |
| `--holdout-sessions` | Länge des letzten oder zukünftigen Prüfzeitraums | `252` |
| `--fold-sessions` | Länge jedes früheren Prüffensters | `126` |
| `--min-history-sessions` | Mindesthistorie nach Indikator-Anlaufphase vor erstem Prüffenster | `252` |
| `--freeze-validation` | Künftiges Prüfprotokoll samt Historie speichern | aus |
| `--evaluate-validation` | Gespeichertes Protokoll auf später hinzugekommene Kurse anwenden | keines |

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

## Zeitlich getrennte Prüfung ab 3.5.0

### Historische Rückprüfung

```bash
python behavioral_trading.py --ticker SAP.DE --currency EUR --validate
```

Die letzten 252 auswertbaren Sitzungen werden als letzter Holdout abgegrenzt. Im davorliegenden
Zeitraum folgen mindestens zwei nicht überlappende Prüffenster mit je 126 Sitzungen aufeinander.
Vor dem ersten Fenster liegen mindestens 252 bereits auswertbare Sitzungen; zusätzlich muss die
SMA200-/CPT-Anlaufphase vollständig sein. Mit diesen Standards werden mindestens 956 gültige
Kurstage benötigt. Zu kurze Historien werden abgewiesen; Fenster werden nicht automatisch verkürzt.
Fensterlängen vor einer Untersuchung festlegen, nicht nach Betrachtung der Ergebnisse optimieren.

Die Historie wächst von Fenster zu Fenster. Sie wird ausschließlich für kausale Indikatoren benötigt;
das aktuelle Modell trainiert keine Parameter und sucht keine Gewinnerstrategie aus. Technik,
Technik+CPT und Kaufen und Halten verwenden in jedem Fenster denselben Anker, dieselben Kosten
und dieselbe Schlussbewertung. Geteilte Anker-Schlusskurse überlappen sich, Renditeintervalle nicht.

**Jedes Fenster startet mit eigenem Kapital, ohne Position und ohne frühere Drawdown-Abschaltung.**
Die Ergebnisse sind getrennte Stabilitätsprüfungen, keine ununterbrochen handelbare Gesamtstrategie.
Sie werden nicht verkettet. Berichtet werden die einzelnen Ergebnisse und die mediane Differenz
zu Kaufen und Halten über gleich lange frühere Prüffenster. Der letzte Holdout geht nicht in diese
Fenster-Zusammenfassung ein. Ein höherer Ertrag ist kein statistischer Signifikanznachweis.

`--validate` ergänzt vier Dateien: `*_validation_periods.csv`, `*_validation_curves.csv`,
`*_validation_metadata.json` und `*_validation_report.txt`. Die täglichen Kurven tragen Phase,
Fensternummer und Strategie. Der normale Bericht enthält die Zusammenfassung; ohne `--validate`
bleibt es bei den zwölf üblichen Dateien.

**Bereits betrachtete Historie wird dadurch nicht nachträglich zu unbenutzten Daten.** Deshalb
kennzeichnet das Programm jeden solchen Lauf als retrospektive chronologische Rückprüfung und
setzt `independent_unseen_data_verified` auf `false`. Zufälliges Mischen historischer Sitzungen
und Parameterwahl anhand des letzten Holdouts sind nicht Bestandteil dieser Prüfung.

Methodischer Hintergrund: [Zeitliche Trennung in TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)
und [Vermeidung von Data Leakage](https://scikit-learn.org/stable/common_pitfalls.html#data-leakage).
Die Implementierung nutzt die vorhandenen Regeln direkt und benötigt kein scikit-learn.

### Protokoll für künftig eintreffende Daten

```bash
python behavioral_trading.py --ticker SAP.DE --freeze-validation
python behavioral_trading.py --ticker SAP.DE --evaluate-validation output/sap.de/sap.de_validation_protocol.json
```

Die drei Prüfmodi werden getrennt aufgerufen. `--freeze-validation` speichert ein neues JSON-Protokoll
und die zugehörige OHLCV-Historie im Ausgabeordner. Bereits vorhandene Protokolle werden nicht
überschrieben; für ein neues Experiment ein neues `--output-dir` wählen. Der aktuelle UTC-Kalendertag
wird nicht in die eingefrorene Historie aufgenommen, weil seine Tageskerze noch unvollständig sein kann.
Der spätere Prüfzeitraum umfasst genau die ersten festgelegten Sitzungen **nach** dem UTC-Erstellungstag,
standardmäßig 252. Zwischenzeitlich entstandene frühere Kurse dürfen als Indikator-Kontext dienen.

Festgeschrieben werden Instrument, Transaktionskosten, Drawdown-Regel, Modellversion, Fingerabdrücke
der beiden Programmdateien sowie der ursprünglichen Kurshistorie und der Vergleich Technik+CPT minus
Kaufen und Halten. Die Code-Fingerabdrücke halten auch die fest codierten Gewichte und Schwellen fest.
Bei der späteren Auswertung bestimmt das Protokoll die Länge; eine andere CLI-Fensterlänge verlängert
die Prüfung nicht. Beobachtungen nach dem festen Ende gehen nicht in Indikatoren oder Ergebnisse ein.

Solange der gesamte Zeitraum fehlt, gibt es nur einen Statusbericht mit Sitzungszahl und **keine
Zwischen-Performance**. Sobald er vollständig ist, entstehen ein Ergebnisbericht, JSON-Metadaten
und die täglichen Vergleichskurven. Die Dateinamen enthalten die Protokollkennung und den Status
`pending` oder `complete`. Diese Modi erzeugen keinen Fundamental-Snapshot, keine Monte-Carlo-
Prognose und keine E-Mail; sie ändern keine Strategieparameter und führen keine Orders aus.

Die neue Kursabfrage muss bis zum eingefrorenen Stichtag zurückreichen. Überlappende Kurse werden
auf unveränderte Werte geprüft, abgesehen von numerischer Rundung. **Rückwirkend angepasste Kurse**,
etwa nach Kapitalmaßnahmen oder Anpassungen des Datenanbieters, führen zum Abbruch. Alte und neu
skalierte Kurse werden nicht still gemischt. Für längere verlässliche Untersuchungen werden daher
geeignete archivierte, zeitpunktbezogene Kursdaten benötigt. Nach einer Regel- oder Codeänderung
ist ein neues Experiment nötig; die ursprüngliche Modellversion kann über Git wiederhergestellt werden.

Ein lokaler Erstellungszeitpunkt und Prüfsummen sind **keine unabhängig bestätigte Vorregistrierung**.
Das Protokoll prüft Konsistenz und verhindert unbeabsichtigte Änderungen; es bestätigt weder einen
vertrauenswürdigen externen Zeitstempel noch, welche Daten Forschende außerhalb des Programms
gesehen haben. Auch ein abgeschlossener Vergleich beweist für sich genommen keine Prognosefähigkeit.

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
Version 3.3.0 begann das allgemeine Projekt, 3.4.0 überarbeitete CPT und 3.5.0 ergänzt zeitlich getrennte Prüfungen.

```bash
python tools/bump_version.py patch  # 3.5.0 -> 3.5.1
# Alternativ: minor oder major
```

Danach den neuen Eintrag in `CHANGELOG.md` ergänzen, Tests ausführen, die Änderung committen
und einen passenden Tag wie `v3.5.1` setzen. Das Versionswerkzeug verändert nur die Versionsnummer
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
- **Validierung:** Chronologische Rückprüfungen und ein lokales künftiges Prüfprotokoll sind vorhanden.
  Die bisher betrachtete Historie bleibt bekannte Forschungsdaten. Ein tatsächlich neuer vollständiger
  Prüfzeitraum, eine unabhängig bestätigte Vorregistrierung und belastbare Modellkalibrierung stehen aus.

Für dieses Repository ist bisher keine Open-Source-Lizenz festgelegt.

## Separater Portfolioimport

Das Forschungsmodul [Portfolio Data 0.2.0](research/README.md#lokaler-portfolioimport-und-datenqualität)
importiert mehrere Positionen plus Cash und prüft Datenqualität und Quellenzuordnung.
Es erzeugt keine Orders oder Optimierungsergebnisse. Persönliche Dateien gehören unter `private/`
und `output/`; beide Ordner sind gitignoriert. Handelssystem und Forschungsprofil bleiben unverändert.
