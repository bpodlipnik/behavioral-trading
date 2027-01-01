# CPT Portfolio Research 0.2.0

Separates Forschungsmodul mit ausdrücklich beispielhaftem Anlegerprofil. Das bestehende
Handelssystem und die Baseline-Prüfprotokolle aus 3.5.0 bleiben unverändert. Dieses Modul erzeugt
keine Orders und ist weder eine persönliche Anlageempfehlung noch eine empirische Replikation
der Arbeiten von Thorsten Hens und Mitautoren.

## Wissenschaftlicher Bezug und eigene Entscheidungen

Die Wertfunktion gehört zur begrenzten stückweise exponentiellen Familie aus
[De Giorgi und Hens: Making Prospect Theory Fit for Finance](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=930585).
Die frei zugängliche [Working-Paper-Fassung von 2005](https://openaccess.nhh.no/nhh-xmlui/bitstream/handle/11250/163753/de%20giorgi%20enrico%201905.pdf?sequence=1&isAllowed=y)
beschreibt diese Familie. Wir parametrisieren sie neu: `x` ist die Horizont-Rendite minus Referenzrendite,
gemessen als Anteil des aktuellen Vermögens; ein Wert von `0.01` entspricht einem Prozentpunkt.

```text
v(x) = (1 - exp(-a_gain * x)) / a_gain                    für x >= 0
v(x) = -lambda * (1 - exp(a_loss * x)) / a_loss           für x < 0
```

Damit beträgt die positive Steigung am Referenzpunkt 1 und die negative Steigung `lambda`.
In der ursprünglichen Höhen-/Krümmungsdarstellung entsprechen die Höhen `1/a_gain` und
`lambda/a_loss`. Die Begrenzung ist Bestandteil der Wertfunktion; eine nachträgliche Division
durch den Gewinn-/Verlustbetrag findet nicht statt. Investitionshöhe und Ergebnisgrößen bleiben relevant.

Wahrscheinlichkeiten werden kumulativ, getrennt für Gewinne und Verluste, gewichtet:
`w(p) = p^gamma / (p^gamma + (1-p)^gamma)^(1/gamma)`.
Die Prototyp-Parameter sind Annahmen und nicht individuell geschätzt. Die illustrierten Werte
übernehmen keine empirische Kalibrierung oder Einheiten aus einem Paper.

Der Vergleich einer direkten CPT-Auswahl mit einer Beschränkung auf eine Mittelwert-Varianz-Grenze
orientiert sich an [Hens und Mayer (2017)](https://www.risk.net/journal-of-computational-finance/5363811/cumulative-prospect-theory-and-mean-variance-analysis-a-rigorous-comparison).
Hier wird nur die effiziente Grenze des endlichen eigenen Kandidatensatzes untersucht. Transaktionskosten,
Gewichtsgrenzen, Datengenerierung und Rebalancing sind explizite Festlegungen dieses Prototyps.

Die Motivation für eine spätere persönliche Kalibrierung und Sicherheitsäquivalente stammt unter anderem
aus [De Giorgi und Hens (2009)](https://businessperspectives.org/images/pdf/applications/publishing/templates/article/assets/2513/imfi_en_2009_01_Giorgi.pdf).
Ein Sicherheitsäquivalent ist hier die sichere Horizont-Rendite, deren Wertfunktion denselben Wert wie
die gewichtete Ergebnisverteilung hat. Ein höheres modelliertes Sicherheitsäquivalent ist kein Nachweis
einer höheren späteren Rendite.

## Beispiel starten

Vom Repository-Hauptordner aus, mit den bereits installierten NumPy-/pandas-Abhängigkeiten:

```bash
python research/cpt_portfolio.py --profile research/profiles/illustrative.json --demo
```

Oder separat installieren:

```bash
python -m pip install ./research
cpt-portfolio --profile research/profiles/illustrative.json --demo
```

Das installierte Paket enthält das Modul; die Profilbeispiele liegen im Repository. `--version`
zeigt die eigene Forschungsmodul-Version 0.2.0. Die Version des bisherigen Handelssystems bleibt 3.5.0.

## Lokaler Portfolioimport und Datenqualität

Ab 0.2.0 unterstützt das separate Modul `portfolio_data.py` beliebig viele Positionen plus Cash.
Dies erweitert **ausschließlich den Import**, nicht die weiterhin auf vier Risikoanlagen begrenzte
CPT-Suche. Weder der Import noch ein Qualitätsbericht ruft den Optimierer auf. Das Forschungsprofil
wird nicht geändert. Ein Wertvergleich mit Anschaffungskosten ist keine historische Depotrendite.

Die Eingabe enthält den bestätigten Stichtag, Basiswährung, Cash und je Position Name, ISIN,
Stückzahl, Positionswert und Bewertungswährung. `unit_price`, `average_cost` und `purchase_cost`
sind optional. Geldwerte und Stückzahlen vorzugsweise als Dezimalstrings angeben, damit die
angezeigte Genauigkeit erhalten bleibt. Die gemeldeten Positionswerte bleiben maßgeblich;
Rundungsabweichungen werden ausgewiesen, nicht durch Neuberechnung überschrieben.
Negative Bestände, Hebel, Leerverkäufe, automatische Währungsumrechnung und mehrere Lose
derselben ISIN werden nicht unterstützt. Mehrere Lose vorher explizit aggregieren.

```bash
# Das Beispiel enthält erfundene Beträge und keine persönlichen Bestände.
python research/portfolio_data.py --portfolio-json research/examples/portfolio.example.json

# Eigene Eingabe lokal unter private/ ablegen; dieser Ordner und output/ sind gitignoriert.
python research/portfolio_data.py --portfolio-json private/portfolio.json \
  --sources-json private/sources.json --profile research/profiles/illustrative.json

# Nur ausdrücklich zugeordnete Yahoo-Symbole abrufen; ohne --download kein Netzzugriff.
python -m pip install './research[market-data]'
portfolio-data --portfolio-json private/portfolio.json --sources-json private/sources.json \
  --download --start 2020-01-01 --profile research/profiles/illustrative.json
```

Quellen werden je ISIN ausdrücklich zugeordnet: Börsensymbol, Handelsplatz, Währung, Anbieter,
Quellenlink, Nachweis der ISIN-Zuordnung, Kursart und Kennzeichnung als Haupt- oder Vergleichsquelle.
Siehe `examples/sources.example.json`. Es gibt keine automatische Tickersuche, Titelersetzung,
Auswahl einer besser aussehenden Historie oder Verbindung mehrerer Notierungen. Der Download
übermittelt nur die konfigurierten öffentlichen Börsensymbole; Stückzahlen, Depotwerte und Cash
gehen nicht an den Kursanbieter. Die beim Abruf gemeldete Währung muss mit der Zuordnung übereinstimmen.
Ein EUR-Kurs bedeutet keine Absicherung gegen wirtschaftliche Fremdwährungsrisiken.

Eine lokale Historie hat diese Form; `history_file` wird relativ zum Quellenverzeichnis aufgelöst:

```json
{
  "schema_version": 1,
  "isin": "US0378331005",
  "symbol": "APC.DE",
  "currency": "EUR",
  "provider": "yahoo",
  "price_kind": "market_close",
  "currency_evidence": "provider_metadata",
  "observations": [
    {"date": "2026-12-29", "close": 100.0, "adjusted_close": 100.0, "volume": 1000},
    {"date": "2026-12-30", "close": 101.0, "adjusted_close": 101.0, "volume": 1200}
  ]
}
```

Diese Zahlen sind **synthetisch**. Kursfelder sind Zahlen oder `null`; fehlende bereinigte Kurse
werden nicht durch Rohkurse ersetzt. Die tatsächliche Herkunft gehört in `provider`, `source_url`,
`identity_source`, optional `retrieved_at` und `notes`. `currency_evidence=provider_metadata` darf
nur verwendet werden, wenn die Anbieterantwort die angegebene Währung ausdrücklich bestätigt.
Auch Metadaten garantieren keine korrekte ISIN-Zuordnung oder durchgehend richtige Kapitalmaßnahmen.
Andere Anbieter können mit demselben lokalen Format als zweite Quelle hinzugefügt werden.

Geprüft werden doppelte/unsortierte Tagesdaten, fehlende oder nichtpositive Kurse, fehlende bereinigte
Kurse, mindestens zehn unveränderte Schlusskursübergänge, bereinigte Sprünge über 30 %,
fehlende/Nullvolumina und auffällige zeitliche Lücken. Die Grenzen sind offengelegte technische
Prüfregeln, keine automatische Fehlerdiagnose: Ein echter Kurssprung braucht ebenfalls eine
unabhängige Prüfung. Künftige Beobachtungen nach dem Depotstichtag werden aus der Auswertung
ausgeschlossen und gezählt. Anbieterfehler werden als ungeklärte Verfügbarkeit behandelt.

Der Gegenvergleich erfolgt ausschließlich für dieselbe ISIN und Währung. Ein zweites Symbol beim
gleichen Anbieter gilt nicht als unabhängige Quelle. NAV und Börsenschlusskurs bleiben getrennt;
abweichende Handelsplätze/Schlusszeiten werden vermerkt. Unterschiede über 2 % sind ein
Diagnosehinweis. Auch Übereinstimmung in einem kurzen Überlappungsfenster gibt eine frühere
Historie nicht frei. Es gibt keine automatische Reparatur, Interpolation, Fortschreibung oder
Umstellung der Hauptquelle.

Ausgaben: `portfolio_normalized.json`, `data_quality_report.json` und `data_quality_report.txt` unter
`output/portfolio_data/`; heruntergeladene Historien werden dort nachvollziehbar gespeichert.
Die gemeinsame Abdeckung nutzt die Vereinigung beobachteter Kurstage ohne Preisauffüllung;
sie ersetzt keinen geprüften Börsenkalender. Ein optional übergebenes Profil dient nur zum
Vergleich der benötigten Historienlänge. Die Standardannahmen benötigen 1513 Renditezeilen
beziehungsweise 1514 Kurspunkte. Eine vorhandene Reihe ist keine Freigabe für eine Optimierung.

Die Demonstration verwendet ausschließlich synthetische Daten mit festem Seed 1729 und drei
generischen Risikoanlagen. Sie wird nicht auf gute Ergebnisse abgestimmt. Es werden keine Markt-
oder Fundamentaldaten abgefragt und keine Zugangsdaten benötigt.

## Forschungsprofil

Alle Felder in `profiles/illustrative.json` sind explizit. Das Beispiel nimmt unter anderem an:

- 63 Sitzungen Anlagehorizont und Rebalancing-Abstand; 252 Sitzungen pro Jahr.
- 1260 vorangehende Sitzungen zur Schätzung, also zwanzig nicht überlappende gemeinsame Horizontszenarien.
- Je 2 % angenommene jährliche Referenz- und Cashrendite; dies sind keine aktuellen Marktzinsangaben.
- Verlustaversion 2.25, beide Krümmungen 4.0 und Wahrscheinlichkeitsparameter 0.65.
- Kein Hebel und keine Leerverkäufe, maximal 60 % je Risikoanlage bei Rebalancing, Cash ohne obere Grenze.
- Ein Gewichtsgitter in Zehn-Prozent-Schritten und zehn Basispunkte proportionale Kosten je gehandeltem Risikoanlage-Volumen.

`profile_type` muss `illustrative` oder `user_supplied_uncalibrated` sein. Auch selbst eingetragene
Werte gelten nicht automatisch als persönlich kalibriert. Eine belastbare Erhebung individueller
Präferenzen ist ein gesonderter Arbeitsschritt. Cash darf eine bevorzugte Lösung sein; sie wird
nicht ausgeschlossen, um im Rückblick höhere Renditen zu erzielen.

## Eigene Daten

```bash
python research/cpt_portfolio.py --profile research/profiles/illustrative.json \
  --returns-csv returns.csv --input-currency EUR --output-dir output/portfolio_study
```

CSV-Format: `Date` gefolgt von ein bis vier Risikoanlage-Spalten. Werte sind vollständige tägliche
einfache **Gesamtrenditen** als Dezimalzahlen, einschließlich Ausschüttungen, bereits in derselben
Basiswährung. Beispiel: `0.01` bedeutet +1 %. Keine NaN-Werte, doppelten Spalten/Datumswerte oder
unsortierten Zeitreihen. Tagesrenditen müssen größer als −100 % sein. `CASH` ist reserviert.

`--input-currency` muss ausdrücklich mit der Profilwährung übereinstimmen. Das ist eine Deklaration,
keine automatische Prüfung der Datenherkunft. Das Programm führt keine Währungsumrechnung durch.
USD- und EUR-Renditen dürfen nicht ohne vorherige Umrechnung zusammengeführt werden. Die Auswahl
und vollständige Historie des Anlageuniversums, Handelbarkeit und mögliche Survivorship-Verzerrung
müssen beim Aufbau echter Daten gesondert geprüft werden.

## Szenarien, Auswahl und Kosten

Je Entscheidung werden nur die zuvor verfügbaren `lookback_sessions` verwendet. Alle Anlagen nutzen
dieselben historischen Blöcke; ihre gemeinsame Bewegung bleibt dadurch erhalten. Jeder Block wird
pro Anlage zum Horizontertrag aufgezinst. Cash erhält den angenommenen konstanten Satz. Eine anfängliche
Gewichtskombination wird innerhalb des Horizonts gehalten. Es gibt keine Normalverteilungsannahme.

Der vollständige zulässige endliche Gitter-Kandidatensatz wird um Cash und eine feste begrenzte
Gleichverteilung ergänzt. Bei zu vielen Gitterpunkten wird abgebrochen, nicht still zufällig gesucht.
Verglichen werden:

1. Höchster CPT-Wert im gesamten Kandidatensatz.
2. Höchster CPT-Wert auf dessen empirischer Mittelwert-Varianz-Grenze.
3. Begrenzte Gleichverteilung: zunächst gleiche Anteile für Risikoanlagen und Cash, bei Bedarf mehr Cash zur Einhaltung der Grenzen.
4. Cash allein.

Es wird kein kontinuierliches Globaloptimum behauptet. Gewichtsgrenzen gelten bei der Ausführung;
zwischen Rebalancings dürfen Gewichte durch Wertänderungen driften. Bei praktisch gleichen CPT-Werten
entscheiden geringere Kosten, höherer Cashanteil und danach eine feste Gewichtsreihenfolge.

Kosten werden nur auf Käufe/Verkäufe der Risikoanlagen erhoben; eine Cash-Gegenbuchung ist keine
zweite gebührenpflichtige Transaktion. Der verbleibende Vermögensanteil `k` wird selbstfinanzierend
aus `k + Kostensatz * Summe(|k * Zielgewicht - bisheriges Gewicht|) = 1` bestimmt. Dies umfasst
Ein- und Ausstieg sowie Umschichtungen. Liquidität, Markteinfluss und veränderliche Spreads sind nicht modelliert.

## Zeitliche Prüfung und Ergebnisse

Entscheidung am Schlusskurs `t`, Ausführung erst am Schlusskurs `t+1`; die neuen Gewichte verdienen
erst die Rendite ab `t+2`. So wird keine unbekannte Eröffnung aus reinen Schlusskursrenditen erfunden.
Geschätzte Kosten verwenden die bei `t` bekannten Gewichte, tatsächliche Kosten die bis `t+1`
gedrifteten Gewichte. Alle Strategien starten mit demselben Kapital in Cash. Jede führt ihre eigene
Positions- und Kostenhistorie fort; zwischen Prüfperioden wird das Vermögen nicht zurückgesetzt.

Berichtet werden nur vollständig abgeschlossene Horizonte. Ein unvollständiger Rest wird ausdrücklich
ausgewiesen. Die erste gemeinsame Verzögerungssitzung und alle tatsächlichen Kosten sind in der
täglichen Vermögenskurve enthalten. Schlusspositionen werden ohne erfundene Schlussliquidation bewertet.
Die Horizont-Erträge enthalten jeweils die Kosten der zugehörigen Umschichtung; sie lassen sich mit
der täglichen Vermögensrechnung abgleichen.

Ausgaben: tägliche Vermögenskurven, Entscheidungen mit Gewichten und geschätzten/tatsächlichen Kosten,
vollständige Prüfperioden, Kennzahlenvergleich, aktueller Kandidatenvergleich, Metadaten und Textbericht.
Bei der Demo wird zusätzlich die synthetische Datenreihe gespeichert. Aktuelle Forschungsgewichte
werden separat aus der jüngsten Historie unter der Annahme eines neuen Cash-Portfolios berechnet;
sie berücksichtigen keine tatsächlichen persönlichen Positionen und ändern keine früheren Prüfergebnisse.

Rendite, Drawdown, Cash-bereinigte Sharpe, Horizont-Sicherheitsäquivalent, Zielverfehlungsquote,
Verlustwahrscheinlichkeit und schlechteste 5 % der Horizonterträge werden getrennt ausgewiesen.
Ein größerer Kandidatensatz kann im Schätzfenster konstruktionsbedingt keinen niedrigeren maximalen
CPT-Wert liefern als dessen eingeschränkte Grenze. Das ist kein empirischer Erfolgsnachweis.
Mit zwanzig historischen Szenarien sind besonders seltene Risiken sehr unsicher geschätzt.

Der Prototyp beansprucht keine unabhängige Prognosevalidierung. Das vorab gewählte Forschungsprofil
wird nicht anhand späterer Prüfergebnisse angepasst. Ergebnisse mit synthetischen Daten belegen die
technische Funktionsweise, keine Kapitalmarkt-Rendite. Eine spätere Studie mit echter gemeinsamer
Basiswährung, festem Anlageuniversum, Präferenz-Erhebung und eigenem vorab gespeicherten Prüfprotokoll
ist noch erforderlich. Die bestehenden 3.5.0-Protokolle gelten weiterhin ausschließlich für ihr ursprüngliches Handelssystem.
