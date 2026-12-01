# Upstream sync log

One entry per upstream integration. `scripts/ybx_upstream_sync.py --record
docs/ybx-sync-log.md` appends the entry; the merge commit message stays the
authoritative record. This file answers two questions for whoever syncs next:
which upstream commit is already inside the fork, and what was still open.

## 2026-10-28 — upstream `31dc683f9`

- Integrated upstream SHA: `31dc683f9` (`fix: broken focus reading with RTL text (#4230)`).
- Merge commit: `a8e0bbba` (2026-10-28), `crosspoint-reader/develop` into the YBX branch.
- Previous recorded base: `a790b1449`.
- Conflicts: not recorded at merge time. The three upstream fixes carried in the
  fork branch (`40a633e7` reader menu selection, `3f8345c5` toolbar padding,
  `31dc683f` focus reading with RTL text) became upstream-owned with this merge and
  left the fork diff, including `lib/Epub/**`, `src/activities/reader/**` and the
  `SECTION_FILE_VERSION` 70→71 bump.
- Verification: host build and suites as recorded in the merge; device acceptance
  still owed by the maintainer (see [validation status](ybx-validation-status.md)).
- Open: none against this SHA. `upstream/develop` is an ancestor of HEAD.

## 2026-10-28 — procedure validation (no upstream integration)

- `scripts/ybx_upstream_sync.py` and [the fork inventory](ybx-fork-inventory.md)
  were added and exercised against `upstream/develop` at `31dc683f9` and against a
  throwaway simulated upstream branch that touched the YBX-owned lines in
  `platformio.ini`, `src/network/OtaUpdater.cpp`, `.github/workflows/release.yml`,
  `lib/I18n/translations/english.yaml`, `src/activities/home/HomeActivity.cpp` and
  `test/CMakeLists.txt`.
- Simulated result: 3 conflicted paths, all classified by area; the invariant check
  correctly failed on the release matrix (`9 device: rows, expected at most 1`).
  The real merge ran on a throwaway sync branch, was left uncommitted and was
  aborted; the throwaway branches were deleted.
- Baseline checks on the fork tree, run through the script's own `--build` step:
  `pio run -e default` SUCCESS (RAM 66,712/327,680 bytes, flash 5,544,689/6,553,600
  bytes), `pio run -t unit-tests` SUCCESS (898/898 tests passed). Logs stayed in the
  ignored `.ybx-sync.local/` directory; they are not committed.
- Environment note: a first build in a fresh worktree downloads the PlatformIO
  package set. With several worktrees building at once this stall can look like a
  hang; `pio pkg install -e default` first, then the procedure's `--build` step.
- No fork commit resulted from this entry.

## 2026-10-28 — observed upstream advance, not integrated

- New upstream commit: `8f4d035c` (`fix: Move Picco switch to hardware setting
  not software switch (#4234)`), 7 paths.
- Integrated upstream SHA stays `31dc683f9`; this advance is deliberately not
  merged here.
- Simulation against `upstream/develop`: 0 conflicts, all YBX invariants OK on the
  resulting tree. One both-side churn path: `src/main.cpp` (area `sleep-events`),
  where the fork changed `deliverSleepPluginEvents()` and upstream changed the
  frontlight setting. Clean auto-merge here is expected, not proof: re-read both
  hunks when integrating.
- Owner next step: `python3 scripts/ybx_upstream_sync.py --merge`, then
  `--no-fetch --merge --build`, then commit and `--record docs/ybx-sync-log.md`.

## 2026-12-01 — CrossPoint 2.1.0rc integrated by cherry-pick, not merge

- Upstream commits integrated: 57 commits from the 2.1.0rc line, newest
  `d22703897` (`perf: Speed up page rendering on readers with PSRAM (#4601)`),
  each taken as a cherry-pick onto `ybx/main-20261112` in
  `sync/crosspoint-2.1.0rc`. Against the base that range was staged on (`e6009513`, the then-tip of
  `ybx/main-20261112`) it grew from the first 83 picks to 102 with the review-fix rounds, and to the
  count in the base-advance bullet below.
  `upstream/develop` has since moved to `f7e5e655d` (`#4659`); those ~15 newer
  commits are deliberately outside this integration.
- There is no merge commit and no upstream ancestry by owner instruction
  ("пока без merge"): none of them is an ancestor of
  `upstream/develop`, and they carry new SHAs. So `git log upstream/develop..HEAD`
  is not a usable range here — compare by patch-id and blob content instead.
- Two upstream-owned areas left the fork diff while travelling: `lib/Epub/**`
  reader fixes and the `SECTION_FILE_VERSION` bumps are now upstream code, so the
  protected-identifier list in `docs/ybx-fork-inventory.md` still holds.
- Known inventory debt: `--check-inventory` reports 522 changed paths that the
  table does not cover. The table was written against the 79-path 2026-10 diff and
  has not been regenerated for this sync. The next integration must rebuild it
  from `git diff --name-only` area by area; until then treat the check as
  informative, not a gate.
- `freeink-sdk` is pinned to `b0ff53141b…` on `jhdvp/freeink-sdk`
  (`ybx/sdk-2.1-font-trim`): the SecureNet patch chain and the font trim are not
  on the `Free-Ink` remote, so the old URL would leave a fresh clone and CI unable
  to resolve the gitlink. Upstreaming those SDK commits removes the need for this
  retarget.
- AirDrop was reapplied on top of the sync candidate in two commits
  (`b5497cf6`, `77b79faf`) after the whole-branch review; the vendor tree stays
  behind `CROSSPOINT_AIRDROP` and the S3-only environments.

- Base advance and rebase (same day, before the merge): `ybx/main-20261112` moved to `2357fa2b`
  while PR #31 was in review, and a conflicting base kept `CI (build)` from scheduling the build
  matrix at all. Per owner instruction the branch was rebased (`git rebase --onto 2357fa2b
  e6009513 sync/crosspoint-2.1.0rc`), not merged, so `git rev-list --merges --count
  2357fa2b..HEAD` stays **0** and the range is **99 commits**. Three of this branch's own picks of
  the reading-time dwell series were dropped as already upstream — each was the pre-review copy of
  a commit that landed through PR #30, and every line it added was verified present in the rebased
  tree before the drop. `.github/workflows/ci.yml` conflicted once and resolved to this branch's
  `./bin/clang-format-check-changed` step, which is strictly wider than the inline `mapfile` check
  PR #30 carries. The rebased tree is byte-identical to the pre-rebase one
  (`d26506a695d7ff86b2f316241745d3394aa17b50`), and `git merge-tree --write-tree 2357fa2b HEAD`
  returns that same tree — so the merge result is exactly the tree the host suite (1717 tests), the
  39 contract scripts and both release-relevant firmware builds were measured on.
- SHA identities in this entry are pre-rewrite where they name AirDrop commits: the committed EC
  private key in `vendor/esp32drop/src/airdrop/core/airdrop_cert.h` was purged from the branch
  history with `git filter-branch` over `b5497cf6^..HEAD` before anything was pushed, so `b5497cf6`
  and `77b79faf` identify the commits as they existed locally, not as they exist on the remote. The
  header is generated per build by `scripts/generate_airdrop_identity.py` and ignored at
  `.gitignore:44`; `git rev-list --count HEAD -- <that path>` is 0 and no reachable object matches
  the key blob.
- CI on the rebased branch (`8826efa5`) was red in five jobs for three unrelated reasons, and two of
  them were this branch's own defects. `Build sticky` failed on a GitHub asset-download status `618`
  while installing the platform, and is green on retry with no change — infrastructure. `unit-tests`
  failed on `lib/EpdFont/TtfEpdFont.cpp:694: 'memcpy' was not declared in this scope`: the call
  arrives from upstream `e2c02f2f`, the file included `<algorithm>` and `<iterator>` but no
  `<cstring>`, and libc++ hides that while libstdc++ reports it — which is exactly why the host gate
  run on this machine could not have caught it. Both AirDrop environments failed earlier, at
  `ad_port_esp32.cpp:44: ../core/ad_identity.h: No such file or directory`: PlatformIO runs a `pre:`
  extra script with `env.SConscript`, so it executes the file and never dispatches a
  `pre(source, target, env)` callback, and `generate_airdrop_identity.py` did all its work inside one
  such uncalled function. The headers existed on this machine only because a direct script run
  created them; a clean checkout never got them. Generation now happens at module level under
  `if 'Import' in globals():`, the same entry point `scripts/gen_i18n.py` and `scripts/git_branch.py`
  use, and it is measured rather than assumed: with both headers removed, a build run regenerates
  `ad_identity.h` byte-identically and `airdrop_cert.h` with a new throwaway key.
- Two more host-toolchain misses surfaced the same way, both after `f7d8e2bd`. `unit-tests` reported
  `ad_serve.h:303:11: error: implicit declaration of function 'strncasecmp'`: `vendor/esp32drop` is
  compiled into the firmware *and* into the host contract programs, and glibc declares `strncasecmp`
  in `<strings.h>` rather than `<string.h>`, which Apple clang folds together. `fbd682d6` includes
  `<strings.h>` at the call site's header, the way `test/airdrop/serve_test.c` already does. The same
  log settles the remaining doubt from the transitive-include audit: the build reached `[576/577]`
  targets, so the 19 other candidates compile under gcc as they are and no speculative include was
  needed.
- `Build x4pro-airdrop-preview` failed inside `test/airdrop/tls_test.py`, and for two reasons that
  only a Linux host has: the runner image defaults its C compiler to ISO C23, where `src/tls13.c:2226`
  calling `gettimeofday` without `<sys/time.h>` is an error rather than a warning, and glibc keeps
  `pow`/`log` in `libm`, which `wolfcrypt/src/dh.c` needs at link time. A gcc:13 container sweep of
  all 129 wolfSSL package sources measures the first one exactly: one file fails under `-std=c2x`,
  zero under `-std=gnu17`, so the check now pins that dialect instead of editing the vendored package
  (the firmware builds wolfSSL with the pinned xtensa toolchain and is unaffected), and the `client_test`
  link passes `-lm`. The check also stops swallowing the compiler's stderr, which is why the first two
  CI rounds had to be root-caused from the command line in the traceback rather than the diagnostics.
  Measured in that same container, this is the first Linux execution of the TLS adapter at all: four
  loopback connections on ECDHE-ECDSA-AES128-GCM-SHA256, session resumption on the second, a 6 MiB
  record stream, and TLS 1.3 server rejection asserted.
