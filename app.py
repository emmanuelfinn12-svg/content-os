"""Content OS: encuentra lo que ya funciona y conviértelo en tu próximo video.

Ejecutar con:  streamlit run app.py
"""
import os
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import ai
import buscador
import db
import estilo
import scrapers
import skill_analisis
import tareas
import transcriber

st.set_page_config(page_title="Content OS", page_icon="🎬", layout="wide", initial_sidebar_state="collapsed")
estilo.aplicar()

# Las búsquedas corren en otro hilo: dejamos las claves también en el entorno para que las lea.
for _clave in ("APIFY_TOKEN", "ANTHROPIC_API_KEY", "DATABASE_URL"):
    try:
        if _clave in st.secrets and not os.environ.get(_clave):
            os.environ[_clave] = st.secrets[_clave]
    except Exception:
        pass


def pedir_contrasena():
    """Si existe APP_PASSWORD en los secrets (versión web), la app pide contraseña antes de mostrarse."""
    try:
        clave = st.secrets.get("APP_PASSWORD", "")
    except Exception:
        clave = ""
    if not clave or st.session_state.get("autenticado"):
        return
    import hmac

    st.markdown('<div class="hero"><h1>Content <span class="acento">OS</span></h1>'
                "<p>Escribe la contraseña para entrar.</p></div>", unsafe_allow_html=True)
    _, centro, _ = st.columns([1, 2, 1])
    with centro.form("login", border=False):
        escrita = st.text_input("Contraseña", type="password", label_visibility="collapsed", placeholder="Contraseña")
        if st.form_submit_button("Entrar", type="primary", width="stretch"):
            if hmac.compare_digest(escrita.strip().encode(), str(clave).strip().encode()):
                st.session_state["autenticado"] = True
                st.rerun()
            st.error("Contraseña incorrecta.")
    st.stop()


pedir_contrasena()


@st.cache_resource(show_spinner=False)
def _preparar_base_de_datos(destino: str):
    db.init_db()  # crea las tablas una sola vez por servidor (no en cada clic)
    return True


try:
    _preparar_base_de_datos(db.database_url() or str(db.DB_PATH))
except db.ErrorBaseDatos as e:
    st.error(f"**No se pudo conectar con la base de datos.** {e}", icon="🗄️")
    st.caption("Después de corregir DATABASE_URL en Settings → Secrets, recarga esta página.")
    st.stop()

# Pasos de una pieza de contenido (lo que ve el usuario) ↔ etapa guardada en la base de datos
PASOS = ["Análisis", "Ideas", "Guion", "Grabar", "Editar", "Publicar", "Resultados"]
ETAPA_A_PASO = {
    "Investigación": "Análisis", "Adaptación": "Ideas", "Guion": "Guion", "Grabación": "Grabar",
    "Edición": "Editar", "Publicación": "Publicar", "Análisis": "Resultados", "Optimización": "Resultados",
}
ETIQUETAS_TIEMPO = {
    "investigacion": "Investigación", "adaptacion": "Ideas", "guion": "Guion",
    "grabacion": "Grabación", "edicion": "Edición",
}
TOPE_AUTO_MIN = 240  # los cronómetros automáticos no suman más de 4 h por tramo


def error(e):
    st.error(str(e), icon="😕")

ESPERA = {"TikTok": "≈1 min", "Instagram": "≈20 s", "YouTube": "≈15 s"}


def sesion_id() -> str:
    from streamlit.runtime.scriptrunner import get_script_run_ctx

    ctx = get_script_run_ctx()
    return ctx.session_id if ctx else "local"


def _revisar_busqueda(en_descubrir: bool):
    sid = sesion_id()
    t = tareas.estado(sid)
    if not t:
        return
    if not t["futuro"].done():
        if en_descubrir:
            seg = int(time.time() - t["inicio"])
            st.markdown(
                f'<div class="kpi">⏳ <b style="display:inline;font-size:1rem">Buscando en {t["red"]}…</b> '
                f'<span>{seg} s · suele tardar {ESPERA.get(t["red"], "")}. Puedes ir a otra sección, '
                f"te aviso cuando termine.</span></div>",
                unsafe_allow_html=True,
            )
        return
    r = tareas.recoger(sid)
    if not r:
        return
    if r["error"]:
        st.session_state["error_busqueda"] = str(r["error"])
        if not en_descubrir:
            st.toast("No se pudo completar la búsqueda. Mira el detalle en Descubrir.", icon="😕")
    else:
        st.session_state["resultados"] = r["videos"]
        st.session_state["busqueda_info"] = r["info"]
        if not en_descubrir:
            st.toast(f"Búsqueda lista: {len(r['videos'])} videos en {r['red']}. Ve a Descubrir para verlos.", icon="✅")
    if en_descubrir:
        st.rerun()


def vigilar_busqueda(en_descubrir: bool):
    """Revisa cada 2 s si la búsqueda terminó (solo mientras hay una en curso)."""
    activo = tareas.en_curso(sesion_id())
    st.fragment(_revisar_busqueda, run_every=2 if activo else None)(en_descubrir)


# ---------------------------------------------------------------- Cronómetros
def iniciar_auto(clave: str):
    st.session_state.setdefault(clave, time.time())


def cerrar_auto(clave: str, cid: int, etapa: str) -> float:
    inicio = st.session_state.pop(clave, None)
    if not inicio:
        return 0.0
    minutos = min((time.time() - inicio) / 60, TOPE_AUTO_MIN)
    db.sumar_tiempo(cid, etapa, minutos)
    return minutos


def cronometro_manual(etapa: str, cid: int, verbo: str, al_terminar=None):
    clave = f"timer_{etapa}_{cid}"
    pieza = db.get_contenido(cid)
    acumulado = pieza[db.COLUMNAS_TIEMPO[etapa]] or 0
    inicio = st.session_state.get(clave)
    c1, c2 = st.columns([1, 3], vertical_alignment="center")
    if inicio is None:
        if c1.button(f"▶ Empezar a {verbo}", key=f"ini_{clave}", type="primary"):
            st.session_state[clave] = time.time()
            st.rerun()
        c2.markdown(f'<span class="muted">Tiempo registrado: {acumulado:.0f} min</span>', unsafe_allow_html=True)
    else:
        if c1.button("■ Terminar", key=f"fin_{clave}", type="primary"):
            minutos = (time.time() - st.session_state.pop(clave)) / 60
            db.sumar_tiempo(cid, etapa, minutos)
            if al_terminar:
                al_terminar()
            st.toast(f"Guardado: {minutos:.0f} min")
            st.rerun()
        c2.markdown(
            f'<span class="chip acento">● En curso desde las {datetime.fromtimestamp(inicio):%H:%M}</span>',
            unsafe_allow_html=True,
        )


def nicho_usuario(nicho: str = "") -> str:
    """Lo que la Skill de Análisis recibe como «Nicho/Producto del usuario»."""
    partes = [db.get_config("producto").strip(), (nicho or "").strip()]
    return " · ".join(x for x in partes if x)


def mostrar_analisis(a: dict):
    """Muestra el resultado de la Skill de Análisis de forma visual (no el JSON)."""
    if "factor_principal_exito" not in a:  # análisis antiguo, antes de la Skill
        st.caption("Este análisis es de una versión anterior. Vuelve a analizar para verlo completo.")
        return
    etiquetas = [a["etapa_embudo"], a["formato_video"][:60]]
    etiquetas.append("Formato común en el nicho" if a["formato_comun_en_nicho"] else "Formato poco común en el nicho")
    st.markdown(estilo.chips(etiquetas, acento=True), unsafe_allow_html=True)
    st.markdown(f"**🏆 Factor principal de éxito**\n\n{a['factor_principal_exito']}")
    st.markdown(f"**🎣 Hook exacto (primeros 3 s)**\n\n> {a['hook_exacto']}")
    c1, c2 = st.columns(2)
    c1.markdown(f"**Problema**\n\n{a['problema']}")
    c2.markdown(f"**Solución**\n\n{a['solucion']}")
    c1.markdown(f"**CTA**\n\n{a['cta']}")
    c2.markdown(f"**📊 Métricas vs. seguidores**\n\n{a['analisis_metricas_vs_seguidores']}")
    with st.expander("Estructura del guion"):
        d = a["desglose_estructura"]
        st.markdown(f"**Hook:** {d['hook']}\n\n**Cuerpo:** {d['cuerpo']}\n\n"
                    f"**Solución / cierre:** {d['solucion_cierre']}\n\n**CTA:** {d['cta_cierre']}")
    st.markdown(f"**🧪 Test de formato:** {a['sugerencia_test_formatos']}")


# =====================================================================
# DESCUBRIR
# =====================================================================
def transcripcion_de_video(v: dict) -> str:
    """Texto del video (no se muestra: solo alimenta la Skill de Análisis). Se guarda para no repetirlo."""
    guardado = db.get_video(v["url"]) or {}
    texto = guardado.get("transcripcion") or v.get("transcripcion_plataforma")
    if not texto and v.get("subtitulos_url"):
        texto = buscador.subtitulos_vtt(v["subtitulos_url"])
    if not texto and v.get("es_video"):
        try:
            texto = transcriber.transcribir(v)
        except Exception:
            texto = ""
    if texto and not guardado.get("transcripcion"):
        db.actualizar_video(v["url"], transcripcion=texto)
    return texto or ""


def analisis_de_video(v: dict, nicho: str) -> dict | None:
    """Devuelve el análisis guardado del video o lo hace en el momento con la Skill de Análisis."""
    guardado = db.get_video(v["url"]) or {}
    previo = db.cargar_json(guardado.get("analisis_ia"))
    if previo and "factor_principal_exito" in previo:
        return previo
    if not guardado:
        db.guardar_video(v)
    with st.spinner("Analizando por qué funcionó este video… (unos 20 s)"):
        try:
            texto = transcripcion_de_video(v)
            return skill_analisis.analizar_video_guardado(v["url"], nicho, texto)
        except ai.ErrorIA as e:
            error(e)
            return None


@st.dialog("Video", width="large")
def ver_video(v: dict):
    izq, der = st.columns([1, 1.15], gap="large")
    with izq:
        if v["red"] == "YouTube":
            st.video(f"https://www.youtube.com/watch?v={v['id']}")
        else:
            if not v.get("archivo") and v.get("es_video"):
                with st.spinner("Cargando video…"):
                    try:
                        v["archivo"] = scrapers.descargar_mp4(v)
                    except scrapers.ErrorScraper:
                        v["archivo"] = None
            if v.get("archivo"):
                st.video(v["archivo"])
            elif v.get("miniatura"):
                st.image(v["miniatura"])
        st.link_button(f"Abrir en {v['red']}", v["url"], width="stretch")

    with der:
        st.markdown(f"### @{v['autor']}")
        ratio = v["vistas"] / v["seguidores"] if v.get("seguidores") else None
        etiquetas = [f"▶ {estilo.compacto(v['vistas'])} vistas", f"♥ {estilo.compacto(v['likes'])}",
                     f"💬 {estilo.compacto(v['comentarios'])}"]
        if v.get("compartidos"):
            etiquetas.append(f"↗ {estilo.compacto(v['compartidos'])}")
        st.markdown(estilo.chips(etiquetas), unsafe_allow_html=True)
        if ratio:
            st.markdown(
                estilo.chips([f"×{ratio:.1f} vistas vs. seguidores ({estilo.compacto(v['seguidores'])})"], acento=True),
                unsafe_allow_html=True,
            )
        if v.get("descripcion"):
            st.caption(v["descripcion"][:280])

        if st.button("✨ Crear mi versión de este video", type="primary", width="stretch"):
            busqueda = st.session_state.get("busqueda_info") or {}
            nicho = ", ".join(busqueda.get("terminos") or [])
            titulo = (v["descripcion"].split("\n")[0][:60] or f"Video de @{v['autor']}").strip()
            cid = db.crear_contenido(titulo, nicho)
            guardado = db.get_video(v["url"]) or {}
            db.actualizar_contenido(cid, video_referencia=v["url"], transcripcion=guardado.get("transcripcion") or "")
            previo = db.cargar_json(guardado.get("analisis_ia"))
            if previo and "factor_principal_exito" in previo:
                db.actualizar_contenido(cid, analisis_ia=previo)
            if "inicio_investigacion" in st.session_state:
                cerrar_auto("inicio_investigacion", cid, "investigacion")
            st.session_state["pieza_id"] = cid
            st.session_state["ir_a_paso"] = "Análisis"
            st.switch_page(PAGINA_CONTENIDOS)

        busqueda = st.session_state.get("busqueda_info") or {}
        analisis = analisis_de_video(v, nicho_usuario(", ".join(busqueda.get("terminos") or [])))
        if analisis:
            st.markdown("#### Por qué funcionó")
            mostrar_analisis(analisis)


def pagina_descubrir():
    st.markdown(
        '<div class="hero"><h1>Encuentra lo que <span class="acento">ya funciona</span></h1>'
        "<p>Escribe un tema o pega el enlace de un video o perfil que te guste.</p></div>",
        unsafe_allow_html=True,
    )
    with st.container(key="busqueda"):
        g = st.session_state.setdefault("busqueda_guardada", {  # se recuerda al cambiar de sección
            "consulta": "", "red": "TikTok", "cantidad": 20, "periodo": "Cualquier fecha",
            "min_vistas": 10_000, "descargar": True,
        })
        with st.form("form_busqueda", border=False):
            c1, c2 = st.columns([6, 1], vertical_alignment="bottom")
            consulta = c1.text_input(
                "Buscar", value=g["consulta"], label_visibility="collapsed",
                placeholder="Ej.: talleres de cerámica   ·   o pega un enlace de TikTok, Instagram o YouTube",
            )
            enviar = c2.form_submit_button("Buscar", type="primary", width="stretch")
            c3, c4 = st.columns([4, 1], vertical_alignment="center")
            red = c3.segmented_control(
                "Red", ["TikTok", "Instagram", "YouTube"], default=g["red"], label_visibility="collapsed",
            )
            with c4.popover("Filtros", width="stretch"):
                cantidad = st.select_slider("Cantidad de videos", [10, 20, 30, 50], value=g["cantidad"])
                periodo = st.selectbox("Publicados", list(buscador.DIAS_PERIODO),
                                       index=list(buscador.DIAS_PERIODO).index(g["periodo"]))
                min_vistas = st.select_slider(
                    "Mínimo de vistas", [0, 1_000, 10_000, 50_000, 100_000, 500_000, 1_000_000],
                    value=g["min_vistas"], format_func=estilo.compacto,
                )
                descargar = st.toggle("TikTok: guardar los videos para verlos aquí", value=g["descargar"],
                                      help="Cuesta ≈0,0013 USD extra por video.")

    st.markdown(
        '<p class="muted" style="text-align:center;font-size:.85rem">'
        "TikTok ≈ 0,10 USD · Instagram ≈ 0,02 USD · YouTube gratis (por búsqueda de 20 videos)</p>",
        unsafe_allow_html=True,
    )

    if enviar:
        st.session_state["busqueda_guardada"] = {
            "consulta": consulta, "red": red or "TikTok", "cantidad": cantidad, "periodo": periodo,
            "min_vistas": min_vistas, "descargar": descargar,
        }
        if not consulta.strip():
            st.warning("Escribe un tema o pega un enlace.")
        elif tareas.iniciar(sesion_id(), red or "TikTok", consulta, cantidad, periodo, descargar, int(min_vistas)):
            st.session_state.setdefault("inicio_investigacion", time.time())
        else:
            st.info("Ya hay una búsqueda en curso. Espera a que termine.")

    vigilar_busqueda(en_descubrir=True)

    if msg := st.session_state.pop("error_busqueda", None):
        error(msg)
    videos = st.session_state.get("resultados")
    if videos is None:
        return
    info = st.session_state.get("busqueda_info") or {}
    if not videos:
        st.markdown('<div class="vacio">No encontré videos. Prueba con otras palabras o baja el mínimo de vistas en Filtros.</div>',
                    unsafe_allow_html=True)
        return

    st.write("")
    cab1, cab2 = st.columns([3, 2], vertical_alignment="bottom")
    with cab1:
        if info.get("autor_ref"):
            st.markdown(f"#### Contenido similar a @{info['autor_ref']}")
        else:
            st.markdown(f"#### {len(videos)} videos que están funcionando")
        if info.get("terminos"):
            st.markdown(estilo.chips(info["terminos"], acento=True), unsafe_allow_html=True)
    orden = cab2.segmented_control(
        "Ordenar", ["Más virales", "Más vistas", "Sorpresas"], default="Más virales",
        label_visibility="collapsed", help="Sorpresas: videos con muchas más vistas que seguidores tiene su autor.",
    )
    if orden == "Más vistas":
        videos = sorted(videos, key=lambda x: x["vistas"], reverse=True)
    elif orden == "Sorpresas":
        videos = sorted(videos, key=lambda x: (x["vistas"] / x["seguidores"]) if x.get("seguidores") else 0, reverse=True)

    por_fila = 5
    with st.container(key="grilla"):  # en el celular se ven 2 por fila (ver estilo.py)
        for inicio in range(0, len(videos), por_fila):
            cols = st.columns(por_fila)
            for col, v in zip(cols, videos[inicio:inicio + por_fila]):
                with col:
                    st.markdown(estilo.tarjeta(v), unsafe_allow_html=True)
                    if st.button("Ver", key=f"ver_{v['red']}_{v['id']}", width="stretch"):
                        ver_video(v)


# =====================================================================
# MIS CONTENIDOS
# =====================================================================
def _auto(clave: str, tarea, mensaje: str) -> bool:
    """Ejecuta una tarea de IA automáticamente una sola vez. Si falla, no reintenta en bucle:
    muestra el error y un botón para reintentar."""
    if st.session_state.get(f"fallo_{clave}"):
        error(st.session_state[f"fallo_{clave}"])
        if st.button("Reintentar", key=f"reintentar_{clave}"):
            st.session_state.pop(f"fallo_{clave}")
            st.rerun()
        return False
    with st.spinner(mensaje):
        try:
            tarea()
            return True
        except ai.ErrorIA as e:
            st.session_state[f"fallo_{clave}"] = str(e)
            st.rerun()


def asegurar_analisis(p: dict) -> dict | None:
    """El análisis del video de referencia; si falta, lo hace la Skill de Análisis automáticamente."""
    analisis = db.cargar_json(p["analisis_ia"])
    if analisis and "factor_principal_exito" in analisis:
        return analisis
    if not p["video_referencia"]:
        st.info("Este contenido no tiene video de referencia. Créalo desde **Descubrir**.")
        return None
    previo = db.cargar_json((db.get_video(p["video_referencia"]) or {}).get("analisis_ia"))
    if previo and "factor_principal_exito" in previo:
        db.actualizar_contenido(p["id"], analisis_ia=previo)
        return previo

    def tarea():
        a = skill_analisis.analizar_video_guardado(p["video_referencia"], nicho_usuario(p["nicho"]),
                                                   p["transcripcion"] or None)
        db.actualizar_contenido(p["id"], analisis_ia=a)
        if p["etapa_actual"] == "Investigación":
            db.avanzar_etapa(p["id"], "Adaptación")

    if _auto(f"analisis_{p['id']}", tarea, "Analizando por qué funcionó el video… (unos 20 s)"):
        return db.cargar_json(db.get_contenido(p["id"])["analisis_ia"])
    return None


def paso_analisis(p: dict):
    if p["video_referencia"]:
        st.markdown(f'<span class="muted">Video de referencia:</span> [{p["video_referencia"]}]({p["video_referencia"]})',
                    unsafe_allow_html=True)
    analisis = asegurar_analisis(p)
    if analisis:
        mostrar_analisis(analisis)
        st.write("")
        if st.button("Ver ideas para mi marca →", type="primary"):
            st.session_state["ir_a_paso"] = "Ideas"
            st.rerun()


def paso_ideas(p: dict):
    analisis = asegurar_analisis(p)
    if not analisis:
        return
    cid = p["id"]
    seleccionada = db.cargar_json(p["idea_seleccionada"])
    if not seleccionada:
        iniciar_auto(f"auto_adapt_{cid}")
    if not db.get_config("producto"):
        st.warning("Cuéntame qué vendes en **Mi marca** para que las ideas sean para tu negocio.")

    def generar():
        ideas = ai.generar_ideas(analisis, db.get_config("producto"), nicho_usuario(p["nicho"]))
        db.actualizar_contenido(cid, ideas_ia=[i.model_dump() for i in ideas.ideas])

    ideas = db.cargar_json(p["ideas_ia"]) or []
    if not ideas:
        if _auto(f"ideas_{cid}", generar, "Pensando ideas para tu marca a partir de este video… (unos 20 s)"):
            st.rerun()
        return

    c1, c2 = st.columns([3, 1], vertical_alignment="center")
    c1.markdown("#### Elige la idea que quieres grabar")
    if c2.button("🔄 Otras ideas", width="stretch"):
        db.actualizar_contenido(cid, ideas_ia=[])
        st.rerun()
    for i, idea in enumerate(ideas):
        with st.container(border=True):
            elegida = seleccionada == idea
            st.markdown(estilo.chips([idea["etapa_embudo"]] + (["✓ Elegida"] if elegida else []), acento=True),
                        unsafe_allow_html=True)
            st.markdown(f"**{idea['tema']}**")
            st.markdown(f'<span class="muted">{idea["angulo"]}</span>', unsafe_allow_html=True)
            st.markdown(f"Problema: {idea['problema']}  \nSolución: {idea['solucion']}  \nCTA: {idea['cta']}")
            if elegida:
                if st.button("Ver el guion →", key=f"ver_guion_{cid}_{i}", type="primary"):
                    st.session_state["ir_a_paso"] = "Guion"
                    st.rerun()
            elif st.button("Usar esta idea", key=f"idea_{cid}_{i}", type="primary"):
                cerrar_auto(f"auto_adapt_{cid}", cid, "adaptacion")
                db.actualizar_contenido(cid, idea_seleccionada=idea, guion_final="")  # guion nuevo para la nueva idea
                st.session_state.pop(f"guion_txt_{cid}", None)
                db.avanzar_etapa(cid, "Guion")
                st.session_state["ir_a_paso"] = "Guion"
                st.rerun()


def paso_guion(p: dict):
    idea = db.cargar_json(p["idea_seleccionada"])
    if not idea:
        st.info("Elige una idea en el paso **Ideas**.")
        return
    cid = p["id"]
    clave = f"guion_txt_{cid}"
    iniciar_auto(f"auto_guion_{cid}")

    def generar():
        g = ai.generar_guion(idea, db.get_config("producto"), st.session_state.get(f"tono_{cid}", ""))
        texto = ai.guion_a_texto(g.model_dump())
        db.actualizar_contenido(cid, guion_final=texto)  # se guarda de inmediato; puedes editarlo después
        st.session_state[clave] = texto

    if not p["guion_final"]:
        if _auto(f"guion_{cid}", generar, "Escribiendo el guion de tu idea… (unos 30 s)"):
            st.rerun()
        return

    st.session_state.setdefault(clave, p["guion_final"])
    st.markdown(f"**{idea['tema']}** — <span class='muted'>{idea['angulo']}</span>", unsafe_allow_html=True)
    st.text_area("Guion", key=clave, height=460, label_visibility="collapsed")
    c1, c2, c3 = st.columns([1.2, 2, 1.2], vertical_alignment="bottom")
    if c1.button("Guardar y pasar a grabar →", type="primary"):
        cerrar_auto(f"auto_guion_{cid}", cid, "guion")
        db.actualizar_contenido(cid, guion_final=st.session_state[clave])
        db.avanzar_etapa(cid, "Grabación")
        st.session_state["ir_a_paso"] = "Grabar"
        st.rerun()
    c2.text_input("Tono para reescribir (opcional)", placeholder="Ej.: más cercano y con humor", key=f"tono_{cid}")
    if c3.button("🔄 Reescribir guion", width="stretch"):
        db.actualizar_contenido(cid, guion_final="")
        st.session_state.pop(clave, None)
        st.rerun()


def paso_checklist(p: dict, etapa: str, columna: str, verbo: str, items: list[str], siguiente: str, paso_sig: str):
    cid = p["id"]

    def terminar():
        db.avanzar_etapa(cid, siguiente)
        st.session_state["ir_a_paso"] = paso_sig

    cronometro_manual(etapa, cid, verbo, al_terminar=terminar)
    if p["guion_final"]:
        with st.expander("Ver guion"):
            st.text(p["guion_final"])
    estado = db.cargar_json(p[columna]) or {}
    nuevo = {item: st.checkbox(item, value=estado.get(item, False), key=f"{etapa}_{cid}_{item}") for item in items}
    if nuevo != estado:
        db.actualizar_contenido(cid, **{columna: nuevo})


def paso_publicar(p: dict):
    previa = datetime.strptime(p["fecha_publicacion"], "%Y-%m-%d %H:%M") if p["fecha_publicacion"] else datetime.now()
    with st.form(f"pub_{p['id']}", border=False):
        c1, c2, c3 = st.columns(3)
        fecha = c1.date_input("Fecha", value=previa.date())
        hora = c2.time_input("Hora", value=previa.time().replace(second=0, microsecond=0))
        redes = ["TikTok", "Instagram", "YouTube", "Facebook"]
        red = c3.selectbox("Red", redes, index=redes.index(p["red_publicacion"]) if p["red_publicacion"] in redes else 0)
        c4, c5 = st.columns([1, 2])
        meta = c4.number_input("Meta de vistas", min_value=0, step=1000, value=p["meta_vistas"] or 10000)
        url = c5.text_input("Enlace de la publicación", value=p["url_publicacion"] or "")
        if st.form_submit_button("Marcar como publicado", type="primary"):
            db.actualizar_contenido(
                p["id"], fecha_publicacion=datetime.combine(fecha, hora).strftime("%Y-%m-%d %H:%M"),
                red_publicacion=red, url_publicacion=url, meta_vistas=int(meta),
            )
            db.avanzar_etapa(p["id"], "Análisis")
            st.session_state["ir_a_paso"] = "Resultados"
            st.rerun()


def paso_resultados(p: dict):
    cid = p["id"]
    url = p["url_publicacion"] or ""
    if not url:
        st.markdown("#### ¿Dónde lo publicaste?")
        st.caption("Pega el enlace de tu publicación y traigo sus métricas reales de la red.")
        with st.form(f"url_pub_{cid}", border=False):
            c1, c2 = st.columns([5, 1], vertical_alignment="bottom")
            nuevo = c1.text_input("Enlace", label_visibility="collapsed",
                                  placeholder="https://www.instagram.com/reel/…  o  https://www.tiktok.com/@tu_cuenta/video/…")
            if c2.form_submit_button("Guardar", type="primary", width="stretch") and nuevo.strip():
                db.actualizar_contenido(cid, url_publicacion=nuevo.strip())
                st.rerun()
        return

    metricas = db.cargar_json(p["metricas_reales"]) or {}

    def traer():
        with st.spinner("Leyendo las métricas de tu publicación…"):
            try:
                m = buscador.metricas_publicacion(url)
                m["_actualizado"] = datetime.now().strftime("%d/%m/%Y %H:%M")
                db.actualizar_contenido(cid, metricas_reales=m)
                st.rerun()
            except scrapers.ErrorScraper as e:
                error(e)

    if not metricas:
        traer()
        return

    c1, c2 = st.columns([4, 1], vertical_alignment="center")
    c1.markdown(f'<span class="muted">Publicación:</span> [{url}]({url}) · '
                f'<span class="muted">actualizado {metricas.get("_actualizado", "")}</span>', unsafe_allow_html=True)
    if c2.button("🔄 Actualizar", width="stretch", help="Vuelve a leer las métricas desde la red (≈0,003 USD)."):
        traer()

    v = metricas.get("vistas", 0)
    cols = st.columns(5)
    for col, (clave, nombre) in zip(cols, [("vistas", "vistas"), ("likes", "me gusta"), ("comentarios", "comentarios"),
                                            ("compartidos", "compartidos"), ("guardados", "guardados")]):
        valor = metricas.get(clave)
        col.markdown(estilo.kpi(estilo.compacto(valor) if valor else "—", nombre), unsafe_allow_html=True)
    st.write("")

    meta = p["meta_vistas"] or 0
    if v:
        inter = sum(metricas.get(k, 0) for k in ("likes", "comentarios", "compartidos", "guardados"))
        k = st.columns(2)
        k[0].markdown(estilo.kpi(f"{v / meta * 100:.0f}%" if meta else "—", f"de la meta ({estilo.compacto(meta)} vistas)"),
                      unsafe_allow_html=True)
        k[1].markdown(estilo.kpi(f"{inter / v * 100:.1f}%", "interacción"), unsafe_allow_html=True)
        st.write("")
        if st.button("✨ ¿Por qué funcionó (o no)?", type="primary"):
            with st.spinner("Analizando resultados…"):
                try:
                    datos = {k2: v2 for k2, v2 in metricas.items() if not k2.startswith("_")}
                    r = ai.analizar_resultados(datos, meta, p["guion_final"] or "", db.cargar_json(p["analisis_ia"]))
                    db.actualizar_contenido(cid, analisis_resultados_ia=r.model_dump())
                    db.avanzar_etapa(cid, "Optimización")
                    st.rerun()
                except ai.ErrorIA as e:
                    error(e)
    r = db.cargar_json(p["analisis_resultados_ia"])
    if r:
        st.markdown(f"### {r['veredicto']}")
        st.write(r["resumen"])
        c1, c2 = st.columns(2)
        c1.markdown("**Por qué**\n" + "\n".join(f"- {x}" for x in r["por_que"]))
        c2.markdown("**Aprendizajes**\n" + "\n".join(f"- {x}" for x in r["aprendizajes"]))


def pagina_contenidos():
    piezas = db.listar_contenido()
    if not piezas:
        st.markdown("## Mis contenidos")
        st.markdown(
            '<div class="vacio">Aún no tienes contenidos.<br>Ve a <b>Descubrir</b>, abre un video que te guste '
            "y pulsa <b>Crear mi versión de este video</b>.</div>",
            unsafe_allow_html=True,
        )
        st.page_link(PAGINA_DESCUBRIR, label="Ir a Descubrir", icon=":material/explore:")
        return

    ids = [x["id"] for x in piezas]
    if st.session_state.get("pieza_id") not in ids:
        st.session_state["pieza_id"] = ids[0]
    nombres = {x["id"]: x["titulo"] for x in piezas}
    c1, c2 = st.columns([5, 1], vertical_alignment="bottom")
    cid = c1.selectbox("Contenido", ids, format_func=nombres.get, key="pieza_id", label_visibility="collapsed")
    with c2.popover("Opciones", width="stretch"):
        nuevo_titulo = st.text_input("Renombrar", value=db.get_contenido(cid)["titulo"])
        if st.button("Guardar nombre"):
            db.actualizar_contenido(cid, titulo=nuevo_titulo)
            st.rerun()
        if st.button("Eliminar este contenido", type="secondary"):
            db.eliminar_contenido(cid)
            st.session_state.pop("pieza_id", None)
            st.rerun()

    p = db.get_contenido(cid)
    clave_paso = f"paso_{cid}"
    if "ir_a_paso" in st.session_state:
        st.session_state[clave_paso] = st.session_state.pop("ir_a_paso")
    st.session_state.setdefault(clave_paso, ETAPA_A_PASO.get(p["etapa_actual"], "Análisis"))
    paso = st.segmented_control("Paso", PASOS, key=clave_paso, label_visibility="collapsed") or "Análisis"
    st.write("")

    if paso == "Análisis":
        paso_analisis(p)
    elif paso == "Ideas":
        paso_ideas(p)
    elif paso == "Guion":
        paso_guion(p)
    elif paso == "Grabar":
        paso_checklist(p, "grabacion", "checklist_grabacion", "grabar",
                       ["Hook grabado (varias tomas)", "Tomas principales", "Tomas de apoyo (B-roll)",
                        "Voz en off", "Buen audio e iluminación"], "Edición", "Editar")
    elif paso == "Editar":
        paso_checklist(p, "edicion", "checklist_edicion", "editar",
                       ["Cortes y ritmo", "Formato vertical 9:16", "Subtítulos", "Texto en pantalla",
                        "Música y efectos", "Exportado"], "Publicación", "Publicar")
    elif paso == "Publicar":
        paso_publicar(p)
    else:
        paso_resultados(p)


# =====================================================================
# RENDIMIENTO
# =====================================================================
def pagina_rendimiento():
    st.markdown("## Rendimiento")
    piezas = db.listar_contenido()
    publicadas = [x for x in piezas if x["fecha_publicacion"]]
    con_metricas = [x for x in piezas if x["metricas_reales"]]
    vistas = [(db.cargar_json(x["metricas_reales"]) or {}).get("vistas", 0) for x in con_metricas]
    k = st.columns(4)
    k[0].markdown(estilo.kpi(len(piezas), "contenidos"), unsafe_allow_html=True)
    k[1].markdown(estilo.kpi(len(publicadas), "publicados"), unsafe_allow_html=True)
    k[2].markdown(estilo.kpi(estilo.compacto(sum(vistas) / len(vistas)) if vistas else "—", "vistas promedio"),
                  unsafe_allow_html=True)
    promedios = db.promedios_tiempo()
    total = sum(promedios.values())
    k[3].markdown(estilo.kpi(f"{total:.0f} min" if total else "—", "por contenido"), unsafe_allow_html=True)

    st.markdown("#### ¿Dónde se va tu tiempo?")
    if total:
        df = pd.DataFrame({"Minutos": [round(promedios[c], 1) for c in ETIQUETAS_TIEMPO]},
                          index=list(ETIQUETAS_TIEMPO.values()))
        st.bar_chart(df, horizontal=True, color="#FF5A1F")
        cuello = df["Minutos"].idxmax()
        st.markdown(estilo.chips([f"Cuello de botella: {cuello} ({df.loc[cuello, 'Minutos'] / total * 100:.0f}% del tiempo)"],
                                 acento=True), unsafe_allow_html=True)
    else:
        st.markdown('<div class="vacio">Los tiempos aparecerán cuando avances tus contenidos.</div>',
                    unsafe_allow_html=True)

    st.markdown("#### Recomendaciones")
    if st.button("✨ ¿Qué mantener, mejorar y dejar de hacer?", type="primary", disabled=not con_metricas):
        historial = [{
            "titulo": x["titulo"], "nicho": x["nicho"],
            "idea": db.cargar_json(x["idea_seleccionada"]),
            "guion": (x["guion_final"] or "")[:1500],
            "metricas": db.cargar_json(x["metricas_reales"]), "meta_vistas": x["meta_vistas"],
            "veredicto": (db.cargar_json(x["analisis_resultados_ia"]) or {}).get("veredicto"),
        } for x in con_metricas]
        with st.spinner("Revisando tu historial…"):
            try:
                opt = ai.optimizar(historial, {ETIQUETAS_TIEMPO[c]: round(m, 1) for c, m in promedios.items()})
                db.set_config("ultima_optimizacion", opt.model_dump_json())
            except ai.ErrorIA as e:
                error(e)
    if not con_metricas:
        st.caption("Disponible cuando registres las métricas de al menos un contenido publicado.")
    opt = db.cargar_json(db.get_config("ultima_optimizacion"))
    if opt:
        c1, c2, c3 = st.columns(3)
        c1.markdown("**Mantener**\n" + "\n".join(f"- {x}" for x in opt["mantener"]))
        c2.markdown("**Mejorar**\n" + "\n".join(f"- {x}" for x in opt["optimizar"]))
        c3.markdown("**Dejar de hacer**\n" + "\n".join(f"- {x}" for x in opt["dejar_de_hacer"]))


# =====================================================================
# MI MARCA
# =====================================================================
def pagina_marca():
    st.markdown("## Mi marca")
    st.markdown('<p class="muted">La IA usa esto para adaptar las ideas y guiones a tu negocio.</p>',
                unsafe_allow_html=True)
    actual = db.get_config("producto")
    texto = st.text_area(
        "¿Qué vendes y a quién?", value=actual, height=160,
        placeholder="Ej.: Talleres de cerámica para principiantes en Quito. Clases de 2 h, $35, incluye materiales. "
                    "Para personas que quieren desconectarse del trabajo.",
    )
    if st.button("Guardar", type="primary"):
        db.set_config("producto", texto)
        st.toast("Guardado")
    st.divider()
    st.markdown("#### Conexiones")
    st.markdown(
        estilo.chips([
            ("✓ " if ai.hay_credenciales() else "✗ ") + "Claude (IA)",
            ("✓ " if buscador.apify_token() else "✗ ") + "Apify (TikTok e Instagram)",
            "✓ YouTube (gratis)",
        ]),
        unsafe_allow_html=True,
    )
    st.caption("Las claves se configuran en .streamlit/secrets.toml")


# =====================================================================
# Navegación
# =====================================================================
PAGINA_DESCUBRIR = st.Page(pagina_descubrir, title="Descubrir", icon=":material/explore:", default=True)
PAGINA_CONTENIDOS = st.Page(pagina_contenidos, title="Mis contenidos", icon=":material/movie:", url_path="contenidos")
PAGINA_RENDIMIENTO = st.Page(pagina_rendimiento, title="Rendimiento", icon=":material/insights:", url_path="rendimiento")
PAGINA_MARCA = st.Page(pagina_marca, title="Mi marca", icon=":material/storefront:", url_path="marca")

pagina = st.navigation([PAGINA_DESCUBRIR, PAGINA_CONTENIDOS, PAGINA_RENDIMIENTO, PAGINA_MARCA], position="top")
if pagina.url_path != PAGINA_DESCUBRIR.url_path:
    vigilar_busqueda(en_descubrir=False)  # avisa con un mensaje aunque estés en otra sección
pagina.run()
