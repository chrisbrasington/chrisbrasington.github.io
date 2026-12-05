#!/usr/bin/env python3
"""Cache-bust the page's own CSS and JS by stamping a content hash into their URLs.

    projects.css  ->  projects.css?v=1a2b3c4d
    site.js       ->  site.js?v=5e6f7a8b

The hash comes from each file's contents, so it changes only when the file does.
Cloudflare and browsers cache these files for hours; a new URL makes them fetch
the new copy right away.

portfolio.py runs this on every build. The deploy workflow runs it too, so a
hand edit to site.js or projects.css is busted even if nobody rebuilt the page.

    python stamp_assets.py            # stamp the homepage (_layouts/home.html) in place
    python stamp_assets.py --check    # exit 1 if the homepage is out of date
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGES = [ROOT / '_layouts' / 'home.html']   # the homepage template
ASSETS = ['projects.css', 'site.js']   # local files, relative to ROOT


def version(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:8]


def stamp(src: str, root: Path = ROOT) -> str:
    """Return src with every href/src pointing at an asset carrying its current ?v= hash."""
    for name in ASSETS:
        v = version(root / name)
        # matches href="projects.css", src="./site.js?v=old", etc.
        pattern = re.compile(r'((?:href|src)=")((?:\./)?' + re.escape(name) + r')(?:\?v=[0-9a-f]*)?(")')
        src = pattern.sub(lambda m: f'{m[1]}{m[2]}?v={v}{m[3]}', src)
    return src


def main(argv=None) -> int:
    check = '--check' in (sys.argv[1:] if argv is None else argv)
    stale = []
    for page in PAGES:
        src = page.read_text(encoding='utf-8')
        new = stamp(src)
        if new == src:
            continue
        stale.append(page.name)
        if not check:
            page.write_text(new, encoding='utf-8', newline='\n')
    if check:
        print(f'out of date: {", ".join(stale)}' if stale else 'asset versions up to date')
        return 1 if stale else 0
    print(f'stamped: {", ".join(stale)}' if stale else 'asset versions already up to date')
    return 0


if __name__ == '__main__':
    sys.exit(main())
