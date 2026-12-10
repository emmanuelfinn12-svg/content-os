"""Capa de datos de Content OS.

- En tu computadora: SQLite (archivo content_os.db).
- En la web: PostgreSQL (Supabase) si existe la clave DATABASE_URL en secrets.toml o en el entorno.
El resto de la app no nota la diferencia.
"""
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "content_os.db"

ETAPAS = [
    "Investigación",
    "Adaptación",
    "Guion",
    "Grabación",
    "Edición",
    "Publicación",
    "Análisis",
    "Optimización",
]

# Columnas de tiempo (minutos) por etapa cronometrada
COLUMNAS_TIEMPO = {
    "investigacion": "tiempo_investigacion",
    "adaptacion": "tiempo_adaptacion",
    "guion": "tiempo_guion",
    "grabacion": "tiempo_grabacion",
    "edicion": "tiempo_edicion",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS contenido (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL,
    nicho TEXT,
    etapa_actual TEXT DEFAULT 'Investigación',
    fecha_creacion TEXT,
    tiempo_investigacion REAL DEFAULT 0,
    tiempo_adaptacion REAL DEFAULT 0,
    tiempo_guion REAL DEFAULT 0,
    tiempo_grabacion REAL DEFAULT 0,
    tiempo_edicion REAL DEFAULT 0,
    guion_final TEXT,
    metricas_reales TEXT,
    analisis_ia TEXT,
    ideas_ia TEXT,
    -- columnas adicionales del flujo
    video_referencia TEXT,
    transcripcion TEXT,
    idea_seleccionada TEXT,
    checklist_grabacion TEXT,
    checklist_edicion TEXT,
    fecha_publicacion TEXT,
    red_publicacion TEXT,
    url_publicacion TEXT,
    meta_vistas INTEGER,
    analisis_resultados_ia TEXT
);

CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    red TEXT,
    url TEXT UNIQUE,
    autor TEXT,
    descripcion TEXT,
    vistas INTEGER,
    likes INTEGER,
    comentarios INTEGER,
    compartidos INTEGER,
    viral_score REAL,
    transcripcion TEXT,
    analisis_ia TEXT,
    fecha_captura TEXT
);

CREATE TABLE IF NOT EXISTS config (
    clave TEXT PRIMARY KEY,
    valor TEXT
);
"""


def _codificar_contrasena(url: str) -> str:
    """Permite contraseñas con símbolos (@ # % & / ?): las codifica para que la dirección sea válida."""
    from urllib.parse import quote, unquote

    url = url.strip()
    m = re.match(r"^(postgres(?:ql)?://)([^:/@]+):(.*)@([^@]+)$", url)
    if not m:
        return url
    inicio, usuario, clave, resto = m.groups()
    return f"{inicio}{usuario}:{quote(unquote(clave), safe='')}@{resto}"


def database_url() -> str | None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            import streamlit as st

            if "DATABASE_URL" in st.secrets:
                url = st.secrets["DATABASE_URL"]
        except Exception:
            pass
    return _codificar_contrasena(url) if url else None


def usa_postgres() -> bool:
    return bool(database_url())


_pool = None
_pool_lock = threading.Lock()


class ErrorBaseDatos(Exception):
    """Error de conexión con Supabase, con un mensaje que explica qué revisar."""


def probar_conexion():
    import psycopg

    url = database_url() or ""
    if "[YOUR-PASSWORD]" in url or "TU_CONTRASE" in url:
        raise ErrorBaseDatos("En DATABASE_URL todavía está el texto [YOUR-PASSWORD]: cámbialo por la contraseña "
                             "de tu base de datos de Supabase (sin corchetes).")
    if "pooler.supabase.com" not in url and "supabase.co" in url:
        raise ErrorBaseDatos("DATABASE_URL es la conexión directa de Supabase, que no funciona desde Streamlit Cloud. "
                             "En Supabase: Connect → Direct → Method: Session pooler, y copia esa dirección "
                             "(contiene «pooler.supabase.com»).")
    try:
        psycopg.connect(url, connect_timeout=10, prepare_threshold=None).close()
    except psycopg.OperationalError as e:
        detalle = str(e).lower()
        if "password authentication failed" in detalle or "wrong password" in detalle:
            raise ErrorBaseDatos("Supabase rechazó la contraseña de DATABASE_URL. Revisa que sea la contraseña de la "
                                 "base de datos (o cámbiala en Supabase: Project Settings → Database → Reset database "
                                 "password) y que solo tenga letras y números.")
        if "tenant or user not found" in detalle or "tenant/user" in detalle:
            raise ErrorBaseDatos("Supabase no reconoce el usuario de DATABASE_URL. Debe empezar con "
                                 "«postgresql://postgres.TU_ID_DE_PROYECTO:» (copia la dirección completa de Session pooler).")
        if "could not translate host" in detalle or "name or service not known" in detalle or "network is unreachable" in detalle:
            raise ErrorBaseDatos("No se encontró el servidor de DATABASE_URL. Copia de nuevo la dirección de "
                                 "Session pooler desde Supabase (Connect → Direct → Session pooler).")
        if "timeout" in detalle or "timed out" in detalle:
            raise ErrorBaseDatos("Supabase no respondió a tiempo. Revisa que el proyecto esté activo (no en pausa) y "
                                 "que DATABASE_URL sea la dirección de Session pooler.")
        raise ErrorBaseDatos(f"No se pudo conectar con Supabase: {str(e).splitlines()[0][:200]}")
    except psycopg.ProgrammingError as e:
        raise ErrorBaseDatos("DATABASE_URL tiene un formato inválido. Copia de nuevo la dirección de Session pooler desde Supabase y reemplaza solo [YOUR-PASSWORD] por tu contraseña.")


def _pool_pg():
    """Un pool de conexiones a Supabase compartido por toda la app (incluidas las búsquedas en segundo plano)."""
    global _pool
    with _pool_lock:
        if _pool is None:
            probar_conexion()  # da un error claro en vez de un "PoolTimeout" sin detalles
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool

            _pool = ConnectionPool(
                database_url(), min_size=1, max_size=5, open=True, timeout=20,
                kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": None},
            )
        return _pool


def _sql_pg(sql: str) -> str:
    """Traduce los parámetros de SQLite (? y :nombre) al formato de PostgreSQL."""
    sql = sql.replace("?", "%s")
    return re.sub(r"(?<!:):([A-Za-z_]\w*)", r"%(\1)s", sql)


class _ConPG:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql: str, params=()):
        return self.raw.execute(_sql_pg(sql), params or None)


@contextmanager
def conectar():
    if usa_postgres():
        with _pool_pg().connection() as raw:
            yield _ConPG(raw)
        return
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def _schema_pg() -> list[str]:
    sql = SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
    sql = sql.replace(" INTEGER", " BIGINT").replace(" REAL", " DOUBLE PRECISION")
    sql = re.sub(r"--[^\n]*", "", sql)
    return [s.strip() for s in sql.split(";") if s.strip()]


def init_db():
    if usa_postgres():
        with conectar() as con:
            for sentencia in _schema_pg():
                con.execute(sentencia)
            con.execute("ALTER TABLE videos ADD COLUMN IF NOT EXISTS seguidores BIGINT")
        return
    with conectar() as con:
        con.executescript(SCHEMA)
        columnas = {f["name"] for f in con.execute("PRAGMA table_info(videos)")}
        if "seguidores" not in columnas:  # la Skill de Análisis compara métricas contra seguidores
            con.execute("ALTER TABLE videos ADD COLUMN seguidores INTEGER")


def ahora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------- config ----------
def get_config(clave: str, defecto: str = "") -> str:
    with conectar() as con:
        fila = con.execute("SELECT valor FROM config WHERE clave = ?", (clave,)).fetchone()
    return fila["valor"] if fila else defecto


def set_config(clave: str, valor: str):
    with conectar() as con:
        con.execute(
            "INSERT INTO config (clave, valor) VALUES (?, ?) "
            "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
            (clave, valor),
        )


# ---------- contenido ----------
def crear_contenido(titulo: str, nicho: str) -> int:
    with conectar() as con:
        fila = con.execute(
            "INSERT INTO contenido (titulo, nicho, etapa_actual, fecha_creacion) VALUES (?, ?, ?, ?) RETURNING id",
            (titulo, nicho, ETAPAS[0], ahora()),
        ).fetchone()
        return fila["id"]


def listar_contenido():
    with conectar() as con:
        return [dict(f) for f in con.execute("SELECT * FROM contenido ORDER BY id DESC")]


def get_contenido(cid: int) -> dict | None:
    with conectar() as con:
        fila = con.execute("SELECT * FROM contenido WHERE id = ?", (cid,)).fetchone()
    return dict(fila) if fila else None


def actualizar_contenido(cid: int, **campos):
    if not campos:
        return
    campos = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in campos.items()}
    asignaciones = ", ".join(f"{k} = ?" for k in campos)
    with conectar() as con:
        con.execute(f"UPDATE contenido SET {asignaciones} WHERE id = ?", (*campos.values(), cid))


def sumar_tiempo(cid: int, etapa: str, minutos: float):
    columna = COLUMNAS_TIEMPO[etapa]
    with conectar() as con:
        con.execute(
            f"UPDATE contenido SET {columna} = COALESCE({columna}, 0) + ? WHERE id = ?",
            (round(minutos, 2), cid),
        )


def avanzar_etapa(cid: int, etapa: str):
    """Mueve la pieza a `etapa` solo si es posterior a la actual."""
    pieza = get_contenido(cid)
    if not pieza:
        return
    actual = ETAPAS.index(pieza["etapa_actual"]) if pieza["etapa_actual"] in ETAPAS else 0
    if ETAPAS.index(etapa) > actual:
        actualizar_contenido(cid, etapa_actual=etapa)


def eliminar_contenido(cid: int):
    with conectar() as con:
        con.execute("DELETE FROM contenido WHERE id = ?", (cid,))


def promedios_tiempo() -> dict:
    cols = ", ".join(f"AVG(NULLIF({c}, 0)) AS {e}" for e, c in COLUMNAS_TIEMPO.items())
    with conectar() as con:
        fila = con.execute(f"SELECT {cols} FROM contenido").fetchone()
    return {k: (fila[k] or 0) for k in COLUMNAS_TIEMPO}


# ---------- videos investigados ----------
def guardar_video(v: dict) -> int:
    with conectar() as con:
        con.execute(
            """INSERT INTO videos (red, url, autor, descripcion, vistas, likes, comentarios, compartidos,
                                   viral_score, seguidores, fecha_captura)
               VALUES (:red, :url, :autor, :descripcion, :vistas, :likes, :comentarios, :compartidos,
                       :viral_score, :seguidores, :fecha)
               ON CONFLICT(url) DO UPDATE SET vistas = excluded.vistas, likes = excluded.likes,
                   comentarios = excluded.comentarios, compartidos = excluded.compartidos,
                   viral_score = excluded.viral_score,
                   seguidores = COALESCE(excluded.seguidores, videos.seguidores)""",
            {**v, "seguidores": v.get("seguidores"), "fecha": ahora()},
        )
        return con.execute("SELECT id FROM videos WHERE url = ?", (v["url"],)).fetchone()["id"]


def get_video(url: str) -> dict | None:
    with conectar() as con:
        fila = con.execute("SELECT * FROM videos WHERE url = ?", (url,)).fetchone()
    return dict(fila) if fila else None


def actualizar_video(url: str, **campos):
    campos = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in campos.items()}
    asignaciones = ", ".join(f"{k} = ?" for k in campos)
    with conectar() as con:
        con.execute(f"UPDATE videos SET {asignaciones} WHERE url = ?", (*campos.values(), url))


def cargar_json(texto):
    if not texto:
        return None
    try:
        return json.loads(texto)
    except (TypeError, json.JSONDecodeError):
        return None
