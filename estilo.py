"""Estilos visuales de Content OS (oscuro, acento naranja, tarjetas verticales)."""
import html

import streamlit as st

CSS = """
<style>
.block-container { padding-top: 1.2rem; max-width: 1240px; }
header[data-testid="stHeader"] { background: transparent; }
.stAppDeployButton, [data-testid="stMainMenu"] { display: none; }
h1, h2, h3 { letter-spacing: -0.02em; font-weight: 800 !important; }

/* Botones tipo pastilla */
.stButton > button, .stFormSubmitButton > button, .stDownloadButton > button,
[data-testid="stPopover"] button { border-radius: 999px; font-weight: 600; }

/* Hero de búsqueda */
.hero { text-align: center; margin: 2.2rem 0 1.2rem; }
.hero h1 { font-size: 3rem; line-height: 1.05; margin: 0; color: #F4F4F5 !important; }
.hero h1 span { color: #F4F4F5 !important; }
.hero h1 span.acento { color: #FF5A1F !important; }
.hero p { color: #A1A1AA; font-size: 1.1rem; margin-top: .6rem; }
.st-key-busqueda [data-testid="stTextInput"] input { height: 3.4rem; font-size: 1.1rem; border-radius: 999px; padding-left: 1.3rem; }
.st-key-busqueda .stFormSubmitButton > button { height: 3.4rem; font-size: 1.05rem; }

/* Tarjetas de video 9:16 */
.vcard { position: relative; aspect-ratio: 9 / 16; border-radius: 14px; overflow: hidden;
         background: #1C1C20 center / cover no-repeat; border: 1px solid #26262B; }
.vcard::after { content: ""; position: absolute; inset: 0;
         background: linear-gradient(180deg, rgba(0,0,0,0) 55%, rgba(0,0,0,.85) 100%); }
.vcard .vistas { position: absolute; left: 10px; bottom: 30px; z-index: 2; font-weight: 800; font-size: 1.05rem; }
.vcard .autor { position: absolute; left: 10px; right: 10px; bottom: 9px; z-index: 2; color: #D4D4D8;
         font-size: .8rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vcard .badge { position: absolute; top: 9px; left: 9px; z-index: 2; background: #FF5A1F; color: #fff;
         font-weight: 700; font-size: .75rem; padding: 3px 9px; border-radius: 999px; }
.vcard .red { position: absolute; top: 9px; right: 9px; z-index: 2; background: rgba(0,0,0,.55);
         font-size: .7rem; padding: 3px 8px; border-radius: 999px; }

/* Chips y etiquetas */
.chips { margin: .3rem 0 .8rem; }
.chip { display: inline-block; padding: 4px 12px; margin: 3px 4px 3px 0; border-radius: 999px;
        background: #1F1F24; border: 1px solid #2E2E34; font-size: .85rem; }
.chip.acento { background: rgba(255,90,31,.15); border-color: rgba(255,90,31,.45); color: #FF8A5C; }
.muted { color: #A1A1AA; }
.kpi { background: #17171A; border: 1px solid #26262B; border-radius: 14px; padding: .8rem 1rem; }
.kpi b { font-size: 1.4rem; display: block; }
.kpi span { color: #A1A1AA; font-size: .8rem; }
.vacio { text-align: center; padding: 3rem 1rem; color: #A1A1AA; border: 1px dashed #2E2E34; border-radius: 16px; }

/* Celular */
@media (max-width: 640px) {
  .block-container { padding-left: .8rem; padding-right: .8rem; }
  .hero { margin: 1rem 0 .8rem; }
  .hero h1 { font-size: 2rem; }
  .hero p { font-size: .95rem; }
  .st-key-grilla [data-testid="stHorizontalBlock"] { flex-direction: row !important; flex-wrap: wrap !important; gap: .6rem !important; }
  .st-key-grilla [data-testid="stColumn"] { flex: 0 0 calc(50% - .3rem) !important; width: calc(50% - .3rem) !important;
                                             min-width: calc(50% - .3rem) !important; }
  .st-key-grilla [data-testid="stColumn"]:empty { display: none; }
  .vcard .vistas { font-size: .95rem; }
}
</style>
"""


def aplicar():
    st.markdown(CSS, unsafe_allow_html=True)


def compacto(n) -> str:
    n = n or 0
    for limite, sufijo in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if n >= limite:
            return f"{n / limite:.1f}".rstrip("0").rstrip(".") + sufijo
    return str(int(n))


def tarjeta(v: dict) -> str:
    fondo = f"background-image:url('{html.escape(v.get('miniatura') or '', quote=True)}')" if v.get("miniatura") else ""
    ratio = v["vistas"] / v["seguidores"] if v.get("seguidores") else None
    badge = f'<div class="badge" title="Vistas vs. seguidores">🔥 ×{ratio:.0f}</div>' if ratio and ratio >= 2 else ""
    return (
        f'<div class="vcard" style="{fondo}">{badge}'
        f'<div class="vistas">▶ {compacto(v["vistas"])}</div>'
        f'<div class="autor">@{html.escape(v.get("autor") or "")}</div></div>'
    )


def chips(textos, acento=False) -> str:
    clase = "chip acento" if acento else "chip"
    return '<div class="chips">' + "".join(f'<span class="{clase}">{html.escape(str(t))}</span>' for t in textos) + "</div>"


def kpi(valor, etiqueta) -> str:
    return f'<div class="kpi"><b>{html.escape(str(valor))}</b><span>{html.escape(etiqueta)}</span></div>'
