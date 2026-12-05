"""A desktop stand-in for the controller, so real KAREL programs and TP programs can run together.

Controller(karel_dir, tp_dir, project) loads every KAREL program (includes expanded) with kl_eval and every
TP program with tp_eval.  Program variables persist between calls, as they do on the controller.

What it models: numeric registers, digital inputs and outputs (read), the current position and joint
angles (values a test sets), task states for GET_TSK_INFO, files (open / write / close / IO_STATUS),
TP parameters (GET_TPE_PRM), web handler calls (URL parameters copied into program STRING variables),
GET_VAR between programs, RUN_TASK (recorded; the started task is not run unless the test runs it).
What it does not model: motion, timing, multitasking, the real file system, alarms, anything not listed.
A call with no stand-in raises KlError, so a program that does more than the test expects fails.

read_only=True (the default) refuses every write to the robot side: outputs, position registers,
system variables, SET_VAR on another program.  Only SET_INT_REG to the registers in
project['own_registers'] is allowed."""
import pathlib
from . import kl_eval, kl_inc, tp_eval

# Stand-in values for names that come from FANUC-shipped include files.  Only their identity matters:
# the tests never depend on the real numbers, which are not copied here.
STANDIN = {'PG_RUNNING': 101, 'PG_PAUSED': 102, 'PG_ABORTED': 103, 'TSK_STATUS': 201,
           'io_din': 301, 'io_dout': 302}
NEVER_RUN_IV = 0            # what this stand-in answers for a loaded, never-run program (any non-running code)
UNREAD_ST = 99001           # a GET_TSK_INFO status that is neither 0 nor "no such task"


class Stop(Exception):
    """raise from a tick / delay hook to end a run that would otherwise loop for ever"""


class Controller:
    def __init__(s, karel_dir=None, tp_dir=None, project=None, read_only=True):
        s.project = project or {}
        s.read_only = read_only
        s.own_regs = set(s.project.get('own_registers', []))
        s.reg_count = s.project.get('register_count', 200)
        s.io_count = s.project.get('io_count', 512)
        s.notsk = s.project.get('no_such_task_status', 7073)
        s.regs = {}; s.di = {}; s.do = {}
        s.pos = dict(x=0.0, y=0.0, z=0.0, w=0.0, p=0.0, r=0.0)
        s.joints = [0.0] * 6
        s.tasks = {}           # name -> 'R' running, 'P' paused, 'A' aborted, 'N' loaded never run, 'X' no such task, 'U' not readable
        s.files = {}; s.open = {}; s.fail_files = set()
        s.events = []; s.messages = []; s.time = 1000
        s.on_delay = None; s.on_tick = None
        s.karel = {}; s.tp = {}; s.tpe = []
        s.standin = dict(STANDIN); s.standin.update(s.project.get('standin', {}))
        if karel_dir:
            for p in kl_inc.programs(karel_dir):
                t = kl_inc.text(p, s.project.get('external_includes', []))
                prog = kl_eval.Prog(t, s.hooks(), s.standin)
                s.karel[prog.name] = prog
        if tp_dir:
            for p in sorted(pathlib.Path(tp_dir).glob('*')):
                if p.suffix.lower() == '.ls':
                    t = p.read_bytes().decode('ascii'); s.tp[tp_eval.name_of(t)] = t

    # ---- hooks: each receives kl_eval.Ref objects for its arguments
    def hooks(s):
        H = {}
        def g(r):
            v = r.get()
            if v is None: raise kl_eval.KlError('uninitialised value passed to a built-in (a run-time error on the controller)')
            return v

        def need_write(what):
            if s.read_only: raise kl_eval.KlError('write refused in read-only mode: ' + what)
        # registers
        def get_reg(n, rf, iv, rv, st):
            n = int(g(n))
            if n < 1 or n > s.reg_count: st.put(1); return
            v = s.regs.get(n, 0)
            if isinstance(v, float): rf.put(True); rv.put(v); iv.put(0)
            else: rf.put(False); iv.put(int(v)); rv.put(0.0)
            st.put(0)
        def set_int_reg(n, v, st):
            n = int(g(n))
            if s.read_only and n not in s.own_regs: raise kl_eval.KlError('SET_INT_REG R[%d]: not a panel register' % n)
            if n < 1 or n > s.reg_count: st.put(1); return
            s.regs[n] = int(g(v)); s.events.append(('SET_REG', n, int(g(v)))); st.put(0)
        H.update(get_reg=get_reg, set_int_reg=set_int_reg)
        for w in ('set_real_reg', 'set_pos_reg', 'set_jpos_reg', 'set_epos_reg', 'set_port_val', 'set_port_sim', 'clr_port_sim',
                  'set_var', 'set_pos_tpe', 'set_jpos_tpe', 'set_epos_tpe', 'set_str_reg'):
            H[w] = (lambda w: lambda *a: need_write(w.upper()) or s.events.append((w.upper(),)))(w)
        # ports
        def get_port_val(typ, n, v, st):
            t, n = g(typ), int(g(n))
            if n < 1 or n > s.io_count: st.put(1); return
            if t == s.standin['io_din']: v.put(int(bool(s.di.get(n, 0)))); st.put(0)
            elif t == s.standin['io_dout']: v.put(int(bool(s.do.get(n, 0)))); st.put(0)
            else: st.put(1)
        H['get_port_val'] = get_port_val
        # position
        H['curpos'] = lambda a, b, grp: kl_eval.Rec(ext1=0.0, ext2=0.0, ext3=0.0, **s.pos)
        H['curjpos'] = lambda a, b, grp: kl_eval.Rec(j=list(s.joints) + [0.0] * (10 - len(s.joints)))
        def cnv_jpos_rel(jp, arr, st):
            j = g(jp).j; a = g(arr)
            for k in range(1, min(len(a), len(s.joints)) + 1): a[k] = j[k - 1]
            st.put(0)
        H['cnv_jpos_rel'] = cnv_jpos_rel
        # TP parameters
        def get_tpe_prm(n, dt, iv, rv, sv, st):
            n = int(g(n))
            if n < 1 or n > len(s.tpe): st.put(1); return
            v = s.tpe[n - 1]
            if isinstance(v, str): dt.put(3); sv.put(v)
            elif isinstance(v, float): dt.put(2); rv.put(v)
            else: dt.put(1); iv.put(int(v))
            st.put(0)
        H['get_tpe_prm'] = get_tpe_prm
        # tasks
        def get_tsk_info(name, tno, item, iv, sv, st):
            k = s.tasks.get(g(name).upper(), 'X')
            if callable(k): k = k(g(name).upper())
            if k == 'X': st.put(s.notsk); return
            if k == 'U': st.put(UNREAD_ST); return
            iv.put({'R': s.standin['PG_RUNNING'], 'P': s.standin['PG_PAUSED'], 'A': s.standin['PG_ABORTED']}.get(k, NEVER_RUN_IV if k == 'N' else k))
            st.put(0)
        def run_task(name, line, psft, tpm, lock, st):
            s.events.append(('RUN_TASK', g(name).upper())); s.tasks[g(name).upper()] = 'R'; st.put(0)
        H.update(get_tsk_info=get_tsk_info, run_task=run_task)
        H['abort_task'] = lambda name, a, b, st: (s.events.append(('ABORT_TASK', g(name).upper())), st.put(0))
        # variables of other programs
        def get_var(entry, prog, var, val, st):
            p = s.karel.get(g(prog).upper())
            nm = g(var).lower()
            if p is None or nm not in p.glob or p.glob[nm] is None: st.put(1); return
            val.put(p.glob[nm]); st.put(0)
        H['get_var'] = get_var
        # text
        H['str_len'] = lambda t: len(g(t))
        def sub_str(t, a, n):
            t, a, n = g(t), int(g(a)), int(g(n))
            if a < 1 or n < 0: raise kl_eval.KlError('SUB_STR out of range')
            return t[a - 1:a - 1 + n]
        H['sub_str'] = sub_str
        H['cnv_int_str'] = lambda v, ln, base, t: t.put(str(int(g(v))).rjust(int(g(ln))))
        H['cnv_real_str'] = lambda v, ln, nd, t: t.put(('%.*f' % (int(g(nd)), float(g(v)))).rjust(int(g(ln))))
        def cnv_str_int(t, v):
            try: v.put(int(g(t).strip()))
            except ValueError: v.put(None)
        H['cnv_str_int'] = cnv_str_int
        H['round'] = lambda v: int(round(g(v)))
        H['trunc'] = lambda v: int(g(v))
        H['abs'] = lambda v: abs(g(v))
        # time
        H['get_time'] = lambda tv: tv.put(s.time)
        H['cnv_time_str'] = lambda tv, ts: ts.put('05-DEC-26 12:00 ')
        # files
        def open_file(fv, mode, name):
            if name in s.fail_files: s.open[fv] = None; return
            s.open[fv] = name
            if mode.upper() == 'RW': s.files[name] = ''
            else: s.files.setdefault(name, '')
        def write(fv, vals):
            name = s.open.get(fv)
            if name is None: raise kl_eval.KlError('WRITE to a file that is not open')
            s.files[name] += ''.join(('%d' % v if isinstance(v, int) and not isinstance(v, bool) else str(v)) for v in vals)
        def close_file(fv): s.open.pop(fv, None)
        H.update(open_file=open_file, write=write, close_file=close_file)
        H['io_status'] = lambda f: 0 if s.open.get(g(f)) else 1
        def delay(ms):
            if s.on_delay: s.on_delay(ms)
        H['delay'] = delay
        return H

    # ---- running
    def call_karel(s, name, *args):
        """CALL name(args) from TP: GET_TPE_PRM sees args"""
        p = s.karel.get(name.upper())
        if p is None: raise kl_eval.KlError('KAREL program not loaded: ' + name)
        save = s.tpe; s.tpe = list(args)
        try: p.run_main()
        finally: s.tpe = save

    def web(s, name, **params):
        """/KAREL/name?k=v...: copies each parameter into the program's STRING variable of that name,
        runs it and answers the response file text"""
        p = s.karel.get(name.upper())
        if p is None: raise kl_eval.KlError('KAREL program not loaded: ' + name)
        for k, v in params.items():
            if k.lower() in p.glob: p.glob[k.lower()] = str(v)
        resp = s.project.get('response_file', 'RD:RESPONSE.HTM')
        s.files.pop(resp, None)
        p.run_main()
        return s.files.get(resp, '')

    def run_tp(s, name, ticks=100, on_tick=None, max_busy=2000):
        """run TP program name as the task the operator started with SHIFT + FWD.  on_tick(ctl, n) is
        called at every WAIT; the run ends after `ticks` WAITs or at the end of the program.  More than
        max_busy lines without a WAIT is an error (a busy loop)."""
        t = s.tp.get(name.upper())
        if t is None: raise tp_eval.TpError('TP program not loaded: ' + name)
        n = [0]
        def tick(sec):
            n[0] += 1; s.time += 1; prog.busy = 0
            if on_tick: on_tick(s, n[0])
            if n[0] >= ticks: raise Stop()
        H = {'call': lambda nm, a: s.call_karel(nm, *a) if nm in s.karel else s._tp_call(nm, a, tick),
             'tick': tick, 'message': s.messages.append, 'pause': lambda: None,
             'get_di': lambda k: s.di.get(k, 0), 'get_do': lambda k: s.do.get(k, 0)}
        s.tasks[name.upper()] = 'R'
        prog = tp_eval.TpProg(t, s.regs, H)
        try:
            prog.run(max_busy=max_busy); s.tasks[name.upper()] = 'A'; return 'ended'
        except Stop:
            return 'stopped'

    def _tp_call(s, nm, args, tick):
        t = s.tp.get(nm)
        if t is None: raise tp_eval.TpError('CALL %s: not loaded' % nm)
        H = {'call': lambda n2, a: s.call_karel(n2, *a) if n2 in s.karel else s._tp_call(n2, a, tick), 'tick': tick,
             'message': s.messages.append, 'pause': lambda: None, 'get_di': lambda k: s.di.get(k, 0), 'get_do': lambda k: s.do.get(k, 0)}
        tp_eval.TpProg(t, s.regs, H, args).run()
