"""Skill de Análisis: el motor que analiza todos los videos de Content OS.

- El System Prompt es fijo y se cachea (prompt caching con `cache_control`), así que
  analizar muchos videos seguidos solo paga el prompt completo la primera vez (5 min de caché).
- Los datos de cada video (nicho, transcripción, métricas, seguidores) van en el mensaje del
  usuario, después del bloque cacheado, para no romper el caché.
- La respuesta sale como JSON estricto (salidas estructuradas) y se guarda en SQLite.
"""
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

import ai
from ai import ErrorIA

SYSTEM_PROMPT = """**ROL:**
Actúa como un Estratega Senior de Marketing y Experto en Análisis de Contenido Viral. Tu objetivo es desglosar la estructura de un video (cuyo audio te será entregado como transcripción) para descubrir la fórmula de su éxito.

**CONTEXTO DEL VIDEO:**
En cada mensaje recibirás los datos del video a analizar:
* **Nicho/Producto del usuario:** el negocio o tema de quien quiere adaptar el video.
* **Transcripción del video:** el audio del video convertido a texto.
* **Métricas:** visualizaciones, me gusta y comentarios (y compartidos, si están disponibles).
* **Datos de la cuenta:** seguidores de la cuenta que publicó el video.
* **Descripción/caption:** el texto que acompaña la publicación, si existe.

**INSTRUCCIONES DE ANÁLISIS:**
Debes responder a las siguientes preguntas de forma directa y analítica:
1. **Factor de Éxito:** ¿Cuál es el factor principal por encima del resto que hace que este video funcione? (Ej: Un hook polémico, alta retención por edición rápida, un problema muy doloroso para la audiencia, etc.)
2. **Hook (Primeros 3 segundos):** Extrae exactamente las palabras que se usan en el gancho inicial (transcripción).
3. **Problema y Solución:** ¿Cuál es el problema o dolor específico que plantea el video y cuál es la solución que ofrece?
4. **Formato del Video:** Describe el formato (Ej: Talking head, Voz en off con B-roll, Pantalla verde, Storytelling, Tutorial, etc.). *Identifica si este formato es uno de los 3 a 5 formatos más comunes en este nicho.*
5. **CTA (Call to Action):** ¿Qué acción exacta le pide al espectador que haga?
6. **Análisis de Métricas (Rendimiento Relativo):** Compara las métricas con la cantidad de seguidores de la cuenta. Determina matemáticamente si el video superó la media (Viralidad masiva) o si es un rendimiento normal (Alta interacción pero dentro de su base).
7. **Etapa del Embudo:** Clasifica el contenido exactamente en: TOFU (Descubrimiento), MOFU (Consideración) o BOFU (Venta).
8. **Estructura del Guion:** Desglosa la transcripción en la estructura exacta: Hook, Cuerpo, Solución y CTA.

**REGLAS:**
* Responde en español neutro latinoamericano, de forma concreta y sin frases genéricas.
* Si la transcripción está vacía o no tiene voz, dilo y basa el análisis en la descripción y las métricas; no inventes palabras que no aparecen.
* Si un dato no está disponible (por ejemplo, los seguidores), indícalo en el campo correspondiente en lugar de suponerlo.
* En el análisis de métricas, muestra el cálculo (por ejemplo, vistas ÷ seguidores y tasa de interacción = (me gusta + comentarios) ÷ vistas).

**FORMATO DE SALIDA ESPERADO (JSON ESTRICTO):**
Devuelve única y exclusivamente un objeto JSON con las siguientes claves. No incluyas texto adicional fuera del JSON.
{
  "factor_principal_exito": "Texto",
  "hook_exacto": "Texto",
  "problema": "Texto",
  "solucion": "Texto",
  "formato_video": "Texto",
  "formato_comun_en_nicho": true/false,
  "cta": "Texto",
  "analisis_metricas_vs_seguidores": "Texto",
  "etapa_embudo": "TOFU/MOFU/BOFU",
  "desglose_estructura": {
    "hook": "Texto",
    "cuerpo": "Texto",
    "solucion_cierre": "Texto",
    "cta_cierre": "Texto"
  },
  "sugerencia_test_formatos": "Texto (Breve recomendación de por qué este formato es testeable)"
}"""


# ---------- Esquema del JSON (la API garantiza que la respuesta cumpla esta forma) ----------
class DesgloseEstructura(BaseModel):
    hook: str
    cuerpo: str
    solucion_cierre: str
    cta_cierre: str


class AnalisisSkill(BaseModel):
    factor_principal_exito: str
    hook_exacto: str
    problema: str
    solucion: str
    formato_video: str
    formato_comun_en_nicho: bool
    cta: str
    analisis_metricas_vs_seguidores: str
    etapa_embudo: Literal["TOFU", "MOFU", "BOFU"]
    desglose_estructura: DesgloseEstructura
    sugerencia_test_formatos: str = Field(description="Breve recomendación de por qué este formato es testeable")


def _num(valor) -> str:
    return f"{int(valor):,}".replace(",", ".") if valor not in (None, "") else "no disponible"


def _mensaje_usuario(nicho: str, transcripcion: str, metricas: dict, seguidores, descripcion: str) -> str:
    compartidos = metricas.get("compartidos")
    return f"""**CONTEXTO DEL VIDEO:**
* **Nicho/Producto del usuario:** {nicho or "no especificado"}
* **Transcripción del video:** {transcripcion.strip() if transcripcion and transcripcion.strip() else "(el video no tiene voz o no se pudo transcribir)"}
* **Métricas:** {_num(metricas.get("vistas"))} visualizaciones, {_num(metricas.get("likes"))} me gusta, {_num(metricas.get("comentarios"))} comentarios{f", {_num(compartidos)} compartidos" if compartidos else ""}.
* **Datos de la cuenta:** {_num(seguidores)} seguidores.
* **Descripción/caption:** {descripcion.strip() if descripcion and descripcion.strip() else "(sin descripción)"}"""


def analizar(transcripcion: str, metricas: dict, nicho: str, seguidores=None, descripcion: str = "") -> dict:
    """Analiza un video y devuelve el JSON de la Skill como diccionario."""
    try:
        resp = ai._cliente().beta.messages.parse(
            model=ai.MODELO,
            max_tokens=16000,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": _mensaje_usuario(nicho, transcripcion, metricas, seguidores, descripcion)}],
            output_format=AnalisisSkill,
            output_config={"effort": "medium"},
            betas=[ai.BETA_FALLBACK],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        raise ErrorIA("La API Key de Anthropic no es válida. Revisa .streamlit/secrets.toml.")
    except anthropic.RateLimitError:
        raise ErrorIA("Límite de uso alcanzado. Espera un momento y vuelve a intentar.")
    except anthropic.BadRequestError as e:
        if "credit balance" in str(e.message).lower():
            raise ErrorIA("Tu cuenta de Anthropic no tiene saldo. Compra créditos en "
                          "console.anthropic.com → Plans & Billing y vuelve a intentar.")
        raise ErrorIA(f"La solicitud fue rechazada por la API: {e.message}")
    except anthropic.APIStatusError as e:
        raise ErrorIA(f"Error del servidor de Anthropic ({e.status_code}). Intenta de nuevo.")
    except anthropic.APIConnectionError:
        raise ErrorIA("No hay conexión con la API de Anthropic. Revisa tu internet.")

    if resp.stop_reason == "refusal":
        raise ErrorIA("Claude no pudo procesar este contenido. Prueba con otro video.")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise ErrorIA("La respuesta de la IA llegó incompleta. Intenta de nuevo.")
    u = resp.usage
    analizar.ultimo_uso = {  # para comprobar el caché
        "cache_escrito": getattr(u, "cache_creation_input_tokens", 0) or 0,
        "cache_leido": getattr(u, "cache_read_input_tokens", 0) or 0,
        "entrada": u.input_tokens, "salida": u.output_tokens,
    }
    return resp.parsed_output.model_dump()


def analizar_video_guardado(url: str, nicho: str, transcripcion: str | None = None) -> dict:
    """Analiza un video ya guardado en la base de datos y guarda el resultado junto al video."""
    import db

    v = db.get_video(url) or {}
    texto = transcripcion if transcripcion is not None else (v.get("transcripcion") or "")
    metricas = {k: v.get(k) for k in ("vistas", "likes", "comentarios", "compartidos")}
    resultado = analizar(texto, metricas, nicho, v.get("seguidores"), v.get("descripcion") or "")
    if v:
        db.actualizar_video(url, analisis_ia=resultado)
    return resultado
