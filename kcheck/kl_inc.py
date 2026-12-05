"""KAREL include files.  A .kl file with no PROGRAM line is an include file: it is not a program and is not
translated on its own (untick it in Build All).  text(p) gives a program's source with each
%INCLUDE name  line replaced by the file NAME.kl from the same folder, as the translator reads it, so
every check sees what the translator sees.

An include that is not in the folder (for example a FANUC-shipped one such as kliotyps) must be named in
`external`; its line is dropped and the caller supplies stand-in constants (see kl_eval.Prog consts).
Any other missing include is an error."""
import pathlib, re

INC = re.compile(r'^[ \t]*%INCLUDE[ \t]+([\w:\\]+)[ \t]*(--[^\r\n]*)?\r?$', re.M | re.I)


def is_include(p):
    t = pathlib.Path(p).read_text(errors='replace')
    return not re.search(r'^\s*PROGRAM\s+\w+', t, re.M | re.I)


def _find(folder, name):
    for q in folder.glob('*'):
        if q.suffix.lower() == '.kl' and q.stem.upper() == name.upper(): return q
    return None


def text(p, external=(), depth=0):
    p = pathlib.Path(p); t = p.read_text(errors='replace')
    ext = {e.upper() for e in external}
    if depth > 4: raise ValueError('include nesting deeper than 4')

    def sub(m):
        name = re.split(r'[:\\]', m.group(1))[-1]
        if name.upper() in ext: return '-- (external include %s)' % name
        q = _find(p.parent, name)
        if q is None: raise FileNotFoundError('include file missing: %s (in %s)' % (name, p.name))
        return text(q, external, depth + 1).rstrip('\r\n')
    return INC.sub(sub, t)


def includes(p):
    return [m.group(1).upper() for m in INC.finditer(pathlib.Path(p).read_text(errors='replace'))]


def programs(d):
    return [q for q in sorted(pathlib.Path(d).glob('*')) if q.suffix.lower() == '.kl' and not is_include(q)]


def include_files(d):
    return [q for q in sorted(pathlib.Path(d).glob('*')) if q.suffix.lower() == '.kl' and is_include(q)]
