"""Strict KAREL source check.

The KAREL translator (seen on V7.70) reads at most about 254 characters of a source line; a longer line
is split and the rest is read as program text, so translation fails with a confusing error on the wrong
line. This check fails a .kl file on:
  - any byte that is not printable 7-bit ASCII (0x20-0x7E), CR or LF; a byte order mark; a tab;
    a lone CR; mixed line endings (all CRLF or all LF)   [--crlf: every line must end in CRLF]
  - any line longer than LIMIT (200) characters, so there is a margin under the KTRANS 254
  - a declaration section it cannot read: PROGRAM first, then % directives, CONST / TYPE / VAR and
    ROUTINE declarations, BEGIN ... END <program>, and ROUTINE bodies; every line in a CONST section
    must be  name = value, every line in a VAR section  name {, name} : type, with nothing after it
    but a -- comment; identifiers at most 12 characters; no declaration after BEGIN.
Usage: python3 -m kcheck strict [--crlf] file.kl ...      exit 1 on any problem."""
import re, sys, pathlib

LIMIT = 200
KTRANS_LIMIT = 254
ID = r'[A-Za-z][A-Za-z0-9_]*'
SIMPLE = r'(?:INTEGER|REAL|BOOLEAN|FILE|POSITION|XYZWPR|XYZWPREXT|JOINTPOS\d?|VECTOR|CONFIG|STRING\[(?:\d+|' + ID + r')\]|' + ID + r')'
DIM = r'(?:\d+|' + ID + r')'
TYPE = r'(?:ARRAY\[' + DIM + r'(?:\s*,\s*' + DIM + r')*\]\s+OF\s+)?' + SIMPLE
VARLINE = re.compile(r'^(' + ID + r'(?:\s*,\s*' + ID + r')*)\s*(?:IN\s+\w+\s*)?(?:FROM\s+\w+\s*)?:\s*(' + TYPE + r')$', re.I)
CONSTLINE = re.compile(r'^(' + ID + r')\s*=\s*(-?\d+(?:\.\d+)?(?:E[-+]?\d+)?|\'[^\']*\'|TRUE|FALSE|' + ID + r')$', re.I)
KW_SECTION = ('CONST', 'TYPE', 'VAR')


def strip_comment(line):
    out = []; q = False; i = 0
    while i < len(line):
        c = line[i]
        if c == "'": q = not q
        if not q and line.startswith('--', i): break
        out.append(c); i += 1
    return ''.join(out).rstrip(), q


def check(path, crlf=False):
    probs = []; b = path.read_bytes(); name = path.name
    if b.startswith(b'\xef\xbb\xbf'): probs.append((1, 'byte order mark at the start'))
    nl = b.count(b'\n'); crln = b.count(b'\r\n')
    if b.count(b'\r') != crln: probs.append((0, 'a CR that is not followed by LF'))
    if crln and crln != nl: probs.append((0, f'mixed line endings ({crln} CRLF, {nl - crln} LF)'))
    if crlf and crln != nl: probs.append((0, f'not CRLF line endings ({nl - crln} LF only)'))
    if b and not b.endswith(b'\n'): probs.append((0, 'last line has no line end'))
    lines = b.replace(b'\r\n', b'\n').split(b'\n')
    for n, raw in enumerate(lines, 1):
        bad = sorted({x for x in raw if not (0x20 <= x <= 0x7E)})
        if bad: probs.append((n, 'bytes not printable ASCII: ' + ' '.join(f'0x{x:02X}' for x in bad)))
        if len(raw) > KTRANS_LIMIT: probs.append((n, f'line is {len(raw)} characters: KTRANS reads only {KTRANS_LIMIT}'))
        elif len(raw) > LIMIT: probs.append((n, f'line is {len(raw)} characters (limit {LIMIT})'))
    text = [l.decode('ascii', 'replace') for l in lines]
    # declaration sections
    state = 'start'; sect = None; prog = None; in_routine = False; body = False
    if not any(re.match(r'^\s*PROGRAM\s+\w+', strip_comment(x)[0], re.I) for x in text): state = 'after'   # an include file: routines only
    for n, raw in enumerate(text, 1):
        l, open_q = strip_comment(raw); s = l.strip()
        if open_q: probs.append((n, 'string not closed on this line'))
        if not s: continue
        w = s.split()[0].upper()
        if state == 'start':
            m = re.match(r'^PROGRAM\s+(' + ID + r')$', s, re.I)
            if not m: probs.append((n, 'first statement is not PROGRAM <name>')); return probs
            prog = m.group(1).upper(); state = 'head'
            if len(prog) > 12: probs.append((n, 'program name longer than 12'))
            continue
        if s.startswith('%'):
            if body and re.match(r'^%INCLUDE\b', s, re.I): probs.append((n, '%INCLUDE inside a body'))
            elif state != 'head' and not re.match(r'^%INCLUDE\s+' + ID + r'$', s, re.I): probs.append((n, '% directive after the declarations started'))
            continue
        if w == 'ROUTINE':
            m = re.match(r'^ROUTINE\s+(' + ID + r')\b', s, re.I)
            if not m: probs.append((n, 'ROUTINE line not read')); continue
            if len(m.group(1)) > 12: probs.append((n, f'routine name {m.group(1)} longer than 12'))
            if body and not in_routine and state != 'after': probs.append((n, 'ROUTINE inside the main body'))
            in_routine = not re.search(r'\bFROM\s+' + ID + r'\s*$', s, re.I); state = 'decl' if state != 'after' else 'after'
            sect = None; body = False; continue
        if w == 'BEGIN' and s.upper() == 'BEGIN':
            sect = None; body = True; continue
        m = re.match(r'^END\s+(' + ID + r')$', s, re.I)
        if m and body:
            if not in_routine:
                if m.group(1).upper() != prog: probs.append((n, f'END {m.group(1)} does not match PROGRAM {prog}'))
                state = 'after'
            body = False; in_routine = False; continue
        if body:
            if w in KW_SECTION and re.match(r'^(CONST|TYPE|VAR)(\s|$)', s, re.I): probs.append((n, f'{w} section after BEGIN'))
            continue
        # declaration area (program or routine)
        if state == 'head': state = 'decl'
        m = re.match(r'^(CONST|TYPE|VAR)\b\s*(.*)$', s, re.I)
        if m:
            sect = m.group(1).upper(); s = m.group(2).strip()
            if in_routine and sect == 'TYPE': probs.append((n, 'TYPE section in a routine'))
            if not s: continue
        if sect == 'VAR':
            mm = VARLINE.match(s)
            if not mm: probs.append((n, 'VAR line not  name {, name} : type')); continue
            for v in re.split(r'\s*,\s*', mm.group(1)):
                if len(v) > 12: probs.append((n, f'variable name {v} longer than 12'))
        elif sect == 'CONST':
            mm = CONSTLINE.match(s)
            if not mm: probs.append((n, 'CONST line not  name = value')); continue
            if len(mm.group(1)) > 12: probs.append((n, f'constant name {mm.group(1)} longer than 12'))
        elif sect == 'TYPE':
            continue  # STRUCTURE blocks: read by check_kl
        else:
            probs.append((n, 'statement outside any section, routine or body'))
    if state != 'after': probs.append((len(text), f'no END {prog} for the main body'))
    return probs


def main(argv):
    crlf = '--crlf' in argv; files = [pathlib.Path(a) for a in argv if not a.startswith('--')]
    total = 0
    for p in files:
        pr = check(p, crlf); total += len(pr)
        for n, msg in pr[:20]: print(f'{p.name}({n}): {msg}')
        if len(pr) > 20: print(f'{p.name}: {len(pr) - 20} more')
        print(f'{p.name}: {"OK" if not pr else str(len(pr)) + " problems"}')
    print(f'KL_STRICT: {len(files)} files, {total} problems  {"PASS" if not total else "FAIL"}')
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
