#!/usr/bin/env bash
# Installiert die RADIUS-API auf dem RADIUS-Server (getestet mit DietPi / Debian).
# Aufruf im Ordner mit den Dateien:   sudo bash install.sh
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen."; exit 1; }
cd "$(dirname "$0")"

echo "==> Pakete"
apt-get install -y python3-venv >/dev/null

echo "==> Systembenutzer radius-api"
id radius-api &>/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin radius-api

echo "==> Programm nach /opt/radius-api"
install -d -o root -g root /opt/radius-api
install -m 644 radius_api.py /opt/radius-api/
[[ -d /opt/radius-api/venv ]] || python3 -m venv /opt/radius-api/venv
/opt/radius-api/venv/bin/pip install -q --upgrade pip
/opt/radius-api/venv/bin/pip install -q "fastapi>=0.110" "uvicorn>=0.29" "pymysql>=1.1"

echo "==> Konfiguration"
if [[ ! -f /etc/radius-api.env ]]; then
    install -m 600 -o radius-api -g radius-api radius-api.env.example /etc/radius-api.env
    TOKEN=$(openssl rand -hex 32)
    sed -i "s/HIER-DAS-TOKEN/$TOKEN/" /etc/radius-api.env
    echo "    /etc/radius-api.env angelegt. Token für Home Assistant:"
    echo "    $TOKEN"
    echo "    Bitte noch RADIUS_DB_PASSWORD darin eintragen!"
else
    echo "    /etc/radius-api.env existiert bereits – bleibt unverändert."
fi

echo "==> Dienst"
install -m 644 radius-api.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable radius-api >/dev/null

if grep -q "HIER-EIN-LANGES-PASSWORT" /etc/radius-api.env; then
    echo
    echo "Fertig installiert. Nächste Schritte:"
    echo "  1. Passwort in datenbank-benutzer.sql setzen, dann:  sudo mysql < datenbank-benutzer.sql"
    echo "  2. Dasselbe Passwort in /etc/radius-api.env eintragen"
    echo "  3. sudo systemctl start radius-api && curl http://localhost:8088/health"
else
    systemctl restart radius-api
    sleep 2
    curl -s http://localhost:8088/health; echo
fi
