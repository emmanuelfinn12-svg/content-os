"""Motor de IA de Content OS (API de Anthropic / Claude).

Todas las llamadas usan salidas estructuradas (Pydantic) para que la app
pueda guardar el resultado en SQLite y mostrarlo campo por campo.
"""
import json
import os
from typing import List, Literal

import anthropic
from pydantic import BaseModel, Field

MODELO = "claude-sonnet-5-5"
BETA_FALLBACK = "server-side-fallback-2026-07-01"


class ErrorIA(Exception):
    """Error con mensaje amigable para mostrar en la UI."""


# ---------- Esquemas ----------
Embudo = Literal["TOFU", "MOFU", "BOFU"]


class AnalisisVideo(BaseModel):
    factor_exito: str = Field(description="Por qué funcionó este video, en 2-4 frases concretas")
    hook: str = Field(description="El gancho de los primeros 3 segundos, citado o descrito")
    tipo_hook: str = Field(description="Storytelling, Negativo, Nueva creencia, Shock, Actualización o Contra corriente")
    problema: str
    solucion: str
    formato: str = Field(description="Formato del video: talking head, voz en off, tutorial, POV, etc.")
    cta: str
    etapa_embudo: Embudo
    justificacion_embudo: str


class Idea(BaseModel):
    tema: str
    angulo: str
    problema: str
    solucion: str
    cta: str
    etapa_embudo: Embudo


class ListaIdeas(BaseModel):
    ideas: List[Idea] = Field(description="Entre 3 y 5 ideas")


class Guion(BaseModel):
    tipo_hook: str = Field(description="Storytelling, Negativo, Nueva creencia, Shock, Actualización o Contra corriente")
    hook: str = Field(description="Máximo 3-5 segundos hablados")
    contexto: str
    por_que_del_problema: str
    historia: str
    resolver_la_promesa: str
    conclusion: str = Field(description="Cierre de bucle: conecta con el hook")
    cta: str = Field(description="Vende el resultado, directo o indirecto")
    texto_en_pantalla: List[str] = Field(description="Textos cortos sugeridos para pantalla")
    duracion_estimada_seg: int


class AnalisisResultados(BaseModel):
    veredicto: Literal["Superó la meta", "Cumplió la meta", "Por debajo de la meta"]
    resumen: str
    por_que: List[str] = Field(description="Causas probables del rendimiento")
    aprendizajes: List[str]


class TemasBusqueda(BaseModel):
    terminos: List[str] = Field(
        description="2 o 3 búsquedas cortas (2 a 4 palabras) que alguien escribiría en TikTok o Instagram "
                    "para encontrar videos sobre el mismo tema, en el idioma del contenido"
    )


class Optimizacion(BaseModel):
    mantener: List[str]
    optimizar: List[str]
    dejar_de_hacer: List[str]
    cuello_de_botella: str = Field(description="Etapa del proceso que más tiempo consume y cómo reducirla")


# ---------- Cliente ----------
def _api_key() -> str | None:
    try:
        import streamlit as st

        if "ANTHROPIC_API_KEY" in st.secrets:
            return st.secrets["ANTHROPIC_API_KEY"]
    except Exception:
        pass
    return os.environ.get("ANTHROPIC_API_KEY")


def hay_credenciales() -> bool:
    return bool(_api_key())


def _cliente() -> anthropic.Anthropic:
    key = _api_key()
    # Sin key explícita, el SDK busca credenciales en el entorno (ej. `ant auth login`).
    return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()


SISTEMA = (
    "Eres un estratega de contenido para redes sociales (TikTok, Instagram Reels) que habla "
    "español neutro latinoamericano. Eres concreto, evitas frases genéricas y clichés de IA, "
    "y basas cada afirmación en los datos que te dan."
)


def _llamar(esquema: type[BaseModel], prompt: str, esfuerzo: str = "medium"):
    try:
        resp = _cliente().beta.messages.parse(
            model=MODELO,
            max_tokens=16000,
            system=SISTEMA,
            messages=[{"role": "user", "content": prompt}],
            output_format=esquema,
            output_config={"effort": esfuerzo},
            betas=[BETA_FALLBACK],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        raise ErrorIA("La API Key de Anthropic no es válida. Revisa .streamlit/secrets.toml.")
    except anthropic.PermissionDeniedError:
        raise ErrorIA("Tu API Key no tiene permisos para este modelo.")
    except anthropic.RateLimitError:
        raise ErrorIA("Límite de uso alcanzado. Espera un momento y vuelve a intentar.")
    except anthropic.BadRequestError as e:
        if "credit balance" in str(e.message).lower():
            raise ErrorIA(
                "Tu cuenta de Anthropic no tiene saldo. Compra créditos en "
                "console.anthropic.com → Plans & Billing y vuelve a intentar."
            )
        raise ErrorIA(f"La solicitud fue rechazada por la API: {e.message}")
    except anthropic.APIStatusError as e:
        raise ErrorIA(f"Error del servidor de Anthropic ({e.status_code}). Intenta de nuevo.")
    except anthropic.APIConnectionError:
        raise ErrorIA("No hay conexión con la API de Anthropic. Revisa tu internet.")
    except TypeError as e:
        if "api_key" in str(e) or "auth" in str(e).lower():
            raise ErrorIA("Falta la API Key de Anthropic. Agrégala en .streamlit/secrets.toml.")
        raise

    if resp.stop_reason == "refusal":
        raise ErrorIA("Claude no pudo procesar este contenido. Prueba con otro video o texto.")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise ErrorIA("La respuesta de la IA llegó incompleta. Intenta de nuevo.")
    return resp.parsed_output


# ---------- Funciones del flujo ----------
def analizar_video(transcripcion: str, metricas: dict, nicho: str, descripcion: str = "", seguidores=None) -> dict:
    """Todos los análisis pasan por la Skill de Análisis (skill_analisis.py)."""
    import skill_analisis

    return skill_analisis.analizar(transcripcion, metricas, nicho, seguidores, descripcion)


def generar_ideas(analisis: dict, producto: str, nicho: str) -> ListaIdeas:
    prompt = f"""Con base en este análisis de un video viral, genera entre 3 y 5 ideas de contenido
adaptadas a MI producto. No copies el video: toma el mecanismo que lo hizo funcionar y llévalo a mi caso.
Mezcla etapas del embudo (TOFU, MOFU, BOFU).

NICHO: {nicho}
MI PRODUCTO / NEGOCIO: {producto or "(no especificado: usa el nicho)"}

ANÁLISIS DEL VIDEO DE REFERENCIA:
{json.dumps(analisis, ensure_ascii=False, indent=2)}"""
    return _llamar(ListaIdeas, prompt)


def generar_guion(idea: dict, producto: str, tono: str = "") -> Guion:
    prompt = f"""Escribe un guion de video corto (Reel/TikTok) a partir de esta idea.

IDEA: {json.dumps(idea, ensure_ascii=False, indent=2)}
MI PRODUCTO / NEGOCIO: {producto or "(no especificado)"}
TONO DESEADO: {tono or "cercano, directo, conversacional"}

Estructura obligatoria:
- HOOK (3-5 segundos máximo): de tipo Storytelling, Negativo, Nueva creencia, Shock, Actualización o Contra corriente.
- CUERPO: Contexto, el "por qué" del problema, historia, y resolver la promesa del hook.
- CONCLUSIÓN: cierre de bucle que conecte con el hook.
- CTA: vende el resultado (directo o indirecto), no el producto.

Escribe como habla una persona real frente a cámara: frases cortas, nada de lenguaje corporativo."""
    return _llamar(Guion, prompt, esfuerzo="high")


def analizar_resultados(metricas: dict, meta_vistas: int, guion: str, analisis_referencia: dict | None) -> AnalisisResultados:
    prompt = f"""Evalúa el rendimiento de este contenido publicado.

META DE VISTAS: {meta_vistas}
MÉTRICAS REALES: {json.dumps(metricas, ensure_ascii=False)}

GUION USADO:
{guion or "(no disponible)"}

ANÁLISIS DEL VIDEO DE REFERENCIA EN QUE SE BASÓ:
{json.dumps(analisis_referencia, ensure_ascii=False) if analisis_referencia else "(no disponible)"}

Compara el resultado con la meta, explica por qué funcionó o no (hook, retención, CTA, formato,
tasa de interacción) y da aprendizajes accionables."""
    return _llamar(AnalisisResultados, prompt)


def optimizar(historial: list[dict], promedios_tiempo: dict) -> Optimizacion:
    prompt = f"""Este es mi historial de piezas de contenido con métricas y análisis, y el tiempo
promedio (minutos) que me toma cada etapa de producción.

TIEMPOS PROMEDIO POR ETAPA: {json.dumps(promedios_tiempo, ensure_ascii=False)}

HISTORIAL:
{json.dumps(historial, ensure_ascii=False, indent=2)}

Dime qué mantener, qué optimizar y qué dejar de hacer, y cuál es mi cuello de botella."""
    return _llamar(Optimizacion, prompt, esfuerzo="high")


def temas_de_busqueda(textos: list[str]) -> list[str]:
    muestras = "\n---\n".join(t[:600] for t in textos[:10])
    prompt = f"""Estos son textos (descripciones/captions) de uno o varios videos de referencia.
Dime de qué tema tratan, como búsquedas cortas para encontrar videos SIMILARES de otros creadores.
No incluyas nombres de usuario, hashtags genéricos (fyp, viral, parati) ni marcas.

TEXTOS:
{muestras}"""
    return _llamar(TemasBusqueda, prompt, esfuerzo="low").terminos


def guion_a_texto(g: dict) -> str:
    textos = "\n".join(f"- {t}" for t in g.get("texto_en_pantalla", []))
    return f"""HOOK ({g.get('tipo_hook', '')}):
{g.get('hook', '')}

CUERPO
Contexto: {g.get('contexto', '')}
Por qué del problema: {g.get('por_que_del_problema', '')}
Historia: {g.get('historia', '')}
Resolver la promesa: {g.get('resolver_la_promesa', '')}

CONCLUSIÓN:
{g.get('conclusion', '')}

CTA:
{g.get('cta', '')}

TEXTO EN PANTALLA:
{textos}

Duración estimada: {g.get('duracion_estimada_seg', '?')} s"""
