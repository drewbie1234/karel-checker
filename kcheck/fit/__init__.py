"""Screen-fit check for an iPendant web page.

Renders the page in headless Chrome at the pendant's screen size for each case (a query string the page
understands, for example a demo mode that draws one screen from given values) and measures:
  - regions (CSS selectors such as #app): content taller or wider than the region (scrollHeight /
    scrollWidth over clientHeight / clientWidth), and any visible child that ends outside the region;
  - no-clip elements (CSS class names such as btn): text cut inside the element;
  - every visible element inside the screen size.
Before measuring, every element shown as inline-block is set to block (ib_to_block, on by default): on
the pendant this project was built for, inline-block did not lay out as in a desktop browser, so the
measure uses the stricter layout.  Check this on your own pendant.

A desktop Chrome is not the pendant browser: fonts, line heights and CSS support differ.  Treat a pass
as "fits with a margin on the desktop"; keep a margin of a few pixels and look at the real pendant.

Cases file (JSON): {"page": "web/PAGE.STM", "w": 640, "h": 360, "regions": ["#app"], "noclip": ["btn"],
  "cases": [{"name": "home", "query": "demo=1&scr=home"}, ...]}
Usage: python3 -m kcheck fit PROJECT_DIR CASES.json [--png OUTDIR] [--only name,name]   exit 1 on any
failing case, on no case run, or on fewer cases run than asked."""
import json, os, pathlib, shutil, subprocess, sys, tempfile

MEASURE = r'''(function (cfg) {
  var W = cfg.w, H = cfg.h, out = {ib: 0, fails: []}, all = document.getElementsByTagName('*'), i, r, e, j, k, cs;
  function nm(e) { return e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.className ? '.' + ('' + e.className).split(' ').join('.') : ''); }
  function txt(e) { return ('' + (e.innerText || '')).replace(/\s+/g, ' ').slice(0, 60); }
  function vis(e) { var q = e.getBoundingClientRect(); return q.width > 0 && q.height > 0 && getComputedStyle(e).visibility !== 'hidden'; }
  if (cfg.ib) for (i = 0; i < all.length; i++) if (getComputedStyle(all[i]).display === 'inline-block') { all[i].style.display = 'block'; out.ib++; }
  for (k = 0; k < cfg.regions.length; k++) {
    e = document.querySelector(cfg.regions[k]);
    if (!e) { out.fails.push('region ' + cfg.regions[k] + ' not found'); continue; }
    r = e.getBoundingClientRect();
    if (e.scrollHeight > e.clientHeight + 1) out.fails.push(cfg.regions[k] + ': content ' + e.scrollHeight + ' px high in ' + e.clientHeight);
    if (e.scrollWidth > e.clientWidth + 1) out.fails.push(cfg.regions[k] + ': content ' + e.scrollWidth + ' px wide in ' + e.clientWidth);
    cs = e.getElementsByTagName('*');
    for (j = 0; j < cs.length; j++) { if (!vis(cs[j])) continue; var q = cs[j].getBoundingClientRect();
      if (q.bottom > r.bottom + 1 || q.right > r.right + 1) { out.fails.push(cfg.regions[k] + ': ' + nm(cs[j]) + ' "' + txt(cs[j]) + '" ends outside (' + Math.round(q.right) + ',' + Math.round(q.bottom) + ')'); break; } }
  }
  for (i = 0; i < all.length; i++) {
    e = all[i]; if (!vis(e) || e.tagName === 'HTML' || e.tagName === 'BODY') continue;
    var c = ('' + e.className).split(' ');
    for (k = 0; k < cfg.noclip.length; k++) if (c.indexOf(cfg.noclip[k]) >= 0 && (e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1))
      out.fails.push(nm(e) + ' "' + txt(e) + '": text cut (' + e.scrollWidth + 'x' + e.scrollHeight + ' in ' + e.clientWidth + 'x' + e.clientHeight + ')');
    r = e.getBoundingClientRect();
    if (r.right > W + 1 || r.bottom > H + 1) out.fails.push(nm(e) + ' outside the ' + W + 'x' + H + ' screen');
  }
  return out;
})(%s)'''


def run(project, cases_file, png=None, only=None):
    project = pathlib.Path(project).resolve(); C = json.loads(pathlib.Path(cases_file).read_text())
    page = project / C['page']
    if not page.exists(): print('FIT: page not found: %s' % C['page']); return 1
    cases = [c for c in C['cases'] if not only or c['name'] in only]
    cfg = {'w': C.get('w', 640), 'h': C.get('h', 360), 'regions': C.get('regions', []), 'noclip': C.get('noclip', []), 'ib': C.get('ib_to_block', True)}
    expr = MEASURE % json.dumps(cfg)
    js = pathlib.Path(__file__).with_name('cdp_render.js')
    try: p = subprocess.Popen(['node', str(js)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    except FileNotFoundError: print('FIT: node not found: not run'); return 1
    first = p.stdout.readline()
    if '"ready"' not in first: print('FIT: Chrome did not start: not run (set KCHECK_CHROME to the Chrome binary)'); p.kill(); return 1
    ran = 0; bad = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='kcheck_fit_'))      # a desktop browser shows .STM as text: copy it as .html
    html = tmp / (page.stem + '.html'); shutil.copyfile(page, html)
    try:
        for c in cases:
            url = html.as_uri() + '?' + c['query']
            q = {'url': url, 'expr': expr, 'w': cfg['w'], 'h': cfg['h'], 'wait': C.get('wait_ms', 300)}
            if png: pathlib.Path(png).mkdir(parents=True, exist_ok=True); q['png'] = str(pathlib.Path(png) / (c['name'] + '.png'))
            p.stdin.write(json.dumps(q) + '\n'); p.stdin.flush()
            a = json.loads(p.stdout.readline() or '{"value": null, "error": "no answer"}')
            ran += 1
            if a.get('error') or a.get('value') is None: bad.append(c['name']); print('FAIL %-24s not measured: %s' % (c['name'], a.get('error'))); continue
            v = a['value']
            if v['fails']: bad.append(c['name']); print('FAIL %-24s %s' % (c['name'], ' | '.join(v['fails'][:4])))
            else: print('ok   %-24s ib->block %d' % (c['name'], v['ib']))
    finally:
        try: p.stdin.close(); p.wait(timeout=30)
        except Exception: p.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    print('FIT: %d of %d cases run, %d failing  %s' % (ran, len(cases), len(bad), 'PASS' if ran == len(cases) and ran and not bad else 'FAIL'))
    return 0 if ran == len(cases) and ran and not bad else 1
