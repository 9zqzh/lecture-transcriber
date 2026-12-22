#!/usr/bin/env python3
"""Smoke-test a built study book in a headless browser (needs Playwright).

Usage:
  python check_book.py path/to/index.html [--shots DIR] [--quick]

Opens every page (home, each topic at every level, flashcards, practice, test, glance sheet,
patterns, sources) at a desktop and a phone size and reports:
  - JavaScript errors and console errors
  - interactives that failed to load, and stepper input errors
  - pages wider than the phone screen (sideways scrolling)
  - diagram text that shrinks below 11px on a phone
  - math that did not render (only when KaTeX could load)
It also starts a test, answers a question, submits, and checks the results page.
With --shots it saves screenshots so you can look at them with an image viewer.
Exit code 1 if anything is broken.
"""
import argparse, os, pathlib, re, shutil, sys

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('Playwright is not installed: pip install playwright && playwright install chromium')
    sys.exit(2)


def launch(p):
    try:
        return p.chromium.launch()
    except Exception:
        for exe in ('google-chrome', 'chromium', 'chromium-browser', 'chrome'):
            path = shutil.which(exe)
            if path:
                return p.chromium.launch(executable_path=path)
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('html')
    ap.add_argument('--shots', help='folder for screenshots')
    ap.add_argument('--quick', action='store_true', help='only the simple level and fewer pages')
    a = ap.parse_args()
    if not os.path.isfile(a.html):
        print(f'No file at {a.html}. Build the book first: python build.py BOOK_DIR')
        sys.exit(2)
    url =pathlib.Path(a.html).resolve().as_uri()  # file:///E:/... on Windows, file:///home/... elsewhere
    problems = []
    if a.shots:
        os.makedirs(a.shots, exist_ok=True)
    with sync_playwright() as p:
        br = launch(p)
        for label, vp in (('desktop', {'width': 1280, 'height': 900}), ('phone', {'width': 390, 'height': 844})):
            ctx = br.new_context(viewport=vp, device_scale_factor=1)
            page = ctx.new_page()
            logs = []
            page.on('pageerror', lambda e: logs.append('JS error: ' + str(e)))
            page.on('console', lambda m: logs.append('console: ' + m.text) if m.type == 'error' and 'katex' not in m.text.lower() and 'ERR_' not in m.text else None)
            page.goto(url + '#home')
            page.wait_for_timeout(600)
            info = page.evaluate('() => ({topics: (StudyBook.book.topics||[]).map(t=>t.id), levels: Array.from(document.querySelectorAll("#lvlWide button")).length, katex: !!window.katex})')
            routes = ['#home'] + ['#t-' + t for t in info['topics']] + ['#cards', '#practice', '#test', '#glance', '#patterns', '#sources']
            if a.quick:
                routes = routes[:3] + routes[-6:]
            nlev = max(1, info['levels'])
            for r in routes:
                levels = range(nlev) if r.startswith('#t-') and not a.quick else [0]
                for li in levels:
                    logs.clear()
                    page.goto(url + r)
                    if nlev > 1:
                        page.evaluate(f'() => {{ const b = document.querySelectorAll("#lvlWide button")[{li}]; if (b && b.getAttribute("aria-pressed") !== "true") b.click(); }}')
                    page.wait_for_timeout(350)
                    where = f'[{label}] {r}' + (f' level {li + 1}' if r.startswith('#t-') and nlev > 1 else '')
                    bad = page.evaluate('''() => {
                        const out = [];
                        document.querySelectorAll('.callout.warning .ct').forEach(e => { if (/Missing interactive|failed to load/.test(e.textContent)) out.push(e.parentElement.textContent.trim().slice(0, 160)); });
                        document.querySelectorAll('.werr').forEach(e => { if (e.textContent.trim()) out.push('Interactive input error: ' + e.textContent.trim()); });
                        if (document.documentElement.scrollWidth > innerWidth + 2) {
                          let worst = null; document.querySelectorAll('main *').forEach(el => { const r = el.getBoundingClientRect(); if (r.right > innerWidth + 2 && (!worst || r.right > worst.r)) { let p = el.parentElement, scroll = false; while (p) { const s = getComputedStyle(p).overflowX; if (s === 'auto' || s === 'scroll' || s === 'hidden') { scroll = true; break; } p = p.parentElement; } if (!scroll) worst = {r: r.right, d: el.tagName + '.' + el.className}; } });
                          if (worst) out.push('Page is wider than the screen (' + document.documentElement.scrollWidth + 'px); widest element: ' + worst.d);
                        }
                        if (innerWidth < 500) { let n = 0, min = 99; document.querySelectorAll('main svg text').forEach(e => { const sv = e.ownerSVGElement, vb = sv.viewBox && sv.viewBox.baseVal, w = sv.getBoundingClientRect().width; if (!w || !e.getBBox().width) return; const px = parseFloat(getComputedStyle(e).fontSize) * (vb && vb.width ? w / vb.width : 1); if (px < 11) { n++; min = Math.min(min, px); } }); if (n) out.push(n + ' diagram label(s) are smaller than 11px on a phone (smallest ' + min.toFixed(1) + 'px). Redesign the diagram for a 340px width or stack it vertically on narrow screens.'); }
                        if (window.katex) { const raw = document.querySelectorAll('.m.raw').length; if (raw) out.push(raw + ' formula(s) failed to render; check the TeX'); }
                        return out; }''')
                    for b in bad + logs:
                        problems.append(f'{where}: {b}')
                    if a.shots and (li == 0 or label == 'phone'):
                        name = re.sub(r'[^a-z0-9]+', '-', (label + r + str(li)).lower()).strip('-')
                        page.screenshot(path=os.path.join(a.shots, name + '.png'), full_page=True)
            # test flow
            logs.clear()
            page.goto(url + '#test')
            page.wait_for_timeout(300)
            if page.locator('#startT').count():
                page.click('#startT')
                page.wait_for_timeout(300)
                opt = page.locator('.ans .opt').first
                if opt.count():
                    opt.click()
                else:
                    inp = page.locator('.ans input, .ans textarea').first
                    if inp.count():
                        inp.fill('1')
                page.click('#subT')
                page.wait_for_timeout(200)
                page.locator('#modal-root .btn.pri').click()
                page.wait_for_timeout(400)
                if not page.locator('text=Test results').count():
                    problems.append(f'[{label}] test mode: results page did not appear')
                if a.shots:
                    page.screenshot(path=os.path.join(a.shots, f'{label}-test-results.png'), full_page=True)
            for b in logs:
                problems.append(f'[{label}] test mode: {b}')
            ctx.close()
        br.close()
    if not info['katex']:
        print('Note: KaTeX did not load (no internet here?), so math was shown as plain TeX. Build with --offline to check math rendering.')
    if problems:
        print(f'{len(problems)} problem(s):')
        for x in dict.fromkeys(problems):
            print(' -', x)
        sys.exit(1)
    print(f'All pages OK at desktop and phone sizes ({len(routes)} pages).')


if __name__ == '__main__':
    main()
