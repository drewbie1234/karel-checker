"""Shared set-up for the panel example tests: the project folder (KCHECK_PROJECT, or the default in
kcheck.json: the ipendant-karel-panel repository next to this one) and a fresh simulated controller."""
import os, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
CHECKER = HERE.parents[2]
sys.path.insert(0, str(CHECKER))
from kcheck.project import Project
from kcheck import sim, page, kl_eval

P = Project(HERE.parent / 'kcheck.json', os.environ.get('KCHECK_PROJECT'))
PAGE = P.page
LOG = 'FR:PNL_LOG.CSV'


def controller(**kw):
    c = sim.Controller(P.karel, P.tp, P.c, **kw)
    return c


def K(ctl, name):
    """the CONSTs of a KAREL program, upper-case names"""
    return {k.upper(): v for k, v in ctl.karel[name].consts.items()}


def js(*exprs, setup=''):
    return page.evaluate(PAGE, exprs, setup=setup)
