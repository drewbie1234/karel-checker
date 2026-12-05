# karel-checker

An offline test kit for FANUC KAREL, TP and iPendant web-panel projects. It finds a large class of mistakes on a desktop, before anything is loaded into ROBOGUIDE or onto a controller.

It ships with **[ipendant-karel-panel](https://github.com/drewbie1234/ipendant-karel-panel)** as its demo: the example tests and planted faults run against that repository.

<p align="center">
  <img src="docs/img/kcheck-all.png" alt="Terminal: python3 -m kcheck all, every check PASS" width="720">
</p>

## Why it exists

KAREL and iPendant work is usually proved in ROBOGUIDE, which is the right place for a real controller. A tight desktop loop is still useful: catch a long source line, a mismatched build number, a confirm token that never expires, or a status line that overflows, in seconds rather than a load-and-run cycle. This kit runs the real routines of your project under a small interpreter, drives the page's own JavaScript, and plants faults to prove the checks would have caught them.

Passing these checks proves only that the code passes these checks. It is not a replacement for ROBOGUIDE, and ROBOGUIDE is not a replacement for proving on a robot.

## What it does

- **Runs KAREL offline.** A small interpreter runs the real routines of your `.kl` files (with their `%INCLUDE` files expanded) against a simulated controller: registers, digital I/O, a current position, tasks and their status, `RUN_TASK`, `GET_VAR`, files, and web handlers writing their response file. Reading an uninitialised variable is an error, as on the controller; a STRING too short for its value is recorded.
- **Runs the TP launcher loop** (a subset of TP: registers, labels, IF / JMP, WAIT, MESSAGE, CALL). Any motion, frame or output instruction is refused, by design.
- **Simulates button presses end to end:** the page's own JavaScript (in Node) builds the request, the web handler checks it, the TP loop picks it up, KAREL does the action, the status handler answers and the page's own status-line code reads it.
- **Checks the writer against the checker:** both real sides on the same values (for example the page request encoder, the request checker and the action decoder; a confirm token's generator and its checker; the page's confirm table and the KAREL rule).
- **Static checks:** strict KAREL source rules (line length, ASCII, CRLF, declarations), a semantic pass (names, case clashes, calls, include use), TP `.ls` header and line checks, shared constants and one build number across all files, result codes against the page's text table, ES3-level JavaScript lint of the page, and banned words.
- **Screen fit:** draws every screen of the page at the pendant's 640 × 360 in headless Chrome (in demo mode, with the longest texts) and checks nothing spills out of its region or scrolls.
- **Planted faults (mutations):** makes one deliberate mistake at a time in a copy of the project and checks that the static checks or the tests catch it. A fault that is not caught shows a gap in the tests.

<p align="center">
  <img src="docs/img/kcheck-fit.png" alt="Terminal: kcheck fit, 24 of 24 cases PASS" width="720">
</p>
<p align="center">
  <img src="docs/img/fit-regions.png" alt="Main panel with labelled regions the screen-fit check measures: top, title, app, msg, bar" width="760">
</p>
<p align="center">
  <img src="docs/img/kcheck-mutate.png" alt="Terminal: kcheck mutate, 23 planted faults, 0 not caught, PASS" width="720">
</p>

The region outlines are drawn for this README. The fit command itself writes a plain screenshot of each case when you pass `--png`.

## Quick start

Needs Python 3.10 or later (no extra packages), Node 18 or later, and Google Chrome or Chromium for the screen-fit check only.

```
git clone https://github.com/drewbie1234/karel-checker.git
git clone https://github.com/drewbie1234/ipendant-karel-panel.git   # next to it: the demo's default
cd karel-checker
npm install                                                        # acorn, for the ES3 lint

python3 -m kcheck all --config examples/panel/kcheck.json
python3 -m kcheck fit ../ipendant-karel-panel examples/panel/fitcases.json
(cd examples/panel && python3 -m unittest discover -s tests)
python3 -m unittest discover -s tests                              # the checker's own tests
python3 -m kcheck mutate ../ipendant-karel-panel examples/panel/mutations.json   # a few minutes
```

Set `KCHECK_PROJECT` to test a panel somewhere else, `KCHECK_CHROME` to the Chrome binary, and `KCHECK_SKIP_FIT=1` to skip the screen fit.

## Using it on your own project

1. Copy `examples/panel/` to a folder of your own.
2. Edit `kcheck.json`: folders, the registers your project owns, the names of the shared constants, the build constant, page constants, the FANUC include files you use (they are referenced by name only and stood in for), banned words.
3. Write tests like the ones in `examples/panel/tests/`: a fresh `sim.Controller`, set registers and tasks, press buttons through the page, check results.
4. List screens and their longest texts in `fitcases.json`, and the mistakes you fear most in `mutations.json`.

## How it works

```mermaid
flowchart LR
  subgraph project [Your project]
    KL[KAREL .kl]
    TP[TP .ls]
    PG[Page .STM]
  end
  subgraph kcheck [karel-checker]
    ALL["kcheck all — static checks"]
    FIT["kcheck fit — screen fit"]
    RUN[Interpreter + tests]
    MUT["kcheck mutate — planted faults"]
  end
  KL --> ALL
  TP --> ALL
  PG --> ALL
  PG --> FIT
  KL --> RUN
  TP --> RUN
  PG --> RUN
  RUN --> MUT
  ALL --> MUT
  FIT --> MUT
```

The demo's tests start a simulated controller, run `PNL_UI` as the SHIFT + FWD task, and send the same request codes the page would send. The watchdog, confirm step, busy-register rule and status keys are all exercised against the real KAREL.

## Structure

```
kcheck/__main__.py     command line
kcheck/kl_eval.py      KAREL interpreter (subset)
kcheck/kl_inc.py       %INCLUDE expansion
kcheck/tp_eval.py      TP interpreter (subset, no motion)
kcheck/sim.py          simulated controller (registers, I/O, tasks, files, web handlers)
kcheck/page.py         runs the page's JavaScript in Node
kcheck/strict.py       strict KAREL source rules
kcheck/sem.py          semantic check (with kl_stack.py)
kcheck/ls_check.py     TP .ls checks
kcheck/consts.py       shared constants, build number, result codes
kcheck/text.py         ASCII, CRLF, banned words
kcheck/es3/            ES3 lint (acorn)
kcheck/fit/            screen fit (headless Chrome over the DevTools protocol)
kcheck/mutate.py       planted-fault runner
kcheck/project.py      config loader
examples/panel/        demo config, fit cases, planted faults and tests for ipendant-karel-panel
tests/                 the checker's own tests
docs/img/              screenshots for this README
```

## Tested on

The checks were developed alongside panels that were developed and tested in ROBOGUIDE against R-30iA HandlingTool V7.70 only. The interpreter's behaviour follows what was seen there and what the KAREL documentation describes; where that was not certain it says "to be checked in ROBOGUIDE".

The demo runs against [ipendant-karel-panel](https://github.com/drewbie1234/ipendant-karel-panel). **Those exact panel files have not yet been loaded into ROBOGUIDE**; see that repository's [`docs/CHECKLIST.md`](https://github.com/drewbie1234/ipendant-karel-panel/blob/main/docs/CHECKLIST.md).

## Limits (please read)

- **A subset of KAREL.** The interpreter covers the statements, types and built-ins the demo uses and a few more. Anything else is an error, not a guess. It is not a KAREL translator: the real translator can still refuse code that passes here, and the reverse.
- **Built-ins are stand-ins.** `GET_TSK_INFO`, `GET_PORT_VAL`, `CURPOS`, `RUN_TASK`, file I/O and the rest behave as the simulator says, not necessarily as the controller does. FANUC constant values (for example task status codes) are stand-in numbers, not the real ones.
- **No motion model.** No kinematics, no frames, no speeds, no reach or collision, no safety I/O, no DCS. TP motion is refused rather than simulated.
- **No timing model.** Tasks take turns in a simple, repeatable order; real multitasking, priorities and the web server's timing are not modelled.
- **The page runs in Node and desktop Chrome**, not in the iPendant browser. The ES3 lint and the screen fit narrow the gap but do not close it; fonts differ on the pendant.
- **Not a replacement for ROBOGUIDE**, and ROBOGUIDE is not a replacement for proving on a robot.

## Safety

- No warranty of any kind (see LICENSE once a licence is chosen).
- Passing these checks proves only that the code passes these checks. It does not prove the code is safe or correct on a robot.
- You are responsible for your own risk assessment. Never run untested code on a live cell: prove it in ROBOGUIDE, then on a robot in a safe state.

## Licence

The licence is **to be confirmed**. Until one is chosen and `LICENSE` is replaced, no permission is granted to use, copy, modify or distribute this work, other than to read it.

## Trademarks

FANUC, ROBOGUIDE, iPendant and KAREL are trademarks of FANUC. This project is not affiliated with or endorsed by FANUC. It contains no FANUC software, manuals or include files.
