#!/usr/bin/env python3
"""Build the /reading/ page from the Obsidian vault.

Reads book notes (any .md tagged #book) and the series tracks in
Views/reading-plan.json, then writes:

  reading/index.html        the page (static HTML, styled by reading/reading.css)
  _data/reading.json        the wall of covers portfolio.py draws beside the name on the homepage,
                            and ("share") the preview tags Jekyll puts on chrisincode.com/books/
  assets/books/             cover images as WebP + manifest.json, and share.jpg (the /books/ preview card)

/books/ itself is books/index.html: front matter only, rendering the homepage layout
(_layouts/home.html) with the "share" tags. books.py never writes it.

Every run is a full refresh. Covers are downloaded only when new or changed, and
covers of books that left the page (deleted, tagged #hide, out of range) are removed.

What shows
  - books finished since SINCE (tag #read + completed date), and books tagged #reading
  - tags #hide and #dnf drop a book everywhere
  - a series (reading-plan track) read in the window becomes one block, filed under its
    latest finish: finished stack, current book, and the stack still ahead
  - everything else is a single book, newest first

Only frontmatter fields on an allowlist are used; note bodies are never copied out.

  python books.py               refresh everything (and rebuild the homepage)
  python books.py --dry-run     print what the page would show; write nothing
  python books.py --since 2025  start at another year (default: SINCE below)
  python books.py --vault PATH  vault location (default ~/obsidian or $OBSIDIAN_VAULT)
  python books.py --force-covers   download and re-encode every cover
  python books.py --no-build    skip rebuilding the homepage

Needs PyYAML and Pillow:  pip install -r requirements.txt
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import hashlib
import html
import io
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import images

ROOT = Path(__file__).resolve().parent
PAGE_DIR = ROOT / 'reading'
PAGE_FILE = PAGE_DIR / 'index.html'
CSS_FILE = PAGE_DIR / 'reading.css'
JS_FILE = PAGE_DIR / 'reading.js'
SUMMARY_FILE = ROOT / '_data' / 'reading.json'
COVER_DIR = ROOT / 'assets' / 'books'
COVER_MANIFEST = COVER_DIR / 'manifest.json'

DEFAULT_VAULT = Path(os.environ.get('OBSIDIAN_VAULT', '~/obsidian')).expanduser()
PLAN_FILE = 'Views/reading-plan.json'
SINCE = dt.date(2018, 1, 1)       # default start; override per run with --since YEAR
SKIP_DIRS = {'journal', '.obsidian', '.git', '.trash', '_inbox', '.vault-scripts', 'Views'}
GENRES = ('fantasy', 'horror', 'sci-fi', 'psychology', 'non-fiction', 'contemporary-fiction', 'light-novel')   # tags that count as a genre; a book's first one wins (genres.py sets them)
SKIP_TRACKS = {'psychology'}     # reading-plan tracks that are reading lists, not series (lowercase names)
COVER_WIDTHS = (200, 400)
BIG_WIDTH = 800                  # one sharper copy for the portfolio's large-cover view on phones; kept out of the
                                 # srcset so the wall's small covers never pick it (only when the source is wider than 400)
STACK_MAX = 10                   # covers drawn in a stack before "+N"
WALL_STACK = 5                   # a series tile on the portfolio's reading wall fans at least this many covers
WALL_FAN_MAX = 10                # ...and at most this many (every read in the series, latest kept)
FAN_ALL = False                  # fan every book in the series instead (all read, current, all upcoming dimmed)
STORYGRAPH_USER = 'yoetrian'
STORYGRAPH_URL = f'https://app.thestorygraph.com/profile/{STORYGRAPH_USER}'
USER_AGENT = 'Mozilla/5.0 (X11; Linux x86_64) reading-page-builder'
SITE_URL = 'https://chrisincode.com'
SHARE_IMAGE = COVER_DIR / 'share.jpg'   # 1200x630 preview: what I'm reading now, over a wall of recent reads
FONT_FILE = ROOT / 'assets' / 'fonts' / 'mona-sans-latin.woff2'
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December']


class BookError(Exception):
    pass


# ---------------------------------------------------------------- vault
class Book:
    def __init__(self, path: Path, fm: dict, tags: list[str]):
        self.path = path
        self.name = path.stem                     # note name, as reading-plan.json refers to it
        self.key = images.slug(self.name)
        self.tag_list = tags                      # in note order: frontmatter first, then #tags in the body
        self.tags = set(tags)
        self.title = str(fm.get('title') or self.name).strip()
        self.author = author_of(fm)
        self.completed = to_date(fm.get('completed'))
        self.published = to_date(fm.get('publishDate'))
        self.description = clean_text(fm.get('description'))
        self.cover_url = cover_url_of(fm)
        series = fm.get('series')
        series = series[0] if isinstance(series, list) and series else series
        self.series = link_name(series).strip().lower() if series else ''
        self.order = to_number(fm.get('order'))
        self.series_num = to_number(fm.get('seriesSort', fm.get('series_number')))
        self.sort = to_number(fm.get('sort'))      # manual order for "Reading now" (lowest first)

    @property
    def genre(self) -> str:
        """The first tag that is a known genre (book, read, fiction, series tags... are skipped), or ''."""
        return next((t for t in self.tag_list if t in GENRES), '')

    @property
    def hidden(self):
        """#hide, and #dnf (did not finish), keep a book off the page entirely, series stacks included."""
        return bool(self.tags & {'hide', 'dnf'})

    @property
    def read(self):
        return bool(self.tags & {'read', 'dnf'}) and 'reading' not in self.tags

    @property
    def reading(self):
        return 'reading' in self.tags and 'paused' not in self.tags

    @property
    def in_window(self):
        return self.reading or (self.read and self.completed is not None and self.completed >= SINCE)

    def __repr__(self):
        return f'<Book {self.name}>'


def link_name(v) -> str:
    """[[Note]] or Note -> Note"""
    return re.sub(r'^\[\[|\]\]$', '', str(v)).split('|')[0]


def to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, int) and 1000 < v < 10000:
        return dt.date(v, 1, 1)
    if isinstance(v, str):
        m = re.match(r'(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?', v.strip())
        if m:
            try:
                return dt.date(int(m[1]), int(m[2] or 1), int(m[3] or 1))
            except ValueError:
                return None
    return None


def to_number(v):
    try:
        return None if v in (None, '') else float(v)
    except (TypeError, ValueError):
        return None


def clean_text(v) -> str:
    if not v or not isinstance(v, str):
        return ''
    return re.sub(r'\s+', ' ', v).strip()


def author_of(fm) -> str:
    for field in ('author', 'authors'):
        v = fm.get(field)
        if v:
            names = v if isinstance(v, list) else [v]
            return ', '.join(link_name(n).strip() for n in names if n)
    return ''


def cover_url_of(fm) -> str | None:
    for field in ('coverUrl', 'image', 'backupCoverUrl', 'coverSmallUrl'):
        url = fm.get(field)
        if isinstance(url, str) and re.match(r'https?:', url):
            return url.replace('zoom=1', 'zoom=2').replace('http:', 'https:', 1)
    return None


def tags_of(fm: dict, body: str) -> list[str]:
    """Tags in order (frontmatter, then the body), lowercase, each once."""
    raw = fm.get('tags') or []
    if isinstance(raw, str):
        raw = re.split(r'[,\s]+', raw)
    tags = [str(t).strip().lstrip('#').lower() for t in raw if t]
    tags += [t.lower() for t in re.findall(r'(?<![\w#/])#([\w/-]+)', body)]
    return list(dict.fromkeys(t for t in tags if t))


FM_RE = re.compile(r'\A---\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)', re.S)


def load_books(vault: Path, log=print) -> list[Book]:
    import yaml
    books = []
    for path in sorted(vault.rglob('*.md')):
        rel = path.relative_to(vault).parts
        if any(p in SKIP_DIRS or p.startswith('.') for p in rel[:-1]):
            continue
        try:
            src = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        m = FM_RE.match(src)
        fm, body = {}, src
        if m:
            try:
                fm = yaml.safe_load(m.group(1)) or {}
            except yaml.YAMLError as e:
                if '#book' in src or 'book' in m.group(1):
                    log(f'  ! bad frontmatter, skipped: {path.relative_to(vault)} ({str(e).splitlines()[0]})')
                continue
            if not isinstance(fm, dict):
                fm = {}
            body = src[m.end():]
        tags = tags_of(fm, body)
        if 'book' in tags:
            books.append(Book(path, fm, tags))
    return books


# ---------------------------------------------------------------- series (port of plan-data.js resolve)
VOL_RE = re.compile(r'\bvol(?:ume)?\.?\s*(\d+(?:\.\d+)?)', re.I)


def vol_num(b: Book):
    m = VOL_RE.search(b.title) or VOL_RE.search(b.name)
    return float(m[1]) if m else None


def title_num(b: Book):
    m = re.search(r'\d+', b.title)
    return int(m[0]) if m else None


def cmp(a, b):
    return (a > b) - (a < b)


def vol_compare(a, b):
    va, vb = vol_num(a), vol_num(b)
    return cmp(va, vb) if va is not None and vb is not None else 0


def date_order(a, b):
    return (vol_compare(a, b)
            or cmp(a.published or dt.date.max, b.published or dt.date.max)
            or cmp(a.title.lower(), b.title.lower()))


def book_order(a, b):
    if a.series_num is not None and b.series_num is not None and a.series_num != b.series_num:
        return cmp(a.series_num, b.series_num)
    if (v := vol_compare(a, b)):
        return v
    if a.published and b.published and a.published != b.published:
        return cmp(a.published, b.published)
    ta, tb = title_num(a), title_num(b)
    if ta is not None and tb is not None and ta != tb:
        return cmp(ta, tb)
    return cmp(a.title.lower(), b.title.lower())


class Series:
    def __init__(self, name: str, members: list[Book]):
        self.name = name
        self.members = members        # series order, hidden books already removed
        idx = {b.name: i for i, b in enumerate(members)}
        read = [b for b in members if b.read]
        read.sort(key=lambda b: (b.completed or b.published or dt.date.max, idx[b.name]))

        def unread_order(a, b):
            if a.order is not None and b.order is not None and a.series and a.series == b.series and a.order != b.order:
                return cmp(a.order, b.order)
            return cmp(idx[a.name], idx[b.name])
        unread = sorted((b for b in members if not b.read), key=functools.cmp_to_key(unread_order))

        reading = [b for b in unread if b.reading]
        if reading:
            self.current = reading
            self.done = read
            self.ahead = [b for b in unread if b not in reading]
        else:
            self.current = read[-1:]
            self.done = read[:-1]
            self.ahead = unread
        self.read_count = len(read)
        self.total = len(members)

    @property
    def reading(self):
        return any(b.reading for b in self.current)

    @property
    def genre(self) -> str:
        """The current book's genre, else the first one found across the series."""
        return next((b.genre for b in self.current + self.members if b.genre), '')

    @property
    def anchor(self):
        """Date that files the block: latest finish of a book read in the window."""
        dates = [b.completed for b in self.members if b.in_window and b.completed]
        return max(dates) if dates else None


def load_series(vault: Path, books: list[Book], log=print) -> list[Series]:
    path = vault / PLAN_FILE
    if not path.exists():
        log(f'  ! {PLAN_FILE} not found; no series grouping')
        return []
    try:
        plan = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as e:
        raise BookError(f'could not parse {path}: {e}')
    by_name = {b.name: b for b in books}
    out = []
    for t in plan.get('tracks', []):
        name = t.get('name') or ''
        if t.get('type') not in ('tag', 'books') or name.lower() in SKIP_TRACKS:
            continue
        if t['type'] == 'tag':
            key = str(t.get('tag', '')).lstrip('#').lower()
            exclude = set(t.get('exclude') or [])
            members = [b for b in books if (key in b.tags or b.series == key) and b.name not in exclude]
            order = date_order if t.get('sort') == 'publishDate' else book_order
            members.sort(key=functools.cmp_to_key(order))
        else:
            members = [by_name[n] for n in t.get('books', []) if n in by_name]
        members = [b for b in members if not b.hidden]
        if len(members) >= 2:
            out.append(Series(name or members[0].title, members))
    return out


# ---------------------------------------------------------------- grouping
class Single:
    def __init__(self, book: Book):
        self.book = book

    @property
    def reading(self):
        return self.book.reading

    @property
    def anchor(self):
        return self.book.completed

    @property
    def genre(self) -> str:
        return self.book.genre


def genre_label(tag: str) -> str:
    """sci-fi -> Sci-Fi; '' stays '' (the wall files it under Other)"""
    return '-'.join(w.capitalize() for w in tag.split('-'))


def build_entries(books: list[Book], series: list[Series]):
    """-> (now reading entries, finished entries newest first, books counted per year)"""
    window = [b for b in books if b.in_window and not b.hidden]
    claimed, entries = set(), []
    for s in series:
        hits = [b for b in s.members if b in window and b.name not in claimed]
        if not hits:
            continue
        claimed |= {b.name for b in s.members}
        entries.append(s)
    entries += [Single(b) for b in window if b.name not in claimed]

    now = [e for e in entries if e.reading]
    done = [e for e in entries if not e.reading and e.anchor]
    def now_key(e):
        bs = [e.book] if isinstance(e, Single) else [b for b in e.current if b.reading]
        sorts = [b.sort for b in bs if b.sort is not None]
        return (min(sorts) if sorts else float('inf'), (e.book.title if isinstance(e, Single) else e.name).lower())
    now.sort(key=now_key)
    done.sort(key=lambda e: (e.anchor, e.book.title if isinstance(e, Single) else e.name), reverse=True)

    per_year: dict[int, int] = {}
    for b in window:
        if b.read and b.completed:
            per_year[b.completed.year] = per_year.get(b.completed.year, 0) + 1
    return now, done, dict(sorted(per_year.items(), reverse=True))


def shown_books(now, done) -> list[Book]:
    """Every book whose cover is drawn on the page."""
    out = []
    for e in now + done:
        if isinstance(e, Single):
            out.append(e.book)
        else:
            out += e.done[-STACK_MAX:] + e.current + e.ahead[:STACK_MAX]
    return out


# ---------------------------------------------------------------- share card
def share_books(now, done):
    """(being read now, recent finishes newest first): one cover per wall entry."""
    reading = []
    for e in now:
        reading += [e.book] if isinstance(e, Single) else [b for b in e.current if b.reading]
    recent = [e.book if isinstance(e, Single) else e.current[-1] for e in done]
    return reading, recent


def share_image(reading, recent, covers, log=print) -> bytes | None:
    """The preview card: recent covers as a dim wall behind, the books being read now in front, a title."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    W, H, NAVY = 1200, 630, (27, 37, 64)

    def cover(b, h):
        files = covers.files(b.key) if b.key in covers else []
        if not files:
            return None
        with Image.open(max(files, key=lambda f: f.stat().st_size)) as im:
            im = im.convert('RGB')
            return im.resize((round(im.width * h / im.height), h), Image.LANCZOS)

    card = Image.new('RGB', (W, H), NAVY)
    # background: recent reads in tidy rows, faded into the navy
    ch, gap, x, y = 172, 10, -30, -24
    for b in recent:
        im = cover(b, ch)
        if im is None:
            continue
        if x + im.width > W + 60:
            x, y = -30 - (y // (ch + gap) % 2) * 40, y + ch + gap
            if y > H:
                break
        card.paste(im, (x, y))
        x += im.width + gap
    shade = Image.new('RGB', (W, H), NAVY)
    mask = Image.linear_gradient('L').rotate(90).resize((W, H))      # 0 at the left, 255 at the right
    mask = mask.point(lambda v: 232 - v * 62 // 255)                 # 91% navy on the left (text) .. 67% on the right
    card = Image.composite(shade, card, mask)

    # front: the books being read now, overlapping, with a white edge and a soft shadow
    CH = 380
    big = [im for im in (cover(b, CH) for b in reading[:4]) if im]
    if big:
        span = 600   # room on the right half
        widths = [im.width for im in big]
        step = min(max(widths) + 26, (span - widths[-1]) // max(len(big) - 1, 1)) if len(big) > 1 else 0
        x0 = W - 60 - widths[-1] - step * (len(big) - 1)
        top = (H - CH) // 2
        for i, im in reversed(list(enumerate(big))):   # drawn back to front: the first (sort order) ends on top
            x = x0 + i * step
            shadow = Image.new('L', (W, H), 0)
            ImageDraw.Draw(shadow).rounded_rectangle((x + 8, top + 16, x + im.width + 8, top + CH + 16), 8, fill=190)
            card = Image.composite(Image.new('RGB', (W, H), (5, 8, 18)), card, shadow.filter(ImageFilter.GaussianBlur(16)))
            ImageDraw.Draw(card).rounded_rectangle((x - 4, top - 4, x + im.width + 3, top + CH + 3), 7, fill=(255, 255, 255))
            card.paste(im, (x, top))

    # words
    d = ImageDraw.Draw(card)
    def font(size, weight, width=100):
        try:
            f = ImageFont.truetype(str(FONT_FILE), size)
            f.set_variation_by_axes([width, weight])
            return f
        except OSError:
            return ImageFont.load_default(size)
    d.text((70, 196), 'CURRENTLY READING' if reading else 'RECENTLY READ', font=font(22, 700, 112), fill=(190, 200, 225))
    d.text((66, 232), "What I'm\nreading", font=font(86, 800, 112), fill=(255, 255, 255), spacing=0)
    d.text((70, 448), 'Christopher Brasington', font=font(30, 600), fill=(225, 230, 242))
    d.text((70, 488), 'chrisincode.com', font=font(24, 500), fill=(160, 172, 200))
    out = io.BytesIO()
    card.save(out, 'JPEG', quality=86, optimize=True, progressive=True)
    return out.getvalue()


def share_meta(reading, finished, image_version) -> dict:
    """Preview tags for chrisincode.com/books/. portfolio.py writes that page as a copy of the homepage
    with these swapped in, so the link previews as the book card and opens straight onto the wall."""
    titles = [f'{b.title} by {b.author}' if b.author else b.title for b in reading]
    return {
        'title': "What I'm reading — Christopher Brasington",
        'description': f'Reading now: {"; ".join(titles)}.' if titles else 'The books I\'ve been reading lately.',
        'url': f'{SITE_URL}/books/',
        'image': f'{SITE_URL}/assets/books/{SHARE_IMAGE.name}?v={image_version}',
        'image_alt': "Covers of the books Christopher is reading now, over a wall of recent reads",
    }


# ---------------------------------------------------------------- covers
class Covers:
    def __init__(self):
        self.entries: dict = json.loads(COVER_MANIFEST.read_text(encoding='utf-8')) if COVER_MANIFEST.exists() else {}

    def __contains__(self, key):
        return key in self.entries

    def files(self, key) -> list[Path]:
        e = self.entries[key]
        return [COVER_DIR / f'{key}-{w}.webp' for w in e['widths'] + ([e['big']] if e.get('big') else [])]

    def fresh(self, book: Book) -> bool:
        e = self.entries.get(book.key)
        return bool(e) and e.get('url') == book.cover_url and all(p.exists() for p in self.files(book.key))

    def fetch(self, book: Book, log=print) -> bool:
        from PIL import Image, ImageOps
        req = urllib.request.Request(book.cover_url, headers={'User-Agent': USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception as e:  # network errors, 404s, non-images
            log(f'  ! cover failed for {book.title}: {e}')
            return False
        im = ImageOps.exif_transpose(im).convert('RGB')
        w0, h0 = im.size
        widths = sorted({min(w, w0) for w in COVER_WIDTHS})
        COVER_DIR.mkdir(parents=True, exist_ok=True)
        for old in COVER_DIR.glob(f'{book.key}-*.webp'):
            if re.fullmatch(rf'{re.escape(book.key)}-\d+\.webp', old.name):
                old.unlink()
        for w in widths:
            h = round(h0 * w / w0)
            img = im if w == w0 else images.shrink(im, (w, h))
            images.save_still(img, COVER_DIR / f'{book.key}-{w}.webp', graphic=False)
        top = widths[-1]
        self.entries[book.key] = {'url': book.cover_url, 'width': top, 'height': round(h0 * top / w0), 'widths': widths}
        if w0 > top:
            big = min(BIG_WIDTH, w0)
            images.save_still(im if big == w0 else images.shrink(im, (big, round(h0 * big / w0))),
                              COVER_DIR / f'{book.key}-{big}.webp', graphic=False)
            self.entries[book.key]['big'] = big
        log(f'  + cover {book.key}')
        return True

    def prune(self, keep: set[str], log=print) -> int:
        removed = 0
        for key in [k for k in self.entries if k not in keep]:
            for p in self.files(key):
                if p.exists():
                    p.unlink()
            del self.entries[key]
            removed += 1
            log(f'  - cover {key}')
        known = {p.name for k in self.entries for p in self.files(k)}
        for p in COVER_DIR.glob('*.webp') if COVER_DIR.exists() else []:
            if p.name not in known:
                p.unlink()
                log(f'  - stray {p.name}')
        return removed

    def save(self):
        COVER_DIR.mkdir(parents=True, exist_ok=True)
        COVER_MANIFEST.write_text(json.dumps(dict(sorted(self.entries.items())), indent=2) + '\n', encoding='utf-8')

    def img(self, book: Book, prefix: str, sizes: str, cls: str = '', eager=False) -> str:
        """<img> for a cover, or a plain title block when there is none."""
        c = f' class="{cls}"' if cls else ''
        e = self.entries.get(book.key)
        if not e:
            return f'<span class="cover-none{(" " + cls) if cls else ""}" role="img" aria-label="{esc(book.title)}"><span>{esc(book.title)}</span></span>'
        ws = e['widths']
        src = f'{prefix}{book.key}-{ws[0]}.webp'
        srcset = ', '.join(f'{prefix}{book.key}-{w}.webp {w}w' for w in ws)
        return (f'<img{c} src="{src}" srcset="{srcset}" sizes="{sizes}" width="{e["width"]}" height="{e["height"]}" '
                f'alt="{esc(book.title)}" loading="{"eager" if eager else "lazy"}" decoding="async">')


# ---------------------------------------------------------------- page
def esc(s) -> str:
    return html.escape(str(s or ''), quote=True)


def short_date(d: dt.date) -> str:
    return f'{MONTHS[d.month - 1][:3]} {d.day}'


def plural(n, word):
    return f'{n} {word}{"" if n == 1 else "s"}'


class Page:
    PREFIX = '../assets/books/'

    def __init__(self, covers: Covers):
        self.covers = covers
        self.eager = 6      # first few covers load eagerly (above the fold)

    def cover(self, b: Book, sizes: str, cls='') -> str:
        eager = self.eager > 0
        self.eager -= 1
        return self.covers.img(b, self.PREFIX, sizes, cls, eager)

    def single(self, e: Single) -> str:
        b = e.book
        when = 'Reading now' if b.reading else f'Finished {short_date(b.completed)}'
        out = [f'<article class="book" id="b-{b.key}">',
               f'  <div class="book__cover">{self.cover(b, "(min-width: 560px) 140px, 112px")}</div>',
               '  <div class="book__body">',
               f'    <h3 class="book__title">{esc(b.title)}</h3>']
        if b.author:
            out.append(f'    <p class="book__author">{esc(b.author)}</p>')
        out.append(f'    <p class="book__when">{when}</p>')
        out += self.blurb(b.description, '    ')
        out += ['  </div>', '</article>']
        return '\n'.join(out)

    @staticmethod
    def blurb(text: str, pad: str) -> list[str]:
        if not text:
            return []
        if len(text) <= 260:
            return [f'{pad}<p class="blurb">{esc(text)}</p>']
        return [f'{pad}<details class="blurb-more"><summary><span class="blurb">{esc(text)}</span>'
                f'<span class="more" aria-hidden="true"></span></summary></details>']

    def stack(self, books: list[Book], cls: str, label: str) -> str:
        if not books:
            return ''
        shown = books[-STACK_MAX:] if cls == 'done' else books[:STACK_MAX]
        more = len(books) - len(shown)
        def when(i, b):
            if cls == 'ahead':
                return 'Up next' if i == 0 else 'Not read yet'
            return f'Finished {MONTHS[b.completed.month - 1]} {b.completed.day}, {b.completed.year}' if b.completed else 'Read'

        def info(i, b):   # what reading.js shows in the hover card
            desc = b.description if len(b.description) <= 420 else b.description[:420].rsplit(' ', 1)[0].rstrip(',;:.') + '…'
            fields = {'book': b.title, 'author': b.author, 'when': when(i, b), 'desc': desc}
            return ''.join(f' data-{k}="{esc(v)}"' for k, v in fields.items() if v)
        covers = ''.join(f'<li style="--i:{i}" tabindex="0" aria-label="{esc(b.title)}"{info(i, b)}>{self.cover(b, "96px")}</li>'
                         for i, b in enumerate(shown))
        extra = f'<span class="stack__more">+{more}</span>' if more else ''
        return (f'<div class="stack stack--{cls}"><p class="stack__label">{label}</p>'
                f'<ul style="--n:{len(shown)}">{covers}</ul>{extra}</div>')

    def series(self, s: Series) -> str:
        cur = s.current
        lead = cur[0]
        if s.reading:
            when = 'Reading now'
        else:
            when = f'Finished {short_date(lead.completed)}' if lead.completed else 'Finished'
        recent = sorted((b for b in s.members if b.in_window and b.read and b.completed), key=lambda b: b.completed)
        note = ''
        if len(recent) > 1:
            years = sorted({b.completed.year for b in recent})
            span = f'{years[0]}' if len(years) == 1 else f'{years[0]}–{years[-1]}'
            note = f'<p class="series__note">{len(recent)} read in {span}</p>'
        current = ''.join(f'<div class="series__current-cover">{self.cover(b, "(min-width: 560px) 140px, 112px")}</div>' for b in cur)
        titles = ' · '.join(esc(b.title) for b in cur)
        pct = round(100 * s.read_count / s.total)
        out = [f'<article class="series" id="{series_id(s)}">',
               '  <header class="series__head">',
               f'    <h3 class="series__name">{esc(s.name)}</h3>',
               f'    <span class="series__count">{s.read_count} / {s.total}</span>',
               f'    <span class="series__bar" style="--p:{pct}%" aria-hidden="true"></span>',
               '  </header>',
               '  <div class="series__row">',
               '    ' + self.stack(s.done, 'done', 'Read'),
               '    <div class="series__current">',
               f'      {current}',
               f'      <p class="series__title">{titles}</p>',
               f'      <p class="book__when">{when}</p>',
               f'      {note}' if note else '',
               '    </div>',
               '    ' + self.stack(s.ahead, 'ahead', 'Ahead'),
               '  </div>']
        if len(cur) == 1:
            out += self.blurb(lead.description, '  ')
        out.append('</article>')
        return '\n'.join(l for l in out if l.strip())

    def entry(self, e) -> str:
        return self.single(e) if isinstance(e, Single) else self.series(e)

    def render(self, now, done, per_year, css_version: str, js_version: str) -> str:
        body = []
        if now:
            body.append('<section class="period period--now" aria-labelledby="now">')
            body.append('<h2 class="period__title" id="now">Reading now</h2>')
            body += [self.entry(e) for e in now]
            body.append('</section>')
        year = month = None
        for e in done:
            y, m = e.anchor.year, e.anchor.month
            if y != year:
                if year is not None:
                    body.append('</section>')
                year, month = y, None
                count = per_year.get(y, 0)
                so_far = ' so far' if y == dt.date.today().year else ''
                body.append(f'<section class="period" aria-labelledby="y{y}">')
                body.append(f'<h2 class="period__title" id="y{y}">{y} <span>{plural(count, "book")}{so_far}</span></h2>')
            if m != month:
                month = m
                body.append(f'<h3 class="month">{MONTHS[m - 1]}</h3>')
            body.append(self.entry(e))
        if year is not None:
            body.append('</section>')

        main = '\n'.join(body)
        title = "What I'm reading"
        desc = f'Books Christopher Brasington has read since {SINCE.year}, newest first, with series shown as a whole.'
        return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Christopher Brasington</title>
<meta name="description" content="{esc(desc)}">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#1a1d23" media="(prefers-color-scheme: dark)">
<meta property="og:type" content="website">
<meta property="og:url" content="https://chrisincode.com/reading/">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{esc(desc)}">
<link rel="icon" href="../assets/avatar.webp" type="image/webp">
<link rel="preload" href="../assets/fonts/mona-sans-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="reading.css?v={css_version}">
<script defer src="reading.js?v={js_version}"></script>
</head>
<body>
<header class="top">
<a class="home" href="../"><img src="../assets/avatar.webp" width="40" height="40" alt="">Christopher Brasington</a>
<h1>{title}</h1>
<p class="friend"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 19.5V5.2c2.6-1.3 5.8-1.3 9 .9 3.2-2.2 6.4-2.2 9-.9v14.3c-2.6-1.2-5.8-1.2-9 .9-3.2-2.1-6.4-2.1-9-.9z"/><path d="M12 6.1v14.3"/><path d="M5.5 15l2.2-2.6 2 1.4 2.3-3.3"/></svg>Friend me on StoryGraph <a href="{STORYGRAPH_URL}" target="_blank" rel="noopener noreferrer">@{STORYGRAPH_USER}</a></p>
</header>
<main>
{main}
</main>
<footer><a class="home" href="../">← Back to the portfolio</a></footer>
</body>
</html>
'''


def series_id(s: Series) -> str:
    return 's-' + images.slug(s.name)


def summary(now, done, per_year) -> dict:
    """What the portfolio's reading wall needs: one tile per page entry, newest first."""
    def when(b: Book):
        if b.reading:
            return 'Reading now'
        return f'Finished {MONTHS[b.completed.month - 1]} {b.completed.day}, {b.completed.year}' if b.completed else 'Finished'

    def blurb(text: str, limit=420):
        if len(text) <= limit:
            return text
        return text[:limit].rsplit(' ', 1)[0].rstrip(',;:.') + '…'

    def about(b: Book) -> dict:
        return {'book': b.title, 'author': b.author, 'when': when(b), 'desc': blurb(b.description)}

    by_key = {b.key: b for e in now + done for b in ([e.book] if isinstance(e, Single) else e.members)}
    wall = []
    for e in now + done:
        # the wall marks where each year starts; books being read get their own "Currently Reading" marker
        year = 'Currently Reading' if e.reading else e.anchor.year
        if isinstance(e, Single):
            b = e.book
            wall.append({'id': f'b-{b.key}', 'title': b.title, 'keys': [b.key], 'reading': e.reading, 'year': year,
                         'genre': genre_label(e.genre), **about(b)})
        else:
            # every book of the series you've read, whenever (SINCE only decides which series show up),
            # the latest (or the one being read) on top; past WALL_FAN_MAX the oldest drop off
            fan = [b for b in e.done + e.current[:1] if b.cover_url]
            read = [b.key for b in fan[-WALL_FAN_MAX:]]
            # always show at least the next book (one past the latest read); short fans fill to WALL_STACK
            ahead = [b.key for b in e.ahead if b.cover_url][:max(1, min(3, WALL_STACK - len(read)))]
            if FAN_ALL:
                read = [b.key for b in e.done + e.current if b.cover_url]
                ahead = [b.key for b in e.ahead if b.cover_url]
            wall.append({'id': series_id(e), 'title': f'{e.name}: {e.current[0].title}', 'series': e.name,
                         'count': f'{e.read_count}/{e.total}', 'keys': read, 'ahead': ahead, 'reading': e.reading,
                         'year': year, 'genre': genre_label(e.genre), **about(e.current[0]),
                         # per-cover details, so the hover card can follow the mouse across the fan
                         'books': {k: about(by_key[k]) for k in read}
                                  | {k: {**about(by_key[k]), 'when': 'Up next' if i == 0 else 'Not read yet'}
                                     for i, k in enumerate(ahead)}})
    return {'url': '/reading/', 'years': {str(y): n for y, n in per_year.items()},
            'storygraph': {'user': STORYGRAPH_USER, 'url': STORYGRAPH_URL}, 'wall': wall}


# ---------------------------------------------------------------- run
def run(vault: Path, dry_run=False, force=False, build=True, log=print) -> int:
    if not vault.is_dir():
        raise BookError(f'vault not found: {vault} (use --vault or $OBSIDIAN_VAULT)')
    home = Path.home()
    shown_vault = f'~/{vault.relative_to(home)}' if vault.is_relative_to(home) else str(vault)
    log(f'Vault {shown_vault}')
    books = load_books(vault, log)
    hide = sum('hide' in b.tags for b in books)
    dnf = sum('dnf' in b.tags and 'hide' not in b.tags for b in books)
    log(f'  {len(books)} book notes ({hide} tagged #hide, {dnf} #dnf: left out)')
    series = load_series(vault, books, log)
    skipped = ', '.join(sorted(n.title() for n in SKIP_TRACKS))
    log(f'  {len(series)} series from {PLAN_FILE}' + (f' (not grouped: {skipped})' if skipped else ''))
    now, done, per_year = build_entries(books, series)

    entries = now + done
    groups = [e for e in entries if isinstance(e, Series)]
    finished = sum(per_year.values())
    reading = sum(1 for b in books if b.reading and not b.hidden)
    log(f'Since {SINCE:%Y}: {finished} finished, {reading} reading -> {len(entries)} entries '
        f'({len(groups)} series, {len(entries) - len(groups)} single)')
    log('  ' + ' · '.join(f'{y}: {plural(n, "book")}' for y, n in per_year.items()))
    for g in groups:
        recent = sum(1 for b in g.members if b.in_window and b.read)
        where = 'reading now' if g.reading else f'{MONTHS[g.anchor.month - 1][:3]} {g.anchor.year}'
        log(f'  {g.name}: {g.read_count}/{g.total}, {recent} since {SINCE:%Y}, filed under {where}')

    if dry_run:
        def line(e):
            if isinstance(e, Single):
                return f'  {e.book.completed or "reading"!s:>10}  {e.book.title}'
            cur = ', '.join(b.title for b in e.current)
            return (f'  {e.anchor or "reading"!s:>10}  [{e.name}] {e.read_count}/{e.total}  '
                    f'done {len(e.done)} · now {cur} · ahead {len(e.ahead)}')
        log(f'{len(books)} book notes, {len(series)} series tracks. Per year: {per_year}')
        log('Reading now:')
        for e in now:
            log(line(e))
        log('Finished:')
        for e in done:
            log(line(e))
        return 0

    covers = Covers()
    shown = list(dict.fromkeys(shown_books(now, done)))   # unique, in page order
    todo = [b for b in shown if b.cover_url and (force or not covers.fresh(b))]
    no_url = [b for b in shown if not b.cover_url]
    log(f'Covers: {len(shown)} on the page, {len(shown) - len(todo) - len(no_url)} up to date'
        + (f', downloading {len(todo)}' if todo else ''))
    failed = 0
    for n, b in enumerate(todo, 1):
        log(f'  [{n}/{len(todo)}] {b.title}')
        failed += not covers.fetch(b, lambda m: log('    ' + m.strip()) if m.lstrip().startswith('!') else None)
    for b in no_url:
        log(f'  ! no cover URL in the note: {b.title}')
    keep = {b.key for b in shown if b.cover_url and b.key in covers}
    removed = covers.prune(keep, lambda m: log('  ' + m.strip()))
    covers.save()
    if failed or removed or no_url:
        log(f'  {failed} failed, {len(no_url)} without a URL, {removed} removed')

    def version(f: Path) -> str:
        return hashlib.sha256(f.read_bytes()).hexdigest()[:8] if f.exists() else '0'
    page = Page(covers).render(now, done, per_year, version(CSS_FILE), version(JS_FILE))
    PAGE_DIR.mkdir(exist_ok=True)
    PAGE_FILE.write_text(page, encoding='utf-8', newline='\n')
    reading_now, recent = share_books(now, done)
    card = share_image(reading_now, recent, covers)
    if card and (not SHARE_IMAGE.exists() or SHARE_IMAGE.read_bytes() != card):
        SHARE_IMAGE.write_bytes(card)
    data = summary(now, done, per_year)
    data['share'] = share_meta(reading_now, finished, version(SHARE_IMAGE))
    SUMMARY_FILE.parent.mkdir(exist_ok=True)
    SUMMARY_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    log(f'Wrote {PAGE_FILE.relative_to(ROOT)}, {SUMMARY_FILE.relative_to(ROOT)} and share card '
        f'{SHARE_IMAGE.relative_to(ROOT)} ({len(reading_now)} reading now, {len(recent)} recent behind)')

    if build:
        import portfolio
        changed = portfolio.build(portfolio.Store(portfolio.DATA_FILE))
        log('Rebuilt the homepage (_layouts/home.html)' if changed else 'Homepage already up to date')
    return 0


def main(argv=None):
    global SINCE
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--vault', type=Path, default=DEFAULT_VAULT)
    p.add_argument('--since', type=int, metavar='YEAR', help=f'first year to show (default {SINCE.year})')
    p.add_argument('--dry-run', action='store_true', help='print the grouped list; write nothing')
    p.add_argument('--force-covers', action='store_true', help='re-download and re-encode every cover')
    p.add_argument('--no-build', action='store_true', help='do not rebuild the homepage')
    a = p.parse_args(argv)
    if a.since:
        SINCE = dt.date(a.since, 1, 1)
    try:
        return run(a.vault.expanduser(), a.dry_run, a.force_covers, not a.no_build)
    except (BookError, images.ImageError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
