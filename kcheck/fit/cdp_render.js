// Headless Chrome driven through the DevTools protocol, for the screen-fit check.
// One Chrome for the whole run.  stdin: one JSON line per case {url, png, expr, w, h, wait};
// stdout: one JSON line per case {value} (the value of expr after the page loaded and waited `wait` ms).
// The temporary profile folder is removed on exit.  Needs Node 22+ (fetch and WebSocket built in) and Chrome.
'use strict';
const cp = require('child_process'), fs = require('fs'), path = require('path'), os = require('os'), rl = require('readline');
const CHROME = process.env.KCHECK_CHROME || 'google-chrome';
const UD = fs.mkdtempSync(path.join(process.env.TMPDIR || os.tmpdir(), 'kcheck_cdp_'));
let ch;
function killAll() { try { if (ch) process.kill(-ch.pid, 'SIGKILL'); } catch (e) { try { ch.kill('SIGKILL'); } catch (e2) {} } }
function cleanup() { killAll(); try { fs.rmSync(UD, {recursive: true, force: true}); } catch (e) {} }
// Chrome's helper processes can still write to the profile for a moment after it is told to stop, so
// close it properly, wait for it to end, then remove the profile (and try again if it reappears).
async function finish(code) {
  const ended = new Promise(r => { if (!ch || ch.exitCode !== null || ch.signalCode) r(); else ch.once('exit', r); });
  try { if (ws) ws.send(JSON.stringify({id: ++id, method: 'Browser.close'})); } catch (e) {}
  await Promise.race([ended, sleep(3000)]);
  killAll(); await sleep(300);
  for (let i = 0; i < 10 && fs.existsSync(UD); i++) { try { fs.rmSync(UD, {recursive: true, force: true}); } catch (e) {} await sleep(200); }
  process.exit(code);
}
process.on('exit', cleanup);
ch = cp.spawn(CHROME, ['--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--window-size=800,600',
  '--no-first-run', '--disk-cache-size=1048576', '--remote-debugging-port=0', '--user-data-dir=' + UD, 'about:blank'], {stdio: ['ignore', 'ignore', 'ignore'], detached: true});
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }
async function port() {
  for (let i = 0; i < 300; i++) { try { return fs.readFileSync(path.join(UD, 'DevToolsActivePort'), 'utf8').split('\n')[0]; } catch (e) { await sleep(100); } }
  throw new Error('Chrome did not start (no DevToolsActivePort)');
}
let ws, id = 0; const wait = {};
function send(method, params, sid) {
  return new Promise((res, rej) => { const i = ++id; wait[i] = {res, rej}; const m = {id: i, method, params: params || {}}; if (sid) m.sessionId = sid; ws.send(JSON.stringify(m)); });
}
async function main() {
  const p = await port();
  const v = await (await fetch('http://127.0.0.1:' + p + '/json/version')).json();
  ws = new WebSocket(v.webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && wait[m.id]) { const w = wait[m.id]; delete wait[m.id]; m.error ? w.rej(new Error(JSON.stringify(m.error))) : w.res(m.result); } };
  const t = await send('Target.createTarget', {url: 'about:blank'});
  const s = (await send('Target.attachToTarget', {targetId: t.targetId, flatten: true})).sessionId;
  await send('Page.enable', {}, s);
  try { await send('Emulation.setScrollbarsHidden', {hidden: true}, s); } catch (e) {}
  process.stdout.write(JSON.stringify({ready: 1}) + '\n');
  const r = rl.createInterface({input: process.stdin});
  for await (const line of r) {
    if (!line.trim()) continue;
    const q = JSON.parse(line); let value = null, error = '';
    try {
      await send('Emulation.setDeviceMetricsOverride', {width: q.w || 640, height: q.h || 360, deviceScaleFactor: 1, mobile: false}, s);
      await send('Page.navigate', {url: 'about:blank'}, s); await sleep(20);
      await send('Page.navigate', {url: q.url}, s);
      for (let i = 0; i < 100; i++) {
        await sleep(50);
        const e = await send('Runtime.evaluate', {expression: 'document.readyState', returnByValue: true}, s);
        if (e.result && e.result.value === 'complete') break;
      }
      await sleep(q.wait || 300);
      const e = await send('Runtime.evaluate', {expression: q.expr, returnByValue: true}, s);
      if (e.exceptionDetails) error = JSON.stringify(e.exceptionDetails.exception || e.exceptionDetails).slice(0, 300);
      else value = e.result.value;
      if (q.png) { const sh = await send('Page.captureScreenshot', {format: 'png'}, s); fs.writeFileSync(q.png, Buffer.from(sh.data, 'base64')); }
    } catch (err) { error = String(err); }
    process.stdout.write(JSON.stringify({value, error}) + '\n');
  }
  await finish(0);
}
main().catch(e => { process.stderr.write(String(e) + '\n'); finish(2); });
