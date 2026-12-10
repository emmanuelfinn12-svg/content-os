"""Copia lo que tienes en el archivo local content_os.db a la base de datos de Supabase.

Uso (después de poner DATABASE_URL en .streamlit/secrets.toml):
    python migrar_a_supabase.py

Se puede ejecutar más de una vez: no duplica contenidos, videos ni ajustes que ya estén en Supabase.
"""
import sqlite3
import sys
import tomllib
from pathlib import Path

import db

RAIZ = Path(__file__).parent


def main():
    secrets = RAIZ / ".streamlit" / "secrets.toml"
    if secrets.exists():
        url = tomllib.loads(secrets.read_text(encoding="utf-8")).get("DATABASE_URL")
        if url:
            import os

            os.environ["DATABASE_URL"] = url
    if not db.usa_postgres():
        sys.exit("Falta DATABASE_URL en .streamlit/secrets.toml.")
    if not db.DB_PATH.exists():
        sys.exit("No hay archivo local content_os.db: no hay nada que copiar.")

    db.probar_conexion()
    db.init_db()

    local = sqlite3.connect(db.DB_PATH)
    local.row_factory = sqlite3.Row
    contados = {"contenido": 0, "videos": 0, "config": 0}

    with db.conectar() as pg:
        for f in local.execute("SELECT * FROM config"):
            r = pg.execute("INSERT INTO config (clave, valor) VALUES (?, ?) ON CONFLICT (clave) DO NOTHING",
                           (f["clave"], f["valor"]))
            contados["config"] += r.rowcount

        for f in local.execute("SELECT * FROM videos"):
            fila = {k: f[k] for k in f.keys() if k != "id"}
            cols = ", ".join(fila)
            vals = ", ".join(f":{k}" for k in fila)
            r = pg.execute(f"INSERT INTO videos ({cols}) VALUES ({vals}) ON CONFLICT (url) DO NOTHING", fila)
            contados["videos"] += r.rowcount

        for f in local.execute("SELECT * FROM contenido ORDER BY id"):
            fila = {k: f[k] for k in f.keys() if k != "id"}
            ya = pg.execute("SELECT 1 FROM contenido WHERE titulo = ? AND fecha_creacion IS NOT DISTINCT FROM ?",
                            (fila["titulo"], fila["fecha_creacion"])).fetchone()
            if ya:
                continue
            cols = ", ".join(fila)
            vals = ", ".join(f":{k}" for k in fila)
            pg.execute(f"INSERT INTO contenido ({cols}) VALUES ({vals})", fila)
            contados["contenido"] += 1

    local.close()
    print(f"Listo. Copiados a Supabase: {contados['contenido']} contenidos, "
          f"{contados['videos']} videos y {contados['config']} ajustes.")
    print("El archivo local content_os.db se queda como copia de respaldo.")


if __name__ == "__main__":
    try:
        main()
    except db.ErrorBaseDatos as e:
        sys.exit(f"No se pudo conectar: {e}")
