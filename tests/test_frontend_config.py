"""Constants in the app's js/config.js that must agree with files the exporter wrote.

config.js loads synchronously before any fetch, so it cannot discover what is on
disk at runtime; each constant here mirrors something the pipeline produced, and
this is what stops the two drifting. Same pattern as
test_export_contract.py::test_frontend_season_constants_agree.
"""

import json
import re
from pathlib import Path

import pytest

APP = Path(__file__).parent.parent.parent / "cfb-analytics-app"
APP_JS = APP / "js" / "config.js"
APP_DATA = APP / "data"

pytestmark = pytest.mark.skipif(
    not (APP_JS.exists() and APP_DATA.exists()),
    reason="cfb-analytics-app not present in this checkout",
)


def _js_int_list(name: str) -> list[int]:
    m = re.search(rf"{name}:\s*\[([^\]]*)\]", APP_JS.read_text(encoding="utf-8"))
    assert m, f"config.js has no {name}"
    return [int(x) for x in re.findall(r"\d{4}", m.group(1))]


def test_no_ea_data_is_exported_or_referenced():
    """EA CFB 27 ratings were removed on 2026-10-27. Nothing may bring them back.

    No ea_ratings_* file in the export, no EA_SEASONS constant in config.js, and
    no ea_ovr column on any exported player row. A third-party's ratings were
    published whole once; this is the guard that keeps the removal a removal.
    """
    assert not list(APP_DATA.glob("ea_ratings*.json")), "an EA ratings file is being exported"
    assert "EA_SEASONS" not in APP_JS.read_text(encoding="utf-8"), "config.js still lists EA seasons"
    players = APP_DATA / "players_2026.json"
    if players.exists():
        import json
        rows = json.loads(players.read_text(encoding="utf-8"))
        assert not any("ea_ovr" in r for r in rows), "players_2026.json still carries ea_ovr"


def test_the_version_shown_is_the_newest_build_log_entry():
    """CONFIG.VERSION must equal the version of the first (newest) entry in js/changes.js.

    The classic sidebar printed a hand-typed "v4.21.0" two releases after v4.21; one constant checked here
    is what stops that drifting again.
    """
    m = re.search(r'VERSION:\s*"([^"]+)"', APP_JS.read_text(encoding="utf-8"))
    assert m, "config.js has no VERSION"
    changes = (APP / "js" / "changes.js").read_text(encoding="utf-8")
    newest = re.search(r'const CHANGES = \[\s*\{\s*id:\s*"[^"]*",\s*version:\s*"([^"]+)"', changes)
    assert newest, "js/changes.js has no first entry with a version"
    assert m.group(1) == newest.group(1), f"config.js VERSION {m.group(1)} != newest Build Log entry {newest.group(1)}"


def test_every_file_the_menu_loads_carries_the_release():
    """Each local script and stylesheet in menu.html is loaded as ?v=<CONFIG.VERSION>.

    GitHub Pages lets a browser keep a file for 10 minutes; without the release in the address a visitor after a push can run old
    scripts, or old scripts beside a new page (v4.32.1: the owner saw none of v4.32 and could not tell why).
    """
    version = re.search(r'VERSION:\s*"([^"]+)"', APP_JS.read_text(encoding="utf-8")).group(1)
    menu = (APP / "menu.html").read_text(encoding="utf-8")
    loads = re.findall(r'(?:src|href)="((?:js|css)/[^"?]+)(?:\?v=([^"]*))?"', menu)
    # Every local script and stylesheet tag was read (v4.64: a fixed floor of 30 broke when What If and Research began loading their
    # code on demand; what it guarded was the pattern matching nothing).
    tags = len(re.findall(r'<script src="js/', menu)) + len(re.findall(r'<link rel="stylesheet" href="css/', menu))
    assert tags >= 20 and len(loads) == tags, f"read {len(loads)} of menu.html's {tags} local script and stylesheet tags"
    stale = [f"{f} ?v={v or '(none)'}" for f, v in loads if v != version]
    assert not stale, f"not loaded as ?v={version}: {stale}"


def test_transfer_seasons_match_exported_files():
    """TRANSFER_SEASONS must list exactly the seasons with a transfers_{season}.json.

    The League page's portal tab offers these seasons. One listed without a file
    is a 404 on that tab; a file not listed is a season of moves the site never
    shows.
    """
    on_disk = sorted(int(m.group(1)) for p in APP_DATA.glob("transfers_*.json")
                     if (m := re.fullmatch(r"transfers_(\d{4})\.json", p.name)))
    assert _js_int_list("TRANSFER_SEASONS") == on_disk, (
        f"config.js TRANSFER_SEASONS {_js_int_list('TRANSFER_SEASONS')} != exported files {on_disk}"
    )


def test_live_seasons_match_exported_files():
    """LIVE_SEASONS must list exactly the seasons with a live_{season}.json.

    The '26 page asks for the file only for a listed season. One listed without a
    file is a 404 on every visit; a file not listed is a season of part-season
    ratings the site never shows.
    """
    on_disk = sorted(int(m.group(1)) for p in APP_DATA.glob("live_*.json")
                     if (m := re.fullmatch(r"live_(\d{4})\.json", p.name)))
    assert _js_int_list("LIVE_SEASONS") == on_disk, (
        f"config.js LIVE_SEASONS {_js_int_list('LIVE_SEASONS')} != exported files {on_disk}"
    )


def test_conference_seasons_match_exported_files():
    """CONFERENCE_SEASONS must list exactly the seasons with a conference_strength_{season}.json (script 27).

    The Conferences page asks for the file only for a listed season, and says so for any other.
    """
    on_disk = sorted(int(m.group(1)) for p in APP_DATA.glob("conference_strength_*.json")
                     if (m := re.fullmatch(r"conference_strength_(\d{4})\.json", p.name)))
    assert _js_int_list("CONFERENCE_SEASONS") == on_disk, (
        f"config.js CONFERENCE_SEASONS {_js_int_list('CONFERENCE_SEASONS')} != exported files {on_disk}"
    )


def test_weekly_seasons_match_exported_files():
    """WEEKLY_SEASONS must list exactly the seasons with both weekly_teams_{season}.json and weekly_players_{season}.json.

    The team page and the player card ask for the week-by-week files only for a listed season. One listed without its files is
    a 404 on every visit; files not listed are a progression the site never shows.
    """
    def seasons(prefix):
        return {int(m.group(1)) for p in APP_DATA.glob(f"{prefix}_*.json") if (m := re.fullmatch(rf"{prefix}_(\d{{4}})\.json", p.name))}
    on_disk = sorted(seasons("weekly_teams") & seasons("weekly_players"))
    assert _js_int_list("WEEKLY_SEASONS") == on_disk, (
        f"config.js WEEKLY_SEASONS {_js_int_list('WEEKLY_SEASONS')} != exported file pairs {on_disk}"
    )
    assert seasons("weekly_teams") == seasons("weekly_players"), "a weekly teams file has no players file (or the reverse)"


def test_gamelog_seasons_match_exported_files():
    """GAMELOG_SEASONS must list exactly the seasons with gamelog_{season}_{team}.json files (script 12).

    The player card's Games tab asks for a team's file only for a listed season; one listed without files is a 404 on every card,
    and files not listed are a tab the site never shows.
    """
    on_disk = sorted({int(m.group(1)) for p in APP_DATA.glob("gamelog_*_*.json")
                      if (m := re.fullmatch(r"gamelog_(\d{4})_\d+\.json", p.name))})
    assert _js_int_list("GAMELOG_SEASONS") == on_disk, (
        f"config.js GAMELOG_SEASONS {_js_int_list('GAMELOG_SEASONS')} != exported seasons {on_disk}"
    )


def test_recruiting_seasons_match_exported_files():
    """RECRUITING_SEASONS must list exactly the class years with a recruiting_{year}.json.

    The menu's Recruiting screen offers these years. One listed without a file is a 404;
    a file not listed is a class the site never shows.
    """
    on_disk = sorted(int(m.group(1)) for p in APP_DATA.glob("recruiting_[0-9]*.json")
                     if (m := re.fullmatch(r"recruiting_(\d{4})\.json", p.name)))
    assert _js_int_list("RECRUITING_SEASONS") == on_disk, (
        f"config.js RECRUITING_SEASONS {_js_int_list('RECRUITING_SEASONS')} != exported files {on_disk}"
    )


def test_card_shard_count_matches_the_export_script():
    """CONFIG.CARD_SHARDS must equal script 12's CARD_SHARDS: the shard a card is read from is
    player_id % CARD_SHARDS in both places, and a mismatch reads the wrong file for most players."""
    js = int(re.search(r"CARD_SHARDS:\s*(\d+)", (APP_DATA.parent / "js" / "config.js").read_text(encoding="utf-8")).group(1))
    py = int(re.search(r"^CARD_SHARDS = (\d+)", (Path(__file__).parent.parent / "scripts" / "12_export_frontend_json.py")
                       .read_text(encoding="utf-8"), re.M).group(1))
    assert js == py, f"config.js CARD_SHARDS {js} != script 12 CARD_SHARDS {py}"


def test_power_game_seasons_match_exported_files():
    """POWER_GAME_SEASONS must list exactly the seasons with a power_games_{season}.json.

    The Rankings screen asks for these to explain each ranking. One listed without a file is a 404;
    a file not listed is an explanation the screen never shows.
    """
    on_disk = sorted(int(m.group(1)) for p in APP_DATA.glob("power_games_[0-9]*.json")
                     if (m := re.fullmatch(r"power_games_(\d{4})\.json", p.name)))
    assert _js_int_list("POWER_GAME_SEASONS") == on_disk, (
        f"config.js POWER_GAME_SEASONS {_js_int_list('POWER_GAME_SEASONS')} != exported files {on_disk}"
    )


def test_headline_weights_match_script_10():
    """HEADLINE_WEIGHTS in config.js (the Compare screen's shares) must equal the blend script 10 computes the headline with."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_s10cfg", Path(__file__).parent.parent / "scripts" / "10_compute_team_ratings.py")
    s10 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s10)
    m = re.search(r"HEADLINE_WEIGHTS:\s*\{\s*roster:\s*([\d./ ]+),\s*stats:\s*([\d./ ]+),\s*results:\s*([\d./ ]+)\s*\}", APP_JS.read_text(encoding="utf-8"))
    assert m, "config.js has no HEADLINE_WEIGHTS"
    roster, stats, results = (eval(x, {"__builtins__": {}}) for x in m.groups())
    assert (roster, stats, results) == pytest.approx((s10.W_ROSTER_BLEND, s10.W_STATS_BLEND, s10.W_RESULTS_BLEND))


def test_headshot_team_seasons_are_the_mapping_season():
    """v4.49: HEADSHOT_TEAM_SEASONS is the season headshots.json was matched on, the one with headshots/{season}/ beside it. A season
    listed without its folder would fall back to the whole mapping quietly; a stale one would show last season's cut."""
    hs = json.loads((APP_DATA / "headshots.json").read_text(encoding="utf-8"))
    folders = sorted(int(p.name) for p in (APP_DATA / "headshots").iterdir() if p.is_dir())
    assert _js_int_list("HEADSHOT_TEAM_SEASONS") == [hs["season"]] == folders
