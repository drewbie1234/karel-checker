"""A small interpreter for a subset of KAREL, for running real KAREL routines on a desktop.

It reads the program text (after include expansion, see kl_inc) and runs routines and the main body
with Python hooks standing in for the controller.  It is NOT the KAREL translator or the controller:
see the README for what it does not model.

Supported
  Declarations: CONST (numbers, strings, TRUE/FALSE), VAR (INTEGER, REAL, BOOLEAN, STRING[n], FILE,
  XYZWPR, XYZWPREXT, POSITION (as XYZWPR fields), JOINTPOS, ARRAY[n] and ARRAY[n, m] OF those),
  ROUTINE with parameters, locals and a return type; FROM routines are skipped.
  Statements: assignment (variable, a[i], a[i, j], p.f), IF / ELSE / ENDIF, FOR / ENDFOR (TO, DOWNTO),
  WHILE / ENDWHILE, REPEAT / UNTIL, SELECT / CASE / ELSE / ENDSELECT, RETURN, routine calls,
  OPEN FILE, WRITE, CLOSE FILE, DELAY (all through hooks).
  Arguments that are variables, fields or elements are passed by reference, as KAREL does.
  Program and routine variables start UNINITIALISED: reading one raises KlError, as KAREL stops with
  a run-time error.  UNINIT(x) is built in.  A STRING[n] variable keeps only n characters; every cut
  is recorded in Prog.cuts.
  The main body is available as the routine '__main__' (Prog.run_main()).

Anything else raises KlError: the test fails, nothing is skipped silently.
Built-ins and controller calls are hooks given by the caller (see sim.py for a ready set)."""
import re


class KlError(Exception):
    pass


class Arr:
    def __init__(s, n, f): s.a = [None] + [f() for _ in range(n)]
    def __getitem__(s, i):
        i = int(i)
        if i < 1 or i >= len(s.a): raise KlError('array index %d out of range 1..%d' % (i, len(s.a) - 1))
        return s.a[i]
    def __setitem__(s, i, v):
        i = int(i)
        if i < 1 or i >= len(s.a): raise KlError('array index %d out of range 1..%d' % (i, len(s.a) - 1))
        s.a[i] = v
    def __len__(s): return len(s.a) - 1


class Arr2:
    def __init__(s, n, m, f): s.n, s.m = n, m; s.a = {(i, j): f() for i in range(1, n + 1) for j in range(1, m + 1)}
    def __getitem__(s, k):
        k = (int(k[0]), int(k[1]))
        if k not in s.a: raise KlError('array index %r out of range' % (k,))
        return s.a[k]
    def __setitem__(s, k, v):
        k = (int(k[0]), int(k[1]))
        if k not in s.a: raise KlError('array index %r out of range' % (k,))
        s.a[k] = v
    def __len__(s): return s.n


class Rec:
    def __init__(s, **k): s.__dict__.update(k)
    def copy(s): return Rec(**{k: (list(v) if isinstance(v, list) else v) for k, v in s.__dict__.items()})
    def __repr__(s): return 'Rec(%s)' % ', '.join('%s=%r' % kv for kv in sorted(s.__dict__.items()))


class Ref:
    def __init__(s, get, put): s.get, s.put = get, put


TOK = re.compile(r"\s*(?:('[^']*')|(\d+\.\d*(?:E[-+]?\d+)?|\.\d+|\d+E[-+]?\d+|\d+)|(<>|<=|>=|[-+*/()=<>\[\],.:])|([A-Za-z_$][\w$]*))", re.I)


def toks(s):
    out = []; i = 0; s = s.rstrip()
    while i < len(s):
        m = TOK.match(s, i)
        if not m or m.end() == i: raise KlError('cannot read: ' + s[i:])
        i = m.end()
        if m.group(1) is not None: out.append(('s', m.group(1)[1:-1]))
        elif m.group(2) is not None:
            g = m.group(2); out.append(('n', float(g) if ('.' in g or 'E' in g.upper()) else int(g)))
        elif m.group(3) is not None: out.append(('o', m.group(3)))
        else: out.append(('i', m.group(4)))
    return out


POS_TYPES = ('XYZWPREXT', 'XYZWPR', 'POSITION')


def default(ty, consts=None):
    """the value a fresh variable of type ty holds: None (uninitialised) for scalars"""
    consts = consts or {}
    ty = ty.strip().upper()
    dim = lambda d: int(consts.get(d.strip().lower(), d))
    m2 = re.match(r'ARRAY\s*\[\s*(\w+)\s*,\s*(\w+)\s*\]\s*OF\s+(.*)', ty)
    if m2: return Arr2(dim(m2.group(1)), dim(m2.group(2)), lambda: default(m2.group(3), consts))
    m = re.match(r'ARRAY\s*\[\s*(\w+)\s*\]\s*OF\s+(.*)', ty)
    if m: return Arr(dim(m.group(1)), lambda: default(m.group(2), consts))
    if ty.startswith(POS_TYPES): return Rec(x=None, y=None, z=None, w=None, p=None, r=None, ext1=None, ext2=None, ext3=None)
    if ty.startswith('JOINTPOS'): return Rec(j=[None] * 10)
    if ty.startswith(('STRING', 'INTEGER', 'REAL', 'BOOLEAN')): return None
    if ty == 'FILE': return None
    raise KlError('type not modelled: ' + ty)


def str_len(ty):
    m = re.match(r'\s*STRING\s*\[\s*(\d+)\s*\]\s*$', ty, re.I)
    return int(m.group(1)) if m else None


class _Ret(Exception):
    def __init__(s, v): s.v = v


def _err(m): raise KlError(m)


def _box(v):
    c = [v]; return Ref(lambda: c[0], lambda x: c.__setitem__(0, x))


def _cmt(l):
    """remove a -- comment that is not inside a string"""
    q = False
    for i, c in enumerate(l):
        if c == "'": q = not q
        if not q and l.startswith('--', i): return l[:i]
    return l


class Prog:
    """Prog(text, hooks, consts=None): consts adds constants the program gets from FANUC-shipped include
    files (for example the kliotyps names); give your own stand-in values, only their identity matters."""

    def __init__(s, text, hooks, consts=None):
        s.hooks = {k.lower(): v for k, v in hooks.items()}; s.consts = {k.lower(): v for k, v in (consts or {}).items()}
        s.glob = {}; s.gsize = {}; s.routs = {}; s.cuts = []; s.name = None; s.files = set()
        L = [_cmt(l).rstrip() for l in text.replace('\r\n', '\n').split('\n')]
        sect = None; i = 0; main = None
        while i < len(L):
            l = L[i].strip(); i += 1
            if not l or l.startswith('%'): continue
            u = l.upper()
            m = re.match(r'PROGRAM\s+(\w+)', l, re.I)
            if m: s.name = m.group(1).upper(); continue
            if u in ('CONST', 'VAR', 'TYPE'): sect = u; continue
            m = re.match(r'ROUTINE\s+(\w+)\s*(\((.*)\))?\s*(:\s*(\w+))?\s*(FROM\s+\w+)?\s*$', l, re.I)
            if m:
                if m.group(6): continue
                params = []
                for part in (m.group(3) or '').split(';'):
                    if ':' not in part: continue
                    ns, ty = part.split(':', 1)
                    params += [(n.strip().lower(), ty.strip()) for n in ns.split(',')]
                loc, body, i = s._unit(L, i, m.group(1))
                s.routs[m.group(1).lower()] = (params, loc, s.block(body, 0)[0])
                sect = None; continue
            if u == 'BEGIN':
                body = []
                while i < len(L) and not re.match(r'END\s+%s\s*$' % (s.name or r'\w+'), L[i].strip(), re.I):
                    if L[i].strip(): body.append(L[i].strip())
                    i += 1
                main = body; i += 1; sect = None; continue
            if sect == 'CONST':
                m = re.match(r'(\w+)\s*=\s*(.*)$', l)
                if m: s.consts[m.group(1).lower()] = s.const_val(m.group(2))
            elif sect == 'VAR' and ':' in l:
                ns, ty = l.split(':', 1)
                ns = re.sub(r'\s+IN\s+(CMOS|DRAM|SHADOW)\s*$', '', ns, flags=re.I)
                for n in ns.split(','):
                    n = n.strip().lower()
                    if ty.strip().upper() == 'FILE': s.glob[n] = n; s.files.add(n); continue
                    s.glob[n] = default(ty, s.consts); s.gsize[n] = str_len(ty)
        if main is not None: s.routs['__main__'] = ([], [], s.block(main, 0)[0])

    def _unit(s, L, i, name):
        loc = []; body = []
        while not L[i].strip().upper().startswith('BEGIN'):
            t = L[i].strip(); i += 1
            if t.upper().startswith('VAR '): t = t[4:]
            if t.upper() == 'VAR': continue
            if ':' in t:
                ns, ty = t.split(':', 1); loc += [(n.strip().lower(), ty.strip()) for n in ns.split(',')]
        i += 1
        while not re.match(r'END\s+%s\s*$' % name, L[i].strip(), re.I):
            if L[i].strip(): body.append(L[i].strip())
            i += 1
        return loc, body, i + 1

    def const_val(s, t):
        t = t.strip()
        if t.startswith("'"): return t.strip("'")
        if t.upper() in ('TRUE', 'FALSE'): return t.upper() == 'TRUE'
        if re.fullmatch(r'-?\d+', t): return int(t)
        if re.fullmatch(r'-?[\d.]+(E[-+]?\d+)?', t, re.I): return float(t)
        if t.lower() in s.consts: return s.consts[t.lower()]
        raise KlError('constant value not read: ' + t)

    # ---- statement tree
    def block(s, body, i, ends=()):
        out = []
        while i < len(body):
            l = body[i]; u = l.upper()
            if any(re.match(e + r'\b', u) for e in ends): return out, i
            m = re.match(r'IF\s+(.*)\s+THEN$', l, re.I)
            if m:
                a, i = s.block(body, i + 1, ('ELSE', 'ENDIF')); b = []
                if body[i].upper().startswith('ELSE'): b, i = s.block(body, i + 1, ('ENDIF',))
                out.append(('if', m.group(1), a, b)); i += 1; continue
            m = re.match(r'FOR\s+(\w+)\s*=\s*(.*)\s+(TO|DOWNTO)\s+(.*)\s+DO$', l, re.I)
            if m:
                a, i = s.block(body, i + 1, ('ENDFOR',)); out.append(('for', m.group(1).lower(), m.group(2), m.group(4), m.group(3).upper(), a)); i += 1; continue
            m = re.match(r'WHILE\s+(.*)\s+DO$', l, re.I)
            if m:
                a, i = s.block(body, i + 1, ('ENDWHILE',)); out.append(('while', m.group(1), a)); i += 1; continue
            if u == 'REPEAT':
                a, i = s.block(body, i + 1, ('UNTIL',))
                out.append(('repeat', re.match(r'UNTIL\s+(.*)$', body[i], re.I).group(1), a)); i += 1; continue
            m = re.match(r'SELECT\s+(.*)\s+OF$', l, re.I)
            if m:
                cases = []; els = None; i += 1
                while not body[i].upper().startswith('ENDSELECT'):
                    mc = re.match(r'CASE\s*\((.*?)\)\s*:\s*(.*)$', body[i], re.I)
                    me = re.match(r'ELSE\s*:\s*(.*)$', body[i], re.I)
                    if not (mc or me): raise KlError('SELECT: ' + body[i])
                    inl = (mc or me).group(2 if mc else 1).strip()
                    a = [('st', inl)] if inl else []
                    b, i = s.block(body, i + 1, ('CASE', 'ELSE', 'ENDSELECT'))
                    if mc: cases.append((mc.group(1), a + b))
                    else: els = a + b
                out.append(('select', m.group(1), cases, els)); i += 1; continue
            out.append(('st', l)); i += 1
        if ends: raise KlError('missing ' + '/'.join(ends))
        return out, i

    def run_main(s): return s.run('__main__')

    def run(s, name, *args):
        name = name.lower()
        if name in s.hooks and name not in s.routs: return s.hooks[name](*args)
        if name not in s.routs: raise KlError('routine not known: ' + name)
        params, loc, tree = s.routs[name]
        if len(args) != len(params): raise KlError('%s: %d arguments, %d declared' % (name, len(args), len(params)))
        fr = {'__sizes__': {}}
        for (pn, ty), a in zip(params, args): fr[pn] = a if isinstance(a, Ref) else _box(a)
        for ln, ty in loc:
            fr[ln] = _box(default(ty, s.consts))
            if str_len(ty): fr['__sizes__'][ln] = str_len(ty)
        try: s.exe(tree, fr)
        except _Ret as r: return r.v
        return None

    def exe(s, tree, fr):
        for node in tree:
            k = node[0]
            if k == 'st': s.stmt(node[1], fr)
            elif k == 'if': s.exe(node[2] if s.truth(s.ev(node[1], fr)) else node[3], fr)
            elif k == 'for':
                a, b = int(s.ev(node[2], fr)), int(s.ev(node[3], fr)); st = 1 if node[4] == 'TO' else -1
                v = a
                while (v <= b) if st == 1 else (v >= b):
                    s.setv(node[1], v, fr); s.exe(node[5], fr); v += st
            elif k == 'while':
                n = 0
                while s.truth(s.ev(node[1], fr)):
                    n += 1
                    if n > 1000000: raise KlError('endless WHILE')
                    s.exe(node[2], fr)
            elif k == 'repeat':
                n = 0
                while True:
                    n += 1
                    if n > 1000000: raise KlError('endless REPEAT')
                    s.exe(node[2], fr)
                    if s.truth(s.ev(node[1], fr)): break
            elif k == 'select':
                v = s.ev(node[1], fr); hit = None
                for lst, body in node[2]:
                    if any(s.ev(x, fr) == v for x in lst.split(',')): hit = body; break
                if hit is None:
                    if node[3] is None: raise KlError('SELECT with no matching CASE and no ELSE (a run-time error on the controller)')
                    hit = node[3]
                s.exe(hit, fr)

    def truth(s, v):
        if v is None: raise KlError('condition uses an uninitialised value')
        if not isinstance(v, bool): raise KlError('condition is not BOOLEAN: %r' % (v,))
        return v

    def stmt(s, l, fr):
        m = re.match(r'RETURN\s*(\((.*)\))?\s*$', l, re.I)
        if m: raise _Ret(s.ev(m.group(2), fr) if m.group(2) is not None else None)
        m = re.match(r'OPEN\s+FILE\s+(\w+)\s*\((.*)\)\s*$', l, re.I)
        if m: s.hook('open_file')(m.group(1).lower(), *[x.get() for x in s.args(toks('(' + m.group(2) + ')'), fr)]); return
        m = re.match(r'CLOSE\s+FILE\s+(\w+)\s*$', l, re.I)
        if m: s.hook('close_file')(m.group(1).lower()); return
        m = re.match(r'WRITE\s+(\w+)\s*\((.*)\)\s*$', l, re.I)
        if m:
            vals = []
            for p in s.split_args(toks('(' + m.group(2) + ')')):
                if len(p) == 1 and p[0][0] == 'i' and p[0][1].upper() == 'CR': vals.append('\n'); continue
                v = s.ev_t(p, fr)
                if v is None: raise KlError('WRITE of an uninitialised value')
                vals.append(v)
            s.hook('write')(m.group(1).lower(), vals); return
        m = re.match(r'DELAY\s+(.*)$', l, re.I)
        if m: s.hook('delay')(s.ev(m.group(1), fr)); return
        t = toks(l); depth = 0; eq = None
        for i, (ty, v) in enumerate(t):
            if ty == 'o' and v in '([': depth += 1
            elif ty == 'o' and v in ')]': depth -= 1
            elif ty == 'o' and v == '=' and depth == 0: eq = i; break
        if eq is not None:
            ref = s.lref(t[:eq], fr); v = s.ev_t(t[eq + 1:], fr)
            if v is None: raise KlError('assignment of an uninitialised value: ' + l)
            ref.put(v); return
        if t and t[0][0] == 'i':
            name = t[0][1].lower(); args = s.args(t[1:], fr) if len(t) > 1 else []
            s.run(name, *args); return
        raise KlError('statement: ' + l)

    def hook(s, n):
        if n not in s.hooks: raise KlError('no hook for ' + n.upper())
        return s.hooks[n]

    def split_args(s, t):
        if t[0] != ('o', '(') or t[-1] != ('o', ')'): raise KlError('arguments: %r' % t)
        parts, cur, d = [], [], 0
        for x in t[1:-1]:
            if x[0] == 'o' and x[1] in '([': d += 1
            if x[0] == 'o' and x[1] in ')]': d -= 1
            if x == ('o', ',') and d == 0: parts.append(cur); cur = []; continue
            cur.append(x)
        if cur: parts.append(cur)
        return parts

    def args(s, t, fr):
        if not t: return []
        out = []
        for p in s.split_args(t):
            try: out.append(s.lref(p, fr))                  # by reference: a variable, field or element
            except KlError: out.append(_box(s.ev_t(p, fr)))
        return out

    def lref(s, t, fr):
        if not t or t[0][0] != 'i': raise KlError('not a variable')
        name = t[0][1].lower(); base = s.var_ref(name, fr); i = 1
        while i < len(t):
            if t[i] == ('o', '.') and i + 1 < len(t) and t[i + 1][0] == 'i':
                f = t[i + 1][1].lower(); b = base
                def g(b=b, f=f):
                    o = b.get()
                    if not isinstance(o, Rec) or f not in o.__dict__: raise KlError('no field .%s' % f)
                    return getattr(o, f)
                base = Ref(g, lambda v, b=b, f=f: setattr(b.get(), f, v)); i += 2; continue
            if t[i] == ('o', '['):
                d, j = 1, i + 1
                while d: d += t[j] == ('o', '['); d -= t[j] == ('o', ']'); j += 1
                q = t[i + 1:j - 1]; cs = [k for k, x in enumerate(q) if x == ('o', ',')]
                idx = (int(s.ev_t(q[:cs[0]], fr)), int(s.ev_t(q[cs[0] + 1:], fr))) if cs else int(s.ev_t(q, fr)); b = base
                base = Ref(lambda b=b, k=idx: b.get()[k], lambda v, b=b, k=idx: b.get().__setitem__(k, v)); i = j; continue
            raise KlError('not a variable')
        return base

    def var_ref(s, name, fr):
        if name in fr:
            n = fr['__sizes__'].get(name)
            r = fr[name]
            return s._sized(r, n, name) if n else r
        if name in s.glob:
            r = Ref(lambda: s.glob[name], lambda v: s.glob.__setitem__(name, v))
            return s._sized(r, s.gsize.get(name), name) if s.gsize.get(name) else r
        raise KlError('not a variable: ' + name)

    def _sized(s, r, n, name):
        def put(v):
            if isinstance(v, str) and len(v) > n:
                s.cuts.append('%s: %d characters cut to STRING[%d]' % (name, len(v), n)); v = v[:n]
            r.put(v)
        return Ref(r.get, put)

    def setv(s, name, v, fr): s.var_ref(name, fr).put(v)
    def ev(s, e, fr): return s.ev_t(toks(e), fr)

    def ev_t(s, t, fr):
        save = getattr(s, '_t', None), getattr(s, '_i', 0), getattr(s, '_fr', None)
        s._t, s._i, s._fr = t, 0, fr
        try:
            v = s.e_or()
            if s._i != len(t): raise KlError('expression: %r' % (t,))
            return v
        finally:
            s._t, s._i, s._fr = save

    def _peek(s): return s._t[s._i] if s._i < len(s._t) else (None, None)
    def _kw(s, w): p = s._peek(); return p[0] == 'i' and p[1].upper() == w

    @staticmethod
    def _need(*v):
        for x in v:
            if x is None: raise KlError('expression uses an uninitialised value')

    def e_or(s):
        v = s.e_and()
        while s._kw('OR'):
            s._i += 1; w = s.e_and(); s._need(v, w); v = (v or w) if isinstance(v, bool) else (int(v) | int(w))
        return v

    def e_and(s):
        v = s.e_not()
        while s._kw('AND'):
            s._i += 1; w = s.e_not(); s._need(v, w); v = (v and w) if isinstance(v, bool) else (int(v) & int(w))
        return v

    def e_not(s):
        if s._kw('NOT'):
            s._i += 1; v = s.e_not(); s._need(v); return not v
        return s.e_cmp()

    def e_cmp(s):
        v = s.e_add(); p = s._peek()
        if p[0] == 'o' and p[1] in ('=', '<>', '<', '>', '<=', '>='):
            s._i += 1; w = s.e_add(); s._need(v, w)
            return {'=': v == w, '<>': v != w, '<': v < w, '>': v > w, '<=': v <= w, '>=': v >= w}[p[1]]
        return v

    def e_add(s):
        v = s.e_mul()
        while s._peek()[0] == 'o' and s._peek()[1] in '+-':
            o = s._peek()[1]; s._i += 1; w = s.e_mul(); s._need(v, w)
            if isinstance(v, str) != isinstance(w, str): raise KlError('+ of a STRING and a number')
            v = v + w if o == '+' else v - w
        return v

    def e_mul(s):
        v = s.e_un()
        while True:
            p = s._peek()
            if p == ('o', '*'): s._i += 1; w = s.e_un(); s._need(v, w); v = v * w
            elif p == ('o', '/'):
                s._i += 1; w = s.e_un(); s._need(v, w); v = v / w if w else _err('division by 0')
            elif s._kw('DIV'):
                s._i += 1; w = s.e_un(); s._need(v, w); v = int(v / w) if w else _err('DIV 0')
            elif s._kw('MOD'):
                s._i += 1; w = s.e_un(); s._need(v, w); v = int(v) - int(int(v) / int(w)) * int(w) if w else _err('MOD 0')
            else: return v

    def e_un(s):
        p = s._peek()
        if p == ('o', '-'):
            s._i += 1; v = s.e_un(); s._need(v); return -v
        if p == ('o', '+'): s._i += 1; return s.e_un()
        return s.e_post()

    def e_post(s):
        p = s._peek(); s._i += 1
        if p[0] in ('n', 's'): return p[1]
        if p == ('o', '('):
            v = s.e_or()
            if s._peek() != ('o', ')'): raise KlError('missing )')
            s._i += 1; return v
        if p[0] != 'i': raise KlError('expression near %r' % (p,))
        name = p[1].lower()
        if name in ('true', 'false'): return name == 'true'
        if name == 'cr': return '\n'
        if s._peek() == ('o', '(') and (name in s.routs or name in s.hooks or name == 'uninit'):
            d, j = 0, s._i
            while True:
                if s._t[j] == ('o', '('): d += 1
                if s._t[j] == ('o', ')'): d -= 1
                j += 1
                if d == 0: break
            sub = s._t[s._i:j]; save = (s._t, j, s._fr)
            a = s.args(sub, s._fr); s._t, s._i, s._fr = save
            if name == 'uninit':
                if len(a) != 1: raise KlError('UNINIT: one argument')
                r = a[0].get() is None
            else:
                r = s.run(name, *a)
            s._t, s._i, s._fr = save
            return r
        if (name in s.routs or name in s.hooks) and name not in s._fr and name not in s.glob and name not in s.consts:
            save = (s._t, s._i, s._fr); r = s.run(name); s._t, s._i, s._fr = save
            return r
        if name in s.consts and name not in s._fr: v = s.consts[name]
        else: v = s.var_ref(name, s._fr).get()
        while True:
            q = s._peek()
            if q == ('o', '.'):
                s._i += 1; f = s._peek()[1].lower()
                if not isinstance(v, Rec) or f not in v.__dict__: raise KlError('no field .%s' % f)
                v = getattr(v, f); s._i += 1; continue
            if q == ('o', '['):
                s._i += 1; idx = s.e_or()
                if s._peek() == ('o', ','): s._i += 1; idx = (int(idx), int(s.e_or()))
                if s._peek() != ('o', ']'): raise KlError('missing ]')
                s._i += 1; v = v[idx if isinstance(idx, tuple) else int(idx)]; continue
            return v
