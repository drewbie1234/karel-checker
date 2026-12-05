"""Button presses end to end: the page's own encoder makes the request code, PNL_REQ (web handler) writes
it, the TP launcher PNL_UI (run with tp_eval) sees it and calls PNL_ACT, PNL_STAT answers the status, and
the page's own parser and message rules turn it into the status line.  The controller runs read-only:
any write outside the panel registers fails the test."""
import unittest
from _panel import controller, js, LOG


def session(script, ticks=40, setup=None):
    """script: {tick: fn(ctl) -> anything}; returns (ctl, {tick: result})"""
    c = controller(); out = {}
    if setup: setup(c)
    def on_tick(ctl, n):
        if n in script: out[n] = script[n](ctl)
    c.run_tp('PNL_UI', ticks=ticks, on_tick=on_tick)
    return c, out


def view(stat_text, **local):
    L = dict(conn=True, fails=0, waiting=False, hbStale=False, note='')
    L.update(local)
    import json
    return js("msgLine(parseStat(%s), %s)" % (json.dumps(stat_text), json.dumps(L)))[0]


class Press(unittest.TestCase):
    def test_start_up(s):
        c, out = session({2: lambda c: c.web('PNL_STAT')})
        s.assertEqual(c.regs[142], 0, 'start-up refused')
        s.assertIn(('RUN_TASK', 'PNL_WDG'), c.events)
        s.assertEqual(view(out[2]), {'c': 'ok', 't': 'Ready'})

    def press(s, expr, setup=None, extra=None):
        code = js(expr)[0]
        script = {2: lambda c: c.web('PNL_REQ', req=str(code)), 4: lambda c: c.web('PNL_STAT')}
        if extra: script.update(extra)
        c, out = session(script, setup=setup)
        s.assertTrue(out[2].startswith('OK,'), 'request not written: %r' % out[2])
        return c, out, code

    def test_read_register(s):
        def setup(c): c.regs[7] = 42
        c, out, code = s.press("enc(CMD.REG.a, 7)", setup)
        s.assertEqual(view(out[4]), {'c': 'ok', 't': 'R[7] = 42'})
        s.assertIn('REQ,%d,0' % code, c.files[LOG])
        s.assertEqual(c.regs[140], 0, 'request register not cleared')

    def test_read_real_register(s):
        def setup(c): c.regs[5] = 2.5
        c, out, code = s.press("enc(CMD.REG.a, 5)", setup)
        s.assertEqual(view(out[4])['t'], 'R[5] = 2.50')

    def test_read_inputs_and_outputs(s):
        def setup(c): c.di[12] = 1; c.do[3] = 0
        c, out, _ = s.press("enc(CMD.DIN.a, 12)", setup)
        s.assertEqual(view(out[4])['t'], 'DI[12] ON')
        c, out, _ = s.press("enc(CMD.DOUT.a, 3)", setup)
        s.assertEqual(view(out[4])['t'], 'DO[3] OFF')

    def test_read_position(s):
        def setup(c):
            c.pos.update(x=1000.5, y=-20.25, z=300.0, w=180.0, p=0.0, r=-90.0); c.joints = [10.0, 20.0, -30.0, 0.0, 45.5, 90.0]
        c, out, _ = s.press("enc(CMD.POS.a, 0)", setup)
        pv = js("parseStat(%r).PV.split(',')" % out[4])[0]
        s.assertEqual(pv, ['1000.50', '-20.25', '300.00', '180.00', '0.00', '-90.00', '10.00', '20.00', '-30.00', '0.00', '45.50', '90.00'])
        s.assertEqual(c.karel['PNL_ACT'].cuts, [], 'position text cut by its STRING size')

    def test_read_position_longest_values(s):
        def setup(c):
            c.pos.update(x=-99999.99, y=-99999.99, z=-99999.99, w=-179.99, p=-179.99, r=-179.99); c.joints = [-999.99] * 6
        c, out, _ = s.press("enc(CMD.POS.a, 0)", setup)
        pv = js("parseStat(%r).PV.split(',')" % out[4])[0]
        s.assertEqual(len(pv), 12)
        s.assertEqual(c.karel['PNL_ACT'].cuts, [], 'position text cut by its STRING size')

    def test_out_of_range_refused(s):
        # the page never sends these (its steppers stop at the limits); PNL_REQ refuses them before they are written
        c = controller()
        for e in ("enc(CMD.REG.a, 0)", "enc(CMD.REG.a, REG_MAX + 1)", "enc(CMD.DIN.a, IO_MAX + 1)", "enc(6, 0)", "-5"):
            s.assertTrue(c.web('PNL_REQ', req=str(js(e)[0])).startswith('BAD,'), e)
        s.assertEqual(c.regs.get(140, 0), 0)

    def test_busy_request_not_overwritten(s):
        c = controller(); c.regs[140] = 200001
        s.assertTrue(c.web('PNL_REQ', req='200002').startswith('BUSY,'))
        s.assertEqual(c.regs[140], 200001)

    def test_close(s):
        c, out, _ = s.press("enc(CMD.CLOSE.a, 0)")
        s.assertEqual(c.regs[141], 99)
        s.assertEqual(c.tasks['PNL_UI'], 'A', 'PNL_UI did not end after Close')
        v = view(c.web('PNL_STAT'))
        s.assertEqual(v['c'], 'info'); s.assertIn('Panel closed', v['t'])

    def test_confirm_flow(s):
        arm = js("enc(CMD.ARM.a, CMD.MARK.a)")[0]
        tok = {}
        def confirm(c):
            st = js("parseStat(%r)" % c.web('PNL_STAT'))[0]; tok['t'] = int(st['TOK'])
            s.assertEqual(int(st['ARM']), js("CMD.MARK.a")[0])
            return c.web('PNL_REQ', req=str(js("enc(CMD.MARK.a, %d)" % tok['t'])[0]))
        c, out = session({2: lambda c: c.web('PNL_REQ', req=str(arm)), 4: confirm, 6: lambda c: c.web('PNL_STAT')})
        s.assertTrue(out[4].startswith('OK,'))
        s.assertEqual(view(out[6])['t'], 'Marker written to the log')
        s.assertIn('MARK,%d,0' % tok['t'], c.files[LOG])

    def test_confirm_needed(s):
        tok_guess = js("enc(CMD.MARK.a, 101)")[0]
        c, out = session({2: lambda c: c.web('PNL_REQ', req=str(tok_guess)), 4: lambda c: c.web('PNL_STAT')})
        s.assertEqual(c.regs[142], 13)
        s.assertEqual(view(out[4])['c'], 'bad')
        s.assertNotIn('MARK', c.files[LOG])

    def test_arm_lasts_one_request(s):
        arm = js("enc(CMD.ARM.a, CMD.MARK.a)")[0]; reg = js("enc(CMD.REG.a, 1)")[0]
        def late(c):
            t = int(js("parseStat(%r).TOK" % c.web('PNL_STAT'))[0])
            return t
        tok = {}
        def other(c): tok['t'] = late(c); return c.web('PNL_REQ', req=str(reg))
        c, out = session({2: lambda c: c.web('PNL_REQ', req=str(arm)), 4: other,
                          6: lambda c: c.web('PNL_REQ', req=str(js("enc(CMD.MARK.a, %d)" % tok['t'])[0]))})
        s.assertEqual(c.regs[142], 13, 'a confirm after another request must be refused')
        s.assertNotIn('MARK', c.files[LOG])

    def test_wrong_token(s):
        arm = js("enc(CMD.ARM.a, CMD.MARK.a)")[0]
        def wrong(c):
            t = int(js("parseStat(%r).TOK" % c.web('PNL_STAT'))[0])
            return c.web('PNL_REQ', req=str(js("enc(CMD.MARK.a, %d)" % (t + 1 if t < 999 else t - 1))[0]))
        c, out = session({2: lambda c: c.web('PNL_REQ', req=str(arm)), 4: wrong})
        s.assertEqual(c.regs[142], 13)

    def test_request_while_paused_is_not_sent(s):
        st = 'BLD=1\nAB=1\nWB=1\nREQ=0\nSCR=1\nUI=P\nHB=5'
        s.assertFalse(js("(function(){S=parseStat(%r);ok=true;busy=false;waitSeq=-1;return canWrite();})()" % st)[0])
        s.assertEqual(view(st)['t'], 'PNL_UI is paused: hold SHIFT and press FWD to go on.')

    def test_log_failure_does_not_stop_the_panel(s):
        def setup(c): c.fail_files.add(LOG); c.regs[7] = 5
        c, out, _ = s.press("enc(CMD.REG.a, 7)", setup)
        s.assertEqual(view(out[4])['t'], 'R[7] = 5')


class Version(unittest.TestCase):
    def test_mismatch_stops_start(s):
        c = controller()
        t = c.tp['PNL_UI'].replace("'VERSION',1)", "'VERSION',2)")
        c.tp['PNL_UI'] = t
        r = c.run_tp('PNL_UI', ticks=5)
        s.assertEqual(r, 'ended'); s.assertEqual(c.regs[142], 16); s.assertEqual(c.regs[141], 99)
        s.assertNotIn(('RUN_TASK', 'PNL_WDG'), c.events)
        s.assertIn('Panel not started', c.messages)

    def test_page_names_mismatched_files(s):
        st = 'BLD=1\nAB=2\nWB=1\nUI=R\nSCR=1'
        v = js("msgLine(parseStat(%r), {conn: true})" % st)[0]
        s.assertEqual(v['c'], 'bad'); s.assertIn('PNL_ACT 2', v['t'])


class WebHandlers(unittest.TestCase):
    def test_req_with_no_or_bad_parameter(s):
        c = controller()
        s.assertTrue(c.karel['PNL_REQ'].run_main() is None)
        s.assertTrue(c.files['RD:RESPONSE.HTM'].startswith('BAD,'))
        for bad in ('', 'abc', '12x', '-0'):
            s.assertTrue(c.web('PNL_REQ', req=bad).startswith('BAD,'), bad)
        s.assertEqual(c.regs.get(140, 0), 0)

    def test_act_before_start(s):
        c = controller(); c.regs[140] = 200003; c.regs[3] = 1
        c.call_karel('PNL_ACT', 'REQ', 0)
        s.assertEqual(c.regs[142], 0)

    def test_status_letters(s):
        for state, letter in (('R', 'R'), ('P', 'P'), ('A', 'G'), ('X', 'G'), ('N', 'G'), ('U', 'U')):
            c = controller(); c.tasks['PNL_UI'] = state
            s.assertIn('UI=%s\n' % letter, c.web('PNL_STAT'), state)

    def test_status_before_anything_ran(s):
        t = controller().web('PNL_STAT')
        st = js("parseStat(%r)" % t)[0]
        s.assertEqual(st['AB'], '-1'); s.assertEqual(st['TXT'], '')


if __name__ == '__main__':
    unittest.main()
