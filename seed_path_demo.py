#!/usr/bin/env python3
"""Path-sensitivity demonstration (the mechanism's second axis).

No model and no API calls. Companion to `seed_confound_demo.py`: that script shows the
*seed* axis (same actions, different seeds → different outcomes); this one shows
the *path* axis (same seed — the silent walkthrough default — different paths to
the same fight → the frozen tape does or does not shift, depending only on how
many RNG-consuming operations the detour adds).

The two claims:

  1. Under the default (walkthrough) seed, the fight outcome is invariant to
     padding with actions that consume no engine RNG ("quiet" padding).
  2. A single extra RNG-consuming action before the fight flips the outcome.

The minimal pair that isolates this: the SAME padding action — `look` — placed
above ground (no hostile NPC, no `@random` draw) leaves the troll fight
byte-identical to baseline, world-state hash included; placed inside the Troll
Room (where every turn consumes a combat draw for the troll's attack) it turns
the baseline's one-shot kill into a dodge. The padding *action string* is
identical; only its RNG consumption differs. This is why raw move-count is the
wrong exposure metric and RNG-consuming-operation count is the right one.

Conditions (all on the UNSEEDED default, i.e. the frozen walkthrough tape;
baseline is the walkthrough prefix through "Kill troll with sword"):

  baseline           the prefix as-is                       → one-shot kill
  quiet padding x1   +1 `look` above ground (index 6)       → identical outcome
  quiet padding x3   +3 `look` above ground (index 6)       → identical outcome
  rng padding x1     +1 `look` in the Troll Room (index 27) → outcome flips

Usage:
    python seed_path_demo.py --rom /path/to/zork1.z5 [--out [PATH]]

The ROM is not distributed here; see rom.py.

Deterministic by construction (fixed seed, fixed action lists) — no meta-seed
needed. `test_seed_path_artifact.py` re-derives the claims from the committed
artifact without needing the engine.

The printed summary is computed from the run, not asserted: this demo's premise —
every condition on one frozen tape — fails on a post-fix engine, and
`reading.describe_path_axis` says so rather than repeating a conclusion the
numbers no longer support. Unit-tested in `test_reading.py`.
"""
import argparse
import json
import os
from contextlib import closing

import jericho

import reading
import rom as rom_util

ROM = None  # resolved in main(); see rom.py for the resolution order
ARTIFACT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
KILL_ACTION = "Kill troll with sword"
QUIET_INSERT_INDEX = 6   # above ground, before the house — no RNG-consuming NPC
RNG_INSERT_INDEX = 27    # inside the Troll Room, immediately before the kill
PAD_ACTION = "look"      # the SAME action string in both padded conditions

#: Multi-game path-axis specification:
#: (display_name, rom_basename, prefix_len, quiet_insert_index, rng_insert_index)
SUITE_PATH_SPECS = [
    ("Zork I", "zork1.z5", 28, 6, 27),
    ("Adventure", "advent.z5", 60, 28, 29),
    ("Zork III", "zork3.z5", 100, 45, 59),
    ("ZTUU", "ztuu.z5", 80, 1, 55),
    ("Spellbreaker", "spellbrkr.z3", 160, 103, 124),
    ("Wishbringer", "wishbringer.z3", 150, 4, 79),
]


def walkthrough_prefix_through_troll(rom_path=None):
    target_rom = rom_path or ROM
    with closing(jericho.FrotzEnv(target_rom)) as env:
        wt = env.get_walkthrough()
    kill_idx = next(i for i, a in enumerate(wt) if a.lower() == KILL_ACTION.lower())
    return wt[: kill_idx + 1]


def replay(actions, rom_path=None):
    """Replay under the UNSEEDED default (the silent walkthrough tape).

    Closed on the way out, as in `seed_confound_demo.replay`.
    """
    target_rom = rom_path or ROM
    with closing(jericho.FrotzEnv(target_rom)) as env:
        env.reset()
        obs = ""
        done = False
        for a in actions:
            obs, _reward, done, _info = env.step(a)
            if done:
                break
        victory = bool(env.victory())
        return {
            "resolved_seed": getattr(env, "_seed", None),
            "score": env.get_score(),
            "state_hash": env.get_world_state_hash(),
            "fight_obs": obs.strip(),
            "died": bool(done) and not victory,
            "n_actions": len(actions),
        }


def run_game_path(rom_path: str, base_actions: list[str], quiet_idx: int,
                  rng_idx: int, *, game_name: str | None = None) -> dict:
    """Run all four path-axis conditions on one ROM."""
    conditions = []
    for name, acts in [
        ("baseline", base_actions),
        ("quiet padding x1",
         base_actions[:quiet_idx] + [PAD_ACTION] * 1 + base_actions[quiet_idx:]),
        ("quiet padding x3",
         base_actions[:quiet_idx] + [PAD_ACTION] * 3 + base_actions[quiet_idx:]),
        ("rng padding x1",
         base_actions[:rng_idx] + [PAD_ACTION] * 1 + base_actions[rng_idx:]),
    ]:
        r = replay(acts, rom_path=rom_path)
        r["condition"] = name
        conditions.append(r)

    base = conditions[0]
    label = game_name or os.path.basename(rom_path)
    print(f"Path-axis ({label}, prefix={len(base_actions)}, quiet={quiet_idx}, rng={rng_idx}):")
    for c in conditions:
        same = (c["state_hash"] == base["state_hash"]
                and c["score"] == base["score"]
                and c["fight_obs"] == base["fight_obs"])
        c["matches_baseline"] = same
        print(f"  {c['condition']:18} actions={c['n_actions']:3d} score={c['score']:3d} "
              f"died={str(c['died']):5} matches_baseline={str(same):5}  "
              f"obs: {c['fight_obs'][:55]!r}")

    print(f"\nReading (jericho {jericho.__version__}):")
    for line in reading.describe_path_axis(
            conditions, pad_action=PAD_ACTION,
            quiet_index=quiet_idx, rng_index=rng_idx):
        print(f"  - {line}")
    print()

    result = {
        "rom": os.path.basename(rom_path),
        "rom_sha256": rom_util.sha256(rom_path),
        "walkthrough_seed": base["resolved_seed"],
        "pad_action": PAD_ACTION,
        "actions": len(base_actions),
        "quiet_insert_index": quiet_idx,
        "rng_insert_index": rng_idx,
        "base_action_list": base_actions,
        "conditions": conditions,
    }
    if game_name is not None:
        result["game"] = game_name
    return result


def main():
    global ROM
    ap = argparse.ArgumentParser()
    rom_util.add_rom_arguments(ap, "seed_path_demo.py")
    ap.add_argument("--suite-dir", metavar="DIR",
                    help="Run the multi-game path-axis suite (6 games) from DIR containing "
                         "BYU-PCCL jericho-game-suite ROMs.")
    ap.add_argument("--out", nargs="?", const="", metavar="PATH",
                    help="Write the machine-readable artifact. Bare --out uses the "
                         "canonical data/seed_path_{demo,suite}_jericho-<version>.json.")
    args = ap.parse_args()

    if args.suite_dir:
        games = []
        for game_name, rom_name, k, qi, ri in SUITE_PATH_SPECS:
            rom_path = rom_util.resolve_named(
                rom_name, args.suite_dir, verify=not args.no_verify_rom)
            with closing(jericho.FrotzEnv(rom_path)) as env:
                base_actions = env.get_walkthrough()[:k]
            games.append(run_game_path(
                rom_path, base_actions, qi, ri, game_name=game_name))
        if args.out is not None:
            path = args.out or os.path.join(
                ARTIFACT_DIR, f"seed_path_suite_jericho-{jericho.__version__}.json")
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            artifact = {
                "jericho_version": jericho.__version__,
                "pad_action": PAD_ACTION,
                "games": games,
            }
            with open(path, "w") as fh:
                json.dump(artifact, fh, indent=2, sort_keys=True)
                fh.write("\n")
            print(f"wrote {path}")
        return

    ROM = rom_util.resolve_from_args(args)
    base_actions = walkthrough_prefix_through_troll(ROM)
    game_data = run_game_path(ROM, base_actions, QUIET_INSERT_INDEX, RNG_INSERT_INDEX)

    if args.out is not None:
        path = args.out or os.path.join(
            ARTIFACT_DIR, f"seed_path_demo_jericho-{jericho.__version__}.json")
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        artifact = {
            "jericho_version": jericho.__version__,
            "rom": game_data["rom"],
            "rom_sha256": game_data["rom_sha256"],
            "kill_action": KILL_ACTION,
            "pad_action": PAD_ACTION,
            "quiet_insert_index": QUIET_INSERT_INDEX,
            "rng_insert_index": RNG_INSERT_INDEX,
            "base_action_list": base_actions,
            "conditions": game_data["conditions"],
        }
        with open(path, "w") as fh:
            json.dump(artifact, fh, indent=2, sort_keys=True)
            fh.write("\n")
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
