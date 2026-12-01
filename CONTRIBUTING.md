# Mitmachen

Danke, dass du helfen willst! Das Projekt ist klein und soll es bleiben: **nur Python-Standardbibliothek**,
keine Build-Schritte, läuft auf einem Raspberry Pi.

*English is welcome too – issues and pull requests may be written in English.*

## Wobei Hilfe am meisten bringt

1. **Andere Receiver testen.** Getestet ist nur der DIGIT ISIO S2. Wenn du ein anderes ISIO-Gerät hast,
   eröffne ein Issue mit der Vorlage **„Receiver-Modell melden"** – auch wenn alles funktioniert.
2. **Fehler melden** mit der Vorlage **„Fehler melden"** (mit Auszug aus `data/ereignisse.log`).
3. **Einstiegsaufgaben:** Issues mit dem Label
   [`good first issue`](https://github.com/Tobit-Hostmann/technisat-isio-control/labels/good%20first%20issue).

Fragen und Ideen gehören in die
[Discussions](https://github.com/Tobit-Hostmann/technisat-isio-control/discussions).

## Entwickeln

```bash
git clone https://github.com/Tobit-Hostmann/technisat-isio-control.git
cd technisat-isio-control
python3 -I -B demo.py                                    # Oberfläche mit simuliertem Receiver
python3 -I -B -m unittest discover -s tests -t tests     # alle Tests
```

Du brauchst **keinen echten Receiver**: `demo.py` und die Tests simulieren Fernbedienung (UDP 8090),
Lautstärke-Abfrage (DLNA 9000) und Medienserver (DLNA 9100).

Aufbau in Kürze (Details im [README](README.md#aufbau)):

| Datei | Zuständig für |
|---|---|
| `tb/rcu.py` | Netzwerk-Fernbedienung, Tastencodes, An/Standby-Erkennung |
| `tb/scheduler.py` | Zeitsteuerung der Aufnahmen |
| `tb/web.py`, `static/` | Web-App und JSON-API |
| `tb/epg.py`, `tb/channels.py` | Programmdaten und Programmplätze |
| `tb/media.py` | Liste der fertigen Aufnahmen |

## Regeln für Pull Requests

- **Keine externen Pakete.** Alles muss mit der Python-Standardbibliothek ab 3.9 laufen.
- **Tests:** Neue Logik bekommt einen Test, und `python3 -I -B -m unittest discover -s tests -t tests`
  muss grün sein. GitHub prüft das bei jedem Pull Request automatisch (Python 3.9, 3.11, 3.13).
- **Oberfläche:** Bitte nur gezielte Änderungen – bestehende Ansichten nicht umbauen, ohne es vorher in
  einem Issue abzusprechen. Handy und Computer prüfen.
- **Am Receiver vorsichtig:** Code, der Tasten drückt, darf den Receiver nie versehentlich ausschalten
  oder Aufnahmen verwerfen. Änderungen an `tb/scheduler.py` bitte am echten Gerät testen und das im PR
  beschreiben.
- **Keine persönlichen Daten** in Commits (IP-Adressen, Seriennummern, Tokens, Passwörter).
- Kleine, thematisch saubere Commits; Commit-Nachrichten gern auf Deutsch oder Englisch.

## Verhaltensregeln

Freundlich und sachlich bleiben. Wer andere beleidigt oder belästigt, wird ausgeschlossen.

## Lizenz

Mit einem Pull Request stimmst du zu, dass dein Beitrag unter der [MIT-Lizenz](LICENSE) des Projekts
veröffentlicht wird.
