# Changelog

## [3.5.0] – vorbereitet, noch nicht veröffentlicht

- Optionale chronologische Rückprüfung: mehrere aufeinanderfolgende Fenster und ein separater letzter Holdout, ohne Parametersuche.
- Einheitliche Regeln, Kosten, Indikator-Historie und Benchmarks; Rücksetzung je Prüffenster ausdrücklich ausgewiesen, keine Verkettung zu einer Gesamtstrategie.
- Historische Prüfergebnisse, tägliche Einzelkurven und Methodik-Metadaten als zusätzliche Dateien; bereits betrachtete Historie bleibt als retrospektiv gekennzeichnet.
- Lokales prospektives Prüfprotokoll mit festem Zeitraum, Regeln, Code-Fingerabdrücken und eingefrorener Kurshistorie.
- Protokoll-Auswertung ausschließlich auf Sitzungen nach dem UTC-Erstellungstag; keine Zwischen-Performance und kein Verschieben des Prüfendes.
- Prüfprotokolle werden nicht überschrieben; abweichende Regeln, beschädigte Dateien und revidierte historische Kurse werden abgewiesen.
- Kein neuer unabhängiger Prognosenachweis und keine automatisch bestätigte Vorregistrierung; tatsächliche neue Kurse müssen erst eintreffen.

## [3.4.0] – 2026-12-31

- CPT-Score als normierter gewichteter Gewinn-/Verlustsaldo statt Standardabweichungsdivision und hartem Abschneiden.
- Vollständiges kausales 126-Renditen-Fenster einschließlich aktuellem Schlusskurs; Rohwerte und Beiträge bleiben prüfbar.
- Gemeinsamer Backtest-Zeitraum nach vollständiger SMA200-/CPT-Anlaufphase; mindestens 201 gültige Kurstage erforderlich.
- Kaufen-und-Halten-Benchmark mit identischer erster Ausführung, Kostenbasis und Schlussbewertung; ohne Drawdown-Abschaltung.
- Investitionsquote, Ein-/Ausstiege, abgeschlossene Trades, offene Schlussposition sowie Auslöse-/Ausstiegsdatum einer Abschaltung.
- Risiko-Kennzahlen ohne künstliche Nullrendite des Startkapital-Ankers; unzureichende Stichproben ausdrücklich als nicht schätzbar behandelt.
- Fehlende Fundamentalkennzahlen und Datenabdeckung explizit ausgewiesen, ohne vorhandene Beiträge hochzurechnen.
- Snapshot-Hybridscore klar vom historischen Vergleich getrennt und nur für die jüngste CSV-Zeile berechnet.
- Drei Vergleichskurven, zusätzliche Benchmark-CSV und erweiterte Laufmetadaten.
- Tests für die neue Normalisierung, zeitliche Kausalität, Anlaufphase, Benchmark und Diagnosekennzahlen.
- Keine Optimierung der Gewichte/Schwellen auf historische Beispielrenditen; Prognosevalidierung und historische Fundamentaldaten bleiben offen.

## [3.3.0] – 2026-12-31

- Eigenständiges Projekt mit `behavioral_trading.py` als dauerhaftem Dateinamen.
- Ticker wird explizit per Kommandozeile oder JSON-Konfiguration gewählt.
- Fester Einstiegskurs, feste Stückzahlen und Amazon-spezifische Laufzeitwerte entfernt.
- Optionale persönliche Gewinn-/Verlustrechnung und konfigurierbare Kurswährung.
- Tickerbezogene Ausgabeordner, Dateinamen, Diagramme und Berichtsüberschriften.
- Allgemeine `BT_SMTP_*`-/`BT_EMAIL_*`-Variablen; E-Mail-Versand ausdrücklich aktivieren.
- Installierbarer Kommandozeilenaufruf, Regressionstests und GitHub Actions.
- Zentrale Versionsnummer, Versionsanzeige und Werkzeug für fortlaufende Versionsschritte.
- Bekannte CPT-Sättigung dokumentiert; Modellberechnung gegenüber der korrigierten Vorgängerversion unverändert.

## [3.2] – Vorgängerversion

- Übernommene Korrekturen: RSI-Grenzfälle, CPT-Entscheidungsgewichte, zeitlich korrekter Drawdown-Ausstieg,
  Eröffnungskurs-Ausführung, Fundamentalvergleiche und Eingabevalidierung.
- Die Vorgängerversion war ein instrumentspezifisches Skript. Dieses Repository beginnt mit Version 3.3.0.
