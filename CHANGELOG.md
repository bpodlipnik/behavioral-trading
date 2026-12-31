# Changelog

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
