-- Eigener Datenbank-Benutzer für die RADIUS-API mit nur den nötigen Rechten.
-- Ausführen auf dem DietPi:   sudo mysql < datenbank-benutzer.sql
-- Vorher das Passwort unten ändern (und dasselbe in /etc/radius-api.env eintragen).
-- Falls deine daloRADIUS-Datenbank nicht "radius" heißt, überall anpassen, z. B.:
--   sed -i 's/ON radius\./ON `meine_datenbank`./' datenbank-benutzer.sql
-- Den Namen findest du mit:
--   sudo mysql -e "SELECT table_schema FROM information_schema.tables WHERE table_name='radcheck';"

CREATE USER IF NOT EXISTS 'radius_api'@'localhost' IDENTIFIED BY 'HIER-EIN-LANGES-PASSWORT';

-- Benutzerverwaltung
GRANT SELECT, INSERT, UPDATE, DELETE ON radius.radcheck     TO 'radius_api'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON radius.radreply     TO 'radius_api'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON radius.radusergroup TO 'radius_api'@'localhost';
GRANT SELECT, INSERT                 ON radius.radgroupcheck TO 'radius_api'@'localhost';
GRANT SELECT                         ON radius.radgroupreply TO 'radius_api'@'localhost';
-- daloRADIUS-Stammdaten (Name, E-Mail). Gibt es die Tabelle nicht, diese Zeile weglassen.
GRANT SELECT, INSERT, UPDATE, DELETE ON radius.userinfo     TO 'radius_api'@'localhost';

-- Statistik (lesen) + optionales Löschen des Verlaufs beim Entfernen eines Benutzers
GRANT SELECT, DELETE ON radius.radacct     TO 'radius_api'@'localhost';
GRANT SELECT, DELETE ON radius.radpostauth TO 'radius_api'@'localhost';

FLUSH PRIVILEGES;
