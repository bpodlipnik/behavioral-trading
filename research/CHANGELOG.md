# CPT Portfolio Research

## [0.2.0] – Portfolioimport und Datenprüfung

- Separater lokaler Import beliebig vieler Positionen plus Cash mit ISIN-, Währungs-, Stichtags- und Dezimalprüfung.
- Gemeldete Positionswerte bleiben maßgeblich; Rundungsabweichungen und fehlende Kostenbasis sind sichtbar.
- Explizites Quellenverzeichnis, optionale Yahoo-Abfrage und lokales Format für unabhängige Vergleichsquellen.
- Prüfregeln für Lücken, Duplikate, lange konstante Kurse, Sprünge, fehlende bereinigte Kurse und Volumina.
- Keine stillen Reparaturen, Währungsumrechnungen, Titelersetzungen oder verbundenen Historien.
- Haupt- und Vergleichsquellen werden getrennt ausgewertet; derselbe Anbieter gilt nicht als unabhängig.
- Private Eingaben und Ausgaben sind gitignoriert; öffentliche Beispiele und Tests enthalten erfundene Bestände.
- CPT-Auswahlregeln, Vier-Anlagen-Grenze, Forschungsprofil und Handelssystem 3.5.0 bleiben unverändert.

## [0.1.0] – Forschungsentwurf

- Eigenständiges Modul; die Handelssysteme und eingefrorenen Baseline-Protokolle aus 3.5.0 werden nicht geändert.
- Explizites, nicht persönlich kalibriertes Profil mit Anlagehorizont, Referenz, Cashannahme und Verhaltensparametern.
- Begrenzte exponentielle Wertfunktion aus der Modellfamilie von De Giorgi/Hens, neu parametrisiert auf Renditeanteile.
- Gemeinsame historische Horizontszenarien mehrerer Anlagen; keine Normalverteilungsannahme.
- Vollständige Suche im angegebenen endlichen Gewichtsgitter plus festen Vergleichsgewichten; kein kontinuierliches Globaloptimum behauptet.
- Vergleich mit CPT auf der empirischen Mittelwert-Varianz-Grenze, begrenzter Gleichverteilung und Cash.
- Selbstfinanzierende proportionale Handelskosten; Entscheidungen und Ausführung um eine Sitzung getrennt.
- Sicherheitsäquivalent, Zielverfehlungsquote, Verlustrisiko, Kosten und Rendite separat ausgewiesen.
- Reproduzierbare synthetische Demonstration; keine empirische Replikation oder Prognosebestätigung.
