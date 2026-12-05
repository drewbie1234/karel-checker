"""Planted-fault (mutation) runner: proves the checks catch the faults they are meant to catch.

For each mutation it copies the project to a private temporary folder, makes one small change (find the
text, which must occur exactly once in that file, and replace it), runs the check command on the copy and
expects it to FAIL.  First it runs the command on an unchanged copy, which must PASS.  A mutation the
checks do not catch is reported, and the run exits 1.  The temporary folders are removed at the end.

Mutations file (JSON):
  {"command": "shell command; {dir} is the project copy, {checker} the karel-checker folder",
   "mutations": [{"name": "...", "file": "karel/X.kl", "find": "...", "replace": "...", "why": "...",
                  "command": "(optional: a command for this one only)"}]}
In find / replace, \n matches the file's own line ends (CRLF or LF).
Usage: python3 -m kcheck mutate PROJECT_DIR MUTATIONS.json [--only name,name]"""
import json, pathlib, shutil, subprocess, sys, tempfile

CHECKER = pathlib.Path(__file__).resolve().parent.parent


def _copy(src, dst):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns('.git', 'node_modules', '__pycache__'))


def _run(cmd, d, timeout):
    c = cmd.replace('{dir}', str(d)).replace('{checker}', str(CHECKER))
    try:
        r = subprocess.run(['bash', '-c', c], cwd=str(CHECKER), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, 'timed out'
    out = r.stdout + r.stderr
    lines = [l.strip() for l in out.splitlines() if l.startswith(('FAIL', 'ERROR')) or 'Error:' in l or ': FAIL' in l]
    msg = lines[0] if lines else ((out.strip().splitlines() or [''])[-1])
    return r.returncode, (msg or 'a static check failed (exit %d)' % r.returncode)[:150]


def apply(d, m):
    f = pathlib.Path(d) / m['file']
    b = f.read_bytes().decode('latin-1')
    nl = '\r\n' if '\r\n' in b else '\n'
    find, rep = m['find'].replace('\n', nl), m['replace'].replace('\n', nl)
    n = b.count(find)
    if n != 1: raise ValueError('%s: "find" occurs %d times in %s (must be once)' % (m['name'], n, m['file']))
    f.write_bytes(b.replace(find, rep).encode('latin-1'))


def run(project, mfile, only=None, timeout=300):
    M = json.loads(pathlib.Path(mfile).read_text())
    muts = [m for m in M['mutations'] if not only or m['name'] in only]
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='kcheck_mut_')); bad = 0
    try:
        base = tmp / 'base'; _copy(project, base)
        rc, first = _run(M['command'], base, timeout)
        print('%s unchanged copy: exit %s %s' % ('ok  ' if rc == 0 else 'FAIL', rc, '' if rc == 0 else '| ' + first), flush=True)
        if rc != 0: print('MUTATE: the unchanged project must pass first'); return 1
        for k, m in enumerate(muts, 1):
            d = tmp / ('m%d' % k); _copy(project, d)
            try: apply(d, m)
            except ValueError as e: print('FAIL %s' % e); bad += 1; shutil.rmtree(d, ignore_errors=True); continue
            rc, first = _run(m.get('command', M['command']), d, timeout)
            caught = rc not in (0, None)
            bad += not caught
            print('%s %-34s %s' % ('ok  ' if caught else 'FAIL', m['name'], ('caught | ' + first) if caught else 'NOT CAUGHT (exit %s)' % rc), flush=True)
            shutil.rmtree(d, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('MUTATE: %d planted faults, %d not caught  %s' % (len(muts), bad, 'PASS' if not bad else 'FAIL'))
    return 1 if bad else 0
