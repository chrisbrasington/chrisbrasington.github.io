#!/usr/bin/env python3
"""Pre-process portfolio images into responsive WebP sets.

  assets/shots/      drop new source images here (videos stay here too)
  assets/img/        generated WebP variants + manifest.json (served by the site)
  assets/originals/  originals after processing (never referenced by the site)

Each image becomes NAME-400.webp, NAME-800.webp, NAME-1200.webp, NAME-1800.webp
(never wider than the original). portfolio.json refers to images by NAME; the page
gets srcset/sizes so each browser downloads only the width it needs.

Commands
  python images.py status                 what is unprocessed, unused, missing; size savings
  python images.py process                process everything in assets/shots
  python images.py process path/to/a.png  process specific files (any folder)
  python images.py prune [--dry-run]      delete processed images/videos nothing uses
  python images.py rebuild [NAME ...]     re-encode from originals (after changing the settings below)

process and rebuild update portfolio.json references and rebuild the homepage.
Needs Pillow:  pip install Pillow
"""
from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / 'assets' / 'shots'
OUT_DIR = ROOT / 'assets' / 'img'
ORIG_DIR = ROOT / 'assets' / 'originals'
MANIFEST_FILE = OUT_DIR / 'manifest.json'

WIDTHS = (400, 800, 1200, 1800)   # variant widths; the largest also caps "full size"
CAP_SLACK = 1.15                  # keep native width if within 15% of the cap (avoids a soft near-1:1 resample)
FALLBACK_WIDTH = 800              # src= for browsers without srcset support
QUALITY_PHOTO = 75                # lossy quality for photos (JPEG sources) (85 made busy photos like manga4 ~40% bigger for no visible gain)
QUALITY_GRAPHIC = 90              # lossy quality for screenshots/graphics when lossless is too big
LOSSLESS_MAX_RATIO = 1.6          # graphics stay lossless (crisp text) unless that is >1.6x the lossy size
SHARPEN = (0.6, 70, 2)            # UnsharpMask(radius, percent, threshold) after shrinking; None to disable
VIDEO_EXT = ('.webm', '.mp4', '.mov')


class ImageError(Exception):
    pass


# ---------------------------------------------------------------- manifest
class Manifest:
    """Read side: what variants exist for each image name. Used by the page renderer."""

    def __init__(self, path: Path = MANIFEST_FILE):
        self.path = path
        self.entries: dict = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}

    def __contains__(self, key):
        return key in self.entries

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ordered = dict(sorted(self.entries.items()))
        self.path.write_text(json.dumps(ordered, indent=2) + '\n', encoding='utf-8')

    @staticmethod
    def url(key, width):
        return f'./assets/img/{key}-{width}.webp'

    def attrs(self, key) -> dict:
        """src, srcset, width and height for an <img>."""
        e = self.entries[key]
        widths = e['widths']
        fallback = max([w for w in widths if w <= FALLBACK_WIDTH] or [widths[0]])
        return {
            'src': self.url(key, fallback),
            'srcset': ', '.join(f'{self.url(key, w)} {w}w' for w in widths),
            'width': e['width'], 'height': e['height'],
        }


# ---------------------------------------------------------------- encoding
def require_pillow():
    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        raise ImageError('Pillow is not installed: pip install Pillow')


def is_raster(path: Path) -> bool:
    if path.suffix.lower() in VIDEO_EXT or not path.is_file():
        return False
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'image'


def choose_key(path: Path, manifest: Manifest) -> str:
    """Name = file stem; add the extension if another source already took that name."""
    key = slug(path.stem)
    existing = manifest.entries.get(key)
    if existing and existing['source'] != path.name:
        key = slug(f'{path.stem}-{path.suffix.lstrip(".")}')
    return key


def widths_for(original_width: int) -> list[int]:
    top = original_width if original_width <= WIDTHS[-1] * CAP_SLACK else WIDTHS[-1]
    # skip steps within 10% of the top size; they'd be near-duplicates
    return sorted({w for w in WIDTHS if w <= top * .9} | {top})


def shrink(img, size):
    """High-quality downscale plus a light unsharp mask to restore edge contrast lost in resampling."""
    from PIL import Image, ImageFilter
    out = img.resize(size, Image.LANCZOS, reducing_gap=3.0)
    return out.filter(ImageFilter.UnsharpMask(*SHARPEN)) if SHARPEN else out


def save_still(img, out: Path, graphic: bool) -> str:
    """Photos: lossy. Graphics/screenshots: lossless when it isn't much bigger, so text stays sharp."""
    if not graphic:
        img.save(out, 'WEBP', quality=QUALITY_PHOTO, method=6)
        return 'lossy'
    lossy, lossless = io.BytesIO(), io.BytesIO()
    img.save(lossy, 'WEBP', quality=QUALITY_GRAPHIC, method=6)
    img.save(lossless, 'WEBP', lossless=True, quality=80, method=4)
    if lossless.tell() <= lossy.tell() * LOSSLESS_MAX_RATIO:
        out.write_bytes(lossless.getvalue())
        return 'lossless'
    out.write_bytes(lossy.getvalue())
    return 'lossy'


def encode(src: Path, key: str) -> dict:
    """Write KEY-<w>.webp variants and return the manifest entry."""
    from PIL import Image, ImageOps, ImageSequence
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob(f'{key}-*.webp'):
        if re.fullmatch(rf'{re.escape(key)}-\d+\.webp', old.name):
            old.unlink()

    with Image.open(src) as im:
        animated = getattr(im, 'is_animated', False)
        if animated:
            frames = [f.convert('RGBA') for f in ImageSequence.Iterator(im)]
            durations = [f.info.get('duration', im.info.get('duration', 100)) for f in ImageSequence.Iterator(im)]
            base_w, base_h = frames[0].size
        else:
            graphic = im.format != 'JPEG'
            im = ImageOps.exif_transpose(im)
            has_alpha = im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info)
            im = im.convert('RGBA' if has_alpha else 'RGB')
            if has_alpha and im.getchannel('A').getextrema()[0] == 255:
                im = im.convert('RGB')   # fully opaque: drop the useless alpha channel
            base_w, base_h = im.size

        widths = widths_for(base_w)
        modes = set()
        for w in widths:
            h = round(base_h * w / base_w)
            out = OUT_DIR / f'{key}-{w}.webp'
            if animated:
                scaled = [f.resize((w, h), Image.LANCZOS) for f in frames]
                scaled[0].save(out, 'WEBP', save_all=True, append_images=scaled[1:],
                               duration=durations, loop=0, quality=QUALITY_GRAPHIC, method=4)
                modes.add('animated')
            else:
                img = im if w == base_w else shrink(im, (w, h))
                modes.add(save_still(img, out, graphic))

    top = widths[-1]
    return {'source': src.name, 'width': top, 'height': round(base_h * top / base_w),
            'widths': widths, 'animated': animated, 'encoding': '/'.join(sorted(modes))}


def variant_bytes(key, entry) -> int:
    return sum((OUT_DIR / f'{key}-{w}.webp').stat().st_size for w in entry['widths']
               if (OUT_DIR / f'{key}-{w}.webp').exists())


# ---------------------------------------------------------------- operations
def process(paths: list[Path], keep_originals=False, dry_run=False, log=print) -> dict[Path, str]:
    """Encode images, move originals aside, record them. Returns {source path: name}."""
    require_pillow()
    manifest = Manifest()
    done = {}
    for path in paths:
        path = path.resolve()
        if not is_raster(path):
            log(f'skip   {path.name} (not an image)')
            continue
        key = choose_key(path, manifest)
        if dry_run:
            log(f'would  {path.name} -> {key}')
            done[path] = key
            continue
        before = path.stat().st_size
        entry = encode(path, key)
        manifest.entries[key] = entry
        largest = (OUT_DIR / f'{key}-{entry["widths"][-1]}.webp').stat().st_size
        log(f'done   {path.name} -> {key}  widths {entry["widths"]}  '
            f'{kb(before)} -> {kb(largest)} at full size')
        if not keep_originals and path.parent != ORIG_DIR:
            ORIG_DIR.mkdir(parents=True, exist_ok=True)
            target = ORIG_DIR / path.name
            if target.exists():
                target = ORIG_DIR / f'{key}{path.suffix}'
            shutil.move(str(path), target)
            entry['source'] = target.name
        done[path] = key
    if not dry_run:
        manifest.save()
    return done


def rebuild(keys: list[str], log=print):
    require_pillow()
    manifest = Manifest()
    for key in keys or list(manifest.entries):
        if key not in manifest:
            raise ImageError(f'no image named "{key}"')
        src = ORIG_DIR / manifest.entries[key]['source']
        if not src.exists():
            log(f'skip   {key}: original {src.name} not in assets/originals')
            continue
        manifest.entries[key] = encode(src, key)
        log(f'done   {key}  widths {manifest.entries[key]["widths"]}')
    manifest.save()


def find(value: str) -> tuple[str | None, Path | None]:
    """Resolve what a user typed to (processed name, None) or (None, source file).

    Accepts a processed name ("dmnswide"), a path, or a bare filename ("dmnswide.png"),
    which is looked up in the project root, assets/shots, assets/img, assets/originals,
    then anywhere under assets/. Returns (None, None) if nothing matches.
    """
    value = value.strip().strip('"\'')
    manifest = Manifest()
    if value in manifest:
        return value, None
    name = Path(value).name
    # already processed from a file with this name? reuse it instead of re-encoding
    for key, e in manifest.entries.items():
        if e['source'] == name and not (ROOT / value).is_file():
            return key, None
    candidates = [Path(value), ROOT / value, SRC_DIR / name, OUT_DIR / name, ORIG_DIR / name]
    for c in candidates:
        if c.is_file():
            return None, c.resolve()
    matches = [p for p in (ROOT / 'assets').rglob(name) if p.is_file()]
    if len(matches) == 1:
        return None, matches[0].resolve()
    if len(matches) > 1:
        raise ImageError(f'"{name}" matches several files: ' + ', '.join(str(m.relative_to(ROOT)) for m in matches)
                         + '. Type the path instead.')
    return None, None


def update_references(mapping: dict[Path, str]) -> int:
    """Point portfolio.json at processed image names instead of file paths."""
    import portfolio
    store = portfolio.Store(portfolio.DATA_FILE)
    by_path = {p.resolve(): k for p, k in mapping.items()}
    changed = 0

    def resolve(value):
        nonlocal changed
        if not isinstance(value, str) or '/' not in value:
            return value
        key = by_path.get((ROOT / value).resolve())
        if key:
            changed += 1
            return key
        return value

    for g in store.groups:
        for t in g['tabs']:
            for s in t.get('shots', []):
                s['src'] = resolve(s['src'])
            for c in t.get('cards', []):
                if 'image' in c:
                    c['image'] = resolve(c['image'])
    if changed:
        store.save()
    return changed


def references() -> dict[str, list[str]]:
    """{image value used in portfolio.json: [where]}"""
    import portfolio
    store = portfolio.Store(portfolio.DATA_FILE)
    refs: dict[str, list[str]] = {}
    for g in store.groups:
        for t in g['tabs']:
            for s in t.get('shots', []):
                refs.setdefault(s['src'], []).append(f'tab {t["id"]}')
            for c in t.get('cards', []):
                if c.get('image'):
                    refs.setdefault(c['image'], []).append(f'card {t["id"]}/{c["id"]}')
    return refs


def prune(dry_run=False, originals=False, log=print) -> int:
    """Delete served files nothing in portfolio.json uses (hidden projects count as used).

    Removes: WebP variants + manifest entries of unused images, stray .webp files in assets/img
    that aren't in the manifest, and unreferenced videos in assets/shots. Originals are kept
    unless originals=True, so an image can be re-processed later. Returns bytes freed."""
    manifest = Manifest()
    refs = set(references())
    doomed: list[Path] = []

    unused = sorted(k for k in manifest.entries if k not in refs)
    for key in unused:
        e = manifest.entries[key]
        doomed += [OUT_DIR / f'{key}-{w}.webp' for w in e['widths']]
        if originals:
            doomed.append(ORIG_DIR / e['source'])

    known = {f'{k}-{w}.webp' for k, e in manifest.entries.items() for w in e['widths']}
    doomed += [p for p in OUT_DIR.glob('*.webp') if p.name not in known]

    used_paths = {(ROOT / r).resolve() for r in refs if '/' in r}
    if SRC_DIR.exists():
        doomed += [p for p in SRC_DIR.iterdir()
                   if p.suffix.lower() in VIDEO_EXT and p.resolve() not in used_paths]

    doomed = sorted({p for p in doomed if p.exists()})
    freed = sum(p.stat().st_size for p in doomed)
    for p in doomed:
        log(f'{"would delete" if dry_run else "deleted"}  {p.relative_to(ROOT).as_posix()}')
        if not dry_run:
            p.unlink()
    if not dry_run and unused:
        for key in unused:
            del manifest.entries[key]
        manifest.save()
    log(f'\n{len(unused)} unused image(s), {len(doomed)} file(s), {kb(freed)} '
        f'{"would be freed" if dry_run else "freed"}'
        + ('' if originals else '  (originals kept in assets/originals; add --originals to delete them too)'))
    return freed


def kb(n: int) -> str:
    return f'{n / 1024:,.0f} KB' if n < 1024 ** 2 else f'{n / 1024 ** 2:,.1f} MB'


def status():
    require_pillow()
    manifest = Manifest()
    refs = references()
    pending = [p for p in sorted(SRC_DIR.iterdir()) if is_raster(p)] if SRC_DIR.exists() else []

    print(f'Processed images: {len(manifest.entries)}')
    if manifest.entries:
        orig = sum((ORIG_DIR / e['source']).stat().st_size for e in manifest.entries.values()
                   if (ORIG_DIR / e['source']).exists())
        typical = [OUT_DIR / f'{k}-{min(e["widths"], key=lambda w: abs(w - FALLBACK_WIDTH))}.webp'
                   for k, e in manifest.entries.items()]
        served = sum(p.stat().st_size for p in typical if p.exists())
        print(f'  originals {kb(orig)} -> typical download (~800px each) {kb(served)}')
        broken = [k for k, e in manifest.entries.items()
                  if any(not (OUT_DIR / f'{k}-{w}.webp').exists() for w in e['widths'])]
        if broken:
            print(f'  missing WebP files for: {", ".join(broken)}  (run: python images.py rebuild NAME)')

    print(f'\nWaiting in assets/shots: {len(pending)}' + ('  (run: python images.py process)' if pending else ''))
    for p in pending:
        print(f'  {p.name:40} {kb(p.stat().st_size):>9}')

    unused = [k for k in manifest.entries if k not in refs]
    print(f'\nProcessed but not used in portfolio.json: {len(unused)}')
    for k in unused:
        print(f'  {k}')

    missing = []
    for value, where in refs.items():
        if value in manifest:
            continue
        if not (ROOT / value).exists():
            missing.append((value, where, 'file not found'))
        elif not value.lower().endswith(VIDEO_EXT):
            missing.append((value, where, 'not processed yet'))
    print(f'\nReferences that need attention: {len(missing)}')
    for value, where, why in missing:
        print(f'  {value}  ({why}; used by {", ".join(where)})')


# ---------------------------------------------------------------- CLI
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('status', help='report unprocessed, unused and missing images')
    s = sub.add_parser('process', help='convert images to responsive WebP')
    s.add_argument('files', nargs='*', type=Path, help='default: everything in assets/shots')
    s.add_argument('--keep-originals', action='store_true', help='leave originals where they are')
    s.add_argument('--dry-run', action='store_true', help='show what would happen')
    s.add_argument('--no-build', action='store_true', help='do not rebuild the homepage')
    s = sub.add_parser('prune', help='delete processed images and videos nothing uses')
    s.add_argument('--dry-run', action='store_true', help='list what would be deleted')
    s.add_argument('--originals', action='store_true', help='also delete their originals')
    s = sub.add_parser('rebuild', help='re-encode from assets/originals')
    s.add_argument('names', nargs='*', help='default: all')
    s.add_argument('--no-build', action='store_true')
    a = p.parse_args(argv)

    try:
        if a.cmd == 'status':
            return status()
        if a.cmd == 'prune':
            prune(a.dry_run, a.originals)
            return
        if a.cmd == 'process':
            files = a.files or (sorted(SRC_DIR.iterdir()) if SRC_DIR.exists() else [])
            done = process(files, a.keep_originals, a.dry_run)
            if a.dry_run or not done:
                return
            n = update_references(done)
            print(f'\nportfolio.json: {n} reference(s) now use the processed images')
        else:
            rebuild(a.names)
        if not a.no_build:
            import portfolio
            changed = portfolio.build(portfolio.Store(portfolio.DATA_FILE))
            print(f'homepage {"rebuilt" if changed else "already up to date"} (_layouts/home.html)')
    except ImageError as e:
        sys.exit(f'error: {e}')


if __name__ == '__main__':
    main()
