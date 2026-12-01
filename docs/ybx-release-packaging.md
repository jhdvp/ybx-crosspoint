# YBX release packaging

`scripts/package_release.py` turns validated build outputs into the published
assets for one board: the OTA application image, the USB factory image, their
SHA-256 list, `release-info` and a draft `RELEASE_NOTES`. It does not build, tag,
push or publish; the owner does that by hand.

```sh
python3 scripts/package_release.py --tag 2.0.1 --board x4pro --skip-build --allow-pending \
  --esptool ~/.platformio/penv/bin/esptool --out dist/2.0.1/x4pro
```

`--out` is the folder for one board: the assets, `SHA256SUMS-<board>.txt`,
`release-info-<board>.txt` and `RELEASE_NOTES-<board>.md` are written into it as siblings,
which is what `shasum -c` below expects.

`--esptool` names the copy that actually runs: the script's first choice is
`~/.platformio/packages/tool-esptoolpy/esptool.py` under the interpreter that runs
packaging, and that import needs PlatformIO's own virtualenv. Point it at
`~/.platformio/penv/bin/esptool` when packaging with a system Python.

## What source state packaging accepts

Every file that ships must trace back to a commit, so the repository tree has to be
committed. The one place packaging has to reason about a submodule is `freeink-sdk`, whose
SecureNet series is what makes TLS verify.

At the pin this branch ships the series lives *inside* the submodule: the gitlink is
`b0ff5314`, which is `COMMITTED_PATCHED_SDK` in `scripts/patch_securenet.py`, so the
`pre:` hook recognizes the tree, applies nothing, and a firmware build leaves
`git status` clean for `freeink-sdk`. A dirty submodule is therefore not the evidence that
the transport is present — the evidence is that same reviewed revision plus the per-file
digests in `COMMITTED_PATCHED_FILES` (`docs/ybx-sync-log.md` records why the series moved
into the fork). An older note here claimed a build always leaves `freeink-sdk` modified;
that was true while the pin was pristine and the hook patched it at build time, and stopped
being true with the committed pin.

The acceptance list below still governs every other state of the submodule, and it is
checked against the reviewed digests the same hook holds (`STAGES` in
`scripts/patch_securenet.py`):

- the SDK checkout must be the revision HEAD records for it: `git submodule status` must
  carry no `-`, `+` or `U` marker, and its pin must equal the gitlink in
  `git ls-tree HEAD freeink-sdk`, because a bump that is only staged leaves no marker;
- the SDK tree must match a stage boundary of the series exactly: pristine, or patched
  through the last stage. A half-applied or unrecognized tree fails;
- no file outside the series may be modified in the SDK, checked against every path
  `git status --porcelain -uall -z` reports. A record that is not `<XY><space><path>` is
  refused instead of sliced, and the source path that follows a rename or copy is read as
  the same content moving — what the target holds is settled by the digests above, not by
  the path list;
- anything else uncommitted in the superproject fails.

The result is recorded in `release-info` and in the notes as
`SDK pin b0ff5314 + reviewed YBX patch series 0001/0002 applied` — the hash is read from
`git ls-tree HEAD`, and `applied_stages()` reports the committed pin as the full series.
Never write "SDK unmodified" for a patched tree, and never describe the pin alone as the
source of the transport behavior: `WOLFSSL_VERIFY_PEER`, the host-name check, the
fail-closed CA-bundle rule, `ConnectFailure` and `DeadlineDns` come from the patch series
([SDK patches](ybx-sdk-patches.md)), not from the pinned SDK.

## Application and factory images

The two assets are separate files with separate names, and the script proves the pair
belongs together: the application image is checked by chip id, by the length its own
header declares, and by the embedded `CROSSPOINT-BOARD-V1:<tag>` compatibility tag;
the factory blob must carry exactly those application bytes at the offset its
partition table gives `ota_0`, and must start a partition table at the offset the merge
writes it to. The app offset and the `otadata` advice are read from the board CSV named
in `BOARDS`, so each board's notes print its own addresses and never another layout's; a
field that is not a `0x` address is refused, because decimal text read as hex would move
the application and still merge self-consistently. A table with an `app, factory` slot is
a layout this fork installs into rather than owns, and `keeps_vendor_layout()` reads that
row from the CSV: `partitions_picco.csv` has it, `partitions.csv` does not. On such a board
the notes send the owner to the application slot at its own offset
(`scripts/app_only_upload.py` exists to write that slot alone) and say that the merge
blanks the vendor NVS, otadata and stock recovery partition, because `merge_bin` writes
0xFF wherever it was given nothing. Picco is the board this rule exists for.

The swap guard lives in the factory check itself: the blob must not be exactly as long as
the image header at its start declares, since that header counts only the leading
bootloader image and the merge holds the partition table and application behind it. The
rule is exercised with the board's own chip id, so a chip-id mismatch can never stop the
check early and let the guard silently do nothing — that is how it failed on every
ESP32-S3 board. The device refuses a factory blob over OTA as well
(`src/network/OtaReleasePolicy.cpp`).

## What the generated documents may claim

`RELEASE_NOTES-<board>.md` and `release-info-<board>.txt` are drafts the owner publishes,
so each statement in them is derived from a check the run performed, and the two
languages say the same thing (English first, then Russian, in the same bullet list):

- the SDK line names the patch series and the pin, and `SDK unmodified` is `no` for a
  patched tree;
- the TLS bullet states certificate verification as enabled only when the applied
  series contains the `tls-verify` stage, and states the opposite when the SDK is
  pristine. Either way it says the claim rests on host tests and source digests, not on a
  device handshake;
- every board whose acceptance is not recorded carries the "not hardware-tested" banner
  and the matching limitation bullets;
- `images rebuilt here` says `no (packaged from the existing build directory)` unless this
  run compiled the firmware.

`--skip-build` therefore cannot prove that the artifacts in `.pio/build` came from the
commit being packaged: a stable image embeds no commit id. It is the reuse path for
repackaging documents around binaries somebody already verified, and the run has to say
so; [Verifying a packaged folder](#verifying-a-packaged-folder) is the digest comparison
that shows the reuse changed nothing in the assets.

## Board status: `ready` versus `pending`

Readiness is a literal in `BOARDS`, not something the script derives: the owner sets it
after accepting [the hardware matrix](ybx-hardware-acceptance.md) for that model, and an
empty matrix means every board is `pending`. Packaging a `pending` board therefore requires
`--allow-pending`, whose only effect is to lift that refusal for a test artifact — the
documents it writes still say the acceptance is pending, so the flag cannot make the output
publishable. `test_no_board_is_ready_while_the_acceptance_matrix_records_no_pass` fails if a
`ready` entry outlives the matrix it refers to.

## The `LICENSE` asset

`scripts/build_release_license.py` collects the source references and the original
notices that CI uploads as `LICENSE`:

```sh
python3 scripts/build_release_license.py --env gh_release --output dist/LICENSE
```

The FreeInk SDK keeps its Lucide icon set as a nested submodule
(`libs/assets/Icons/lucide`), and the firmware build never initializes nested
submodules, so `freeink-sdk/libs/assets/Icons/lucide/LICENSE` does not exist in the
checkout. The collected notices are a legal-obligation artifact for a combined GPLv3
binary, and the shipped icon bitmaps are generated from that SVG set
(`src/components/icons/README.md`), so the gap has to be visible rather than silent.

**Decision:** by default the generator records a section in place of the missing text,
naming the upstream URL and the exact commit the SDK pin records, and the release
continues. `--strict` fails instead, for a run that must be complete. The workflows
(`.github/workflows/release.yml`, `release_candidate.yml`) call it without `--strict`, so
their `LICENSE` asset is the collection with that section in it; the owner runs the
script with `--strict` as the pre-publication check that the gap has been closed. Nothing
is downloaded during packaging: an offline release build must not depend on a network
fetch, and inventing license text from memory would put an unverified notice in a legal
artifact. Fetching the file from the named commit and committing it (or fetching
`lucide` in the SDK) is the owner's step before the next release; the section is the
reminder. `licenses/README.md` and `src/components/icons/README.md` point at the same path.

## Verifying a packaged folder

`SHA256SUMS-<board>.txt` names the assets as siblings, so check it from inside the board
folder:

```sh
cd dist/2.0.1/x4pro && shasum -a 256 -c SHA256SUMS-x4pro.txt
grep -rn "certificate verification is disabled" .
grep -n "FreeInk SDK state\|SDK unmodified" release-info-x4pro.txt
```

The second command must print nothing: the notes state certificate verification as a
property of the applied patch series, never as a disabled inherited transport. The third
is read, not grepped for absence: `SDK unmodified     : no` belongs to `SDK state ... patch
series 0001/0002 applied`, and `: yes` is correct only when the state line names no series,
because the packaged tree really was the pinned sources.

Re-packaging validated binaries must reproduce byte-identical images: `merge_bin` is
deterministic over the same bootloader, partition table and application, with the same
offsets and flash arguments, so comparing the new SHA-256 list against the previous folder
is the check that reuse did not change an asset. A different `esptool` version or a
different app offset is a different input, and the digests then disagree for a reason that
has nothing to do with the firmware.

What packaging cannot check is stated where it is decided, not here: the review of the
patch series itself belongs to [SDK patches](ybx-sdk-patches.md), and hardware acceptance
belongs to the owner.
