# daloRADIUS × Home Assistant

**Geräte im RADIUS-Server direkt aus Home Assistant verwalten und die Netzwerknutzung live sehen.**

> 🇬🇧 *Manage FreeRADIUS/daloRADIUS users (MAC authentication, VLAN groups) from Home Assistant: add, edit, block and delete devices, assign VLANs, and watch who is online and how much data each device uses today. Consists of a small token-protected REST API running next to the RADIUS database and a ready-made Home Assistant package and dashboard. Documentation is in German.*

Das Projekt besteht aus zwei Teilen:

- einer kleinen **REST-API**, die auf dem RADIUS-Server (z. B. DietPi auf einem Raspberry Pi) direkt neben der daloRADIUS-Datenbank läuft, und
- einem **Home-Assistant-Paket** mit Sensoren, Formularen, Automationen und einem fertigen **Dashboard**.

```
Home Assistant  ──HTTP + Token──▶  RADIUS-API (Port 8088)  ──▶  MariaDB (daloRADIUS)
                                                                  ▲
                         Access Points ──RADIUS──▶ FreeRADIUS ────┘
```

Die Datenbank muss dafür **nicht** ins Netz geöffnet werden, und Home Assistant bekommt keinen direkten Datenbankzugriff, nur die erlaubten Aktionen.

---

## Funktionen

**Geräteverwaltung**
- Geräte anlegen, ändern, sperren, entsperren und löschen, kompatibel zu daloRADIUS (Änderungen sind in beiden Oberflächen sichtbar)
- Ausgelegt auf **MAC-Authentifizierung**: Benutzername = Passwort = MAC-Adresse, wird automatisch gesetzt
- MAC-Eingabe mit Formatprüfung, `-` und Großbuchstaben werden automatisch angepasst
- **Gruppe / VLAN** als Auswahlliste mit VLAN-ID aus `radgroupreply`
- Bearbeitungsformular füllt sich beim Auswählen eines Geräts mit den aktuellen Daten
- Warnung ⚠️, wenn die VLAN-ID einer Gruppe nicht zu ihrem Namen passt

**Status und Statistik**
- Farbiger Status des ausgewählten Geräts: 🟢 online seit … · 🟧 zuletzt online … · 🟥 gesperrt
- Gerade verbundene Geräte mit Gruppe, IP und Datenmenge; unbekannte Geräte als **Gast** markiert
- Verbrauch heute als **Tortendiagramm** und als Tabelle je Gerät (Anteil, Download, Upload)
- Abgelehnte Anmeldungen der letzten Stunde, Warnung bei vielen Fehlversuchen
- Alle Sensoren auch für eigene Automationen nutzbar

**Gastnetz (FreeRADIUS)**
- Beispielkonfiguration: unbekannte Geräte landen automatisch im Gast-VLAN, gesperrte Geräte werden abgelehnt

---

## Voraussetzungen

| Komponente | Getestet mit |
|---|---|
| RADIUS-Server | FreeRADIUS 3 + daloRADIUS + MariaDB auf DietPi (Debian) |
| Python auf dem Server | 3.11 oder neuer |
| Home Assistant | 2024.10 oder neuer (neue Automationssyntax `triggers:` / `actions:`) |
| HACS-Karten fürs Dashboard | [ApexCharts Card](https://github.com/RomRider/apexcharts-card), [config-template-card](https://github.com/iantrich/config-template-card), [card-mod](https://github.com/thomasloven/lovelace-card-mod), [Expander Card](https://github.com/MelleD/lovelace-expander-card) |
| Access Points | müssen RADIUS-Accounting senden (für die Statistik) und RADIUS-VLANs übernehmen (für die VLAN-Zuweisung) |

---

## Projektstruktur

```
server/
  radius_api.py               REST-API (FastAPI)
  install.sh                  Installation: venv, Systembenutzer, systemd-Dienst
  datenbank-benutzer.sql      Datenbankbenutzer mit minimalen Rechten
  radius-api.env.example      Konfiguration → /etc/radius-api.env
  radius-api.service          systemd-Dienst
homeassistant/
  packages/radius.yaml        Sensoren, Befehle, Skripte, Helfer, Automationen
  dashboard-radius.yaml       Dashboard-Ansicht
  secrets.yaml.example        Eintrag für das API-Token
freeradius/
  gastnetz-authorize.conf     Gast-VLAN für unbekannte Geräte
docs/
  fehlerbehebung.md           Häufige Probleme und Lösungen
```

---

## Installation

### 1. RADIUS-API auf dem Server

Ordner `server/` auf den RADIUS-Server kopieren und dort ausführen:

```bash
sudo bash install.sh
```

Das Skript legt einen Systembenutzer, eine Python-Umgebung unter `/opt/radius-api` und den Dienst `radius-api` an. Am Ende zeigt es das **Token für Home Assistant** an, das du dir notierst.

**Datenbankname herausfinden.** daloRADIUS-Installationen verwenden oft nicht `radius` als Namen:

```bash
sudo mysql -e "SELECT table_schema FROM information_schema.tables WHERE table_name='radcheck';"
```

Weicht der Name ab, ersetzt du ihn in `datenbank-benutzer.sql`:

```bash
sed -i 's/ON radius\./ON `meine_datenbank`./' datenbank-benutzer.sql
```

**Datenbankbenutzer anlegen.** In `datenbank-benutzer.sql` ein langes Passwort setzen, dann:

```bash
sudo mysql < datenbank-benutzer.sql
sudo nano /etc/radius-api.env      # RADIUS_DB_NAME und RADIUS_DB_PASSWORD eintragen
sudo systemctl start radius-api
curl http://localhost:8088/health  # → {"status":"ok"}
```

**Port absichern (empfohlen).** Die API ist per Token geschützt, spricht aber unverschlüsseltes HTTP. Beschränke den Port auf die IP von Home Assistant:

```bash
sudo ufw allow from <IP-von-Home-Assistant> to any port 8088 proto tcp
```

### 2. FreeRADIUS: Gastnetz und Sperre (optional, empfohlen)

Damit **unbekannte Geräte ins Gast-VLAN** kommen und **gesperrte Geräte abgelehnt** werden:

1. Den Inhalt von `freeradius/gastnetz-authorize.conf` in `/etc/freeradius/3.0/sites-enabled/default` im Abschnitt `authorize { … }` **direkt unter `-sql`** einfügen.
2. Eine eventuell vorhandene Auffangregel (`DEFAULT … Tunnel-Private-Group-Id …`) in `/etc/freeradius/3.0/mods-config/files/authorize` auskommentieren. Sie würde sonst alle Geräte annehmen.
3. In `/etc/freeradius/3.0/mods-enabled/sql` muss `read_groups = yes` stehen.
4. Prüfen und neu starten:
   ```bash
   sudo freeradius -CX | tail -1      # → Configuration appears to be OK
   sudo systemctl restart freeradius
   ```
5. Testen:
   ```bash
   radtest <MAC> <MAC> localhost 0 testing123                   # bekanntes Gerät → VLAN seiner Gruppe
   radtest 11:22:33:44:55:66 11:22:33:44:55:66 localhost 0 testing123   # unbekannt → VLAN 2
   ```

### 3. Home Assistant

1. Packages in `configuration.yaml` aktivieren, **eingerückt unter `homeassistant:`**:
   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```
2. `homeassistant/packages/radius.yaml` nach `/config/packages/radius.yaml` kopieren und **`192.168.1.10` durch die IP deines Servers ersetzen** (7 Stellen).
3. In `/config/secrets.yaml` eintragen (siehe `secrets.yaml.example`):
   ```yaml
   radius_api_auth: "Bearer <TOKEN>"
   ```
4. Konfiguration prüfen (Entwicklerwerkzeuge → YAML) und Home Assistant **neu starten**.

### 4. Dashboard

1. In HACS installieren: **ApexCharts Card**, **config-template-card**, **card-mod** und **Expander Card**. Danach den Browser neu laden.
2. Dashboard → Bearbeiten → Ansicht hinzufügen → ⋮ → *Im YAML-Code bearbeiten* → Inhalt von `homeassistant/dashboard-radius.yaml` einfügen.

---

## Bedienung

| Aufgabe | So geht's |
|---|---|
| Gerät bearbeiten | Unter **Benutzer bearbeiten** das Gerät wählen. Das Formular füllt sich, Gruppe, Name oder E-Mail ändern → **Änderungen speichern** |
| Sperren / Entsperren / Löschen | Gerät wählen → passenden Knopf (mit Rückfrage) |
| Neues Gerät | Unter **Neues Gerät** MAC, Name und Gruppe eintragen → **Anlegen** |
| Details aufklappen | Auf die Kopfzeilen von Tortendiagramm, Verbrauch, Gerade verbunden oder Alle Geräte tippen |

Die Skripte lassen sich auch in Automationen verwenden, z. B. einen Gastzugang jeden Abend sperren:

```yaml
- action: script.radius_benutzer_sperren
  data:
    username: aa:bb:cc:dd:ee:ff
```

### Entitäten

| Entität | Inhalt |
|---|---|
| `sensor.radius_aktive_sessions` | offene Verbindungen, Attribut `online` |
| `sensor.radius_download_heute` / `sensor.radius_upload_heute` | Datenvolumen heute (MB) |
| `sensor.radius_nutzung_heute` | Summe, Attribut `today_per_user` |
| `sensor.radius_abgelehnte_logins` | abgelehnte Logins der letzten Stunde |
| `sensor.radius_benutzer` | Anzahl, Attribute `users` und `groups_available` |
| `sensor.radius_ausgewahltes_gerat` | Status des ausgewählten Geräts als Text |
| `binary_sensor.radius_api_erreichbar` | API und Datenbank erreichbar |

---

## API

Alle Endpunkte außer `/health` brauchen den Header `Authorization: Bearer <TOKEN>`.

| Methode | Pfad | Beschreibung |
|---|---|---|
| GET | `/health` | Datenbank erreichbar? |
| GET | `/users` | alle Geräte mit Status, Gruppen und VLANs |
| POST | `/users` | Gerät anlegen (`username`, optional `password`, `group`, `firstname`, `lastname`, `email`) |
| PUT | `/users/{username}` | ändern; leere Felder bleiben unverändert, `group: "-"` entfernt die Gruppe |
| DELETE | `/users/{username}` | löschen; `?purge_accounting=true` löscht auch den Verlauf |
| POST | `/users/{username}/disable` | sperren (Gruppe `daloRADIUS-Disabled-Users`) |
| POST | `/users/{username}/enable` | entsperren |
| GET | `/groups` | Gruppen mit VLAN-ID |
| GET | `/stats` | Online-Sessions, Datenvolumen heute, abgelehnte Logins |

Konfiguration über `/etc/radius-api.env`, siehe `server/radius-api.env.example`.

---

## Wichtig zu wissen

- **Änderungen wirken bei der nächsten Anmeldung.** Sperre und VLAN-Wechsel prüft der Server nur bei einer vollständig neuen Anmeldung. Viele Geräte und Access Points verbinden sich mit zwischengespeicherten Schlüsseln neu, ohne RADIUS zu fragen. Zuverlässig wirkt es nach „Netzwerk ignorieren“ am Gerät oder einem *Kick/Reconnect* im Controller (z. B. UniFi).
- **Private WLAN-Adresse** (iOS/Android) bei bekannten Geräten **ausschalten**. Sonst meldet sich das Gerät mit einer zufälligen MAC an und landet als unbekanntes Gerät im Gastnetz.
- **Statistik braucht Accounting.** Die Access Points müssen RADIUS-Accounting (Port 1813) senden. Mit **Interim-Updates** (z. B. alle 300 s) aktualisieren sich die Datenmengen laufend statt erst beim Trennen.
- **„Heute“** zählt nur das seit Mitternacht übertragene Volumen. Für Verbindungen, die über Mitternacht laufen, merkt sich die API den Zählerstand beim ersten Abruf des Tages (`/var/lib/radius-api/tageszaehler.json`). Am Tag der Installation fehlt deshalb der Anteil vor dem ersten Abruf.
- Passwörter werden wie bei daloRADIUS üblich als `Cleartext-Password` gespeichert. Abgelehnte Logins werden **ohne** die eingegebenen Passwörter ausgegeben.

Weitere Probleme und Lösungen: [docs/fehlerbehebung.md](docs/fehlerbehebung.md)

---

## Lizenz

[MIT](LICENSE)
