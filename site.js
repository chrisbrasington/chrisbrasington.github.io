/* Portfolio page behaviour: tab selection and shareable ?tab= links, keyboard browsing,
   the lightbox, gallery layout, and on-screen-only video playback.
   Loaded at the end of <body> in index.html, so the page markup already exists when it runs. */
(() => {
    document.documentElement.classList.add('js');
    const projects = [...document.querySelectorAll('.project')];

    // Rows show the first few tags; the full stack moves into the preview
    const MAX_TAGS = 2, SEP = ' · ';
    projects.forEach(p => {
        const tech = p.querySelector('.row .tech');
        const tags = tech.textContent.split(SEP).map(t => t.trim());
        if (tags.length <= MAX_TAGS) return;
        tech.title = tags.join(', ');
        tech.textContent = tags.slice(0, MAX_TAGS).join(SEP);
        if (p.querySelector('.plate--group')) return; // cards already list their own tech
        const stack = document.createElement('p');
        stack.className = 'stack';
        stack.textContent = tags.join(SEP);
        const desc = p.querySelector('.desc');
        desc ? desc.after(stack) : p.querySelector('.plate').prepend(stack);
    });

    const rows = projects.map(p => p.querySelector('.row'));
    const list = document.querySelector('.projects');
    const cursor = document.querySelector('.cursor');
    const twoPane = matchMedia('(min-width: 960px) and (hover: hover)');
    let active = 0, timer;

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
        box.classList.remove('is-zoomed');
        box.scrollTo(0, 0);
    };
    const openZoom = link => {
        zoomItems = [...link.closest('.cards, .gallery').querySelectorAll('[data-zoom]')];
        opener = link;
        showZoom(zoomItems.indexOf(link));
        box.hidden = false;
        box.querySelector('.lightbox__close').focus();
    };
    const closeZoom = () => {
        if (box.hidden) return;
        box.hidden = true;
        boxImg.removeAttribute('src');
        stopVideo();
        opener?.focus({ preventScroll: true });
    };

    document.addEventListener('click', e => {
        const link = e.target.closest('[data-zoom]');
        if (!link || e.ctrlKey || e.metaKey || e.shiftKey) return;  // modified clicks open the file
        e.preventDefault();
        openZoom(link);
    });
    // Click the image to toggle fit / actual size; clicks on the video are for its controls;
    // click anywhere else (except the caption) to close
    box.addEventListener('click', e => {
        if (boxCaption.contains(e.target)) return;
        const nav = e.target.closest('.lightbox__nav');
        if (nav) { showZoom(zoomAt + +nav.dataset.step); return; }
        if (e.target === boxImg) box.classList.toggle('is-zoomed');
        else if (e.target !== boxVideo) closeZoom();
    });

    const place = () => {
        const y = rows[active].getBoundingClientRect().top - list.getBoundingClientRect().top;
        cursor.style.setProperty('--y', y + 'px');
    };
    const select = i => {
        clearTimeout(timer);
        closeZoom();
        projects[active].classList.remove('is-active');
        active = i;
        projects[i].classList.add('is-active');
        document.documentElement.style.setProperty('--c', projects[i].style.getPropertyValue('--pc'));
        place();
        if (writeUrl) setTabInUrl(i === 0 ? null : projects[i].dataset.tab);
    };

    // Shareable links: the selected tab lives in ?tab=ID. replaceState (not push) so
    // hovering through the list doesn't flood the back button with history entries.
    let writeUrl = false;
    const setTabInUrl = id => {
        const url = new URL(location.href);
        if (url.searchParams.get('tab') === id) return;
        id ? url.searchParams.set('tab', id) : url.searchParams.delete('tab');
        try { history.replaceState(null, '', url); } catch { /* e.g. some browsers on file:// */ }
    };
    const tabFromUrl = () => {
        const id = new URLSearchParams(location.search).get('tab');
        const i = projects.findIndex(p => p.dataset.tab === id);
        return i < 0 ? 0 : i;
    };

    rows.forEach((row, i) => {
        // A short delay so crossing other rows on the way to the preview doesn't change it
        row.addEventListener('pointerenter', () => {
            clearTimeout(timer);
            timer = setTimeout(() => i !== active && select(i), 70);
        });
        row.addEventListener('pointerleave', () => clearTimeout(timer));
        row.addEventListener('click', () => i !== active && select(i));
        projects[i].addEventListener('focusin', () => i !== active && select(i));
    });

    const wrap = i => (i + rows.length) % rows.length;  // the list loops: past the last row is the first
    addEventListener('keydown', e => {
        // Arrow keys, plus WASD and j/k/l
        const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
        const updown = { ArrowDown: 1, s: 1, j: 1, ArrowUp: -1, w: -1, k: -1 }[key];
        const right = key === 'ArrowRight' || key === 'd' || key === 'l';
        const left = key === 'ArrowLeft' || key === 'a';
        // Enter opens the link that goes with what is showing, in a new tab
        const openLink = a => { if (!a) return false; e.preventDefault(); window.open(a.href, '_blank', 'noopener'); return true; };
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
        const onRow = rows.includes(document.activeElement);
        // Right opens the selected project's first image or card enlarged
        if (e.key === 'Enter' && onRow && openLink(projects[active].querySelector('.plate > .links a[href]'))) return;
        if (right && (onRow || document.activeElement === document.body || projects[active].contains(document.activeElement))) {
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

    // Gallery: try every column count and keep the one that draws the images largest.
    // Rows split the height evenly; each image is scaled to fit its cell without cropping.
    const ratioOf = item => {
        const m = item.querySelector('img, video');
        const w = +m.getAttribute('width') || m.videoWidth, h = +m.getAttribute('height') || m.videoHeight;
        return w && h ? w / h : 16 / 9;
    };
    const fitGallery = g => {
        const items = [...g.children], n = items.length;
        const W = g.clientWidth, H = g.clientHeight;
        if (!twoPane.matches || !n || !W || !H) return;
        const gap = parseFloat(getComputedStyle(g).columnGap) || 0;
        const ratios = items.map(ratioOf);
        let best = 1, bestArea = 0;
        for (let cols = 1; cols <= n; cols++) {
            const rows = Math.ceil(n / cols);
            const w = (W - gap * (cols - 1)) / cols, h = (H - gap * (rows - 1)) / rows;
            if (w <= 0 || h <= 0) continue;
            const area = ratios.reduce((sum, r) => sum + (w / h > r ? h * h * r : w * w / r), 0);
            if (area > bestArea) { bestArea = area; best = cols; }
        }
        g.style.setProperty('--cols', best);
    };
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

    new ResizeObserver(place).observe(list);
    // Open the tab named in the link (falls back to the first; drops unknown/hidden ids)
    const start = tabFromUrl();
    select(start);
    writeUrl = true;
    setTabInUrl(start === 0 ? null : projects[start].dataset.tab);
    if (start && !twoPane.matches) projects[start].scrollIntoView({ block: 'start' });  // phones: jump to its band
    requestAnimationFrame(() => requestAnimationFrame(() => document.documentElement.classList.add('ready')));
})();
