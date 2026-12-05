"""Shared-value checks: one value, one meaning, everywhere.
  - a CONST declared in several KAREL programs has the same value in all of them;
  - the build number is the same in every program, in the TP build-check calls and on the page;
  - page variables named in page_consts equal their KAREL CONSTs;
  - the result codes (KAREL CONSTs with result_prefix) are exactly the keys of the page's result table."""
import re
from . import kl_inc, page as pg


def karel_consts(proj):
    """{const name (lower): {program: value}} over every program, includes expanded"""
    out = {}
    for p in kl_inc.programs(proj.karel):
        t = kl_inc.text(p, proj.get('external_includes', []))
        sect = None
        for raw in t.replace('\r\n', '\n').split('\n'):
            l = re.sub(r'--.*', '', raw).strip()
            if not l: continue
            u = l.upper()
            if u in ('CONST', 'VAR', 'TYPE') or u.startswith(('ROUTINE', 'BEGIN')): sect = u; continue
            if sect == 'CONST':
                m = re.match(r"(\w+)\s*=\s*('[^']*'|-?[\d.]+|TRUE|FALSE)$", l, re.I)
                if m:
                    v = m.group(2)
                    v = v.strip("'") if v.startswith("'") else (v.upper() == 'TRUE') if v.upper() in ('TRUE', 'FALSE') else (float(v) if '.' in v else int(v))
                    out.setdefault(m.group(1).lower(), {})[p.stem.upper()] = v
    return out


def run(proj):
    bad = []; kc = karel_consts(proj)
    for n, d in sorted(kc.items()):
        if len(set(map(repr, d.values()))) > 1: bad.append('CONST %s differs: %s' % (n.upper(), ', '.join('%s %r' % kv for kv in sorted(d.items()))))
    bn = proj.get('build_const')
    if bn:
        progs = {p.stem.upper() for p in kl_inc.programs(proj.karel)}
        have = kc.get(bn.lower(), {})
        for p in sorted(progs - set(have)): bad.append('%s: no CONST %s' % (p, bn))
        builds = set(have.values())
        vc = proj.get('version_call')
        if vc and proj.tp:
            for f in sorted(proj.tp.glob('*')):
                if f.suffix.lower() != '.ls': continue
                for prog, v in re.findall(r"CALL\s+(\w+)\('%s',\s*(-?\d+)" % vc, f.read_bytes().decode('ascii', 'replace')):
                    if {int(v)} != builds: bad.append('%s: CALL %s(%s, %s) but %s is %s' % (f.name, prog, vc, v, bn, sorted(builds)))
    pc = proj.get('page_consts') or {}
    rp, rt = proj.get('result_prefix'), proj.get('page_result_table')
    if (pc or rt) and proj.page:
        exprs = list(pc) + (["(function(){var k,a=[];for(k in %s)a.push(+k);return a;})()" % rt] if rt else [])
        vals = pg.evaluate(proj.page, exprs)
        for (jsn, kn), v in zip(pc.items(), vals):
            kv = set(kc.get(kn.lower(), {}).values())
            if kv != {v}: bad.append('page %s = %r but KAREL %s = %s' % (jsn, v, kn, sorted(kv)))
        if rt:
            codes = {next(iter(set(d.values()))) for n, d in kc.items() if n.upper().startswith(rp.upper())}
            page_codes = set(vals[-1])
            for c in sorted(codes - page_codes): bad.append('result code %d has no text in the page table %s' % (c, rt))
            for c in sorted(page_codes - codes): bad.append('page table %s has %d, which no KAREL program defines' % (rt, c))
    for b in bad: print('CONSTS:', b)
    print('CONSTS: %d shared names checked  %s (%d problems)' % (len(kc), 'PASS' if not bad else 'FAIL', len(bad)))
    return len(bad)
