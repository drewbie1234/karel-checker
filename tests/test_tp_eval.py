"""Self-tests of the TP subset interpreter."""
import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from kcheck.tp_eval import TpProg, TpError

def ls(lines, name='T'):
    body = ''.join('%4d:  %s ;\n' % (i + 1, l) for i, l in enumerate(lines))
    return '/PROG  %s\n/ATTR\n/MN\n%s/POS\n/END\n' % (name, body)


class TpEval(unittest.TestCase):
    def run_tp(s, lines, regs=None, ticks=50):
        regs = {} if regs is None else regs; calls = []; n = [0]
        class Stop(Exception): pass
        def tick(sec):
            n[0] += 1
            if n[0] >= ticks: raise Stop()
        h = {'call': lambda nm, a: calls.append((nm, a)), 'tick': tick, 'message': lambda t: calls.append(('MSG', t)), 'pause': lambda: None,
             'get_di': lambda k: k == 3, 'get_do': lambda k: False}
        try: TpProg(ls(lines), regs, h).run()
        except Stop: pass
        return regs, calls

    def test_registers_and_jumps(s):
        r, c = s.run_tp(['R[1]=0', 'LBL[1]', 'R[1]=R[1]+1', 'IF R[1]<5,JMP LBL[1]', 'R[2]=R[1]*(-2)'])
        s.assertEqual(r, {1: 5, 2: -10})

    def test_select_and_call(s):
        r, c = s.run_tp(['R[1]=3', 'SELECT R[1]=1,JMP LBL[1]', '=3,JMP LBL[3]', 'ELSE,JMP LBL[1]', 'LBL[1]', 'END', 'LBL[3]',
                         "CALL PRG('GO',R[1])", 'IF DI[3]=ON,CALL OTHER', 'MESSAGE[done]'])
        s.assertEqual(c, [('PRG', ['GO', 3]), ('OTHER', []), ('MSG', 'done')])

    def test_wait_ticks(s):
        r, c = s.run_tp(['LBL[1]', 'WAIT .20(sec)', 'R[1]=R[1]+1', 'JMP LBL[1]'], regs={1: 0}, ticks=10)
        s.assertEqual(r[1], 9)

    def test_busy_loop_is_an_error(s):
        prog = TpProg(ls(['LBL[1]', 'R[1]=R[1]+1', 'JMP LBL[1]']), {1: 0},
                      {'call': None, 'tick': None, 'message': None, 'pause': None, 'get_di': None, 'get_do': None})
        with s.assertRaises(TpError): prog.run(max_busy=100)

    def test_motion_is_refused(s):
        with s.assertRaises(TpError): s.run_tp(['J P[1] 100% FINE'])
        with s.assertRaises(TpError): s.run_tp(['DO[1]=ON'])

    def test_missing_label(s):
        with s.assertRaises(TpError): s.run_tp(['JMP LBL[9]'])


if __name__ == '__main__':
    unittest.main()
