# Research only (2026-12-27): is the spread between conference strengths real? Shuffle conference membership across FBS teams (sizes
# kept), re-solve, and compare the spread of conference strengths with the real one. Run: .venv/Scripts/python.exe scripts/research/conf_placebo.py
import importlib.util, json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from utils import opponent_strength as ostr
from utils.game_grades import conf_lookup
from utils.store import fill_shutouts
spec = importlib.util.spec_from_file_location("c27", ROOT / "scripts" / "27_conference_strength.py"); c27 = importlib.util.module_from_spec(spec); spec.loader.exec_module(c27)
teams = pd.DataFrame(json.loads((ROOT / "data/raw/teams.json").read_text(encoding="utf-8"))); ids = [int(t) for t in teams.id]
g = fill_shutouts(pd.DataFrame(json.loads((ROOT / "data/raw/games.json").read_text(encoding="utf-8"))))
g = g[(g.season == 2026) & g.home_score.notna() & g.away_score.notna()].to_dict("records")
conf = conf_lookup(ROOT / "data", 2026, teams)
members = c27.members_of(conf, ids)
real = c27.conference_strength(ostr.solve(g, conf, ids), members)
sd_real = np.std([v["strength"] for c, v in real.items() if v["teams"] > 1])
rng = np.random.default_rng(7); placed = [t for t in ids if conf(t)]; sds = []; within = []
for _ in range(20):
    perm = rng.permutation(placed); m = dict(zip(placed, [conf(t) for t in perm]))
    cf = lambda t, m=m: m.get(t)
    sh = c27.conference_strength(ostr.solve(g, cf, ids), c27.members_of(cf, ids))
    sds.append(np.std([v["strength"] for c, v in sh.items() if v["teams"] > 1]))
print(f"spread of conference strength (SD, conferences of 2+ teams): real {sd_real:.2f}; shuffled membership {np.mean(sds):.2f} (max {np.max(sds):.2f} over 20)")
