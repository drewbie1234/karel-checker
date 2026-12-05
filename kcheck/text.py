"""Text check: every .kl, .ls and .stm file is 7-bit printable ASCII with CRLF line ends (no byte order mark,
no control byte, no lone CR; tabs only in the .ls header, where the controller's own exports have them),
and no text file of the project contains a banned word (whole word, any case)."""
import pathlib, re

CTRL = {'.kl', '.ls', '.stm'}
TEXT = CTRL | {'.md', '.txt', '.json', '.py', '.js', '.csv'}


def check_ascii(p):
    b = p.read_bytes(); pr = []
    if b.startswith(b'\xef\xbb\xbf'): pr.append('byte order mark')
    nl = b.count(b'\n'); c = b.count(b'\r\n')
    if b.count(b'\r') != c: pr.append('lone CR')
    if c != nl: pr.append('%d lines not CRLF' % (nl - c))
    ls = p.suffix.lower() == '.ls'; head = ls
    for n, line in enumerate(b.replace(b'\r\n', b'\n').split(b'\n'), 1):
        if ls and line.startswith(b'/MN'): head = False
        bad = sorted({x for x in line if not (0x20 <= x <= 0x7E) and not (x == 9 and head)})
        if bad: pr.append('line %d: bytes %s' % (n, ' '.join('0x%02X' % x for x in bad)))
    return pr


def run(root, banned=()):
    root = pathlib.Path(root); tot = 0; nf = 0
    pats = [re.compile(r'\b%s\b' % re.escape(w), re.I) for w in banned]
    for p in sorted(root.rglob('*')):
        if not p.is_file() or '.git' in p.parts or 'node_modules' in p.parts: continue
        suf = p.suffix.lower()
        if suf not in TEXT and p.name not in ('LICENSE', '.gitignore', '.gitattributes'): continue
        nf += 1; pr = check_ascii(p) if suf in CTRL else []
        t = p.read_text(encoding='latin-1')
        for w, rx in zip(banned, pats):
            for m in rx.finditer(t): pr.append('line %d: banned word "%s"' % (t.count('\n', 0, m.start()) + 1, m.group(0)))
        for m in pr[:10]: print('%s: %s' % (p.relative_to(root), m))
        tot += len(pr)
    print('TEXT: %d files, %d problems  %s' % (nf, tot, 'PASS' if not tot else 'FAIL'))
    return tot
