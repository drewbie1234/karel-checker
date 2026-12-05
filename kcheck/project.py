"""A project config (JSON) tells the checks where things are and which names are shared.

Keys (all optional except where a check needs them):
  default_project    folder of the project, relative to the config file (KCHECK_PROJECT or --project wins)
  karel, tp, page    the KAREL folder, the TP (.ls) folder, the web page, relative to the project
  external_includes  include files that are not in the project (FANUC-shipped ones, for example kliotyps)
  external_names     names those files declare, so the semantic check accepts them
  standin            stand-in values for those names in the simulator (only their identity matters)
  own_registers      the registers the panel may write; every other write fails in the simulator
  register_consts    KAREL CONST names that hold register numbers: every R[n] in TP must be one of them
  build_const        the KAREL CONST holding the build number (the same in every program)
  version_call       the first TP argument of the build-check call, e.g. VERSION in CALL PNL_ACT('VERSION',1)
  page_consts        {page JS variable: KAREL CONST} pairs that must hold the same value
  result_prefix      prefix of the KAREL result-code CONSTs (E_), and page_result_table: the JS object
                     whose keys must be exactly those codes
  message_max        longest TP MESSAGE[] text
  banned_words       words that must not appear in any text file of the project
  no_motion          TP programs must contain no motion line
  response_file      the file a KAREL web handler writes its answer to (simulator)"""
import json, os, pathlib


class Project:
    def __init__(s, config, project=None):
        s.config_path = pathlib.Path(config).resolve()
        s.c = json.loads(s.config_path.read_text())
        d = project or os.environ.get('KCHECK_PROJECT') or s.c.get('default_project')
        if not d: raise SystemExit('no project folder: give --project or set KCHECK_PROJECT')
        s.dir = (s.config_path.parent / d).resolve() if not os.path.isabs(str(d)) else pathlib.Path(d)
        if not s.dir.is_dir(): raise SystemExit('project folder not found: %s' % s.dir)

    def get(s, k, d=None): return s.c.get(k, d)
    def path(s, k): return s.dir / s.c[k] if k in s.c else None
    @property
    def karel(s): return s.path('karel')
    @property
    def tp(s): return s.path('tp')
    @property
    def page(s): return s.path('page')
