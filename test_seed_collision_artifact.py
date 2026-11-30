"""Guard the `seed=-1` same-second collision claim against silent drift.

Frotz seeds `seed=-1` from `time(0) & 0x7fff`, so environments instantiated
within the same wall-clock second receive identical 15-bit seeds and replay the
exact same RNG tape. `seed_collision_demo.py` records this empirically in
`data/seed_collision_demo_jericho-*.json`, and these tests re-derive the claim
without needing the engine or any ROM.

Because `seed=-1` depends on wall-clock `time(0)`, runs executed at different
wall-clock seconds will draw different timestamps (and potentially different
single realizations across runs); version-invariance therefore asserts the
structural collision invariant across engine versions, plus exact agreement on
the Python-drawn positive-seed control (excluding wall-clock timestamps).

Stdlib + pytest only; no engine, no ROM needed.
"""
from __future__ import annotations

import json
import pathlib
import statistics as st

import pytest

DATA = pathlib.Path(__file__).parent / "data"
ARTIFACTS = sorted(DATA.glob("seed_collision_demo_jericho-*.json"))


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
    assert len(ARTIFACTS) >= 2, (
        "expected data/seed_collision_demo_jericho-*.json for both 3.2.0 and 3.3.1"
    )


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_artifact_is_self_describing(path):
    a = _load(path)
    for field in ("jericho_version", "rom", "rom_sha256", "meta_seed", "actions",
                  "action_list", "runs_per_condition", "conditions"):
        assert field in a, f"{path.name}: missing provenance field {field!r}"
    assert a["actions"] == len(a["action_list"])
    assert len(a["conditions"]) == 2
    for cond in a["conditions"]:
        assert cond["n"] == a["runs_per_condition"]
        assert len(cond["runs"]) == cond["n"]
        _assert_summary_matches_runs(cond)


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_same_second_negative_one_runs_collide(path):
    """Every run reset within the same wall-clock second with seed=-1
    must collapse to one identical world-state hash."""
    a = _load(path)
    neg1 = _condition(a, "seed=-1")
    assert neg1["resolved_seeds"] == [-1]
    assert neg1["same_second_groups"], "expected at least one same-second group"
    assert neg1["all_same_second_identical"] is True

    # Re-derive the grouping directly from raw per-run timestamps and hashes
    by_sec: dict[int, set[str]] = {}
    for run in neg1["runs"]:
        assert run["resolved_seed"] == -1
        if run["wall_time_before"] == run["wall_time_after"]:
            by_sec.setdefault(run["wall_time_before"], set()).add(run["state_hash"])
    assert by_sec, "no runs completed reset inside one wall-clock second"
    assert all(len(hashes) == 1 for hashes in by_sec.values()), (
        f"{path.name}: runs sharing a wall-clock second did not collide: {by_sec}"
    )
    # Tight-loop reset places all N runs cleanly inside a single wall-clock second
    assert len(neg1["same_second_groups"]) == 1
    assert neg1["same_second_groups"][0]["count"] == neg1["n"]
    assert neg1["distinct_world_states"] == 1


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda p: p.stem)
def test_positive_seed_control_avoids_collisions(path):
    """Python-drawn positive seeds restore multi-state variation with zero
    same-second collapse, even when all N resets execute inside one second."""
    a = _load(path)
    pos = _condition(a, "randomized positive")
    assert pos["distinct_world_states"] > 1
    assert pos["score_sd"] > 0.0
    assert all(s >= 1 for s in pos["resolved_seeds"])
    assert len(pos["resolved_seeds"]) == pos["n"]
    assert len(pos["same_second_groups"]) == 1
    assert pos["same_second_groups"][0]["count"] == pos["n"]


def _strip_timestamps(cond: dict) -> dict:
    out = {k: v for k, v in cond.items()
           if k not in ("same_second_groups", "all_same_second_identical", "runs")}
    out["runs"] = [
        {k: v for k, v in r.items() if k not in ("wall_time_before", "wall_time_after")}
        for r in cond["runs"]
    ]
    return out


def test_structural_version_invariance():
    """Across jericho 3.2.0 and 3.3.1:
    1. Both exhibit the same-second `seed=-1` collision invariant.
    2. The positive-seed control agrees byte-for-byte (excluding wall-clock
       timestamps) across engine versions.
    """
    if len(ARTIFACTS) < 2:
        pytest.skip("version-invariance needs artifacts from two engine versions")
    loaded = [_load(p) for p in ARTIFACTS]
    versions = {a["jericho_version"] for a in loaded}
    assert len(versions) == len(loaded)

    first, *rest = loaded
    first_pos = _strip_timestamps(_condition(first, "randomized positive"))
    for other in rest:
        assert first["rom"] == other["rom"]
        assert first["rom_sha256"] == other["rom_sha256"]
        assert first["action_list"] == other["action_list"]
        assert first["runs_per_condition"] == other["runs_per_condition"]

        neg1 = _condition(other, "seed=-1")
        assert neg1["all_same_second_identical"] is True
        assert neg1["distinct_world_states"] <= len(neg1["same_second_groups"])

        other_pos = _strip_timestamps(_condition(other, "randomized positive"))
        assert first_pos == other_pos, (
            "positive-seed control differs across engine versions beyond wall-clock timestamps"
        )
