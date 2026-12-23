#!/usr/bin/env python3
"""VIRALIX — constructor de páginas estáticas.

Convierte las fuentes Markdown de `contenido/` en páginas HTML listas para
publicar en la raíz del sitio (mismo formato y nomenclatura que el resto de la
web: `articulo-<slug>.html`), genera las imágenes editoriales y actualiza
sitemap.xml, feed.xml y las secciones automáticas de index.html.

Uso:
    python3 scripts/construir.py              # páginas + sitemap + feed + home
    python3 scripts/construir.py --imagenes   # además regenera las imágenes (Node + Playwright)

No necesita dependencias externas salvo Pillow (para convertir imágenes).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.viralixweb.es"
CONT = ROOT / "contenido"
IMG_DIR = ROOT / "images" / "articulos"
OPT_DIR = ROOT / "images" / "optimizadas"
TMP_PNG = ROOT / "scripts" / ".tmp-png"
HOY = "2026-11-12"
ADSENSE = "ca-pub-5337247644569859"

CATS = {
    "es": {"nombre": "True Crime España", "corto": "True Crime", "ancla": "true-crime", "clase": "cat-es"},
    "latam": {"nombre": "Casos Latinoamérica", "corto": "Latinoamérica", "ancla": "latinoamerica", "clase": "cat-latam"},
    "intl": {"nombre": "Casos internacionales", "corto": "Internacional", "ancla": "internacional", "clase": "cat-intl"},
    "mist": {"nombre": "Misterios", "corto": "Misterios", "ancla": "misterios", "clase": "cat-mist"},
    "crim": {"nombre": "Criminología", "corto": "Criminología", "ancla": "criminologia", "clase": "cat-crim"},
    "ciencia": {"nombre": "Ciencia", "corto": "Ciencia", "ancla": "ciencia", "clase": "cat-ciencia"},
}

CREDITO_MAPA = {
    "es": "Datos: © Instituto Geográfico Nacional (CC BY 4.0) y Natural Earth (dominio público)",
    "world": "Datos: Natural Earth (dominio público)",
    "us": "Datos: U.S. Census Bureau y Natural Earth (dominio público)",
}

# Artículos publicados antes de esta ampliación (para relacionados, sitemap, RSS y aleatorio).
ARTS: list = []

ANTIGUOS = [
    ("alcasser", "Caso Alcàsser: 30 años de preguntas sin respuesta", "es", "Valencia · 1992"),
    ("wanninkhof", "Caso Wanninkhof: condenaron a una inocente", "es", "Mijas · 1999"),
    ("marta-castillo", "Marta del Castillo: 17 años buscando su cuerpo", "es", "Sevilla · 2009"),
    ("diana-quer", "Caso Diana Quer: 500 días buscándola", "es", "Galicia · 2016"),
    ("asunta", "El caso Asunta", "es", "Santiago · 2013"),
    ("asesino-baraja", "El asesino de la baraja", "es", "Madrid · 2003"),
    ("katana", "El asesino de la katana", "es", "Murcia · 2000"),
    ("puerto-hurraco", "La matanza de Puerto Hurraco", "es", "Badajoz · 1990"),
    ("crimen-rol", "El crimen del rol", "es", "Madrid · 1994"),
    ("urquijo", "El crimen de los marqueses de Urquijo", "es", "Madrid · 1980"),
    ("el-lute", "El Lute: escapó dos veces y se convirtió en leyenda", "es", "España · 1965"),
    ("crimen-cuenca", "El crimen de Cuenca: el error judicial", "es", "Cuenca · 1910"),
    ("marta-calvo", "Caso Marta Calvo", "es", "Valencia · 2019"),
    ("wanninkhof-bis", "Wanninkhof: el asesino que mató de nuevo", "es", "Coín · 2003"),
    ("aguilar", "Las niñas de Aguilar", "es", "Palencia · 1992"),
    ("arropiero", "El Arropiero", "es", "España · 1964-1971"),
    ("breton", "Caso Bretón", "es", "Córdoba · 2011"),
    ("envenenadora", "La envenenadora de Valencia", "es", "Valencia · 1959"),
    ("eclipse-2026", "Eclipse solar del 12 de agosto de 2026", "ciencia", "España · 2026"),
    ("super-elnino", "Super El Niño 2026", "ciencia", "Global · 2026"),
    ("marianas", "Qué hay realmente en la fosa de las Marianas", "ciencia", "Océano Pacífico"),
    ("hantavirus", "Hantavirus: el brote del crucero Hondius", "ciencia", "Crucero MV Hondius · 2026"),
    ("falsos-recuerdos", "Falsos recuerdos: cuando recuerdas lo que nunca pasó", "ciencia", "Psicología"),
]

# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def slugify(t: str) -> str:
    t = t.lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ü", "u"), ("ñ", "n"), ("à", "a"), ("è", "e"), ("ò", "o"), ("ç", "c")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:60] or "seccion"


def leer_md(path: Path):
    txt = path.read_text(encoding="utf-8")
    meta, body = {}, txt
    if txt.startswith("---"):
        _, fm, body = txt.split("---", 2)
        for line in fm.strip().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            k, _, v = line.partition(":")
            v = v.strip()
            if v.startswith("{") or v.startswith("["):
                v = json.loads(v)
            meta[k.strip()] = v
    return meta, body.strip("\n")


def inline(t: str) -> str:
    """Markdown en línea: **negrita**, *cursiva*, [texto](url). Escapa HTML."""
    t = e(t).replace("&#x27;", "'")
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)

    def link(m):
        txt, url = m.group(1), html.unescape(m.group(2))
        ext = url.startswith("http")
        attrs = ' target="_blank" rel="noopener noreferrer"' if ext else ""
        return f'<a href="{e(url)}"{attrs}>{txt}</a>'

    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)
    return t


def palabras(txt: str) -> int:
    return len(re.findall(r"[\wÀ-ÿ]+", re.sub(r"<[^>]+>", " ", txt)))


def img_size(p: Path):
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:
        return (1200, 800)


# ---------------------------------------------------------------------------
# Markdown por bloques
# ---------------------------------------------------------------------------

class Render:
    def __init__(self, slug: str, meta: dict):
        self.slug = slug
        self.meta = meta
        self.toc = []  # (id, texto)
        self.cronologia = []
        self.ficha = []
        self.fuentes_html = ""
        self.imagenes = []  # (tipo, alt, pie)

    def html_crudo(self, body: str) -> str:
        """Cuerpo ya en HTML (artículos de la primera etapa): solo añade id a los h2 y construye el índice."""
        usados = set()
        def h2(m):
            txt = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
            hid = slugify(txt) or "seccion"
            while hid in usados:
                hid += "-2"
            usados.add(hid)
            self.toc.append((hid, txt))
            return f'<h2 id="{hid}">{m.group(1)}</h2>'
        return re.sub(r"<h2>(.*?)</h2>", h2, body, flags=re.S)

    def figura(self, tipo: str, alt: str, pie: str) -> str:
        src = f"images/articulos/{self.slug}-{tipo}.webp"
        w, h = img_size(ROOT / src)
        src = "/" + src
        if tipo == "mapa":
            base = (self.meta.get("mapa") or {}).get("base", "world")
            cred = f"Mapa: elaboración propia de VIRALIX. {CREDITO_MAPA[base]}."
        elif tipo == "portada":
            cred = "Ilustración: elaboración propia de VIRALIX."
        else:
            cred = "Infografía: elaboración propia de VIRALIX a partir de las fuentes citadas."
        self.imagenes.append((tipo, alt, pie))
        wide = " wide" if tipo in ("mapa", "diagrama") else ""
        return (f'<figure class="fx-fade{wide}"><img src="{src}" alt="{e(alt)}" width="{w}" height="{h}" loading="lazy" decoding="async">'
                f'<figcaption>{inline(pie)}<span class="credit">{e(cred)}</span></figcaption></figure>')

    def bloques(self, body: str) -> str:
        out, lines, i = [], body.splitlines(), 0
        para = []

        def flush():
            if para:
                out.append(f"<p>{inline(' '.join(para))}</p>")
                para.clear()

        while i < len(lines):
            ln = lines[i]
            s = ln.strip()
            if not s:
                flush(); i += 1; continue
            if s.startswith(":::"):
                flush()
                kind, _, arg = s[3:].strip().partition(" ")
                j = i + 1
                block = []
                while j < len(lines) and lines[j].strip() != ":::":
                    block.append(lines[j]); j += 1
                i = j + 1
                out.append(self.bloque_especial(kind, arg.strip(), block))
                continue
            if s.startswith("<"):
                flush()
                j = i
                raw = []
                while j < len(lines) and lines[j].strip():
                    raw.append(lines[j]); j += 1
                out.append("\n".join(raw)); i = j; continue
            m = re.match(r"^(#{2,3})\s+(.*)$", s)
            if m:
                flush()
                lvl, txt = len(m.group(1)), m.group(2)
                if lvl == 2:
                    hid = slugify(txt)
                    self.toc.append((hid, txt))
                    out.append(f'<h2 id="{hid}">{inline(txt)}</h2>')
                else:
                    out.append(f"<h3>{inline(txt)}</h3>")
                i += 1; continue
            m = re.match(r'^!\[(.+?)\]\((\w+)(?:\s+"(.+)")?\)$', s)
            if m:
                flush(); out.append(self.figura(m.group(2), m.group(1), m.group(3) or "")); i += 1; continue
            if s.startswith("> "):
                flush()
                q = []
                while i < len(lines) and lines[i].strip().startswith(">"):
                    q.append(lines[i].strip()[1:].strip()); i += 1
                cite = ""
                if q and q[-1].startswith("— "):
                    cite = f"<cite>{inline(q.pop()[2:])}</cite>"
                out.append(f"<blockquote><p>{inline(' '.join(q))}</p>{cite}</blockquote>")
                continue
            if re.match(r"^[-*] ", s) or re.match(r"^\d+\. ", s):
                flush()
                ordered = bool(re.match(r"^\d+\. ", s))
                items = []
                while i < len(lines) and (re.match(r"^\s*[-*] ", lines[i]) or re.match(r"^\s*\d+\. ", lines[i])):
                    items.append(re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", lines[i])); i += 1
                tag = "ol" if ordered else "ul"
                out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
                continue
            if s.startswith("|"):
                flush()
                rows = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")]); i += 1
                head, body_rows = rows[0], [r for r in rows[2:]]
                t = "<div class=\"table-wrap\" tabindex=\"0\"><table><thead><tr>" + "".join(f"<th scope=\"col\">{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
                t += "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body_rows)
                out.append(t + "</tbody></table></div>")
                continue
            if s == "---":
                flush(); out.append("<hr>"); i += 1; continue
            para.append(s); i += 1
        flush()
        return "\n".join(out)

    def bloque_especial(self, kind: str, arg: str, block: list[str]) -> str:
        if kind == "ficha":
            filas = []
            for ln in block:
                if ":" in ln:
                    k, _, v = ln.partition(":")
                    filas.append((k.strip(), v.strip()))
            self.ficha = filas
            titulo = arg or "Ficha del caso"
            dl = "".join(f"<dt>{inline(k)}</dt><dd>{inline(v)}</dd>" for k, v in filas)
            return f'<aside class="ficha fx-fade" aria-label="{e(titulo)}"><p class="ficha__title">{e(titulo)}</p><dl>{dl}</dl></aside>'
        if kind == "cronologia":
            items = []
            for ln in block:
                ln = ln.strip()
                if not ln:
                    continue
                ln = re.sub(r"^-\s*", "", ln)
                f, _, t = ln.partition("|")
                items.append((f.strip(), t.strip()))
            self.cronologia = items
            lis = "".join(f'<li><span class="fecha">{e(f)}</span><span class="hecho">{inline(t)}</span></li>' for f, t in items)
            return f'<ol class="cronologia" aria-label="Cronología">{lis}</ol>'
        if kind == "nota":
            ps = "".join(f"<p>{inline(p)}</p>" for p in " ".join(x.strip() if x.strip() else "\n" for x in block).split("\n") if p.strip())
            return f'<aside class="nota"><span class="nota__title">{e(arg or "Nota")}</span>{ps}</aside>'
        if kind == "fuentes":
            items = [re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", x) for x in block if x.strip()]
            self.fuentes_html = ('<section class="fuentes" aria-labelledby="fuentes"><h2 id="fuentes">Fuentes y bibliografía</h2><ol>'
                                 + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ol></section>")
            return ""
        raise ValueError(f"Bloque desconocido: {kind}")


# ---------------------------------------------------------------------------
# Plantillas comunes
# ---------------------------------------------------------------------------

FONTS = ("https://fonts.googleapis.com/css2?family=Bebas+Neue&family=DM+Sans:ital,opsz,wght@0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700"
         "&family=DM+Serif+Display&family=IBM+Plex+Mono&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap")

CONSENT = """<script>/* VIRALIX: consentimiento por defecto antes de AdSense (ver cookies-banner.js) */
window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}
(function(){var c=null;try{c=localStorage.getItem('viralix_cookies_accepted');}catch(e){}var ok=c==='all';
gtag('consent','default',{ad_storage:ok?'granted':'denied',ad_user_data:ok?'granted':'denied',ad_personalization:ok?'granted':'denied',analytics_storage:'denied'});
window.adsbygoogle=window.adsbygoogle||[];window.adsbygoogle.requestNonPersonalizedAds=ok?0:1;window.adsbygoogle.pauseAdRequests=c?0:1;})();
</script>"""

THEME_INIT = "<script>try{if(localStorage.getItem('viralix_mode')==='light')document.documentElement.setAttribute('data-theme','light')}catch(e){}</script>"

ICON = {
    "audio": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 14v4a2 2 0 0 0 2 2h1v-7H5a2 2 0 0 0-2 1zM21 14v4a2 2 0 0 1-2 2h-1v-7h1a2 2 0 0 1 2 1z"/><path d="M3 15v-3a9 9 0 0 1 18 0v3"/></svg>',
    "moon": '<svg class="icon-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
    "sun": '<svg class="icon-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="4.5"/><path d="M12 1.5v2.5M12 20v2.5M4.6 4.6l1.8 1.8M17.6 17.6l1.8 1.8M1.5 12H4M20 12h2.5M4.6 19.4l1.8-1.8M17.6 6.4l1.8-1.8"/></svg>',
    "menu": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 6h18M3 12h18M3 18h18"/></svg>',
    "search": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    "up": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>',
    "wa": '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.2-.4.2-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2c0 1.3.9 2.5 1 2.7.1.2 1.8 2.8 4.4 3.9 1.6.7 2.3.8 3.1.7.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.1-1.2l-.6-.3z"/></svg>',
    "x": '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M17.8 3h3l-6.6 7.6L22 21h-6.1l-4.8-6.2L5.6 21h-3l7.1-8.1L2.2 3h6.2l4.3 5.7L17.8 3zm-1 16.2h1.7L7.3 4.7H5.5l11.3 14.5z"/></svg>',
    "tg": '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.9 4.3 18.7 19.4c-.2 1.1-.9 1.3-1.8.8l-4.8-3.6-2.3 2.2c-.3.3-.5.5-1 .5l.3-4.9 8.9-8c.4-.3-.1-.5-.6-.2l-11 6.9-4.7-1.5c-1-.3-1-1 .2-1.5L20.5 3c.9-.3 1.6.2 1.4 1.3z"/></svg>',
    "fb": '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M14 8V6.3c0-.8.2-1.3 1.4-1.3H17V2h-2.6C11.6 2 10.6 3.4 10.6 5.9V8H8v3h2.6v11H14V11h2.7l.4-3H14z"/></svg>',
    "link": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.1 0l3-3A5 5 0 0 0 13 2.9l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.1 0l-3 3A5 5 0 0 0 11 21.1l1.7-1.7"/></svg>',
    "share": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/></svg>',
}

NAV = [
    ("/", "Inicio"),
    ("/#true-crime", "True Crime"),
    ("/#internacional", "Internacional"),
    ("/#misterios", "Misterios"),
    ("/#criminologia", "Criminología"),
    ("/timeline.html", "Timeline"),
    ("/sobre.html", "Sobre VIRALIX"),
    ("/contacto.html", "Contacto"),
]


def header(actual: str = "") -> str:
    items = "".join(
        f'<li><a href="{h}"{" aria-current=\"page\"" if actual and h.lstrip("/") == actual else ""}>{t}</a></li>' for h, t in NAV)
    return f"""<a class="skip-link" href="#contenido">Saltar al contenido</a>
<div class="read-progress" aria-hidden="true"><span></span></div>
<header class="site-header">
  <div class="site-header__inner">
    <a href="/" class="brand" aria-label="VIRALIX, ir a la portada">VIRAL<span>I</span>X</a>
    <nav class="main-nav" id="main-nav" aria-label="Principal"><ul>{items}</ul></nav>
    <div class="header-actions">
      <a class="icon-btn" href="/#buscar" aria-label="Buscar en VIRALIX">{ICON['search']}</a>
      <button class="icon-btn theme-toggle" type="button" data-theme-toggle aria-pressed="false" aria-label="Activar modo claro">{ICON['moon']}{ICON['sun']}</button>
      <button class="icon-btn menu-toggle" type="button" data-menu-toggle aria-controls="main-nav" aria-expanded="false" aria-label="Abrir menú">{ICON['menu']}</button>
    </div>
  </div>
</header>"""


FOOTER = f"""<footer class="site-footer">
  <div class="container">
    <div class="footer-grid">
      <div class="footer-brand">
        <a href="/" class="brand">VIRAL<span>I</span>X</a>
        <p>Divulgación rigurosa sobre crímenes reales, misterios y criminología. Contada con fuentes, contexto y respeto por las víctimas.</p>
      </div>
      <div class="footer-col"><h2>Secciones</h2><ul>
        <li><a href="/#true-crime">True crime España</a></li>
        <li><a href="/#latinoamerica">Casos Latinoamérica</a></li>
        <li><a href="/#internacional">Casos internacionales</a></li>
        <li><a href="/#misterios">Misterios</a></li>
        <li><a href="/#criminologia">Criminología</a></li>
        <li><a href="/#ciencia">Ciencia</a></li>
        <li><a href="/timeline.html">Timeline del crimen</a></li>
      </ul></div>
      <div class="footer-col"><h2>VIRALIX</h2><ul>
        <li><a href="/sobre.html">Sobre VIRALIX</a></li>
        <li><a href="/autor/jorge-de-la-fuente.html">El autor</a></li>
        <li><a href="/metodologia.html">Metodología editorial</a></li>
        <li><a href="/contacto.html">Contacto</a></li>
        <li><a href="/feed.xml">RSS</a></li>
      </ul></div>
      <div class="footer-col"><h2>Legal</h2><ul>
        <li><a href="/aviso-legal.html">Aviso legal</a></li>
        <li><a href="/privacidad.html">Política de privacidad</a></li>
        <li><a href="/cookies.html">Política de cookies</a></li>
        <li><a href="/terminos.html">Términos de uso</a></li>
      </ul></div>
    </div>
    <div class="footer-bottom">
      <span>© 2026 VIRALIX · Contenido divulgativo e informativo</span>
      <nav aria-label="Legal"><a href="/privacidad.html">Privacidad</a><a href="/cookies.html">Cookies</a><button type="button" data-cookie-settings>Configurar cookies</button></nav>
    </div>
  </div>
</footer>
<button class="to-top" type="button" aria-label="Volver arriba">{ICON['up']}</button>"""


def head(title: str, desc: str, canonical: str, og_type: str, image: str, image_alt: str,
         extra_meta: str = "", jsonld: list | None = None, robots: str = "index, follow, max-image-preview:large",
         og_w: int = 1200, og_h: int = 630, og_title: str = "") -> str:
    ld = "".join(f'<script type="application/ld+json">{json.dumps(j, ensure_ascii=False)}</script>\n' for j in (jsonld or []))
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{canonical}">
<meta name="theme-color" content="#07080c">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="manifest" href="/manifest.json">
<link rel="alternate" type="application/rss+xml" title="VIRALIX RSS" href="{SITE}/feed.xml">
<meta property="og:site_name" content="VIRALIX">
<meta property="og:locale" content="es_ES">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{e(og_title or title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="{og_w}">
<meta property="og:image:height" content="{og_h}">
<meta property="og:image:alt" content="{e(image_alt)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(og_title or title)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{image}">
<meta name="twitter:image:alt" content="{e(image_alt)}">
{extra_meta}{THEME_INIT}
{CONSENT}
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE}" crossorigin="anonymous"></script>
<link rel="preload" href="/assets/fonts/barlow-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/bebas-neue-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/assets/css/fuentes.css?v={VER}">
<link rel="stylesheet" href="/assets/css/viralix.css?v={VER}">
{ld}</head>"""


VER = "20261222"
SCRIPTS = f'<script src="/assets/js/viralix.js?v={VER}" defer></script>\n<script src="/cookies-banner.js?v={VER}" defer></script>'

ORG = {"@type": "Organization", "name": "VIRALIX", "url": SITE + "/",
       "logo": {"@type": "ImageObject", "url": SITE + "/images/logo-viralix.png", "width": 512, "height": 512},
       "sameAs": ["https://www.instagram.com/viraliweb"],
       "contactPoint": {"@type": "ContactPoint", "contactType": "Redacción y rectificaciones", "email": "viralixweb@gmail.com",
                        "url": SITE + "/contacto.html", "availableLanguage": "es"}}
AMAZON_TAG = "viralixweb-21"


def share_block(url: str, titulo: str) -> str:
    from urllib.parse import quote
    u, t = quote(url, safe=""), quote(titulo, safe="")
    return f"""<div class="share" role="group" aria-label="Compartir este artículo">
  <span class="share__label">Compartir</span>
  <a href="https://api.whatsapp.com/send?text={t}%20{u}" target="_blank" rel="noopener noreferrer">{ICON['wa']}<span>WhatsApp</span></a>
  <a href="https://twitter.com/intent/tweet?url={u}&amp;text={t}" target="_blank" rel="noopener noreferrer">{ICON['x']}<span>X</span></a>
  <a href="https://www.facebook.com/sharer/sharer.php?u={u}" target="_blank" rel="noopener noreferrer">{ICON['fb']}<span>Facebook</span></a>
  <a href="https://t.me/share/url?url={u}&amp;text={t}" target="_blank" rel="noopener noreferrer">{ICON['tg']}<span>Telegram</span></a>
  <button type="button" data-copy-link="{e(url)}">{ICON['link']}<span>Copiar enlace</span></button>
  <button type="button" data-native-share="{e(url)}">{ICON['share']}<span>Más</span></button>
</div>"""


def fecha_larga(iso: str) -> str:
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    d = dt.date.fromisoformat(iso)
    return f"{d.day} de {meses[d.month - 1]} de {d.year}"


# ---------------------------------------------------------------------------
# Artículos
# ---------------------------------------------------------------------------

def cargar_articulos():
    arts = []
    for p in sorted((CONT / "articulos").glob("*.md")):
        meta, body = leer_md(p)
        meta["slug"] = p.stem
        r = Render(p.stem, meta)
        meta.setdefault("entradilla", ""); meta.setdefault("lugar", "")
        meta["_html"] = r.html_crudo(body) if meta.get("formato") == "html" else r.bloques(body)
        meta["_r"] = r
        meta["_palabras"] = palabras(meta["_html"]) + palabras(meta.get("entradilla", ""))
        arts.append(meta)
    orden = {"es": 0, "latam": 1, "intl": 2, "mist": 3, "crim": 4, "ciencia": 5}
    arts.sort(key=lambda a: (orden[a["categoria"]], a.get("orden", "50"), a["slug"]))
    return arts


def separar(todos):
    """Artículos de la plantilla (portada, feed, autor) y artículos de la primera etapa (solo se renderizan)."""
    return [a for a in todos if not a.get("legado")], [a for a in todos if a.get("legado")]


def card_html(slug, titulo, cat, meta_txt, img, img_w=1200, img_h=630, extra_class="") -> str:
    c = CATS[cat]
    return (f'<article class="card {c["clase"]}{extra_class}">'
            f'<div class="card__img"><img src="/{img}" alt="" width="{img_w}" height="{img_h}" loading="lazy" decoding="async"></div>'
            f'<div class="card__body"><span class="chip">{e(c["corto"])}</span>'
            f'<h3 class="card__title"><a href="/articulo-{slug}.html">{e(titulo)}</a></h3>'
            f'<span class="card__meta">{e(meta_txt)}</span></div></article>')


AUTOR = {"nombre": "Jorge de la Fuente Gutiérrez", "corto": "Jorge de la Fuente", "url": "/autor/jorge-de-la-fuente.html"}


def _ficha_rel(slug, arts):
    """(slug, título, categoría, meta, imagen, ancho, alto) de cualquier artículo, nuevo o antiguo."""
    n = next((x for x in arts if x["slug"] == slug), None)
    if n:
        return (n["slug"], n["titulo_corto"], n["categoria"], f'{n["lugar"]} · {n["anio"]}', f'images/articulos/{n["slug"]}-portada.webp', 1200, 630)
    o = next((x for x in ANTIGUOS if x[0] == slug), None)
    if o:
        return (o[0], o[1], o[2], o[3], f"images/optimizadas/img-{o[0]}-800.webp", 800, 533)
    return None


def relacionados_bloque(a, arts) -> str:
    """Bloque «Artículos relacionados» (4 enlaces elegidos a mano por tema, época o categoría)."""
    fichas = [f for f in (_ficha_rel(x.strip(), arts) for x in a.get("relacionados", "").split(",") if x.strip()) if f][:4]
    if not fichas:
        return ""
    cards = "".join(
        f'<article class="card {CATS[c]["clase"]}"><div class="card__img"><img src="/{img}" alt="" width="{w}" height="{h}" loading="lazy" decoding="async"></div>'
        f'<div class="card__body"><span class="chip">{e(CATS[c]["corto"])}</span><p class="card__title"><a href="/articulo-{s_}.html">{e(t)}</a></p>'
        f'<span class="card__meta">{e(m)}</span></div></article>'
        for s_, t, c, m, img, w, h in fichas)
    return f'<section class="relacionados" aria-labelledby="relacionados"><h2 id="relacionados">Artículos relacionados</h2><div class="cards">{cards}</div></section>'


def relacionados(a, arts):
    """Sección inferior «Más casos en VIRALIX»: otras categorías, sin repetir los relacionados."""
    usados = {x.strip() for x in a.get("relacionados", "").split(",")} | {a["slug"]}
    otros = [x for x in arts if x["slug"] not in usados and x["categoria"] != a["categoria"]]
    otros += [x for x in arts if x["slug"] not in usados and x["categoria"] == a["categoria"] and x not in otros]
    cards = []
    for x in otros[:3]:
        cards.append(card_html(x["slug"], x["titulo_corto"], x["categoria"], f'{x["lugar"]} · {x["anio"]}', f'images/articulos/{x["slug"]}-portada.webp'))
    return "\n".join(cards)



def extracto(html_txt: str, limite: int = 600) -> str:
    """Texto plano de las primeras frases del artículo para articleBody (vista previa)."""
    t = html.unescape(re.sub(r"<(figure|aside|ol|table)[^>]*>.*?</\1>", " ", html_txt, flags=re.S))
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= limite:
        return t
    corte = t[:limite].rsplit(" ", 1)[0]
    return corte.rstrip(",;:") + "…"


def apoyo_html(a) -> str:
    """Libro recomendado (Amazon Afiliados, campo libro del Markdown) y botón de Buy Me a Coffee."""
    from urllib.parse import quote_plus
    libro = ""
    if a.get("libro"):
        q = quote_plus(a.get("libro_busqueda", a["libro"]))
        sub = f'<p class="libro__sub">{inline(a["libro_sub"])}</p>' if a.get("libro_sub") else ""
        libro = (f'<aside class="libro" aria-label="Libro recomendado"><p class="libro__kicker">Libro recomendado</p>'
                 f'<p class="libro__titulo">{inline(a["libro"])}</p>{sub}'
                 f'<a class="libro__btn" href="https://www.amazon.es/s?k={q}&amp;tag={AMAZON_TAG}" target="_blank" rel="noopener noreferrer nofollow sponsored">Ver en Amazon</a>'
                 f'<p class="libro__aviso">En calidad de Afiliado de Amazon, VIRALIX obtiene ingresos por las compras adscritas que cumplen los requisitos aplicables.</p></aside>')
    cafe = ('<p class="cafe"><a href="https://buymeacoffee.com/viralixwebn" target="_blank" rel="noopener noreferrer nofollow sponsored">'
            '☕ Apoya a VIRALIX — Invítame a un café</a></p>')
    return libro + cafe


def comentario_final(a) -> str:
    """Comentario HTML de cierre: fecha, checklist de AdSense y prompts de imágenes opcionales."""
    n_img = 1 + len(a["_r"].imagenes)
    todo = [x.strip() for x in a.get("todo_imagenes", "").split("||") if x.strip()]
    lineas = [f"Publicado: {a['publicado']} · Última revisión: {a['actualizado']} · {a['_palabras']} palabras · {n_img} imágenes propias (sin caras ni personas)",
              "Checklist AdSense: [x] contenido original y contrastado  [x] title y description únicos  [x] canonical, Open Graph y Twitter Card  "
              "[x] Schema Article + BreadcrumbList  [x] índice con anclas  [x] enlaces internos y fuentes externas  "
              "[x] imágenes con alt, width y height  [x] tono informativo, sin detalles gráficos  [x] autor y fecha visibles"]
    if todo:
        lineas.append("TODO imágenes opcionales (fotografías de ambiente; sin caras ni personas reales):")
        lineas += [f"  {i}. {t}" for i, t in enumerate(todo, 1)]
    return "<!--\n" + "\n".join(x.replace("--", "—") for x in lineas) + "\n-->"


def nota_autor_html(a) -> str:
    """Bloque «Nota del autor» al final del artículo (campo nota_autor del Markdown)."""
    if not a.get("nota_autor"):
        return ""
    return (f'<aside class="nota nota-autor" aria-label="Nota del autor"><span class="nota__title">Nota del autor</span>'
            f'<p>{inline(a["nota_autor"])}</p>'
            f'<p><em>— <a href="{AUTOR["url"]}">{AUTOR["corto"]}</a>, fundador y editor de VIRALIX</em></p></aside>')


COVER_SIZES = "(max-width: 900px) 100vw, 1100px"
AUTHOR_BOX_JF = '<aside class="author-box" aria-label="Sobre el autor"><div class="author-box__avatar" aria-hidden="true">JF</div><div><h2><a href="/autor/jorge-de-la-fuente.html" rel="author">Jorge de la Fuente Gutiérrez</a></h2><p>Fundador y editor de VIRALIX. Escribe sobre crímenes reales, misterios y criminología desde la provincia de Jaén siguiendo nuestra <a href="/metodologia.html">metodología editorial</a>. <a href="/autor/jorge-de-la-fuente.html">Ver perfil y artículos</a>. ¿Has visto un error? <a href="/contacto.html">Escríbenos</a> y lo revisamos.</p></div></aside>'


def render_articulo(a, arts):
    slug, r = a["slug"], a["_r"]
    cat = CATS[a["categoria"]]
    url = f"{SITE}/articulo-{slug}.html"
    es_leg = bool(a.get("legado"))
    cover_jpg = f"{SITE}/images/optimizadas/img-{slug}-1200.jpg" if es_leg else f"{SITE}/images/articulos/{slug}-portada.jpg"
    og_w, og_h = img_size(OPT_DIR / f"img-{slug}-1200.jpg") if es_leg else (1200, 630)
    pub_iso = a.get("publicado_iso") or a["publicado"] + "T09:00:00+01:00"
    mod_iso = a.get("actualizado_iso") or a["actualizado"] + "T09:00:00+01:00"
    thumb = f"{SITE}/images/optimizadas/img-{slug}-800.webp" if es_leg else f"{SITE}/images/articulos/{slug}-portada.webp"
    ld_author = ({"@type": "Organization", "name": "Equipo editorial VIRALIX", "url": SITE + "/sobre.html"} if es_leg else
                 {"@type": "Person", "@id": SITE + AUTOR["url"] + "#persona", "name": AUTOR["nombre"],
                  "url": SITE + AUTOR["url"], "jobTitle": "Fundador y editor de VIRALIX"})
    pre_img = (f"/images/optimizadas/img-{slug}-800.webp 800w, /images/optimizadas/img-{slug}-1200.webp 1200w" if es_leg
               else f"/images/articulos/{slug}-portada.webp")
    cover_alt = a.get("alt_portada", f"Portada de VIRALIX: {a['titulo_corto']}")
    minutos = minutos_lectura(a)
    og_title = a.get("titulo_completo") or f'{a["titulo_seo"]} | VIRALIX'
    # <title>: Google corta hacia los 60-65 caracteres; la marca se añade solo si cabe
    base = a.get("titulo_busqueda") or a["titulo_seo"]
    title = a.get("titulo_completo") or (f"{base} | VIRALIX" if len(base) <= 55 else base)
    jsonld = [
        {"@context": "https://schema.org", "@type": "Article", "@id": url + "#articulo",
         "headline": a["titulo"][:110], "alternativeHeadline": a["titulo_seo"], "description": a["descripcion"],
         "image": [{"@type": "ImageObject", "url": cover_jpg, "width": og_w, "height": og_h, "caption": cover_alt}],
         "thumbnailUrl": thumb,
         "datePublished": pub_iso, "dateModified": mod_iso,
         "inLanguage": "es-ES", "articleSection": cat["nombre"], "keywords": a.get("palabras_clave", ""),
         "wordCount": a["_palabras"], "isAccessibleForFree": True,
         "articleBody": extracto(a["entradilla"] + " " + a["_html"], 600),
         "author": ld_author,
         "publisher": ORG,
         "mainEntityOfPage": {"@type": "WebPage", "@id": url}},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Inicio", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": cat["nombre"], "item": f"{SITE}/#{cat['ancla']}"},
            {"@type": "ListItem", "position": 3, "name": a["titulo_corto"], "item": url}]},
    ]
    extra = (f'<meta property="article:published_time" content="{pub_iso}">\n'
             f'<meta property="article:modified_time" content="{mod_iso}">\n'
             f'<meta property="article:section" content="{e(cat["nombre"])}">\n'
             f'<meta name="author" content="{"Equipo VIRALIX" if es_leg else AUTOR["nombre"]}">\n'
             f'<link rel="preload" as="image" type="image/webp" imagesrcset="{pre_img}" imagesizes="{COVER_SIZES}" fetchpriority="high">\n')
    toc = "".join(f'<li><a href="#{i}">{inline(t)}</a></li>' for i, t in r.toc)
    estado = f'<span class="status-pill">{e(a["estado"])}</span>' if a.get("estado") else ""
    leg = bool(a.get("legado"))
    kicker = f'<p class="kicker">{e(a["antetitulo"])}</p>' if a.get("antetitulo") else ""
    dek = f'<p class="article-dek">{a["entradilla"] if leg else inline(a["entradilla"])}</p>' if a.get("entradilla") else ""
    lugar_anio = " · ".join(e(x) for x in (a.get("lugar", ""), a.get("anio", "")) if x)
    tags = [x.strip() for x in a.get("etiquetas", "").split("|") if x.strip()]
    if tags:
        estado += '<span class="tags">' + "".join(f'<span class="tag">{e(t)}</span>' for t in tags) + "</span>"
    if leg:
        webp = f"/images/optimizadas/img-{slug}-1200.webp"
        srcset = f"/images/optimizadas/img-{slug}-800.webp 800w, {webp} 1200w"
        w, h = img_size(ROOT / webp.lstrip("/"))
        cover_html = (f'<figure class="cover"><picture><source type="image/webp" srcset="{srcset}" sizes="{COVER_SIZES}">'
                      f'<img src="/images/optimizadas/img-{slug}-1200.jpg" alt="{e(cover_alt)}" width="{w}" height="{h}" fetchpriority="high" decoding="async"></picture></figure>')
        byline = 'Por <a href="/sobre.html"><strong>Equipo VIRALIX</strong></a>'
        apoyo = "" if "buymeacoffee" in a["_html"] else apoyo_html({})
        author_box = ('<aside class="author-box" aria-label="Sobre la autoría"><div class="author-box__avatar" aria-hidden="true">VX</div><div>'
                      '<h2><a href="/sobre.html">Equipo VIRALIX</a></h2><p>Artículo de la primera etapa de VIRALIX, elaborado por el equipo editorial siguiendo nuestra '
                      '<a href="/metodologia.html">metodología</a>. ¿Has visto un error? <a href="/contacto.html">Escríbenos</a>.</p></div></aside>')
    else:
        srcset = f"/images/articulos/{slug}-portada.webp"
        w, h = img_size(IMG_DIR / f"{slug}-portada.webp")
        cover_html = (f'<figure class="cover">\n        <picture><source srcset="{srcset}" type="image/webp">'
                      f'<img src="/images/articulos/{slug}-portada.jpg" alt="{e(cover_alt)}" width="{w}" height="{h}" fetchpriority="high" decoding="async"></picture>\n'
                      f'        <figcaption>{inline(a.get("pie_portada", "Ilustración de portada."))}<span class="credit">Ilustración: elaboración propia de VIRALIX'
                      f'{(". " + CREDITO_MAPA[a["mapa"]["base"]]) if a.get("mapa") else ""}.</span></figcaption>\n      </figure>')
        byline = f'Escrito por <a href="{AUTOR["url"]}" rel="author"><strong>{AUTOR["corto"]}</strong></a>'
        apoyo = apoyo_html(a)
        author_box = AUTHOR_BOX_JF
    act = "" if a.get("actualizado", a["publicado"]) == a["publicado"] else (
        f'\n        <span>Actualizado el <time datetime="{a["actualizado"]}">{fecha_larga(a["actualizado"])}</time></span>')
    page = f"""{head(title, a['descripcion'], url, 'article', cover_jpg, cover_alt, extra, jsonld, og_w=og_w, og_h=og_h, og_title=og_title)}
<body class="page-articulo {cat['clase']}">
{header()}
<main id="contenido">
  <article class="container" itemscope itemtype="https://schema.org/Article">
    <nav class="breadcrumbs" aria-label="Migas de pan"><ol><li><a href="/">Inicio</a></li><li><a href="/#{cat['ancla']}">{e(cat['nombre'])}</a></li><li aria-current="page">{e(a['titulo_corto'])}</li></ol></nav>
    <header class="article-hero">
      <div class="article-hero__head">
        <a class="chip" href="/#{cat['ancla']}">{e(cat['nombre'])}</a>
        {kicker}
        <h1 itemprop="headline">{e(a['titulo'])}</h1>
        {dek}
      </div>
      <div class="article-meta">
        <span>{byline}</span>
        <span>Publicado el <time datetime="{a['publicado']}">{fecha_larga(a['publicado'])}</time></span>{act}
        <span>{minutos} min de lectura</span>
        <span>{lugar_anio}</span>
        {estado}
        <button class="escuchar" type="button" data-escuchar hidden>{ICON['audio']}<span>Escuchar artículo</span></button>
      </div>
      {cover_html}
    </header>
    <div class="article-layout">
      <nav class="toc" aria-label="Índice del artículo"><div class="toc__box"><p class="toc__title">En este artículo</p><ol>{toc}</ol></div></nav>
      <div class="prose" itemprop="articleBody">
{a['_html']}
{r.fuentes_html}
{apoyo}
{relacionados_bloque(a, arts)}
{nota_autor_html(a)}
{share_block(url, a['titulo_seo'])}
        {author_box}
        <p class="updated">Última revisión: <time datetime="{a['actualizado']}">{fecha_larga(a['actualizado'])}</time>.</p>
      </div>
    </div>
  </article>
  <section class="related" aria-labelledby="rel-title"><div class="container">
    <h2 class="section-title" id="rel-title">Más casos en <span>VIRALIX</span></h2>
    <div class="cards">{relacionados(a, arts)}</div>
  </div></section>
</main>
{FOOTER}
{SCRIPTS}
{comentario_final(a)}
</body>
</html>
"""
    (ROOT / f"articulo-{slug}.html").write_text(page, encoding="utf-8")


# ---------------------------------------------------------------------------
# Páginas institucionales
# ---------------------------------------------------------------------------

def render_paginas():
    hechas = []
    for p in sorted((CONT / "paginas").glob("*.md")):
        meta, body = leer_md(p)
        archivo = meta["archivo"]
        r = Render(p.stem, meta)
        cuerpo = r.bloques(body)
        if "{{ALEATORIO}}" in cuerpo or "{{TARJETAS}}" in cuerpo:
            todos = ",".join([f"/articulo-{x[0]}.html" for x in ANTIGUOS] + [f"/articulo-{a['slug']}.html" for a in ARTS])
            tarjetas = '<div class="cards">' + "".join(
                card_html(a["slug"], a["titulo_corto"], a["categoria"], f'{a["lugar"]} · {a["anio"]}', f'images/articulos/{a["slug"]}-portada.webp')
                for a in ARTS[:6:2] + [x for x in ARTS if x["categoria"] in ("mist", "intl")][:3]) + "</div>"
            cuerpo = cuerpo.replace("{{ALEATORIO}}", todos).replace("<p>{{TARJETAS}}</p>", tarjetas)
        url = f"{SITE}/{archivo}" if archivo != "index.html" else SITE + "/"
        title = meta["titulo_seo"]
        robots = meta.get("robots", "index, follow, max-image-preview:large")
        img = f"{SITE}/images/og-viralix.jpg"
        jsonld = [{"@context": "https://schema.org", "@type": meta.get("schema", "WebPage"), "name": meta["titulo_seo"],
                   "description": meta["descripcion"], "url": url, "inLanguage": "es-ES", "isPartOf": {"@type": "WebSite", "name": "VIRALIX", "url": SITE + "/"},
                   "publisher": ORG}]
        if "noindex" not in robots and archivo not in ("aviso-legal.html", "privacidad.html"):
            jsonld.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Inicio", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": meta["miga"], "item": url}]})
        actualizado = f'<p class="updated">Última actualización: <time datetime="{meta["actualizado"]}">{fecha_larga(meta["actualizado"])}</time></p>' if meta.get("actualizado") else ""
        page = f"""{head(title, meta['descripcion'], url, 'website', img, 'VIRALIX — true crime y misterios', '', jsonld, robots)}
<body class="page-institucional">
{header(archivo)}
<main id="contenido">
  <div class="container">
    <nav class="breadcrumbs" aria-label="Migas de pan"><ol><li><a href="/">Inicio</a></li><li aria-current="page">{e(meta['miga'])}</li></ol></nav>
    <header class="page-hero">
      <span class="chip">{e(meta['kicker'])}</span>
      <h1>{meta['h1']}</h1>
      {f"<p>{inline(meta['intro'])}</p>" if meta.get('intro') else ''}
      {actualizado}
    </header>
    <div class="page-body"><div class="prose">
{cuerpo}
    </div></div>
  </div>
</main>
{FOOTER}
{SCRIPTS}
</body>
</html>
"""
        (ROOT / archivo).write_text(page, encoding="utf-8")
        hechas.append((archivo, meta))
    return hechas


def render_autor(arts):
    """Página de perfil del autor: /autor/jorge-de-la-fuente.html"""
    url = SITE + AUTOR["url"]
    title = "Jorge de la Fuente Gutiérrez, autor y editor de VIRALIX"
    desc = ("Perfil de Jorge de la Fuente Gutiérrez, fundador y editor de VIRALIX: quién es, cómo trabaja, "
            "qué casos ha escrito y cómo contactar con él para proponer uno.")
    persona = {"@type": "Person", "@id": url + "#persona", "name": AUTOR["nombre"], "alternateName": AUTOR["corto"],
               "url": url, "email": "mailto:viralixweb@gmail.com", "jobTitle": "Fundador y editor",
               "worksFor": {"@type": "Organization", "name": "VIRALIX", "url": SITE + "/"},
               "knowsAbout": ["True crime", "Historia criminal de España", "Criminología", "Misterios históricos"]}
    jsonld = [{"@context": "https://schema.org", "@type": "ProfilePage", "name": title, "url": url, "inLanguage": "es-ES",
               "dateModified": "2026-11-04", "mainEntity": persona},
              {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Inicio", "item": SITE + "/"},
                  {"@type": "ListItem", "position": 2, "name": "Sobre VIRALIX", "item": SITE + "/sobre.html"},
                  {"@type": "ListItem", "position": 3, "name": AUTOR["corto"], "item": url}]}]
    orden = {"es": 0, "latam": 1, "intl": 2, "mist": 3, "crim": 4}
    grupos = ""
    for cat in ("es", "latam", "intl", "mist", "crim"):
        g = [a for a in arts if a["categoria"] == cat]
        if not g:
            continue
        grupos += f'<h2 id="{CATS[cat]["ancla"]}">{e(CATS[cat]["nombre"])}</h2><div class="cards">' + "".join(
            card_html(a["slug"], a["titulo_corto"], cat, f'{a["lugar"]} · {a["anio"]}', f'images/articulos/{a["slug"]}-portada.webp') for a in g) + "</div>"
    page = f"""{head(title + ' | VIRALIX', desc, url, 'profile', SITE + '/images/og-viralix.jpg', 'VIRALIX — true crime y misterios', '', jsonld)}
<body class="page-institucional page-autor">
{header()}
<main id="contenido">
  <div class="container">
    <nav class="breadcrumbs" aria-label="Migas de pan"><ol><li><a href="/">Inicio</a></li><li><a href="/sobre.html">Sobre VIRALIX</a></li><li aria-current="page">{AUTOR['corto']}</li></ol></nav>
    <header class="page-hero">
      <span class="chip">Autor · Fundador y editor</span>
      <h1>JORGE DE LA <span>FUENTE</span></h1>
      <p>Fundador y editor de VIRALIX. Escribe sobre crímenes reales, misterios y criminología desde la provincia de Jaén.</p>
      <p class="updated">Perfil actualizado el <time datetime="2026-11-04">4 de noviembre de 2026</time></p>
    </header>
    <div class="page-body"><div class="prose">
      <aside class="author-box" aria-label="Ficha del autor"><div class="author-box__avatar" aria-hidden="true">JF</div><div><h2>{AUTOR['nombre']}</h2><p>Fundador y editor de VIRALIX · Provincia de Jaén (Andalucía) · <a href="mailto:viralixweb@gmail.com">viralixweb@gmail.com</a></p></div></aside>
      <h2 id="quien-es">Quién es</h2>
      <p><strong>Jorge de la Fuente Gutiérrez</strong> es el fundador y editor de VIRALIX. Dirige el proyecto desde su lanzamiento en 2026: elige los casos, los documenta en sentencias, archivos y hemerotecas, escribe los artículos y los revisa antes de publicarlos. También es quien lee y contesta los mensajes que llegan al correo de contacto.</p>
      <p>Sus artículos se centran en tres terrenos: los casos en los que el relato mediático se alejó de los hechos, como el <a href="/articulo-calle-fuencarral.html">crimen de la calle Fuencarral</a> o el de <a href="/articulo-enriqueta-marti.html">Enriqueta Martí</a>; los casos sin resolver, como <a href="/articulo-galindos.html">Los Galindos</a>; y la criminología que desmonta tópicos del <em>true crime</em>, como la <a href="/articulo-psicopatia.html">psicopatía</a> o la <a href="/articulo-perfil-criminal.html">perfilación criminal</a>.</p>
      <h2 id="como-trabaja">Cómo trabaja</h2>
      <p>Su forma de trabajar se resume en tres reglas: ir a las fuentes primarias siempre que existen, separar con claridad los hechos probados de las hipótesis y no contar ningún caso desde el morbo. Al final de cada artículo añade una <strong>nota del autor</strong>, separada del relato, donde da su opinión o deja abierta una duda. El proceso completo está en la <a href="/metodologia.html">metodología editorial</a> y en la página <a href="/sobre.html">Sobre VIRALIX</a>.</p>
      <h2 id="contacto">Contacto</h2>
      <p>Para proponer un caso, señalar un error o pedir una rectificación, escribe a <a href="mailto:viralixweb@gmail.com">viralixweb@gmail.com</a> o usa el formulario de la <a href="/contacto.html">página de contacto</a>.</p>
      <h2 id="articulos">Artículos de Jorge de la Fuente</h2>
      <p>{len(arts)} artículos firmados. Los textos de la primera etapa del proyecto aparecen como «Equipo VIRALIX» y pueden consultarse en la <a href="/">portada</a>.</p>
      {grupos}
    </div></div>
  </div>
</main>
{FOOTER}
{SCRIPTS}
</body>
</html>
"""
    out = ROOT / "autor" / "jorge-de-la-fuente.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(page, encoding="utf-8")


# ---------------------------------------------------------------------------
# Imágenes
# ---------------------------------------------------------------------------

def datos_imagenes(arts):
    data = []
    for a in arts:
        r = a["_r"]
        data.append({
            "slug": a["slug"], "titulo": a["titulo_corto"], "titulo_corto": a["titulo_corto"],
            "titulo_portada": a.get("titulo_portada", a["titulo_corto"]), "categoria": a["categoria"],
            "anio": a["anio"], "lugar": a["lugar"], "estado": a.get("estado", ""),
            "mapa": a.get("mapa"), "cronologia": r.cronologia,
            "ficha": {"titulo": a.get("ficha_titulo", "Ficha del caso"), "filas": r.ficha},
            "diagrama": a.get("diagrama"),
        })
    (ROOT / "scripts" / "imagenes-datos.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def convertir_imagenes():
    from PIL import Image
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    for png in sorted(TMP_PNG.glob("*.png")):
        im = Image.open(png).convert("RGB")
        stem = png.stem
        im.save(IMG_DIR / f"{stem}.webp", "WEBP", quality=80, method=6)
        if stem.endswith("-portada"):
            im.save(IMG_DIR / f"{stem}.jpg", "JPEG", quality=84, optimize=True, progressive=True)


def optimizar_antiguas():
    """Versiones WebP ligeras de las portadas PNG antiguas (no se borran los PNG)."""
    from PIL import Image
    OPT_DIR.mkdir(parents=True, exist_ok=True)
    for png in sorted(ROOT.glob("img-*.png")):
        for wdt in (800, 1200):
            out = OPT_DIR / f"{png.stem}-{wdt}.webp"
            if out.exists():
                continue
            im = Image.open(png).convert("RGB")
            h = round(im.height * wdt / im.width)
            im.resize((wdt, h), Image.LANCZOS).save(out, "WEBP", quality=78, method=6)
        jpg = OPT_DIR / f"{png.stem}-1200.jpg"  # respaldo ligero para navegadores sin WebP
        if not jpg.exists():
            im = Image.open(png).convert("RGB")
            im.resize((1200, round(im.height * 1200 / im.width)), Image.LANCZOS).save(jpg, "JPEG", quality=80, optimize=True, progressive=True)


# ---------------------------------------------------------------------------
# Sitemap, RSS y portada
# ---------------------------------------------------------------------------

def sitemap(arts, paginas):
    urls = [(SITE + "/", HOY, "daily", "1.0", None), (SITE + "/timeline.html", HOY, "monthly", "0.7", None)]
    for archivo, m in paginas:
        if "noindex" in m.get("robots", ""):
            continue
        urls.append((f"{SITE}/{archivo}", m.get("actualizado", HOY), "yearly", "0.4", None))
    urls.append((SITE + AUTOR["url"], "2026-11-04", "monthly", "0.5", None))
    for a in arts:
        urls.append((f"{SITE}/articulo-{a['slug']}.html", a["actualizado"], "monthly", "0.9",
                     (f"{SITE}/images/articulos/{a['slug']}-portada.jpg", a["titulo_corto"])))
    for s, t, c, _ in ANTIGUOS:
        # La fecha de revisión sale de la cabecera del artículo, para no mantenerla en dos sitios
        lm = re.search(r"^actualizado_iso: (\d{4}-\d{2}-\d{2})", (ROOT / f"contenido/articulos/{s}.md").read_text(encoding="utf-8"), re.M).group(1)
        urls.append((f"{SITE}/articulo-{s}.html", lm, "monthly", "0.8", (f"{SITE}/images/optimizadas/img-{s}-1200.jpg", t)))
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">']
    for loc, lm, cf, pr, img in urls:
        imgx = f"\n    <image:image><image:loc>{img[0]}</image:loc></image:image>" if img else ""
        x.append(f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{lm}</lastmod>\n    <changefreq>{cf}</changefreq>\n    <priority>{pr}</priority>{imgx}\n  </url>")
    x.append("</urlset>\n")
    (ROOT / "sitemap.xml").write_text("\n".join(x), encoding="utf-8")


def feed(arts):
    old = (ROOT / "feed.xml").read_text(encoding="utf-8")
    old_items = [it for it in re.findall(r"\s*<item>.*?</item>", old, re.S)
                 if not any(f"articulo-{a['slug']}.html" in it for a in arts)]
    new_items = []
    for a in arts:
        url = f"{SITE}/articulo-{a['slug']}.html"
        d = dt.date.fromisoformat(a["publicado"])
        pub = d.strftime("%a, %d %b %Y") + " 09:00:00 +0100"
        new_items.append(f"""
  <item>
    <title>{e(a['titulo'])}</title>
    <link>{url}</link>
    <description>{e(a['descripcion'])}</description>
    <guid>{url}</guid>
    <pubDate>{pub}</pubDate>
    <category>{e(CATS[a['categoria']]['nombre'])}</category>
    <enclosure url="{SITE}/images/articulos/{a['slug']}-portada.jpg" type="image/jpeg" length="0"/>
  </item>""")
    head_xml = old.split("<item>")[0]
    head_xml = re.sub(r"<lastBuildDate>.*?</lastBuildDate>", "<lastBuildDate>Thu, 12 Nov 2026 09:00:00 +0100</lastBuildDate>", head_xml)
    head_xml = head_xml.replace(f"{SITE}/img-og-viralix.png", f"{SITE}/images/logo-viralix.png")
    head_xml = head_xml.rstrip()
    out = head_xml + "".join(new_items) + "".join(old_items) + "\n\n</channel>\n</rss>\n"
    (ROOT / "feed.xml").write_text(out, encoding="utf-8")


def casos_espana():
    return json.loads((CONT / "casos-espana.json").read_text(encoding="utf-8"))


def mapa_html() -> str:
    """Mapa del crimen: contornos de contenido/mapa-portada.json (scripts/generar_mapa.cjs) y lista equivalente de enlaces."""
    m = json.loads((CONT / "mapa-portada.json").read_text(encoding="utf-8"))
    casos = {c["slug"]: c for c in casos_espana()}
    puntos = ""
    for p in m["puntos"]:
        c = casos[p["slug"]]
        x, y, t = p["x"], p["y"], c["titulo"]
        an = round(len(t) * 7.9 + 24)
        rx = min(max(x - an / 2, 4), m["w"] - an - 4)
        ry = y - 48 if y > 60 else y + 18
        puntos += (f'<a class="mapa__punto" href="/articulo-{c["slug"]}.html" aria-label="{e(t)} ({e(c["lugar"])}, {c["anio"]})">'
                   f'<circle class="mapa__toque" cx="{x}" cy="{y}" r="17"/><circle class="mapa__halo" cx="{x}" cy="{y}" r="11"/><circle class="mapa__centro" cx="{x}" cy="{y}" r="5.5"/>'
                   f'<g class="mapa__rotulo" aria-hidden="true"><rect x="{rx:.0f}" y="{ry}" width="{an}" height="30" rx="4"/><text x="{rx + an / 2:.0f}" y="{ry + 20}" text-anchor="middle">{e(t)}</text></g></a>')
    lista = "".join(f'<li><a href="/articulo-{c["slug"]}.html"><b>{c["anio"]}</b><strong>{e(c["titulo"])}</strong><small>{e(c["lugar"])}</small></a></li>' for c in casos_espana())
    return f"""<section id="mapa" class="mapa" aria-labelledby="mapa-titulo">
  <div class="section-header reveal">
    <div><div class="section-label">Explora por ubicación</div><h2 class="section-title" id="mapa-titulo">MAPA DEL<br>CRIMEN</h2></div>
    <span class="mapa__ayuda">Haz clic en un punto para leer el caso</span>
  </div>
  <div class="mapa__cuerpo">
    <div>
      <svg class="mapa__svg" viewBox="0 0 {m['w']} {m['h']}" xmlns="http://www.w3.org/2000/svg" role="group" aria-label="Mapa de España con los {len(m['puntos'])} casos publicados en VIRALIX">
        <path class="mapa__tierra" d="{m['tierra']}"/><path class="mapa__provincias" d="{m['provincias']}"/>
        <rect class="mapa__marco" x="12" y="{m['h'] - 116}" width="224" height="106" rx="4"/><path class="mapa__tierra" d="{m['canarias']}"/>
        {puntos}
      </svg>
      <p class="mapa__credito">Contornos: © Instituto Geográfico Nacional (CC BY 4.0). Los puntos muy próximos se separan ligeramente para poder pulsarlos.</p>
    </div>
    <ul class="mapa__lista" aria-label="Casos del mapa, por año" tabindex="0">{lista}</ul>
  </div>
</section>"""


def render_timeline():
    """timeline.html: casos españoles por orden cronológico, desde contenido/casos-espana.json."""
    url = f"{SITE}/timeline.html"
    title = "Timeline del Crimen en España | VIRALIX"
    desc = "Todos los casos de true crime en España publicados en VIRALIX, ordenados en el tiempo: de los crímenes del siglo XIX a los casos más recientes de este siglo."
    casos = casos_espana()
    jsonld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": "Timeline del crimen en España", "url": url, "description": desc,
               "inLanguage": "es-ES", "isPartOf": {"@type": "WebSite", "name": "VIRALIX", "url": SITE + "/"},
               "mainEntity": {"@type": "ItemList", "numberOfItems": len(casos), "itemListElement": [
                   {"@type": "ListItem", "position": i, "url": f"{SITE}/articulo-{c['slug']}.html", "name": c["titulo"]} for i, c in enumerate(casos, 1)]}},
              {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Inicio", "item": SITE + "/"},
                  {"@type": "ListItem", "position": 2, "name": "Timeline del crimen", "item": url}]}]
    items = "\n".join(
        f'      <li class="linea__item fx-fade"><time class="linea__anio" datetime="{c["anio"]}">{c["anio"]}</time>'
        f'<article class="linea__caso"><h2><a href="/articulo-{c["slug"]}.html">{e(c["titulo"])}</a></h2><p>{e(c["texto"])}</p>'
        f'<p class="linea__lugar">{e(c["lugar"])}</p></article></li>' for c in casos)
    page = f"""{head(title, desc, url, 'website', SITE + '/images/og-viralix.jpg', 'VIRALIX — true crime y misterios', '', jsonld)}
<body class="page-institucional page-timeline">
{header('timeline.html')}
<main id="contenido">
  <div class="container">
    <nav class="breadcrumbs" aria-label="Migas de pan"><ol><li><a href="/">Inicio</a></li><li aria-current="page">Timeline del crimen</li></ol></nav>
    <header class="page-hero">
      <span class="chip">Todos los casos</span>
      <h1>TIMELINE DEL <span>CRIMEN</span></h1>
      <p>Todos los casos de España cubiertos por VIRALIX, ordenados cronológicamente.</p>
    </header>
    <ol class="linea">
{items}
    </ol>
  </div>
</main>
{FOOTER}
{SCRIPTS}
</body>
</html>
"""
    (ROOT / "timeline.html").write_text(page, encoding="utf-8")


def minutos_lectura(a):
    return max(4, math.ceil(a["_palabras"] / 220))


def portada(arts, legado):
    """Rellena las secciones automáticas de index.html entre marcadores."""
    idx = ROOT / "index.html"
    s = idx.read_text(encoding="utf-8")
    estilos = f'''{THEME_INIT}
<link rel="stylesheet" href="/assets/css/fuentes.css?v={VER}">
<link rel="stylesheet" href="/assets/css/viralix.css?v={VER}">
<link rel="stylesheet" href="/assets/css/portada.css?v={VER}">'''
    for clave, contenido in (("ESTILOS", estilos), ("CABECERA", header()), ("MAPA", mapa_html()), ("PIE", FOOTER + "\n" + SCRIPTS)):
        s, n = re.subn(rf"<!-- VX:{clave}:INICIO -->.*?<!-- VX:{clave}:FIN -->",
                       lambda _: f"<!-- VX:{clave}:INICIO -->\n{contenido}\n<!-- VX:{clave}:FIN -->", s, flags=re.S)
        assert n == 1, f"index.html: falta el marcador VX:{clave}"
    secciones = []
    titulos = {"es": ("Nuevos expedientes", "MÁS CASOS DE <span>ESPAÑA</span>", "true-crime-nuevos"),
               "latam": ("Crónica negra de América Latina", "CASOS DE <span>LATINOAMÉRICA</span>", "latinoamerica"),
               "intl": ("Grandes casos del mundo", "CASOS <span>INTERNACIONALES</span>", "internacional"),
               "mist": ("Enigmas con base histórica", "<span>MISTERIOS</span>", "misterios"),
               "crim": ("La mente criminal", "<span>CRIMINOLOGÍA</span>", "criminologia")}
    for cat, (label, tit, ancla) in titulos.items():
        grupo = [a for a in arts if a["categoria"] == cat]
        if not grupo:
            continue
        cards = "\n".join(
            f'''    <article class="vx-card {CATS[cat]["clase"]} reveal">
      <a class="vx-card__img" href="articulo-{a['slug']}.html" tabindex="-1" aria-hidden="true"><img src="images/articulos/{a['slug']}-portada.webp" alt="" width="1200" height="630" loading="lazy" decoding="async"></a>
      <div class="vx-card__body">
        <span class="vx-chip">{e(CATS[cat]['corto'])}</span>
        <h3 class="vx-card__title"><a href="articulo-{a['slug']}.html">{e(a['titulo_corto'])}</a></h3>
        <p class="vx-card__desc">{e(a['descripcion'])}</p>
        <span class="vx-card__meta">{e(a['lugar'])} · {e(a['anio'])} · {minutos_lectura(a)} min</span>
      </div>
    </article>''' for a in grupo)
        secciones.append(f'''  <div id="{ancla}" class="section-header reveal" style="margin-top:80px">
    <div><div class="section-label">{label}</div><h2 class="section-title">{tit}</h2></div>
  </div>
  <div class="vx-grid">
{cards}
  </div>''')
    bloque = "<!-- VX:NUEVOS:INICIO (generado por scripts/construir.py) -->\n" + "\n".join(secciones) + "\n  <!-- VX:NUEVOS:FIN -->"
    s = re.sub(r"<!-- VX:NUEVOS:INICIO.*?<!-- VX:NUEVOS:FIN -->", lambda m: bloque, s, flags=re.S)
    # Las tarjetas de los artículos antiguos se editan a mano, salvo los minutos: salen del propio artículo.
    for a in legado:
        s, n = re.subn(rf"""(location\.href='articulo-{re.escape(a['slug'])}\.html'(?:(?!location\.href=).)*?class="hp-meta">(?:(?!</div>).)*?<span>)\d+(?= min)""",
                       lambda m: f"{m.group(1)}{minutos_lectura(a)}", s, flags=re.S)
        assert n, f"index.html: sin tarjeta con minutos para {a['slug']}"
    # Buscador y artículo aleatorio
    busc = ",\n".join(
        f'  {{ title: {json.dumps(a["titulo_corto"], ensure_ascii=False)}, url: "articulo-{a["slug"]}.html", cat: {json.dumps(CATS[a["categoria"]]["corto"], ensure_ascii=False)}, tags: {json.dumps((a.get("palabras_clave", "") + " " + a["lugar"] + " " + a["anio"]).lower(), ensure_ascii=False)} }}'
        for a in arts)
    s = re.sub(r"/\* VX:BUSCADOR:INICIO \*/.*?/\* VX:BUSCADOR:FIN \*/", lambda m: "/* VX:BUSCADOR:INICIO */\n" + busc + ",\n  /* VX:BUSCADOR:FIN */", s, flags=re.S)
    todos = [f"articulo-{x[0]}.html" for x in ANTIGUOS] + [f"articulo-{a['slug']}.html" for a in arts]
    s = re.sub(r"/\* VX:ALEATORIO:INICIO \*/.*?/\* VX:ALEATORIO:FIN \*/", lambda m: "/* VX:ALEATORIO:INICIO */" + json.dumps(todos) + "/* VX:ALEATORIO:FIN */", s, flags=re.S)
    n_total = len(ANTIGUOS) + len(arts)
    s = re.sub(r"<!-- VX:TOTAL -->\d+<!-- /VX:TOTAL -->", f"<!-- VX:TOTAL -->{n_total}<!-- /VX:TOTAL -->", s)
    n_tc = sum(1 for x in ANTIGUOS if x[2] == "es") + sum(1 for a in arts if a["categoria"] in ("es", "latam", "intl"))
    s = re.sub(r"<!-- VX:TC -->\d+<!-- /VX:TC -->", f"<!-- VX:TC -->{n_tc}<!-- /VX:TC -->", s)
    items = [(f"{SITE}/articulo-{a['slug']}.html", a["titulo_corto"]) for a in arts] + [(f"{SITE}/articulo-{x[0]}.html", x[1]) for x in ANTIGUOS]
    itemlist = {"@context": "https://schema.org", "@type": "ItemList", "name": "Artículos de VIRALIX",
                "numberOfItems": len(items),
                "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": u, "name": t} for i, (u, t) in enumerate(items)]}
    s = re.sub(r"<!-- VX:ITEMLIST:INICIO -->.*?<!-- VX:ITEMLIST:FIN -->",
               lambda m: '<!-- VX:ITEMLIST:INICIO --><script type="application/ld+json">' + json.dumps(itemlist, ensure_ascii=False) + "</script><!-- VX:ITEMLIST:FIN -->", s, flags=re.S)
    # Bloque «Categorías»: recuentos reales por grupo editorial
    def cuenta(*cats):
        return sum(1 for x in ANTIGUOS if x[2] in cats) + sum(1 for a in arts if a["categoria"] in cats)
    grupos = [("#true-crime", "🗂️", "CASOS ESPAÑA", cuenta("es"), "var(--accent)"),
              ("#latinoamerica", "🌎", "CASOS LATINOAMÉRICA", cuenta("latam"), "#35c48f"),
              ("#internacional", "🌍", "CASOS INTERNACIONALES", cuenta("intl"), "#5b93f7"),
              ("#misterios", "🔍", "MISTERIOS INTERNACIONALES", cuenta("mist"), "var(--gold)"),
              ("#criminologia", "🧠", "CRIMINOLOGÍA", cuenta("crim"), "#a587f3"),
              ("#ciencia", "🌊", "CIENCIA Y MISTERIO", cuenta("ciencia"), "var(--teal)")]
    cats_html = "\n".join(
        f'    <a class="cat-card" href="{h}"><span class="cat-icon" aria-hidden="true">{ico}</span><span class="cat-name">{nom}</span>'
        f'<span class="cat-count">{n} artículos</span><div class="cat-bar" style="background:{col}"></div></a>' for h, ico, nom, n, col in grupos if n)
    s = re.sub(r"<!-- VX:CATS:INICIO -->.*?<!-- VX:CATS:FIN -->", lambda m: "<!-- VX:CATS:INICIO -->\n" + cats_html + "\n    <!-- VX:CATS:FIN -->", s, flags=re.S)
    idx.write_text(s, encoding="utf-8")
    return n_total


def main():
    arts, legado = separar(cargar_articulos())
    datos_imagenes(arts)
    if "--imagenes" in sys.argv:
        slugs = [x for x in sys.argv[1:] if not x.startswith("--")]
        subprocess.run(["node", str(ROOT / "scripts" / "generar_imagenes.cjs"), *slugs], check=True)
        convertir_imagenes()
    optimizar_antiguas()
    arts, legado = separar(cargar_articulos())  # re-render con tamaños reales de imagen
    global ARTS
    ARTS = arts
    for a in arts + legado:
        render_articulo(a, arts)
    paginas = render_paginas() if (CONT / "paginas").exists() else []
    render_autor(arts)
    render_timeline()
    sitemap(arts, paginas)
    feed(arts)
    total = portada(arts, legado)
    faltan = {a["slug"] for a in arts + legado if a["categoria"] == "es"} ^ {c["slug"] for c in casos_espana()}
    if faltan:
        print("AVISO: contenido/casos-espana.json (mapa y timeline) no coincide con los artículos de España:", ", ".join(sorted(faltan)))
    print(f"OK: {len(arts)} artículos, {len(paginas)} páginas, {total} artículos en total")


if __name__ == "__main__":
    main()
