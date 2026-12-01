# TechniSat ISIO Control – Receiver ohne Cloud steuern und Aufnahmen programmieren

[![Tests](https://github.com/Tobit-Hostmann/technisat-isio-control/actions/workflows/tests.yml/badge.svg)](https://github.com/Tobit-Hostmann/technisat-isio-control/actions/workflows/tests.yml)

**Sendung im Browser antippen – dein TechniSat-ISIO-Receiver nimmt sie auf. Ohne Cloud, als Ersatz für
die MyTechniSat- und TechniSat-CONNECT-App.**

![Demo: Programmübersicht, Sendung auswählen, Aufnahme planen, Aufnahmeliste und Fernbedienung](assets/demo.gif)

**Ausprobieren ohne Receiver** – Demo mit simuliertem Receiver und echten Programmdaten, läuft nur auf
deinem Rechner:
```bash
git clone https://github.com/Tobit-Hostmann/technisat-isio-control.git
cd technisat-isio-control
python3 -I -B demo.py        # dann http://127.0.0.1:8099/ öffnen
```

> **Kennst du das?**
> - Die **MyTechniSat-App** oder **TechniSat CONNECT** findet den Receiver nicht mehr oder meldet
>   „**Die Gegenstelle antwortet nicht**".
> - Im Receiver steht unter *Sonderfunktionen → Mobile Apps* „**Status: Fehler**".
> - **Timer/Aufnahmen per App programmieren** geht nicht mehr, auch nicht von unterwegs.
>
> Dann ist das hier für dich. Es funktioniert komplett im eigenen Heimnetz, ganz ohne TechniSat-Cloud.

TechniSat-Receiver der ISIO-Reihe ließen sich früher mit der **MyTechniSat**- bzw.
**TechniSat-CONNECT**-App programmieren – auch von unterwegs. Der dafür nötige TechniSat-Cloud-Dienst
ist nicht mehr erreichbar („Die Gegenstelle antwortet nicht", im Receiver unter
*Mobile Apps → Status: Fehler*).

Dieses Projekt ist ein kleiner Server für dein Heimnetz, der das ersetzt – **ohne Cloud**:

- 📺 **Programmübersicht** für rund 260 deutsche Sender über 5 Tage, sortiert wie dein Receiver
- ⏺ **Aufnahmen mit einem Tipp:** Sendung antippen, Vor-/Nachlauf wählen, fertig. Der Server weckt den
  Receiver rechtzeitig, schaltet um, startet die Aufnahme, beendet und speichert sie und schaltet ihn
  danach wieder in den Standby, falls er vorher aus war. Die Aufnahme landet ganz normal auf der
  Festplatte am Receiver.
- 🔁 **Sendungen hintereinander** auf demselben Sender laufen **ohne Stopp durch** (eine Datei).
  Bei einem anderen Sender wird am Sendungsende sofort umgeschaltet – ohne Lücke.
- 🗑 **Planung löschen** direkt im Programm: rot markierte Sendung erneut antippen.
- 🎮 **Fernbedienung** im Browser bzw. auf dem Handy (Ein/Aus, Ziffern, Pfeile, OK, Menü, EPG,
  Aufnahme, Stopp, Archiv, Lautstärke, **OPT**, **NAV** …) – am Computer im Look einer echten
  Fernbedienung, mit Knopf **„HbbTV"** zum Abschalten von HbbTV mit einem Klick
- 📂 **Liste der fertigen Aufnahmen** mit Datum, Länge und Größe, am Computer mit Suchfeld
- 📱 Läuft als **Web-App** auf Handy und Computer (aufs Homescreen bzw. ins Dock legbar)
- 🔒 Optional **von unterwegs** erreichbar, dann mit Passwort

Nur Python-Standardbibliothek (3.9+), keine Installation von Paketen nötig. Läuft auf jedem Rechner im
Heimnetz, der dauerhaft an ist (Raspberry Pi, Mini-PC, NAS mit Python, Home-Server …).

> Nicht von TechniSat. Inoffizielles Hobbyprojekt, Benutzung auf eigene Verantwortung.

---

## Was ist neu?

Siehe [CHANGELOG.md](CHANGELOG.md). Update: Dateien ersetzen (Ordner `data/` behalten) und den Server
neu starten.

---

## Getestet mit

- **TechniSat DIGIT ISIO S2** (Software 2.64)

Andere ISIO-Geräte mit „Mobile Apps"/Netzwerk-Fernbedienung (DIGIT ISIO S1/S3/S4, DigiCorder,
TechniCorder, TechniStar ISIO …) sollten ähnlich funktionieren – Rückmeldungen sind willkommen.

---

## Vorbereitung am Receiver

| Menü | Einstellung |
|---|---|
| Einstellungen → Sonderfunktionen → **Mobile Apps** | Fernbedienung **an**. Die Zahl bei „Kanal" ist die PIN (Standard `0000`). |
| Einstellungen → Sonderfunktionen → **UPnP** | UPnP-Server **an**, „Live-Inhalte streamen" **an**, **UPnP-Medium = deine USB-Festplatte** (sonst bleibt die Aufnahmeliste leer) |
| Einstellungen → Netzwerkeinstellungen | Am besten eine **feste IP-Adresse** (oder im Router fest zuweisen) |
| Einstellungen → Energiesparen / Standby | Ein Standby, bei dem das **Netzwerk aktiv bleibt** („Schnellstart"). Im tiefen Standby ist der Receiver nicht erreichbar. |

---

## Installation

```bash
git clone https://github.com/Tobit-Hostmann/technisat-isio-control.git
cd technisat-isio-control
python3 einrichten.py
```

Der Assistent
1. **sucht den Receiver** im Heimnetz,
2. prüft die PIN der Netzwerk-Fernbedienung,
3. speichert alles in `data/config.json`,
4. lädt die Programmdaten und **übernimmt die Programmplätze direkt vom Receiver**,
5. fragt optional nach Smart Plug und Zugriff von unterwegs,
6. zeigt, wie du den Server startest und automatisch starten lässt.

Starten:
```bash
python3 -I -B main.py
```
Dann im Browser `http://<rechner-im-heimnetz>:8080/` öffnen.

Automatisch starten (Linux/macOS, ohne root; `run.sh` startet nur, wenn er nicht schon läuft):
```bash
(crontab -l 2>/dev/null; echo "@reboot sleep 30 && $PWD/run.sh"; echo "*/5 * * * * $PWD/run.sh") | crontab -
```

Programmplätze lassen sich jederzeit neu übernehmen: Tab **Receiver** → „Programmplätze vom Receiver
übernehmen", oder einzeln über die Zahl neben dem Sendernamen ändern.

---

## Einstellungen

`data/config.json` (Vorlage: [`config.example.json`](config.example.json)). Alle Werte lassen sich auch
per Umgebungsvariable `TB_…` setzen.

| Schlüssel | Bedeutung | Standard |
|---|---|---|
| `receiver_ip` | Adresse des Receivers. Leer = beim Start im Netz suchen. | `""` |
| `rcu_pin` | PIN der Netzwerk-Fernbedienung | `"0000"` |
| `ui_port` | Port der Web-App | `8080` |
| `epg_url` | XMLTV-Quelle der Programmdaten | epgshare01 (DE) |
| `hbbtv_keys` | Tastenfolge des Knopfs „HbbTV". Liegt HbbTV im Optionsmenü deines Geräts an anderer Stelle, hier anpassen (z. B. 2× `"OPT"` statt 3×). | `["OPT","OPT","OPT","UP","OK"]` |
| `home_assistant` | optionaler Smart Plug, siehe unten | aus |
| `cloud_gateway` | optionale Cloud-Leitung, siehe unten | aus |

Alle Laufzeitdaten (Aufnahmen, Programmplätze, Programmdaten, Logs, Passwort-Hash) liegen in `data/`.

---

## Optionale Erweiterungen

Nichts davon ist für Aufnahmen nötig.

### Von unterwegs erreichbar (z. B. Cloudflare-Tunnel)
Die Web-App selbst hat keinen eingebauten Internetzugang – dafür eignet sich ein Tunnel, z. B.
**Cloudflare Tunnel** (in Home Assistant als App/Add-on „Cloudflared", Eintrag bei „Zusätzliche Hosts":
`receiver.deine-domain.de` → `http://<rechner>:8080`). Vorher ein Passwort setzen:
```bash
python3 set_password.py
```
Anfragen, die über Cloudflare kommen, brauchen dann eine Anmeldung (30 Tage gültig). **Ohne gesetztes
Passwort ist der Zugang über Cloudflare komplett gesperrt.** Im Heimnetz gibt es keine Anmeldung.
Andere Tunnel/Reverse-Proxys: Die Erkennung „von außen" basiert auf den Cloudflare-Kopfzeilen
`Cf-Connecting-Ip`/`Cf-Ray` – für andere Lösungen ggf. `tb/auth.py` anpassen.

### An/Standby-Anzeige über einen Smart Plug (Home Assistant)
Wenn der Receiver an einer Steckdose mit Leistungsmessung hängt, die in Home Assistant eingebunden ist,
zeigt die Web-App oben rechts dauerhaft „Receiver an · 10 W" bzw. „Receiver im Standby · 8 W".
```json
"home_assistant": {
  "url": "http://homeassistant.local:8123",
  "power_sensor": "sensor.receiver_steckdose_leistung",
  "threshold_watts": 8.5
}
```
Dazu in Home Assistant ein **langlebiges Zugriffstoken** anlegen (Profil → Sicherheit) und in
`data/ha_token` speichern (`chmod 600`). Die Schwelle an deinen Receiver anpassen (Leistung an vs. Standby
einmal ablesen). ⚠ Die Steckdose nie ausschalten lassen – sonst ist der Receiver stromlos.

Ohne Smart Plug funktioniert alles genauso; die Zeitsteuerung erkennt an/Standby selbst (siehe unten).

### Cloud-Leitung (nur für Bastler)
Der Receiver versucht weiterhin, `https://www.techniaccess.de/tsd_proxy/device.yaws` zu erreichen.
Mit einer DNS-Umleitung (z. B. Pi-hole: `www.techniaccess.de` → dieser Rechner) und
`"cloud_gateway": {"enabled": true}` beantwortet dieser Server diese Anfragen (Port 443/80, braucht
`tb_cert.pem`/`tb_key.pem`, siehe unten). Das hält nur die Verbindung offen – **Befehle über diesen Weg
sind nicht entschlüsselt** (der bekannte Befehlssatz steht in `tb/protocol.py`). Für die Aufnahmen wird
diese Leitung nicht gebraucht.
```bash
openssl req -x509 -newkey rsa:2048 -nodes -keyout tb_key.pem -out tb_cert.pem -days 3650 -subj "/CN=www.techniaccess.de"
```

---

## Wie es funktioniert

### Netzwerk-Fernbedienung (UDP 8090)
ISIO-Receiver haben eine eingebaute Netzwerk-Fernbedienung – dieselbe, die die TechniSat-CONNECT-App im
Heimnetz benutzt. Nachrichten sind XML-Texte mit abschließendem Null-Byte:

| Zweck | Nachricht | Antwort |
|---|---|---|
| Suche (Broadcast) | `<deviceInformationRequest/>` | `<deviceInformationResponse name="…" serial="…">` |
| Anmeldung | `<authenticationRequest pin="0000" />` | `<authenticationResponse result="SUCCESS" />` |
| Taste | `<rcuButtonRequest code="N" state="pressed" />` + `state="released"` | Echo |

Tastencodes (Auswahl): Ziffern 0–9, Ein/Aus **11**, Ton aus 12, P+ 18, P− 19, Zurück 20, EPG 23,
Info 29, ▲ 30, ▼ 31, Menü 32, ◀ 34, ▶ 35, OK 36, **OPT 41**, **Aufnahme 43**, **Stopp 50**,
Play/Pause 51, NAV 62, Archiv 65, Timer 67 – vollständig in [`tb/rcu.py`](tb/rcu.py).

### Ablauf einer Aufnahme ([`tb/scheduler.py`](tb/scheduler.py))
1. 2 Minuten vor Beginn (minus Vorlauf) prüfen, ob der Receiver an ist. Im Standby wird er durch Wählen
   des Programmplatzes geweckt (Ziffern + OK wecken ihn; die Aufnahme-Taste wird im Standby ignoriert).
   Ist er schon an, wird nichts gedrückt.
2. Zum Beginn: Programmplatz wählen, 4 s warten, **Aufnahme**.
3. Zum Ende (plus Nachlauf): **Stopp**, auf die Abfrage „verwerfen/speichern" warten, **OK** (= speichern).
   War der Receiver vorher aus, wird er wieder in den Standby geschaltet.
4. **Folgeaufnahmen:** Beginnt auf demselben Sender höchstens 10 Minuten nach dem Ende die nächste
   geplante Sendung (auch überlappend durch Vor-/Nachlauf), wird **nicht** gestoppt – die Aufnahme läuft
   durch und gehört ab dann zur nächsten. Gestoppt wird erst am Ende der letzten. Bei einem anderen Sender
   wird am echten Sendungsende der Nachlauf gekürzt, gespeichert und sofort umgeschaltet. Den Standby gibt
   es erst nach der letzten Aufnahme.

**An oder Standby?** Gerätesuche, Ports und DLNA-Status sehen in beiden Zuständen gleich aus. Verlässlich
ist: Die DLNA-Lautstärke (Port 9000) folgt den Lautstärketasten nur, wenn der Receiver an ist. Die
Zeitsteuerung tippt die Lautstärke deshalb kurz an und stellt sie sofort zurück.

### Programmplätze und Aufnahmeliste (DLNA, Port 9100)
Der Medienserver des Receivers liefert unter *Videos → TV-Liste* alle Sender in Programmplatz-Reihenfolge
(daraus werden die Plätze übernommen) und unter *Eigene TV-Aufnahmen* die Aufnahmen.

### Programmdaten
Kommen aus einer frei zugänglichen XMLTV-Quelle (Standard: epgshare01, Deutschland), nicht vom Receiver.
Regional- und Shopping-Sender fehlen dort teilweise – die lassen sich trotzdem über die Fernbedienung
ansteuern.

---

## Aufbau

```
main.py            Start (Web-App + Zeitsteuerung; --gateway für die Cloud-Leitung)
einrichten.py      Einrichtungs-Assistent
demo.py            Ausprobieren ohne Receiver (simulierter Receiver)
set_password.py    Passwort für den Zugang von außen
run.sh             Startskript für cron
config.example.json
tb/
  config.py        Einstellungen (data/config.json + TB_*)
  web.py           Web-App + JSON-API
  rcu.py           Netzwerk-Fernbedienung, Gerätesuche, An/Aus-Probe
  scheduler.py     Zeitsteuerung der Aufnahmen
  channels.py      Programmplätze vom Receiver übernehmen
  media.py         Aufnahmeliste (DLNA)
  epg.py           Programmdaten (XMLTV)
  store.py         Aufnahmen, Favoriten, Programmplätze (JSON)
  auth.py          Anmeldung für Zugriffe über Cloudflare
  ha.py            Smart-Plug-Anzeige (Home Assistant, optional)
  gateway.py, hub.py, protocol.py   Cloud-Leitung (optional) und bekannter Cloud-Befehlssatz
static/            Oberfläche (HTML/CSS/JS, Symbole, Manifest)
tests/             automatische Tests (simulierter Receiver, Medienserver, Home Assistant …)
```

Tests: `python3 -m unittest discover -s tests -t tests`

## Häufige Fragen

**Warum funktioniert die MyTechniSat-App bzw. TechniSat CONNECT nicht mehr?**
Die App spricht mit dem Receiver über einen TechniSat-Server (`techniaccess.de`). Ist der nicht
erreichbar, kann die App keine Timer mehr anlegen, und der Receiver zeigt unter *Mobile Apps* „Status:
Fehler". Am Receiver oder am Router liegt das nicht.

**Kann ich beim TechniSat ISIO noch Aufnahmen per Handy programmieren?**
Ja, mit diesem Projekt: Sendung in der Programmübersicht antippen, der Server im Heimnetz erledigt den
Rest über die Netzwerk-Fernbedienung des Receivers. Von unterwegs geht es zusätzlich über einen Tunnel
(siehe oben).

**Brauche ich dafür ein Konto, eine Cloud oder ein Abo?**
Nein. Es läuft auf einem eigenen Rechner im Heimnetz (z. B. Raspberry Pi), nur mit Python. Die
Programmdaten kommen aus einer frei zugänglichen Quelle.

**Wird am Receiver etwas verändert oder neu aufgespielt?**
Nein. Es wird nur die eingebaute Netzwerk-Fernbedienung und der Medienserver (UPnP/DLNA) benutzt,
genau wie von der Original-App.

**Kann ich zwei Sendungen gleichzeitig aufnehmen?**
Nein. Die Netzwerk-Fernbedienung startet und stoppt immer die Aufnahme des gerade sichtbaren Programms.
Deshalb lässt die App zwei gleichzeitige Sendungen auf verschiedenen Sendern gar nicht erst planen.
Sendungen direkt hintereinander gehen aber problemlos – auf demselben Sender läuft die Aufnahme einfach durch.

**Welche Receiver gehen?**
Getestet mit dem DIGIT ISIO S2. Andere ISIO-Geräte mit „Mobile Apps" sollten ähnlich funktionieren.

---

## English summary

**Control TechniSat ISIO satellite receivers without the TechniSat cloud.** The MyTechniSat /
TechniSat CONNECT apps stopped working because the TechniSat server is no longer reachable. This
small, dependency-free Python server runs in your home network and gives you an EPG (programme guide),
one-tap recording timers, a browser remote control and a list of recordings. It uses the receiver's
built-in UDP network remote (port 8090) and its DLNA media server. Tested with the TechniSat DIGIT
ISIO S2. The user interface is in German.

---

## Mitmachen

Fragen und Erfahrungen mit anderen Receivern gern in den
[Discussions](https://github.com/Tobit-Hostmann/technisat-isio-control/discussions), Fehler als
[Issue](https://github.com/Tobit-Hostmann/technisat-isio-control/issues/new/choose). Wie du Code beisteuerst,
steht in [CONTRIBUTING.md](CONTRIBUTING.md). Gute Einstiegsaufgaben sind mit
[`good first issue`](https://github.com/Tobit-Hostmann/technisat-isio-control/labels/good%20first%20issue) markiert.

## Lizenz und Rechtliches

- **Lizenz:** MIT – siehe [LICENSE](LICENSE). Freie Nutzung, Änderung und Weitergabe; ohne Gewähr.
- **Kein offizielles Produkt:** Privates, nicht-kommerzielles Hobbyprojekt, nicht mit der TechniSat Digital
  GmbH verbunden und nicht von ihr unterstützt. „TechniSat", „ISIO", „DIGIT", „MyTechniSat" und „TechniSat
  CONNECT" sind Marken ihrer Inhaber und werden nur genannt, um zu beschreiben, mit welchen Geräten das
  Projekt funktioniert.
- **Keine fremden Bestandteile:** Der Code nutzt nur die Python-Standardbibliothek und enthält keine Software,
  Firmware oder Dateien von TechniSat. Am Receiver werden nur dessen eingebaute Heimnetz-Funktionen
  (Netzwerk-Fernbedienung, UPnP/DLNA) benutzt.
- **Programmdaten:** Werden beim Betrieb aus einer frei zugänglichen XMLTV-Quelle geladen (Standard:
  epgshare01) und sind nicht Teil dieses Repositorys. Für deren Nutzung gelten die Bedingungen der Quelle;
  die Quelle ist in `data/config.json` (`epg_url`) frei wählbar.
- **Aufnahmen:** Nur für den privaten Gebrauch; es gelten die üblichen Regeln zur Privatkopie.
- **Daten:** Alles läuft im eigenen Heimnetz. Das Projekt sendet keine Nutzungsdaten irgendwohin.

## Bekannte Grenzen
- Der Server muss zur Aufnahmezeit laufen.
- Nur eine Aufnahme gleichzeitig (Folgeaufnahmen auf demselben Sender laufen durch, eine Datei).
- Ist in der Stopp-Abfrage einmal „verwerfen" vorausgewählt, würde OK die Aufnahme löschen.
- Fertige Aufnahmen sind große `.ts`-Dateien; zum Ansehen am besten am Receiver oder mit VLC.
