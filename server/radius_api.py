#!/usr/bin/env python3
"""
RADIUS-API für Home Assistant
=============================

Kleine REST-API, die auf dem DietPi neben FreeRADIUS/daloRADIUS läuft und
Benutzer in der RADIUS-Datenbank verwaltet sowie Nutzungsstatistiken liefert.

Endpunkte (alle außer /health brauchen "Authorization: Bearer <TOKEN>"):

    GET    /health                       Datenbank erreichbar?
    GET    /users                        alle Benutzer mit Status
    POST   /users                        Benutzer anlegen
    PUT    /users/{username}             Passwort/Gruppe/Name/E-Mail ändern
    DELETE /users/{username}             Benutzer löschen (?purge_accounting=true
                                         löscht auch Verlauf in radacct/radpostauth)
    POST   /users/{username}/disable     sperren   (daloRADIUS-kompatibel)
    POST   /users/{username}/enable      entsperren
    GET    /groups                       Gruppen mit VLAN-ID
    GET    /stats                        Online-Sessions, Datenvolumen heute,
                                         abgelehnte Logins

Konfiguration über Umgebungsvariablen (siehe radius-api.env.example).

Lizenz: MIT
"""

from __future__ import annotations

import logging
import os
import secrets
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

import pymysql
import pymysql.cursors
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

# --------------------------------------------------------------------------
# Konfiguration
# --------------------------------------------------------------------------

DB_CONFIG = dict(
    host=os.getenv("RADIUS_DB_HOST", "localhost"),
    port=int(os.getenv("RADIUS_DB_PORT", "3306")),
    user=os.environ["RADIUS_DB_USER"],
    password=os.environ["RADIUS_DB_PASSWORD"],
    database=os.getenv("RADIUS_DB_NAME", "radius"),
    charset="utf8mb4",
    cursorclass=pymysql.cursors.DictCursor,
    autocommit=False,
    connect_timeout=5,
)
API_TOKEN = os.environ["RADIUS_API_TOKEN"]
PASSWORD_ATTRIBUTE = os.getenv("RADIUS_PASSWORD_ATTRIBUTE", "Cleartext-Password")
# Offene Sessions ohne Interim-Update seit X Minuten gelten als "hängengeblieben"
# (z. B. Access Point neu gestartet, ohne Stop-Paket zu senden). 0 = aus.
STALE_SESSION_MINUTES = int(os.getenv("RADIUS_STALE_SESSION_MINUTES", "0"))

DISABLED_GROUP = "daloRADIUS-Disabled-Users"
USERNAME_PATTERN = r"^[A-Za-z0-9._@:-]{1,64}$"
CREATED_BY = "homeassistant"

log = logging.getLogger("radius_api")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(title="RADIUS-API für Home Assistant", version="1.0.0")


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------

@contextmanager
def db() -> Iterator[pymysql.cursors.DictCursor]:
    """Eine Transaktion: Commit bei Erfolg, Rollback bei Fehler."""
    conn = pymysql.connect(**DB_CONFIG)
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def require_token(authorization: str = Header(default="")) -> None:
    if not secrets.compare_digest(authorization.encode(), f"Bearer {API_TOKEN}".encode()):
        raise HTTPException(status_code=401, detail="Ungültiges oder fehlendes Token")


_userinfo_available: bool | None = None


def has_userinfo(cur) -> bool:
    """daloRADIUS legt Namen/E-Mail in 'userinfo' ab – reines FreeRADIUS nicht."""
    global _userinfo_available
    if _userinfo_available is None:
        cur.execute("SHOW TABLES LIKE 'userinfo'")
        _userinfo_available = cur.fetchone() is not None
    return _userinfo_available


def user_exists(cur, username: str) -> bool:
    cur.execute("SELECT 1 FROM radcheck WHERE username = %s LIMIT 1", (username,))
    return cur.fetchone() is not None


def ensure_user(cur, username: str) -> None:
    if not user_exists(cur, username):
        raise HTTPException(status_code=404, detail=f"Benutzer '{username}' nicht gefunden")


def iso(value: Any) -> str | None:
    return value.isoformat(sep=" ", timespec="minutes") if isinstance(value, datetime) else None


def mb(octets: Any) -> float:
    return round(int(octets or 0) / 1_000_000, 1)


def set_userinfo(cur, username: str, fields: dict[str, str], creating: bool) -> None:
    """Name/E-Mail in daloRADIUS' userinfo schreiben. Fehler hier dürfen den
    eigentlichen RADIUS-Eintrag nicht verhindern, daher nur protokollieren."""
    if not has_userinfo(cur):
        return
    allowed = {k: v for k, v in fields.items() if k in ("firstname", "lastname", "email")}
    try:
        cur.execute("SELECT id FROM userinfo WHERE username = %s LIMIT 1", (username,))
        if cur.fetchone():
            if allowed:
                assignments = ", ".join(f"{col} = %s" for col in allowed)
                cur.execute(
                    f"UPDATE userinfo SET {assignments}, updatedate = NOW(), updateby = %s "
                    "WHERE username = %s",
                    (*allowed.values(), CREATED_BY, username),
                )
        elif creating or allowed:
            cols = ["username", *allowed.keys(), "creationdate", "creationby"]
            placeholders = ", ".join(["%s"] * (len(cols) - 2) + ["NOW()", "%s"])
            cur.execute(
                f"INSERT INTO userinfo ({', '.join(cols)}) VALUES ({placeholders})",
                (username, *allowed.values(), CREATED_BY),
            )
    except pymysql.MySQLError as exc:
        log.warning("userinfo für %s nicht aktualisiert: %s", username, exc)


# --------------------------------------------------------------------------
# Datenmodelle
# --------------------------------------------------------------------------

def _drop_empty(data: Any) -> Any:
    """Home Assistant schickt leere Formularfelder als "" – die ignorieren wir."""
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if v not in ("", None)}
    return data


class UserCreate(BaseModel):
    """Ohne Passwort wird der Benutzername als Passwort gesetzt (MAC-Authentifizierung)."""
    username: str = Field(pattern=USERNAME_PATTERN)
    password: str | None = Field(default=None, min_length=1, max_length=128)
    group: str | None = Field(default=None, max_length=64)
    firstname: str | None = Field(default=None, max_length=200)
    lastname: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=200)

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data: Any) -> Any:
        return _drop_empty(data)


class UserUpdate(BaseModel):
    """Nicht angegebene oder leere Felder bleiben unverändert.
    group = "-" entfernt alle Gruppen (außer der Sperrgruppe)."""
    password: str | None = Field(default=None, min_length=4, max_length=128)
    group: str | None = Field(default=None, max_length=64)
    firstname: str | None = Field(default=None, max_length=200)
    lastname: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=200)

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data: Any) -> Any:
        return _drop_empty(data)


def _info_fields(model: BaseModel) -> dict[str, str]:
    return {
        k: v for k, v in model.model_dump().items()
        if k in ("firstname", "lastname", "email") and v is not None
    }


# --------------------------------------------------------------------------
# Endpunkte
# --------------------------------------------------------------------------

@app.get("/health")
def health() -> dict:
    try:
        with db() as cur:
            cur.execute("SELECT 1")
        return {"status": "ok"}
    except pymysql.MySQLError as exc:
        raise HTTPException(status_code=503, detail=f"Datenbank nicht erreichbar: {exc}")


@app.get("/users", dependencies=[Depends(require_token)])
def list_users() -> dict:
    with db() as cur:
        info_cols = "ui.firstname, ui.lastname, ui.email" if has_userinfo(cur) else \
            "NULL AS firstname, NULL AS lastname, NULL AS email"
        info_join = "LEFT JOIN userinfo ui ON ui.username = u.username" if has_userinfo(cur) else ""
        cur.execute(
            f"""
            SELECT u.username, {info_cols},
                   (SELECT GROUP_CONCAT(g.groupname ORDER BY g.priority SEPARATOR ',')
                      FROM radusergroup g WHERE g.username = u.username) AS groups_csv,
                   (SELECT COUNT(*) FROM radacct a
                     WHERE a.username = u.username AND a.acctstoptime IS NULL) AS open_sessions,
                   (SELECT MAX(COALESCE(a.acctstoptime, a.acctupdatetime, a.acctstarttime))
                      FROM radacct a WHERE a.username = u.username) AS last_seen
              FROM (SELECT DISTINCT username FROM radcheck) u
              {info_join}
             GROUP BY u.username
             ORDER BY u.username
            """
        )
        rows = cur.fetchall()

    users = []
    for r in rows:
        groups = [g for g in (r["groups_csv"] or "").split(",") if g]
        name = " ".join(p for p in (r["firstname"], r["lastname"]) if p)
        users.append({
            "username": r["username"],
            "name": name,
            "firstname": r["firstname"] or "",
            "lastname": r["lastname"] or "",
            "email": r["email"] or "",
            "groups": [g for g in groups if g != DISABLED_GROUP],
            "disabled": DISABLED_GROUP in groups,
            "online": int(r["open_sessions"] or 0) > 0,
            "last_seen": iso(r["last_seen"]),
        })
    return {"count": len(users), "users": users, "groups_available": list_groups_with_vlan()}


def list_groups_with_vlan() -> list[dict]:
    """Alle bekannten Gruppen (außer der Sperrgruppe) mit VLAN aus radgroupreply."""
    with db() as cur:
        cur.execute(
            """
            SELECT g.groupname,
                   (SELECT r.value FROM radgroupreply r
                     WHERE r.groupname = g.groupname
                       AND r.attribute = 'Tunnel-Private-Group-Id' LIMIT 1) AS vlan,
                   (SELECT COUNT(*) FROM radusergroup u
                     WHERE u.groupname = g.groupname) AS members
              FROM (SELECT groupname FROM radgroupreply
                    UNION SELECT groupname FROM radgroupcheck
                    UNION SELECT groupname FROM radusergroup) g
             WHERE g.groupname <> %s
             ORDER BY g.groupname
            """,
            (DISABLED_GROUP,),
        )
        return [
            {
                "name": r["groupname"],
                # Werte wie "20" oder "1:20" (Tag-Präfix) → "20"
                "vlan": (r["vlan"] or "").split(":")[-1].strip('"'),
                "members": int(r["members"] or 0),
            }
            for r in cur.fetchall()
        ]


@app.get("/groups", dependencies=[Depends(require_token)])
def groups() -> dict:
    return {"groups": list_groups_with_vlan()}


@app.post("/users", status_code=201, dependencies=[Depends(require_token)])
def create_user(user: UserCreate) -> dict:
    with db() as cur:
        if user_exists(cur, user.username):
            raise HTTPException(status_code=409, detail=f"Benutzer '{user.username}' existiert bereits")
        cur.execute(
            "INSERT INTO radcheck (username, attribute, op, value) VALUES (%s, %s, ':=', %s)",
            (user.username, PASSWORD_ATTRIBUTE, user.password or user.username),
        )
        if user.group:
            cur.execute(
                "INSERT INTO radusergroup (username, groupname, priority) VALUES (%s, %s, 1)",
                (user.username, user.group),
            )
        set_userinfo(cur, user.username, _info_fields(user), creating=True)
    log.info("Benutzer angelegt: %s", user.username)
    return {"result": "angelegt", "username": user.username}


@app.put("/users/{username}", dependencies=[Depends(require_token)])
def update_user(username: str, changes: UserUpdate) -> dict:
    changed: list[str] = []
    with db() as cur:
        ensure_user(cur, username)
        if changes.password:
            # Löschen + Einfügen statt UPDATE: robust, auch wenn das Attribut fehlte
            cur.execute(
                "DELETE FROM radcheck WHERE username = %s AND attribute = %s",
                (username, PASSWORD_ATTRIBUTE),
            )
            cur.execute(
                "INSERT INTO radcheck (username, attribute, op, value) VALUES (%s, %s, ':=', %s)",
                (username, PASSWORD_ATTRIBUTE, changes.password),
            )
            changed.append("Passwort")
        if changes.group:
            cur.execute(
                "DELETE FROM radusergroup WHERE username = %s AND groupname <> %s",
                (username, DISABLED_GROUP),
            )
            if changes.group != "-":
                cur.execute(
                    "INSERT INTO radusergroup (username, groupname, priority) VALUES (%s, %s, 1)",
                    (username, changes.group),
                )
            changed.append("Gruppe")
        info = _info_fields(changes)
        if info:
            set_userinfo(cur, username, info, creating=False)
            changed.append("Stammdaten")
    log.info("Benutzer geändert: %s (%s)", username, ", ".join(changed) or "nichts")
    return {"result": "geändert", "username": username, "changed": changed}


@app.delete("/users/{username}", dependencies=[Depends(require_token)])
def delete_user(username: str, purge_accounting: bool = Query(default=False)) -> dict:
    with db() as cur:
        ensure_user(cur, username)
        for table in ("radcheck", "radreply", "radusergroup"):
            cur.execute(f"DELETE FROM {table} WHERE username = %s", (username,))
        if has_userinfo(cur):
            cur.execute("DELETE FROM userinfo WHERE username = %s", (username,))
        if purge_accounting:
            cur.execute("DELETE FROM radacct WHERE username = %s", (username,))
            cur.execute("DELETE FROM radpostauth WHERE username = %s", (username,))
    log.info("Benutzer gelöscht: %s (Verlauf gelöscht: %s)", username, purge_accounting)
    return {"result": "gelöscht", "username": username, "accounting_purged": purge_accounting}


@app.post("/users/{username}/disable", dependencies=[Depends(require_token)])
def disable_user(username: str) -> dict:
    with db() as cur:
        ensure_user(cur, username)
        # Sperrgruppe wie bei daloRADIUS: Auth-Type := Reject
        cur.execute(
            "SELECT 1 FROM radgroupcheck WHERE groupname = %s AND attribute = 'Auth-Type' LIMIT 1",
            (DISABLED_GROUP,),
        )
        if not cur.fetchone():
            cur.execute(
                "INSERT INTO radgroupcheck (groupname, attribute, op, value) "
                "VALUES (%s, 'Auth-Type', ':=', 'Reject')",
                (DISABLED_GROUP,),
            )
        cur.execute(
            "SELECT 1 FROM radusergroup WHERE username = %s AND groupname = %s",
            (username, DISABLED_GROUP),
        )
        if not cur.fetchone():
            cur.execute(
                "INSERT INTO radusergroup (username, groupname, priority) VALUES (%s, %s, 0)",
                (username, DISABLED_GROUP),
            )
    log.info("Benutzer gesperrt: %s", username)
    return {"result": "gesperrt", "username": username}


@app.post("/users/{username}/enable", dependencies=[Depends(require_token)])
def enable_user(username: str) -> dict:
    with db() as cur:
        ensure_user(cur, username)
        cur.execute(
            "DELETE FROM radusergroup WHERE username = %s AND groupname = %s",
            (username, DISABLED_GROUP),
        )
    log.info("Benutzer entsperrt: %s", username)
    return {"result": "entsperrt", "username": username}


@app.get("/stats", dependencies=[Depends(require_token)])
def stats() -> dict:
    stale_filter = ""
    params: tuple = ()
    if STALE_SESSION_MINUTES > 0:
        stale_filter = ("AND COALESCE(acctupdatetime, acctstarttime) "
                        "> NOW() - INTERVAL %s MINUTE")
        params = (STALE_SESSION_MINUTES,)

    with db() as cur:
        cur.execute("SELECT COUNT(DISTINCT username) AS n FROM radcheck")
        users_total = cur.fetchone()["n"]

        cur.execute(
            f"""
            SELECT username, nasipaddress, callingstationid, framedipaddress,
                   acctstarttime, acctsessiontime, acctinputoctets, acctoutputoctets
              FROM radacct
             WHERE acctstoptime IS NULL {stale_filter}
             ORDER BY acctstarttime
            """,
            params,
        )
        online = [
            {
                "username": r["username"],
                "mac": r["callingstationid"] or "",
                "ip": r["framedipaddress"] or "",
                "nas": r["nasipaddress"] or "",
                "since": iso(r["acctstarttime"]),
                "minutes": int(r["acctsessiontime"] or 0) // 60,
                # Aus Sicht des Access Points: Input = vom Gerät gesendet (Upload)
                "upload_mb": mb(r["acctinputoctets"]),
                "download_mb": mb(r["acctoutputoctets"]),
            }
            for r in cur.fetchall()
        ]

        # Sessions, die heute aktiv waren (Sessions über Mitternacht zählen ganz)
        cur.execute(
            """
            SELECT username,
                   SUM(acctinputoctets)  AS up,
                   SUM(acctoutputoctets) AS down,
                   COUNT(*)              AS sessions
              FROM radacct
             WHERE acctstarttime >= CURDATE()
                OR acctstoptime IS NULL
                OR acctstoptime >= CURDATE()
             GROUP BY username
             ORDER BY SUM(acctinputoctets) + SUM(acctoutputoctets) DESC
            """
        )
        per_user = [
            {
                "username": r["username"],
                "upload_mb": mb(r["up"]),
                "download_mb": mb(r["down"]),
                "total_mb": mb(int(r["up"] or 0) + int(r["down"] or 0)),
                "sessions": int(r["sessions"]),
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT COUNT(*) AS n FROM radpostauth "
            "WHERE reply = 'Access-Reject' AND authdate > NOW() - INTERVAL 1 HOUR"
        )
        rejects_last_hour = cur.fetchone()["n"]

        # Bewusst ohne die Spalte 'pass' – dort stehen eingegebene Passwörter
        cur.execute(
            "SELECT username, authdate FROM radpostauth WHERE reply = 'Access-Reject' "
            "ORDER BY authdate DESC LIMIT 10"
        )
        recent_rejects = [
            {"username": r["username"], "time": iso(r["authdate"])} for r in cur.fetchall()
        ]

    return {
        "users_total": users_total,
        "active_sessions": len(online),
        "online_users": len({s["username"] for s in online}),
        "online": online,
        "today_upload_mb": round(sum(u["upload_mb"] for u in per_user), 1),
        "today_download_mb": round(sum(u["download_mb"] for u in per_user), 1),
        "today_per_user": per_user,
        "rejects_last_hour": rejects_last_hour,
        "recent_rejects": recent_rejects,
    }
