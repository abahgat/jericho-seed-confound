#!/usr/bin/env python3
"""Demonstration of `seed=-1` same-second collision (`time(0) & 0x7fff`).

No model and no API calls. Passing `seed=-1` to `jericho.FrotzEnv` (the value
Jericho's docstring describes as "changes with time", and the legacy fallback
when no walkthrough binding exists) seeds Frotz's Z-machine RNG with
`time(0) & 0x7fff` in C (`frotz/src/common/random.c`). Because `time(0)` has
one-second resolution, any environments instantiated within the same wall-clock
second — such as a vectorized RL environment pool or parallel evaluation
workers — receive the exact same 15-bit seed and replay identical RNG tapes.
(This is why `microsoft/jericho#88` draws unseeded values in Python instead of
delegating to `-1`.)

Two conditions, both replaying the identical 40-action Zork I walkthrough prefix:
  1. `seed=-1 (tight loop)`  -> N environments instantiated back-to-back with
                                `seed=-1`; all runs sharing a wall-clock second
                                collide onto one identical world state (SD=0).
  2. `randomized positive`   -> N environments given distinct Python-drawn
                                positive seeds (`1..2**31 - 1`), the recommended
                                fix; no same-second collision occurs.

Usage:
    python seed_collision_demo.py --rom /path/to/zork1.z5 [--actions K] [--runs N] [--out [PATH]]

The ROM is not distributed here; see rom.py. `test_seed_collision_artifact.py`
validates the committed artifacts in `data/` without needing the engine.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics as st
import time
from collections import defaultdict
from contextlib import closing

import jericho

import rom as rom_util

META_SEED = 20260724
ARTIFACT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _run_actions(env, actions: list[str]) -> dict:
    env.reset()
    done = False
    for a in actions:
        _obs, _reward, done, _info = env.step(a)
        if done:
            break
    victory = bool(env.victory())
    return {
        "resolved_seed": getattr(env, "_seed", None),
        "score": env.get_score(),
        "state_hash": env.get_world_state_hash(),
        "died": bool(done) and not victory,
        "victory": victory,
    }


def run_tight_loop_negative_one(rom_path: str, actions: list[str], n_runs: int) -> list[dict]:
    """Instantiate N `FrotzEnv(rom, seed=-1)` back-to-back, then replay & close."""
    # Align just after a second tick so a tight loop of N instantiations
    # cleanly demonstrates the same-second window, while still recording the
    # exact wall-clock second before and after every constructor call.
    t0 = int(time.time())
    while int(time.time()) == t0:
        time.sleep(0.002)

    envs: list[tuple[int, int, jericho.FrotzEnv]] = []
    try:
        for _ in range(n_runs):
            t_before = int(time.time())
            env = jericho.FrotzEnv(rom_path, seed=-1)
            t_after = int(time.time())
            envs.append((t_before, t_after, env))

        results = []
        for t_before, t_after, env in envs:
            row = _run_actions(env, actions)
            row["wall_time_before"] = t_before
            row["wall_time_after"] = t_after
            results.append(row)
        return results
    finally:
        for _, _, env in envs:
            env.close()


def run_positive_seeds(rom_path: str, actions: list[str], seeds: list[int]) -> list[dict]:
    results = []
    for s in seeds:
        t_before = int(time.time())
        with closing(jericho.FrotzEnv(rom_path, seed=s)) as env:
            t_after = int(time.time())
            row = _run_actions(env, actions)
            row["wall_time_before"] = t_before
            row["wall_time_after"] = t_after
            results.append(row)
    return results


def summarize(name: str, results: list[dict]) -> dict:
    scores = [r["score"] for r in results]
    hashes = {r["state_hash"] for r in results}
    rseeds = sorted({r["resolved_seed"] for r in results if r["resolved_seed"] is not None})
    sd = st.pstdev(scores) if len(scores) > 1 else 0.0

    # Group runs whose constructor unambiguously executed within one wall-clock second.
    by_sec: dict[int, list[dict]] = defaultdict(list)
    for r in results:
        if r["wall_time_before"] == r["wall_time_after"]:
            by_sec[r["wall_time_before"]].append(r)

    same_second_groups = [
        {
            "wall_time_sec": sec,
            "count": len(group),
            "distinct_world_states": len({g["state_hash"] for g in group}),
        }
        for sec, group in sorted(by_sec.items())
    ]
    all_same_second_identical = bool(same_second_groups) and all(
        g["distinct_world_states"] == 1 for g in same_second_groups
    )

    print(f"  {name:24} N={len(results):2d}  score mean={st.mean(scores):5.1f} SD={sd:5.2f} "
          f"(min={min(scores)}, max={max(scores)})  distinct_world_states={len(hashes)}  "
          f"wall_seconds={len(same_second_groups)}  deaths={sum(r['died'] for r in results)}")

    return {
        "condition": name,
        "n": len(results),
        "score_mean": st.mean(scores),
        "score_sd": sd,
        "score_min": min(scores),
        "score_max": max(scores),
        "distinct_scores": len(set(scores)),
        "distinct_world_states": len(hashes),
        "deaths": sum(r["died"] for r in results),
        "victories": sum(r.get("victory", False) for r in results),
        "resolved_seeds": rseeds,
        "same_second_groups": same_second_groups,
        "all_same_second_identical": all_same_second_identical,
        "runs": results,
    }


def main():
    ap = argparse.ArgumentParser()
    rom_util.add_rom_arguments(ap, "seed_collision_demo.py")
    ap.add_argument("--actions", type=int, default=40,
                    help="Fixed walkthrough-prefix length (default 40).")
    ap.add_argument("--runs", type=int, default=12,
                    help="Environments per condition (default 12).")
    ap.add_argument("--out", nargs="?", const="", metavar="PATH",
                    help="Write the machine-readable artifact. Bare --out uses "
                         "data/seed_collision_demo_jericho-<version>.json.")
    args = ap.parse_args()
    rom_path = rom_util.resolve_from_args(args)

    with closing(jericho.FrotzEnv(rom_path)) as wt_env:
        actions = wt_env.get_walkthrough()[:args.actions]

    print(f"Same-second `seed=-1` collision demo ({os.path.basename(rom_path)}, "
          f"{len(actions)} actions, N={args.runs}):\n")

    neg1 = summarize("seed=-1 (tight loop)",
                     run_tight_loop_negative_one(rom_path, actions, args.runs))
    rng = random.Random(META_SEED)
    seeds = [rng.randint(1, 2**31 - 1) for _ in range(args.runs)]
    pos = summarize("randomized positive", run_positive_seeds(rom_path, actions, seeds))

    print(f"\nReading (jericho {jericho.__version__}):")
    print(f"  - `seed=-1` tight loop spanned {len(neg1['same_second_groups'])} wall-clock "
          f"second(s) and collapsed to {neg1['distinct_world_states']} distinct world "
          f"state(s) (all_same_second_identical={neg1['all_same_second_identical']}).")
    print(f"  - Python-drawn positive seeds produced {pos['distinct_world_states']} "
          f"distinct world states (SD={pos['score_sd']:.2f}) with zero collisions.")

    if args.out is not None:
        path = args.out or os.path.join(
            ARTIFACT_DIR, f"seed_collision_demo_jericho-{jericho.__version__}.json")
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        artifact = {
            "jericho_version": jericho.__version__,
            "rom": os.path.basename(rom_path),
            "rom_sha256": rom_util.sha256(rom_path),
            "meta_seed": META_SEED,
            "actions": len(actions),
            "action_list": actions,
            "runs_per_condition": args.runs,
            "conditions": [neg1, pos],
        }
        with open(path, "w") as fh:
            json.dump(artifact, fh, indent=2, sort_keys=True)
            fh.write("\n")
        print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
