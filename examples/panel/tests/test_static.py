"""The static checks (strict, semantic, text, TP, shared constants, ES3) and the screen-fit check, run as
tests.  The fit test is skipped, with a message, when Chrome or Node is not installed."""
import io, contextlib, os, shutil, unittest
from _panel import P, HERE
from kcheck import __main__ as cli, fit


class Static(unittest.TestCase):
    def test_all_static_checks(s):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = cli.run_all(P)
        s.assertEqual(rc, 0, buf.getvalue()[-2000:])


class Fit(unittest.TestCase):
    @unittest.skipIf(os.environ.get('KCHECK_SKIP_FIT'), 'KCHECK_SKIP_FIT set')
    @unittest.skipUnless(shutil.which(os.environ.get('KCHECK_CHROME', 'google-chrome')) and shutil.which('node'), 'Chrome or Node not installed: screen fit not run')
    def test_screen_fit(s):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = fit.run(P.dir, HERE.parent / 'fitcases.json')
        s.assertEqual(rc, 0, buf.getvalue()[-2000:])


if __name__ == '__main__':
    unittest.main()
