# Fehlerbehebung

## Server / API

**`ERROR 1146: Table 'radius.radcheck' doesn't exist` beim Einspielen von `datenbank-benutzer.sql`**
Die daloRADIUS-Datenbank heißt anders als `radius`. Den Namen herausfinden:
```bash
sudo mysql -e "SELECT table_schema FROM information_schema.tables WHERE table_name='radcheck';"
```
Dann in der SQL-Datei ersetzen (`sed -i 's/ON radius\./ON \`name\`./' datenbank-benutzer.sql`), erneut einspielen und `RADIUS_DB_NAME` in `/etc/radius-api.env` setzen.

**API startet nicht**
```bash
journalctl -u radius-api -n 50
```
Häufigste Ursachen sind ein falsches DB-Passwort in `/etc/radius-api.env` oder ein fehlendes Leserecht, etwa auf `radgroupreply` (siehe `datenbank-benutzer.sql`).

## Home Assistant

**`Integration error: packages - Integration 'packages' not found`**
`packages:` steht in `configuration.yaml` ganz links. Es muss eingerückt unter `homeassistant:` stehen:
```yaml
homeassistant:
  packages: !include_dir_named packages
```

**Sensoren „nicht verfügbar“, es kommen keine Daten an**
Vom HA-Terminal testen:
```bash
curl http://<SERVER-IP>:8088/health
curl -H "Authorization: Bearer <TOKEN>" http://<SERVER-IP>:8088/stats
```
- Keine Antwort: IP, Firewall (`ufw`) oder der Dienst auf dem Server.
- `401`: Das Token in `secrets.yaml` passt nicht. Format: `radius_api_auth: "Bearer <TOKEN>"`. Nach Änderungen an `secrets.yaml` HA **komplett neu starten**.

**`patternWarning` im Editor**
Das ist ein Hinweis des Editors (File Editor / Studio Code Server), kein Fehler von Home Assistant. Entscheidend ist *Entwicklerwerkzeuge → YAML → Konfiguration prüfen*.

**Ein Textfeld zeigt einen alten Wert**
Home Assistant merkt sich den Inhalt von Textfeldern über Neustarts. Einmal leeren:
```yaml
action: input_text.set_value
target: { entity_id: input_text.radius_neu_benutzername }
data: { value: "" }
```

## FreeRADIUS / VLAN

**Gesperrte Geräte kommen trotzdem ins Netz**
Mit `radtest <MAC> <MAC> localhost 0 testing123` prüfen:
- **`Access-Accept`**: Die Sperrgruppe greift nicht. `read_groups = yes` in `mods-enabled/sql` prüfen und eine Auffangregel `DEFAULT` in `mods-config/files/authorize` auskommentieren.
- **`Access-Reject`**: Der Server macht alles richtig. Das Gerät meldet sich mit zwischengespeicherten Schlüsseln an, ohne dass RADIUS gefragt wird. Abhilfe: am Gerät „Netzwerk ignorieren“ oder im Controller *Kick/Reconnect*.

**Falsches VLAN**
1. Was schickt der Server? Live mitschauen:
   ```bash
   sudo systemctl stop freeradius
   sudo freeradius -X 2>&1 | grep -E "Received Access-Request|User-Name|Sent Access-|Tunnel-Private-Group-Id"
   ```
   Danach `sudo systemctl start freeradius`.
2. **Server schickt ein falsches VLAN**: Werte der Gruppe prüfen:
   ```bash
   sudo mysql <db> -e "SELECT * FROM radgroupreply WHERE groupname='<GRUPPE>';"
   ```
   Das Dashboard markiert abweichende VLAN-IDs mit ⚠️.
3. **Server schickt das richtige VLAN, das Gerät landet trotzdem woanders** (Beispiel UniFi):
   - RADIUS-Profil → *RADIUS Assigned VLAN Support* für **Wireless Networks** aktivieren
   - Für jede VLAN-ID muss ein Netzwerk existieren
   - Beim Client keine feste IP bzw. keinen *Virtual Network Override* setzen
   - Danach eine vollständig neue Anmeldung erzwingen („Netzwerk ignorieren“)

**MAC-Format passt nicht**
Im Debug unter `User-Name` nachsehen, in welchem Format der Access Point die MAC schickt (z. B. `aabbccddeeff` oder `AA-BB-CC-DD-EE-FF`). Es muss zur Schreibweise in der Datenbank passen. Diese Integration verwendet `aa:bb:cc:dd:ee:ff`.

**Online-Zahl zu hoch / Sessions bleiben ewig offen**
Der Access Point hat beim Neustart kein „Stop“ gesendet. In `/etc/radius-api.env` setzen:
```
RADIUS_STALE_SESSION_MINUTES=15
```
Das funktioniert nur, wenn Interim-Updates aktiv sind (z. B. alle 5 Minuten).
