# AirDrop Preview on YBX

AirDrop is an experimental, iPhone-only Preview for receiving files from a nearby
sender. It is disabled in normal firmware builds. Two PlatformIO environments
are available:

- `x4pro-airdrop-measure` is an owner-only, non-publishable evidence-collection
  build. It uses an explicit `<crosspoint.version>-x4pro-airdrop-measure`
  firmware version and bypasses only the provisional memory guards so an owner
  can collect the measurements Task 10 needs.
- `x4pro-airdrop-preview` is the intended Preview build. It is currently
  fail-closed until Task 10 records measured X4 Pro limits, including internal
  and PSRAM largest-block margins. It cannot start or accept an AirDrop upload
  in its current state.

**The measurement image must not be published.** Do not distribute it as a
Preview or release image.

```bash
"$HOME/.platformio/penv/bin/pio" run -e x4pro-airdrop-measure
"$HOME/.platformio/penv/bin/pio" run -e x4pro-airdrop-preview
```

The compile-time guard accepts X4 Pro and X4C profiles with USB mass storage and
PSRAM, but a dedicated X4C Preview environment is not part of this task. The
`default` build does not include the AirDrop activity, menu row, icon, or vendor
receiver.

## Current owner measurement workflow

1. Build `x4pro-airdrop-measure` and confirm that the firmware identifies itself
   with the `-x4pro-airdrop-measure` version suffix. The AirDrop menu description
   also identifies it as an owner-only measurement build.
2. Use it only on an owner-controlled test device. Open
   **File Transfer → AirDrop**, keep the iPhone near the reader, and choose
   **CrossPoint X4 Pro** in the iPhone share sheet.
3. Review the file count and total byte count on the reader, then choose
   **Accept** or **Decline**. After a successful transfer, choose
   **Show received files**.
4. Collect serial output and `/AirDrop/last-transfer.log`. Record internal free
   bytes, internal largest block, PSRAM free bytes, PSRAM largest block, and
   listener/radio stack high-water marks for Task 10.
5. Keep the resulting image and evidence within the owner-run measurement
   workflow. Do not publish the image.

Measurement mode bypasses only the provisional start and upload memory guards.
Consent, peer approval, manifest matching, the 30 MiB receive limit, and storage
behavior remain enforced.

## Preview workflow (not yet enabled)

After Task 10 replaces the provisional limits with measured X4 Pro values:

1. Build `x4pro-airdrop-preview` and confirm its `-x4pro-airdrop-preview`
   firmware version.
2. Follow the same **File Transfer → AirDrop** transfer flow described above.
3. Run the Preview hardware verification matrix below before treating the image
   as a Preview candidate.

Until Task 10 lands, selecting AirDrop in the Preview build fails closed with a
memory error by design. A successful Preview build does not mean the Preview
workflow is enabled, and the measurement image is not a substitute for it.

## Transfer behavior

The waiting screen is available for ten minutes. An accepted upload must start
within 90 seconds, and only the approved peer can use that approval once. The
receiver does not create a Wi-Fi access point or use a Mac relay. It owns the
AWDL/Wi-Fi radio until AirDrop stops, and the control center is unavailable
while the AirDrop activity is active.

## Transfer limits and diagnostics

- The decoded archive is limited to 30 MiB (31,457,280 bytes), including file
  contents and archive overhead.
- Every received file must match the accepted manifest in order, name, and
  size. Extra files and incomplete archives fail the transfer.
- EPUB, TXT, MD, XTC, and XTCH files are validated and saved under `/Books`.
  BMP, PNG, JPEG, and JPG files are validated and saved under `/AirDrop`.
- Existing files are never replaced. A collision adds `-N` before the extension
  in the same folder. If that suffix would make the basename exceed 255 bytes,
  the file is rejected without truncating the name.
- Each file is staged as a top-level `.incoming-airdrop-N.part` file in its
  destination folder. A failed write, close, validation, or rename removes the
  staging file. The next AirDrop session removes stale numeric staging files
  from `/Books` and `/AirDrop`; directories, nested files, malformed names, and
  unrelated `.part` files are preserved.
- Files commit one at a time. The result popup reports saved, rejected, and
  failed counts. A later failure does not roll back books or images already
  saved. Rejections cover manifest, name, and collision-selection refusals;
  failures cover storage and format-validation errors.
- A successful book rename marks the library index dirty for the normal lazy
  rebuild path. Images do not change the library index.
- **Show received files** opens the folder containing the most recently saved
  file. The existing file browser opens supported books and sends images to
  `BmpViewerActivity`. In that viewer, BMP/JPEG images can be set as standard
  sleep covers; PNG images can be set as overlay sleep images when overlay mode
  is enabled. AirDrop does not convert images or add a separate sleep-image scan.
- `/AirDrop/last-transfer.log` is an optional diagnostic log capped at 32 KiB.
  It contains transfer, memory, stack, and radio counters, not file contents or
  peer addresses.
- Host tests and successful builds do not establish iPhone interoperability,
  radio reliability, transfer speed, heap recovery, or panel behaviour on
  hardware. Those checks remain required before release.

## Identity and privacy

- The TLS certificate and key are generated at build time by
  `scripts/generate_airdrop_identity.py` into ignored files. They are a throwaway,
  self-signed P-256 pair for one build, not a device identity: nothing pins them,
  and the iPhone is not asked to trust them (`WOLFSSL_VERIFY_NONE` for Everyone
  mode). Rebuilding produces a different pair.
- No key material is committed. `vendor/esp32drop/src/airdrop/core/airdrop_cert.h`
  is generated output and is git-ignored.
- The listener accepts exactly one cipher: `ECDHE-ECDSA-AES128-GCM-SHA256`. TLS 1.3
  server support stays compiled out by `scripts/patch_wolfssl.py`.
- The AWDL interface uses a locally administered address drawn from
  `esp_random()` at each session start, so the receiver does not broadcast a
  fixed per-device identifier. The advertised name comes from the board profile
  and changes only with a rebuild.
- Discovery replies are rate limited to one per 50 ms in total (the budget is
  global, not per client), so a query flood cannot occupy the UI core beyond that
  budget.

## Accepted radio-path residuals

These three are known and deliberate; none of them is observable in a host test, so
each needs a hardware result before `CROSSPOINT_AIRDROP` is enabled for a release.

- `handle_sync()` keeps `g_mux` held across the gauge update and the
  double-precision PLL step. The work inside the window is bounded — one row scan
  plus a fixed set of emulated-double operations, i.e. microseconds — and losing it
  costs a dropped AWDL sync frame that the gauge re-locks from, so the lock is not
  split here. Splitting it would give the gauge and the PLL separate owners, which
  is a change to be made against measured frame-path timings, not against a
  reading of the code.
- `ad_respond()` fills a fixed file-scope frame buffer and `build_mdns_ip6()` takes
  no capacity argument. Safe while the record layout is the fixed 12-record
  announcement and the only caller is the single `awdl_proc` task; any second caller
  or a longer identity string must pass `sizeof` down first.
- If `ad_end()` or `awdl_end()` reports failure, `stop()` restarts the device,
  because `wifi_probe_init` reprograms the global radio (MAC, hidden AP, power
  saving, promiscuous RX, the singleton TX callback) and no in-place unwind can be
  trusted to restore it. The phase machine itself is idempotent; the restart is the
  last resort, and it is radio-state dependent, so it wants a field report.

- Consent is per transfer and single-use, bound to the requesting peer. An
  accepted upload that does not start within 90 seconds releases the approval,
  and a transfer abandoned for 30 seconds returns the screen to its waiting
  state instead of holding the radio and the approval open.
- Received files are staged, validated and committed one at a time; the
  diagnostic log holds counters only, never file contents or peer addresses.

## Accepted i18n residual

The 21 `STR_AIRDROP_*` keys are compiled into every build, including the ones with
`CROSSPOINT_AIRDROP` off. `scripts/gen_i18n.py` decides what is used with a plain text
scan of `src/` and `lib/`, which cannot see the preprocessor, so a reference inside an
`#if CROSSPOINT_AIRDROP` block counts as a use (see [I18N](i18n.md#adding-new-strings)).

Measured cost at the 35 built-in languages: 1,021 bytes of English string data plus
1,470 offset entries (21 keys x 35 languages x 2 bytes) = 2,491 bytes of flash, no RAM.
The other 34 languages cost offsets only — each value equals the English one, and the
generator flags those slots with bit 15 instead of duplicating bytes.

Accepted rather than gated: making the scan preprocessor-aware would also drop strings
that a feature-gated build legitimately needs at run time (a language picker or an error
row rendered from a table of ids), and removing the keys from YAML would take user-facing
text out of the translation pipeline. If the Preview line is ever abandoned, deleting the
keys and their `tr()` call sites is what reclaims the 2,491 bytes.

## Verification

Run the host checks and compile both AirDrop profiles plus the default build:

```bash
python3 scripts/gen_i18n.py lib/I18n/translations lib/I18n/
cmake -S test -B build/test && cmake --build build/test -j4
ctest --test-dir build/test -R 'airdrop' --output-on-failure
python3 test/airdrop/tls_test.py --wolfssl-source .pio/libdeps/x4pro-airdrop-preview/Arduino-wolfSSL/src
"$HOME/.platformio/penv/bin/pio" run -e x4pro-airdrop-measure
"$HOME/.platformio/penv/bin/pio" run -e x4pro-airdrop-preview
"$HOME/.platformio/penv/bin/pio" run -e default
```

For the current measurement workflow, an owner must run the hardware checks and
record the resulting evidence for Task 10. After Task 10 enables Preview, repeat
those checks with `x4pro-airdrop-preview`: discovery, Accept, Decline, Back/Stop,
received-file opening, duplicate names, missing or full SD cards, advertised
oversize, a near-limit transfer, repeated start/stop, heap recovery, and task
stack watermarks. Exercise popup input in all four orientations and with
remapped buttons. Neither workflow authorizes publishing the measurement image.
