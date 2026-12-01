# Änderungen

Alle nennenswerten Änderungen an diesem Projekt. Versionen folgen [Semantic Versioning](https://semver.org/lang/de/).

## [1.2.0] – 2026-12-01

### Neu
- **Demo ohne Receiver:** `python3 -I -B demo.py` startet die Web-App mit einem simulierten Receiver
  (Fernbedienung, Lautstärke-Abfrage, Medienserver mit Beispiel-Aufnahmen) und echten Programmdaten.
  Daten landen in `data/demo/`, die echte Einrichtung bleibt unberührt.
- Demo-GIF im README.
- Anleitung zum Mitmachen (`CONTRIBUTING.md`), Vorlagen für Fehlermeldungen, Receiver-Rückmeldungen,
  Ideen und Pull Requests; Discussions für Fragen.

### Geändert
- Projekt heißt jetzt **technisat-isio-control** (vorher `isio-receiver`; die alte Adresse leitet weiter).
- README: Abschnitt „Lizenz und Rechtliches", Einzeiler zu Beginn.

## [1.1.0] – 2026-11-30

### Neu
- **Folgeaufnahmen laufen durch:** Zwei Sendungen direkt hintereinander auf demselben Sender werden nicht
  gestoppt und neu gestartet, die Aufnahme läuft weiter.
- **Anderer Sender direkt danach:** Der Nachlauf der ersten Sendung wird gekürzt und sofort umgeschaltet.
- **Planung löschen** direkt im Detailfenster bzw. durch erneutes Antippen der rot markierten Sendung.
- **Neue Tasten:** OPT (Optionsmenü), NAV (Navigator) und **HbbTV** (schaltet HbbTV über das Optionsmenü aus).
- **Neue Computer-Ansicht:** Aufnahmen zweispaltig mit Suchfeld, Fernbedienung im Look eines echten Geräts.

### Geändert
- **Keine Doppelbelegung:** Zwei Sendungen zur selben Zeit auf verschiedenen Sendern lassen sich nicht mehr
  planen (der Receiver nimmt über die Fernbedienung nur eine auf).

## [1.0.0] – 2026-11-30

Erste öffentliche Version.

- Programmübersicht für rund 260 deutsche Sender über 5 Tage, sortiert wie der Receiver.
- Aufnahmen mit einem Tipp: Receiver wecken, umschalten, aufnehmen, speichern, zurück in den Standby.
- Fernbedienung im Browser bzw. auf dem Handy.
- Liste der fertigen Aufnahmen von der Receiver-Festplatte.
- Einrichtungs-Assistent: findet den Receiver und übernimmt die Programmplätze.
- Optional: Zugriff von unterwegs mit Passwort, An/Standby-Anzeige über einen Smart Plug in Home Assistant.

[1.2.0]: https://github.com/Tobit-Hostmann/technisat-isio-control/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/Tobit-Hostmann/technisat-isio-control/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Tobit-Hostmann/technisat-isio-control/releases/tag/v1.0.0
