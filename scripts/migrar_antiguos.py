"""Herramienta de un solo uso (noviembre de 2026): convirtió los 23 artículos hechos a mano en fuentes para la plantilla compartida.
Lee los HTML originales del commit a8806b9 y comprueba palabra por palabra que no se pierde texto editorial.
Salida: contenido/articulos/<slug>.md (front matter + cuerpo HTML limpio, formato: html)."""
import re, glob, json, html, os, sys, collections
from bs4 import BeautifulSoup, Tag, NavigableString, Comment

ROOT = "/home/user/Viralix"
sys.path.insert(0, ROOT + "/scripts")
import construir as C

ANT = {s: (t, c, m) for s, t, c, m in C.ANTIGUOS}
SKIP_CLS = ("reveal", "fade-up", "visible", "fade-in", "in-view")
RX_DROP = re.compile(r"whatsapp|wa-wrap|wa-btn|share|next-article|scroll-indicator|progress|audio")
RX_AD = re.compile(r"\bad-(slot|block)\b|adsense")
RX_SEP = re.compile(r"separador|^sep$|divider")
RX_QUOTE = re.compile(r"cita|quote")
RX_CALL = re.compile(r"verificado|alerta|alert|signal|highlight|sabias|nota|aviso|veneno|reparacion|dato-box|datos-box|caja-datos|dato-solar|box$|actualidad")
RX_TL = re.compile(r"timeline|^tl$|^tl-|crono|epoch")
RX_KV = re.compile(r"ficha-(row|item)|evidence-row|dato-row|hr-row")
RX_STAT = re.compile(r"cifra|contador|data-cell|^stat|stat-|cd-box|pill")
RX_TITLE = re.compile(r"(title|titulo|header|label|ttl|titular)$")
RX_NOITEM = re.compile(RX_CALL.pattern + r"|" + RX_QUOTE.pattern + r"|" + RX_AD.pattern + r"|" + RX_SEP.pattern + r"|" + RX_DROP.pattern + r"|conclusion|wrap|section|grid|columnas")
CAFE = ('<p class="cafe"><a href="https://buymeacoffee.com/viralixwebn" target="_blank" rel="noopener noreferrer nofollow sponsored">'
        '☕ Apoya a VIRALIX — Invítame a un café</a></p>')
AVISO = ('<p class="libro__aviso">En calidad de Afiliado de Amazon, VIRALIX obtiene ingresos por las compras adscritas que cumplen los requisitos aplicables.</p>')


def cls(t): return [c for c in (t.get("class") or []) if c not in SKIP_CLS]
def c0(t): c = cls(t); return c[0] if c else ""
def kl(t): return " ".join(cls(t))
def esc(s): return html.escape(str(s), quote=False)
def txt(n): return re.sub(r"\s+", " ", n.get_text(" ", strip=True)).strip()
def decor(n): return not re.search(r"[0-9A-Za-zÁÉÍÓÚÜáéíóúüñÑ]", txt(n))


def inline(node) -> str:
    out = []
    for ch in node.children:
        if isinstance(ch, Comment):
            continue
        if isinstance(ch, NavigableString):
            out.append(esc(ch)); continue
        n = ch.name
        if n in ("script", "style", "svg", "button"):
            continue
        if n == "br":
            out.append(" "); continue
        inner = inline(ch)
        if not inner:
            continue
        if n in ("strong", "b"):
            out.append(f"<strong>{inner}</strong>")
        elif n in ("em", "i"):
            out.append(f"<em>{inner}</em>")
        elif n == "a" and ch.get("href"):
            h = ch["href"]
            ext = ' target="_blank" rel="noopener noreferrer"' if h.startswith("http") and "viralixweb.es" not in h else ""
            out.append(f'<a href="{html.escape(h)}"{ext}>{inner}</a>')
        elif n in ("cite", "sup", "sub"):
            out.append(f"<{n}>{inner}</{n}>")
        else:
            out.append("\x00" + inner + "\x00")
    s = "".join(out)
    s = re.sub(r"(?<=[\w%)»])\x00(?=[\w¿¡(«])", " ", s).replace("\x00", "")
    return re.sub(r"\s+", " ", s).strip()


def direct_text(n): return any(isinstance(c, NavigableString) and not isinstance(c, Comment) and c.strip() for c in n.children)
def ekids(n): return [c for c in n.children if isinstance(c, Tag) and c.name not in ("script", "style", "br", "svg")]
def has_block(n): return any(c.name in ("div", "p", "h2", "h3", "h4", "h5", "ul", "ol", "table", "blockquote", "section", "aside") for c in ekids(n))


def leaves(n):
    if n.name in ("p", "h2", "h3", "h4", "h5", "li", "cite", "strong", "em", "a", "td", "th") or direct_text(n) or not has_spanish_children(n):
        return [n] if txt(n) else []
    out = []
    for c in ekids(n):
        out += leaves(c)
    return out


def has_spanish_children(n): return bool(ekids(n))


def clean_leaves(it): return [x for x in leaves(it) if not decor(x)]


def hint(k):
    if RX_KV.search(k): return "kv"
    if RX_TL.search(k): return "tl"
    if RX_STAT.search(k): return "stat"
    return ""


def render_run(items, h, title=None):
    L = [clean_leaves(it) for it in items]
    L = [l for l in L if l]
    if not L:
        return ""
    n = [len(l) for l in L]
    T = lambda x: inline(x) or esc(txt(x))
    def head(tag_html): return (f"<h3>{esc(title)}</h3>" if title else "") + tag_html
    if h == "tl":
        lis = []
        for l in L:
            if len(l) == 1:
                lis.append(f'<li><span class="hecho">{T(l[0])}</span></li>')
            elif len(l) == 2:
                lis.append(f'<li><span class="fecha">{T(l[0])}</span><span class="hecho">{T(l[1])}</span></li>')
            else:
                lis.append(f'<li><span class="fecha">{T(l[0])}</span><span class="hecho"><strong>{T(l[1])}</strong> ' + " ".join(T(x) for x in l[2:]) + "</span></li>")
        return head('<ol class="cronologia">' + "".join(lis) + "</ol>")
    es_kv = h == "kv" or (all(k == 2 for k in n) and all(len(txt(l[0])) <= 34 for l in L) and not all(re.search(r"\d", txt(l[0])) and len(txt(l[0])) <= 14 for l in L))
    if all(k == 1 for k in n):
        ul = "<ul>" + "".join(f"<li>{T(l[0])}</li>" for l in L) + "</ul>"
        return f'<aside class="nota"><span class="nota__title">{esc(title)}</span>{ul}</aside>' if title else ul
    if h == "stat" or (all(k == 2 for k in n) and all(len(txt(l[0])) <= 14 and re.search(r"\d", txt(l[0])) for l in L)):
        ds = "".join(f'<div class="dato"><span class="dato__num">{T(l[0])}</span><span class="dato__label">' + " ".join(T(x) for x in l[1:]) + "</span></div>" for l in L)
        return head(f'<div class="datos">{ds}</div>')
    if es_kv and all(k >= 2 for k in n):
        dl = "".join(f"<dt>{T(l[0])}</dt><dd>" + " ".join(T(x) for x in l[1:]) + "</dd>" for l in L)
        tt = f'<p class="ficha__title">{esc(title)}</p>' if title else ""
        return f'<aside class="ficha">{tt}<dl>{dl}</dl></aside>'
    cards = []
    for l in L:
        if len(l) == 1:
            cards.append(f'<div class="tarjeta"><p>{T(l[0])}</p></div>')
        elif len(l) >= 3 and len(txt(l[0])) <= 16:
            cards.append(f'<div class="tarjeta"><p class="tarjeta__kicker">{T(l[0])}</p><p class="tarjeta__titulo">{T(l[1])}</p>' + "".join(f"<p>{T(x)}</p>" for x in l[2:]) + "</div>")
        else:
            cards.append(f'<div class="tarjeta"><p class="tarjeta__titulo">{T(l[0])}</p>' + "".join(f"<p>{T(x)}</p>" for x in l[1:]) + "</div>")
    return head('<div class="tarjetas">' + "".join(cards) + "</div>")


def is_titleish(t):
    return (t.name in ("h3", "h4", "h5") or (t.name in ("div", "span", "p") and RX_TITLE.search(c0(t)) and not has_block(t))) and len(txt(t)) <= 90


def run_container(c):
    kids = ekids(c)
    title = None
    if kids and is_titleish(kids[0]) and len(kids) > 1:
        title = txt(kids[0]); kids = kids[1:]
    if len(kids) == 1 and kids[0].name == "div" and not direct_text(kids[0]):
        inner = ekids(kids[0])
        if len(inner) >= 2 and all(x.name == "div" and c0(x) == c0(inner[0]) for x in inner):
            kids = inner
    if len(kids) >= 2 and all(x.name == "div" and c0(x) and c0(x) == c0(kids[0]) for x in kids) and not direct_text(c):
        if RX_NOITEM.search(c0(kids[0])):
            return None
        h = hint(c0(kids[0])) or hint(c0(c))
        return render_run(kids, h, title)
    return None


def nota(c):
    title, body = None, ""
    if direct_text(c):
        first = next((x for x in c.children if isinstance(x, Tag) or (isinstance(x, NavigableString) and x.strip())), None)
        if isinstance(first, Tag) and first.name in ("strong", "b"):
            title = txt(first); first.extract()
        body = f"<p>{inline(c)}</p>"
    else:
        kids = ekids(c)
        if kids and (is_titleish(kids[0]) or kids[0].name in ("strong", "b")):
            title = txt(kids[0]); kids[0].extract()
        out = []; walk(c, out); body = "".join(out)
    tt = f'<span class="nota__title">{esc(title)}</span>' if title else ""
    return f'<aside class="nota">{tt}{body}</aside>' if (body or tt) else ""


def quote(c):
    ls = leaves(c)
    ls = [x for x in ls if not decor(x)]
    cite = next((x for x in ls if x.name == "cite" or re.search(r"fuente|autor|source|firma", kl(x))), None)
    if cite is None and len(ls) >= 2 and ls[-1].name in ("span", "div") and len(txt(ls[-1])) < 160:
        cite = ls[-1]
    ps = "".join(f"<p>{inline(x)}</p>" for x in ls if x is not cite)
    ct = "<cite>" + re.sub(r"^[—–-]\s*", "", inline(cite)) + "</cite>" if cite is not None else ""
    return f"<blockquote>{ps}{ct}</blockquote>" if ps else ""


def table(t):
    rows = []
    for tr in t.find_all("tr"):
        cells = "".join(f"<{td.name}>{inline(td)}</{td.name}>" for td in tr.find_all(["th", "td"]))
        rows.append(f"<tr>{cells}</tr>")
    head_rows = [r for r in rows if "<th>" in r]; body_rows = [r for r in rows if "<th>" not in r]
    return '<div class="tabla-wrap"><table>' + (f"<thead>{''.join(head_rows)}</thead>" if head_rows else "") + f"<tbody>{''.join(body_rows)}</tbody></table></div>"


def block(c, raw):
    n, k, K = c.name, c0(c), kl(c)
    if n in ("script", "style", "svg", "button", "nav", "br"):
        return ""
    if n in ("h2", "h3", "h4", "h5"):
        t = inline(c); n = "h4" if n == "h5" else n
        return f"<{n}>{t}</{n}>" if t else ""
    if n == "p":
        t = inline(c)
        if not t: return ""
        return f'<p class="lead">{t}</p>' if re.search(r"lead|intro", K) else f"<p>{t}</p>"
    if n in ("ul", "ol"):
        return f"<{n}>" + "".join(f"<li>{inline(li)}</li>" for li in c.find_all("li", recursive=False)) + f"</{n}>"
    if n == "table": return table(c)
    if n == "blockquote": return quote(c)
    if n == "a":
        return "" if RX_DROP.search(K) or "next" in K else f"<p>{inline_wrap_a(c)}</p>"
    am = c.find("a", href=re.compile(r"link\.amazon|amazon\.es|amzn\.to")) if n != "a" else None
    if am is not None and len(txt(c)) < 400:
        m = re.search(r'<a\b[^>]*href="' + re.escape(am["href"]) + r'"[^>]*>.*?</a>', raw, re.S)
        ps = [x for x in c.find_all("p")]
        parts = ""
        for i, p in enumerate(ps):
            parts += f'<p class="{["libro__kicker", "libro__titulo", "libro__sub"][min(i, 2)]}">{inline(p)}</p>'
        return f'<aside class="libro" aria-label="Libro recomendado">{parts}{m.group(0)}{AVISO}</aside>'
    if c.find("a", href=re.compile("buymeacoffee")) is not None and len(txt(c)) < 200:
        return CAFE
    if RX_DROP.search(K): return ""
    if RX_AD.search(K):
        coms = [x for x in c.find_all(string=lambda s: isinstance(s, Comment))]
        return '<div class="ad-slot">' + "".join(f"<!--{x}-->" for x in coms) + "</div>" if coms else ""
    if RX_SEP.search(K):
        t = inline(c); return f'<p class="separador">{t}</p>' if t else "<hr>"
    if RX_QUOTE.search(K): return quote(c)
    if "tabla" in K and c.find("table"): return table(c.find("table"))
    rc = run_container(c)
    if rc is not None: return rc
    if RX_CALL.search(K): return nota(c)
    if not has_block(c):
        t = inline(c)
        return f"<p>{t}</p>" if t and not decor(c) else ""
    out = []; walk(c, out, raw); return "".join(out)


def inline_wrap_a(a):
    return f'<a href="{html.escape(a["href"])}">{inline(a)}</a>'


RAW = ""
def walk(parent, out, raw=None):
    raw = raw or RAW
    kids = [c for c in parent.children if isinstance(c, (Tag, Comment)) or (isinstance(c, NavigableString) and c.strip())]
    i = 0
    while i < len(kids):
        c = kids[i]
        if isinstance(c, Comment):
            if "adsbygoogle" in c: out.append(f'<div class="ad-slot"><!--{c}--></div>')
            i += 1; continue
        if isinstance(c, NavigableString):
            out.append(f"<p>{esc(re.sub(r'\\s+', ' ', c).strip())}</p>"); i += 1; continue
        if c.name == "div" and c0(c) and not RX_NOITEM.search(c0(c)) and len(txt(c)) < 900:
            run = [c]; j = i + 1
            while j < len(kids) and isinstance(kids[j], Tag) and kids[j].name == "div" and c0(kids[j]) == c0(c):
                run.append(kids[j]); j += 1
            h = hint(c0(c))
            if len(run) >= 2 or (h in ("tl", "kv", "stat") and run_container(c) is None and not has_block_deep(c)):
                out.append(render_run(run, h)); i = j; continue
        out.append(block(c, raw)); i += 1


def has_block_deep(c): return len(clean_leaves(c)) > 4


def hero_data(s, raw):
    hs = s.select_one("section[class*=hero]")
    h1 = hs.find("h1")
    sub_span = h1.find(class_="sub"); nombres = h1.find(class_="nombres")
    sub_h1 = inline(sub_span) if sub_span else ""; kick_h1 = txt(nombres) if nombres else ""
    for x in (sub_span, nombres):
        if x: x.extract()
    titulo = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"<[^>]+>", "", inline(h1))).strip()
    titulo = html.unescape(titulo)
    dek = hs.find(class_=re.compile(r"hero-sub|hero-extract|hero-subtitular|article-hero-sub"))
    entradilla = inline(dek) if dek else sub_h1
    kick = ""
    for sel in ("hero-kicker", "hero-eyebrow", "hero-stamp", "hero-chapter", "hero-tag", "hero-badge", "clasificado-top", "fecha-tag", "hero-date", "periodico-fecha"):
        el = hs.find(class_=sel)
        if el and txt(el):
            kick = re.sub(r"^[^\wÁÉÍÓÚ¿¡]+", "", txt(el)); break
    if kick_h1: kick = kick_h1
    prof = hs.find(class_="profundidad-numero")
    if prof: kick = txt(prof) + " " + txt(hs.find(class_="profundidad-label"))
    tags = []
    for el in hs.find_all(class_=re.compile(r"^(pill|htag|hm|ht|meta-chip|categoria-tag|article-cat-label)$")):
        for t in re.split(r"\s*·\s*", txt(el)):
            if t and not re.search(r"\bmin\b|lectura", t) and t not in tags and t.lower() not in ("true crime", "españa", "ciencia", "mente"): tags.append(t)
    extra = []
    rows = hs.find_all(class_=re.compile(r"^(hr-row|ficha-row)$"))
    if rows:
        tt = hs.find(class_=re.compile(r"^(hr-title|ficha-titulo)$"))
        extra.append(render_run(rows, "kv", txt(tt) if tt else "Ficha del caso"))
    pills = hs.find_all(class_="data-pill")
    if pills:
        ds = ""
        for p in pills:
            st = p.find("strong"); num = txt(st) if st else ""
            if st: st.extract()
            ds += f'<div class="dato"><span class="dato__num">{esc(num)}</span><span class="dato__label">{esc(txt(p).lstrip("· "))}</span></div>'
        extra.append(f'<div class="datos">{ds}</div>')
    return titulo, entradilla, kick, tags, extra


def migrar(f):
    global RAW
    slug = os.path.basename(f)[9:-5]
    import subprocess
    raw = subprocess.run(["git", "show", "aaf8160:" + os.path.basename(f)], capture_output=True, text=True, check=True).stdout; RAW = raw
    s = BeautifulSoup(raw, "lxml")
    meta = lambda sel, attr="content": (s.select_one(sel) or {}).get(attr, "")
    titulo, entradilla, kick, tags, extra = hero_data(s, raw)
    pre = []
    al = s.select_one("div.alerta-actualidad")
    if al: pre.append(nota(al))
    pre += extra
    fs = s.select_one("div.ficha-stats")
    if fs:
        items = [x for x in ekids(fs) if x.name == "div"]
        pre.append(render_run(items, "stat"))
    cont = s.select_one("article, main.contenido")
    out = []; walk(cont, out, raw)
    apoyo = [x for x in out if x.startswith('<aside class="libro"') or x == CAFE]
    out = [x for x in out if x not in apoyo]
    body = "\n".join(x for x in pre + out + apoyo if x)
    body = re.sub(r"(</(?:p|h2|h3|h4|ul|ol|aside|blockquote|div)>)(?=<)", r"\1\n", body)
    rel = []
    mas = s.select_one("section[class*=mas]")
    for a in (mas.find_all("a", href=True) if mas else []) + cont.find_all("a", href=re.compile(r"^/?articulo-")):
        m = re.match(r"/?articulo-([a-z0-9-]+)\.html", a["href"])
        if m and m.group(1) != slug and m.group(1) not in rel: rel.append(m.group(1))
    t_corto, cat, mm = ANT[slug]
    lugar, _, anio = mm.partition(" · ")
    ld = next((json.loads(x.string) for x in s.find_all("script", type="application/ld+json") if '"Article"' in x.string), {})
    fm = collections.OrderedDict()
    fm["titulo"] = titulo
    t_orig = s.title.string.strip()
    fm["titulo_seo"] = re.sub(r"\s*[|—-]\s*VIRALIX\s*$", "", t_orig)
    if not t_orig.endswith("| VIRALIX"): fm["titulo_completo"] = t_orig
    fm["titulo_corto"] = t_corto
    fm["descripcion"] = meta('meta[name="description"]')
    if entradilla: fm["entradilla"] = entradilla
    if kick: fm["antetitulo"] = kick
    if tags: fm["etiquetas"] = " | ".join(tags[:5])
    fm["categoria"] = cat
    fm["anio"] = anio or lugar; fm["lugar"] = lugar if anio else ""
    fm["publicado"] = (ld.get("datePublished") or meta('meta[property="article:published_time"]'))[:10]
    fm["actualizado"] = (ld.get("dateModified") or meta('meta[property="article:modified_time"]'))[:10]
    fm["publicado_iso"] = ld.get("datePublished") or meta('meta[property="article:published_time"]')
    fm["actualizado_iso"] = ld.get("dateModified") or meta('meta[property="article:modified_time"]')
    fm["palabras_clave"] = meta('meta[name="keywords"]')
    fm["alt_portada"] = meta('meta[property="og:image:alt"]') or t_corto
    fm["relacionados"] = ", ".join(rel[:4])
    fm["formato"] = "html"; fm["legado"] = "si"
    lines = ["---"] + [f"{k}: {re.sub(chr(10), ' ', str(v)).strip()}" for k, v in fm.items() if str(v).strip()] + ["---", body, ""]
    open(f"{ROOT}/contenido/articulos/{slug}.md", "w", encoding="utf-8").write("\n".join(lines))
    # comprobación de texto
    W = lambda t: collections.Counter(re.findall(r"[0-9A-Za-zÁÉÍÓÚÜáéíóúüñÑ]+", html.unescape(re.sub(r"<[^>]+>", " ", t)).lower()))
    old = W(raw[raw.index("<section"):]) if False else None
    src = BeautifulSoup(raw, "lxml")
    olds = " ".join(txt(x) for x in [src.select_one("article, main.contenido")] if x)
    news = body
    lost = W(olds) - W(news); extra_w = W(news) - W(olds)
    return slug, sum(W(olds).values()), sum(lost.values()), dict(lost.most_common(14)), len(rel), bool(entradilla), kick[:30], tags


if __name__ == "__main__":
    os.chdir(ROOT)
    files = [f"articulo-{x}.html" for x in sorted(ANT)]
    if len(sys.argv) > 1: files = [f"articulo-{x}.html" for x in sys.argv[1:]]
    for f in files:
        r = migrar(f)
        print(r[0], "| palabras", r[1], "| perdidas", r[2], r[3] if r[2] else "", "| rel", r[4], "| dek", r[5], "| kick:", r[6], "| tags:", r[7])
