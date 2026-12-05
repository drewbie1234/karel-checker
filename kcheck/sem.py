"""KAREL semantic checks (there is no KAREL translator outside the controller tools, so these catch
the errors that cost a translate-load-test round trip):
 - every identifier declared before use (CONST, program VAR, routine parameters and locals, routines
   defined earlier in the file, the KAREL built-ins listed below, and the names a project says come
   from FANUC-shipped include files)
 - field access (.x .w .ext1 ...) only on XYZWPR / XYZWPREXT, and only known fields
   (POSITION, JOINTPOS and the rest have no .x/.w/... fields)
 - no KAREL reserved word as a user name; names at most 12 characters
 - no %ENVIRONMENT PBCORE, FILE variables only at program level, ports in brackets, a port element
   passed to a routine only inside ( ) (it would be passed by reference and is write-protected)
 - %STACKSIZE present, no recursion, the deepest call chain under 70 % of the stack
 - no large locals, no GOTO into or out of a FOR loop
 - no two names that differ only in case (KAREL ignores case)
The reserved and built-in word lists are this tool's own working lists: check them against the KAREL
reference for your controller.  Exit 1 on any problem."""
import re, sys, pathlib
from . import kl_inc, kl_stack
EXTRA = set()          # names from FANUC-shipped include files (the project config lists them)
KW = set('''PROGRAM CONST VAR TYPE ROUTINE BEGIN END IF THEN ELSE ENDIF FOR TO DOWNTO DO ENDFOR WHILE ENDWHILE
REPEAT UNTIL SELECT OF CASE ENDSELECT RETURN AND OR NOT DIV MOD TRUE FALSE ARRAY INTEGER REAL BOOLEAN STRING FILE
POSITION XYZWPR XYZWPREXT JOINTPOS JOINTPOS6 JOINTPOS9 CONFIG VECTOR FROM OPEN CLOSE READ WRITE DELAY ABORT
PAUSE NOWAIT WITH CR TPERROR TPDISPLAY TPPROMPT TPFUNC TPSTATUS TPERROR CHR IN GROUP STOP HOLD'''.split())
BUILTIN = set('''ABS ROUND TRUNC SQRT SIN COS TAN ATAN2 ASIN ACOS ATAN LN EXP UNINIT INV ORD STR_LEN SUB_STR
CNV_INT_STR CNV_REAL_STR CNV_STR_INT CNV_STR_REAL CNV_TIME_STR GET_TIME GET_REG SET_INT_REG SET_REAL_REG
COPY_FILE GET_VAR SET_VAR GET_TPE_PRM GET_TSK_INFO RUN_TASK ABORT_TASK CONT_TASK PAUSE_TASK IO_STATUS CLR_IO_STAT
SET_PORT_SIM CLR_PORT_SIM GET_PORT_SIM SET_PORT_VAL GET_PORT_VAL OPEN_TPE CLOSE_TPE GET_POS_TYP GET_JPOS_TPE
GET_POS_TPE GET_POS_FRM CURJPOS CURPOS JOINT2POS POS2JOINT CNV_JPOS_REL CNV_REL_JPOS SET_POS_REG GET_POS_REG
GET_JPOS_REG SET_JPOS_REG SET_EPOS_REG GET_EPOS_REG POS_REG_TYPE SET_INT_REG SET_STR_REG GET_STR_REG
DIN DOUT GIN GOUT RDI RDO OPIN OPOUT ARRAY_LEN AIN AOUT UOPIN UOPOUT TPIN TPOUT SOPIN SOPOUT WI WO
TPE_RDACC TPE_RWACC TPE_NOREJ TPE_ALLREJ TSK_STATUS TSK_LINENUM TSK_PROGNAME PG_ABORTED PG_RUNNING PG_PAUSED
io_din io_dout io_gpin io_gpout io_rdi io_rdo io_tpin io_tpout io_uopin io_uopout io_anin io_anout
SAVE SET_EPOS_TPE SET_POS_TPE SET_JPOS_TPE
POS JPOS XYZWPR_TO_POS ORIENT FRAME APPROACH NORMAL LOCATION'''.split())
FIELDS = {'CONFIG': {'cfg_turn_no1', 'cfg_turn_no2', 'cfg_turn_no3', 'cfg_flip', 'cfg_left', 'cfg_up', 'cfg_front'},
          'XYZWPR': {'x', 'y', 'z', 'w', 'p', 'r', 'config_data'},
          'XYZWPREXT': {'x', 'y', 'z', 'w', 'p', 'r', 'config_data', 'ext1', 'ext2', 'ext3'},
          'POSITION': {'normal', 'orient', 'approach', 'location', 'config_data'}}
def base(t):
    t = t.strip().upper()
    m = re.match(r'ARRAY\s*\[[^\]]*\]\s*OF\s+(.*)', t)
    if m: return ('ARRAY', base(m.group(1)))
    return re.match(r'(\w+)', t).group(1)
def decls(txt, out):
    """'a, b : INTEGER; c : REAL' or a VAR block line"""
    for part in txt.split(';'):
        if ':' not in part: continue
        names, t = part.split(':', 1)
        t = re.sub(r'\s+IN\s+\w+.*', '', t)
        names = re.sub(r'\s+(IN\s+(CMOS|DRAM)|FROM\s+\w+)(\s+FROM\s+\w+)?\s*$', '', names, flags=re.I)
        for n in names.split(','):
            n = n.strip()
            if re.fullmatch(r'\w+', n): out[n.lower()] = base(t)
PORTS = 'DIN|DOUT|GIN|GOUT|RDI|RDO|OPIN|OPOUT|TPIN|TPOUT|AIN|AOUT|UIN|UOUT|UOPIN|UOPOUT|SIN|SOUT|SOPIN|SOPOUT|FLG|WI|WO'
PORT_ARG = re.compile(r'(?:%s)\s*\[[^\[\]]*(\[[^\[\]]*\][^\[\]]*)*\]' % PORTS, re.I)
NOT_CALL = {'IF', 'WHILE', 'UNTIL', 'RETURN', 'AND', 'OR', 'NOT', 'SELECT', 'CASE', 'FOR', 'TO', 'DOWNTO', 'DIV', 'MOD', 'THEN', 'DO', 'OF'}
def call_args(s):
    """(routine, [top-level argument text]) for each call 'name(...)' in a cleaned line"""
    out = []
    for m in re.finditer(r'(?<![\w$.])([A-Za-z_]\w*)\s*\(', s):
        if m.group(1).upper() in NOT_CALL: continue
        i = m.end(); d = 1; cur = ''; args = []
        while i < len(s) and d:
            c = s[i]
            if c in '([': d += 1
            elif c in ')]': d -= 1
            if d == 0: break
            if c == ',' and d == 1: args.append(cur.strip()); cur = ''
            else: cur += c
            i += 1
        args.append(cur.strip()); out.append((m.group(1), args))
    return out
def clean(raw):
    l = re.sub(r"'[^']*'", "''", raw); return re.sub(r'--.*', '', l)
def check(text):
    bad = []
    src = text.split('\n'); L = [clean(x) for x in src]
    glob, consts, routs = {}, set(), set()
    sect = None; scope = None; prog = None
    i = 0
    for n, l in enumerate(L, 1):
        s = l.strip()
        if not s: continue
        if re.match(r'%ENVIRONMENT\s+PBCORE', s, re.I): bad.append((n, 'PBCORE declared'))
        m = re.match(r'PROGRAM\s+(\w+)', s)
        if m: prog = m.group(1).lower(); continue
        if s.startswith('%'): continue
        if s == 'CONST': sect = 'const'; continue
        if s == 'VAR' and scope is None: sect = 'gvar'; continue
        if s == 'VAR' and scope is not None: sect = 'lvar'; continue
        if s.startswith('VAR ') and scope is not None: sect = 'lvar'; s = s[4:].strip()
        m = re.match(r'ROUTINE\s+(\w+)\s*(\((.*)\))?\s*(:\s*(\w+))?\s*(FROM\s+\w+)?', s)
        if m:
            name = m.group(1).lower()
            if m.group(6): routs.add(name); continue
            scope = {'name': name, 'loc': {}}
            if m.group(3): decls(m.group(3), scope['loc'])
            routs.add(name)                       # recursion / after its header
            sect = 'rhead'; continue
        if s == 'BEGIN':
            sect = 'body'; continue
        m = re.match(r'END\s+(\w+)$', s)
        if m and sect == 'body':
            scope = None if m.group(1).lower() != prog else scope; sect = None; continue
        if sect == 'const':
            m = re.match(r'(\w+)\s*=', s)
            if m: consts.add(m.group(1).lower()); continue
        if sect == 'gvar':
            decls(s, glob); continue
        if sect == 'lvar' and ':' in s and not re.match(r'(IF|FOR|WHILE)\b', s):
            d = {}; decls(s, d)
            for k, t in d.items():
                if t == 'FILE': bad.append((n, 'FILE variable %s inside a routine (must be program level)' % k))
            scope['loc'].update(d); continue
        if sect != 'body': continue
        loc = scope['loc'] if scope else {}
        def typ(nm):
            nm = nm.lower(); return loc.get(nm) or glob.get(nm)
        # field access
        for m in re.finditer(r'(?<![\w$.])([A-Za-z_]\w*)\s*(\[[^\]]*\])?\s*\.\s*([A-Za-z_]\w*)', s):
            t = typ(m.group(1))
            if t is None: continue
            if m.group(2) and isinstance(t, tuple): t = t[1]
            tt = t if isinstance(t, str) else 'ARRAY'
            if tt not in FIELDS or m.group(3).lower() not in FIELDS[tt]:
                bad.append((n, 'field .%s on %s (%s): not allowed' % (m.group(3), m.group(1), tt)))
        # identifiers
        body = re.sub(r'\$[\w\[\], .$]*', ' ', s)                 # system variables
        body = re.sub(r'\.\s*[A-Za-z_]\w*', ' ', body)            # field names
        for m in re.finditer(r'(?<![\w$])([A-Za-z_]\w*)', body):
            w = m.group(1); wl = w.lower()
            if w.upper() in KW or w in BUILTIN or w.upper() in BUILTIN or w.upper() in EXTRA: continue
            if wl in loc or wl in glob or wl in consts or wl in routs or wl == prog: continue
            bad.append((n, 'identifier %s not defined before this use' % w))
        # a port element passed straight to a routine is passed by reference, and the translator
        # rejects it as a write-protected id: write (DIN[4]) instead
        for nm, a in call_args(s):
            for x in a:
                mp = PORT_ARG.fullmatch(x)
                if mp: bad.append((n, 'port %s passed to %s without ( ): write (%s)' % (x, nm, x)))
        # ports in brackets
        for m in re.finditer(r'\b(DIN|DOUT|GIN|GOUT|RDI|RDO|AIN|AOUT|UOPIN|UOPOUT|OPIN|OPOUT)\b(?!\s*\[)', s):
            bad.append((n, 'port %s without [ ]' % m.group(1)))
    return bad

# ---- stack and recursion ----------------------
def stack_check(text, name=''):
    bad = []; a = kl_stack.analyse_text(text)
    ss = a['stacksize']
    if ss is None:
        bad.append((1, 'no %STACKSIZE: default 300 words (often too small)'))
        ss = 300
    for c in a['cycles']:
        bad.append((1, 'recursion: ' + ' -> '.join(c)))
    if a['worst'] > 0.7 * ss:
        bad.append((1, 'stack estimate %d words > 70%% of %%STACKSIZE %d (%s)' % (a['worst'], ss, ' > '.join(a['chain']))))
    print('%s stack: deepest chain %s, estimate %d of %d words, recursion %s' % (
        name, ' > '.join(a['chain']), a['worst'], ss, 'none' if not a['cycles'] else 'FOUND'))
    # large locals; GOTO into or out of a FOR loop
    src = [clean(x) for x in text.split('\n')]
    inr = False; depth = 0; labels = {}; gotos = []
    for n, l in enumerate(src, 1):
        t = l.strip()
        if t.startswith('ROUTINE ') and 'FROM' not in t.upper(): inr = 'v'; labels = {}; gotos = []; depth = 0; continue
        if inr == 'v' and t == 'BEGIN': inr = 'b'; continue
        if inr == 'v':
            t2 = t[4:] if t.startswith('VAR ') else t
            if ':' in t2:
                names, ty = t2.split(':', 1)
                w = kl_stack.tsize(ty, {})
                if w > 24: bad.append((n, 'large local (%d words): make it a program VAR' % w))   # > 24 words: bigger than a POSITION plus a STRING[40]
        if inr in ('b', None) or t == 'BEGIN':
            if re.match(r'FOR\b', t): depth += 1
            if re.match(r'ENDFOR\b', t): depth -= 1
            m = re.match(r'(\w+)\s*::', t)
            if m: labels[m.group(1).upper()] = depth
            m = re.search(r'\bGO\s*TO\s+(\w+)|\bGOTO\s+(\w+)', t)
            if m: gotos.append((n, (m.group(1) or m.group(2)).upper(), depth))
            if re.match(r'END\s+\w+$', t):
                for gn, lb, d in gotos:
                    if lb in labels and labels[lb] != d:
                        bad.append((gn, 'GOTO %s into or out of a FOR loop (stack overflow risk)' % lb))
                labels = {}; gotos = []; depth = 0; inr = None
    return bad

# ---- reserved words (this tool's working list) -------
RESERVED = set("""ABORT ABOUT ABS AFTER ALONG ALSO AND ARRAY ARRAY_LEN AT ATTACH AWAY AXIS BEFORE BEGIN
BOOLEAN BY BYNAME BYTE CAM_SETUP CANCEL CASE CLOSE CMOS COMMAND COMMON_ASSOC CONDITION CONFIG CONNECT
CONST CONTINUE COORDINATED CR DELAY DISABLE DISCONNECT DIV DO DOWNTO DRAM ELSE ENABLE END ENDCONDITION
ENDFOR ENDIF ENDMOVE ENDSELECT ENDSTRUCTURE ENDUSING ENDWHILE ERROR EVAL EVENT FILE FOR FROM GET_VAR GO
GOTO GROUP GROUP_ASSOC HAND HOLD IF IN INDEPENDENT INTEGER JOINTPOS JOINTPOS1 JOINTPOS2 JOINTPOS3
JOINTPOS4 JOINTPOS5 JOINTPOS6 JOINTPOS7 JOINTPOS8 JOINTPOS9 MOD MODEL MOVE NEAR NOABORT NODE NODEDATA
NOMESSAGE NOPAUSE NOT NOWAIT OF OPEN OR PATH PATHHEADER PAUSE POSITION POWERUP PROGRAM PULSE PURGE READ
REAL RELATIVE RELAX RELEASE REPEAT RESTORE RESUME RETURN ROUTINE SELECT SEMAPHORE SET_VAR SHORT SIGNAL
STOP STRING STRUCTURE THEN TIME TIMER TO TPENABLE TYPE UNHOLD UNINIT UNPAUSE UNTIL USING VAR VECTOR VIA
VIS_PROCESS WAIT WHEN WHILE WITH WRITE XYZWPR XYZWPREXT""".split())
# predefined words that would hide a built-in or constant if reused
PREDEF = set("TRUE FALSE MAXINT MININT XYZWPR_TO_POS".split())
def _names(txt):
    """names left of ':' in 'a, b : T; c : U' (IN CMOS / FROM removed)"""
    out = []
    for part in txt.split(';'):
        if ':' not in part: continue
        for n in re.sub(r'\s+(IN\s+(CMOS|DRAM)|FROM\s+\w+)(\s+FROM\s+\w+)?\s*$', '', part.split(':', 1)[0], flags=re.I).split(','):
            n = n.strip()
            if re.fullmatch(r'[A-Za-z_]\w*', n): out.append(n)
    return out
def reserved_check(text):
    """every user-defined name (program, CONST, TYPE, STRUCTURE field, program/routine VAR,
    routine, routine parameter, label) must not be a reserved word; max 12 characters (2.1.4)"""
    bad = []; sect = None; L = [clean(x) for x in text.split('\n')]
    def chk(n, name, what):
        u = name.upper()
        if u in RESERVED: bad.append((n, '%s name %s is a KAREL reserved word' % (what, name)))
        elif u in PREDEF: bad.append((n, '%s name %s hides a predefined word' % (what, name)))
        if len(name) > 12: bad.append((n, '%s name %s longer than 12 characters' % (what, name)))
    for n, l in enumerate(L, 1):
        s = l.strip()
        if not s or s.startswith('%'): continue
        u = s.upper()
        m = re.match(r'PROGRAM\s+(\w+)', s, re.I)
        if m: chk(n, m.group(1), 'program'); continue
        if u in ('CONST', 'TYPE', 'VAR'): sect = u; continue
        m = re.match(r'ROUTINE\s+(\w+)\s*(\((.*)\))?', s, re.I)
        if m:
            chk(n, m.group(1), 'routine')
            for x in _names(m.group(3) or ''): chk(n, x, 'parameter')
            sect = 'RHEAD'; continue
        if u.startswith('VAR '): sect = 'VAR'; s = s[4:]; u = s.upper()
        if u == 'BEGIN': sect = 'BODY'; continue
        m = re.match(r'(\w+)\s*::', s)
        if m: chk(n, m.group(1), 'label')
        if sect == 'CONST':
            m = re.match(r'(\w+)\s*=', s)
            if m: chk(n, m.group(1), 'constant')
        elif sect == 'TYPE':
            m = re.match(r'(\w+)\s*=', s)
            if m: chk(n, m.group(1), 'type')
            elif u.startswith('ENDSTRUCTURE'): pass
            else:
                for x in _names(s): chk(n, x, 'field')
        elif sect == 'VAR':
            for x in _names(s): chk(n, x, 'variable')
    return bad
# ---- names that differ only in case (KAREL ignores case).  After the include expansion: every CONST, TYPE,
# program VAR and ROUTINE name once ignoring case; a routine's parameters and locals once, and never the name of
# a CONST, TYPE or ROUTINE.
def clash_check(text):
    bad = []; L = [clean(x) for x in text.split('\n')]
    top = {}; sect = None; loc = None; rn = None
    def add(d, n, ln, what):
        k = n.lower()
        if k in d and d[k][2] != n + what: bad.append((ln, '%s %s clashes with %s %s (line %d): KAREL ignores case' % (what, n, d[k][1], d[k][0], d[k][3])))
        else: d[k] = (n, what, n + what, ln)
    rout_ln = []
    for n, l in enumerate(L, 1):
        s = l.strip()
        if not s or s.startswith('%'): continue
        u = s.upper()
        if re.match(r'PROGRAM\s', u): continue
        if u in ('CONST', 'TYPE', 'VAR') and loc is None: sect = u; continue
        m = re.match(r'ROUTINE\s+(\w+)\s*(\((.*?)\))?', s, re.I)
        if m:
            add(top, m.group(1), n, 'routine'); sect = 'RHEAD'; rn = m.group(1)
            loc = {}; [add(loc, x, n, 'parameter') for x in _names(m.group(3) or '')]
            rout_ln.append((n, rn, loc))
            if re.search(r'\bFROM\s+\w+\s*$', s, re.I): loc = None; sect = None
            continue
        if u.startswith('VAR ') and loc is not None: s = s[4:]; u = s.upper(); sect = 'LVAR'
        elif u == 'VAR' and loc is not None: sect = 'LVAR'; continue
        if u == 'BEGIN': sect = 'BODY'; continue
        if re.match(r'END\s+\w+$', u) and loc is not None and sect == 'BODY': loc = None; sect = None; continue
        if sect == 'CONST':
            m = re.match(r'(\w+)\s*=', s)
            if m: add(top, m.group(1), n, 'constant')
        elif sect == 'TYPE':
            m = re.match(r'(\w+)\s*=', s)
            if m: add(top, m.group(1), n, 'type')
        elif sect == 'VAR':
            for x in _names(s): add(top, x, n, 'variable')
        elif sect == 'LVAR' and loc is not None:
            for x in _names(s): add(loc, x, n, 'local')
    for n, rn, lc in rout_ln:                      # a parameter / local named as a CONST, TYPE or ROUTINE
        for k, (nm, what, _, ln) in lc.items():
            if k in top and top[k][1] in ('constant', 'type', 'routine'):
                bad.append((ln, '%s %s of %s clashes with %s %s: KAREL ignores case' % (what, nm, rn, top[k][1], top[k][0])))
    return bad


def run(karel_dir, external=(), extra_names=(), quiet=False):
    """check every program in karel_dir (includes expanded); returns the number of problems"""
    EXTRA.clear(); EXTRA.update(n.upper() for n in extra_names)
    tot = 0
    for p in kl_inc.programs(karel_dir):
        t = kl_inc.text(p, external)
        b = reserved_check(t) + check(t) + stack_check(t, p.name) + clash_check(t); tot += len(b)
        for n, msg in b: print('%s:%d: %s' % (p.name, n, msg))
        print(p.name, 'semantic check', 'OK' if not b else '%d problems' % len(b))
    print('KL_SEM: %s (%d problems)' % ('PASS' if not tot else 'FAIL', tot))
    return tot
