"""bay-scoreboard configuration: config.example.toml (the documented defaults) overlaid by
config.toml (this machine's values, git-ignored). Standard library only (3.11+).

    import scoreboard_config as cfg
    cfg.get("server.port")            # a setting by dotted name
    cfg.get("league.embed_url")

    python scoreboard_config.py       # show what is in effect
    python scoreboard_config.py --get server.port
"""
import json
import os
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLE = ROOT / "config.example.toml"
LOCAL = Path(os.environ["GSPRO_SCOREBOARD_CONFIG"]) if os.environ.get("GSPRO_SCOREBOARD_CONFIG") else ROOT / "config.toml"

_MISSING = object()


def _merge(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def _load():
    cfg = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
    source = None
    if LOCAL.is_file():
        _merge(cfg, tomllib.loads(LOCAL.read_text(encoding="utf-8")))
        source = LOCAL
    return cfg, source


CFG, SOURCE = _load()


def get(dotted, default=_MISSING):
    node = CFG
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            if default is _MISSING:
                raise KeyError("No setting %r in %s or %s" % (dotted, EXAMPLE.name, LOCAL.name))
            return default
        node = node[part]
    return node


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--get":
        print(get(sys.argv[2]))
    else:
        print("defaults: %s" % EXAMPLE)
        print("override: %s" % (SOURCE or "(none -- using defaults only)"))
        print(json.dumps(CFG, indent=2))
