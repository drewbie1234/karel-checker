"""Run the JavaScript of an iPendant page (.STM / .HTM) under Node, without a browser, so a test can call
the page's own functions (its request encoder, its status parser, its message rules) with real inputs.

All <script> blocks are run in one Node vm context with small stand-ins for window, document, location,
setTimeout and XMLHttpRequest (the stand-ins do nothing; window.onload is not called).  Then each
expression given is evaluated and its value returned through JSON.  Keep the page's logic in plain
functions that do not need the DOM, and this can test all of it."""
import json, re, subprocess, pathlib

RUNNER = r'''
const vm = require('vm'), fs = require('fs');
const q = JSON.parse(fs.readFileSync(0, 'utf8'));
const el = () => ({innerHTML: '', className: '', style: {}});
const ctx = {window: {}, location: {search: q.search || ''}, setTimeout: () => 0, clearTimeout: () => 0,
  document: {getElementById: el, createElement: el, getElementsByTagName: () => []},
  XMLHttpRequest: function () { throw new Error('no network in page tests'); }};
vm.createContext(ctx);
for (const s of q.scripts) vm.runInContext(s, ctx);
const out = [];
for (const e of q.exprs) {
  try { const v = vm.runInContext('(' + e + ')', ctx); out.push({ok: true, v: v === undefined ? null : JSON.parse(JSON.stringify(v))}); }
  catch (err) { out.push({ok: false, e: String(err)}); }
}
process.stdout.write(JSON.stringify(out));
'''


def scripts(path):
    t = pathlib.Path(path).read_text(encoding='latin-1')
    return re.findall(r'<script[^>]*>(.*?)</script>', t, re.S | re.I)


class PageError(Exception):
    pass


def evaluate(path, exprs, search='', setup=''):
    """evaluate each JS expression in exprs after the page's scripts (and optional setup code) ran"""
    q = {'scripts': scripts(path) + ([setup] if setup else []), 'exprs': list(exprs), 'search': search}
    r = subprocess.run(['node', '-e', RUNNER], input=json.dumps(q), capture_output=True, text=True, timeout=120)
    if r.returncode != 0: raise PageError(r.stderr.strip()[-800:])
    res = json.loads(r.stdout)
    for e, x in zip(exprs, res):
        if not x['ok']: raise PageError('%s: %s' % (e, x['e']))
    return [x['v'] for x in res]
