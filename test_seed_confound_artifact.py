"""Guard the paper's headline table against silent drift.

The methods note reports its numbers *from* the committed artifacts in `data/`
rather than from prose, so the paper's claim and the data cannot diverge
unnoticed. These tests re-derive the table from those files and assert the three
claims the note actually makes:

  1. the unseeded default collapses N runs to ONE world state (SD = 0),
  2. an explicit `seed=0` resolves to the SAME walkthrough seed (the falsy-
     coalescing trap), and
  3. a randomized positive seed restores variation.

Plus the version-invariance claim: the artifacts for two engine versions must be
identical in every field except `jericho_version`; these tests are the only check
of that claim.

Stdlib only; needs no engine (it reads committed JSON), so it runs in the fast CI
suite. Regenerate the artifacts with `python seed_confound_demo.py --rom PATH --out`.
"""
from __future__ import annotations

import json
import pathlib
import statistics as st

import pytest

DATA = pathlib.Path(__file__).parent / "data"
WALKTHROUGH_SEED = 12  # Zork I's bindings seed — the frozen tape the note is about
ARTIFACTS = sorted(DATA.glob("seed_confound_demo_jericho-*.json"))


def _load(path: pathlib.Path) -> dict:
    return json.loads(path.read_text())


def _condition(artifact: dict, needle: str) -> dict:
    matches = [c for c in artifact["conditions"] if needle in c["condition"]]
    assert len(matches) == 1, f"expected exactly one {needle!r} condition, got {len(matches)}"
    return matches[0]


def _assert_summary_matches_runs(cond: dict) -> None:
    """Re-derive every tabled summary statistic directly from `runs[]`."""
    runs = cond["runs"]
    scores = [r["score"] for r in runs]
    assert cond["n"] == len(runs)
    assert cond["score_mean"] == pytest.approx(st.mean(scores), abs=1e-12)
    expected_sd = st.pstdev(scores) if len(scores) > 1 else 0.0
    assert cond["score_sd"] == pytest.approx(expected_sd, abs=1e-12)
    assert cond["score_min"] == min(scores)
    assert cond["score_max"] == max(scores)
    assert cond["distinct_scores"] == len(set(scores))
    assert cond["distinct_world_states"] == len({r["state_hash"] for r in runs})
    assert cond["deaths"] == sum(1 for r in runs if r["died"])
    assert cond["victories"] == sum(1 for r in runs if r.get("victory", False))
    expected_seeds = sorted({r["resolved_seed"] for r in runs if r["resolved_seed"] is not None})
    assert cond["resolved_seeds"] == expected_seeds


def test_artifacts_exist():
    """The note cites these files; a missing artifact means an uncitable claim."""
    assert ARTIFACTS, (
        "no data/seed_confound_demo_jericho-*.json — regenerate with "
        "`python seed_confound_demo.py --rom PATH --out`"
    )


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_artifact_is_self_describing(path):
    """Enough provenance to tell a changed finding from a changed environment."""
    a = _load(path)
    for field in ("jericho_version", "rom", "rom_sha256", "meta_seed", "actions",
                  "action_list", "runs_per_condition", "conditions"):
        assert field in a, f"{path.name}: missing provenance field {field!r}"
    assert a["actions"] == len(a["action_list"])
    assert len(a["conditions"]) == 3
    for cond in a["conditions"]:
        assert cond["n"] == a["runs_per_condition"]
        assert len(cond["runs"]) == cond["n"]
        _assert_summary_matches_runs(cond)


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_default_collapses_to_one_realization(path):
    """Claim 1: N 'independent' runs are N copies of one draw."""
    cond = _condition(_load(path), "default")
    assert cond["distinct_world_states"] == 1
    assert cond["score_sd"] == 0.0
    assert cond["resolved_seeds"] == [WALKTHROUGH_SEED]


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_seed_zero_rebinds_the_walkthrough_seed(path):
    """Claim 2: `seed=0` re-binds the walkthrough seed, via `seed or bindings[…]`."""
    cond = _condition(_load(path), "seed=0")
    assert cond["resolved_seeds"] == [WALKTHROUGH_SEED]
    assert cond["distinct_world_states"] == 1
    assert cond["score_sd"] == 0.0


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_randomized_seeds_recover_a_distribution(path):
    """Claim 3: same actions, real spread — the spread comes from the engine RNG."""
    a = _load(path)
    cond = _condition(a, "randomized")
    assert cond["distinct_world_states"] > 1
    assert cond["score_sd"] > 0.0
    # The fix's lower bound of 1 is not arbitrary: a 0 would re-bind the walkthrough
    # seed through the same falsy-coalescing path.
    assert all(s >= 1 for s in cond["resolved_seeds"])
    assert WALKTHROUGH_SEED not in cond["resolved_seeds"]


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_every_condition_ran_the_same_number_of_times(path):
    """Equal N per condition, over a non-empty action list.

    Note what this does NOT check. The demonstration depends on the action
    sequence being identical across conditions — but the artifact stores
    a single top-level `action_list` shared by all three, so behaviour-fixity is
    guaranteed by the schema rather than re-derivable from the file. If the demo
    ever grows per-condition action lists, assert their equality here."""
    a = _load(path)
    assert a["actions"] > 0
    assert len({c["n"] for c in a["conditions"]}) == 1
    assert all(c["n"] == a["runs_per_condition"] for c in a["conditions"])


def test_version_invariance():
    """The note says the result is invariant across jericho 3.2.0–3.3.1. With two
    artifacts present, that is checkable rather than asserted: they must agree in
    every field, per-run world-state hashes included, except the version itself."""
    if len(ARTIFACTS) < 2:
        pytest.skip("version-invariance needs artifacts from two engine versions")
    first, *rest = [_load(p) for p in ARTIFACTS]
    for other in rest:
        assert first["jericho_version"] != other["jericho_version"]
        differing = {k for k in set(first) | set(other) if first.get(k) != other.get(k)}
        assert differing == {"jericho_version"}, (
            f"artifacts differ beyond the engine version in {sorted(differing)} — "
            "either the engine changed the RNG path or the demo is not deterministic"
        )


# --------------------------------------------------------------------------
# Multi-game N=100 suite artifacts (`seed_confound_suite_jericho-*.json`)
# --------------------------------------------------------------------------

SUITE_ARTIFACTS = sorted(DATA.glob("seed_confound_suite_jericho-*.json"))


def test_suite_artifacts_exist():
    assert len(SUITE_ARTIFACTS) >= 2, (
        "expected seed_confound_suite_jericho-*.json for both 3.2.0 and 3.3.1"
    )


@pytest.mark.parametrize("path", SUITE_ARTIFACTS, ids=lambda p: p.stem)
def test_suite_every_game_collapses_on_default_and_seed0_and_varies_when_randomized(path):
    """Every game in the 6-game N=100 suite must exhibit the full seed-axis confound."""
    a = _load(path)
    assert a["runs_per_condition"] == 100
    assert len(a["games"]) == 6
    for g in a["games"]:
        for field in ("game", "rom", "rom_sha256", "walkthrough_seed", "actions",
                      "action_list", "runs_per_condition", "conditions"):
            assert field in g, f"{path.name}/{g.get('rom')}: missing {field!r}"
        assert g["actions"] == len(g["action_list"])
        assert g["runs_per_condition"] == 100

        d = _condition(g, "default")
        z = _condition(g, "seed=0")
        r = _condition(g, "randomized")
        for cond in (d, z, r):
            _assert_summary_matches_runs(cond)

        wt_seed = g["walkthrough_seed"]
        # Default and seed=0 collapse to 1 world state (SD=0) on the walkthrough seed
        assert d["n"] == 100 and z["n"] == 100 and r["n"] == 100
        assert d["distinct_world_states"] == 1 and d["score_sd"] == 0.0
        assert z["distinct_world_states"] == 1 and z["score_sd"] == 0.0
        assert d["resolved_seeds"] == [wt_seed]
        assert z["resolved_seeds"] == [wt_seed]

        # Randomized positive seeds recover multi-state and score variation
        assert r["distinct_world_states"] > 1
        assert r["score_sd"] > 0.0
        assert all(s >= 1 for s in r["resolved_seeds"])


def test_suite_version_invariance():
    """All 6 games x 300 runs must be byte-for-byte identical between 3.2.0 and 3.3.1."""
    if len(SUITE_ARTIFACTS) < 2:
        pytest.skip("version-invariance needs suite artifacts from two engine versions")
    first, *rest = [_load(p) for p in SUITE_ARTIFACTS]
    for other in rest:
        assert first["jericho_version"] != other["jericho_version"]
        differing = {k for k in set(first) | set(other) if first.get(k) != other.get(k)}
        assert differing == {"jericho_version"}, (
            f"suite artifacts differ beyond jericho_version in {sorted(differing)}"
        )
