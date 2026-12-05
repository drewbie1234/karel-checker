"""TP (.ls) checks: the header names the program and its LINE_COUNT matches; lines are numbered 1..n; every
JMP has its label and no label is defined twice; every CALL names a program of the project (or one listed
as external); MESSAGE texts are at most message_max characters (24 is the usual pendant limit: to be
checked on your controller); every R[n] is a register the KAREL side names in register_consts; with
no_motion, no motion line at all."""
import pathlib, re
from . import tp_eval, kl_inc

MOTION = re.compile(r'^(J|L|C|A)\s+(P|PR)\[', re.I)


def run(proj):
    tp_dir = proj.tp; tot = 0
    names = {p.stem.upper() for p in kl_inc.programs(proj.karel)} if proj.karel else set()
    files = sorted(p for p in pathlib.Path(tp_dir).glob('*') if p.suffix.lower() == '.ls')
    names |= {p.stem.upper() for p in files}
    names |= {n.upper() for n in proj.get('external_programs', [])}
    regs = None
    if proj.get('register_consts'):
        from .consts import karel_consts
        kc = karel_consts(proj)
        regs = set()
        for n in proj.get('register_consts'):
            vals = {v for v in kc.get(n.lower(), {}).values()}
            if not vals: print('LS: register CONST %s not found in the KAREL programs' % n); tot += 1
            regs |= vals
    for p in files:
        pr = []; t = p.read_bytes().decode('ascii', 'replace')
        try:
            prog = tp_eval.TpProg(t, {}, {})
        except tp_eval.TpError as e:
            pr.append(str(e)); prog = None
        if prog:
            if prog.name != p.stem.upper(): pr.append('/PROG %s in file %s' % (prog.name, p.name))
            m = re.search(r'LINE_COUNT\s*=\s*(\d+)', t)
            if not m or int(m.group(1)) != len(prog.L): pr.append('LINE_COUNT %s, %d lines' % (m.group(1) if m else 'missing', len(prog.L)))
            for n, l in enumerate(prog.L, 1):
                for c in re.findall(r'CALL\s+(\w+)', l):
                    if c.upper() not in names: pr.append('line %d: CALL %s: not a program of this project' % (n, c))
                for msg in re.findall(r'MESSAGE\[(.*)\]', l):
                    if len(msg) > proj.get('message_max', 24): pr.append('line %d: MESSAGE of %d characters (max %d)' % (n, len(msg), proj.get('message_max', 24)))
                if regs is not None:
                    for r in re.findall(r'(?<![A-Z])R\[(\d+)', l):
                        if int(r) not in regs: pr.append('line %d: R[%s] is not a panel register' % (n, r))
                if proj.get('no_motion') and MOTION.match(l): pr.append('line %d: motion line' % n)
        for m in pr: print('%s: %s' % (p.name, m))
        print(p.name, 'TP check', 'OK' if not pr else '%d problems' % len(pr))
        tot += len(pr)
    print('LS: %s (%d problems)' % ('PASS' if not tot else 'FAIL', tot))
    return tot
