"""Self-tests of the KAREL subset interpreter on small programs written here."""
import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from kcheck.kl_eval import Prog, KlError

SRC = """PROGRAM T1
%NOLOCKGROUP
CONST
  LIM = 3
  NAME = 'abc'
VAR
  g : INTEGER
  s : STRING[5]
  a : ARRAY[LIM] OF INTEGER
  f : FILE
ROUTINE twice(x : INTEGER) : INTEGER
  BEGIN
    RETURN(x * 2)
  END twice
ROUTINE bump(n : INTEGER)
  BEGIN
    n = n + 1
  END bump
ROUTINE pick(k : INTEGER) : INTEGER
  BEGIN
    SELECT k OF
      CASE (1, 2): RETURN(10)
      CASE (3):
        RETURN(30)
    ENDSELECT
    RETURN(-1)
  END pick
ROUTINE sum : INTEGER
  VAR i, t : INTEGER
  BEGIN
    t = 0
    FOR i = 1 TO LIM DO
      a[i] = i * i
      t = t + a[i]
    ENDFOR
    RETURN(t)
  END sum
ROUTINE loop : INTEGER
  VAR i : INTEGER
  BEGIN
    i = 0
    WHILE i < 7 DO
      i = i + 2
    ENDWHILE
    REPEAT
      i = i - 1
    UNTIL i <= 5
    RETURN(i)
  END loop
BEGIN
  g = 7 DIV 2 + 7 MOD 4
  bump(g)
  s = NAME + 'defgh'
  OPEN FILE f ('RW', 'RD:X.TXT')
  WRITE f ('g=', g, CR)
  CLOSE FILE f
END T1
"""


class KlEval(unittest.TestCase):
    def prog(s, extra=None):
        s.out = []
        h = {'open_file': lambda *a: s.out.append(('open',) + a), 'write': lambda f, v: s.out.append(('write', f, v)),
             'close_file': lambda f: s.out.append(('close', f))}
        h.update(extra or {})
        return Prog(SRC, h)

    def test_main_body(s):
        p = s.prog(); p.run_main()
        s.assertEqual(p.glob['g'], 7)                     # 3 + 3, then bump by reference
        s.assertEqual(p.glob['s'], 'abcde')
        s.assertEqual(p.cuts, ['s: 8 characters cut to STRING[5]'])
        s.assertEqual(s.out[1], ('write', 'f', ['g=', 7, '\n']))

    def test_routines(s):
        p = s.prog()
        s.assertEqual(p.run('twice', 21), 42)
        s.assertEqual([p.run('pick', k) for k in (1, 2, 3)], [10, 10, 30])
        s.assertEqual(p.run('sum'), 14)
        s.assertEqual(p.run('loop'), 5)

    def test_select_without_match_is_an_error(s):
        with s.assertRaises(KlError): s.prog().run('pick', 9)

    def test_uninitialised_read_is_an_error(s):
        p = s.prog()
        with s.assertRaises(KlError): p.run('bump', None)

    def test_array_bounds(s):
        p = Prog(SRC.replace('FOR i = 1 TO LIM DO', 'FOR i = 1 TO LIM + 1 DO'), {})
        with s.assertRaises(KlError): p.run('sum')

    def test_unknown_statement_is_an_error(s):
        p = Prog(SRC.replace("  bump(g)\n", "  MOVE TO home\n"), {'open_file': print, 'write': print, 'close_file': print})
        with s.assertRaises(KlError): p.run_main()

    def test_uninit_builtin(s):
        p = Prog("PROGRAM T2\nVAR\n  v : INTEGER\nROUTINE u : BOOLEAN\n  BEGIN\n    RETURN(UNINIT(v))\n  END u\nBEGIN\nEND T2\n", {})
        s.assertTrue(p.run('u')); p.glob['v'] = 1; s.assertFalse(p.run('u'))


if __name__ == '__main__':
    unittest.main()
