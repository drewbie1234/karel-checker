"""A small interpreter for a subset of FANUC TP programs in their ASCII (.ls) form.

It runs the panel-type logic of a TP program (registers, IF / SELECT / JMP / LBL, CALL, WAIT, MESSAGE) so
that a test can drive a launcher loop end to end.  It does NOT model motion: any motion line, frame or
override change, payload, or other instruction it does not know raises TpError, so a test can never pass
by skipping a line silently.

Supported (one statement per numbered line):
  R[n]=expr        expr: numbers, R[n], AR[n], DI[n], DO[n], + - * / DIV MOD and ( )
  IF cond,JMP LBL[k]      IF cond,CALL PROG(args)     cond: comparisons joined by AND / OR
  SELECT R[n]=v,JMP LBL[k]   then  =v,JMP LBL[k]   and  ELSE,JMP LBL[k]
  JMP LBL[k]   LBL[k]   LBL[k:comment]   CALL PROG   CALL PROG(args)   (args: 'text', numbers, R[n], AR[n])
  WAIT x(sec)   WAIT cond   MESSAGE[text]   PAUSE   ABORT   END   ! comments and empty lines
Hooks (a dict): call(name, args) for CALL, tick(seconds) for every WAIT, message(text), pause(), get_di(n),
get_do(n).  tick may raise any exception to stop the run (the harness's way to end an endless loop)."""
import re


class TpError(Exception):
    pass


class TpEnd(Exception):
    pass


def parse(text):
    """the /MN lines of an .ls file as a list of statement strings (index 0 = line 1)"""
    t = text.replace('\r\n', '\n')
    if '/MN' not in t: raise TpError('no /MN section')
    body = t.split('/MN', 1)[1].split('/POS', 1)[0]
    out = []
    for raw in body.split('\n'):
        if not raw.strip(): continue
        m = re.match(r'\s*(\d+):\s*(.*?)\s*;\s*$', raw)
        if not m:
            m2 = re.match(r'\s*(\d+):\s*$', raw)
            if m2: out.append(''); continue
            raise TpError('line not read: ' + raw.strip())
        if int(m.group(1)) != len(out) + 1: raise TpError('line number %s out of order' % m.group(1))
        out.append(m.group(2).strip())
    return out


def name_of(text):
    m = re.search(r'^/PROG\s+(\w+)', text, re.M)
    if not m: raise TpError('no /PROG line')
    return m.group(1).upper()


TOK = re.compile(r"\s*(?:('[^']*')|(\d*\.\d+|\d+)|(<>|<=|>=|[-+*/()=<>\[\],])|([A-Za-z_$][\w$.]*))")
MOTION = re.compile(r'^(J|L|C|A)\s+(P|PR)\[|^(UFRAME_NUM|UTOOL_NUM|UFRAME|UTOOL|OVERRIDE|PAYLOAD|OFFSET|TOOL_OFFSET|SKIP|PR\[|P\[|DO\[|RO\[|GO\[|AO\[|UO\[|SO\[)', re.I)


class TpProg:
    def __init__(s, text, regs, hooks, args=()):
        s.name = name_of(text); s.L = parse(text); s.regs = regs; s.h = hooks; s.args = list(args)
        s.lbl = {}
        for i, l in enumerate(s.L):
            m = re.match(r'LBL\[(\d+)(:[^\]]*)?\]$', l)
            if m:
                k = int(m.group(1))
                if k in s.lbl: raise TpError('LBL[%d] twice' % k)
                s.lbl[k] = i
        for l in s.L:
            for k in re.findall(r'JMP\s+LBL\[(\d+)\]', l):
                if int(k) not in s.lbl: raise TpError('JMP LBL[%s]: no such label' % k)

    # ---- expressions
    def _toks(s, e):
        out = []; i = 0; e = e.strip()
        while i < len(e):
            m = TOK.match(e, i)
            if not m or m.end() == i: raise TpError('cannot read: ' + e[i:])
            i = m.end()
            if m.group(1) is not None: out.append(('s', m.group(1)[1:-1]))
            elif m.group(2) is not None: g = m.group(2); out.append(('n', float(g) if '.' in g else int(g)))
            elif m.group(3) is not None: out.append(('o', m.group(3)))
            else: out.append(('i', m.group(4).upper()))
        return out

    def ev(s, e):
        s._t = s._toks(e); s._i = 0
        v = s._or()
        if s._i != len(s._t): raise TpError('expression: ' + e)
        return v

    def _pk(s): return s._t[s._i] if s._i < len(s._t) else (None, None)

    def _or(s):
        v = s._and()
        while s._pk() == ('i', 'OR'): s._i += 1; w = s._and(); v = bool(v) or bool(w)
        return v

    def _and(s):
        v = s._cmp()
        while s._pk() == ('i', 'AND'): s._i += 1; w = s._cmp(); v = bool(v) and bool(w)
        return v

    def _cmp(s):
        v = s._add(); p = s._pk()
        if p[0] == 'o' and p[1] in ('=', '<>', '<', '>', '<=', '>='):
            s._i += 1; w = s._add()
            return {'=': v == w, '<>': v != w, '<': v < w, '>': v > w, '<=': v <= w, '>=': v >= w}[p[1]]
        return v

    def _add(s):
        v = s._mul()
        while s._pk()[0] == 'o' and s._pk()[1] in '+-':
            o = s._pk()[1]; s._i += 1; w = s._mul(); v = v + w if o == '+' else v - w
        return v

    def _mul(s):
        v = s._un()
        while True:
            p = s._pk()
            if p == ('o', '*'): s._i += 1; v = v * s._un()
            elif p == ('o', '/'): s._i += 1; v = v / s._un()
            elif p == ('i', 'DIV'): s._i += 1; w = s._un(); v = int(v / w)
            elif p == ('i', 'MOD'): s._i += 1; w = s._un(); v = int(v) - int(int(v) / int(w)) * int(w)
            else: return v

    def _un(s):
        if s._pk() == ('o', '-'): s._i += 1; return -s._un()
        return s._atom()

    def _atom(s):
        p = s._pk(); s._i += 1
        if p[0] in ('n', 's'): return p[1]
        if p == ('o', '('):
            v = s._or()
            if s._pk() != ('o', ')'): raise TpError('missing )')
            s._i += 1; return v
        if p[0] == 'i' and p[1] in ('ON', 'OFF'): return p[1] == 'ON'
        if p[0] == 'i' and p[1] in ('R', 'AR', 'DI', 'DO') and s._pk() == ('o', '['):
            s._i += 1; n = int(s._or())
            if s._pk() != ('o', ']'): raise TpError('missing ]')
            s._i += 1
            if p[1] == 'R': return s.regs.get(n, 0)
            if p[1] == 'AR':
                if n < 1 or n > len(s.args): raise TpError('AR[%d]: no such argument' % n)
                return s.args[n - 1]
            return bool(s.h['get_' + p[1].lower()](n))
        raise TpError('not modelled in an expression: %r' % (p,))

    # ---- statements
    def run(s, max_steps=1000000, max_busy=None):
        """max_busy: most lines in a row without a WAIT (s.busy is set to 0 at each WAIT by the host):
        a loop that never waits would hold the controller, and would hang a test."""
        pc = 0; steps = 0; s.busy = 0
        try:
            while pc < len(s.L):
                steps += 1; s.busy += 1
                if steps > max_steps: raise TpError('more than %d steps' % max_steps)
                if max_busy and s.busy > max_busy: raise TpError('more than %d lines without a WAIT: a busy loop' % max_busy)
                pc = s.step(pc)
        except TpEnd:
            pass

    def _call(s, spec):
        m = re.match(r'CALL\s+(\w+)\s*(\((.*)\))?$', spec)
        if not m: raise TpError('CALL not read: ' + spec)
        args = []
        if m.group(3):
            for a in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", m.group(3)):
                args.append(s.ev(a))
        s.h['call'](m.group(1).upper(), args)

    def _jmp(s, spec):
        m = re.match(r'JMP\s+LBL\[(\d+)\]$', spec)
        if not m: raise TpError('not a JMP: ' + spec)
        return s.lbl[int(m.group(1))] + 1

    def step(s, pc):
        l = s.L[pc]
        if not l or l.startswith('!') or l.startswith('//') or re.match(r'LBL\[', l): return pc + 1
        if MOTION.match(l): raise TpError('not modelled (motion, frames, outputs or override): ' + l)
        m = re.match(r'R\[(\d+)(:[^\]]*)?\]\s*=\s*(.+)$', l)
        if m: s.regs[int(m.group(1))] = s.ev(m.group(3)); return pc + 1
        m = re.match(r'IF\s+(.+?),\s*(JMP\s+LBL\[\d+\]|CALL\s+.+)$', l)
        if m:
            if s.ev(m.group(1)):
                if m.group(2).startswith('JMP'): return s._jmp(m.group(2))
                s._call(m.group(2))
            return pc + 1
        m = re.match(r'SELECT\s+R\[(\d+)\]\s*=\s*(.+?),\s*(JMP\s+LBL\[\d+\])$', l)
        if m:
            v = s.regs.get(int(m.group(1)), 0); cases = [(m.group(2), m.group(3))]; j = pc + 1
            while j < len(s.L):
                mc = re.match(r'=\s*(.+?),\s*(JMP\s+LBL\[\d+\])$', s.L[j]); me = re.match(r'ELSE\s*,\s*(JMP\s+LBL\[\d+\])$', s.L[j])
                if mc: cases.append((mc.group(1), mc.group(2))); j += 1; continue
                if me: cases.append((None, me.group(1))); j += 1
                break
            for c, jmp in cases:
                if c is None or s.ev(c) == v: return s._jmp(jmp)
            return j
        if l.startswith('JMP'): return s._jmp(l)
        if l.startswith('CALL'): s._call(l); return pc + 1
        m = re.match(r'WAIT\s+([\d.]+)\s*\(sec\)$', l)
        if m: s.h['tick'](float(m.group(1))); return pc + 1
        m = re.match(r'WAIT\s+(.+)$', l)
        if m:
            while not s.ev(m.group(1)): s.h['tick'](0.0)
            return pc + 1
        m = re.match(r'MESSAGE\[(.*)\]$', l)
        if m: s.h.get('message', lambda t: None)(m.group(1)); return pc + 1
        if l == 'PAUSE': s.h['pause'](); return pc + 1
        if l in ('END', 'ABORT'): raise TpEnd()
        raise TpError('not modelled: ' + l)
