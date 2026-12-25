"""The Parquet tables must hold what the event files say, and be reproducible."""

import datetime as dt
import json
import shutil
from pathlib import Path

import pytest

from baseball.retro.gamelog import read_gamelog
from baseball.sources.retrosheet.fetch import LEAGUES, RULES
from baseball.warehouse import build, build_id, build_masters, connect

FIXTURES = Path(__file__).parent / "fixtures" / "retrosheet"


@pytest.fixture(scope="module")
def events(tmp_path_factory):
    """Fixture games laid out as <year>/<file>, the way downloads are."""
    root = tmp_path_factory.mktemp("events")
    for path in FIXTURES.glob("*.EV?"):
        (root / path.name[3:7]).mkdir(exist_ok=True)
        shutil.copy(path, root / path.name[3:7])
    (root / "leagues.json").write_text(json.dumps(LEAGUES))
    (root / "rules.json").write_text(json.dumps(RULES))
    return root


@pytest.fixture(scope="module")
def warehouse(events, tmp_path_factory):
    root = tmp_path_factory.mktemp("warehouse")
    build(events, root, jobs=1)
    return root


@pytest.fixture
def con(warehouse):
    return connect(warehouse)


def test_scores_and_hits_match_the_game_logs(con):
    rows = {r.game_id: r for r in read_gamelog(FIXTURES / "gamelogs.csv")}
    games = con.execute("select game_id, score_visitor, score_home from game").fetchall()
    assert {g for g, *_ in games} == set(rows)
    for gid, *score in games:
        assert tuple(score) == rows[gid].runs
    totals = con.execute(
        "select game_id, batting_team, sum(runs), "
        "count(*) filter (result in ('S', 'D', 'DGR', 'T', 'HR')) from event group by all"
    ).fetchall()
    assert len(totals) == 2 * len(rows)
    for gid, team, runs, hits in totals:
        assert (runs, hits) == (rows[gid].runs[team], rows[gid].offense[team]["H"])


def test_substitution_markers_are_not_events(con):
    assert con.execute("select count(*) from event where event_text = 'NP'").fetchone() == (0,)
    assert con.execute(
        "select count(*) from (select game_id from event group by 1 having max(event_seq) + 1 != count(*))"
    ).fetchone() == (0,)


def test_runner_moves_agree_with_outs_and_runs(con):
    bad = con.execute(
        """select count(*) from event e left join (
             select game_id, event_seq, count(*) filter (base_to = 'X') x, count(*) filter (base_to = 'H') h
             from runner_move group by all) m using (game_id, event_seq)
           where e.outs_made != coalesce(x, 0) or e.runs != coalesce(h, 0)"""
    ).fetchone()
    assert bad == (0,)


def test_pitching_change_lines_up_with_the_pitcher_in_the_events(con):
    checked, wrong = con.execute(
        """select count(*), count(*) filter (e.pitcher_id != c.pitcher_in)
           from pitching_change c join event e using (game_id, event_seq)
           where e.batting_team != c.team"""
    ).fetchone()
    assert checked > 0 and wrong == 0


def test_starters_have_event_seq_zero(con):
    assert con.execute("select count(*) from lineup where is_start and event_seq != 0").fetchone() == (0,)


def test_unknown_count_is_null(con):
    assert con.execute(
        "select count(*) from event where game_id = 'BOS190706070' and balls is not null"
    ).fetchone() == (0,)


def test_game_columns(con):
    assert con.execute(
        "select season, league, date, visitor, home, use_dh, home_bats_first from game where game_id = 'BOS201904090'"
    ).fetchone() == (2019, "AL", dt.date(2019, 4, 9), "TOR", "BOS", True, False)
    assert con.execute("select home_bats_first from game where game_id = 'CIN190706092'").fetchone() == (True,)


def test_unchanged_seasons_are_skipped_and_changed_ones_rebuilt(events, tmp_path):
    source = tmp_path / "events"
    shutil.copytree(events, source)
    root = tmp_path / "wh"
    assert not any(m["skipped"] for m in build(source, root, jobs=1))
    first = build_id(root)
    assert all(m["skipped"] for m in build(source, root, jobs=1))
    assert build_id(root) == first

    path = next((source / "2019").glob("*.EVA"))
    path.write_bytes(path.read_bytes().replace(b"info,attendance", b"info,attendancx", 1))
    rebuilt = [m["season"] for m in build(source, root, jobs=1) if not m["skipped"]]
    assert rebuilt == [2019]
    assert build_id(root) != first


def test_rebuilding_from_scratch_gives_identical_files(events, warehouse, tmp_path):
    build(events, tmp_path, jobs=1)
    files = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*.parquet"))
    assert files
    assert all((tmp_path / f).read_bytes() == (warehouse / f).read_bytes() for f in files)


def test_a_league_the_source_does_not_name_is_an_error(events, tmp_path):
    source = tmp_path / "events"
    shutil.copytree(events, source)
    (source / "leagues.json").write_text('{".EVN": "NL"}')
    with pytest.raises(ValueError, match="EVA"):
        build(source, tmp_path / "wh", jobs=1)


def test_rules_hold_for_the_leagues_and_seasons_the_source_says(events, tmp_path):
    source = tmp_path / "events"
    shutil.copytree(events, source)
    seasons = sorted(int(d.name) for d in source.iterdir() if d.is_dir())
    last = seasons[-1]
    (source / "rules.json").write_text(json.dumps({"NL": {"automatic_runner": [last, None]}, "AL": {"automatic_runner": [1800, last - 1]}}))
    build(source, tmp_path / "wh", jobs=1)
    rows = connect(tmp_path / "wh").execute("select season, league, rule from league_rule").fetchall()
    assert set(rows) == {(last, "NL", "automatic_runner")} | {(s, "AL", "automatic_runner") for s in seasons[:-1]}
    # without the file no league has any of them
    (source / "rules.json").unlink()
    build(source, tmp_path / "none", jobs=1)
    assert connect(tmp_path / "none").execute("select count(*) from league_rule").fetchone() == (0,)
    (source / "rules.json").write_text('{"NL": {"golden_goal": [2000, null]}}')
    with pytest.raises(ValueError, match="golden_goal"):
        build(source, tmp_path / "other", jobs=1)


def test_missing_season_is_an_error(events, tmp_path):
    with pytest.raises(FileNotFoundError):
        build(events, tmp_path, seasons=[1800], jobs=1)


def test_masters(tmp_path):
    bio = tmp_path / "bio"
    bio.mkdir()
    (bio / "biofile0.csv").write_text("id,lastname,bats\nohtas001,Ohtani,L\nnobod101,Nobody,\n", encoding="utf-8")
    (bio / "teams0.csv").write_text("team,city\nBOS,Boston\n", encoding="utf-8")
    (bio / "ballparks0.csv").write_text("site,name\nBOS07,Fenway Park\n", encoding="utf-8")
    build_masters(bio, tmp_path / "wh")
    con = connect(tmp_path / "wh")
    assert con.execute("select lastname, bats from person order by id").fetchall() == [("Nobody", None), ("Ohtani", "L")]
    assert con.execute("select name from park").fetchall() == [("Fenway Park",)]
