"""Writer / checker consistency: the code that writes a value and the code that checks or reads it must
agree, so each pair is run together on the same values (never one side against a stand-in of the other).

  page enc()  ->  PNL_REQ code_ok  ->  PNL_ACT decode     every code the page can send is accepted and
                                                          decodes to the same action and argument; the
                                                          codes just outside are refused
  PNL_ACT token (ARM)  ->  PNL_REQ code_ok                every token PNL_ACT can hand out is accepted
  page CMD[..].arm     <->  PNL_ACT needs_arm             the page confirms exactly where KAREL demands it
  page status reads    <->  PNL_STAT keys                 every key the page reads is written"""
import re, unittest
from _panel import controller, js, PAGE


class Consistency(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.CMD, c.REG_MAX, c.IO_MAX, c.MUL = js('CMD', 'REG_MAX', 'IO_MAX', 'REQ_MUL')

    def page_codes(s, tokens):
        """every code the page's buttons and steppers can produce, as (code, act, arg)"""
        C = s.CMD; out = []
        args = {'POS': [0], 'CLOSE': [0], 'DISARM': [0], 'REG': range(1, s.REG_MAX + 1), 'DIN': range(1, s.IO_MAX + 1),
                'DOUT': range(1, s.IO_MAX + 1), 'ARM': [v['a'] for v in C.values() if v['arm']], 'MARK': sorted(tokens)}
        self_missing = set(C) - set(args)
        s.assertFalse(self_missing, 'the test does not know the argument range of %s' % self_missing)
        exprs = []
        for n, al in args.items():
            for a in al: exprs.append((n, a, 'enc(%d,%d)' % (C[n]['a'], a)))
        vals = js(*[e for _, _, e in exprs])
        return [(v, C[n]['a'], a) for (n, a, _), v in zip(exprs, vals)]

    def tokens(s):
        c = controller(); act = c.karel['PNL_ACT']; out = set()
        c.call_karel('PNL_ACT', 'START', 0)
        for i in range(950):              # the token cycle is 900 long
            c.regs[140] = 8 * s.MUL + 5; c.call_karel('PNL_ACT', 'REQ', 0)
            out.add(act.glob['ac_tok'])
        return out

    def test_page_to_req_to_act(s):
        toks = s.tokens()
        s.assertGreater(len(toks), 100)
        c = controller(); req = c.karel['PNL_REQ']; act = c.karel['PNL_ACT']
        c.call_karel('PNL_ACT', 'START', 0)
        codes = s.page_codes(toks)
        for code, a, arg in codes:
            s.assertTrue(req.run('code_ok', code), 'PNL_REQ refuses code %d the page sends (action %d, argument %d)' % (code, a, arg))
            c.regs[140] = code; c.call_karel('PNL_ACT', 'REQ', 0)
            s.assertEqual((act.glob['ac_act'], act.glob['ac_arg']), (a, arg), 'PNL_ACT decodes %d differently' % code)
        sent = {x[0] for x in codes}
        edges = {0, -1, 6 * s.MUL, 10 * s.MUL, s.MUL - 1}
        for code, a, arg in codes:
            edges |= {code - 1, code + 1, a * s.MUL + s.MUL - 1}
        for e in sorted(edges - sent):
            s.assertFalse(req.run('code_ok', e), 'PNL_REQ accepts %d, which the page never sends' % e)

    def test_arming_matches(s):
        act = controller().karel['PNL_ACT']
        for n, v in s.CMD.items():
            s.assertEqual(act.run('needs_arm', v['a']), bool(v['arm']), 'confirm for %s: page %s, PNL_ACT needs_arm %s' % (n, v['arm'], act.run('needs_arm', v['a'])))

    def test_status_keys(s):
        with open(PAGE, encoding='latin-1') as f: src = f.read()
        script = ''.join(re.findall(r'<script[^>]*>(.*?)</script>', src, re.S))
        start = script.index('function start()')
        body = script[:start]        # the demo set-up writes its own defaults; only the readers count
        read = set(re.findall(r"\bS\.([A-Z]+)\b", body)) | set(re.findall(r"num\(S,\s*'([A-Z]+)'", body))
        wrote = set(re.findall(r'^([A-Z]+)=', controller().web('PNL_STAT'), re.M))
        s.assertTrue(read, 'no status keys found in the page')
        s.assertFalse(read - wrote, 'the page reads keys PNL_STAT never writes: %s' % sorted(read - wrote))


if __name__ == '__main__':
    unittest.main()
