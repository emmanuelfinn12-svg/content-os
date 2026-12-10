"""Obtención de videos de Instagram (instaloader) y TikTok (yt-dlp)."""
import math
import re
import time


class ErrorScraper(Exception):
    """Error con mensaje amigable para mostrar en la UI."""


def viral_score(vistas: int, likes: int, comentarios: int, compartidos: int) -> float:
    """Interacción ponderada (comentarios x2, compartidos x3) por vista, escalada por alcance.

    Un video con alta interacción relativa Y muchas vistas puntúa más alto que uno
    con buena interacción pero poco alcance.
    """
    vistas = vistas or 0
    interaccion = (likes or 0) + 2 * (comentarios or 0) + 3 * (compartidos or 0)
    if vistas <= 0:
        return 0.0
    tasa = interaccion / vistas * 100
    return round(tasa * math.log10(vistas + 10), 1)


def _limpiar_usuario(texto: str) -> str:
    texto = texto.strip().rstrip("/")
    m = re.search(r"(?:instagram\.com|tiktok\.com)/@?([^/?#]+)", texto)
    if m:
        return m.group(1)
    return texto.lstrip("@")


# ---------- Instagram ----------
def instagram_cuenta(usuario: str, limite: int = 12, pausa: float = 2.0) -> list[dict]:
    try:
        import instaloader
    except ImportError:
        raise ErrorScraper("Falta instaloader. Ejecuta: pip install instaloader")

    usuario = _limpiar_usuario(usuario)
    L = instaloader.Instaloader(
        download_pictures=False, download_videos=False, download_video_thumbnails=False,
        download_comments=False, save_metadata=False, quiet=True,
    )
    try:
        perfil = instaloader.Profile.from_username(L.context, usuario)
    except instaloader.exceptions.ProfileNotExistsException:
        raise ErrorScraper(f"La cuenta @{usuario} no existe.")
    except instaloader.exceptions.ConnectionException as e:
        raise ErrorScraper(
            "Instagram bloqueó temporalmente la consulta (pasa seguido sin iniciar sesión). "
            f"Espera unos minutos o prueba con otra cuenta. Detalle: {e}"
        )
    if perfil.is_private:
        raise ErrorScraper(f"La cuenta @{usuario} es privada.")

    videos = []
    try:
        for i, post in enumerate(perfil.get_posts()):
            if i >= limite:
                break
            if i:
                time.sleep(pausa)  # evita bloqueos
            vistas = 0
            if post.is_video:
                try:
                    vistas = max(post.video_play_count or 0, post.video_view_count or 0)
                except Exception:
                    vistas = post.video_view_count or 0
            videos.append({
                "red": "Instagram",
                "id": post.shortcode,
                "url": f"https://www.instagram.com/p/{post.shortcode}/",
                "video_url": post.video_url if post.is_video else None,
                "embed_url": f"https://www.instagram.com/p/{post.shortcode}/embed",
                "es_video": post.is_video,
                "autor": usuario,
                "seguidores": perfil.followers,
                "descripcion": (post.caption or "")[:500],
                "vistas": vistas,
                "likes": max(post.likes or 0, 0),
                "comentarios": post.comments or 0,
                "compartidos": 0,  # Instagram no expone compartidos públicamente
                "fecha": post.date_utc.strftime("%Y-%m-%d"),
            })
    except instaloader.exceptions.ConnectionException as e:
        if not videos:
            raise ErrorScraper(f"Instagram cortó la conexión: {e}")
    for v in videos:
        # En fotos no hay vistas: usamos seguidores como denominador aproximado
        base = v["vistas"] or v["seguidores"]
        v["viral_score"] = viral_score(base, v["likes"], v["comentarios"], v["compartidos"])
    return videos


# ---------- TikTok ----------
def _ytdlp_info(url: str, limite: int | None = None) -> dict:
    try:
        import yt_dlp
    except ImportError:
        raise ErrorScraper("Falta yt-dlp. Ejecuta: pip install yt-dlp")
    opciones = {"quiet": True, "no_warnings": True, "skip_download": True, "ignoreerrors": True,
                "ignore_no_formats_error": True}
    if limite:
        opciones["playlistend"] = limite
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            return ydl.extract_info(url, download=False) or {}
    except Exception as e:
        raise ErrorScraper(f"TikTok no respondió para {url}. Detalle: {e}")


def _video_tiktok(info: dict) -> dict:
    vid = str(info.get("id", ""))
    v = {
        "red": "TikTok",
        "id": vid,
        "url": info.get("webpage_url") or info.get("original_url") or "",
        "video_url": None,  # los mp4 de TikTok exigen cookies; usamos el embed oficial
        "embed_url": f"https://www.tiktok.com/player/v1/{vid}?rel=0",
        "es_video": True,
        "autor": info.get("uploader") or info.get("channel") or "",
        "seguidores": info.get("channel_follower_count"),
        "descripcion": (info.get("description") or info.get("title") or "")[:500],
        "vistas": info.get("view_count") or 0,
        "likes": info.get("like_count") or 0,
        "comentarios": info.get("comment_count") or 0,
        "compartidos": info.get("repost_count") or 0,
        "fecha": (info.get("upload_date") or "")[:8],
    }
    v["viral_score"] = viral_score(v["vistas"], v["likes"], v["comentarios"], v["compartidos"])
    return v


def tiktok(entrada: str, limite: int = 12, pausa: float = 1.0) -> list[dict]:
    """`entrada` puede ser @usuario, URL de perfil o una o varias URLs de video (una por línea)."""
    lineas = [l.strip() for l in entrada.splitlines() if l.strip()]
    videos, fallidos = [], []
    for i, linea in enumerate(lineas):
        if i:
            time.sleep(pausa)
        if "/video/" in linea or "vm.tiktok.com" in linea or "vt.tiktok.com" in linea:
            info = _ytdlp_info(linea)
            if info:
                videos.append(_video_tiktok(info))
            else:
                fallidos.append(linea)
        else:
            usuario = _limpiar_usuario(linea)
            info = _ytdlp_info(f"https://www.tiktok.com/@{usuario}", limite=limite)
            entradas = [e for e in (info.get("entries") or []) if e]
            if not entradas:
                raise ErrorScraper(
                    f"No se pudieron leer los videos de @{usuario}. TikTok a veces bloquea perfiles: "
                    "prueba pegando URLs de videos individuales."
                )
            videos.extend(_video_tiktok(e) for e in entradas[:limite])
    if not videos and fallidos:
        raise ErrorScraper(
            "TikTok no devolvió datos para estos videos. Actualiza yt-dlp "
            "(pip install -U yt-dlp) y vuelve a intentar."
        )
    return videos


# ---------- Descarga local para reproducir con st.video ----------
from pathlib import Path

CARPETA_MEDIA = Path(__file__).parent / "media"


def descargar_mp4(video: dict) -> str:
    """Descarga el mp4 (con caché en ./media) y devuelve la ruta local."""
    CARPETA_MEDIA.mkdir(exist_ok=True)
    nombre = f"{video['red'].lower()}_{video['id']}"
    existentes = list(CARPETA_MEDIA.glob(f"{nombre}.*"))
    if existentes:
        return str(existentes[0])

    # Enlace directo al mp4 (Apify o CDN de Instagram): descarga simple y rápida
    if video.get("video_url"):
        from buscador import descargar_con_token

        destino = CARPETA_MEDIA / f"{nombre}.mp4"
        try:
            descargar_con_token(video["video_url"], destino)
            return str(destino)
        except Exception:
            destino.unlink(missing_ok=True)  # si falla, se intenta con yt-dlp

    import yt_dlp

    opciones = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "format": "best[ext=mp4]/best",
        "outtmpl": str(CARPETA_MEDIA / f"{nombre}.%(ext)s"),
    }
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            ydl.download([video["url"]])
    except Exception as e:
        raise ErrorScraper(f"No se pudo descargar el video para reproducirlo. {e}")
    existentes = list(CARPETA_MEDIA.glob(f"{nombre}.*"))
    if not existentes:
        raise ErrorScraper("La descarga del video no produjo ningún archivo.")
    return str(existentes[0])
