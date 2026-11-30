"""Eigener TechniButler-Ersatz fuer den TechniSat DIGIT ISIO S2.

Module:
  config    - Einstellungen (Ports, Pfade, EPG-Quelle)
  hub       - Zustand der Receiver (letzte Abfrage, Befehls-Warteschlange, Ereignis-Log)
  gateway   - HTTPS-Server, den der Receiver anruft (Long-Poll auf device.yaws)
  protocol  - Befehlsformat an den Receiver (noch UNBEKANNT, siehe dort)
  epg       - Programmdaten aus oeffentlicher XMLTV-Quelle
  store     - geplante Aufnahmen und Favoriten (JSON-Datei)
  web       - Oberflaeche + JSON-API (Port 8080)
"""
