"""Búsqueda de videos por TEMA (sin tener que conocer perfiles).

- TikTok:     Apify `clockworks/tiktok-scraper` (búsqueda por palabra clave + videos relacionados)
- Instagram:  Apify `deepmine/instagram-reels-search` (reels por palabra clave/hashtag)
- YouTube:    yt-dlp `ytsearch` (gratis), filtrado a Shorts

Todas devuelven la misma estructura de video que usa la app.
"""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import requests

from scrapers import ErrorScraper, viral_score

ACTOR_TIKTOK = "clockworks/tiktok-scraper"
ACTOR_INSTAGRAM = "deepmine/instagram-reels-search"

# Precios aproximados (plan gratis de Apify) para mostrar el costo estimado
COSTO_TIKTOK = 0.0037
COSTO_TIKTOK_DESCARGA = 0.0013
COSTO_INSTAGRAM = 0.00075

PERIODOS_TIKTOK = {  # valor de la UI -> filtro del actor (es un complemento con costo)
    "Cualquier fecha": None,
    "Último mes": "PAST_MONTH",
    "Últimos 3 meses": "LAST_3_MONTHS",
    "Últimos 6 meses": "LAST_6_MONTHS",
}
DIAS_PERIODO = {"Cualquier fecha": None, "Último mes": 30, "Últimos 3 meses": 90, "Últimos 6 meses": 180}


# ---------------------------------------------------------------- Apify
def apify_token() -> str | None:
    try:
        import streamlit as st

        if "APIFY_TOKEN" in st.secrets:
            return st.secrets["APIFY_TOKEN"]
    except Exception:
        pass
    return os.environ.get("APIFY_TOKEN")


def _correr_actor(actor: str, entrada: dict, max_items: int, tope_usd: float) -> list[dict]:
    token = apify_token()
    if not token:
        raise ErrorScraper(
            "Falta el token de Apify. Agrega APIFY_TOKEN en .streamlit/secrets.toml "
            "(console.apify.com → Settings → API & Integrations)."
        )
    from apify_client import ApifyClient

    try:
        cliente = ApifyClient(token)
        run = cliente.actor(actor).call(
            run_input=entrada,
            max_items=max_items,
            max_total_charge_usd=Decimal(str(round(max(tope_usd, 0.5), 2))),  # tope; Apify exige mínimo 0.50
            run_timeout=timedelta(minutes=5),
            logger=None,
        )
    except Exception as e:
        texto = str(e).lower()
        if "token" in texto or "unauthorized" in texto or "401" in texto:
            raise ErrorScraper("El token de Apify no es válido. Revísalo en .streamlit/secrets.toml.")
        if "credit" in texto or "usage" in texto or "limit" in texto:
            raise ErrorScraper("Tu cuenta de Apify no tiene saldo o llegó a su límite mensual.")
        raise ErrorScraper(f"Apify no pudo completar la búsqueda. Detalle: {e}")
    if run is None or not run.default_dataset_id:
        raise ErrorScraper("La búsqueda en Apify no devolvió resultados.")
    items = list(cliente.dataset(run.default_dataset_id).iterate_items())
    return [i for i in items if not i.get("error")]


def descargar_con_token(url: str, destino) -> None:
    """Descarga archivos guardados en Apify (requieren el token)."""
    cabeceras = {"User-Agent": "Mozilla/5.0"}
    if "api.apify.com" in url and apify_token():
        cabeceras["Authorization"] = f"Bearer {apify_token()}"
    r = requests.get(url, headers=cabeceras, timeout=90)
    r.raise_for_status()
    destino.write_bytes(r.content)


# ---------------------------------------------------------------- TikTok
def _video_tiktok_apify(i: dict) -> dict:
    autor = i.get("authorMeta") or {}
    meta = i.get("videoMeta") or {}
    subtitulos = meta.get("subtitleLinks") or []
    sub_es = next((s for s in subtitulos if (s.get("language") or "").startswith("spa")), None)
    sub = sub_es or (subtitulos[0] if subtitulos else None)
    media = i.get("mediaUrls") or []
    v = {
        "red": "TikTok",
        "id": str(i.get("id", "")),
        "url": i.get("webVideoUrl") or "",
        "video_url": media[0] if media else None,
        "embed_url": f"https://www.tiktok.com/player/v1/{i.get('id')}?rel=0",
        "miniatura": meta.get("coverUrl") or meta.get("originalCoverUrl"),
        "es_video": not i.get("isSlideshow", False),
        "autor": autor.get("name") or "",
        "seguidores": autor.get("fans"),
        "descripcion": (i.get("text") or "")[:500],
        "vistas": i.get("playCount") or 0,
        "likes": i.get("diggCount") or 0,
        "comentarios": i.get("commentCount") or 0,
        "compartidos": i.get("shareCount") or 0,
        "guardados": i.get("collectCount") or 0,
        "duracion": meta.get("duration"),
        "fecha": (i.get("createTimeISO") or "")[:10],
        "subtitulos_url": (sub or {}).get("downloadLink"),
    }
    v["viral_score"] = viral_score(v["vistas"], v["likes"], v["comentarios"], v["compartidos"])
    return v


def buscar_tiktok(terminos: list[str], cantidad: int, periodo: str, descargar: bool,
                  referencia: str | None = None) -> list[dict]:
    entrada = {
        "resultsPerPage": cantidad,
        "searchSection": "/video",
        "shouldDownloadVideos": descargar,
        "shouldDownloadCovers": False,
        "downloadSubtitlesOptions": "DOWNLOAD_SUBTITLES",  # subtítulos de TikTok (sin costo extra)
        "proxyCountryCode": "None",
    }
    if terminos:
        entrada["searchQueries"] = terminos
    if referencia:
        entrada["postURLs"] = [referencia]
        entrada["scrapeRelatedVideos"] = True
    if PERIODOS_TIKTOK.get(periodo):
        entrada["videoSearchDateFilter"] = PERIODOS_TIKTOK[periodo]
    total = cantidad * (len(terminos) + (1 if referencia else 0)) + (1 if referencia else 0)
    costo = total * (COSTO_TIKTOK + (COSTO_TIKTOK_DESCARGA if descargar else 0)
                     + (0.0013 if PERIODOS_TIKTOK.get(periodo) else 0)) + 0.01
    items = _correr_actor(ACTOR_TIKTOK, entrada, total, max(costo * 1.3, 0.05))
    videos = [_video_tiktok_apify(i) for i in items if i.get("webVideoUrl")]
    if referencia:  # el propio referente no cuenta como resultado
        videos = [v for v in videos if v["url"].split("?")[0].rstrip("/") != referencia.split("?")[0].rstrip("/")]
    return videos


def subtitulos_vtt(url: str) -> str:
    """Descarga subtítulos WebVTT (TikTok o YouTube) y los convierte en texto plano."""
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
    except requests.RequestException:
        return ""
    lineas = []
    for linea in r.content.decode("utf-8", errors="replace").splitlines():
        linea = linea.strip()
        if not linea or linea == "WEBVTT" or "-->" in linea or linea.isdigit():
            continue
        linea = re.sub(r"<[^>]+>", "", linea)  # etiquetas de tiempo de YouTube
        if linea.startswith(("Kind:", "Language:")) or not linea:
            continue
        if not lineas or lineas[-1] != linea:
            lineas.append(linea)
    return " ".join(lineas)


# ---------------------------------------------------------------- Instagram
def _video_instagram_apify(i: dict) -> dict:
    vistas = i.get("plays") or i.get("views") or 0
    v = {
        "red": "Instagram",
        "id": i.get("shortCode") or str(i.get("reelId", "")),
        "url": i.get("reelUrl") or "",
        "video_url": i.get("videoUrl"),
        "embed_url": f"https://www.instagram.com/reel/{i.get('shortCode')}/embed",
        "miniatura": (i.get("images") or [None, None])[-1] or i.get("cover"),
        "es_video": True,
        "autor": i.get("authorUsername") or "",
        "seguidores": i.get("authorFollowers"),
        "descripcion": (i.get("caption") or "")[:500],
        "vistas": vistas,
        "likes": i.get("likes") or 0,
        "comentarios": i.get("comments") or 0,
        "compartidos": i.get("shareCount") or 0,
        "guardados": 0,
        "duracion": i.get("durationSeconds"),
        "fecha": (i.get("postedAt") or "")[:10],
        "transcripcion_plataforma": i.get("transcript"),
    }
    v["viral_score"] = viral_score(v["vistas"], v["likes"], v["comentarios"], v["compartidos"])
    return v


def buscar_instagram(terminos: list[str], cantidad: int, periodo: str, min_vistas: int = 0) -> list[dict]:
    entrada = {
        "keywords": terminos,
        "maxResultsPerKeyword": cantidad,
        "maxResults": cantidad * len(terminos),
        "sortBy": "relevance",
        "includeRelatedTopics": True,
        "requireKeywordMatch": False,
        "includeDetails": True,
        "includeVideoUrl": True,
        "includeTranscript": True,
        "proxyConfiguration": {"useApifyProxy": True},
    }
    if DIAS_PERIODO.get(periodo):
        entrada["maxAgeDays"] = DIAS_PERIODO[periodo]
    if min_vistas:
        entrada["minPlays"] = min_vistas  # los reels filtrados no se cobran
    total = cantidad * len(terminos)
    items = _correr_actor(ACTOR_INSTAGRAM, entrada, total, max(total * COSTO_INSTAGRAM * 1.5, 0.05))
    return [_video_instagram_apify(i) for i in items if i.get("reelUrl")]


# ---------------------------------------------------------------- YouTube Shorts (gratis)
def _detalle_youtube(url: str) -> dict | None:
    import yt_dlp

    opciones = {"quiet": True, "no_warnings": True, "skip_download": True, "ignoreerrors": True}
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            return ydl.extract_info(url, download=False)
    except Exception:
        return None


def _subtitulos_youtube(info: dict) -> str | None:
    idioma = (info.get("language") or "es").split("-")[0]
    for fuente in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        for clave in (idioma, f"{idioma}-orig", "es", "en"):
            for f in fuente.get(clave) or []:
                if f.get("ext") == "vtt" and f.get("url"):
                    return f["url"]
    return None


def buscar_youtube(terminos: list[str], cantidad: int, periodo: str) -> list[dict]:
    import yt_dlp

    candidatos = []
    opciones = {"quiet": True, "no_warnings": True, "extract_flat": True, "ignoreerrors": True,
                }
    with yt_dlp.YoutubeDL(opciones) as ydl:
        for termino in terminos:
            try:
                res = ydl.extract_info(f"ytsearch{cantidad * 5}:{termino} #shorts", download=False) or {}
            except Exception as e:
                raise ErrorScraper(f"YouTube no respondió a la búsqueda. Detalle: {e}")
            cortos = [e for e in (res.get("entries") or [])
                      if e and e.get("id") and (e.get("duration") or 999) <= 180]
            cortos.sort(key=lambda e: e.get("view_count") or 0, reverse=True)
            candidatos += [f"https://www.youtube.com/shorts/{e['id']}" for e in cortos[:cantidad]]
    candidatos = list(dict.fromkeys(candidatos))
    if not candidatos:
        return []

    with ThreadPoolExecutor(max_workers=8) as pool:
        detalles = list(pool.map(_detalle_youtube, candidatos))

    dias = DIAS_PERIODO.get(periodo)
    limite_fecha = None
    if dias:
        from datetime import datetime

        limite_fecha = (datetime.now() - timedelta(days=dias)).strftime("%Y%m%d")

    videos = []
    for url, i in zip(candidatos, detalles):
        if not i:
            continue
        if limite_fecha and (i.get("upload_date") or "0") < limite_fecha:
            continue
        v = {
            "red": "YouTube",
            "id": i.get("id"),
            "url": url,
            "video_url": None,
            "embed_url": None,
            "miniatura": i.get("thumbnail"),
            "es_video": True,
            "autor": i.get("channel") or i.get("uploader") or "",
            "seguidores": i.get("channel_follower_count"),
            "descripcion": ((i.get("title") or "") + " — " + (i.get("description") or ""))[:500],
            "vistas": i.get("view_count") or 0,
            "likes": i.get("like_count") or 0,
            "comentarios": i.get("comment_count") or 0,
            "compartidos": 0,
            "guardados": 0,
            "duracion": i.get("duration"),
            "fecha": i.get("upload_date") or "",
            "subtitulos_url": _subtitulos_youtube(i),
        }
        v["viral_score"] = viral_score(v["vistas"], v["likes"], v["comentarios"], v["compartidos"])
        videos.append(v)
    return videos


# ---------------------------------------------------------------- Referencias (enlace de video o perfil)
GENERICOS = {
    "fyp", "foryou", "foryoupage", "parati", "paratii", "viral", "shorts", "short", "reels", "reel",
    "trending", "tiktok", "xyzbca", "explore", "explorepage", "instagram", "instagood", "fy", "fypage",
    "viralvideo", "trend", "tendencia", "capcut", "foryourpage", "youtube", "youtubeshorts",
}
STOPWORDS = set("""
a al algo ante antes como con contra cual cuando de del desde donde dos el ella ellos en entre era es esa ese
eso esta este esto estos fue ha hay la las le les lo los mas me mi mis muy ni no nos o otra otro para pero por
porque que quien se ser si sin sobre son su sus te tiene tu tus un una uno unos y ya yo the and for you your with
this that are was have from not but all can just how what why when who will about more out get our it is in of to
on my me so be at an as or if do no up we they his her its by
""".split())


def extraer_url(texto: str) -> tuple[str | None, str]:
    """Separa un enlace del resto del texto."""
    m = re.search(r"(https?://\S+|(?:www\.)?(?:tiktok|instagram|youtube)\.com/\S+|youtu\.be/\S+)", texto or "")
    if not m:
        return None, (texto or "").strip()
    url = m.group(1)
    if not url.startswith("http"):
        url = "https://" + url
    resto = (texto[: m.start()] + texto[m.end():]).strip(" ,;")
    return url, resto


def red_de_url(url: str) -> str | None:
    if "tiktok.com" in url:
        return "TikTok"
    if "instagram.com" in url:
        return "Instagram"
    if "youtube.com" in url or "youtu.be" in url:
        return "YouTube"
    return None


def tipo_de_enlace(url: str) -> str:
    """'video' o 'perfil'."""
    u = url.lower()
    if any(p in u for p in ("/video/", "/photo/", "vm.tiktok", "vt.tiktok", "/p/", "/reel/", "/reels/",
                            "/tv/", "/shorts/", "watch?v=", "youtu.be/")):
        return "video"
    return "perfil"


def _usuario_de_url(url: str) -> str:
    m = re.search(r"(?:tiktok\.com|instagram\.com|youtube\.com)/@?([^/?#]+)", url)
    return m.group(1) if m else ""


def _textos_video(url: str, red: str) -> tuple[list[str], str]:
    """Caption + hashtags del video de referencia, y su autor."""
    if red == "Instagram":
        m = re.search(r"/(?:p|reel|reels|tv)/([^/?#]+)", url)
        if m and apify_token():
            try:
                items = _instagram_apify(url.split("?")[0], 1)
                if items:
                    return [items[0].get("caption") or ""], items[0].get("ownerUsername") or ""
            except ErrorScraper:
                pass
        if m:
            try:
                import instaloader

                L = instaloader.Instaloader(quiet=True)
                post = instaloader.Post.from_shortcode(L.context, m.group(1))
                return [post.caption or ""], post.owner_username
            except Exception:
                pass
    info = _detalle_youtube(url) or {}
    texto = " ".join(filter(None, [info.get("title"), info.get("description"), " ".join(info.get("tags") or [])]))
    return [texto] if texto.strip() else [], (info.get("uploader") or info.get("channel") or "")


def _textos_perfil(url: str, red: str) -> tuple[list[str], str]:
    """Captions de los últimos videos del perfil de referencia."""
    usuario = _usuario_de_url(url)
    if red == "TikTok":
        from scrapers import tiktok

        videos = tiktok(f"@{usuario}", limite=10, pausa=0)
        return [v["descripcion"] for v in videos], usuario
    if red == "Instagram":
        # Apify primero: Instagram bloquea a Instaloader en servidores (versión web) y pide iniciar sesión.
        if apify_token():
            try:
                items = _instagram_apify(f"https://www.instagram.com/{usuario}/", 10)
                textos = [i.get("caption") or "" for i in items]
                if any(t.strip() for t in textos):
                    return textos, usuario
            except ErrorScraper:
                pass
        from scrapers import instagram_cuenta

        videos = instagram_cuenta(usuario, limite=10, pausa=0.5)
        return [v["descripcion"] for v in videos], usuario
    # YouTube: títulos de sus Shorts
    import yt_dlp

    base = url.split("?")[0].rstrip("/")
    for sufijo in ("/shorts", "/videos"):
        if base.endswith(sufijo):
            base = base[: -len(sufijo)]
    opciones = {"quiet": True, "no_warnings": True, "extract_flat": True, "ignoreerrors": True, "playlistend": 15}
    with yt_dlp.YoutubeDL(opciones) as ydl:
        info = ydl.extract_info(base + "/shorts", download=False) or {}
    titulos = [e.get("title") or "" for e in (info.get("entries") or []) if e]
    return titulos, usuario or (info.get("channel") or "")


def _frase_principal(texto: str, n: int = 2) -> str:
    """Primeras palabras con contenido de la primera frase del caption (sin hashtags ni menciones)."""
    limpio = re.sub(r"#\w+|@\w+|https?://\S+", " ", (texto or "").lower())
    for frase in re.split(r"[.!?\n]+", limpio):
        palabras = [w for w in re.findall(r"[a-záéíóúñü]{4,}", frase) if w not in STOPWORDS]
        if len(palabras) >= 2:
            return " ".join(palabras[:n])
    return ""


def _terminos_heuristicos(textos: list[str]) -> list[str]:
    """Sin IA: la idea principal del caption primero, después el hashtag más repetido."""
    from collections import Counter

    terminos = []
    frases = Counter(f for f in (_frase_principal(t) for t in textos) if f)
    terminos += [f for f, _ in frases.most_common(2 if len(textos) > 1 else 1)]
    hashtags = Counter()
    for t in textos:
        for h in re.findall(r"#(\w+)", t or ""):
            h = h.lower()
            if h not in GENERICOS and "tiktok" not in h and len(h) > 2:
                hashtags[h] += 1
    repetidos = [h for h, c in hashtags.most_common(2) if c >= 2]  # en un perfil, lo que más repite es su tema
    if repetidos:
        terminos = repetidos + terminos
    for h, _ in hashtags.most_common(3):
        if len(terminos) >= 2:
            break
        if not any(h in t.replace(" ", "") for t in terminos):
            terminos.append(h)
    return list(dict.fromkeys(terminos))[:2]


def terminos_de_textos(textos: list[str]) -> list[str]:
    """Usa Claude para entender el tema; si no está disponible, usa hashtags y palabras frecuentes."""
    textos = [t for t in textos if t and t.strip()]
    if not textos:
        return []
    try:
        import ai

        terminos = ai.temas_de_busqueda(textos)
        if terminos:
            return terminos[:3]
    except Exception:
        pass
    return _terminos_heuristicos(textos)


def entender_consulta(consulta: str) -> dict:
    """Convierte lo que escribió el usuario en términos de búsqueda.

    - Texto: se usa tal cual (varios temas separados por comas).
    - Enlace de video o perfil: se lee de qué trata y se buscan OTROS creadores con contenido similar.
    """
    url, resto = extraer_url(consulta)
    terminos = [t.strip() for t in re.split(r"[,\n]", resto) if t.strip()]
    info = {"terminos": terminos, "url": url, "red_url": None, "tipo": None, "autor_ref": None}
    if not url:
        return info
    red = red_de_url(url)
    if not red:
        raise ErrorScraper("Ese enlace no es de TikTok, Instagram ni YouTube.")
    tipo = tipo_de_enlace(url)
    try:
        textos, autor = _textos_video(url, red) if tipo == "video" else _textos_perfil(url, red)
    except ErrorScraper:
        raise
    except Exception as e:
        raise ErrorScraper(f"No pude leer ese enlace. Prueba escribiendo el tema. Detalle: {e}")
    nuevos = terminos_de_textos(textos)
    clave_autor = re.sub(r"\W", "", (autor or "").lower())
    if clave_autor:
        nuevos = [t for t in nuevos if clave_autor[:6] not in re.sub(r"\W", "", t.lower())]
    info.update(red_url=red, tipo=tipo, autor_ref=(autor or "").lstrip("@"))
    info["terminos"] = (terminos + [t for t in nuevos if t not in terminos])[:3]
    if not info["terminos"] and not (tipo == "video" and red == "TikTok"):
        raise ErrorScraper(
            "No pude entender de qué trata esa referencia (no tiene descripción). "
            "Escribe el tema junto al enlace, por ejemplo: «cerámica https://...»."
        )
    return info


# ---------------------------------------------------------------- Punto de entrada
def buscar(red: str, consulta: str, cantidad: int = 20, periodo: str = "Cualquier fecha",
           descargar_tiktok: bool = True, min_vistas: int = 0) -> tuple[list[dict], dict]:
    """Devuelve (videos, info de la búsqueda)."""
    info = entender_consulta(consulta)
    terminos = info["terminos"]
    if not terminos and not info["url"]:
        raise ErrorScraper("Escribe un tema o pega un enlace.")

    relacionado = info["url"] if (red == "TikTok" and info["tipo"] == "video" and info["red_url"] == "TikTok") else None
    fuentes = max(len(terminos) + (1 if relacionado else 0), 1)
    por_fuente = max(-(-cantidad // fuentes), 5)  # la cantidad elegida es el total, repartido entre búsquedas
    if red == "TikTok":
        videos = buscar_tiktok(terminos, por_fuente, periodo, descargar_tiktok, relacionado)
    elif red == "Instagram":
        videos = buscar_instagram(terminos, por_fuente, periodo, min_vistas)
    else:
        videos = buscar_youtube(terminos, por_fuente, periodo)

    autor_ref = (info.get("autor_ref") or "").lower()
    vistos, unicos = set(), []
    for v in videos:
        if v["vistas"] < min_vistas:
            continue
        if autor_ref and v["autor"].lower().lstrip("@") == autor_ref:
            continue  # buscamos contenido similar de OTROS creadores
        if v["url"] and v["url"] not in vistos:
            vistos.add(v["url"])
            unicos.append(v)
    return unicos, info


# ---------------------------------------------------------------- Métricas de tu publicación
ACTOR_INSTAGRAM_POST = "apify/instagram-scraper"


def _instagram_apify(url: str, limite: int) -> list[dict]:
    """Publicaciones de un perfil o post público de Instagram vía Apify (~0,003 USD por publicación)."""
    items = _correr_actor(
        ACTOR_INSTAGRAM_POST,
        {"directUrls": [url], "resultsType": "posts", "resultsLimit": limite, "addParentData": False},
        limite, 0.5,
    )
    return [i for i in items if not i.get("error")]


def metricas_publicacion(url: str) -> dict:
    """Lee las métricas reales de una publicación tuya a partir de su enlace (no se editan a mano)."""
    red = red_de_url(url or "")
    if not red:
        raise ErrorScraper("Ese enlace no es de TikTok, Instagram ni YouTube.")

    if red == "Instagram":
        items = _correr_actor(
            ACTOR_INSTAGRAM_POST,
            {"directUrls": [url.split("?")[0]], "resultsType": "posts", "resultsLimit": 1, "addParentData": False},
            1, 0.5,
        )
        if not items or items[0].get("error"):
            raise ErrorScraper("No pude leer esa publicación de Instagram. Revisa que el enlace sea correcto y la cuenta pública.")
        i = items[0]
        vistas = max(i.get("videoPlayCount") or 0, i.get("videoViewCount") or 0, i.get("igPlayCount") or 0)
        return {"vistas": vistas, "likes": max(i.get("likesCount") or 0, 0), "comentarios": i.get("commentsCount") or 0,
                "compartidos": i.get("sharesCount") or 0, "guardados": i.get("savesCount") or 0}

    if red == "TikTok":
        items = _correr_actor(
            ACTOR_TIKTOK,
            {"postURLs": [url], "resultsPerPage": 1, "shouldDownloadVideos": False, "shouldDownloadCovers": False,
             "proxyCountryCode": "None"},
            1, 0.5,
        )
        if not items:
            raise ErrorScraper("No pude leer ese video de TikTok. Revisa que el enlace sea correcto.")
        i = items[0]
        return {"vistas": i.get("playCount") or 0, "likes": i.get("diggCount") or 0,
                "comentarios": i.get("commentCount") or 0, "compartidos": i.get("shareCount") or 0,
                "guardados": i.get("collectCount") or 0}

    info = _detalle_youtube(url)
    if not info:
        raise ErrorScraper("No pude leer ese video de YouTube.")
    return {"vistas": info.get("view_count") or 0, "likes": info.get("like_count") or 0,
            "comentarios": info.get("comment_count") or 0, "compartidos": 0, "guardados": 0}
