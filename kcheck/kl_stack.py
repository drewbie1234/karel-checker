"""KAREL stack estimate and recursion check (word sizes are this tool's working estimates).
Frame of a routine = 5 words + its parameters + its locals.  Each string expression
passed to a routine (literal or with +) is counted as a by-value STRING temporary of
the largest size (254 chars, 64 words) - on the safe side.  Worst case = deepest call
chain from the main body.  Default stack without %STACKSIZE is 300 words."""
import re, sys, pathlib
LOC = {'BOOLEAN': 1, 'INTEGER': 1, 'REAL': 1, 'CONFIG': 1, 'JOINTPOS': 10, 'POSITION': 14,
       'XYZWPR': 8, 'XYZWPREXT': 11, 'VECTOR': 3, 'FILE': 1}
REF = {'STRING': 2, 'JOINTPOS': 2, 'POSITION': 2, 'XYZWPR': 2, 'XYZWPREXT': 2}
TMP = 64
def clean(raw):
    l = re.sub(r"'[^']*'", "'_'", raw); return re.sub(r'--.*', '', l)
def tsize(t, consts):
    t = t.strip().upper()
    m = re.match(r'ARRAY\s*\[([^\]]*)\]\s*OF\s+(.*)', t)
    if m:
        n = 1
        for d in m.group(1).split(','):
            d = d.strip(); n *= int(d) if d.isdigit() else consts.get(d.lower(), 100)
        el = m.group(2)
        ms = re.match(r'STRING\s*\[(\d+)\]', el)
        if ms: return 1 + ((int(ms.group(1)) + 2) * n) // 4
        return 1 + LOC.get(re.match(r'\w+', el).group(0), 1) * n
    ms = re.match(r'STRING\s*\[(\d+)\]', t)
    if ms: return (int(ms.group(1)) + 2 + 3) // 4
    return LOC.get(re.match(r'\w+', t).group(0), 1)
def analyse_text(text):
    src = [clean(x) for x in text.split('\n')]
    consts, routs, order = {}, {}, []
    stacksize = None; cur = None; sect = None
    for n, l in enumerate(src, 1):
        s = l.strip()
        m = re.match(r'%STACKSIZE\s*=\s*(\d+)', s)
        if m: stacksize = int(m.group(1))
        if s == 'CONST': sect = 'c'; continue
        if sect == 'c':
            m = re.match(r'(\w+)\s*=\s*(-?\d+)\s*$', s)
            if m: consts[m.group(1).lower()] = int(m.group(2))
            if s in ('VAR', 'TYPE') or s.startswith('ROUTINE'): sect = None
        m = re.match(r'ROUTINE\s+(\w+)\s*(\((.*)\))?\s*(:\s*\w+)?\s*(FROM\s+\w+)?', s)
        if m:
            if m.group(5): continue
            cur = m.group(1).lower(); order.append(cur)
            fr = 5; pn = 0
            for part in (m.group(3) or '').split(';'):
                if ':' not in part: continue
                names, t = part.split(':', 1); k = len([x for x in names.split(',') if x.strip()])
                fr += k * REF.get(re.match(r'\s*(\w+)', t).group(1).upper(), 1); pn += k
            routs[cur] = {'frame': fr, 'calls': {}, 'line': n, 'body': False, 'self': []}
            sect = 'r'; continue
        if cur and sect == 'r':
            if s == 'BEGIN': sect = 'b'; continue
            s2 = s[4:] if s.startswith('VAR ') else s
            if ':' in s2:
                names, t = s2.split(':', 1)
                routs[cur]['frame'] += len([x for x in names.split(',') if x.strip()]) * tsize(t, consts)
            continue
        if s == 'BEGIN' and cur is None: cur = '<main>'; order.append(cur); routs[cur] = {'frame': 5, 'calls': {}, 'line': n, 'self': []}; sect = 'b'; continue
        m = re.match(r'END\s+(\w+)$', s)
        if m and sect == 'b': cur = None if cur != '<main>' else cur; sect = None; continue
        if sect == 'b' and cur:
            # string temporaries passed in this statement
            tmp = 0
            for mc in re.finditer(r'\b([A-Za-z_]\w*)\s*\(', s):
                nm = mc.group(1).lower()
                if nm in routs or nm in order:
                    routs[cur]['calls'].setdefault(nm, n)
                    if nm == cur: routs[cur]['self'].append(n)
            for ma in re.finditer(r"\(([^()]*'_'[^()]*)\)", s):
                tmp += TMP * len([a for a in ma.group(1).split(',') if "'_'" in a])
            # function calls without brackets (b = my_func, IF NOT is_ok, set_r(R_REQ, n))
            for mw in re.finditer(r'\b([A-Za-z_]\w*)\b', s):
                nm = mw.group(1).lower()
                if nm in routs and nm != cur and not re.match(r'\s*\.', s[mw.end():]):
                    routs[cur]['calls'].setdefault(nm, n)
            routs[cur]['tmp'] = max(routs[cur].get('tmp', 0), tmp)
    # recursion: cycles in the call graph
    cyc = []; colour = {}
    def dfs(u, path):
        colour[u] = 1
        for v in routs.get(u, {}).get('calls', {}):
            if v not in routs: continue
            if colour.get(v) == 1: cyc.append(path[path.index(v):] + [v] if v in path else [u, v])
            elif not colour.get(v): dfs(v, path + [v])
        colour[u] = 2
    for r in order:
        if not colour.get(r): dfs(r, [r])
    memo = {}
    def worst(u, seen=()):
        if u in memo: return memo[u]
        r = routs[u]; best = (0, [])
        for v in r['calls']:
            if v in routs and v not in seen and v != u:
                w = worst(v, seen + (u,))
                if w[0] > best[0]: best = w
        res = (r['frame'] + r.get('tmp', 0) + best[0], [u] + best[1]); memo[u] = res; return res
    top = worst('<main>') if '<main>' in routs else (0, [])
    big = sorted(((r['frame'], k) for k, r in routs.items()), reverse=True)[:5]
    return {'stacksize': stacksize, 'cycles': cyc, 'worst': top[0], 'chain': top[1], 'big': big}
