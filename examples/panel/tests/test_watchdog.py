"""The watchdog PNL_WDG, as written, run pass by pass (each DELAY is one pass).

The lesson behind it: a watchdog that counts a task as gone only on "aborted" or "no such task" waits for
ever on a program that is loaded but was never run, because that gives some other answer.  The rule in
PNL_TSK: alive only when read as running or paused; everything else is gone; a status that cannot be read
counts as alive for fewer than TS_MAXU passes."""
import unittest
from _panel import controller, K, LOG, sim


def run_wdg(ui_states, maxp=200):
    """ui_states(pass) -> PNL_UI state letter.  Returns (ended, passes, controller)"""
    c = controller(); n = [0]
    c.tasks['PNL_UI'] = lambda name: ui_states(n[0])
    def delay(ms):
        n[0] += 1
        if n[0] >= maxp: raise sim.Stop()
    c.on_delay = delay
    c.regs[141] = 1; c.regs[140] = 0
    try:
        c.karel['PNL_WDG'].run_main(); return True, n[0], c
    except sim.Stop:
        return False, n[0], c


class Watchdog(unittest.TestCase):
    def setUp(s):
        k = K(controller(), 'PNL_WDG'); s.MAXU = k['TS_MAXU']; s.GONE = k['GONE_N']; s.SCR = k['R_SCR']; s.CLOSE = k['SCR_CLOSE']

    def ends(s, lab, states, want_unread_log=False):
        ok, p, c = run_wdg(states)
        s.assertTrue(ok, '%s: the watchdog did not end (%d passes)' % (lab, p))
        s.assertLessEqual(p, s.MAXU + s.GONE + 1, '%s: ended only after %d passes' % (lab, p))
        s.assertEqual(c.regs.get(s.SCR), s.CLOSE, '%s: panel not marked closed' % lab)
        s.assertEqual(c.regs.get(140), 0, lab)
        s.assertIn('WDG_END', c.files.get(LOG, ''), lab)
        if want_unread_log: s.assertIn('UI_UNREAD', c.files[LOG], '%s: no log line for a status never read' % lab)

    def test_ends_when_aborted(s): s.ends('aborted', lambda p: 'A')
    def test_ends_when_no_such_task(s): s.ends('no such task', lambda p: 'X')
    def test_ends_when_loaded_never_run(s):
        for code in (0, 7, 99, -1):          # whatever a never-run program answers, it is not running or paused
            s.ends('never run, code %d' % code, lambda p, code=code: code)
    def test_ends_when_never_readable(s): s.ends('never readable', lambda p: 'U', want_unread_log=True)
    def test_ends_after_brief_unread_then_aborted(s): s.ends('unread 4 passes then aborted', lambda p: 'U' if p < 4 else 'A')
    def test_ends_when_running_then_aborted(s):
        ok, p, c = run_wdg(lambda p: 'R' if p < 30 else 'A')
        s.assertTrue(ok); s.assertGreaterEqual(p, 30); s.assertEqual(c.regs.get(s.SCR), s.CLOSE)

    def holds(s, lab, states):
        ok, p, c = run_wdg(states, maxp=60)
        s.assertFalse(ok, '%s: the watchdog ended while PNL_UI was alive' % lab)
        s.assertNotEqual(c.regs.get(s.SCR), s.CLOSE, lab)
        s.assertEqual(c.regs.get(144), 60, '%s: heartbeat not counted once per pass' % lab)

    def test_holds_running(s): s.holds('running', lambda p: 'R')
    def test_holds_paused(s): s.holds('paused (SHIFT let go)', lambda p: 'P')
    def test_holds_running_mostly_unreadable(s):
        s.holds('unreadable %d of every %d passes' % (s.MAXU - 1, s.MAXU), lambda p: 'R' if p % s.MAXU == 0 else 'U')


if __name__ == '__main__':
    unittest.main()
