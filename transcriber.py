"""Transcripción local con openai-whisper (requiere ffmpeg en el PATH)."""
import shutil
import tempfile
from pathlib import Path

import requests

MODELO_WHISPER = "base"  # tiny | base | small | medium | large


class ErrorTranscripcion(Exception):
    """Error con mensaje amigable para mostrar en la UI."""


_modelo = None


def disponible() -> bool:
    """Whisper es opcional: se instala en computadoras (requirements-whisper.txt), no en la versión web."""
    import importlib.util

    return importlib.util.find_spec("whisper") is not None


def _cargar_modelo():
    global _modelo
    if _modelo is None:
        import whisper

        _modelo = whisper.load_model(MODELO_WHISPER)
    return _modelo


def _descargar(video: dict, carpeta: Path) -> Path:
    # Instagram: URL directa del mp4
    if video.get("video_url"):
        destino = carpeta / "video.mp4"
        try:
            r = requests.get(video["video_url"], timeout=60, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
        except requests.RequestException as e:
            raise ErrorTranscripcion(f"No se pudo descargar el video (el enlace pudo expirar; vuelve a buscar). {e}")
        destino.write_bytes(r.content)
        return destino

    # TikTok (u otros): yt-dlp descarga solo el audio
    import yt_dlp

    opciones = {
        "quiet": True, "no_warnings": True,
        "format": "bestaudio/best",
        "outtmpl": str(carpeta / "audio.%(ext)s"),
    }
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            ydl.download([video["url"]])
    except Exception as e:
        raise ErrorTranscripcion(f"No se pudo descargar el audio del video. {e}")
    archivos = list(carpeta.glob("audio.*"))
    if not archivos:
        raise ErrorTranscripcion("La descarga no produjo ningún archivo de audio.")
    return archivos[0]


def transcribir(video: dict) -> str:
    if not video.get("es_video", True):
        raise ErrorTranscripcion("Este post es una imagen, no tiene audio para transcribir.")
    if not disponible():  # versión web: sin Whisper se analiza con subtítulos o descripción
        raise ErrorTranscripcion("Whisper no está instalado en este equipo.")
    if not shutil.which("ffmpeg"):
        raise ErrorTranscripcion("Whisper necesita ffmpeg instalado y en el PATH.")
    local = video.get("archivo")
    if local and Path(local).exists():
        resultado = _cargar_modelo().transcribe(local, fp16=False)
        return (resultado.get("text") or "").strip()
    carpeta = Path(tempfile.mkdtemp(prefix="contentos_"))
    try:
        archivo = _descargar(video, carpeta)
        resultado = _cargar_modelo().transcribe(str(archivo), fp16=False)
        return (resultado.get("text") or "").strip()
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
