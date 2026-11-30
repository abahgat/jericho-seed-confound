# Artifact schema

Five demonstration artifacts per engine version (single-game Zork I seed-axis and
path-axis demos, six-game seed-axis and path-axis suites, and the `seed=-1`
same-second collision demo), written with `--out` and validated by the tests in
the parent directory. Every demonstration number the paper tables comes from
these files; nothing is transcribed by hand. The note's hand-verified audit of
the named systems is a code read and has no artifact here.

Their agreement across engine versions **is** the note's version-invariance
evidence: `…_jericho-3.2.0.json` and `…_jericho-3.3.1.json` must be identical in
every field except `jericho_version` (and wall-clock timestamps for the collision
demo), asserted by the `test_*version_invariance` tests.

## Shared provenance fields

| Field | Meaning |
|---|---|
| `jericho_version` | Engine version the run was made with (`3.2.0` or `3.3.1`) |
| `rom` | Game file basename (e.g., `zork1.z5`, `advent.z5`, `zork3.z5`, `ztuu.z5`, `spellbrkr.z3`, `wishbringer.z3`) |
| `rom_sha256` | Digest of the game file; must equal `rom.EXPECTED_SHA256_BY_ROM[rom]` |

## `seed_confound_{demo,suite}_jericho-*.json` — the seed axis

| Field | Meaning |
|---|---|
| `meta_seed` | Seed for the demo's *own* draw of the randomized condition's per-run seeds (`20260724`), so the demonstration itself replays identically |
| `actions` / `action_list` | Length of, and the full, fixed walkthrough prefix replayed every run |
| `runs_per_condition` | N per condition (`100` as published) |
| `conditions[]` | Three entries: `default (unseeded)`, `explicit seed=0`, `randomized positive` |
| `games[]` *(suite only)* | List of per-game records (each carrying `game`, `rom`, `rom_sha256`, `walkthrough_seed`, `meta_seed`, `actions`, `action_list`, `runs_per_condition`, `conditions[]`) across six Jericho games |

Each condition carries `n`, `score_mean`, `score_sd`, `score_min`, `score_max`,
`distinct_scores`, `distinct_world_states`, `deaths`, `victories`,
`resolved_seeds` (the seeds the engine actually bound, deduped and sorted) and
`runs[]`.

Each run carries `resolved_seed`, `score`, `state_hash` (Jericho's world-state
hash, sensitive to *any* engine-RNG divergence, not only combat), `died`, and
`victory`.

The headline reading: under `default` and `seed=0`, all 100 runs collapse to
`distinct_world_states == 1` (SD 0.00) on every game — and on Zork I (`12`) and
Adventure (`5`), `seed=0` silently rebinds the nonzero walkthrough seed via
falsy coalescing.

## `seed_path_{demo,suite}_jericho-*.json` — the path axis

| Field | Meaning |
|---|---|
| `base_action_list` | Walkthrough prefix through the target event (`actions` records its length in suite entries; single-game demo also records `kill_action`) |
| `pad_action` | The padding action, identical in both padded conditions (`look`) |
| `quiet_insert_index` | Where the RNG-quiet padding goes (zero engine draws) |
| `rng_insert_index` | Where the RNG-consuming padding goes (shifts the frozen tape) |
| `conditions[]` | Four entries: `baseline`, `quiet padding x1`, `quiet padding x3`, `rng padding x1` |
| `games[]` *(suite only)* | Per-game records (each also carrying `walkthrough_seed`) across all six Jericho games |

Each condition carries `resolved_seed`, `score`, `state_hash`, `fight_obs`,
`died`, `n_actions` and `matches_baseline`. On all six games, the two
quiet-padding conditions match baseline byte-for-byte despite a longer path,
while `rng padding x1` flips `state_hash`, `score`, and observation (killing the
agent in four of six games).

## `seed_collision_demo_jericho-*.json` — `seed=-1` same-second collision

| Field | Meaning |
|---|---|
| `conditions[]` | Two entries on Zork I ($k=40$, $N=12$): `seed=-1 (tight loop)` and `randomized positive` |
| `same_second_groups[]` | Runs grouped by `env.reset()` wall-clock second (`wall_time_before == wall_time_after`), recording `count` and `distinct_world_states` |
| `all_same_second_identical` | `true` when every same-second group collapses to a single world state |

The headline reading: resetting 12 `FrotzEnv(rom, seed=-1)` environments in
a tight loop within one wall-clock second collapses all 12 runs to one identical
realization via `time(0) & 0x7fff`, whereas Python-drawn positive seeds produce
11 distinct world states with zero collisions inside the same 1-second window.

## `audit_frotzenv_seeding_<date>.json` — the prevalence screen

Written by `scripts/audit_frotzenv_seeding.py --json`. Unlike the demo artifacts,
this one is **not reproducible**: GitHub code search ranks rather than enumerates,
caps results, and returns a different set on each run. It is built to be
**re-verifiable** instead — every row pins the exact bytes its verdict came from.

| Field | Meaning |
|---|---|
| `generated_utc` | When the scan ran (UTC, second resolution) |
| `query` / `language` | The code-search query and language filter |
| `limit` / `raw_hits` / `limit_reached` | Requested cap, hits returned, and whether the cap was reached — `true` means a truncated sample |
| `gh_version` | The `gh` CLI that performed the search |
| `skip_repos` / `skip_path_pattern` | Exclusions applied before fetching: repositories skipped wholesale (the library itself, and this repository once it is searchable), and a path pattern for docs and tests. Recorded per run, so a change to either is visible in the artifact rather than only in the script |
| `files_considered` | Distinct (repo, path) pairs fetched, after dedupe, filtering and the non-public drop |
| `nonpublic_skipped` | How many files and repositories were dropped unfetched for not being public — code search is scoped to the running token, so an authenticated run reaches repos no reader could verify. Counts only: naming them would disclose private paths to no useful end |
| `fetch_failures[]` | Files the search returned but the contents API would not serve |
| `tally` | Both denominators, kept separate (below) |
| `results[]` | One row per classified call site |

Each row carries `repo`, `path`, `line`, `code` (the call-site line, stripped),
`verdict`, `is_fork`, `head_commit` (the repo's default-branch head at fetch
time), `permalink` (pinned to that commit and line) and `content_sha256` (digest
of the file text the verdict was computed from). A reader cannot repeat the
search, but can re-fetch any row's bytes and check the call.

`tally.by_call_site` and `tally.by_repo` are separate on purpose: one project with
fifteen `FrotzEnv(` lines contributes fifteen call sites, so "N% of call sites" is
not "N% of projects". `distinct_file_contents` below `files_considered` reveals
vendored or copied wrappers; `call_sites_in_forks` counts rows from forks.

Verdicts: `FROZEN` (no seed argument, or `seed=None`/`seed=0` — which re-bind the
walkthrough seed through the falsy-coalescing path), `SEEDED` (an explicit seed
keyword), `UNKNOWN` (positional arguments, a multi-line call, or a seed applied
elsewhere in the file — all routed to hand-checking rather than guessed at). The
classifier is unit-tested in `../test_audit_classifier.py`.

This run's counts are **not** restated here. The demo artifacts are
deterministic, so quoting their values is safe; this one is dated and
non-reproducible, and every prose copy is a separate thing to update. Read the
run instead: `tally.by_call_site` for the verdict split, `tally.by_repo` for the
repository denominator, `files_considered` and `nonpublic_skipped` for what was
and was not fetched.

`../test_audit_artifact.py` checks that the tally is arithmetic on `results[]`,
and that every row carries the commit, permalink and digest that make it
re-verifiable. The root README quotes one headline figure, checked against this
file. This is a screen, not a census — every call site that enters the paper is
hand-verified separately.

## License

CC BY 4.0; see [`LICENSE`](LICENSE) in this directory.
