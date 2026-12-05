// ES3 lint: the R-30iA iPendant browser runs old (ES3-level) JavaScript. Fails (exit 1) on any ES5+ syntax or library
// call in a page's JS: every <script> block and every inline handler the page writes (onclick="..." in strings).
// 1. acorn, ecmaVersion 3, allowReserved false: let/const, arrows, template strings, getters, object trailing commas.
// 2. AST walk: banned methods and globals, Array indexOf (String indexOf only on a value that is certainly a string).
// 3. Tokens: array trailing commas; reserved words used as property names (a.class, {default: 1}).
// Usage: node check_es3.js PAGE.STM   (needs the acorn package: npm install in the karel-checker folder)
const fs = require('fs'), path = require('path');
let acorn; try { acorn = require('acorn'); } catch (e) { acorn = require(path.join(__dirname, '..', '..', 'node_modules', 'acorn')); }
const file = process.argv[2]; if (!file) { console.log('usage: check_es3.js PAGE.STM'); process.exit(2); }
const page = fs.readFileSync(file, 'utf8');
const BAN_M = ['forEach', 'map', 'filter', 'some', 'every', 'reduce', 'reduceRight', 'trim', 'trimLeft', 'trimRight', 'trimStart', 'trimEnd',
  'bind', 'toISOString', 'toJSON', 'includes', 'startsWith', 'endsWith', 'repeat', 'padStart', 'padEnd', 'find', 'findIndex', 'fill',
  'copyWithin', 'entries', 'values', 'flat', 'flatMap', 'codePointAt', 'normalize', 'addEventListener', 'removeEventListener',
  'getElementsByClassName', 'querySelector', 'querySelectorAll', 'dispatchEvent', 'preventDefault', 'stopPropagation'];
const BAN_P = ['textContent', 'classList', 'dataset', 'firstElementChild', 'lastElementChild', 'nextElementSibling', 'previousElementSibling', 'childElementCount'];
const BAN_G = { JSON: 1, Promise: 1, Map: 1, Set: 1, WeakMap: 1, Symbol: 1, Proxy: 1, Reflect: 1, localStorage: 1, sessionStorage: 1, requestAnimationFrame: 1 };
const BAN_S = { Object: ['keys', 'create', 'defineProperty', 'defineProperties', 'getPrototypeOf', 'freeze', 'seal', 'assign', 'getOwnPropertyNames', 'getOwnPropertyDescriptor', 'preventExtensions', 'isFrozen', 'isSealed', 'isExtensible', 'entries', 'values'],
  Array: ['isArray', 'from', 'of'], Date: ['now'], Number: ['isNaN', 'isFinite', 'isInteger', 'parseFloat', 'parseInt'], String: ['fromCodePoint', 'raw'] };
const RES = ('break case catch continue default delete do else finally for function if in instanceof new return switch this throw try typeof var void while with ' +
  'abstract boolean byte char class const debugger double enum export extends final float goto implements import int interface long native package private ' +
  'protected public short static super synchronized throws transient volatile null true false').split(' ');
let fails = [], nScr = 0, nHnd = 0;
function line(src, pos) { return src.slice(0, pos).split('\n').length; }
function isStr(n) {  // certainly a string: a string literal, '' + x, location.search / href / hash, or s.substr/substring/toLowerCase/... of one
  if (!n) return false;
  if (n.type === 'Literal') return typeof n.value === 'string';
  if (n.type === 'BinaryExpression' && n.operator === '+') return isStr(n.left) || isStr(n.right);
  if (n.type === 'MemberExpression' && !n.computed && n.object.type === 'Identifier' && n.object.name === 'location') return ['search', 'href', 'hash', 'pathname'].indexOf(n.property.name) >= 0;
  if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && !n.callee.computed && ['substr', 'substring', 'toLowerCase', 'toUpperCase', 'slice', 'replace', 'charAt'].indexOf(n.callee.property.name) >= 0) return isStr(n.callee.object);
  if (n.type === 'CallExpression' && n.callee.type === 'Identifier' && n.callee.name === 'String') return true;
  return false;
}
function walk(n, src, where) {
  if (!n || typeof n.type !== 'string') return;
  if (n.type === 'MemberExpression' && !n.computed) {
    const p = n.property.name;
    if (n.object.type === 'Identifier' && BAN_S[n.object.name] && BAN_S[n.object.name].indexOf(p) >= 0) fails.push(where + ' line ' + line(src, n.start) + ': ' + n.object.name + '.' + p + ' (not in ES3)');
    if (BAN_P.indexOf(p) >= 0) fails.push(where + ' line ' + line(src, n.start) + ': .' + p + ' (not in old IE)');
  }
  if (n.type === 'Identifier' && BAN_G[n.name]) fails.push(where + ' line ' + line(src, n.start) + ': ' + n.name + ' (not in ES3 / old IE)');
  if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && !n.callee.computed) {
    const p = n.callee.property.name;
    if (BAN_M.indexOf(p) >= 0) fails.push(where + ' line ' + line(src, n.start) + ': .' + p + '() (not in ES3 / old IE)');
    if ((p === 'indexOf' || p === 'lastIndexOf') && !isStr(n.callee.object))
      fails.push(where + ' line ' + line(src, n.start) + ': .' + p + '() on a value not certainly a string (Array ' + p + ' is not in ES3: loop, or coerce a string with \'\' + x)');
  }
  for (const k in n) { if (k === 'type' || k === 'start' || k === 'end') continue; const v = n[k];
    if (Array.isArray(v)) v.forEach(c => walk(c, src, where)); else if (v && typeof v.type === 'string') walk(v, src, where); }
}
function check(src, where) {
  let toks = [], ast;
  try { ast = acorn.parse(src, { ecmaVersion: 3, allowReserved: false, onToken: toks }); }
  catch (e) {
    if (!/reserved/.test(e.message)) { fails.push(where + ': ES3 syntax error: ' + e.message + ' at line ' + (e.loc ? e.loc.line : '?')); return; }
    toks = []; ast = acorn.parse(src, { ecmaVersion: 3, allowReserved: true, onToken: toks });   // go on, and list every reserved word used as a name below
  }
  toks.forEach(function (t) { var w = src.slice(t.start, t.end); if (t.type.label === 'name' && RES.indexOf(w) >= 0) fails.push(where + ' line ' + line(src, t.start) + ': ES3 reserved word used as a name: ' + w); });
  walk(ast, src, where);
  for (let i = 0; i + 1 < toks.length; i++) {
    const a = toks[i], b = toks[i + 1], c = toks[i + 2];
    if (a.type.label === ',' && (b.type.label === ']' || b.type.label === '}')) fails.push(where + ' line ' + line(src, a.start) + ': trailing comma (old IE: wrong array length or syntax error)');
    if (a.type.label === '.' && RES.indexOf(src.slice(b.start, b.end)) >= 0) fails.push(where + ' line ' + line(src, b.start) + ': reserved word as property name .' + src.slice(b.start, b.end));
    if ((a.type.label === '{' || a.type.label === ',') && c && c.type.label === ':' && RES.indexOf(src.slice(b.start, b.end)) >= 0 && b.type.label !== 'string')
      fails.push(where + ' line ' + line(src, b.start) + ': reserved word as object key ' + src.slice(b.start, b.end));
  }
  return ast;
}
const re = /<script[^>]*>([\s\S]*?)<\/script>/g; let m; const hs = {};
while ((m = re.exec(page))) {
  nScr++; const ast = check(m[1], 'script ' + nScr);
  // inline handlers written by the page: on...="code" inside string literals
  (function grab(n) { if (!n || typeof n.type !== 'string') return;
    if (n.type === 'Literal' && typeof n.value === 'string') { const r2 = /\bon[a-z]+=["']([^"']+)/g; let h; while ((h = r2.exec(n.value))) hs[h[1]] = 1; }
    for (const k in n) { const v = n[k]; if (Array.isArray(v)) v.forEach(grab); else if (v && typeof v.type === 'string') grab(v); } })(ast);
}
const st = page.replace(/<script[^>]*>[\s\S]*?<\/script>/g, ''); const r3 = /\son[a-z]+\s*=\s*["']([^"']+)/g; let h3; while ((h3 = r3.exec(st))) hs[h3[1]] = 1;
for (const h in hs) { nHnd++; let c = h.replace(/[(,+]\s*$/, ''); if (/\($/.test(h) || /,$/.test(h) || /\+$/.test(h)) continue;  // a handler cut where the page adds a value: its call name is in the script
  check(c, 'handler "' + h + '"'); }
fails = fails.filter((v, i, a) => a.indexOf(v) === i);
fails.forEach(f => console.log('FAIL ' + f));
console.log('ES3 lint: scripts ' + nScr + ', inline handlers ' + nHnd + ', problems ' + fails.length + (fails.length ? '  FAIL' : '  PASS'));
process.exit(fails.length ? 1 : 0);
