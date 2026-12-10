# 🎬 Content OS

**Encuentra los videos que ya funcionan en tu nicho y conviértelos en tu próximo contenido.**

Content OS es una aplicación web local (corre en tu computadora y se usa desde el navegador) para creadores y negocios que hacen contenido en TikTok, Instagram Reels y YouTube Shorts:

1. **Descubrir** – escribes un tema (o pegas el enlace de un video o perfil que te guste) y te muestra los videos que mejor están funcionando, ordenados por viralidad.
2. **Análisis automático** – al abrir un video, la IA (Claude) explica por qué funcionó: factor de éxito, hook exacto, problema/solución, formato, CTA, métricas contra seguidores y etapa del embudo (TOFU/MOFU/BOFU).
3. **Ideas** – genera ideas adaptadas a tu marca a partir de ese video.
4. **Guion** – escribe el guion de la idea que elijas (Hook → Cuerpo → Conclusión → CTA), editable.
5. **Grabar / Editar / Publicar** – checklists y cronómetros para medir cuánto tiempo te toma cada etapa.
6. **Resultados** – trae las métricas reales de tu publicación desde su enlace y la IA analiza por qué funcionó (o no).
7. **Rendimiento** – dónde se va tu tiempo y recomendaciones de qué mantener, mejorar y dejar de hacer.

---

## 📋 Lo que necesitas

### Cuentas (APIs)

| Servicio | Para qué | Costo | Dónde se obtiene |
|---|---|---|---|
| **Anthropic (Claude)** | Análisis de videos, ideas, guiones y recomendaciones | Pago por uso, desde 5 USD de carga. ≈2–3 centavos por análisis, ≈15 centavos por video completo (análisis + ideas + guion) con Claude Sonnet 5.5 | [console.anthropic.com](https://console.anthropic.com) → **Plans & Billing** (cargar saldo) → **API Keys** → *Create Key* |
| **Apify** | Buscar videos por tema en TikTok e Instagram y leer métricas de publicaciones | Plan gratis con 5 USD de crédito al mes. ≈0,10 USD por búsqueda en TikTok, ≈0,02 USD en Instagram, ≈0,003 USD por lectura de métricas | [console.apify.com](https://console.apify.com) → **Settings** → **API & Integrations** → *Personal API token* |
| YouTube | Búsqueda de Shorts | Gratis (no necesita cuenta) | — |

> 💡 Recomendado: en la consola de Anthropic, en **Limits**, pon un tope de gasto mensual para no llevarte sorpresas.

### Programas en tu computadora

| Programa | Para qué | Cómo instalarlo |
|---|---|---|
| **Python 3.12** (3.10 o superior) | Ejecuta la app | [python.org/downloads](https://www.python.org/downloads/) — ⚠️ marca **"Add python.exe to PATH"** al instalar |
| **FFmpeg** | Lo usa Whisper para transcribir el audio de los videos | Windows: `winget install Gyan.FFmpeg` · Mac: `brew install ffmpeg` · Linux: `sudo apt install ffmpeg` |
| **Git** (opcional) | Descargar y actualizar el proyecto | [git-scm.com](https://git-scm.com/downloads) — o descarga el ZIP desde GitHub |
| **VS Code** (opcional) | Ver o modificar el código | [code.visualstudio.com](https://code.visualstudio.com) — no es necesario para usar la app |

### Librerías de Python (se instalan solas con `requirements.txt`)

| Librería | Para qué |
|---|---|
| `streamlit` | La interfaz web |
| `anthropic` | Conexión con Claude |
| `pydantic` | Respuestas de la IA en formato estructurado |
| `apify-client` | Búsquedas en TikTok e Instagram |
| `yt-dlp` | Búsqueda y datos de YouTube / descarga de videos |
| `instaloader` | Lectura de perfiles de Instagram usados como referencia |
| `openai-whisper` | Transcripción local de videos sin subtítulos (descarga ~150 MB la primera vez; instala PyTorch, ~1–2 GB). Solo en computadoras: está en `requirements-whisper.txt` |
| `psycopg` | Conexión con la base de datos de Supabase (versión web) |
| `pandas`, `requests` | Datos y descargas |

---

## 🚀 Instalación

### Opción fácil (Windows)

1. Descarga el proyecto: botón verde **Code → Download ZIP** en GitHub y descomprímelo (o `git clone`).
2. Instala **Python** y **FFmpeg** (tabla de arriba).
3. Doble clic en **`instalar.bat`**. Instala todo y abre el archivo de claves en el Bloc de notas.
4. Pega tus claves en `.streamlit/secrets.toml` y guarda:
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   APIFY_TOKEN = "apify_api_..."
   ```
5. Doble clic en **`Abrir Content OS.bat`**. Se abre la app en el navegador en `http://localhost:8502`.

### Opción manual (Windows, Mac o Linux)

```bash
git clone https://github.com/emmanuelfinn12-svg/content-os.git
cd content-os
python -m pip install -r requirements-whisper.txt   # o requirements.txt si no quieres Whisper
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # en Windows: copy
# edita .streamlit/secrets.toml y pega tus claves
python -m streamlit run app.py --server.port 8502
```

Luego abre `http://localhost:8502`.

### Primeros pasos dentro de la app

1. Ve a **Mi marca** y escribe qué vendes y a quién (la IA lo usa para que las ideas sean para tu negocio).
2. En **Descubrir**, escribe un tema (ej. *talleres de cerámica*) y pulsa Enter.
3. Abre un video → lee por qué funcionó → **Crear mi versión de este video**.

---

## 💡 Uso diario

- **La ventana negra que se abre con `Abrir Content OS.bat` es la app funcionando.** Puedes minimizarla, pero si la cierras la app se detiene (verás "Connection error" en el navegador).
- **Arranque automático (Windows):** ejecuta `activar_inicio_automatico.ps1` (clic derecho → *Ejecutar con PowerShell*) y la app se abrirá sola, minimizada, cada vez que enciendas la computadora. Para desactivarlo: `Win + R` → `shell:startup` → borra *Content OS.lnk*.
- Las búsquedas siguen corriendo aunque cambies de sección; te avisa cuando terminan.
- Cada video se analiza **una sola vez**; el resultado queda guardado y no se vuelve a cobrar.

---

## 🌐 Versión web (usarla desde el teléfono, sin tener la computadora encendida)

Se publica gratis con **Streamlit Community Cloud** (aloja la app) + **Supabase** (guarda tus datos).

**1. Base de datos (Supabase)**
1. Crea una cuenta en [supabase.com](https://supabase.com) → **New project**. Guarda la contraseña de la base de datos.
2. En el proyecto, botón **Connect** → pestaña **Connection string** → método **Session pooler** → copia la URI y reemplaza `[YOUR-PASSWORD]` por tu contraseña.
   (Usa *Session pooler*: la conexión directa no funciona desde Streamlit Cloud.)

**2. Publicar la app (Streamlit Community Cloud)**
1. Entra a [share.streamlit.io](https://share.streamlit.io) con tu cuenta de GitHub.
2. **Create app** → *Deploy a public app from GitHub* → repositorio `content-os`, rama `main`, archivo `app.py`.
3. En **Advanced settings**: Python **3.12** y en **Secrets** pega:
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   APIFY_TOKEN = "apify_api_..."
   DATABASE_URL = "postgresql://postgres.xxxx:TU_CONTRASEÑA@aws-0-xx.pooler.supabase.com:5432/postgres"
   APP_PASSWORD = "una-contraseña-para-entrar"
   ```
4. **Deploy**. En 2–5 minutos tendrás un enlace `https://tu-app.streamlit.app` que funciona en el teléfono.

**Diferencias con la versión de computadora**
- No incluye Whisper (es demasiado pesado para el servidor gratis): los videos se analizan con sus subtítulos o su descripción. Casi todos los de TikTok, Instagram y YouTube traen subtítulos.
- `APP_PASSWORD` protege la app: sin la contraseña nadie puede usar tus claves aunque tenga el enlace.
- Si nadie la usa en varios días, la app "se duerme" y tarda ~30 s en despertar.
- Cada persona que quiera su propia versión web debe publicarla con sus propias cuentas y claves.

---

## 🔒 Privacidad

- Tus claves viven solo en `.streamlit/secrets.toml`, que **no se sube a GitHub** (está en `.gitignore`).
- Tus contenidos, análisis y métricas se guardan en `content_os.db` (SQLite) en tu computadora. Tampoco se sube.
- Los videos descargados se guardan en `media/` (caché local, se puede borrar).

---

## 🗂️ Estructura del proyecto

| Archivo | Qué hace |
|---|---|
| `app.py` | Interfaz (Descubrir, Mis contenidos, Rendimiento, Mi marca) |
| `skill_analisis.py` | **Skill de Análisis**: System Prompt del estratega viral, con *prompt caching* y salida JSON estricta |
| `ai.py` | Ideas, guiones, análisis de resultados y optimización con Claude |
| `buscador.py` | Búsqueda por tema/enlace (Apify para TikTok e Instagram, yt-dlp para YouTube) y lectura de métricas |
| `scrapers.py` | Descarga de videos y Viral Score |
| `transcriber.py` | Transcripción local con Whisper |
| `tareas.py` | Búsquedas en segundo plano |
| `db.py` | Base de datos SQLite |
| `estilo.py`, `.streamlit/config.toml` | Diseño visual |
| `instalar.bat`, `Abrir Content OS.bat`, `activar_inicio_automatico.ps1` | Instalación y arranque en Windows |

**Viral Score** = (likes + 2×comentarios + 3×compartidos) ÷ vistas × 100 × log10(vistas + 10)

---

## 🛠️ Problemas comunes

| Problema | Solución |
|---|---|
| "Connection error" en el navegador | La app se cerró. Abre de nuevo `Abrir Content OS.bat`. |
| "Tu cuenta de Anthropic no tiene saldo" | Carga créditos en console.anthropic.com → Plans & Billing. |
| "Falta el token de Apify" | Revisa `APIFY_TOKEN` en `.streamlit/secrets.toml`. |
| `python` no se reconoce | Reinstala Python marcando "Add python.exe to PATH". |
| Un video no se transcribe | Instala FFmpeg y reinicia la app. |
| La búsqueda de TikTok tarda | Es normal: ≈1 minuto. Instagram ≈20 s, YouTube ≈15 s. |
| Fallan las búsquedas de YouTube | Actualiza yt-dlp: `python -m pip install -U yt-dlp` |

---
