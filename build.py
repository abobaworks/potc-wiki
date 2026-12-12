#!/usr/bin/env python3
"""
PoTC Wiki static site builder.

Reads Markdown articles from pages/ (hand-written) and _generated/pages/ (made from
the game data by generate.py), renders them with templates/base.html,
and writes a static site to _site/ (ready for GitHub Pages).

Usage:
    python build.py            # generate pages from data/content.json, build into _site/
    python build.py --fetch    # download the latest game data first
    python build.py --serve    # build, then serve on http://localhost:8000
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import markdown
import yaml

ROOT = Path(__file__).resolve().parent
PAGES_DIR = ROOT / "pages"
GEN_DIR = ROOT / "_generated"
STATIC_DIR = ROOT / "static"
TEMPLATE = ROOT / "templates" / "base.html"
DATA_DIR = ROOT / "data"
OUT = ROOT / "_site"

CONFIG = yaml.safe_load((ROOT / "wiki.yml").read_text(encoding="utf-8")) or {}
SITE_NAME = CONFIG.get("name", "POTC Wiki")
# In GitHub Actions these are filled in automatically if wiki.yml leaves them blank.
REPO = CONFIG.get("repo") or os.environ.get("GITHUB_REPOSITORY", "")
BRANCH = CONFIG.get("branch") or os.environ.get("GITHUB_REF_NAME", "main")

NAVBOXES = yaml.safe_load((DATA_DIR / "navboxes.yml").read_text(encoding="utf-8")) or {}
CATEGORY_INFO = yaml.safe_load((DATA_DIR / "categories.yml").read_text(encoding="utf-8")) or {}

DOUBLE_HEADER_RARITIES = {"unique", "rare"}
WARNINGS = []


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #
def key(title):
    """Lookup key for a page title (case-insensitive, spaces == underscores)."""
    return re.sub(r"\s+", " ", title.replace("_", " ")).strip().lower()


def slugify(title):
    s = re.sub(r"\s+", "_", title.strip())
    return re.sub(r'[?#%"<>\\/]+', "", s) or "_"


class Page:
    def __init__(self, path):
        self.path = path
        text = path.read_text(encoding="utf-8")
        self.meta, self.body = split_front_matter(text)
        self.title = self.meta.get("title") or path.stem.replace("_", " ")
        self.is_main = path.stem == "Main_Page"
        self.slug = slugify(self.title)
        self.url = "" if self.is_main else f"wiki/{self.slug}/"
        self.categories = self.meta.get("categories") or []
        self.aliases = self.meta.get("aliases") or []
        self.itembox = self.meta.get("itembox")
        self.rarity = (self.itembox or {}).get("rarity", "normal") if self.itembox else None
        self.generated = False
        self.html = ""
        self.text = ""
        self.links_to = set()


def split_front_matter(text):
    if text.startswith("---"):
        parts = text.split("\n---", 1)
        if len(parts) == 2:
            meta = yaml.safe_load(parts[0][3:]) or {}
            body = parts[1].lstrip("-").lstrip("\n")
            return meta, body
    return {}, text


def load_pages():
    pages, lookup = [], {}
    own = [Page(f) for f in sorted(PAGES_DIR.glob("*.md"))]
    own_titles = {key(p.title) for p in own}
    generated = [Page(f) for f in sorted((GEN_DIR / "pages").glob("*.md"))] if (GEN_DIR / "pages").exists() else []
    for p in generated:
        p.generated = True
    # A hand-written page replaces the generated page with the same title.
    for p in own + [g for g in generated if key(g.title) not in own_titles]:
        pages.append(p)
        for name in [p.title, p.slug] + list(p.aliases):
            k = key(name)
            if k in lookup and lookup[k] is not p:
                WARNINGS.append(f"Duplicate title/alias '{name}' ({f.name})")
            lookup[k] = p
    return pages, lookup


# --------------------------------------------------------------------------- #
# Rendering context
# --------------------------------------------------------------------------- #
class Ctx:
    """Per-page rendering context: knows the relative path back to the site root."""

    def __init__(self, site, root, page=None):
        self.site = site
        self.root = root
        self.page = page

    def href(self, page, anchor=""):
        return self.root + page.url + (("#" + anchor) if anchor else "")


class Site:
    def __init__(self):
        self.pages, self.lookup = load_pages()
        self.categories = {}
        for p in self.pages:
            for c in p.categories:
                self.categories.setdefault(c, []).append(p)
        for c in self.categories:
            self.categories[c].sort(key=lambda p: p.title.lower())

    def get(self, title):
        return self.lookup.get(key(title))

    def articles(self):
        return [p for p in self.pages if not p.is_main]


# --------------------------------------------------------------------------- #
# Wiki markup: [[links]] and {{templates}}
# --------------------------------------------------------------------------- #
WIKILINK_RE = re.compile(r"\[\[([^\[\]|]+)(?:\|([^\[\]]+))?\]\]")
TEMPLATE_RE = re.compile(r"\{\{([^{}]+)\}\}")


def esc(s):
    return html.escape(str(s), quote=True)


def github_url(kind, page=None, title=None):
    if not REPO:
        return ""
    if kind in ("edit", "history") and page is not None and page.generated:
        # Generated pages come from game data; editing means adding a hand-written page.
        if kind == "history":
            return f"https://github.com/{REPO}/commits/{BRANCH}/data/content.json"
        return f"https://github.com/{REPO}/new/{BRANCH}/pages?filename={page.slug}.md"
    base = f"https://github.com/{REPO}"
    if kind == "edit":
        return f"{base}/edit/{BRANCH}/pages/{page.path.name}"
    if kind == "history":
        return f"{base}/commits/{BRANCH}/pages/{page.path.name}"
    if kind == "new":
        return f"{base}/new/{BRANCH}/pages?filename={slugify(title)}.md"
    if kind == "talk":
        q = f'"{page.title}" in:title'
        return f"{base}/issues?q={q.replace(' ', '+')}"
    if kind == "changes":
        return f"{base}/commits/{BRANCH}"
    return base


def link_html(ctx, target, label=None):
    target = target.strip().rstrip("\\")  # allow [[A\|B]] inside Markdown tables
    page_part, _, anchor = target.partition("#")
    label = label if label is not None else (page_part or anchor)
    if page_part.lower().startswith("category:"):
        cat = page_part.split(":", 1)[1].strip()
        return f'<a href="{ctx.root}category/{esc(slugify(cat))}/">{label}</a>'
    if not page_part:  # same-page anchor
        return f'<a href="#{esc(anchor)}">{label}</a>'
    page = ctx.site.get(page_part)
    if page is None:
        if ctx.page:
            WARNINGS.append(f"Red link [[{page_part}]] in {ctx.page.path.name}")
        new = github_url("new", title=page_part) or "#"
        return (f'<a class="new" href="{esc(new)}" '
                f'title="{esc(page_part)} (page does not exist)">{label}</a>')
    if ctx.page:
        ctx.page.links_to.add(page.title)
    cls, extra = "", ""
    if page.itembox:
        cls = f' class="item-link c-{esc(page.rarity)}"'
        extra = f' data-item="{esc(page.url)}"'
    return f'<a href="{esc(ctx.href(page, anchor))}"{cls}{extra} title="{esc(page.title)}">{label}</a>'


def wikilinks(text, ctx):
    return WIKILINK_RE.sub(lambda m: link_html(ctx, m.group(1), m.group(2)), text)


def split_args(s):
    """Split template args on | while ignoring pipes inside [[...]]."""
    args, depth, cur = [], 0, ""
    i = 0
    while i < len(s):
        if s.startswith("[[", i):
            depth += 1; cur += "[["; i += 2; continue
        if s.startswith("]]", i):
            depth -= 1; cur += "]]"; i += 2; continue
        if s[i] == "|" and depth == 0:
            args.append(cur); cur = ""
        else:
            cur += s[i]
        i += 1
    args.append(cur)
    return [a.strip() for a in args]


INLINE_MD = markdown.Markdown(extensions=["extra"])


def inline(text, ctx):
    """Render a short snippet (wiki links + inline Markdown) without a <p> wrapper."""
    text = expand_templates(str(text), ctx)
    text = wikilinks(text, ctx)
    text = re.sub(r"^(\s*)([-*+#>]|\d+\.)(\s)", r"\1\\\2\3", text)  # not a list/heading
    out = INLINE_MD.reset().convert(text)
    if out.startswith("<p>") and out.endswith("</p>") and out.count("<p>") == 1:
        out = out[3:-4]
    return out


def expand_templates(text, ctx):
    def repl(m):
        args = split_args(m.group(1))
        name = args[0].lower()
        a = args[1:]
        fn = TEMPLATES.get(name)
        if not fn:
            WARNINGS.append(f"Unknown template {{{{{args[0]}}}}}" +
                            (f" in {ctx.page.path.name}" if ctx.page else ""))
            return m.group(0)
        return fn(ctx, *a)
    return TEMPLATE_RE.sub(repl, text)


CODE_RE = re.compile(r"(```.*?```|`[^`\n]+`)", re.S)


def protect_code(text):
    """Swap code blocks/spans for placeholders so wiki markup inside them is left alone."""
    stash = []

    def store(m):
        stash.append(m.group(0))
        return f"@@CODE{len(stash) - 1}@@"
    return CODE_RE.sub(store, text), stash


def restore_code(text, stash):
    return re.sub(r"@@CODE(\d+)@@", lambda m: stash[int(m.group(1))], text)


# ---- template implementations ---------------------------------------------
def t_main(ctx, *pages):
    links = ", ".join(f"[[{p}]]" for p in pages)
    word = "articles" if len(pages) > 1 else "article"
    return f'<div class="hatnote">Main {word}: {wikilinks(links, ctx)}</div>'


def t_seealso(ctx, *pages):
    links = ", ".join(f"[[{p}]]" for p in pages)
    return f'<div class="hatnote">See also: {wikilinks(links, ctx)}</div>'


def t_quote(ctx, text, source=""):
    src = f'<div class="quote-source">— {inline(source, ctx)}</div>' if source else ""
    return f'<div class="wiki-quote"><div class="quote-text">{inline(text, ctx)}</div>{src}</div>'


def t_color(ctx, cls, text=""):
    return f'<span class="c-{esc(cls)}">{inline(text, ctx)}</span>'


def t_pagecount(ctx):
    return str(len(ctx.site.articles()))


def t_itembox(ctx, title):
    page = ctx.site.get(title)
    if not page or not page.itembox:
        WARNINGS.append(f"{{{{itembox|{title}}}}}: no such item")
        return ""
    return render_itembox(page.itembox, ctx, page)


def t_pagelist(ctx, category):
    pages = ctx.site.categories.get(category, [])
    items = "".join(f"<li>{link_html(ctx, p.title)}</li>" for p in pages)
    return f'<div class="pagelist"><ul>{items}</ul></div>'


def t_itemtable(ctx, category):
    rows = []
    for p in ctx.site.categories.get(category, []):
        ib = p.itembox
        if not ib:
            continue
        mods = "<br>".join(f'<span class="c-mod">{inline(m, ctx)}</span>'
                           for m in (ib.get("implicits") or []) + (ib.get("mods") or []))
        if ib.get("cursed"):
            mods += ('<br>' if mods else '') + '<span class="c-cursed">Cursed</span>'
        rows.append(
            f'<tr><td>{link_html(ctx, p.title, esc(ib.get("name", p.title)))}</td>'
            f'<td>{inline(ib.get("base", ""), ctx)}</td>'
            f'<td class="c-{esc(p.rarity)}">{esc(p.rarity.title())}</td>'
            f'<td class="mods-cell">{mods}</td></tr>')
    return ('<table class="wikitable sortable item-table"><thead><tr><th>Name</th><th>Base type</th>'
            '<th>Rarity</th><th>Stats</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")


def t_cattable(ctx, category, *fields):
    """{{cattable|Ships|Type|Captain}} — a sortable table of infobox fields."""
    head = "".join(f"<th>{esc(f)}</th>" for f in fields)
    rows = []
    for p in ctx.site.categories.get(category, []):
        flat = flatten_infobox(p.meta.get("infobox") or {})
        cells = "".join(f"<td>{inline(flat.get(f, '—'), ctx)}</td>" for f in fields)
        rows.append(f"<tr><td>{link_html(ctx, p.title)}</td>{cells}</tr>")
    return (f'<table class="wikitable sortable"><thead><tr><th>Name</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def t_game(ctx, field):
    """{{game|version}}, {{game|items}} … from the generated game summary."""
    path = GEN_DIR / "static" / "game.json"
    if not path.exists():
        return "?"
    data = json.loads(path.read_text(encoding="utf-8"))
    if field == "version":
        return esc(str(data.get("version", "?")).split("+")[0])
    return esc(data.get("counts", {}).get(field, "?"))


TEMPLATES = {
    "game": t_game,
    "main": t_main,
    "see also": t_seealso,
    "quote": t_quote,
    "c": t_color,
    "pagecount": t_pagecount,
    "itembox": t_itembox,
    "pagelist": t_pagelist,
    "itemtable": t_itemtable,
    "cattable": t_cattable,
}


# --------------------------------------------------------------------------- #
# Infobox / item box / navbox
# --------------------------------------------------------------------------- #
SPECIAL_INFOBOX_KEYS = {"title", "image", "caption", "type"}


def flatten_infobox(ib):
    flat = {}
    for k, v in ib.items():
        if isinstance(v, dict):
            flat.update(v)
        elif k not in SPECIAL_INFOBOX_KEYS:
            flat[k] = v
    return flat


def fmt_value(v, ctx):
    if isinstance(v, list):
        return "<br>".join(inline(x, ctx) for x in v)
    return inline(v, ctx)


def render_infobox(ib, ctx, page):
    kind = esc(ib.get("type", "default"))
    rows = [f'<tr><th colspan="2" class="infobox-title">{esc(ib.get("title", page.title))}</th></tr>']
    if ib.get("image"):
        rows.append(f'<tr><td colspan="2" class="infobox-image"><img src="{ctx.root}static/images/'
                    f'{esc(ib["image"])}" alt="{esc(page.title)}"></td></tr>')
    if ib.get("caption"):
        rows.append(f'<tr><td colspan="2" class="infobox-caption">{inline(ib["caption"], ctx)}</td></tr>')
    for k, v in ib.items():
        if k in SPECIAL_INFOBOX_KEYS:
            continue
        if isinstance(v, dict):
            rows.append(f'<tr><th colspan="2" class="infobox-section">{esc(k)}</th></tr>')
            for k2, v2 in v.items():
                rows.append(f'<tr><th>{esc(k2)}</th><td>{fmt_value(v2, ctx)}</td></tr>')
        else:
            rows.append(f'<tr><th>{esc(k)}</th><td>{fmt_value(v, ctx)}</td></tr>')
    return f'<table class="infobox infobox-{kind}">{"".join(rows)}</table>'


def render_itembox(ib, ctx, page):
    rarity = ib.get("rarity", "normal")
    name = ib.get("name", page.title)
    base = ib.get("base")
    double = rarity in DOUBLE_HEADER_RARITIES and base
    header = f'<span class="ib-name">{esc(name)}</span>'
    if double:
        header += f'<span class="ib-base">{inline(base, ctx)}</span>'

    groups = []
    props = []
    for prop in ib.get("properties") or []:
        prop = str(prop)
        if ":" in prop:
            label, value = prop.split(":", 1)
            props.append(f'<span class="ib-label">{inline(label, ctx)}:</span> '
                         f'<span class="ib-value">{inline(value.strip(), ctx)}</span>')
        else:
            props.append(f'<span class="ib-label">{inline(prop, ctx)}</span>')
    if props:
        groups.append("<br>".join(props))
    if ib.get("requirements"):
        groups.append(f'<span class="ib-label">Requires</span> '
                      f'<span class="ib-value">{inline(ib["requirements"], ctx)}</span>')
    if ib.get("implicits"):
        groups.append("<br>".join(f'<span class="c-mod">{inline(m, ctx)}</span>' for m in ib["implicits"]))
    if ib.get("description"):
        groups.append("<br>".join(f'<span class="c-desc">{inline(m, ctx)}</span>' for m in ib["description"]))
    mods = [f'<span class="c-mod">{inline(m, ctx)}</span>' for m in ib.get("mods") or []]
    if ib.get("cursed"):
        mods.append('<span class="c-cursed">Cursed</span>')
    if ib.get("corrupted"):
        mods.append('<span class="c-cursed">Corrupted</span>')
    if mods:
        groups.append("<br>".join(mods))
    if ib.get("flavour"):
        lines = str(ib["flavour"]).strip().split("\n")
        groups.append('<span class="c-flavour">' + "<br>".join(inline(l, ctx) for l in lines) + "</span>")
    if ib.get("help"):
        groups.append(f'<span class="c-help">{inline(ib["help"], ctx)}</span>')

    sep = '<div class="ib-sep"></div>'
    body = sep.join(f'<div class="ib-group">{g}</div>' for g in groups)
    img = ""
    if ib.get("image"):
        img = f'<div class="ib-image"><img src="{ctx.root}static/images/{esc(ib["image"])}" alt=""></div>'
    return (f'<div class="itembox itembox-{esc(rarity)}">'
            f'<div class="ib-header{" double" if double else ""}">{header}</div>'
            f'<div class="ib-body">{body}</div>{img}</div>')


def render_navbox(name, ctx):
    nb = NAVBOXES.get(name)
    if not nb:
        WARNINGS.append(f"Unknown navbox '{name}'")
        return ""
    rows = []
    for g in nb.get("groups", []):
        titles = list(g.get("pages") or [])
        if g.get("category"):
            titles += [p.title for p in ctx.site.categories.get(g["category"], [])]
        links = []
        for t in titles:
            if ctx.page and key(t) == key(ctx.page.title):
                links.append(f'<strong class="selflink">{esc(t)}</strong>')
            else:
                links.append(link_html(ctx, t))
        rows.append(f'<tr><th class="navbox-group">{esc(g.get("label", ""))}</th>'
                    f'<td class="navbox-list">{" <span class=dot>•</span> ".join(links)}</td></tr>')
    title = inline(nb.get("title", name), ctx)
    return (f'<table class="navbox"><tr><th colspan="2" class="navbox-title">'
            f'<span class="navbox-toggle">[hide]</span>{title}</th></tr>{"".join(rows)}</table>')


# --------------------------------------------------------------------------- #
# Article rendering
# --------------------------------------------------------------------------- #
def make_md():
    return markdown.Markdown(extensions=["extra", "toc", "sane_lists"],
                             extension_configs={"toc": {"permalink": False}})


def build_toc(tokens):
    flat = []

    def walk(toks):
        for t in toks:
            if t["level"] >= 2:
                flat.append(t)
            walk(t["children"])
    walk(tokens)
    if len(flat) < 3:
        return ""

    def render(toks, prefix):
        items = []
        n = 0
        for t in toks:
            if t["level"] < 2:
                items.append(render(t["children"], prefix))
                continue
            n += 1
            num = f"{prefix}{n}"
            sub = render(t["children"], num + ".") if t["children"] else ""
            items.append(f'<li><a href="#{t["id"]}"><span class="tocnumber">{num}</span> '
                         f'<span class="toctext">{t["name"]}</span></a>{sub}</li>')
        inner = "".join(items)
        return f"<ul>{inner}</ul>" if inner else ""
    return ('<div id="toc" class="toc"><div class="toctitle"><h2>Contents</h2>'
            '<span class="toctoggle">[hide]</span></div>' + render(tokens, "") + "</div>")


def strip_tags(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s))


def render_page(page, site):
    root = "" if page.is_main else "../../"
    ctx = Ctx(site, root, page)
    body, stash = protect_code(page.body)
    body = wikilinks(expand_templates(body, ctx), ctx)
    body = restore_code(body, stash)
    md = make_md()
    content = md.convert(body)
    content = content.replace("<table>", '<table class="wikitable">')
    page.text = re.sub(r"\s+", " ", strip_tags(content)).strip()

    toc = build_toc(md.toc_tokens) if not page.meta.get("notoc") and not page.is_main else ""
    if toc:
        idx = content.find("<h2")
        content = content[:idx] + toc + content[idx:] if idx >= 0 else content + toc

    side = ""
    if page.itembox:
        side += render_itembox(page.itembox, ctx, page)
    if page.meta.get("infobox"):
        side += render_infobox(page.meta["infobox"], ctx, page)
    if side:
        content = f'<div class="article-side">{side}</div>' + content

    navs = page.meta.get("navbox") or []
    if isinstance(navs, str):
        navs = [navs]
    content += "".join(render_navbox(n, ctx) for n in navs)

    page.html = content
    return ctx


# --------------------------------------------------------------------------- #
# Page shell
# --------------------------------------------------------------------------- #
TEMPLATE_HTML = TEMPLATE.read_text(encoding="utf-8")

# Optional GoatCounter hit counter (wiki.yml: goatcounter: <your code>).
GOATCOUNTER = re.sub(r"[^a-z0-9-]", "", str(CONFIG.get("goatcounter") or "").lower())
ANALYTICS_HTML = (
    f'<script data-goatcounter="https://{GOATCOUNTER}.goatcounter.com/count" async '
    f'src="https://gc.zgo.at/count.js"></script>' if GOATCOUNTER else "")


def last_edited(path):
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cI", "--", str(path)],
                             cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        if out:
            dt = datetime.fromisoformat(out)
            return f"This page was last edited on {dt.day} {dt:%B %Y}, at {dt:%H:%M}."
    except Exception:
        pass
    return ""


def shell(root, title, content, display_title=None, page=None, catlinks="", tabs=True, body_class=""):
    edit = history = talk = ""
    if page is not None and REPO:
        edit = f'<a href="{esc(github_url("edit", page))}">{"Write page" if page.generated else "Edit source"}</a>'
        history = f'<a href="{esc(github_url("history", page))}">View history</a>'
        talk = f'<a href="{esc(github_url("talk", page))}">Discussion</a>'
    left = f'<a class="selected">{"Main Page" if page and page.is_main else ("Page" if page else "Special page")}</a>{talk}'
    right = f'<a class="selected">Read</a>{edit}{history}' if tabs else ""
    changes = github_url("changes")
    vals = {
        "root": root,
        "site_name": esc(SITE_NAME),
        "tagline": esc(CONFIG.get("tagline", "")),
        "title": esc(title),
        "display_title": display_title if display_title is not None else esc(title),
        "content": content,
        "catlinks": catlinks,
        "tabs_left": left,
        "tabs_right": right,
        "recent_changes": (f'<li><a href="{esc(changes)}">Recent changes</a></li>' if changes else ""),
        "create_page": (f'<li><a href="{esc(github_url("new", title="New page"))}">Create a page</a></li>'
                        if REPO else ""),
        "last_edited": last_edited(page.path) if page else "",
        "body_class": body_class,
        "analytics": ANALYTICS_HTML,
    }
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: vals.get(m.group(1), m.group(0)), TEMPLATE_HTML)


def catlinks_html(page, root):
    if not page.categories:
        return ""
    items = "".join(f'<li><a href="{root}category/{esc(slugify(c))}/">{esc(c)}</a></li>'
                    for c in page.categories)
    return (f'<div id="catlinks"><a href="{root}special/Categories/">Categories</a>: '
            f'<ul>{items}</ul></div>')


def write(rel, text):
    dest = OUT / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")


def alpha_columns(pages, root, ctx):
    groups = {}
    for p in sorted(pages, key=lambda p: p.title.lower()):
        groups.setdefault(p.title[0].upper(), []).append(p)
    out = ['<div class="mw-category">']
    for letter, ps in groups.items():
        links = "".join(f"<li>{link_html(ctx, p.title)}</li>" for p in ps)
        out.append(f'<div class="mw-category-group"><h3>{esc(letter)}</h3><ul>{links}</ul></div>')
    out.append("</div>")
    return "".join(out)


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #
def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copytree(STATIC_DIR, OUT / "static")
    if (GEN_DIR / "static").exists():
        shutil.copytree(GEN_DIR / "static", OUT / "static", dirs_exist_ok=True)
    (OUT / ".nojekyll").write_text("")

    site = Site()

    # Articles
    for page in site.pages:
        render_page(page, site)
    for page in site.pages:
        root = "" if page.is_main else "../../"
        title = SITE_NAME if page.is_main else page.title
        display = esc(page.meta.get("display_title", page.title))
        out = shell(root, title, page.html, display, page, catlinks_html(page, root),
                    body_class="main-page" if page.is_main else page.meta.get("body_class", ""))
        write((page.url or "") + "index.html", out)

    # Redirects for aliases
    for page in site.articles():
        for alias in page.aliases:
            target = f"../../{page.url}"
            write(f"wiki/{slugify(alias)}/index.html",
                  f'<!DOCTYPE html><meta charset="utf-8"><title>Redirecting…</title>'
                  f'<meta http-equiv="refresh" content="0; url={esc(target)}">'
                  f'<link rel="canonical" href="{esc(target)}">'
                  f'<p>Redirecting to <a href="{esc(target)}">{esc(page.title)}</a>…</p>')

    # Category pages
    for cat, pages in site.categories.items():
        root = "../../"
        ctx = Ctx(site, root)
        desc = CATEGORY_INFO.get(cat, "")
        content = (f"<p>{inline(desc, ctx)}</p>" if desc else "")
        content += (f'<h2>Pages in category "{esc(cat)}"</h2>'
                    f"<p>The following {len(pages)} page{'s' if len(pages) != 1 else ''} "
                    f"are in this category.</p>" + alpha_columns(pages, root, ctx))
        write(f"category/{slugify(cat)}/index.html",
              shell(root, f"Category:{cat}", content, f'<span class="ns">Category:</span>{esc(cat)}'))

    # Special:Categories
    root = "../../"
    ctx = Ctx(site, root)
    items = "".join(f'<li><a href="{root}category/{esc(slugify(c))}/">{esc(c)}</a> '
                    f'({len(ps)} member{"s" if len(ps) != 1 else ""})</li>'
                    for c, ps in sorted(site.categories.items()))
    write("special/Categories/index.html",
          shell(root, "Categories", f"<ul>{items}</ul>", '<span class="ns">Special:</span>Categories'))

    # Special:AllPages
    write("special/AllPages/index.html",
          shell(root, "All pages", alpha_columns(site.articles(), root, ctx),
                '<span class="ns">Special:</span>AllPages'))

    # Special:Search and Special:Random (client-side)
    write("special/Search/index.html",
          shell(root, "Search", '<div id="search-page"><form id="search-page-form">'
                '<input type="search" name="q" id="search-page-input" autocomplete="off">'
                '<button type="submit">Search</button></form><div id="search-results"></div></div>',
                '<span class="ns">Special:</span>Search'))
    write("special/Random/index.html",
          shell(root, "Random page", '<p id="random-msg">Taking you to a random page…</p>',
                '<span class="ns">Special:</span>Random'))

    # 404
    repo_name = REPO.split("/")[-1]
    root404 = "/" if not REPO or repo_name.endswith(".github.io") else f"/{repo_name}/"
    write("404.html", shell(root404, "Page not found",
                            "<p>There is currently no text in this page. "
                            "Try <a href=\"special/Search/\">searching</a> for it.</p>"))

    # Search index + item tooltips
    index = []
    for p in site.articles():
        summary = p.meta.get("summary") or p.text[:220]
        index.append({"t": p.title, "u": p.url, "a": p.aliases, "c": p.categories,
                      "s": summary, "b": p.text[:1500]})
    write("static/search-index.json", json.dumps(index, ensure_ascii=False))

    items = {}
    for p in site.articles():
        if p.itembox:
            items[p.url] = render_itembox(p.itembox, Ctx(site, "../../", None), p)
    write("static/items.json", json.dumps(items, ensure_ascii=False))

    print(f"Built {len(site.pages)} pages, {len(site.categories)} categories into {OUT.relative_to(ROOT)}/")
    for w in WARNINGS:
        print("  warning:", w)


def serve(port=8000):
    import functools
    import http.server
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    print(f"Serving on http://localhost:{port}/  (Ctrl+C to stop)")
    http.server.ThreadingHTTPServer(("", port), handler).serve_forever()


if __name__ == "__main__":
    import generate
    generate.main(do_fetch="--fetch" in sys.argv)
    build()
    if "--serve" in sys.argv:
        serve()
