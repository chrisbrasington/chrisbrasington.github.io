/* Portfolio page behaviour: tab selection and shareable ?tab= links, keyboard browsing,
   the lightbox, gallery layout, and on-screen-only video playback.
   Loaded at the end of <body> in index.html, so the page markup already exists when it runs. */
(() => {
    document.documentElement.classList.add('js');   // also set by a tiny script in <head>, before the first paint
    // The "what I'm reading" pin beside the name is browsed like a project: it sits just above the
    // first one (up from the first project reaches it), but the page still opens on the first project.
    const reading = document.querySelector('.reading');
    const projects = [...(reading ? [reading] : []), ...document.querySelectorAll('.project')];
    const HOME = reading ? 1 : 0;   // the default selection
    // Wide reading mode: clicking the pin (or Enter on it), or the Expand handle on the seam, folds the sidebar into a header bar
    // (name + pin) and gives the wall the full width. Clicking the pin again collapses it;
    // hovering, arrow keys and Escape don't.
    let wide = false;
    let morphWall = null;   // set up next to fitWall: keeps the covers steady while the sidebar folds
    // instant: no slide (opening a ?wide=1 link)
    const setWide = (on, instant = false) => {
        on = !!on && !!reading && matchMedia('(min-width: 960px) and (hover: hover)').matches;
        if (on === wide) return;
        wide = on;
        const root = document.documentElement;
        if (instant) {   // every fade and slide off, so the page shows up already in its final state
            root.classList.add('no-motion');
            root.classList.toggle('reading-wide', on);
            getComputedStyle(root).getPropertyValue('--split');   // apply now, while nothing animates
            requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('no-motion')));
        } else if (!morphWall?.(on)) root.classList.toggle('reading-wide', on);
        syncUrl();   // /books/?wide=1
        const btn = reading.querySelector('.wall-expand');
        if (btn) {
            btn.setAttribute('aria-pressed', on);
            btn.title = on ? 'Collapse' : 'Expand';
            btn.setAttribute('aria-label', on ? 'Collapse the reading wall' : 'Expand the reading wall');
        }
    };

    // Rows show the first few tags; the full stack moves into the preview
    const MAX_TAGS = 2, SEP = ' · ';
    projects.forEach(p => {
        const tech = p.querySelector('.row .tech');
        if (!tech) return;
        const tags = tech.textContent.split(SEP).map(t => t.trim());
        if (tags.length <= MAX_TAGS) return;
        tech.title = tags.join(', ');
        tech.textContent = tags.slice(0, MAX_TAGS).join(SEP);
        if (p.querySelector('.plate--group')) return; // cards already list their own tech (embeds keep it for phones)
        const stack = document.createElement('p');
        stack.className = 'stack';
        stack.textContent = tags.join(SEP);
        const desc = p.querySelector('.desc');
        desc ? desc.after(stack) : p.querySelector('.plate').prepend(stack);
    });

    // Images that aren't cached yet stay hidden until fully loaded, then fade in,
    // instead of painting in pieces. Cached ones are already complete and show at once.
    document.querySelectorAll('.card__media img, .gallery__item img').forEach(img => {
        if (img.complete) return;
        img.classList.add('is-loading');
        const done = () => img.classList.remove('is-loading');
        img.addEventListener('load', () => img.decode().catch(() => {}).then(done), { once: true });
        img.addEventListener('error', done, { once: true });
    });

    const rows = projects.map(p => p.querySelector('.row, .reading__pin'));
    const list = document.querySelector('.projects');
    const cursor = document.querySelector('.cursor');
    const twoPane = matchMedia('(min-width: 960px) and (hover: hover)');
    let active = HOME, timer;   // index.html marks the first project .is-active already

    // Lightbox: card images open enlarged over the preview pane (the list stays usable)
    const box = document.createElement('div');
    box.className = 'lightbox';
    box.hidden = true;
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-label', 'Enlarged media');
    box.innerHTML = '<button class="lightbox__close" type="button" aria-label="Close">&times;</button>'
        + '<div class="lightbox__stage">'
        + '<button class="lightbox__nav" type="button" aria-label="Previous" data-step="-1">&lsaquo;</button>'
        + '<div class="lightbox__frame">'
        + '<img class="lightbox__img" alt="">'
        + '<video class="lightbox__img lightbox__video" controls muted loop playsinline hidden></video>'
        + '<div class="lightbox__caption card__body"></div>'
        + '</div>'
        + '<button class="lightbox__nav" type="button" aria-label="Next" data-step="1">&rsaquo;</button>'
        + '</div>'
        + '<p class="lightbox__count" aria-live="polite"></p>';
    document.body.append(box);
    const boxImg = box.querySelector('img.lightbox__img');
    const boxVideo = box.querySelector('.lightbox__video');
    const stopVideo = () => { boxVideo.pause(); boxVideo.removeAttribute('src'); boxVideo.load(); };
    const boxCount = box.querySelector('.lightbox__count');
    const boxCaption = box.querySelector('.lightbox__caption');
    // The image's max height leaves room for the caption below it
    new ResizeObserver(() => box.style.setProperty('--cap', boxCaption.offsetHeight + 'px')).observe(boxCaption);

    // Caption under the enlarged media, styled like a card body in the project's colour:
    // a card's own title, tags, text and link, or for a gallery image, the project's
    // name, full tag list, description and links
    const add = (tag, cls, content) => {
        if (!content) return;
        const el = document.createElement(tag);
        el.className = cls;
        typeof content === 'string' ? (el.textContent = content) : el.append(...content);
        boxCaption.append(el);
    };
    const clones = (root, sel) => [...root.querySelectorAll(sel)].map(a => a.cloneNode(true));
    const setCaption = link => {
        boxCaption.replaceChildren();
        const card = link.closest('.card');
        const project = link.closest('.project');
        if (project) box.style.setProperty('--pc', project.style.getPropertyValue('--pc'));
        if (card) {
            add('h4', 'card__title', card.querySelector('.card__title')?.textContent);
            add('p', 'card__tech', card.querySelector('.card__tech')?.textContent);
            add('p', 'card__desc', card.querySelector('.card__desc')?.textContent);
            const a = clones(card, '.card__link');
            if (a.length) add('p', 'lightbox__links', a);
        } else if (project) {
            const tech = project.querySelector('.row .tech');
            add('h4', 'card__title', project.querySelector('.name')?.textContent);
            add('p', 'card__tech', tech && (tech.title ? tech.title.split(', ').join(' · ') : tech.textContent));
            add('p', 'card__desc', project.querySelector('.plate > .desc')?.textContent);
            const a = clones(project, '.plate > .links a');
            if (a.length) add('p', 'lightbox__links', a);
        }
        boxCaption.hidden = !boxCaption.childElementCount;
    };
    let zoomItems = [], zoomAt = 0, opener = null;

    // the largest image in any gallery or card: how far the lightbox lets a smaller one grow (showZoom)
    const zoomMax = [...document.querySelectorAll('[data-zoom] img[width][height]')].reduce((m, img) =>
        ({ w: Math.max(m.w, +img.getAttribute('width')), h: Math.max(m.h, +img.getAttribute('height')) }), { w: 0, h: 0 });
    const showZoom = i => {
        zoomAt = (i + zoomItems.length) % zoomItems.length;
        const link = zoomItems[zoomAt];
        const isVideo = 'video' in link.dataset;
        boxImg.hidden = isVideo;
        boxVideo.hidden = !isVideo;
        if (isVideo) {
            boxImg.removeAttribute('src');
            boxVideo.src = link.href;
            boxVideo.setAttribute('aria-label', link.getAttribute('aria-label') || '');
            boxVideo.play().catch(() => {});
        } else {
            stopVideo();
            // Show the thumbnail the page already loaded so the card has its size at once,
            // then swap in the full-size file when it has downloaded (if still on this item)
            const thumb = link.querySelector('img');
            boxImg.alt = thumb?.alt || '';
            // Size the box from the full image's dimensions (the thumbnail's width/height
            // attributes) so it doesn't start small and grow when the full file arrives
            const w = +thumb?.getAttribute('width'), h = +thumb?.getAttribute('height');
            if (w && h) {
                // a small image may grow past its own size, up to the largest image's width or height (whichever
                // is reached first), so it fills the view like its neighbours; the screen still limits it (CSS)
                boxImg.style.setProperty('--w', Math.max(w, Math.min(zoomMax.w, zoomMax.h * w / h)) + 'px');
                boxImg.style.setProperty('--r', w / h);
            } else {
                boxImg.style.removeProperty('--w');
                boxImg.style.removeProperty('--r');
            }
            boxImg.src = thumb?.currentSrc || link.href;
            if (boxImg.src !== link.href) {
                const full = new Image();
                full.onload = () => { if (zoomItems[zoomAt] === link && !box.hidden) boxImg.src = full.src; };
                full.src = link.href;
            }
        }
        setCaption(link);
        box.classList.toggle('has-nav', zoomItems.length > 1);  // arrows only when there is more than one
        boxCount.textContent = zoomItems.length > 1 ? `${zoomAt + 1} / ${zoomItems.length}` : '';
        box.scrollTo(0, 0);
    };
    const openZoom = link => {
        zoomItems = [...link.closest('.cards, .gallery').querySelectorAll('[data-zoom]')];
        opener = link;
        showZoom(zoomItems.indexOf(link));
        box.hidden = false;
        // Focus moves only on desktop: on touch screens returning focus to the opener
        // draws a focus ring around the card or image after the lightbox closes
        if (twoPane.matches) box.querySelector('.lightbox__close').focus();
    };
    const closeZoom = () => {
        if (box.hidden) return;
        box.hidden = true;
        boxImg.removeAttribute('src');
        stopVideo();
        if (twoPane.matches) opener?.focus({ preventScroll: true });
        else document.activeElement?.blur();
    };

    document.addEventListener('click', e => {
        const link = e.target.closest('[data-zoom]');
        if (!link || e.ctrlKey || e.metaKey || e.shiftKey) return;  // modified clicks open the file
        e.preventDefault();
        if (!twoPane.matches) return;  // single-pane (mobile): tapping an image does nothing
        openZoom(link);
    });
    // Clicks on the image do nothing and clicks on the video are for its controls;
    // click anywhere else (except the caption) to close
    box.addEventListener('click', e => {
        if (boxCaption.contains(e.target)) return;
        const nav = e.target.closest('.lightbox__nav');
        if (nav) { showZoom(zoomAt + +nav.dataset.step); return; }
        if (e.target !== boxImg && e.target !== boxVideo) closeZoom();
    });

    const place = () => {
        // The pin isn't in the list, so the hidden cursor (see .reading-on) parks just above the first row:
        // leaving the pin then slides it down from the top, where the pin is, not from the last row used
        const y = projects[active] === reading
            ? rows[HOME].getBoundingClientRect().top - list.getBoundingClientRect().top - cursor.offsetHeight
            : rows[active].getBoundingClientRect().top - list.getBoundingClientRect().top;
        cursor.style.setProperty('--y', y + 'px');
    };
    // Embeds (embed=true) are desktop only: the iframe gets its src (from data-src) only on the two-pane layout,
    // so phones, which show the normal preview, never download the site. A frame loads when its tab is opened,
    // or ahead of time when its tab is the one just below the selected one (see warmNext). A frame you've left
    // keeps its page but goes display:none, which stops it rendering until you come back.
    const embedFrames = [...document.querySelectorAll('.plate--embed > iframe[data-src]')];
    const loadEmbeds = () => {
        if (!twoPane.matches) return;
        embedFrames.forEach(f => {
            const p = f.closest('.project');
            if (f.getAttribute('src') || !(p.classList.contains('is-active') || p.classList.contains('is-next'))) return;
            // loaded: the row shows its "live site, play around!" note (projects.css)
            f.addEventListener('load', () => p.classList.add('is-live'), { once: true });
            f.src = f.dataset.src;
        });
    };
    twoPane.addEventListener('change', loadEmbeds);
    // Desktop: the tab just below the selected one is warmed once the page has loaded: its images are fetched
    // and its embed (if any) loads, laid out but invisible (projects.css .is-next), so it's ready when you
    // step down to it. Tabs above aren't warmed. Phones scroll through every band and keep lazy loading;
    // the reading wall sizes its own covers, so it's never warmed.
    const warmNext = () => {
        projects.forEach(p => p.classList.remove('is-next'));
        const next = projects[active + 1];
        if (!next || next === reading || !twoPane.matches || document.readyState !== 'complete'
            || navigator.connection?.saveData) return;
        next.classList.add('is-next');
        // an embed tab's own preview (cards, gallery) is the phone fallback, hidden here: leave its images alone
        next.querySelectorAll('img[loading="lazy"]').forEach(img => {
            if (!img.closest('.plate--embed')) img.loading = 'eager';
        });
        loadEmbeds();
    };
    addEventListener('load', () => { warmNext(); syncPreload(); }, { once: true });
    twoPane.addEventListener('change', warmNext);
    // the warmed tab's embed pane is laid out while hidden; inert keeps Tab and screen readers out of it.
    // Desktop only: phones show every band, and an inert one would swallow taps on its link and video.
    const preloads = [...document.querySelectorAll('.plate--embed')];
    const syncPreload = () => preloads.forEach(p => { p.inert = twoPane.matches && !p.closest('.project').classList.contains('is-active'); });
    twoPane.addEventListener('change', () => syncPreload());
    let entered = null;   // the embed frame Right handed the keyboard to (see RELAY below)
    // the footer's key hints: on an embed tab "→ into site", and "esc portfolio" once the keyboard is in the
    // site (handed over by Right, or clicked into: the frame is then this page's focused element)
    const syncHint = () => {
        const frame = twoPane.matches && projects[active].querySelector('.plate--embed > iframe');
        const root = document.documentElement.classList;
        root.toggle('embed-tab', !!frame);
        root.toggle('embed-in', !!frame && (entered === frame || document.activeElement === frame));
    };
    document.addEventListener('focusin', () => setTimeout(syncHint));
    addEventListener('blur', () => setTimeout(syncHint));
    addEventListener('focus', () => setTimeout(syncHint));
    twoPane.addEventListener('change', syncHint);
    const select = i => {
        clearTimeout(timer);
        entered = null;
        closeZoom();
        document.documentElement.classList.remove('lost-on');   // 404: picking anything puts the note away
        projects[active].classList.remove('is-active');
        active = i;
        projects[i].classList.add('is-active');
        document.documentElement.style.setProperty('--c', projects[i].style.getPropertyValue('--pc'));
        document.documentElement.classList.toggle('reading-on', projects[i] === reading);
        if (projects[i] === reading && twoPane.matches) fillWall();
        if (projects[i] !== reading) setWide(false);
        place();
        syncUrl();
        warmNext();
        syncPreload();
        loadEmbeds();
        syncHint();
    };
    syncPreload();
    loadEmbeds();
    syncHint();

    // Shareable links: the selected project lives in ?tab=ID, and the reading wall shows as /books/
    // (?wide=1 when expanded, &group=genre when grouped by genre). That page (written by books.py) carries the book preview card for Discord
    // and texts, then opens the wall here, so copying the address bar shares the card. replaceState (not
    // push) so browsing the list doesn't flood the back button. Opened from a file, only ?tab= is used.
    let writeUrl = false;
    let grouped = false, groupWall = null;   // the wall grouped by genre (set up beside the zoom slider)
    const syncUrl = () => {
        if (!writeUrl) return;
        const onWall = !!reading && (twoPane.matches ? projects[active] === reading
                                                     : document.documentElement.classList.contains('reading-mobile'));
        const tab = onWall ? reading.dataset.tab
                  : active === HOME || projects[active] === reading ? null : projects[active].dataset.tab;
        const url = new URL(location.href);
        if (/^https?:$/.test(location.protocol)) {
            url.search = '';
            url.pathname = onWall ? '/books/' : '/';
            if (onWall && wide) url.searchParams.set('wide', '1');
            if (onWall && grouped) url.searchParams.set('group', 'genre');
            if (!onWall && tab) url.searchParams.set('tab', tab);
        } else {
            ['tab', 'wide', 'group'].forEach(k => url.searchParams.delete(k));
            if (tab) url.searchParams.set('tab', tab);
            if (onWall && wide) url.searchParams.set('wide', '1');
            if (onWall && grouped) url.searchParams.set('group', 'genre');
        }
        if (url.href !== location.href) try { history.replaceState(null, '', url); } catch { /* some browsers on file:// */ }
    };
    const tabFromUrl = () => {
        if (reading && /^\/books\/?$/.test(location.pathname)) return projects.indexOf(reading);   // chrisincode.com/books/
        const id = new URLSearchParams(location.search).get('tab');
        const i = projects.findIndex(p => p.dataset.tab === id);
        return i < 0 ? HOME : i;
    };

    // An embedded site can hand the keyboard back (chrisandcodie.com does on Escape): focus returns to the
    // selected tab's row, so up/down browse the projects again. Only the selected tab's own frame is listened to.
    addEventListener('message', e => {
        if (e.data?.type !== 'portfolio:escape') return;
        const frame = projects[active].querySelector('.plate--embed > iframe');
        if (!frame || e.source !== frame.contentWindow) return;
        entered = null;
        syncHint();
        window.focus();
        rows[active].focus();
    });

    // Right on an embed tab hands the keyboard to the site (see the keydown handler). Firefox sometimes won't
    // move focus into the frame (seen with nextfest.chrisincode.com, a same-site frame), so keys keep arriving
    // here. While a frame is "entered", any key that still lands on this page is relayed to it as a
    // 'portfolio:key' message instead. Where focus did move (Chromium), no keys arrive and this never acts.
    // Clicking this page, picking another tab, or the site's Escape handoff ends it.
    // h/j/k/l and [ ] too: sites with their own vim keys (blog.chrisincode.com) act on them
    const RELAY = ['ArrowRight', 'ArrowLeft', 'ArrowUp', 'ArrowDown', 'Enter', 'Escape', 'h', 'j', 'k', 'l', '[', ']'];
    const relayKey = (frame, key) => {
        try { frame.contentWindow?.postMessage({ type: 'portfolio:key', key }, new URL(frame.dataset.src).origin); } catch { /* not loaded */ }
    };
    addEventListener('pointerdown', () => { entered = null; setTimeout(syncHint); }, true);

    // Links to another view of this page (./books, /books/, /?tab=ID, like Obsidian's) switch the preview
    // in place, as picking it from the list would, instead of loading the page again
    const pageTarget = a => {
        if (!a?.href || !/^https?:$/.test(location.protocol)) return -1;
        const u = new URL(a.href, location.href);
        if (u.origin !== location.origin) return -1;
        if (reading && /^\/books\/?$/.test(u.pathname)) return projects.indexOf(reading);
        if (!/^\/(index\.html)?$/.test(u.pathname)) return -1;
        const id = u.searchParams.get('tab');
        return id ? projects.findIndex(p => p.dataset.tab === id) : HOME;
    };
    const goInPage = a => {
        const i = pageTarget(a);
        if (i < 0) return false;
        if (projects[i] === reading && !twoPane.matches) {
            // phones: the pin's own click switches the content to the book wall
            if (!document.documentElement.classList.contains('reading-mobile')) rows[i].click();
        } else {
            if (i !== active) select(i);
            if (!twoPane.matches) projects[i].scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }
        return true;
    };
    document.addEventListener('click', e => {
        // ctrl/cmd/shift/middle click still open a new tab or window as usual
        if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        const a = e.target.closest('a[href]');
        if (!a || a.closest('.row, .reading__pin') || pageTarget(a) < 0) return;
        e.preventDefault();
        goInPage(a);
    });

    rows.forEach((row, i) => {
        // A short delay so crossing other rows on the way to the preview doesn't change it
        row.addEventListener('pointerenter', () => {
            clearTimeout(timer);
            timer = setTimeout(() => i !== active && select(i), 70);
        });
        row.addEventListener('pointerleave', () => clearTimeout(timer));
        // The pin is a link to /reading/ for phones; on the two-pane layout a click only selects it (hover already does)
        row.addEventListener('click', e => {
            // phones: the pin switches the content between the project list and the book wall
            if (projects[i] === reading && !twoPane.matches) {
                e.preventDefault();
                const on = document.documentElement.classList.toggle('reading-mobile');
                if (on) fillWall();
                row.setAttribute('aria-expanded', on);
                syncUrl();   // a reload keeps the same view
                return;
            }
            if (row.href && twoPane.matches) e.preventDefault();
            // the pin: a click (or Enter) expands or collapses the wall
            if (projects[i] === reading && twoPane.matches) {
                if (i !== active) select(i);
                setWide(!wide);
                return;
            }
            if (i !== active) select(i);
        });
        projects[i].addEventListener('focusin', () => i !== active && select(i));
    });

    if (reading) {
        // leaving the phone layout drops its reading view (it would hide the project list on the desktop)
        twoPane.addEventListener('change', () => document.documentElement.classList.remove('reading-mobile'));
        reading.querySelector('.wall-expand')?.addEventListener('click', () => setWide(!wide));   // « expands, » collapses
        // Back: collapses the wide wall on the desktop; on phones it switches back to the project list (as the pin does)
        reading.querySelector('.wall-back')?.addEventListener('click', () => {
            if (twoPane.matches) setWide(false);
            else if (document.documentElement.classList.contains('reading-mobile')) reading.querySelector('.reading__pin').click();
        });
    }
    const wrap = i => (i + rows.length) % rows.length;  // the list loops: past the last row is the first

    // Reading wall keyboard: right from the pin enters the wall (left jumps to its last cover);
    // left/right step through covers within a row, up/down move by row (nearest cover across).
    // Stepping past either end of a row, or out of the top/bottom row, goes back to the pin, so it loops.
    // Escape goes back to the pin; Enter follows the cover's link to /reading/.
    const pin = reading?.querySelector('.reading__pin');
    let wallUI = null;   // fan controls, set up with the wall's hover card below
    const isFan = el => el?.classList?.contains('tile--series');
    const wallTiles = () => [...reading.querySelectorAll('.wall .tile')];
    const focusTile = el => {
        el.focus({ preventScroll: true });
        el.scrollIntoView({ block: 'nearest' });
    };
    const rowStep = (tiles, at, dir) => {
        const top = el => Math.round(el.getBoundingClientRect().top);
        const mid = el => { const r = el.getBoundingClientRect(); return r.left + r.width / 2; };
        const here = top(tiles[at]), x = mid(tiles[at]);
        const ahead = tiles.filter(el => dir > 0 ? top(el) > here + 2 : top(el) < here - 2);
        if (!ahead.length) return null;
        const rowTop = dir > 0 ? Math.min(...ahead.map(top)) : Math.max(...ahead.map(top));
        return ahead.filter(el => Math.abs(top(el) - rowTop) <= 2)
            .reduce((a, b) => Math.abs(mid(a) - x) <= Math.abs(mid(b) - x) ? a : b);
    };
    const moveInWall = (e, { left, right, updown }) => {
        const tiles = wallTiles();
        if (!tiles.length) return false;
        const el = document.activeElement;
        const at = tiles.indexOf(el);
        if (at < 0) {
            // on the cover-size slider or the Group by genre switch (focused after using them): any arrow goes to
            // the first book, rather than nudging the slider
            if ((left || right || updown) && el.closest?.('.wall-tools')) {
                e.preventDefault();
                focusTile(tiles[0]);
                if (isFan(tiles[0])) wallUI?.enter(tiles[0], false);
                return true;
            }
            // on the pin (or nothing focused while the wall shows): left/right enter the wall
            // expanded: any arrow from outside the wall (the Expand handle, the pin, nothing) lands on the first book
            if (wide && (left || right || updown) && (el === document.body || reading.contains(el))) {
                e.preventDefault();
                focusTile(tiles[0]);
                if (isFan(tiles[0])) wallUI?.enter(tiles[0], false);
                return true;
            }
            const onPin = el === pin || (projects[active] === reading && el === document.body);
            if (!onPin || !(left || right)) return false;
            e.preventDefault();
            const first = right ? tiles[0] : tiles.at(-1);
            focusTile(first);
            if (isFan(first)) wallUI?.enter(first, left);
            return true;
        }
        // inside a series fan, left/right step book by book before moving on
        if ((left || right) && isFan(el) && wallUI?.step(el, right ? 1 : -1)) { e.preventDefault(); return true; }
        // left/right stay within the row: past its last (or first) cover they go back to the pin
        const sameRow = other => other && Math.abs(other.getBoundingClientRect().top - el.getBoundingClientRect().top) <= 2;
        if (e.key === 'Escape') { pin.focus(); e.preventDefault(); return true; }
        let next;
        if (wide) {
            // expanded: stay in the wall. Left/right wrap around it in reading order, up/down stop at its edges.
            if (right) next = tiles[(at + 1) % tiles.length];
            else if (left) next = tiles[(at - 1 + tiles.length) % tiles.length];
            else if (updown) next = rowStep(tiles, at, updown) ?? el;
        } else if (right) next = sameRow(tiles[at + 1]) ? tiles[at + 1] : pin;
        else if (left) next = sameRow(tiles[at - 1]) ? tiles[at - 1] : pin;
        else if (updown) next = rowStep(tiles, at, updown) ?? pin;
        if (next === el) { e.preventDefault(); return true; }   // at the wall's edge: stay
        if (!next) {
            if (e.key !== 'Escape') return false;   // Enter and the rest: the browser's default (follow the link, Tab, ...)
            next = pin;
        }
        e.preventDefault();
        if (next === pin) { pin.focus(); return true; }
        focusTile(next);
        if (isFan(next)) wallUI?.enter(next, left);   // coming in from the right starts at the fan's last book
        return true;
    };
    addEventListener('keydown', e => {
        // other inputs keep their own keys; the wall's cover-size slider and genre switch don't (moveInWall)
        if (e.target.matches?.('input') && !e.target.closest('.wall-tools')) return;
        if (entered && entered.closest('.project') !== projects[active]) entered = null;
        if (entered && !(e.ctrlKey || e.metaKey || e.altKey)) {
            if (RELAY.includes(e.key)) { e.preventDefault(); relayKey(entered, e.key); return; }
            // the other letter shortcuts (WASD, shifted h/j/k/l) don't browse the tabs while the keyboard belongs to the embed
            if (['w', 'a', 's', 'd', 'h', 'j', 'k', 'l'].includes(e.key.toLowerCase())) return;
        }
        // Arrow keys, plus WASD and h/j/k/l
        const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
        const updown = { ArrowDown: 1, s: 1, j: 1, ArrowUp: -1, w: -1, k: -1 }[key];
        const right = key === 'ArrowRight' || key === 'd' || key === 'l';
        const left = key === 'ArrowLeft' || key === 'a' || key === 'h';
        // Enter opens the link that goes with what is showing, in a new tab
        const openLink = a => { if (!a) return false; e.preventDefault(); if (!goInPage(a)) window.open(a.href, '_blank', 'noopener'); return true; };
        if (!box.hidden) {
            // Up / down leave the lightbox and move to the next or previous project
            if (updown && twoPane.matches && !(e.ctrlKey || e.metaKey || e.altKey || e.shiftKey)) {
                e.preventDefault();
                closeZoom();
                rows[wrap(active + updown)].focus();
                return;
            }
            if (e.key === 'Enter' && !e.target.closest('a, .lightbox__nav')) { openLink(boxCaption.querySelector('a[href]')); return; }
            const action = e.key === 'Escape' ? closeZoom : left ? () => showZoom(zoomAt - 1) : right ? () => showZoom(zoomAt + 1) : null;
            if (action && !(e.ctrlKey || e.metaKey || e.altKey)) { e.preventDefault(); action(); }
            if (e.key === 'Tab') {  // keep focus inside: the close button and the caption's links
                const stops = [...box.querySelectorAll('button, a[href]')];
                const at = stops.indexOf(document.activeElement);
                e.preventDefault();
                stops[(at + (e.shiftKey ? -1 : 1) + stops.length) % stops.length].focus();
            }
            return;
        }
        if (!twoPane.matches || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
        // Enter with the pin selected (focused, or only hovered so focus is still on the page) expands or collapses the wall
        const idle = !document.activeElement || document.activeElement === document.body;
        if (e.key === 'Enter' && projects[active] === reading && (document.activeElement === pin || idle)) {
            e.preventDefault();   // also stops the pin link's own click
            setWide(!wide);
            return;
        }
        if (reading && moveInWall(e, { left, right, updown })) return;
        if (wide) { if (updown) e.preventDefault(); return; }   // expanded: stay with the wall (the pin collapses it)
        const onRow = rows.includes(document.activeElement);
        // Right opens the selected project's first image or card enlarged, or enters an embed
        if (e.key === 'Enter' && onRow && openLink(projects[active].querySelector('.plate > .links a[href]'))) return;
        if (right && (onRow || document.activeElement === document.body || projects[active].contains(document.activeElement))) {
            // an embed (embed=true): Right hands the keyboard to the embedded site, and it stays there
            // (its own keys work from then on; clicking back on this page returns them here).
            // This press happened on this page, so it's also sent over: a site that listens for
            // 'portfolio:key' messages (chrisandcodie.com does) acts on it, so one press is enough.
            const frame = projects[active].querySelector('.plate--embed > iframe');
            if (frame) {
                e.preventDefault();
                frame.focus();
                frame.contentWindow?.focus();
                relayKey(frame, 'ArrowRight');
                entered = frame;
                syncHint();
                return;
            }
            const first = projects[active].querySelector('[data-zoom]');
            if (first) { e.preventDefault(); openZoom(first); }
            return;
        }
        const step = updown;
        if (!step) return;
        const next = wrap(onRow ? active + step : active + (document.activeElement === document.body ? step : 0));
        e.preventDefault();
        rows[next].focus();
    });

    // Gallery: justified showcase layout. Try every in-order split of the images into rows
    // (and into columns); size each row/column so its images fill it edge to edge at their
    // own aspect ratio, scale the whole layout to fit the pane, and keep the one that draws
    // the images largest. Items are then positioned absolutely, never cropped.
    // native size of the largest source, in CSS px for this screen (never draw an image past it)
    const sizeOf = item => {
        const m = item.querySelector('img, video');
        const w = +m.getAttribute('width') || m.videoWidth, h = +m.getAttribute('height') || m.videoHeight;
        const dpr = Math.min(Math.max(devicePixelRatio || 1, 1), 1.5);
        return w && h ? { r: w / h, w: w / dpr, h: h / dpr } : { r: 16 / 9, w: Infinity, h: Infinity };
    };
    // The static sizes attribute guesses a grid width; once a box is laid out, tell the
    // browser its real drawn width so srcset picks a sharp enough file (cover fills the
    // box and may overflow it; contain fits inside it).
    const fitSizes = (el, w, h, contain) => {
        const img = el.querySelector('img[srcset]');
        if (!img) return;
        if (!('sizes' in img.dataset)) img.dataset.sizes = img.getAttribute('sizes') || '';
        const r = +img.getAttribute('width') / +img.getAttribute('height');
        const drawn = !r ? w : contain ? Math.min(w, h * r) : Math.max(w, h * r);
        img.sizes = Math.ceil(drawn) + 'px';
    };
    const resetSizes = el => {
        const img = el.querySelector('img[srcset]');
        if (img && 'sizes' in img.dataset) img.sizes = img.dataset.sizes;
    };
    const BIG_MIN_SCALE = 0.4;  // image size=large: how far its row may shrink when nothing else fits
    const LEAD = 0.85;  // each later image counts this much less, so the first ones get the room
    // every way to cut [0..n) into consecutive, non-empty groups
    const splits = n => {
        const out = [];
        for (let mask = 0; mask < 1 << (n - 1); mask++) {
            const groups = [[0]];
            for (let i = 1; i < n; i++) (mask >> (i - 1)) & 1 ? groups.push([i]) : groups.at(-1).push(i);
            out.push(groups);
        }
        return out;
    };
    // lay groups out as rows across width W (or, transposed, columns down height H).
    // Groups before `keep` stay full size; the rest shrink together to fit what's left.
    // big[i]: a size=large item, alone in a full-width row that keeps its full size while the
    // other rows shrink; with squeezeBig the others stay full size and big rows shrink instead
    // (the media then crops, or letterboxes with fit=contain).
    const pack = (groups, dims, W, H, gap, vertical, keep, big = null, squeezeBig = false) => {
        const main = vertical ? H : W, cross = vertical ? W : H;
        const r = i => vertical ? 1 / dims[i].r : dims[i].r;      // main-axis length per unit of cross size
        const cap = i => vertical ? dims[i].w : dims[i].h;        // largest cross size before upscaling
        const sizes = groups.map(g => Math.min(
            (main - gap * (g.length - 1)) / g.reduce((t, i) => t + r(i), 0),
            ...g.map(cap)));
        const isBig = groups.map(g => !!big && g.length === 1 && big[g[0]]);
        const sum = pick => sizes.reduce((t, x, gi) => t + (pick(gi) ? x : 0), 0);
        const bigTotal = sum(gi => isBig[gi]);
        const fixed = sum(gi => !isBig[gi] && gi < keep);
        const rest = sum(gi => !isBig[gi] && gi >= keep);
        const room = cross - gap * (groups.length - 1);
        let k = 1, bigScale = 1;
        if (squeezeBig) {
            if (!bigTotal) return null;
            bigScale = Math.min(1, (room - fixed - rest) / bigTotal);
            if (bigScale < BIG_MIN_SCALE) return null;
        } else {
            const left = room - bigTotal - fixed;
            if (left < 0 || (rest && left <= 0)) return null;
            k = rest ? Math.min(1, left / rest) : 1;
        }
        const boxes = [];
        let c = 0;
        groups.forEach((g, gi) => {
            const size = sizes[gi] * (isBig[gi] ? bigScale : gi < keep ? 1 : k);
            let m = 0;
            g.forEach(i => {
                const len = isBig[gi] ? main : size * r(i);   // a large item always spans the full width
                boxes[i] = vertical ? { x: c, y: m, w: size, h: len } : { x: m, y: c, w: len, h: size };
                m += len + gap;
            });
            c += size + gap;
        });
        // nothing thumbnail-sized: every image keeps a readable short side
        const floor = Math.max(80, 0.18 * Math.min(W, H));
        if (boxes.some(b => Math.min(b.w, b.h) < floor)) return null;
        return { boxes, area: boxes.reduce((t, b, i) => t + b.w * b.h * LEAD ** i, 0) };
    };
    const clearGallery = g => {
        g.classList.remove('is-laid');
        [...g.children].forEach(el => { el.removeAttribute('style'); resetSizes(el); });
    };
    const fitGallery = g => {
        const items = [...g.children], n = items.length;
        if (!twoPane.matches || !n) return clearGallery(g);
        const W = g.clientWidth, H = g.clientHeight;
        if (!W || !H) return;
        const gap = parseFloat(getComputedStyle(g).columnGap) || 0;
        const dims = items.map(sizeOf);
        // image size=large (portfolio.py): that item sits alone in a full-width row
        const big = items.map(el => el.classList.contains('gallery__item--large'));
        const anyBig = big.includes(true);
        let best = null;
        // large items keep their full size if any layout allows it; only then are they squeezed
        for (const squeezeBig of anyBig ? [false, true] : [false]) {
            for (const groups of splits(n)) for (const vertical of anyBig ? [false] : [false, true]) for (let keep = 0; keep < (vertical ? 1 : groups.length); keep++) {
                if (anyBig && groups.some(gr => gr.length > 1 && gr.some(i => big[i]))) continue;
                const p = pack(groups, dims, W, H, gap, vertical, keep, anyBig ? big : null, squeezeBig);
                if (p && (!best || p.area > best.area * 1.001)) best = p;
            }
            if (best) break;
        }
        if (!best) return clearGallery(g);
        g.classList.add('is-laid');
        items.forEach((el, i) => {
            const b = best.boxes[i];
            el.style.cssText = `left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px`;
            fitSizes(el, b.w, b.h, el.classList.contains('gallery__item--contain'));
        });
    };
    // Cards: the same idea in rows only, since each card's text sits under its image.
    // Each row fills the width edge to edge, cards sized by their image's shape (clamped,
    // and never narrower than readable text). Squeezing a row only shortens its images
    // (a light top/bottom crop), so card widths and text heights stay fixed.
    const CARD_MIN_W_NORMAL = 200, CARD_MIN_W_SMALL = 150, CARD_R = [1.2, 2.4], TEXT_ONLY_R = 1.3, CARD_BALANCE = 0.4, MAX_CROP = 0.45;
    // a size=large card's image takes what height the other rows leave, between these two
    const LARGE_MAX_H = 0.5;  // share of the pane's height (an upper bound; it shrinks first when space is short)
    // tried in order until a layout fits: how much rows may crop, how uneven rows may be,
    // the smallest image height, and the smallest image height of a large card
    const CARD_LIMITS = [
        { crop: MAX_CROP, balance: CARD_BALANCE, minImg: 90, bigMinH: 140 },
        { crop: 0.6, balance: 0.25, minImg: 70, bigMinH: 100 },
        { crop: 0.75, balance: 0, minImg: 50, bigMinH: 70 },
    ];
    const clearCards = c => {
        c.classList.remove('is-laid');
        [...c.children].forEach(el => { el.removeAttribute('style'); resetSizes(el); });
    };
    const fitCards = c => {
        const cards = [...c.children], n = cards.length;
        const CARD_MIN_W = c.closest('.plate--small-cards') ? CARD_MIN_W_SMALL : CARD_MIN_W_NORMAL;
        if (!twoPane.matches || !n || n > 10) return clearCards(c);
        const W = c.clientWidth, H = c.clientHeight;
        if (!W || !H) return;
        const gap = parseFloat(getComputedStyle(c).columnGap) || 0;
        // size=large cards (portfolio.py) always sit alone in their row
        const large = cards.map(card => card.classList.contains('card--large'));
        const dims = cards.map(card => {
            const media = card.querySelector('.card__media');
            if (!media) return { r: TEXT_ONLY_R, h: Infinity, img: false };
            const d = sizeOf(media);
            return { r: Math.min(Math.max(d.r, CARD_R[0]), CARD_R[1]), h: d.h, img: true };
        });
        // hidden text-only copies of each card, for measuring text height at a given width
        const probes = cards.map(card => {
            const p = card.cloneNode(true);
            p.querySelector('.card__media')?.remove();
            p.removeAttribute('style');
            p.style.cssText = 'position:absolute;visibility:hidden;left:0;top:0';
            p.setAttribute('aria-hidden', 'true');
            c.appendChild(p);
            return p;
        });
        const textH = (i, w) => { probes[i].style.width = w + 'px'; return probes[i].offsetHeight; };
        // one row: image height that fills the width (cards below CARD_MIN_W are held at it),
        // capped at the images' own pixels; then card widths and the tallest text
        const rowCache = new Map();
        const rowOf = g => {
            const key = g.join(',');
            if (rowCache.has(key)) return rowCache.get(key);
            const avail = W - gap * (g.length - 1);
            let h = avail / g.reduce((t, i) => t + dims[i].r, 0);
            for (let pass = 0; pass < 4; pass++) {
                const held = g.filter(i => h * dims[i].r < CARD_MIN_W);
                const free = g.filter(i => h * dims[i].r >= CARD_MIN_W);
                if (!free.length) break;
                h = (avail - CARD_MIN_W * held.length) / free.reduce((t, i) => t + dims[i].r, 0);
            }
            h = Math.min(h, ...g.map(i => dims[i].h));
            // a large card stays full width but its image is capped in height (cropped, or letterboxed with fit=contain)
            const big = g.length === 1 && large[g[0]];
            if (big) h = Math.min(h, H * LARGE_MAX_H);
            const ws = big ? [avail] : g.map(i => Math.max(h * dims[i].r, CARD_MIN_W));
            const fitsW = ws.reduce((t, w) => t + w, 0) <= avail + 0.5;
            const img = g.some(i => dims[i].img);
            const r = fitsW && { ws, h: img ? h : 0, t: Math.max(...g.map((i, j) => textH(i, ws[j]))) };
            rowCache.set(key, r);
            return r;
        };
        // try the strict limits first; if nothing fits, loosen them before giving up to the plain grid
        const search = ({ crop, balance, minImg, bigMinH }) => {
        let best = null;
        for (const groups of splits(n)) {
            if (groups.some(g => g.length > 1 && g.some(i => large[i]))) continue;
            const rows = groups.map(rowOf);
            if (rows.some(r => !r)) continue;
            const text = rows.reduce((t, r) => t + r.t, 0) + gap * (groups.length - 1);
            // large rows give way first: they start at their minimum and grow into what the others leave
            const big = groups.map(g => g.length === 1 && large[g[0]]);
            const bigMin = rows.map((r, gi) => big[gi] ? Math.min(r.h, bigMinH) : 0);
            const room = H - text - bigMin.reduce((t, h) => t + h, 0);
            for (let keep = 0; keep < groups.length; keep++) {
                // top `keep` rows keep full images; the rest shorten together to fit
                const fixed = rows.slice(0, keep).reduce((t, r, gi) => t + (big[gi] ? 0 : r.h), 0);
                const rest = rows.slice(keep).reduce((t, r, j) => t + (big[keep + j] ? 0 : r.h), 0);
                const k = rest ? Math.min(1, (room - fixed) / rest) : (room - fixed >= 0 ? 1 : -1);
                if (k < 1 - crop) continue;
                let spare = Math.max(0, room - fixed - rest * k);
                const shown = rows.map((r, gi) => {
                    if (!big[gi]) return r.h * (gi < keep ? 1 : k);
                    const grow = Math.min(r.h - bigMin[gi], spare);
                    spare -= grow;
                    return bigMin[gi] + grow;
                });
                // balance only compares normal rows; a large card's row is meant to be taller
                const hs = shown.filter((h, gi) => h > 0 && !groups[gi].some(i => large[i]));
                if (hs.length && (Math.min(...hs) < minImg || Math.min(...hs) < balance * Math.max(...hs))) continue;
                let area = 0;
                rows.forEach((r, gi) => groups[gi].forEach((i, j) => {
                    if (dims[i].img) area += r.ws[j] * shown[gi] * LEAD ** i;
                }));
                if (!best || area > best.area * 1.001) best = { area, rows, shown, groups };
                if (k >= 1) break;  // nothing to squeeze, so keeping more rows changes nothing
            }
        }
        return best;
        };
        let best = null;
        for (const limits of CARD_LIMITS) if ((best = search(limits))) break;
        probes.forEach(p => p.remove());
        if (!best) return clearCards(c);
        c.classList.add('is-laid');
        let y = 0;
        best.rows.forEach((r, gi) => {
            let x = 0;
            const mh = best.shown[gi];
            best.groups[gi].forEach((i, j) => {
                cards[i].style.cssText = `left:${x}px;top:${y}px;width:${r.ws[j]}px;height:${mh + r.t}px;--mh:${mh}px`;
                fitSizes(cards[i], r.ws[j], mh, cards[i].classList.contains('card--contain'));
                x += r.ws[j] + gap;
            });
            y += mh + r.t + gap;
        });
    };
    const cardsWatch = new ResizeObserver(entries => entries.forEach(e => fitCards(e.target)));
    document.querySelectorAll('.cards').forEach(c => cardsWatch.observe(c));

    // Fires when a preview opens (display:none -> visible) and on every resize
    const galleryWatch = new ResizeObserver(entries => entries.forEach(e => fitGallery(e.target)));
    document.querySelectorAll('.gallery').forEach(g => {
        galleryWatch.observe(g);
        g.querySelectorAll('video').forEach(v => v.addEventListener('loadedmetadata', () => fitGallery(g)));
    });

    // Videos download and play only while visible (hidden previews are display:none)
    const onScreen = new IntersectionObserver(entries => entries.forEach(e =>
        e.isIntersecting ? e.target.play().catch(() => {}) : e.target.pause()));
    document.querySelectorAll('video[data-autoplay]').forEach(v => onScreen.observe(v));

    // Reading wall: pick the column count that draws the covers largest while every tile fits the pane,
    // but never let a cover get smaller than the slider's size (MIN_COVER by default); past that the wall scrolls.
    // A series tile takes two cells and is a little taller (4:3 across two cells).
    const MIN_COVER = 150;
    // the cover size slider beside the StoryGraph line: the smallest cover allowed (bigger = fewer, larger covers)
    const zoom = document.querySelector('.wall-zoom input');
    let coverMin = MIN_COVER;   // not remembered: every visit starts at the default
    if (zoom) {
        zoom.value = coverMin;
        zoom.addEventListener('input', () => {
            coverMin = +zoom.value;
            document.querySelectorAll('.wall').forEach(fitWall);
        });
    }
    // Group by genre: each genre's covers in a box of their own (data-genre, from books.py). The wall is newest
    // first, so a group's first tile is its latest read, and the boxes follow that order: whatever is being read now
    // leads. Books with no genre go last, under "Other". Year markers step aside; off puts everything back as built.
    const genreSwitch = document.querySelector('.wall-genre input');
    if (genreSwitch) {
        const wall = genreSwitch.closest('.wall');
        const tiles = [...wall.querySelectorAll('.tile')];
        const marked = tiles.filter(t => t.classList.contains('tile--year'));
        genreSwitch.checked = false;   // as built, unless the address says otherwise (?group=genre, at the bottom)
        // The shuffle: every cover lifts off with a little tilt and flies to its new place, genre by genre, while
        // the boxes draw in around them (and back to the timeline when switched off). Only covers in view fly;
        // ones arriving from out of view drop in. A second click mid-shuffle starts from where things are.
        let flying = [];
        const view = () => {
            const r = wall.getBoundingClientRect();
            return twoPane.matches ? r : { top: 0, bottom: innerHeight };   // phones: the page scrolls, not the wall
        };
        const shuffle = (before, viewBefore) => {
            const after = tiles.map(t => t.getBoundingClientRect()), viewAfter = view();
            const seen = (r, v) => r.width && r.bottom > v.top && r.top < v.bottom;
            const groupOf = new Map();
            wall.querySelectorAll('.wall-group').forEach((g, gi) => {
                g.querySelectorAll('.tile').forEach((t, i) => groupOf.set(t, [gi, i]));
                // only the outline and the name fade in: the box's covers are mid-flight inside it
                const timing = { duration: 500, delay: 200 + gi * 90, easing: 'cubic-bezier(.2, .8, .2, 1)', fill: 'backwards' };
                flying.push(g.animate([{ borderColor: 'transparent' }, {}], timing),
                            g.animate([{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }],
                                      { ...timing, pseudoElement: '::before' }));
            });
            let order = 0;
            tiles.forEach((el, k) => {
                const a = before[k], n = after[k];
                if (!seen(n, viewAfter)) return;   // lands out of view: no need to fly
                const [gi, i] = groupOf.get(el) || [0, order];
                order++;
                const delay = Math.min(gi * 90 + i * 22, 700);
                if (!seen(a, viewBefore) || !n.width) {   // came from out of view: drop into place
                    flying.push(el.animate([{ opacity: 0, transform: 'translateY(-24px) scale(.85)' }, { opacity: 1, transform: 'none' }],
                        { duration: 500, delay: delay + 200, easing: 'cubic-bezier(.2, .8, .2, 1)', fill: 'backwards' }));
                    return;
                }
                const dx = a.left - n.left, dy = a.top - n.top, sx = a.width / n.width, sy = a.height / n.height;
                const tilt = (k * 37 % 9) - 4;   // -4..4 degrees, the same each time
                el.style.zIndex = 5;
                const f = el.animate([
                    { transformOrigin: '0 0', transform: `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})` },
                    { transformOrigin: '0 0', offset: .45, boxShadow: '0 22px 40px rgb(0 0 0 / 45%)',
                      transform: `translate(${dx * .5}px, ${dy * .5 - 36}px) scale(${(sx + 1) / 2 * 1.06}, ${(sy + 1) / 2 * 1.06}) rotate(${tilt}deg)` },
                    { transformOrigin: '0 0', transform: 'none' },
                ], { duration: 720, delay, easing: 'cubic-bezier(.45, 0, .2, 1)', fill: 'backwards' });
                f.finished.then(() => el.style.removeProperty('z-index'), () => el.style.removeProperty('z-index'));
                flying.push(f);
            });
        };
        groupWall = (on, instant) => {
            genreSwitch.checked = grouped = on;
            flying.forEach(f => f.cancel());   // positions are measured without any flight in progress
            flying = [];
            const calm = instant || matchMedia('(prefers-reduced-motion: reduce)').matches;
            endFill(wall);
            const before = calm ? null : tiles.map(t => t.getBoundingClientRect()), viewBefore = calm ? null : view();
            wall.querySelectorAll('.wall-group').forEach(g => g.remove());
            marked.forEach(t => t.classList.toggle('tile--year', !on));
            wall.classList.toggle('is-grouped', on);
            if (on) {
                const groups = new Map();
                tiles.forEach(t => {
                    const g = t.dataset.genre || '';
                    if (!groups.has(g)) groups.set(g, []);
                    groups.get(g).push(t);
                });
                const other = groups.get('');
                groups.delete('');
                if (other) groups.set('', other);   // no genre: last, whatever its dates
                wall.append(...[...groups].map(([g, ts]) => {
                    const box = document.createElement('section');
                    box.className = 'wall-group';
                    box.dataset.genre = g || 'Other';
                    box.setAttribute('aria-label', g || 'Other');
                    box.append(...ts);
                    return box;
                }));
            } else {
                wall.append(...tiles);   // after the head, which stays first
            }
            wall.scrollTop = 0;
            fitWall(wall);
            if (before) shuffle(before, viewBefore);
            syncUrl();   // /books/?group=genre
        };
        genreSwitch.addEventListener('change', () => groupWall(genreSwitch.checked));
    }
    // Tell the browser how wide a cover is really drawn, so it loads the 200px file at the default size and
    // only fetches the 400px one once zoomed in (or on a high-density screen). Rounded up to 20px steps so
    // dragging the slider doesn't rewrite every image on each pixel; a browser never swaps back to a smaller file.
    const setSizes = (wall, cell) => {
        const px = Math.ceil(cell / 20) * 20 + 'px';
        if (wall.dataset.sizes === px) return;
        wall.dataset.sizes = px;
        wall.querySelectorAll('img[srcset]').forEach(img => { img.sizes = px; });
    };
    // Filling the shelf: covers load from the network in any order, so instead of popping in at random they
    // drop in one at a time in reading order. Each waits for its own images (at most 1.2s, so one slow file
    // can't hold up the shelf); covers out of view go straight in. A new fill (reselecting the pin) restarts it.
    let fillRun = 0;
    const fillWall = () => {
        const wall = reading?.querySelector('.wall');
        if (!wall) return;
        const tiles = [...wall.querySelectorAll('.tile')];
        const run = ++fillRun;
        tiles.forEach(t => t.classList.remove('is-in'));
        if (matchMedia('(prefers-reduced-motion: reduce)').matches) { wall.classList.remove('is-filling'); return; }
        wall.classList.add('is-filling');
        let k = 0;
        const next = () => {
            if (run !== fillRun) return;
            if (k >= tiles.length) { setTimeout(() => run === fillRun && wall.classList.remove('is-filling'), 500); return; }
            const tile = tiles[k];
            // what's on screen: the wall scrolls on the desktop, the page does on phones
            const w = wall.getBoundingClientRect(), r = tile.getBoundingClientRect();
            const seen = r.bottom > Math.max(w.top, 0) && r.top < Math.min(w.bottom, innerHeight);
            const go = () => {
                if (run !== fillRun || tile.classList.contains('is-in')) return;
                tile.classList.add('is-in');
                k++;
                seen ? setTimeout(next, 30) : next();
            };
            const waiting = seen ? [...tile.querySelectorAll('img')].filter(img => !img.complete) : [];
            if (!waiting.length) return go();
            const check = () => waiting.every(img => img.complete) && go();
            waiting.forEach(img => {
                img.addEventListener('load', check, { once: true });
                img.addEventListener('error', check, { once: true });
            });
            setTimeout(go, 1200);
        };
        next();
    };
    // stop a fill part way and show every cover (regrouping moves covers the fill hasn't reached into view)
    const endFill = wall => {
        fillRun++;
        wall.querySelectorAll('.tile').forEach(t => t.classList.add('is-in'));
        wall.classList.remove('is-filling');
    };
    // a year marker's hairline runs from its cover to the end of the last column, not on into the pane's margin
    const yearLine = (el, col, cols, cellW, gap) => {
        if (el.classList.contains('tile--year')) el.style.setProperty('--line', (cols - col) * cellW + (cols - col - 1) * gap + 'px');
    };
    const fitWall = wall => {
        const pad = getComputedStyle(wall);
        const head = wall.querySelector('.wall-head');   // the StoryGraph line + slider: the wall's first row
        const W = wall.clientWidth - parseFloat(pad.paddingLeft) - parseFloat(pad.paddingRight),
              H = wall.clientHeight - parseFloat(pad.paddingTop) - parseFloat(pad.paddingBottom) - (head ? head.offsetHeight : 0);
        if (!W || !wall.clientWidth) return;
        // grouped by genre, each box is its own grid (same columns, a little narrower) that starts at column one
        const boxes = [...wall.querySelectorAll('.wall-group')];
        const runs = boxes.length ? boxes.map(g => [...g.querySelectorAll('.tile')]) : [[...wall.querySelectorAll('.tile')]];
        const bs = boxes.length && getComputedStyle(boxes[0]);
        const inset = bs ? ['paddingLeft', 'paddingRight', 'borderLeftWidth', 'borderRightWidth'].reduce((t, k) => t + parseFloat(bs[k]), 0) : 0,
              insetY = bs ? ['paddingTop', 'paddingBottom', 'borderTopWidth', 'borderBottomWidth'].reduce((t, k) => t + parseFloat(bs[k]), 0) : 0;
        // keep reading order exact: a series that would start in the last column takes one cell, not two
        const fold = (cols, cellW, gapX) => runs.forEach(run => {
            let at = 0;
            run.forEach(el => {
                const series = el.classList.contains('tile--series');
                const narrow = series && at % cols === cols - 1;
                el.classList.toggle('tile--narrow', narrow);
                yearLine(el, at % cols, cols, cellW, gapX);
                at += series && !narrow ? 2 : 1;
            });
        });
        if (!twoPane.matches) {   // phones: CSS picks the columns; only fold a series that would start in the last one
            const grid = boxes[0] || wall;
            const tracks = getComputedStyle(grid).gridTemplateColumns.split(' ');
            setSizes(wall, parseFloat(tracks[0]) || 120);
            fold(tracks.length, parseFloat(tracks[0]) || 0, parseFloat(getComputedStyle(grid).columnGap) || 0);
            return;
        }
        if (!H) return;
        const cellsOf = run => run.reduce((t, el) => t + (el.classList.contains('tile--series') ? 2 : 1), 0);
        const counts = runs.map(cellsOf), cells = Math.max(...counts, 0);
        const Wi = W - inset;   // the width the covers get (inside the boxes, when grouped)
        const gap = Math.round(Math.min(14, Math.max(6, W / 110)));
        const rowGap = gap + 16;   // room for the year labels
        let cols = 2;
        for (let c = 2; c <= cells; c++) {
            cols = c;
            const w = (Wi - gap * (c - 1)) / c;
            const rows = counts.reduce((t, n) => t + Math.ceil(n / c), 0);
            if (rows * (w * 1.5 + rowGap) + boxes.length * insetY <= H) break;
        }
        cols = Math.max(2, Math.min(cols, Math.floor((Wi + gap) / (coverMin + gap))));
        const cellW = (Wi - gap * (cols - 1)) / cols;
        fold(cols, cellW, gap);
        wall.style.setProperty('--row-gap', rowGap + 'px');
        wall.style.setProperty('--cols', cols);
        wall.style.setProperty('--gap', gap + 'px');
        setSizes(wall, cellW);
        // bigger covers fan out further on hover (1 at the default size)
        wall.style.setProperty('--fan', Math.max(1, ((W - gap * (cols - 1)) / cols / MIN_COVER) ** 1.5).toFixed(2));
    };
    // Expand / collapse: refitting on every frame of the sidebar's slide made the covers jump between column
    // counts, and waiting for the slide to end left a gap. Instead the final layout is measured up front
    // (the class flipped once with the slide switched off), the grid is held at those final columns, and every
    // cover flies from where it was to where it will be, in step with the slide (same duration and easing).
    let frozen = null, settleTimer = 0, flights = [];
    const settle = () => {
        clearTimeout(settleTimer);
        flights.forEach(f => f.finish());
        flights = [];
        if (!frozen) return;
        const wall = frozen;
        frozen = null;
        wall.style.removeProperty('grid-template-columns');
        fitWall(wall);
    };
    const rects = els => els.map(el => el.getBoundingClientRect());
    morphWall = on => {
        settle();   // a quick second toggle finishes the first one
        const root = document.documentElement;
        const wall = reading.querySelector('.wall');
        if (!wall?.clientWidth || !twoPane.matches || matchMedia('(prefers-reduced-motion: reduce)').matches) return false;
        const cs = getComputedStyle(root);
        const duration = parseFloat(cs.transitionDuration) * 1000;
        const easing = cs.transitionTimingFunction.split(/,(?![^(]*\))/)[0];
        if (!duration) return false;
        const tiles = [...wall.querySelectorAll('.tile')], scroll = wall.scrollTop;
        const before = rects(tiles), viewBefore = wall.getBoundingClientRect();
        // the end state, measured without the slide
        root.style.transition = 'none';
        root.classList.toggle('reading-wide', on);
        fitWall(wall);
        wall.scrollTop = scroll;
        const cols = getComputedStyle(wall).gridTemplateColumns;   // final column sizes, in px
        const viewAfter = wall.getBoundingClientRect(), after = rects(tiles);
        // back to the start, then run the slide for real with the grid held at the final columns
        root.classList.toggle('reading-wide', !on);
        getComputedStyle(root).getPropertyValue('--split');
        root.style.removeProperty('transition');
        getComputedStyle(root).getPropertyValue('--split');
        wall.style.gridTemplateColumns = cols;
        frozen = wall;
        root.classList.toggle('reading-wide', on);
        wall.scrollTop = scroll;
        const start = rects(tiles);   // final grid, at the slide's first frame
        const seen = (r, v) => r.width && r.bottom > v.top && r.top < v.bottom;
        tiles.forEach((el, k) => {
            const a = before[k], n = start[k];
            if (!n.width || !(seen(a, viewBefore) || seen(after[k], viewAfter))) return;   // only covers you can see
            const from = `translate(${a.left - n.left}px, ${a.top - n.top}px) scale(${a.width / n.width}, ${a.height / n.height})`;
            flights.push(el.animate([{ transformOrigin: '0 0', transform: from }, { transformOrigin: '0 0', transform: 'none' }],
                                    { duration, easing }));
        });
        settleTimer = setTimeout(settle, duration + 80);   // fallback if transitionend doesn't come
        return true;
    };
    document.documentElement.addEventListener('transitionend', e => {
        if (e.target === document.documentElement && e.propertyName === '--split') settle();
    });
    const wallWatch = new ResizeObserver(entries => entries.forEach(e => e.target !== frozen && fitWall(e.target)));
    document.querySelectorAll('.wall').forEach(w => wallWatch.observe(w));

    // Reading wall hover card: title, author, when, and the description, placed beside the cover
    // (right if there's room, else left), kept inside the pane
    document.querySelectorAll('.plate--reading').forEach(plate => {
        const card = plate.querySelector('.wall-card');
        const wall = plate.querySelector('.wall');
        if (!card || !wall) return;
        const line = (cls, text) => {
            if (!text) return null;
            const el = document.createElement(cls === 'title' ? 'h4' : 'p');
            el.className = 'wall-card__' + cls;
            el.textContent = text;
            return el;
        };
        let shown = null;
        const hide = () => { card.hidden = true; card.classList.remove('is-on'); shown = null; };
        // src: the tile itself, or one cover of a series fan (its own title, author, when, description)
        const show = (tile, src = tile) => {
            if (src === shown) return;
            shown = src;
            const d = { ...tile.dataset, ...src.dataset };
            const kicker = d.series ? `${d.series} · ${d.count}` : '';
            card.replaceChildren(...[line('kicker', kicker), line('title', d.book), line('author', d.author),
                line('when', d.when), line('desc', d.desc)].filter(Boolean));
            card.hidden = false;
            const p = plate.getBoundingClientRect(), t = tile.getBoundingClientRect();
            const cw = card.offsetWidth, ch = card.offsetHeight, gap = 14;
            let x = t.right + gap - p.left;
            if (x + cw > p.width - 8) x = t.left - gap - cw - p.left;
            x = Math.max(8, Math.min(x, p.width - cw - 8));
            const y = Math.max(8, Math.min(t.top - p.top, p.height - ch - 8));
            card.style.transform = `translate(${x}px, ${y}px)`;
            card.classList.remove('is-on');
            void card.offsetWidth;   // restart the fade
            card.classList.add('is-on');
        };
        // Tilt and light, as on /reading/: the cover under the mouse leans toward it and a soft light follows.
        // One light per tile (made here, not in the markup): over a single cover, or in a fan over the cover on top
        // only (the one being read, or the latest read); the edge slivers behind it don't tilt. The light copies
        // that cover's --j, so the same CSS places and lifts it. Mouse only, and not with reduced motion.
        const tiltable = matchMedia('(hover: hover) and (pointer: fine)').matches && !matchMedia('(prefers-reduced-motion: reduce)').matches;
        const lightOf = tile => {
            let light = tile.querySelector('.tile__light');
            if (!light) {
                light = Object.assign(document.createElement('span'), { className: 'tile__light' });
                const fan = tile.querySelector('.tile__fan');
                fan ? fan.prepend(light) : tile.append(light);   // first in a fan: keeps its :nth-last-child rules on the covers
            }
            return light;
        };
        const TILT = ['--rx', '--ry', '--gx', '--gy'];
        let tilted = [];
        const untilt = () => { tilted.forEach(el => TILT.forEach(v => el.style.removeProperty(v))); tilted = []; };
        const tilt = (cover, light, e) => {
            if (!tiltable || !cover) return;
            const r = cover.getBoundingClientRect();
            const x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
            const vals = { '--rx': (-y * 16).toFixed(2) + 'deg', '--ry': (x * 20).toFixed(2) + 'deg',
                           '--gx': ((x + .5) * 100).toFixed(1) + '%', '--gy': ((y + .5) * 100).toFixed(1) + '%' };
            if (!tilted.includes(cover)) { untilt(); tilted = [cover, light]; }
            [cover, light].forEach(el => Object.entries(vals).forEach(([k, v]) => el.style.setProperty(k, v)));
        };
        // Series fans: the cover under the mouse pops up and the card shows that book
        let picked = null;
        const pick = img => {
            if (img === picked) return;
            picked?.classList.remove('is-picked');
            if (picked) lightOf(picked.closest('.tile')).classList.remove('is-on', 'is-top');
            picked = img;
            img?.classList.add('is-picked');
            if (img && tiltable && isTop(img)) {
                const light = lightOf(img.closest('.tile'));
                light.style.setProperty('--j', img.style.getPropertyValue('--j'));
                light.classList.add('is-on', 'is-top');   // the top cover has its own lift in the CSS
            }
        };
        // the fan's top cover: the last read one (drawn above the rest)
        const isTop = img => {
            const read = img.parentElement.querySelectorAll('img:not(.is-ahead)');
            return read[read.length - 1] === img;
        };
        wall.addEventListener('pointermove', e => {
            const tile = e.target.closest('.tile');
            if (!tile) return;
            if (!tile.classList.contains('tile--series')) {
                pick(null); show(tile);
                tilt(tile.querySelector(':scope > img'), lightOf(tile), e);
                return;
            }
            // the cover that would be on top at this x if nothing were lifted: resting layout (offsetLeft ignores
            // transforms), read covers stack later-on-top, upcoming ones sit behind them nearest-first
            const fan = tile.querySelector('.tile__fan');
            const x = e.clientX - fan.getBoundingClientRect().left;
            const rank = img => img.classList.contains('is-ahead') ? -(+img.style.getPropertyValue('--j')) : 1000 + +img.style.getPropertyValue('--j');
            const img = [...fan.querySelectorAll('img')]
                .filter(im => x >= im.offsetLeft && x < im.offsetLeft + im.offsetWidth)
                .reduce((a, b) => !a || rank(b) > rank(a) ? b : a, null);
            pick(img ?? null);
            show(tile, img && img.dataset.book ? img : tile);
            if (img && isTop(img)) tilt(img, lightOf(tile), e); else untilt();
        });
        wall.addEventListener('pointerover', e => {
            const tile = e.target.closest('.tile');
            if (tile && !tile.classList.contains('tile--series')) show(tile);
        });
        const fanImgs = tile => [...tile.querySelectorAll('.tile__fan img')];
        const showPicked = (tile, img) => show(tile, img?.dataset.book ? img : tile);
        wallUI = {
            enter(tile, fromEnd) {
                const imgs = fanImgs(tile);
                const img = imgs.length ? imgs[fromEnd ? imgs.length - 1 : 0] : null;
                pick(img);
                showPicked(tile, img);
            },
            step(tile, dir) {
                const imgs = fanImgs(tile);
                const at = imgs.indexOf(picked);
                const next = at < 0 ? null : imgs[at + dir];
                if (!next) return false;
                pick(next);
                showPicked(tile, next);
                return true;
            },
        };
        wall.addEventListener('pointerout', e => {
            const tile = e.target.closest('.tile--series');
            if (tile && !tile.contains(e.relatedTarget)) pick(null);
        });
        wall.addEventListener('pointerleave', () => { untilt(); if (!wall.contains(document.activeElement)) hide(); });
        wall.addEventListener('focusin', e => {
            const tile = e.target.closest('.tile');
            if (tile) { shown = null; show(tile); }
        });
        wall.addEventListener('focusout', e => {
            if (isFan(e.target) && !e.target.contains(e.relatedTarget)) pick(null);
            if (!wall.contains(e.relatedTarget)) hide();
        });
        wall.addEventListener('scroll', () => {
            const tile = document.activeElement?.closest?.('.tile');
            if (tile && wall.contains(tile)) { shown = null; showPicked(tile, picked && tile.contains(picked) ? picked : null); } else hide();
        }, { passive: true });
    });

    // Phones and touch screens: tapping a cover highlights it and opens a sheet at the bottom with its title,
    // author, when and description, and a More link to its entry on /reading/ (what a tap used to open
    // straight away). A second tap on the same cover shows it large above the sheet; a third tap (on the large
    // cover or the book), the ×, or a tap anywhere else closes both. Swiping the sheet or the large cover sideways
    // steps to the next or previous book.
    if (reading) {
        const sheet = Object.assign(document.createElement('div'), { className: 'wall-sheet', hidden: true });
        sheet.setAttribute('role', 'dialog');
        sheet.setAttribute('aria-label', 'Book details');
        document.body.append(sheet);
        const big = Object.assign(document.createElement('div'), { className: 'wall-big', hidden: true });
        big.setAttribute('aria-hidden', 'true');   // a bigger copy of a cover; the sheet says what it is
        const bigImg = Object.assign(document.createElement('img'), { alt: '', decoding: 'async' });
        // the cover leans toward the finger with a soft light under it, like the mouse does on desktop
        const card = Object.assign(document.createElement('span'), { className: 'wall-big__card' });
        card.append(bigImg, Object.assign(document.createElement('span'), { className: 'wall-big__light' }));
        big.append(card);
        const still = matchMedia('(prefers-reduced-motion: reduce)');
        const lean = t => {
            if (still.matches) return;
            const r = card.getBoundingClientRect();
            const x = Math.max(-.5, Math.min(.5, (t.clientX - r.left) / r.width - .5));
            const y = Math.max(-.5, Math.min(.5, (t.clientY - r.top) / r.height - .5));
            card.classList.add('is-leaning');
            card.style.setProperty('--rx', `${(-y * 16).toFixed(2)}deg`);
            card.style.setProperty('--ry', `${(x * 20).toFixed(2)}deg`);
            card.style.setProperty('--gx', `${((x + .5) * 100).toFixed(1)}%`);
            card.style.setProperty('--gy', `${((y + .5) * 100).toFixed(1)}%`);
        };
        const unlean = () => { card.classList.remove('is-leaning'); ['--rx', '--ry'].forEach(k => card.style.removeProperty(k)); };
        big.addEventListener('touchstart', e => lean(e.touches[0]), { passive: true });
        big.addEventListener('touchmove', e => lean(e.touches[0]), { passive: true });
        big.addEventListener('touchend', unlean, { passive: true });
        big.addEventListener('touchcancel', unlean, { passive: true });
        document.body.append(big);
        let tapped = null;   // the tapped cover: a single tile, or one cover inside a series fan
        // moving: another book replaces this one (a swipe), so the large cover stays up
        const closeSheet = (moving = false) => {
            sheet.hidden = true;
            if (!moving) big.hidden = true;
            tapped?.classList.remove('is-tapped');
            tapped?.closest('.tile')?.classList.remove('is-fanned');
            tapped = null;
        };
        const imgOf = cover => cover.matches('img') ? cover : cover.querySelector(':scope > img');
        // the large cover fills the screen above the sheet; srcset and a wide sizes pick the sharpest file
        const showBig = (cover, dir = 0) => {
            const img = imgOf(cover);
            if (!img) return false;
            bigImg.removeAttribute('srcset');
            bigImg.src = img.currentSrc || img.src;   // already loaded: shows at once, the sharper one swaps in
            // fit the space between the top of the screen and the sheet, keeping the cover's shape
            const bottom = sheet.offsetHeight + parseFloat(getComputedStyle(sheet).bottom);
            big.style.bottom = `${bottom}px`;
            const w = +img.getAttribute('width') || 2, h = +img.getAttribute('height') || 3;
            const k = Math.min((innerWidth - 32) / w, (innerHeight - bottom - 32) / h);
            bigImg.style.width = `${Math.round(w * k)}px`;
            bigImg.style.height = `${Math.round(h * k)}px`;
            bigImg.sizes = bigImg.style.width;
            // the 800px copy when books.py has one (a wider source), alongside the wall's 200/400
            bigImg.srcset = img.dataset.big ? `${img.srcset}, ${img.dataset.big} ${img.dataset.big.match(/-(\d+)\.webp$/)[1]}w` : img.srcset;
            big.hidden = false;
            big.classList.remove('is-on', 'is-next', 'is-prev');
            void big.offsetWidth;
            big.classList.add(dir > 0 ? 'is-next' : dir < 0 ? 'is-prev' : 'is-on');
            return true;
        };
        const el = (tag, cls, text) => text ? Object.assign(document.createElement(tag), { className: 'wall-sheet__' + cls, textContent: text }) : null;
        const wallEl = reading.querySelector('.wall');
        // every book on the wall in page order: a single tile is one book, a fan is each of its covers (read
        // books oldest first, then the ones ahead), so a swipe steps through a series one book at a time
        const books = () => [...wallEl.querySelectorAll('.tile')].flatMap(t => {
            const fan = t.querySelector('.tile__fan');
            return fan ? [...fan.querySelectorAll('img')] : [t];
        });
        // dir: 0 for a tap, 1 / -1 when a swipe brought it in (the sheet slides in from that side)
        const openSheet = (cover, dir = 0) => {
            const tile = cover.closest('.tile');
            closeSheet(true);
            tapped = cover;
            cover.classList.add('is-tapped');
            // like the arrow keys on desktop: the series being looked at fans out, the one left behind folds up
            // (a tap focuses the tile, which fans it too; drop that focus when a swipe moves on)
            if (document.activeElement?.closest?.('.tile') && !tile.contains(document.activeElement)) document.activeElement.blur();
            if (cover !== tile) tile.classList.add('is-fanned');
            const d = { ...tile.dataset, ...(cover === tile ? {} : cover.dataset) };
            const more = Object.assign(document.createElement('a'), { className: 'wall-sheet__more', href: tile.href, textContent: 'More' });
            more.insertAdjacentHTML('beforeend', '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h9.5M8.5 3.5 13 8l-4.5 4.5"/></svg>');
            const close = Object.assign(document.createElement('button'), { className: 'wall-sheet__close', type: 'button', textContent: '×' });
            close.setAttribute('aria-label', 'Close');
            close.addEventListener('click', () => closeSheet());
            const actions = Object.assign(document.createElement('div'), { className: 'wall-sheet__actions' });
            actions.append(more, close);
            sheet.replaceChildren(...[el('p', 'kicker', d.series ? `${d.series} · ${d.count}` : ''), el('h4', 'title', d.book),
                el('p', 'author', d.author), el('p', 'when', d.when), el('p', 'desc', d.desc), actions].filter(Boolean));
            sheet.hidden = false;
            sheet.classList.remove('is-on', 'is-next', 'is-prev');
            void sheet.offsetWidth;   // replay the slide-in for each book
            sheet.classList.add(dir > 0 ? 'is-next' : dir < 0 ? 'is-prev' : 'is-on');
            if (!big.hidden && !showBig(cover, dir)) big.hidden = true;   // (the page behind still follows, below)
            // keep the cover in sight above the sheet (it covers the bottom of the screen): a swipe onto another
            // row, or a tap on a cover low on the screen, scrolls just enough. Up and down only: scrollIntoView
            // would also slide the page sideways to fit a fanned cover past the edge, and a clipped edge is fine.
            // (sizes from layout, so the sheet's slide-in doesn't skew them)
            const r = cover.getBoundingClientRect();
            const bottom = innerHeight - sheet.offsetHeight - parseFloat(getComputedStyle(sheet).bottom) - 16;
            const dy = r.top < 16 ? r.top - 16 : r.bottom > bottom ? Math.min(r.bottom - bottom, r.top - 16) : 0;
            if (dy) scrollBy({ top: dy, behavior: 'smooth' });
        };
        wallEl?.addEventListener('click', e => {
            if (twoPane.matches) return;   // desktop: the hover card shows this, and a click opens /reading/
            const tile = e.target.closest('.tile');
            if (!tile) return;
            e.preventDefault();
            // in a fan, the cover under the finger (whatever is drawn on top there); a tap on the label or the
            // gaps means the fan's top cover
            const fan = tile.querySelector('.tile__fan');
            const cover = !fan ? tile
                : e.target.matches('.tile__fan > img') ? e.target
                : [...fan.querySelectorAll('img:not(.is-ahead)')].pop() || fan.querySelector('img');
            // first tap: details; second: the cover large too; third: close both
            if (cover !== tapped) openSheet(cover);
            else if (!big.hidden || !showBig(cover)) closeSheet();
        });
        big.addEventListener('click', () => closeSheet());
        // swipe the sheet sideways for the next (left) or previous (right) book, like flipping cards
        // (on the large cover too)
        let touch = null;
        for (const pad of [sheet, big]) {
            pad.addEventListener('touchstart', e => {
                touch = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
            }, { passive: true });
            pad.addEventListener('touchend', e => {
                if (!touch || !tapped) return;
                const dx = e.changedTouches[0].clientX - touch.x, dy = e.changedTouches[0].clientY - touch.y;
                touch = null;
                if (Math.abs(dx) < 50 || Math.abs(dx) < Math.abs(dy) * 1.5) return;   // a tap or a scroll
                if (pad === big) e.preventDefault();   // a swipe isn't the tap that closes it (no click follows)
                const list = books(), step = dx < 0 ? 1 : -1;
                const next = list[list.indexOf(tapped) + step];
                if (next) openSheet(next, step);
            }, { passive: pad !== big });
        }
        document.addEventListener('click', e => {
            if (!sheet.hidden && !sheet.contains(e.target) && !big.contains(e.target) && !e.target.closest('.wall .tile')) closeSheet();
        });
        addEventListener('keydown', e => { if (e.key === 'Escape') closeSheet(); });
        twoPane.addEventListener('change', () => closeSheet());
        new MutationObserver(() => { if (!document.documentElement.classList.contains('reading-mobile')) closeSheet(); })
            .observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    }

    new ResizeObserver(place).observe(list);
    // Open the tab named in the link (falls back to the first project; drops unknown/hidden ids)
    // a reload starts at the top: no restored page scroll, and the wall back at its first row
    // (some browsers also restore the scroll of inner boxes like the wall)
    if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
    const toTop = () => document.querySelectorAll('.wall').forEach(w => { w.scrollTop = 0; });
    toTop();
    // Firefox restores those after the load event, so reset once more then, unless you've already scrolled
    let moved = false;
    ['wheel', 'touchstart', 'keydown'].forEach(t => addEventListener(t, () => { moved = true; }, { once: true, passive: true }));
    addEventListener('load', () => moved || requestAnimationFrame(toTop), { once: true });
    const start = tabFromUrl();
    // 404.html (same layout): the pane shows the "checked out" note and nothing is selected until you pick
    // something; the address keeps the missing path, which the note's slip names
    const lost = document.querySelector('.lost');
    if (lost) {
        let path = location.pathname;
        try { path = decodeURI(path); } catch { /* keep it encoded */ }
        lost.querySelector('.lost__path').textContent = path;
        lost.querySelector('.lost__when').textContent = new Date().toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
        document.querySelector('.intro')?.after(lost);   // phones: right under the header
        projects[active].classList.remove('is-active');
        document.documentElement.classList.add('lost-on');
    } else select(start);
    // ?tab=reading&wide=1 opens the wall already expanded (desktop; phones ignore it)
    if (projects[start] === reading && new URLSearchParams(location.search).get('wide') === '1') setWide(true, true);
    // ?group=genre opens the wall grouped by genre
    if (projects[start] === reading && new URLSearchParams(location.search).get('group') === 'genre') groupWall?.(true, true);
    writeUrl = true;
    // phones / touch screens: ?tab=reading opens the wall in place of the project list (header stays in view)
    if (projects[start] === reading && !twoPane.matches) {
        document.documentElement.classList.add('reading-mobile');
        fillWall();
        pin?.setAttribute('aria-expanded', 'true');
    } else if (start !== HOME && !twoPane.matches) projects[start].scrollIntoView({ block: 'start' });  // phones: jump to its band
    if (!lost) syncUrl();   // tidy the address: /books/ for the wall, drops a ?wide=1 or ?group= that didn't apply
    document.documentElement.classList.remove('booting');   // laid out: show the page (see the <head> script)
    requestAnimationFrame(() => requestAnimationFrame(() => document.documentElement.classList.add('ready')));
})();
