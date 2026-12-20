# Changelog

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
