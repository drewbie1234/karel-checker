"""Command line: python3 -m kcheck <command> ...

  strict [--crlf] FILE.kl ...                 strict KAREL source check
  sem    --config C [--project D]             KAREL semantic check (includes expanded)
  text   --config C [--project D]             ASCII / CRLF / banned words
  ls     --config C [--project D]             TP (.ls) checks
  consts --config C [--project D]             shared constants, build number, result codes
  es3    PAGE.STM                             ES3 lint of the page JavaScript
  all    --config C [--project D]             strict + sem + text + ls + consts + es3
  fit    PROJECT_DIR CASES.json [--png DIR] [--only a,b]
  mutate PROJECT_DIR MUTATIONS.json [--only a,b]"""
import argparse, pathlib, subprocess, sys
from . import strict, sem, text, ls_check, consts, fit, mutate, kl_inc
from .project import Project

ES3 = pathlib.Path(__file__).with_name('es3') / 'check_es3.js'


def es3(page):
    r = subprocess.run(['node', str(ES3), str(page)], capture_output=True, text=True)
    sys.stdout.write(r.stdout + r.stderr)
    return 0 if r.returncode == 0 else 1


def run_all(P):
    fails = []
    files = [str(p) for p in sorted(P.karel.glob('*')) if p.suffix.lower() == '.kl']
    if strict.main(['--crlf'] + files): fails.append('strict')
    if sem.run(P.karel, P.get('external_includes', []), P.get('external_names', [])): fails.append('sem')
    if text.run(P.dir, P.get('banned_words', [])): fails.append('text')
    if P.tp and ls_check.run(P): fails.append('ls')
    if consts.run(P): fails.append('consts')
    if P.page and es3(P.page): fails.append('es3')
    print('ALL: %s' % ('PASS' if not fails else 'FAIL: ' + ', '.join(fails)))
    return 1 if fails else 0


def main(argv):
    if not argv or argv[0] in ('-h', '--help'): print(__doc__); return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == 'strict': return strict.main(rest)
    if cmd == 'es3': return es3(rest[0])
    if cmd == 'fit':
        a = argparse.ArgumentParser(prog='kcheck fit'); a.add_argument('project'); a.add_argument('cases'); a.add_argument('--png'); a.add_argument('--only')
        o = a.parse_args(rest); return fit.run(o.project, o.cases, o.png, o.only.split(',') if o.only else None)
    if cmd == 'mutate':
        a = argparse.ArgumentParser(prog='kcheck mutate'); a.add_argument('project'); a.add_argument('mutations'); a.add_argument('--only')
        o = a.parse_args(rest); return mutate.run(o.project, o.mutations, o.only.split(',') if o.only else None)
    a = argparse.ArgumentParser(prog='kcheck ' + cmd); a.add_argument('--config', required=True); a.add_argument('--project')
    o = a.parse_args(rest); P = Project(o.config, o.project)
    if cmd == 'sem': return 1 if sem.run(P.karel, P.get('external_includes', []), P.get('external_names', [])) else 0
    if cmd == 'text': return 1 if text.run(P.dir, P.get('banned_words', [])) else 0
    if cmd == 'ls': return 1 if ls_check.run(P) else 0
    if cmd == 'consts': return 1 if consts.run(P) else 0
    if cmd == 'all': return run_all(P)
    print(__doc__); return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
