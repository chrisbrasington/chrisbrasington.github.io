#!/usr/bin/env python3
"""Edit portfolio.json and regenerate the project list in the homepage (_layouts/home.html).

The page is built from three levels:
  group  a section heading in the list        ("Professional Projects")
  tab    a selectable row with a preview pane  ("Denver Museum of Nature & Science")
  card   a sub-project box inside a tab        ("Learning Portal"), addressed as TAB/CARD

Run with no arguments for interactive menus.

Every change rewrites portfolio.json and then rebuilds the homepage (skip with --no-build).
Hidden items stay in the JSON but are left out of the page.
Every build also stamps content hashes onto projects.css and site.js (?v=...) so
caches pick up edits right away. After editing either file by hand, run
`python portfolio.py build` (or `python stamp_assets.py`) before committing.

Images: pass a file path (image add, or image= on a card) and it is converted to
responsive WebP by images.py, then stored by name. See: python images.py -h

Examples
  python portfolio.py list
  python portfolio.py info tab dmns
  python portfolio.py set tab dmns desc="New description" tech="C#, Blazor"
  python portfolio.py set site intro="Hello. I build things for [DMNS](https://www.dmns.org/)."
  python portfolio.py add card dmns/new-thing title="New Thing" image=./assets/shots/x.png
  python portfolio.py set card mitek/mitek-modular-r-d size=large   # card gets a full-width row
  python portfolio.py set card dmns/ecommerce fit=contain          # never crop the card's image
  python portfolio.py set tab dmns card_size=small                 # narrower cards, more per row
  python portfolio.py set tab blog-chrisincode-com embed=true      # preview pane shows the live site
  python portfolio.py set tab blog-chrisincode-com embed_link=above   # ...below a bar with the link pill
  python portfolio.py set tab blog-chrisincode-com embed_bg="#e8ebf0 #161821"   # bar colour: light, dark
  python portfolio.py set tab blog embed_load=eager                # load the embedded site in the background
  python portfolio.py image size blog 3 large        # screenshot 3 gets a full-width row
  python portfolio.py image fit blog 3 contain       # ...letterboxed rather than cropped if it must squeeze
  python portfolio.py move tab youtube-zero --into passion --first
  python portfolio.py hide group apps
  python portfolio.py split discord          # one tab of cards -> separate tabs (combine reverses it)
  python portfolio.py move-all apps --into passion            # or: --new tools --title "Tools"
  python portfolio.py image add youtube-zero ./assets/shots/ytz5.png --alt "Settings screen"
  python portfolio.py --no-build set tab dmns name="DMNS"      # JSON only; --no-build goes first
  python portfolio.py build
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

import images
import stamp_assets

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / 'portfolio.json'
PAGE_FILE = ROOT / '_layouts' / 'home.html'   # the homepage template; index.html and books/index.html use it
SEP = ' · '
EXT = 'target="_blank" rel="noopener noreferrer"'
VIDEO_EXT = ('.webm', '.mp4', '.mov')
READING_FILE = ROOT / '_data' / 'reading.json'   # written by books.py

# How wide each kind of image is drawn, so the browser picks the right srcset width.
# Breakpoints match projects.css (960px = two panes, 560px = narrow phones).
SIZES = {
    'card': '(min-width: 960px) 24vw, (min-width: 560px) 50vw, 100vw',
    'gallery': '(min-width: 960px) 32vw, (min-width: 680px) 50vw, 100vw',   # 2 columns is the common fit
    'gallery_solo': '(min-width: 960px) 60vw, 100vw',                       # one image fills the pane
    'card_large': '(min-width: 960px) 60vw, 100vw',                         # size=large: a row to itself
}

# Editable fields per kind. "list" fields take comma-separated values on the command line.
FIELDS = {
    'site': {'intro': str},   # page-level text outside the project list
    'group': {'title': str},
    'tab': {'name': str, 'color': str, 'tech': list, 'desc': str,
            'url': str, 'url_label': str, 'url_style': ('visit', 'source'),
            'card_size': ('normal', 'small'),
            'embed': ('false', 'true'),    # experimental: the preview is the tab's url in an iframe
            'embed_link': ('over', 'above'),    # embed: the link pill floats over the site, or sits in a bar above it
            # embed_link=above: the bar's colour, to match the embedded site. "LIGHT DARK" (two colours, picked by
            # the visitor's light/dark setting, as most sites do) or one colour for both; unset = the tab colour
            'embed_bg': str,
            # embed: lazy = the site loads when its tab is first opened; eager = loads and renders in the background
            # with the homepage (the pane stays laid out, invisible), so it shows at once
            'embed_load': ('lazy', 'eager')},
    'card': {'title': str, 'tech': list, 'desc': str, 'url': str, 'url_label': str,
             'image': str, 'alt': str, 'size': ('normal', 'large'),
             'fit': ('cover', 'contain')},
}
REQUIRED = {'group': 'title', 'tab': 'name', 'card': 'title'}
CHILDREN = {'group': 'tabs', 'tab': 'cards'}
# per-screenshot options (image size / image fit):
#   size=large   the shot gets a full-width row of its own, kept at full size while other rows shrink
#   fit=contain  when that row's shape differs from the shot, letterbox it instead of cropping (cover)
SHOT_OPTIONS = {'size': ('normal', 'large'), 'fit': ('cover', 'contain')}
PARENT_KIND = {'tab': 'group', 'card': 'tab'}


class PortfolioError(Exception):
    pass


# ---------------------------------------------------------------- store
class Store:
    """Loads, finds and saves items in portfolio.json."""

    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text(encoding='utf-8'))

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    @property
    def groups(self) -> list:
        return self.data['groups']

    def find(self, kind: str, ref: str) -> tuple[dict, list]:
        """Return (item, the list that holds it)."""
        if kind == 'site':
            return self.data.setdefault('site', {}), []
        if kind == 'group':
            return self._pick(self.groups, ref, 'group')
        if kind == 'tab':
            for g in self.groups:
                for t in g['tabs']:
                    if t['id'] == ref:
                        return t, g['tabs']
            raise PortfolioError(f'no tab "{ref}" (see: list)')
        if kind == 'card':
            tab_id, _, card_id = ref.partition('/')
            if not card_id:
                raise PortfolioError('cards are addressed as TAB/CARD, e.g. dmns/kiosks')
            tab, _ = self.find('tab', tab_id)
            return self._pick(tab['cards'], card_id, f'card in "{tab_id}"')
        raise PortfolioError(f'unknown kind "{kind}"')

    def parent_list(self, kind: str, parent_ref: str) -> list:
        parent, _ = self.find(PARENT_KIND[kind], parent_ref)
        return parent[CHILDREN[PARENT_KIND[kind]]]

    def ids(self, kind: str) -> set:
        if kind == 'group':
            return {g['id'] for g in self.groups}
        return {t['id'] for g in self.groups for t in g['tabs']}

    @staticmethod
    def _pick(items, ref, what):
        for item in items:
            if item['id'] == ref:
                return item, items
        raise PortfolioError(f'no {what} "{ref}" (see: list)')


# ---------------------------------------------------------------- render
def text(s: str) -> str:
    return html.escape(s, quote=False)


LINK_RE = re.compile(r'\[([^\]]+)\]\((https?://[^)\s]+)\)')


def rich(s: str) -> str:
    """Escaped text where [label](https://url) becomes a link. Nothing else is interpreted."""
    out, last = [], 0
    for m in LINK_RE.finditer(s):
        out.append(text(s[last:m.start()]))
        out.append(f'<a href="{attr(m.group(2))}"{ext(m.group(2))}>{text(m.group(1))}</a>')
        last = m.end()
    out.append(text(s[last:]))
    return ''.join(out)


def ext(url: str) -> str:
    """Off-site links open in a new tab; links within the site (/reading/, ./x) don't."""
    internal = url.startswith(('/', './', '../', '#')) and not url.startswith('//')
    return '' if internal else ' ' + EXT


def attr(s: str) -> str:
    return html.escape(s, quote=False).replace('"', '&quot;')


def embed_bg_style(value: str) -> str:
    """embed_bg "LIGHT DARK" (or one colour) -> the bar colours as CSS variables on the plate."""
    colours = value.split()
    if not colours:
        return ''
    light, dark = colours[0], colours[-1]
    return f' style="--embed-bg-light:{attr(light)};--embed-bg-dark:{attr(dark)}"'


def visible(items):
    return [i for i in items if i.get('visible', True)]


class Renderer:
    """Turns the JSON model into the markup projects.css and the page script expect."""

    def __init__(self, manifest):
        self.manifest = manifest
        self.eager = False   # the first tab is on screen at load, so its images skip lazy loading

    def render(self, data: dict) -> str:
        out = []
        first = True
        for g in visible(data['groups']):
            tabs = visible(g['tabs'])
            if tabs:
                out += self.group(g, tabs, first)
                first = False
        return '\n'.join(out)

    def img(self, src: str, alt: str, sizes: str) -> str:
        """A processed image (name in the manifest) gets srcset; anything else is a plain path."""
        loading = 'eager' if self.eager else 'lazy'
        if src in self.manifest:
            a = self.manifest.attrs(src)
            return (f'<img src="{a["src"]}" srcset="{a["srcset"]}" sizes="{sizes}" '
                    f'width="{a["width"]}" height="{a["height"]}" alt="{attr(alt)}" '
                    f'loading="{loading}" decoding="async">')
        return f'<img src="{attr(src)}" alt="{attr(alt)}" loading="{loading}" decoding="async">'

    def group(self, g, tabs, first_group):
        hid = f'group-{g["id"]}'
        lines = [f'<section class="project-group" aria-labelledby="{hid}">',
                 f'    <h3 id="{hid}">{text(g["title"])}</h3>',
                 '    <ul class="projects">']
        for i, t in enumerate(tabs):
            if i:
                lines.append('')
            self.eager = first_group and i == 0
            lines += ['        ' + l for l in self.tab(t)]
        lines += ['    </ul>', '</section>', '']
        return lines

    def tab(self, t):
        cards = visible(t.get('cards', []))
        # data-tab is the id used in shareable links (?tab=ID)
        # the first project starts selected in the HTML, so the first paint (before site.js runs) already shows it
        active = ' is-active' if self.eager else ''
        lines = [f'<li class="project{active}" data-tab="{attr(t["id"])}" style="--pc:{attr(t["color"])}">',
                 '    <button class="row" type="button">',
                 f'        <span class="name">{text(t["name"])}</span>']
        if t.get('tech'):
            lines.append(f'        <span class="tech">{text(SEP.join(t["tech"]))}</span>')
        if t.get('embed') == 'true' and t.get('url'):
            lines.append('        ' + LIVE)
        # embed=true (desktop only): the preview pane is the live site (the tab's url) with just its link pill.
        # The normal preview is rendered too; phones show that instead (projects.css), and the iframe stays hidden.
        embed = t.get('embed') == 'true' and bool(t.get('url'))
        embed_cls = ''
        if embed:
            embed_cls = ' plate--embed' + (' plate--embed-below' if t.get('embed_link') == 'above' else '') \
                + (' plate--preload' if t.get('embed_load') == 'eager' else '')
        lines += ['    </button>',
                  # card_size=small: narrower cards are allowed, so more fit in a row (site.js)
                  f'    <div class="plate{" plate--group" if cards else ""}'
                  f'{" plate--small-cards" if cards and t.get("card_size") == "small" else ""}{embed_cls}"'
                  f'{embed_bg_style(t.get("embed_bg", "")) if embed else ""}>']
        body = []
        if t.get('desc'):
            body.append(f'<p class="desc">{rich(t["desc"])}</p>')
        if t.get('url'):
            style = t.get('url_style', 'visit')
            label = t.get('url_label') or t['url']
            body.append(f'<p class="links"><a class="{style}" href="{attr(t["url"])}"{ext(t["url"])}>{text(label)}</a></p>')
        if cards:
            body += self.cards(cards, t.get('url'))
        elif t.get('shots'):
            body += self.gallery(t['shots'])
        if embed:
            # data-src: site.js sets src only on the desktop layout, so phones (which show the normal preview)
            # never download the site. loading="lazy": a hidden pane doesn't fetch it until it's opened.
            # embed_load=eager fetches it with the page, and keeps the pane laid out (transparent) while hidden,
            # so it's drawn and ready on open
            body.append(f'<iframe data-src="{attr(t["url"])}" title="{attr(t["name"])}" '
                        f'loading="{"eager" if t.get("embed_load") == "eager" else "lazy"}" '
                        f'referrerpolicy="strict-origin-when-cross-origin"></iframe>')
        lines += ['        ' + l for l in body]
        lines += ['    </div>', '</li>']
        return lines

    def gallery(self, shots):
        sizes = SIZES['gallery_solo' if len(shots) == 1 else 'gallery']
        lines = ['<div class="gallery">']
        for s in shots:
            large = s.get('size') == 'large' and len(shots) > 1
            cls = 'gallery__item' + (' gallery__item--large' if large else '') \
                + (' gallery__item--contain' if s.get('fit') == 'contain' else '')
            size = SIZES['gallery_solo'] if large else sizes
            lines.append('    ' + self.media_link(cls, s['src'], s.get('alt') or 'screenshot', size))
        lines.append('</div>')
        return lines

    def media_link(self, cls: str, src: str, label: str, sizes: str) -> str:
        """An image or video that opens in the lightbox (page script).
        Without JS the link opens the full-size file. Videos play inline, muted, only while
        on screen, so they aren't downloaded otherwise; the lightbox shows them with controls."""
        if src.lower().endswith(VIDEO_EXT):
            return (f'<a class="{cls}" href="{attr(src)}" data-zoom data-video '
                    f'aria-label="{attr("Enlarge video: " + label)}">'
                    f'<video muted loop playsinline preload="none" data-autoplay aria-hidden="true">'
                    f'<source src="{attr(src)}"></video></a>')
        return (f'<a class="{cls}" href="{attr(self.full_size(src))}" data-zoom '
                f'aria-label="{attr("Enlarge image: " + label)}">{self.img(src, label, sizes)}</a>')

    def full_size(self, src):
        if src in self.manifest:
            e = self.manifest.entries[src]
            return self.manifest.url(src, e['widths'][-1])
        return src

    def cards(self, cards, fallback_url):
        lines = ['<ul class="cards">']
        for c in cards:
            # size=large: the card always gets a row of its own (site.js), drawn full width
            large = c.get('size') == 'large'
            # fit=contain: the whole image shows, never cropped (white bars at the sides if needed)
            cls = 'card' + (' card--large' if large else '') + (' card--contain' if c.get('fit') == 'contain' else '')
            lines.append(f'    <li class="{cls}">')
            if c.get('image'):
                # Opens the lightbox (page script); without JS the link shows the full-size file
                sizes = SIZES['card_large' if large else 'card']
                lines.append('        ' + self.media_link('card__media', c['image'], c.get('alt') or c['title'], sizes))
            lines.append('        <div class="card__body">')
            lines.append(f'            <h4 class="card__title">{text(c["title"])}</h4>')
            if c.get('tech'):
                lines.append(f'            <p class="card__tech">{text(SEP.join(c["tech"]))}</p>')
            if c.get('desc'):
                lines.append(f'            <p class="card__desc">{rich(c["desc"])}</p>')
            if c.get('url'):
                label = c.get('url_label') or c['url']
                lines.append(f'            <a class="card__link" href="{attr(c["url"])}"{ext(c["url"])}>{text(label)}</a>')
            lines += ['        </div>', '    </li>']
        lines.append('</ul>')
        return lines


BOOK_ICON = ('<svg class="reading__book" viewBox="0 0 24 24" aria-hidden="true"><path d="M2.5 5.6C5 4.4 8.6 4.2 12 6.6c3.4-2.4 7-2.2 9.5-1v12.9c-2.5-1.2-6.1-1.4-9.5 1-3.4-2.4-7-2.2-9.5-1z"/>'
             '<path d="M12 6.6v12.9"/></svg>')
# a hand-drawn line from under the note: down (south), then curving right (east) into the book icon
ARROW = ('<svg class="reading__arrow" viewBox="0 0 40 30" aria-hidden="true">'
         '<path d="M4 1.5c-.8 9 .6 17.5 9.5 19.6 6 1.4 14.5 1 22-.3"/><path d="M30.5 15.6l5.6 5.1-5.9 4.8"/></svg>')


# embed tabs: a hand-drawn note in the row, swapped in for the tech tags once the site has loaded (site.js adds
# .is-live), with an arrow that draws itself toward the embedded site
LIVE = ('<span class="live" aria-hidden="true"><span class="live__text">live site, play around!</span>'
        '<svg class="live__arrow" viewBox="0 0 40 24" aria-hidden="true">'
        '<path d="M2 15c7-6 17-8 33-3"/><path d="M29 6.5l6.5 5.6-7 4.6"/></svg></span>')


# Expand / Collapse for the wide reading mode (site.js): a slim handle on the seam between sidebar and pane.
# The double chevron points left (pull the wall over the sidebar); site.js flips it once expanded.
# expanded wall only: a plain way back to the normal view (a link can open straight into the expanded wall)
BACK = ('<button class="wall-back" type="button" aria-label="Back to the portfolio">'
        '<span class="wall-back__note" aria-hidden="true">back to portfolio</span>'
        '<svg class="wall-back__arrow" viewBox="0 0 40 30" aria-hidden="true">'   # hand-drawn, curling back left (the pin's arrow, mirrored)
        '<path d="M35 2c.9 9-.5 17-9.3 19.2-6 1.5-13.4 1.1-20.6-.2"/><path d="M10 15.4l-5.8 5.4 6 4.7"/></svg></button>')
EXPAND = ('<button class="wall-expand" type="button" aria-pressed="false" aria-label="Expand the reading wall" title="Expand">'
          '<svg viewBox="0 0 16 24" aria-hidden="true"><path d="M9.5 6 4 12l5.5 6"/><path d="M14 6l-5.5 6 5.5 6"/></svg></button>')
# fades into the header bar while the wall is expanded
SECRET = '<p class="reading__secret" aria-hidden="true">I really like to read…</p>'
# desktop: a slider for the cover size (site.js reads it, remembers it, and refits the wall)
ZOOM = ('<label class="wall-zoom" title="Cover size">'
        '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5" y="4" width="6" height="8" rx="1"/></svg>'
        '<input type="range" min="100" max="280" step="10" value="150" aria-label="Cover size">'
        '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="1" width="11" height="14" rx="1.5"/></svg></label>')
# a switch that regroups the wall by genre (books.py's "genre"), the genre read most recently first (site.js)
GENRE = ('<label class="wall-genre" title="Group by genre"><input type="checkbox" role="switch">'
         '<span class="wall-genre__track" aria-hidden="true"></span>Group by genre</label>')


# Background of the reading wall (and the pin while it's selected). Midnight navy.
# Also tried: #21443d, a teal taken from the latest cover (it would change with each new book),
# and #2b2f36, a neutral charcoal.
READING_COLOR = '#1b2540'


def render_reading(data: dict) -> str:
    """The "what I'm reading" pin beside the name, and its preview: a wall of covers.
    Data comes from books.py (_data/reading.json); nothing is drawn until it has run."""
    if not READING_FILE.exists():
        return ''
    summary = json.loads(READING_FILE.read_text(encoding='utf-8'))
    manifest = ROOT / 'assets' / 'books' / 'manifest.json'
    covers = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
    url = summary.get('url', '/reading/')

    def cover(key, i=None, cls='', info=None):
        c = covers.get(key)
        if not c:
            return ''
        base = f'./assets/books/{attr(key)}'
        srcset = ', '.join(f'{base}-{w}.webp {w}w' for w in c['widths'])
        style = f' style="--j:{i}"' if i is not None else ''
        style += f' class="{cls}"' if cls else ''
        style += ''.join(f' data-{k}="{attr(v)}"' for k, v in (info or {}).items() if v)
        if c.get('big'):   # the sharper copy for the large-cover view on phones (site.js), not part of srcset
            style += f' data-big="{base}-{c["big"]}.webp"'
        # sizes starts at the default cover width; site.js sets the real one as the wall is laid out or zoomed
        return (f'<img{style} src="{base}-{c["widths"][0]}.webp" srcset="{srcset}" sizes="150px" '
                f'width="{c["width"]}" height="{c["height"]}" alt="" loading="lazy" decoding="async">')

    tiles, year = [], None
    for i, t in enumerate(summary.get('wall', [])):
        # the first cover of each year carries a small year label and a line running right to the edge
        marker = ''
        if t.get('year') and t['year'] != year:
            year = t['year']
            marker = f' data-year="{year}"'
        keys = [k for k in t['keys'] if k in covers]
        cls = 'tile' + (' tile--series' if t.get('series') else '') + (' is-reading' if t.get('reading') else '') \
            + (' tile--year' if marker else '')
        if t.get('series'):
            # read books left to right with the latest on top; upcoming ones peek out behind it on the right
            ahead = [k for k in t.get('ahead', []) if k in covers]
            fan = [(k, '') for k in keys] + [(k, 'is-ahead') for k in ahead]
            per_book = t.get('books', {})
            inner = ''.join(cover(k, j, c, per_book.get(k)) for j, (k, c) in enumerate(fan))
            inner = (f'<span class="tile__fan" style="--n:{len(fan)}">{inner}</span>'
                     f'<span class="tile__label">{text(t["series"])} <b>{text(t["count"])}</b></span>')
        else:
            inner = cover(keys[0]) if keys else f'<span class="tile__none">{text(t["title"])}</span>'
        # what the hover card shows (site.js reads these)
        info = ''.join(f' data-{k}="{attr(t[k])}"' for k in ('series', 'count', 'book', 'author', 'when', 'desc', 'genre') if t.get(k))
        tiles.append(f'    <a class="{cls}"{marker} style="--i:{i}" href="{attr(url)}#{attr(t["id"])}" tabindex="-1" '
                     f'aria-label="{attr(t["title"])}"{info}>{inner}</a>')
    sg = summary.get('storygraph')
    friend = (f'<p class="wall-friend">{BOOK_ICON.replace("reading__book", "wall-friend__icon")}Friend me on StoryGraph '
              f'<a href="{attr(sg["url"])}"{ext(sg["url"])}>@{text(sg["user"])}</a></p>') if sg else ''
    head = f'<div class="wall-head">{friend}<div class="wall-tools">{ZOOM}{GENRE}</div></div>'
    return '\n'.join([
        f'<div class="reading" data-tab="reading" style="--pc:{READING_COLOR}">',
        f'    <a class="reading__pin" href="{attr(url)}" aria-label="What I\'m reading">{BOOK_ICON}'
        f'<span class="reading__note" aria-hidden="true">{ARROW}<span>what I\'m reading</span></span></a>',
        '    ' + EXPAND,
        '    ' + BACK,
        '    ' + SECRET,
        '    <div class="plate plate--reading">',
        '        <div class="wall">',
        '            ' + head,   # first in the wall, so it scrolls away with the covers
        *['    ' + l for l in tiles],
        '        </div>',
        '        <div class="wall-card" hidden aria-hidden="true"></div>',
        '    </div>',
        '</div>',
    ])


def render_intro(data: dict) -> str:
    intro = data.get('site', {}).get('intro', '')
    return f'<p class="intro__text">{rich(intro)}</p>' if intro else ''


# Each generated region of the homepage (_layouts/home.html) sits between <!-- NAME:start --> and <!-- NAME:end -->.
REGIONS = {
    'intro': render_intro,
    'reading': render_reading,
    'portfolio': lambda data: Renderer(images.Manifest()).render(data),
}


def replace_region(src: str, name: str, body: str) -> str:
    start_tag, end_tag = f'<!-- {name}:start -->', f'<!-- {name}:end -->'
    start, end = src.find(start_tag), src.find(end_tag)
    if start < 0 or end < start:
        raise PortfolioError(f'the homepage (_layouts/home.html) is missing the {start_tag} / {end_tag} markers')
    line_start = src.rfind('\n', 0, start) + 1
    indent = src[line_start:start]
    block = '\n'.join((indent + l) if l else '' for l in body.splitlines())
    return src[:start] + start_tag + '\n' + block + '\n' + indent + src[end:]


def build(store: Store, page: Path = PAGE_FILE) -> bool:
    """Regenerate every marked region of the page. Returns True if the page changed."""
    src = page.read_text(encoding='utf-8')
    new = src
    for name, render in REGIONS.items():
        new = replace_region(new, name, render(store.data))
    new = stamp_assets.stamp(new)   # projects.css?v=<hash>, site.js?v=<hash> (cache busting)
    if new == src:
        return False
    page.write_text(new, encoding='utf-8', newline='\n')
    return True


# ---------------------------------------------------------------- editing
def parse_assignments(kind: str, pairs: list[str]) -> dict:
    """Turn ["desc=Hello", "tech=C#, Blazor"] into typed field values."""
    out = {}
    for pair in pairs:
        key, eq, value = pair.partition('=')
        key = key.strip().replace('-', '_')
        if not eq:
            raise PortfolioError(f'expected FIELD=VALUE, got "{pair}"')
        spec = FIELDS[kind].get(key)
        if spec is None:
            raise PortfolioError(f'unknown {kind} field "{key}". Fields: {", ".join(FIELDS[kind])}')
        if spec is list:
            out[key] = [v.strip() for v in value.split(',') if v.strip()]
        elif isinstance(spec, tuple):
            if value not in spec:
                raise PortfolioError(f'{key} must be one of: {", ".join(spec)}')
            out[key] = value
        else:
            if key == 'color' and value and not COLOR_RE.fullmatch(value.strip()):
                raise PortfolioError(f'color must be a CSS color like #1f62c9 or rgb(31 98 201), got "{value}"')
            if key == 'embed_bg' and (len(value.split()) > 2 or not all(re.fullmatch(r'#[0-9a-fA-F]{3,8}', v) for v in value.split())):
                raise PortfolioError(f'embed_bg is one or two hex colours, light then dark, like "#e8ebf0 #161821", got "{value}"')
            out[key] = value
    return out


COLOR_RE = re.compile(r'#[0-9a-fA-F]{3,8}|(rgb|hsl|oklch|lab|lch)a?\([^()]*\)|[a-z]+')


def resolve_image(value: str) -> str:
    """Accept an image name or a file path; new files are processed into WebP first."""
    if not value or value.lower().endswith(VIDEO_EXT):
        return value
    try:
        key, path = images.find(value)
        if key:
            return key
        if path is None:
            raise PortfolioError(f'"{value}" is not a processed image name, and no file by that name was found '
                                 'in the project or assets/ folders')
        done = images.process([path], log=lambda m: print('  ' + m))
    except images.ImageError as e:
        raise PortfolioError(str(e))
    if path not in done:
        raise PortfolioError(f'{value} is not an image')
    return done[path]


def apply_fields(item: dict, values: dict):
    if values.get('image'):
        values['image'] = resolve_image(values['image'])
    for k, v in values.items():
        if v in ('', []):
            item.pop(k, None)   # empty value clears the field
        else:
            item[k] = v


def check_id(ident: str):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', ident):
        raise PortfolioError(f'id "{ident}" must be lowercase letters, digits and dashes')


def insert_at(items: list, item: dict, at: int | None):
    items.insert(len(items) if at is None else max(0, min(at - 1, len(items))), item)


def cmd_add(store, a):
    kind = a.kind
    if kind == 'group':
        ident, parent_list = a.ref, store.groups
        if ident in store.ids('group'):
            raise PortfolioError(f'group "{ident}" already exists')
    else:
        parent_ref, _, ident = a.ref.rpartition('/')
        if not parent_ref:
            raise PortfolioError(f'add {kind} needs {PARENT_KIND[kind].upper()}/ID, e.g. '
                                 + ('passion/my-app' if kind == 'tab' else 'dmns/new-card'))
        parent_list = store.parent_list(kind, parent_ref)
        if kind == 'tab' and ident in store.ids('tab'):
            raise PortfolioError(f'tab "{ident}" already exists')
        if kind == 'card' and any(c['id'] == ident for c in parent_list):
            raise PortfolioError(f'card "{ident}" already exists in "{parent_ref}"')
    check_id(ident)
    values = parse_assignments(kind, a.fields)
    if REQUIRED[kind] not in values:
        raise PortfolioError(f'add {kind} needs {REQUIRED[kind]}="..."')
    item = {'id': ident, 'visible': not a.hidden}
    apply_fields(item, values)
    if kind == 'tab':
        item.setdefault('color', '#454b55')
        item.setdefault('cards', [])
        item.setdefault('shots', [])
    if kind == 'group':
        item['tabs'] = []
    insert_at(parent_list, item, a.at)
    return f'added {kind} {a.ref}'


def cmd_set(store, a):
    if a.kind == 'site' and '=' in (a.ref or ''):
        a.fields, a.ref = [a.ref, *a.fields], 'site'   # "set site intro=..." has no ref
    item, _ = store.find(a.kind, a.ref)
    apply_fields(item, parse_assignments(a.kind, a.fields))
    return 'updated site' if a.kind == 'site' else f'updated {a.kind} {a.ref}'


def cmd_rm(store, a):
    item, items = store.find(a.kind, a.ref)
    kids = item.get(CHILDREN.get(a.kind, ''), [])
    if kids and not a.force:
        raise PortfolioError(f'{a.kind} "{a.ref}" still holds {len(kids)} item(s); move them or pass --force')
    items.remove(item)
    return f'removed {a.kind} {a.ref}'


def cmd_move(store, a):
    item, items = store.find(a.kind, a.ref)
    if a.into:
        if a.kind == 'group':
            raise PortfolioError('groups have no parent; use --to/--up/--down')
        target = store.parent_list(a.kind, a.into)
        if a.kind == 'card' and target is not items and any(c['id'] == item['id'] for c in target):
            raise PortfolioError(f'"{a.into}" already has a card "{item["id"]}"')
    else:
        target = items
    pos = items.index(item)
    items.remove(item)
    if a.first:
        at = 1
    elif a.last:
        at = None
    elif a.to:
        at = a.to
    elif a.up and target is items:
        at = max(1, pos)            # pos is 0-based; one slot up
    elif a.down and target is items:
        at = pos + 2
    else:
        at = None
    insert_at(target, item, at)
    new_ref = item['id'] if a.kind != 'card' else f'{a.into or a.ref.split("/")[0]}/{item["id"]}'
    return f'moved {a.kind} {new_ref} to position {target.index(item) + 1} of {len(target)}'


def cmd_visibility(store, a, flag: bool):
    item, _ = store.find(a.kind, a.ref)
    item['visible'] = flag
    return f'{"showing" if flag else "hid"} {a.kind} {a.ref}'


# ---------------------------------------------------------------- combine / split
# A group is either several plain tabs, or one tab whose projects are cards. These two commands
# switch between the shapes without losing anything: cards keep their tab-only details
# (color, link style, every screenshot), and the combined tab's own details are parked on the
# group while it is split, so combining again restores them.
TAB_ONLY = ('color', 'url_style', 'shots')
CARD_FROM_TAB = ('tech', 'desc', 'url', 'url_label')


def group_shape(group) -> str:
    """'split' (plain tabs), 'combined' (one tab with cards), or 'mixed'."""
    tabs = group['tabs']
    if len(tabs) == 1 and tabs[0].get('cards'):
        return 'combined'
    if tabs and not any(t.get('cards') for t in tabs):
        return 'split'
    return 'mixed'


def tab_to_card(t) -> dict:
    card = {'id': t['id'], 'visible': t.get('visible', True), 'title': t['name']}
    card.update({k: t[k] for k in CARD_FROM_TAB if t.get(k)})
    shots = t.get('shots') or []
    if shots:
        card['image'] = shots[0]['src']
        if shots[0].get('alt'):
            card['alt'] = shots[0]['alt']
    card.update({k: t[k] for k in TAB_ONLY if t.get(k)})
    return card


def card_to_tab(c, fallback_color, taken: set, prefix: str) -> dict:
    ident = c['id'] if c['id'] not in taken else f'{prefix}-{c["id"]}'
    tab = {'id': ident, 'visible': c.get('visible', True), 'name': c['title'],
           'color': c.get('color') or fallback_color}
    tab.update({k: c[k] for k in CARD_FROM_TAB if c.get(k)})
    if c.get('url_style'):
        tab['url_style'] = c['url_style']
    elif c.get('url'):
        tab['url_style'] = 'source'   # card links read like "Source on GitHub"
    tab['shots'] = c.get('shots') or ([{'src': c['image'], 'alt': c.get('alt', '')}] if c.get('image') else [])
    tab['cards'] = []
    return tab


def cmd_combine(store, a):
    g, _ = store.find('group', a.ref)
    shape = group_shape(g)
    if shape == 'combined':
        raise PortfolioError(f'group "{a.ref}" is already one tab with cards')
    if shape == 'mixed' or not g['tabs']:
        raise PortfolioError(f'group "{a.ref}" has tabs that already hold cards; split those first')
    saved = g.pop('combined', None) or {}
    taken = store.ids('tab') - {t['id'] for t in g['tabs']}
    ident = saved.get('id') or g['id']
    while ident in taken:
        ident += '-all'
    tech = []
    for t in g['tabs']:
        tech += [x for x in t.get('tech', []) if x not in tech]
    tab = {'id': ident, 'visible': True, 'name': getattr(a, 'name', None) or saved.get('name') or g['title'],
           'color': saved.get('color') or g['tabs'][0]['color'], 'tech': saved.get('tech') or tech}
    tab.update({k: saved[k] for k in ('desc', 'url', 'url_label', 'url_style') if saved.get(k)})
    tab['shots'], tab['cards'] = [], [tab_to_card(t) for t in g['tabs']]
    g['tabs'] = [tab]
    return f'combined {len(tab["cards"])} tabs into "{tab["name"]}" ({ident}) with cards'


def cmd_split(store, a):
    g, _ = store.find('group', a.ref)
    if group_shape(g) != 'combined':
        raise PortfolioError(f'group "{a.ref}" is not one tab with cards')
    tab = g['tabs'][0]
    g['combined'] = {k: tab[k] for k in ('id', 'name', 'color', 'tech', 'desc', 'url', 'url_label', 'url_style')
                     if tab.get(k)}
    taken = store.ids('tab') - {tab['id']}
    new_tabs = []
    for c in tab['cards']:
        t = card_to_tab(c, tab['color'], taken, tab['id'])
        taken.add(t['id'])
        new_tabs.append(t)
    g['tabs'] = new_tabs
    return f'split "{tab["name"]}" into {len(new_tabs)} separate tabs'


def cmd_move_all(store, a):
    """Move every tab of one group to the end of another group, or into a new group."""
    src, groups = store.find('group', a.ref)
    if not src['tabs']:
        raise PortfolioError(f'group "{a.ref}" has no tabs to move')
    if a.new:
        check_id(a.new)
        if a.new in store.ids('group'):
            raise PortfolioError(f'group "{a.new}" already exists; use --into {a.new}')
        if not a.title:
            raise PortfolioError('a new group needs --title')
        target = {'id': a.new, 'title': a.title, 'visible': True, 'tabs': []}
        groups.insert(groups.index(src) + 1, target)   # new group appears right after the old one
    else:
        if not a.into:
            raise PortfolioError('say where: --into GROUP or --new ID --title "..."')
        target, _ = store.find('group', a.into)
        if target is src:
            raise PortfolioError('source and target are the same group')
    moved = len(src['tabs'])
    target['tabs'].extend(src['tabs'])
    src['tabs'] = []
    src.pop('combined', None)   # saved combine details belonged to the tabs that just left
    return f'moved {moved} tab(s) from "{src["title"]}" to "{target["title"]}" (group "{a.ref}" is now empty)'


def cmd_image(store, a):
    tab, _ = store.find('tab', a.tab)
    shots = tab.setdefault('shots', [])
    if a.action == 'add':
        insert_at(shots, {'src': resolve_image(a.src), 'alt': a.alt or ''}, a.at)
        return f'added image to {a.tab} ({len(shots)} total)'
    i = a.index - 1
    if not 0 <= i < len(shots):
        raise PortfolioError(f'{a.tab} has {len(shots)} image(s); index {a.index} is out of range')
    if a.action == 'rm':
        removed = shots.pop(i)
        return f'removed {removed["src"]} from {a.tab}'
    if a.action == 'alt':
        shots[i]['alt'] = a.alt or ''
        return f'updated alt text on image {a.index} of {a.tab}'
    if a.action in SHOT_OPTIONS:
        choices = SHOT_OPTIONS[a.action]
        if a.value not in choices:
            raise PortfolioError(f'image {a.action} takes one of: {", ".join(choices)}')
        if a.value == choices[0]:
            shots[i].pop(a.action, None)   # the default isn't stored
        else:
            shots[i][a.action] = a.value
        return f'image {a.index} of {a.tab}: {a.action}={a.value}'
    shot = shots.pop(i)
    insert_at(shots, shot, a.to)
    return f'moved image to position {shots.index(shot) + 1} of {len(shots)}'


def cmd_list(store, a):
    def mark(item):
        return '' if item.get('visible', True) else '  [hidden]'
    for g in store.groups:
        if not (a.all or g.get('visible', True)):
            continue
        print(f'group {g["id"]}: {g["title"]}{mark(g)}')
        for t in g['tabs']:
            if not (a.all or t.get('visible', True)):
                continue
            extra = f'  ({len(t["shots"])} images)' if t.get('shots') else ''
            print(f'  tab {t["id"]}: {t["name"]}{extra}{mark(t)}')
            for c in t.get('cards', []):
                if a.all or c.get('visible', True):
                    print(f'    card {t["id"]}/{c["id"]}: {c["title"]}{mark(c)}')
    if not a.all:
        print('\n(hidden items left out; use list --all)')


def cmd_info(store, a):
    item, _ = store.find(a.kind, a.ref)
    shown = {k: v for k, v in item.items() if k not in ('tabs', 'cards')}
    for key in ('tabs', 'cards'):
        if key in item:
            shown[key] = [c['id'] for c in item[key]]
    print(json.dumps(shown, indent=2, ensure_ascii=False))
    print(f'\nfields: {", ".join(FIELDS[a.kind])}')


# ---------------------------------------------------------------- CLI
def make_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--no-build', action='store_true', help='edit the JSON only; do not rebuild the homepage')
    sub = p.add_subparsers(dest='cmd', required=True)
    kinds = ['group', 'tab', 'card']

    s = sub.add_parser('list', help='show groups, tabs and cards')
    s.add_argument('--all', action='store_true', help='include hidden items')

    s = sub.add_parser('info', help='print one item as JSON')
    s.add_argument('kind', choices=kinds); s.add_argument('ref')

    s = sub.add_parser('add', help='add a group, tab or card',
                       description='group: ID · tab: GROUP/ID · card: TAB/ID')
    s.add_argument('kind', choices=kinds); s.add_argument('ref')
    s.add_argument('fields', nargs='*', metavar='FIELD=VALUE')
    s.add_argument('--at', type=int, metavar='N', help='1-based position (default: end)')
    s.add_argument('--hidden', action='store_true', help='add it hidden')

    s = sub.add_parser('set', help='change fields; an empty value clears one')
    s.add_argument('kind', choices=['site', *kinds]); s.add_argument('ref')
    s.add_argument('fields', nargs='*', metavar='FIELD=VALUE')

    s = sub.add_parser('rm', help='delete an item')
    s.add_argument('kind', choices=kinds); s.add_argument('ref')
    s.add_argument('--force', action='store_true', help='also delete what it contains')

    s = sub.add_parser('move', help='reorder, or move into another group/tab')
    s.add_argument('kind', choices=kinds); s.add_argument('ref')
    s.add_argument('--into', metavar='PARENT', help='tab: target group id · card: target tab id')
    where = s.add_mutually_exclusive_group()
    where.add_argument('--to', type=int, metavar='N', help='1-based position')
    where.add_argument('--up', action='store_true'); where.add_argument('--down', action='store_true')
    where.add_argument('--first', action='store_true'); where.add_argument('--last', action='store_true')

    for name in ('show', 'hide'):
        s = sub.add_parser(name, help=f'{name} an item on the page')
        s.add_argument('kind', choices=kinds); s.add_argument('ref')

    s = sub.add_parser('combine', help='turn a group of plain tabs into one tab with a card per project')
    s.add_argument('ref', metavar='GROUP'); s.add_argument('--name', help='name for the combined tab')
    s = sub.add_parser('move-all', help="move every tab of a group into another group or a new one")
    s.add_argument('ref', metavar='GROUP')
    s.add_argument('--into', metavar='GROUP', help='existing target group')
    s.add_argument('--new', metavar='ID', help='create a new group with this id (needs --title)')
    s.add_argument('--title', help='title of the new group')
    s = sub.add_parser('split', help="turn a group's one tab of cards back into separate tabs")
    s.add_argument('ref', metavar='GROUP')

    s = sub.add_parser('image', help="manage a tab's screenshots (cards use set card ... image=)")
    s.add_argument('action', choices=['add', 'rm', 'move', 'alt', *SHOT_OPTIONS])
    s.add_argument('tab')
    s.add_argument('target', nargs='?', help='add: image path · rm/move/alt/size/fit: 1-based index')
    s.add_argument('value', nargs='?', help='size: normal|large · fit: cover|contain')
    s.add_argument('--alt'); s.add_argument('--at', type=int); s.add_argument('--to', type=int)

    sub.add_parser('build', help='regenerate the homepage from portfolio.json and re-stamp asset versions')
    return p


def main(argv=None):
    if not (sys.argv[1:] if argv is None else argv):
        import portfolio_menu   # no arguments: interactive menus
        return portfolio_menu.run()
    a = make_parser().parse_args(argv)
    try:
        store = Store(DATA_FILE)
        if a.cmd == 'list':
            return cmd_list(store, a)
        if a.cmd == 'info':
            return cmd_info(store, a)
        if a.cmd == 'image':
            if a.target is None:
                raise PortfolioError('image needs a path (add) or an index (rm/move/alt)')
            if a.action == 'add':
                a.src = a.target
            else:
                if not a.target.isdigit():
                    raise PortfolioError('rm/move/alt/size/fit take the 1-based image index (see: info tab ...)')
                a.index = int(a.target)
                if a.action == 'move' and not a.to:
                    raise PortfolioError('image move needs --to N')
        actions = {
            'add': cmd_add, 'set': cmd_set, 'rm': cmd_rm, 'move': cmd_move, 'image': cmd_image,
            'combine': cmd_combine, 'split': cmd_split, 'move-all': cmd_move_all,
            'show': lambda s, x: cmd_visibility(s, x, True),
            'hide': lambda s, x: cmd_visibility(s, x, False),
        }
        if a.cmd in actions:
            print(actions[a.cmd](store, a))
            store.save()
            if a.no_build:
                return
        changed = build(store)
        print(f'homepage {"rebuilt" if changed else "already up to date"} (_layouts/home.html)')
    except PortfolioError as e:
        sys.exit(f'error: {e}')


if __name__ == '__main__':
    main()
