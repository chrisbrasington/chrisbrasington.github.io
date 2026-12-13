"""Interactive menus for portfolio.py.

Run `python portfolio.py` with no arguments. Pick a group, then a tab, then a card or a
field to edit. Every change is saved to portfolio.json and the homepage is rebuilt right away.
The menus call the same functions as the CLI commands, so the rules and errors are the same.
"""
from __future__ import annotations

import importlib
import os
import re
import subprocess
import tempfile
import textwrap
from types import SimpleNamespace as NS

import images
import portfolio as P

WIDTH = 72


class Quit(Exception):
    pass


# ---------------------------------------------------------------- terminal helpers
def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        raise Quit


def short(value, width=WIDTH - 24) -> str:
    if value in (None, '', []):
        return '-'
    s = ', '.join(value) if isinstance(value, list) else str(value)
    s = ' '.join(s.split())
    return s if len(s) <= width else s[:width - 3] + '...'


def header(title: str):
    print('\n' + '=' * WIDTH)
    print(title)
    print('=' * WIDTH)


def hidden(item) -> str:
    return '' if item.get('visible', True) else '  [hidden]'


def pick_number(raw: str, count: int, prefix: str = '') -> int | None:
    """'3' -> 2 (0-based) when 1..count; with a prefix, 'c3' -> 2."""
    if prefix:
        if not raw.startswith(prefix):
            return None
        raw = raw[len(prefix):]
    return int(raw) - 1 if raw.isdigit() and 1 <= int(raw) <= count else None


def open_in_editor(text: str) -> str | None:
    editor = os.environ.get('EDITOR') or ('notepad' if os.name == 'nt' else 'nano')
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf-8') as f:
        f.write(text)
        path = f.name
    try:
        subprocess.run([*editor.split(), path], check=False)
        with open(path, encoding='utf-8') as f:
            return ' '.join(f.read().split())   # descriptions are one paragraph
    except OSError as e:
        print(f'  ! could not start editor "{editor}": {e}')
        return None
    finally:
        os.unlink(path)


# ---------------------------------------------------------------- live code reload
# A long-running editor session must never rebuild the page with stale code, so if
# portfolio.py or images.py changed on disk since they were loaded, reload them first.
def _mtimes():
    return {m: os.path.getmtime(m.__file__) for m in (images, P)}


_loaded = _mtimes()


def reload_if_changed() -> bool:
    global _loaded
    now = _mtimes()
    if now == _loaded:
        return False
    importlib.reload(images)   # portfolio imports images, so reload it first
    importlib.reload(P)
    _loaded = _mtimes()
    print('  (portfolio.py / images.py changed on disk; reloaded)')
    return True


# ---------------------------------------------------------------- menus
class Menu:
    def __init__(self):
        self.store = P.Store(P.DATA_FILE)

    def run(self):
        print('Portfolio editor. Changes save and rebuild the homepage immediately. Ctrl+C quits.')
        try:
            self.main_menu()
        except Quit:
            pass
        print('Bye.')

    # every change goes through here: run the CLI command, save, rebuild
    def apply(self, fn, **kw) -> bool:
        if reload_if_changed():
            fn = getattr(P, fn.__name__, fn)   # use the freshly loaded command
        try:
            msg = fn(self.store, NS(**kw))
        except P.PortfolioError as e:
            print(f'  ! {e}')
            self.store = P.Store(P.DATA_FILE)   # drop any half-applied change
            return False
        self.store.save()
        P.build(self.store)
        print(f'  + {msg}')
        return True

    def confirm(self, what: str) -> bool:
        return ask(f'  Delete {what}? This cannot be undone. Type "yes": ').lower() == 'yes'

    # -------------------------------------------- level 1: groups
    def main_menu(self):
        while True:
            groups = self.store.groups
            header('Groups')
            for i, g in enumerate(groups, 1):
                n = len(g['tabs'])
                print(f'  {i:>2}) {g["title"]}  ({n} tab{"s" * (n != 1)}){hidden(g)}')
            intro = self.store.data.get('site', {}).get('intro')
            print(f'\n  s) site intro: {short(intro, WIDTH - 20)}')
            print('  n) new group   m) reorder groups   q) quit')
            raw = ask('> ').lower()
            if raw == 'q':
                raise Quit
            if raw == 's':
                self.edit_field('site', 'site', self.store.data.setdefault('site', {}), 'intro')
                continue
            if raw == 'n':
                self.new_item('group', parent=None)
                continue
            if raw == 'm':
                self.reorder_groups()
                continue
            i = pick_number(raw, len(groups))
            if i is not None:
                self.group_menu(groups[i]['id'])

    # -------------------------------------------- level 2: one group
    def group_menu(self, gid: str):
        while True:
            try:
                g, siblings = self.store.find('group', gid)
            except P.PortfolioError:
                return
            header(f'Group: {g["title"]}  [{gid}]{hidden(g)}')
            for i, t in enumerate(g['tabs'], 1):
                print(f'  {i:>2}) {t["name"]}{hidden(t)}')
            if not g['tabs']:
                print('  (no tabs yet)')
            vis = 'hide' if g.get('visible', True) else 'show'
            shape = P.group_shape(g)
            shape_opt = {'split': '   c) combine into cards', 'combined': '   c) split into separate tabs'}.get(shape, '')
            print(f'\n  t) edit title   v) {vis}{shape_opt}   n) new tab   a) move all tabs to...\n'
                  f'  m) move group   d) delete   b) back')
            raw = ask('> ').lower()
            if raw == 'b':
                return
            if raw == 't':
                self.edit_field('group', gid, g, 'title')
            elif raw == 'v':
                self.toggle('group', gid, g)
            elif raw == 'a' and g['tabs']:
                if self.move_all(gid, g):
                    return
            elif raw == 'c' and shape == 'split':
                self.apply(P.cmd_combine, ref=gid, name=None)
            elif raw == 'c' and shape == 'combined':
                self.apply(P.cmd_split, ref=gid)
            elif raw == 'n':
                self.new_item('tab', parent=gid)
            elif raw == 'm':
                self.move('group', gid, siblings)
            elif raw == 'd':
                if self.confirm(f'group "{g["title"]}" and its {len(g["tabs"])} tab(s)'):
                    if self.apply(P.cmd_rm, kind='group', ref=gid, force=True):
                        return
            else:
                i = pick_number(raw, len(g['tabs']))
                if i is not None:
                    self.tab_menu(g['tabs'][i]['id'])

    # -------------------------------------------- level 3: one tab
    def tab_menu(self, tid: str):
        fields = list(P.FIELDS['tab'])
        while True:
            try:
                t, siblings = self.store.find('tab', tid)
            except P.PortfolioError:
                return
            header(f'Tab: {t["name"]}  [{tid}]{hidden(t)}')
            for i, f in enumerate(fields, 1):
                print(f'  {i:>2}) {f:<13} {short(t.get(f))}')
            cards = t.get('cards', [])
            if cards:
                print('\n  Cards:')
                for i, c in enumerate(cards, 1):
                    print(f'  c{i}) {c["title"]}{hidden(c)}')
            shots = t.get('shots', [])
            print(f'\n  Screenshots: {len(shots)}' + ('  (not shown while the tab has cards)' if cards and shots else ''))
            vis = 'hide' if t.get('visible', True) else 'show'
            print(f'\n  i) screenshots   n) new card   v) {vis}   m) move   g) move to group   d) delete   b) back')
            raw = ask('> ').lower()
            if raw == 'b':
                return
            if raw == 'i':
                self.shots_menu(tid)
            elif raw == 'n':
                self.new_item('card', parent=tid)
            elif raw == 'v':
                self.toggle('tab', tid, t)
            elif raw == 'm':
                self.move('tab', tid, siblings)
            elif raw == 'g':
                gid = self.pick_group('Move to which group?')
                if gid:
                    self.apply(P.cmd_move, kind='tab', ref=tid, into=gid, to=None,
                               up=False, down=False, first=False, last=True)
            elif raw == 'd':
                if self.confirm(f'tab "{t["name"]}"'):
                    if self.apply(P.cmd_rm, kind='tab', ref=tid, force=True):
                        return
            elif (i := pick_number(raw, len(cards), 'c')) is not None:
                self.card_menu(tid, cards[i]['id'])
            elif (i := pick_number(raw, len(fields))) is not None:
                self.edit_field('tab', tid, t, fields[i])

    # -------------------------------------------- level 4: one card
    def card_menu(self, tid: str, cid: str):
        fields = list(P.FIELDS['card'])
        ref = f'{tid}/{cid}'
        while True:
            try:
                c, siblings = self.store.find('card', ref)
            except P.PortfolioError:
                return
            header(f'Card: {c["title"]}  [{ref}]{hidden(c)}')
            for i, f in enumerate(fields, 1):
                print(f'  {i:>2}) {f:<10} {short(c.get(f))}')
            vis = 'hide' if c.get('visible', True) else 'show'
            print(f'\n  v) {vis}   m) move   t) move to another tab   d) delete   b) back')
            raw = ask('> ').lower()
            if raw == 'b':
                return
            if raw == 'v':
                self.toggle('card', ref, c)
            elif raw == 'm':
                self.move('card', ref, siblings)
            elif raw == 't':
                target = self.pick_tab('Move to which tab?')
                if target and self.apply(P.cmd_move, kind='card', ref=ref, into=target, to=None,
                                         up=False, down=False, first=False, last=True):
                    return
            elif raw == 'd':
                if self.confirm(f'card "{c["title"]}"'):
                    if self.apply(P.cmd_rm, kind='card', ref=ref, force=False):
                        return
            elif (i := pick_number(raw, len(fields))) is not None:
                self.edit_field('card', ref, c, fields[i])

    # -------------------------------------------- screenshots of a tab
    def shots_menu(self, tid: str):
        while True:
            t, _ = self.store.find('tab', tid)
            shots = t.get('shots', [])
            header(f'Screenshots: {t["name"]}')
            for i, s in enumerate(shots, 1):
                print(f'  {i:>2}) {s["src"]:<28} {short(s.get("alt"), WIDTH - 36)}')
            if not shots:
                print('  (none)')
            print('\n  a) add   r) remove   m) move   t) alt text   s) size   f) fit   b) back')
            raw = ask('> ').lower()
            if raw == 'b':
                return
            if raw == 'a':
                src = ask('  Image file path or processed name (e.g. ./assets/shots/new.png): ')
                if src:
                    alt = ask('  Alt text (describe the image): ')
                    self.apply(P.cmd_image, action='add', tab=tid, src=src, alt=alt, at=None)
            elif raw in ('r', 'm', 't', 's', 'f') and shots:
                n = pick_number(ask(f'  Which image (1-{len(shots)})? '), len(shots))
                if n is None:
                    continue
                if raw == 'r':
                    self.apply(P.cmd_image, action='rm', tab=tid, index=n + 1)
                elif raw == 'm':
                    to = pick_number(ask(f'  New position (1-{len(shots)}): '), len(shots))
                    if to is not None:
                        self.apply(P.cmd_image, action='move', tab=tid, index=n + 1, to=to + 1)
                elif raw in ('s', 'f'):
                    key = 'size' if raw == 's' else 'fit'
                    choices = P.SHOT_OPTIONS[key]
                    print(f'  Current: {shots[n].get(key, choices[0])}')
                    val = ask(f'  New {key} ({"/".join(choices)}): ').lower()
                    if val:
                        self.apply(P.cmd_image, action=key, tab=tid, index=n + 1, value=val)
                else:
                    print(f'  Current: {shots[n].get("alt") or "-"}')
                    alt = ask('  New alt text: ')
                    if alt:
                        self.apply(P.cmd_image, action='alt', tab=tid, index=n + 1, alt=alt)

    # -------------------------------------------- shared actions
    def edit_field(self, kind: str, ref: str, item: dict, field: str):
        spec = P.FIELDS[kind][field]
        current = item.get(field)
        shown = ', '.join(current) if isinstance(current, list) else (current or '')
        print(f'\n  {field} now:')
        print(textwrap.indent(textwrap.fill(shown or '-', WIDTH - 4), '    '))
        if isinstance(spec, tuple):
            for i, opt in enumerate(spec, 1):
                print(f'  {i}) {opt}')
            i = pick_number(ask('  Choose (Enter = keep): '), len(spec))
            if i is not None:
                self.apply(P.cmd_set, kind=kind, ref=ref, fields=[f'{field}={spec[i]}'])
            return
        hint = 'Enter = keep, "-" = clear'
        if spec is list:
            hint += ', separate items with commas'
        if field in ('desc', 'intro'):
            hint += ', "e" = open in editor'
        if field == 'image':
            hint += ', a file path is processed to WebP'
        value = ask(f'  New value ({hint}):\n  > ')
        if value == '':
            return
        if value == '-':
            value = ''
        elif value.lower() == 'e' and field in ('desc', 'intro'):
            value = open_in_editor(shown)
            if value is None or value == shown:
                print('  (unchanged)')
                return
        self.apply(P.cmd_set, kind=kind, ref=ref, fields=[f'{field}={value}'])

    def toggle(self, kind: str, ref: str, item: dict):
        self.apply(lambda s, a: P.cmd_visibility(s, a, not item.get('visible', True)), kind=kind, ref=ref)

    def move(self, kind: str, ref: str, siblings: list):
        n = len(siblings)
        raw = ask(f'  New position 1-{n} (or u = up, d = down): ').lower()
        pos = dict(to=None, up=raw == 'u', down=raw == 'd', first=False, last=False)
        if raw.isdigit() and 1 <= int(raw) <= n:
            pos['to'] = int(raw)
        elif raw not in ('u', 'd'):
            return
        self.apply(P.cmd_move, kind=kind, ref=ref, into=None, **pos)

    def reorder_groups(self):
        """Pick a group, then where it goes; repeat until done."""
        while True:
            groups = self.store.groups
            print('\n  Reorder groups:')
            for i, g in enumerate(groups, 1):
                print(f'  {i:>2}) {g["title"]}{hidden(g)}')
            i = pick_number(ask(f'  Group to move (1-{len(groups)}, Enter = done): '), len(groups))
            if i is None:
                return
            to = pick_number(ask(f'  Move "{groups[i]["title"]}" to position (1-{len(groups)}): '), len(groups))
            if to is not None and to != i:
                self.apply(P.cmd_move, kind='group', ref=groups[i]['id'], into=None, to=to + 1,
                           up=False, down=False, first=False, last=False)

    def new_item(self, kind: str, parent: str | None):
        label = P.REQUIRED[kind]
        name = ask(f'  New {kind} {label} (Enter = cancel): ')
        if not name:
            return
        suggested = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
        ident = ask(f'  Id [{suggested}]: ') or suggested
        ref = ident if parent is None else f'{parent}/{ident}'
        if self.apply(P.cmd_add, kind=kind, ref=ref, fields=[f'{label}={name}'], at=None, hidden=False):
            print('  Fill in the rest from its menu.')
            if kind == 'group':
                self.group_menu(ident)
            elif kind == 'tab':
                self.tab_menu(ident)
            else:
                self.card_menu(parent, ident)

    def move_all(self, gid: str, g: dict) -> bool:
        """Move every tab to another or a new group. Returns True if this group was then deleted."""
        others = [x for x in self.store.groups if x['id'] != gid]
        print(f'\n  Move all {len(g["tabs"])} tab(s) from "{g["title"]}" to:')
        for i, x in enumerate(others, 1):
            print(f'  {i:>2}) {x["title"]}{hidden(x)}')
        print('   n) a new group')
        raw = ask('  > ').lower()
        if raw == 'n':
            title = ask('  New group title (Enter = cancel): ')
            if not title:
                return False
            suggested = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
            ident = ask(f'  Id [{suggested}]: ') or suggested
            ok = self.apply(P.cmd_move_all, ref=gid, into=None, new=ident, title=title)
        else:
            i = pick_number(raw, len(others))
            if i is None:
                return False
            ok = self.apply(P.cmd_move_all, ref=gid, into=others[i]['id'], new=None, title=None)
        if ok and ask(f'  Delete the now-empty group "{g["title"]}"? (y/N): ').lower() == 'y':
            return self.apply(P.cmd_rm, kind='group', ref=gid, force=False)
        return False

    def pick_group(self, prompt: str) -> str | None:
        groups = self.store.groups
        print(f'\n  {prompt}')
        for i, g in enumerate(groups, 1):
            print(f'  {i:>2}) {g["title"]}{hidden(g)}')
        i = pick_number(ask('  > '), len(groups))
        return groups[i]['id'] if i is not None else None

    def pick_tab(self, prompt: str) -> str | None:
        tabs = [t for g in self.store.groups for t in g['tabs']]
        print(f'\n  {prompt}')
        for i, t in enumerate(tabs, 1):
            print(f'  {i:>2}) {t["name"]}{hidden(t)}')
        i = pick_number(ask('  > '), len(tabs))
        return tabs[i]['id'] if i is not None else None


def run():
    Menu().run()
