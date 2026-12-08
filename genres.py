#!/usr/bin/env python3
"""Fill in or correct the genre tags of the books on the reading wall.

books.py files each book under its first tag that is a known genre (GENRES in books.py:
fantasy, horror, sci-fi...). Tags like book, read, fiction or a series tag are ignored.
This walks the wall's entries (a series counts once and is tagged on every book in it),
asks for a genre, and writes it into each note's frontmatter tags in the Obsidian vault.

The chosen genre goes in ahead of any other genre tag the note has, so it becomes the one
that counts; the others stay (a book can be horror and sci-fi). Nothing else in the note
is touched.

  python genres.py               entries with a book missing a genre
  python genres.py --all         every entry, to correct one
  python genres.py expanse       only entries whose title or series contains "expanse"
  python genres.py --list        show every entry's genre; change nothing
  python genres.py --dry-run     ask, but only print what would change

At the prompt: a number or a genre name, Enter to take the suggestion (when there is one),
s to skip, q to stop. A new name is offered as a new genre (added to GENRES in books.py).
Run books.py afterwards to rebuild the wall.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import books

BOOKS_PY = Path(books.__file__)


# ---------------------------------------------------------------- frontmatter edit
def _clean(t: str) -> str:
    return t.strip().strip('\'"').lstrip('#').lower()


def _place(items: list[str], genre: str, genres) -> list[str]:
    """genre moved/inserted just before the first other genre tag (or at the end)."""
    items = [t for t in items if _clean(t) != genre]
    at = next((i for i, t in enumerate(items) if _clean(t) in genres), len(items))
    return items[:at] + [genre] + items[at:]


def with_genre(src: str, genre: str, genres) -> str | None:
    """The note with genre as its first genre tag, or None when it has no frontmatter."""
    m = books.FM_RE.match(src)
    if not m:
        return None
    nl = '\r\n' if '\r\n' in m.group(1) else '\n'
    lines = m.group(1).split(nl)
    i = next((n for n, l in enumerate(lines) if re.match(r'tags\s*:', l)), None)
    if i is None:                                   # no tags field: add one
        lines += ['tags:', f'- {genre}']
    else:
        value = lines[i].split(':', 1)[1].strip()
        if not value:                               # block list: "- tag" lines below
            j = i + 1
            while j < len(lines) and re.match(r'\s*-\s', lines[j] + ' '):
                j += 1
            items = lines[i + 1:j]
            indent = re.match(r'(\s*)-', items[0])[1] if items else ''
            values = [re.sub(r'^\s*-\s*', '', l) for l in items]
            raw = dict(zip(values, items))          # keep untouched lines exactly as they were
            lines[i + 1:j] = [raw.get(v, f'{indent}- {v}') for v in _place(values, genre, genres)]
        elif value.startswith('['):                 # flow list: [a, b]
            values = [v.strip() for v in value.strip('[]').split(',') if v.strip()]
            lines[i] = f'tags: [{", ".join(_place(values, genre, genres))}]'
        else:                                       # one string: "a b" or "a, b"
            sep = ', ' if ',' in value else ' '
            values = [v for v in re.split(r'[,\s]+', value) if v]
            lines[i] = f'tags: {sep.join(_place(values, genre, genres))}'
    start = src.index(m.group(1))
    return src[:start] + nl.join(lines) + src[start + len(m.group(1)):]


def set_genre(book: books.Book, genre: str, genres, dry_run: bool) -> bool:
    src = book.path.read_text(encoding='utf-8')
    out = with_genre(src, genre, genres)
    if out is None:
        print(f'    ! no frontmatter, skipped: {book.path.name}')
        return False
    if out != src and not dry_run:
        book.path.write_bytes(out.encode('utf-8'))   # bytes, so line endings stay as they were
    book.tag_list = _place(book.tag_list, genre, genres)
    book.tags = set(book.tag_list)
    return out != src


def add_known_genre(genre: str):
    """Append a new genre to GENRES in books.py, so the wall picks it up."""
    src = BOOKS_PY.read_text(encoding='utf-8')
    m = re.search(r'^GENRES = \(([^)]*)\)', src, re.M)
    if not m:
        print('    ! GENRES not found in books.py; add it by hand')
        return
    items = [v.strip() for v in m[1].split(',') if v.strip()] + [repr(genre)]
    BOOKS_PY.write_text(src[:m.start(1)] + ', '.join(items) + src[m.end(1):], encoding='utf-8')


# ---------------------------------------------------------------- walk
def describe(e) -> tuple[str, list[books.Book]]:
    if isinstance(e, books.Single):
        b = e.book
        return f'{b.title}' + (f' — {b.author}' if b.author else ''), [b]
    return f'{e.name} (series, {len(e.members)} books)', e.members


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('match', nargs='?', help='only entries whose title or series contains this')
    p.add_argument('--all', action='store_true', help='every entry, not only those missing a genre')
    p.add_argument('--list', action='store_true', help='show each entry and its genre; change nothing')
    p.add_argument('--dry-run', action='store_true', help='ask, but write nothing')
    p.add_argument('--vault', type=Path, default=books.DEFAULT_VAULT)
    p.add_argument('--since', type=int, metavar='YEAR', help='first year on the wall (default: books.py SINCE)')
    a = p.parse_args(argv)
    if a.since:
        books.SINCE = books.dt.date(a.since, 1, 1)
    vault = a.vault.expanduser()
    if not vault.is_dir():
        print(f'error: vault not found: {vault}', file=sys.stderr)
        return 1

    quiet = lambda m: None
    all_books = books.load_books(vault, quiet)
    now, done, _ = books.build_entries(all_books, books.load_series(vault, all_books, quiet))
    entries = now + done   # wall order: reading now, then newest first
    if a.match:
        q = a.match.lower()
        entries = [e for e in entries if q in describe(e)[0].lower()
                   or any(q in b.title.lower() for b in describe(e)[1])]

    genres = list(books.GENRES)
    def counts():
        c = Counter(b.genre for b in all_books if b.genre)
        return '  '.join(f'{n}) {g} ({c[g]})' for n, g in enumerate(genres, 1))

    if a.list:
        for e in entries:
            name, members = describe(e)
            spread = Counter(b.genre or '—' for b in members)
            print(f'  {books.genre_label(e.genre) or "—":<10} {name}'
                  + (f'   [{", ".join(f"{g} {n}" for g, n in spread.items())}]' if len(members) > 1 else ''))
        return 0

    todo = entries if a.all else [e for e in entries if any(not b.genre for b in describe(e)[1])]
    if not todo:
        print('Every entry on the wall has a genre.' + ('' if a.all else ' (--all to go through them anyway)'))
        return 0
    print(f'{len(todo)} of {len(entries)} wall entries' + ('' if a.all else ' missing a genre')
          + (' (dry run: nothing is written)' if a.dry_run else ''))
    changed = 0
    for n, e in enumerate(todo, 1):
        name, members = describe(e)
        have = Counter(b.genre for b in members if b.genre)
        suggest = have.most_common(1)[0][0] if have else ''
        print(f'\n[{n}/{len(todo)}] {name}')
        if len(members) > 1:
            missing = sum(not b.genre for b in members)
            print('    ' + ', '.join(f'{g} {c}' for g, c in have.most_common()) + (', ' if have else '')
                  + f'{missing} without')
        else:
            print(f'    genre: {members[0].genre or "none"}   tags: {" ".join(members[0].tag_list)}')
        print('    ' + counts())
        while True:
            hint = f'Enter = {suggest}, ' if suggest else ''
            ans = input(f'    genre ({hint}s skip, q quit): ').strip().lower()
            if ans == 'q':
                print(f'\n{changed} notes changed.' + (' Run books.py to rebuild the wall.' if changed and not a.dry_run else ''))
                return 0
            if ans == 's' or (not ans and not suggest):
                genre = ''
                break
            genre = suggest if not ans else genres[int(ans) - 1] if ans.isdigit() and 0 < int(ans) <= len(genres) else ans
            if not re.fullmatch(r'[a-z0-9][a-z0-9/-]*', genre):
                print('    ! a tag is lowercase letters, digits and dashes')
                continue
            if genre not in genres:
                if input(f'    "{genre}" is new: add it as a genre? [y/N] ').strip().lower() != 'y':
                    continue
                genres.append(genre)
                if not a.dry_run:
                    add_known_genre(genre)
            break
        if not genre:
            continue
        for b in members:
            if set_genre(b, genre, genres, a.dry_run):
                changed += 1
                print(f'    {"would set" if a.dry_run else "set"} {genre}: {b.path.name}')
    print(f'\n{changed} notes {"would change" if a.dry_run else "changed"}.'
          + (' Run books.py to rebuild the wall.' if changed and not a.dry_run else ''))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print()
        sys.exit(130)
