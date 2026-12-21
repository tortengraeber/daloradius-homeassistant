# Changelog

## 1.0.1 – 2026-12-21

### Behoben
- **Verbrauch heute war zu hoch** bei Verbindungen, die über Mitternacht laufen (z. B. Apple TV):
  Es wurde das gesamte Volumen seit Verbindungsbeginn gezählt. Die API merkt sich jetzt den
  Zählerstand zu Tagesbeginn (`/var/lib/radius-api/tageszaehler.json`) und zählt nur die Differenz.
- „Gerade verbunden“ zeigt den Verbrauch von heute; das Volumen seit Verbindungsbeginn steht
  zusätzlich in `session_download_mb` / `session_upload_mb`.
- Einheitliche Anzeige aller Datenmengen: bis 999 MB in MB, ab 1000 MB in GB (z. B. 855 MB, 1,25 GB).

### Geändert
- Verlauf: „Online“ und „Benutzer“ als Farbbalken (Text-Sensoren, z. B. „40 Sessions“, „58 Geräte“),
  Download und Upload als Liniendiagramm (Kachel öffnet den Zahlen-Sensor).

## 1.0.0 – 2026-12-20

Erste Veröffentlichung.

### RADIUS-API (Server)
- REST-API (FastAPI) neben FreeRADIUS/daloRADIUS, Zugriff nur mit Bearer-Token
- Geräte anlegen, ändern, löschen, sperren und entsperren (daloRADIUS-kompatibel)
- Passwort = Benutzername (MAC-Authentifizierung), wenn kein Passwort angegeben ist
- Gruppen mit VLAN-ID aus `radgroupreply`
- Statistik: aktive Sessions, Datenvolumen heute je Gerät, abgelehnte Logins
- Eigener Datenbankbenutzer mit minimalen Rechten, systemd-Dienst mit Absicherung

### Home Assistant
- Package mit REST-Sensoren, Befehlen, Skripten, Helfern und Automationen
- Bearbeitungsformular, das sich beim Auswählen eines Geräts mit den aktuellen Daten füllt
- Gruppen-/VLAN-Auswahl als Liste, Warnung bei abweichender VLAN-ID
- Farbiger Status (online / offline / gesperrt) mit „online seit“ bzw. „zuletzt online“
- Dashboard mit Tortendiagramm, einklappbaren und scrollbaren Tabellen, Gäste-Kennzeichnung

### FreeRADIUS
- Beispielkonfiguration: unbekannte Geräte ins Gast-VLAN, gesperrte Geräte ablehnen
