"""Crea una base local vacía, corre el sync real ahí y la elimina.

Si el nombre ya existe, no la crea y no borra nada.
Lee la URI de test solo para copiar el esquema de digitaliza_test.
No imprime credenciales ni toca producción.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parents[1]
DESCARTE = "digitaliza_sync_test_descarte"
PROHIBIDAS = {
    "digitaliza_test",
    "digitaliza_migracion",
    "digitaliza_sandbox",
    "digitaliza",
    "produccion",
    "production",
}
MYSQL_BIN = Path(r"C:\Program Files\MySQL\MySQL Server 8.0\bin")


def _identidad(url) -> None:
    host = (url.host or "").lower()
    if host not in {"127.0.0.1", "localhost"}:
        raise SystemExit(f"host no local: {host}")
    if (url.database or "").lower() != "digitaliza_test":
        raise SystemExit("la URI de test no apunta a digitaliza_test")
    if DESCARTE in PROHIBIDAS or "test" not in DESCARTE:
        raise SystemExit("nombre de base descartable rechazado")


def _contar(url, base: str) -> tuple[int, int]:
    import pymysql

    conn = pymysql.connect(
        host=url.host,
        port=url.port or 3306,
        user=url.username,
        password=url.password,
        database=base,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM iniciador_ruta")
            iniciadores = int(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM notificacion")
            notificaciones = int(cur.fetchone()[0])
        return iniciadores, notificaciones
    finally:
        conn.close()


def _conectar(url, base: str | None = None):
    import pymysql

    return pymysql.connect(
        host=url.host,
        port=url.port or 3306,
        user=url.username,
        password=url.password,
        database=base,
    )


def _existe(url, nombre: str) -> bool:
    conn = _conectar(url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s",
                (nombre,),
            )
            return cur.fetchone() is not None
    finally:
        conn.close()


def _eliminar_si_la_creo(url, creada: bool) -> None:
    if not creada or DESCARTE in PROHIBIDAS or "test" not in DESCARTE:
        return
    if not _existe(url, DESCARTE):
        return
    cierre = _conectar(url)
    try:
        with cierre.cursor() as cur:
            cur.execute(f"DROP DATABASE `{DESCARTE}`")
        cierre.commit()
    finally:
        cierre.close()
    print(f"base_creada_eliminada={DESCARTE}")


def main() -> int:
    load_dotenv(BACKEND / ".env", override=False)
    origen = (os.getenv("TEST_DATABASE_URL") or "").strip()
    if not origen:
        raise SystemExit("falta TEST_DATABASE_URL")
    url = make_url(origen)
    _identidad(url)
    antes = _contar(url, "digitaliza_test")
    print(f"digitaliza_test_antes iniciadores={antes[0]} notificaciones={antes[1]}")

    if _existe(url, DESCARTE):
        print(f"base_ya_existia={DESCARTE}")
        print("no_se_creo=si")
        print("no_se_elimino_ninguna=si")
        return 2

    creada = False
    admin = _conectar(url)
    try:
        with admin.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE `{DESCARTE}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            creada = True
        admin.commit()
    finally:
        admin.close()
    print(f"base_creada host={url.host} nombre={DESCARTE}")

    codigo = 1
    try:
        env = os.environ.copy()
        env["MYSQL_PWD"] = url.password or ""
        dump = subprocess.run(
            [
                str(MYSQL_BIN / "mysqldump.exe"),
                "-h",
                url.host,
                "-P",
                str(url.port or 3306),
                "-u",
                url.username or "",
                "--no-data",
                "--single-transaction",
                "--routines",
                "--triggers",
                "--set-gtid-purged=OFF",
                "--column-statistics=0",
                "digitaliza_test",
            ],
            check=False,
            capture_output=True,
            env=env,
        )
        if dump.returncode != 0:
            raise SystemExit(f"mysqldump fallo con codigo {dump.returncode}")
        carga = subprocess.run(
            [
                str(MYSQL_BIN / "mysql.exe"),
                "-h",
                url.host,
                "-P",
                str(url.port or 3306),
                "-u",
                url.username or "",
                DESCARTE,
            ],
            check=False,
            input=dump.stdout,
            capture_output=True,
            env=env,
        )
        if carga.returncode != 0:
            raise SystemExit(f"carga de esquema fallo con codigo {carga.returncode}")

        marca = _conectar(url, DESCARTE)
        try:
            with marca.cursor() as cur:
                cur.execute("DELETE FROM alembic_version")
                cur.execute(
                    """
                    INSERT INTO alembic_version (version_num)
                    SELECT version_num FROM digitaliza_test.alembic_version
                    """
                )
            marca.commit()
        finally:
            marca.close()

        destino = url.set(database=DESCARTE)
        os.environ["TEST_DATABASE_URL"] = destino.render_as_string(hide_password=False)
        os.environ["PYTEST_SKIP_DOTENV"] = "1"
        codigo = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/test_sync_descarte_aislado.py",
                "-q",
                "--tb=short",
            ],
            cwd=str(BACKEND),
            env=os.environ.copy(),
        ).returncode
    finally:
        try:
            despues = _contar(url, "digitaliza_test")
            print(f"digitaliza_test_despues iniciadores={despues[0]} notificaciones={despues[1]}")
            print("digitaliza_test_cambio=" + ("si" if antes != despues else "no"))
        finally:
            _eliminar_si_la_creo(url, creada)
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())
