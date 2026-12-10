"""Búsquedas en segundo plano: siguen corriendo aunque el usuario cambie de sección."""
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

import buscador
import db

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="busqueda")
_lock = threading.Lock()
_tareas: dict[str, dict] = {}  # una búsqueda por sesión del navegador


def _ejecutar(red, consulta, cantidad, periodo, descargar, min_vistas):
    videos, info = buscador.buscar(red, consulta, cantidad, periodo, descargar, min_vistas)
    videos.sort(key=lambda x: x["viral_score"], reverse=True)
    for v in videos:
        db.guardar_video(v)
    return videos, info


def iniciar(sesion: str, red: str, consulta: str, cantidad: int, periodo: str, descargar: bool, min_vistas: int) -> bool:
    """Lanza la búsqueda. Devuelve False si ya hay una en curso para esta sesión."""
    with _lock:
        actual = _tareas.get(sesion)
        if actual and not actual["futuro"].done():
            return False
        futuro: Future = _pool.submit(_ejecutar, red, consulta, cantidad, periodo, descargar, min_vistas)
        _tareas[sesion] = {"futuro": futuro, "red": red, "consulta": consulta, "inicio": time.time()}
        return True


def estado(sesion: str) -> dict | None:
    return _tareas.get(sesion)


def en_curso(sesion: str) -> bool:
    t = _tareas.get(sesion)
    return bool(t and not t["futuro"].done())


def recoger(sesion: str) -> dict | None:
    """Si la búsqueda terminó, la saca de la cola y devuelve su resultado o su error."""
    with _lock:
        t = _tareas.get(sesion)
        if not t or not t["futuro"].done():
            return None
        _tareas.pop(sesion)
    try:
        videos, info = t["futuro"].result()
        return {**t, "videos": videos, "info": info, "error": None}
    except Exception as e:
        return {**t, "videos": None, "info": None, "error": e}
