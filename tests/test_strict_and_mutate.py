"""Self-tests of the strict source check and the mutation helper."""
import pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from kcheck import strict, mutate

GOOD = "PROGRAM T3\r\nVAR\r\n  a : INTEGER\r\nBEGIN\r\n  a = 1\r\nEND T3\r\n"


class Strict(unittest.TestCase):
    def check(s, text):
        d = pathlib.Path(tempfile.mkdtemp()); p = d / 'T3.kl'; p.write_bytes(text.encode('latin-1'))
        try: return strict.check(p, crlf=True)
        finally: p.unlink(); d.rmdir()

    def test_good(s): s.assertEqual(s.check(GOOD), [])
    def test_long_line(s): s.assertTrue(s.check(GOOD.replace('  a = 1', '  a = 1 -- ' + 'x' * 200)))
    def test_tab_and_lf(s): s.assertTrue(s.check(GOOD.replace('  a = 1', '\ta = 1')))
    def test_not_crlf(s): s.assertTrue(s.check(GOOD.replace('\r\n', '\n')))
    def test_long_name(s): s.assertTrue(s.check(GOOD.replace('a : INTEGER', 'abcdefghijklm : INTEGER')))
    def test_non_ascii(s): s.assertTrue(s.check(GOOD.replace('a = 1', 'a = 1 -- \xb0')))


class Mutate(unittest.TestCase):
    def test_apply_crlf_and_once(s):
        d = pathlib.Path(tempfile.mkdtemp()); (d / 'x.kl').write_bytes(b'A\r\nB\r\nA\r\n')
        try:
            mutate.apply(d, {'name': 'm', 'file': 'x.kl', 'find': 'B\nA', 'replace': 'C\nA'})
            s.assertEqual((d / 'x.kl').read_bytes(), b'A\r\nC\r\nA\r\n')
            with s.assertRaises(ValueError): mutate.apply(d, {'name': 'm', 'file': 'x.kl', 'find': 'A', 'replace': 'Z'})
        finally:
            (d / 'x.kl').unlink(); d.rmdir()


if __name__ == '__main__':
    unittest.main()
