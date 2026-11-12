#!/usr/bin/env python3
"""Package validated YBX firmware release assets from a committed source state.

Produces, per board, the OTA application image and the USB factory image with
their checksums, the build provenance (commit, SDK pin, SDK patch state,
toolchain) and a release notes template. The repository tree must be committed;
the only accepted local deviation is the `freeink-sdk` submodule carrying the
reviewed SecureNet patch series, which the build's `pre:` hook applies and which
is verified here against the same digests the hook holds.
It never creates a GitHub release, never pushes and never tags:
publishing stays with the owner (see docs/ybx-release-packaging.md).
"""
from __future__ import annotations

import argparse
import configparser
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# Imported for the reviewed file digests, so packaging and the build's `pre:` hook
# cannot disagree about the SDK state. Importing has no side effect: the hook only
# runs when SCons or the command line invokes it.
import patch_securenet  # noqa: E402

BOARD_TAG_MAGIC = b'CROSSPOINT-BOARD-V1:'
SDK_SUBMODULE = 'freeink-sdk'

# Where `merge_factory()` puts the partition table, and the magic of its first entry.
PARTITION_TABLE_OFFSET = 0x8000
PARTITION_TABLE_MAGIC = b'\xaa\x50'

# esp_image_header_t / esp_image_segment_header_t sizes and the appended hash.
IMAGE_HEADER_SIZE = 24
SEGMENT_HEADER_SIZE = 8
SHA_TRAILER_SIZE = 32
CHIP_IDS = {
    'esp32': 0,
    'esp32c2': 16,
    'esp32c3': 5,
    'esp32c6': 13,
    'esp32h2': 18,
    'esp32p4': 17,
    'esp32s3': 9,
}


@dataclass(frozen=True)
class Board:
    """One release target: the PlatformIO env, its hardware identity and how the
    published assets are named. `status` is 'ready' only once the owner has
    accepted the device matrix for that board."""

    env: str
    esptool_chip: str
    board_tag: str
    asset_suffix: str
    partitions: str
    flash_mode: str
    flash_size: str
    status: str

    @property
    def name(self) -> str:
        return self.asset_suffix


BOARDS = (
    Board('gh_release', 'esp32c3', 'x4', 'x3-x4', 'partitions.csv', 'dio', '16MB', 'pending'),
    Board('x4pro-gh_release', 'esp32s3', 'x4pro', 'x4pro', 'partitions.csv', 'dio', '16MB', 'pending'),
    Board('x4c-gh_release', 'esp32s3', 'x4c', 'x4c', 'partitions.csv', 'dio', '16MB', 'pending'),
    Board('sticky-gh_release', 'esp32s3', 'sticky', 'sticky', 'partitions.csv', 'dio', '16MB', 'pending'),
    Board('papermono-gh_release', 'esp32s3', 'papermono', 'papermono', 'partitions.csv', 'dio', '16MB', 'pending'),
    Board('eego_a4-gh_release', 'esp32s3', 'eego_a4', 'eego_a4', 'partitions.csv', 'dio', '16MB', 'pending'),
    Board('metalio_eink4-gh_release', 'esp32s3', 'metalio_eink4', 'metalio_eink4', 'partitions.csv', 'dio',
          '16MB', 'pending'),
    Board('picco-gh_release', 'esp32s3', 'picco', 'picco', 'partitions_picco.csv', 'dio', '16MB', 'pending'),
)


class PackagingError(RuntimeError):
    """A release asset is not publishable; the message states why."""


# --- naming rules (must agree with src/network/OtaReleasePolicy.cpp) ---------

def suffix_for_board(board_tag: str) -> str:
    """The published asset suffix for a compiled compatibility tag. The combined
    X3/X4 ESP32-C3 image is tagged 'x4' and publishes as 'x3-x4'."""
    if not board_tag:
        raise PackagingError('empty board tag')
    return 'x3-x4' if board_tag == 'x4' else board_tag


def app_asset_name(version: str, board_tag: str) -> str:
    """The only asset name the OTA path ever asks for."""
    if not version or not re.fullmatch(r'[0-9A-Za-z._+-]+', version):
        raise PackagingError(f'unusable version string: {version!r}')
    return f'ybx-{version}-{suffix_for_board(board_tag)}.bin'


def factory_asset_name(version: str, board_tag: str) -> str:
    """The USB factory image. Distinct from the application name by construction,
    so a factory blob can never be offered as an OTA application image."""
    return f'ybx-{version}-{suffix_for_board(board_tag)}-factory.bin'


def resolve_release_tag(tag: str, configured_version: str) -> tuple[str, str]:
    """Validate a release tag against platformio.ini's version and return
    (version, channel). Mirrors .github/workflows/release.yml: a published tag is
    the configured numeric version, optionally prefixed with 'v', plus a literal
    'rc' for preview builds. Nothing else is a YBX release."""
    if not tag:
        raise PackagingError('a release tag is required')
    version = tag[1:] if tag[:1] in ('v', 'V') else tag
    if version == f'{configured_version}rc':
        return version, 'preview'
    if version == configured_version:
        return version, 'stable'
    raise PackagingError(
        f'tag {tag!r} does not match platformio.ini version {configured_version!r}: expected '
        f'{configured_version} (stable) or {configured_version}rc (preview), with an optional leading v')


def configured_version(ini_path: Path) -> str:
    parser = configparser.ConfigParser()
    parser.read(ini_path, encoding='utf-8')
    if not parser.has_option('crosspoint', 'version'):
        raise PackagingError(f'{ini_path} has no [crosspoint] version')
    return parser.get('crosspoint', 'version').strip()


# --- ESP image inspection ---------------------------------------------------

def esp_image_info(data: bytes) -> dict:
    """Parse esp_image_header_t and the segment table enough to compute the exact
    length the image declares. Raises PackagingError on a non-image."""
    if len(data) < IMAGE_HEADER_SIZE:
        raise PackagingError(f'image shorter than an ESP header ({len(data)} bytes)')
    if data[0] != 0xE9:
        raise PackagingError(f'not an ESP image: first byte 0x{data[0]:02X}')
    segment_count = data[1]
    chip_id = int.from_bytes(data[12:14], 'little')
    hash_appended = data[23] != 0
    position = IMAGE_HEADER_SIZE
    for index in range(segment_count):
        if position + SEGMENT_HEADER_SIZE > len(data):
            raise PackagingError(f'segment {index} header overruns the file')
        length = int.from_bytes(data[position + 4:position + 8], 'little')
        position += SEGMENT_HEADER_SIZE + length
    # The image ends at 16-byte aligned padding holding the XOR checksum, plus the
    # SHA-256 trailer for hash_appended builds.
    pad_end = (position + 16) & ~15
    declared = pad_end + (SHA_TRAILER_SIZE if hash_appended else 0)
    return {
        'segments': segment_count,
        'chip_id': chip_id,
        'hash_appended': hash_appended,
        'declared_length': declared,
    }


def embedded_board_tags(data: bytes) -> list[str]:
    """Board compatibility tags found in the image, in order."""
    tags = []
    start = 0
    while True:
        index = data.find(BOARD_TAG_MAGIC, start)
        if index < 0:
            return tags
        end = data.find(b';', index + len(BOARD_TAG_MAGIC))
        if end < 0:
            return tags
        tags.append(data[index + len(BOARD_TAG_MAGIC):end].decode('ascii', 'replace'))
        start = end + 1


def partition_address(csv_path: Path, value: str, field: str) -> int:
    """One address from the board's partition CSV.

    Only the `0x` form every table in this repository uses is accepted: reading a bare
    decimal as hex would move the application to another offset and still produce a
    self-consistent factory blob, so the notes and the merge would agree on a wrong image."""
    if not value.lower().startswith('0x'):
        raise PackagingError(f'{csv_path.name} records {field} as {value!r}, not a 0x hex address')
    return int(value, 16)


def app_partition_offset(csv_path: Path) -> int:
    """Flash offset of the ota_0 app partition, read from the board's CSV."""
    for line in csv_path.read_text(encoding='utf-8').splitlines():
        fields = [field.strip() for field in line.split(',') if field.strip()]
        if len(fields) >= 5 and fields[1] == 'app' and fields[2] == 'ota_0':
            return partition_address(csv_path, fields[3], 'app ota_0 offset')
    raise PackagingError(f'{csv_path.name} has no app ota_0 partition')


def otadata_region(csv_path: Path) -> tuple[int, int]:
    """Offset and size of the otadata partition, which holds the boot selection."""
    for line in csv_path.read_text(encoding='utf-8').splitlines():
        fields = [field.strip() for field in line.split(',') if field.strip()]
        if len(fields) >= 5 and fields[1] == 'data' and fields[2] == 'ota':
            return (partition_address(csv_path, fields[3], 'otadata offset'),
                    partition_address(csv_path, fields[4], 'otadata size'))
    raise PackagingError(f'{csv_path.name} has no otadata partition')


def keeps_vendor_layout(csv_path: Path) -> bool:
    """True for a table with an `app, factory` slot: a vendor layout CrossPoint installs
    into rather than one it owns (Picco's, per `partitions_picco.csv`)."""
    for line in csv_path.read_text(encoding='utf-8').splitlines():
        fields = [field.strip() for field in line.split(',') if field.strip()]
        if len(fields) >= 3 and fields[1] == 'app' and fields[2] == 'factory':
            return True
    return False


def usb_recovery_step(csv_path: Path, app_offset: int) -> str:
    """The otadata half of the USB recovery step, in the release notes.

    On a layout this fork owns, clearing the boot selection is the correct recovery. On a
    vendor layout it is not: the merge writes only the bootloader, the partition table and
    this application, and 0xFF wherever it writes nothing, so a flash at 0x0 also blanks the
    vendor NVS, otadata and the stock recovery slot that the boot record points at.
    """
    if keeps_vendor_layout(csv_path):
        return (f'prefer the application image at 0x{app_offset:X} (`scripts/app_only_upload.py` writes that '
                'slot alone): this board keeps the stock boot record, and the merge blanks the vendor NVS, '
                'otadata and stock recovery partition it leaves out')
    offset, size = otadata_region(csv_path)
    return f'erase stale otadata (`erase_region 0x{offset:X} 0x{size:X}`)'


def classify_application_image(data: bytes, board_tag: str, esptool_chip: str) -> None:
    """Assert `data` is exactly one complete application image for this board.

    A truncated image declares more than it holds; a USB factory blob declares the
    leading bootloader image only, so its trailing content makes the lengths differ
    — both are refused here, and the device refuses them over OTA as well.
    """
    info = esp_image_info(data)
    if info['chip_id'] != CHIP_IDS[esptool_chip]:
        raise PackagingError(
            f"application image is for chip id {info['chip_id']}, expected "
            f"{CHIP_IDS[esptool_chip]} ({esptool_chip})")
    if info['declared_length'] != len(data):
        raise PackagingError(
            f"application image length mismatch: file {len(data)} bytes, image declares "
            f"{info['declared_length']} (truncated, padded wrong, or a factory blob)")
    tags = embedded_board_tags(data)
    if board_tag not in tags:
        raise PackagingError(f'application image carries no {board_tag!r} compatibility tag (found {tags})')
    if len(data) < 64 * 1024:
        raise PackagingError(f'application image is only {len(data)} bytes')


def classify_factory_image(data: bytes, application: bytes, esptool_chip: str, app_offset: int) -> None:
    """Assert `data` is the merged factory blob and that it carries this exact
    application image at the app partition offset.

    The blob is bootloader + partition table + this application, so the image at its
    start declares far less than the file holds and the two asset names can never be
    swapped. `esptool_chip` is the board's own chip, so the chip-id check stays
    neutral here and the length invariant is always the one being tested.
    """
    if len(data) != app_offset + len(application):
        raise PackagingError(
            f'factory blob is {len(data)} bytes, expected {app_offset + len(application)}')
    if data[app_offset:app_offset + len(application)] != application:
        raise PackagingError('factory blob does not contain the application image at its partition offset')
    if data[PARTITION_TABLE_OFFSET:PARTITION_TABLE_OFFSET + 2] != PARTITION_TABLE_MAGIC:
        raise PackagingError(
            f'factory blob carries no partition table at {hex(PARTITION_TABLE_OFFSET)}; '
            'the merge layout and the flash offsets in the release notes disagree')
    info = esp_image_info(data)
    if info['chip_id'] != CHIP_IDS[esptool_chip]:
        raise PackagingError(
            f"factory blob starts with chip id {info['chip_id']}, expected {CHIP_IDS[esptool_chip]} "
            f'({esptool_chip}); the application/factory swap guard cannot be exercised')
    if info['declared_length'] == len(data):
        raise PackagingError('factory blob was accepted as an application image; asset names could be swapped')


# --- checksums and documents ------------------------------------------------

def sha256_hex(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def checksums_text(entries: list[tuple[str, str]]) -> str:
    """sha256sum-compatible lines: hash, two spaces, path relative to the folder."""
    return ''.join(f'{digest}  {name}\n' for name, digest in sorted(entries))


def sdk_patch_state(repo_root: Path) -> tuple[str, list[str]]:
    """Classify the SDK working tree with the digests the build's `pre:` hook holds.

    ('patched', <stages>) only when the whole reviewed series is applied, ('pristine',
    []) at the pinned sources. Anything else is refused: packaging has to report the
    source the compiler accepted, not a state nobody reviewed.
    """
    sdk = repo_root / SDK_SUBMODULE
    if not (sdk / '.git').exists():
        raise PackagingError(f'{SDK_SUBMODULE} is not a submodule checkout; run git submodule update --init')
    try:
        boundary = patch_securenet.applied_stages(sdk)
    except RuntimeError as error:
        raise PackagingError(str(error))
    if 0 < boundary < len(patch_securenet.STAGES):
        raise PackagingError(f'{SDK_SUBMODULE} carries a partially applied patch series; run the build '
                             'or python3 scripts/patch_securenet.py to apply it fully')
    # `-uall` so git reports every untracked file instead of collapsing a directory that
    # holds patched files, and `-z` so a path is read as bytes-between-NULs rather than
    # from a column layout that quotes, decorates or renames.
    dirty = subprocess.run(['git', '-C', str(sdk), 'status', '--porcelain', '-uall', '-z'],
                           capture_output=True, text=True, check=True).stdout
    series = {relative for _, files in patch_securenet.STAGES for relative, _, _ in files}
    records = dirty.split('\0')
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record:
            continue
        # Porcelain v1 is `<XY><space><path>`; anything else is not a record this loop
        # may read a path out of.
        if len(record) < 4 or record[2] != ' ':
            raise PackagingError(f'{SDK_SUBMODULE} reported a status record that cannot be parsed: '
                                 f'{record!r}')
        if record[:2] in ('R ', 'C '):
            # git follows a rename or copy with the path it came from, which is the same
            # content moving, not a second change. What the target holds is decided by
            # `applied_stages()`, which digests every path in the series.
            index += 1
        path = record[3:]
        if path not in series:
            raise PackagingError(f'{SDK_SUBMODULE} carries changes outside the reviewed patch series: {path}')
    return ('patched' if boundary else 'pristine'), [name for name, _ in patch_securenet.STAGES[:boundary]]


def sdk_pin_from_submodule_status(raw: str) -> str:
    """The pinned SDK revision from `git submodule status` output.

    The line is `<sha> <path> (<describe>)`: the decoration is why the path field,
    not the end of the line, identifies the submodule, and a `-`, `+` or `U` marker
    means the checkout is not the revision the superproject recorded."""
    for line in raw.splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] != SDK_SUBMODULE:
            continue
        if fields[0][0] in '-+U':
            raise PackagingError(f'FreeInk SDK is not at the pinned revision: {line.strip()}')
        return fields[0]
    raise PackagingError('FreeInk SDK submodule state could not be read')


def unrelated_changes(repo_root: Path) -> list[str]:
    """Uncommitted paths that packaging may not tolerate.

    `freeink-sdk` is excluded by pathspec, not by parsing the status column: the SecureNet
    `pre:` hook dirties the submodule in every firmware build and `sdk_patch_state` is what
    proves that dirt is the reviewed series. A moved pin still cannot hide here, because
    `recorded_sdk_pin` compares the checkout with the gitlink committed in HEAD.
    """
    output = subprocess.run(['git', '-C', str(repo_root), 'status', '--porcelain', '--', '.',
                             f':(exclude){SDK_SUBMODULE}'], capture_output=True, text=True,
                            check=True).stdout
    return [line for line in output.splitlines() if line.strip()]


def recorded_sdk_pin(status_output: str) -> str:
    """The submodule commit HEAD records, from `git ls-tree HEAD freeink-sdk`."""
    fields = status_output.split()
    if len(fields) < 3 or fields[0] != '160000' or fields[1] != 'commit':
        raise PackagingError('HEAD records no freeink-sdk submodule commit')
    return fields[2]


def platformio_core_version() -> str:
    """The version of the Core a build from this folder would run.

    `--skip-build` reports it for provenance only, so a packaging run outside a PlatformIO
    shell records that the Core was not reachable instead of failing.
    """
    command = pio_command()
    if command[0] != 'pio' and not Path(command[0]).exists():
        return 'PlatformIO Core not on PATH'
    try:
        core = subprocess.run(command + ['--version'], capture_output=True, text=True, check=False)
    except OSError:
        return 'PlatformIO Core not on PATH'
    return core.stdout.strip() if core.returncode == 0 else 'PlatformIO Core not on PATH'


def provenance(repo_root: Path) -> dict:
    def git(*args: str) -> str:
        return subprocess.run(['git', *args], cwd=repo_root, capture_output=True, text=True,
                              check=True).stdout.strip()

    unrelated = unrelated_changes(repo_root)
    if unrelated:
        raise PackagingError('working tree is not clean; commit or stash before packaging:\n' + '\n'.join(unrelated))
    if git('rev-parse', '--verify', 'HEAD') == '':
        raise PackagingError('HEAD does not resolve to a commit')
    try:
        submodule = sdk_pin_from_submodule_status(git('submodule', 'status'))
    except subprocess.CalledProcessError:
        raise PackagingError('FreeInk SDK submodule state could not be read')
    recorded = recorded_sdk_pin(git('ls-tree', 'HEAD', SDK_SUBMODULE))
    if recorded != submodule:
        raise PackagingError(f'FreeInk SDK checkout is {submodule}, but HEAD records {recorded}; '
                             'commit the gitlink or reset the submodule before packaging')
    state, patches = sdk_patch_state(repo_root)
    if state == 'patched':
        stages = '/'.join(name.split('-')[0] for name in patches)
        sdk_description = f'SDK pin {submodule[:8]} + reviewed YBX patch series {stages} applied'
    else:
        sdk_description = f'SDK pin {submodule[:8]}, no YBX patch series applied'
    ini = (repo_root / 'platformio.ini').read_text(encoding='utf-8')
    platform = re.search(r'^platform\s*=\s*(\S+)', ini, re.M)
    core = platformio_core_version()
    return {
        'commit': git('rev-parse', 'HEAD'),
        'short_commit': git('rev-parse', '--short=7', 'HEAD'),
        'branch': git('rev-parse', '--abbrev-ref', 'HEAD'),
        'sdk_pin': submodule,
        'sdk_state': state,
        'sdk_patches': patches,
        'sdk_description': sdk_description,
        # Packaging reuses whatever the build directory already holds unless this run
        # compiled it, and the notes may only claim what this run proved.
        'rebuilt': False,
        'platform': platform.group(1) if platform else 'unknown',
        'core': core,
        'tags': git('tag', '--points-at', 'HEAD') or '(none)',
    }


def release_info_text(version: str, channel: str, board: Board, assets: list[tuple[str, int, str]],
                      build_state: dict, now: str) -> str:
    patched = build_state['sdk_state'] == 'patched'
    rebuilt = ('yes' if build_state.get('rebuilt')
               else 'no (packaged from the existing build directory)')
    lines = [
        f'release version    : {version}',
        f'channel            : {channel}',
        f'packaged at (UTC)  : {now}',
        f'source commit      : {build_state["commit"]}',
        f'source branch      : {build_state["branch"]}',
        f'tags on commit     : {build_state["tags"]}',
        f'FreeInk SDK pin    : {build_state["sdk_pin"]}',
        f'FreeInk SDK state  : {build_state["sdk_description"]}',
        f'SDK unmodified     : {"no" if patched else "yes"}',
        f'SDK patch series   : {", ".join(build_state["sdk_patches"]) or "(none applied)"}',
        f'images rebuilt here: {rebuilt}',
        f'platform pin       : {build_state["platform"]}',
        f'PlatformIO Core    : {build_state["core"]}',
        f'board env          : {board.env}',
        f'target chip        : {board.esptool_chip}',
        f'compatibility tag  : {board.board_tag}',
        f'partition table    : {board.partitions}',
        f'board acceptance   : {board.status}',
        '',
        'assets:',
    ]
    for name, size, role in assets:
        lines.append(f'  {name}  {size} bytes  {role}')
    lines += [
        '',
        'OTA selects the application asset by exact name, so the factory asset is never',
        'offered to a device (src/network/OtaReleasePolicy.cpp). OTA installs stable',
        'builds only; preview builds are installed from the SD card.',
    ]
    if board.status != 'ready':
        lines += ['', 'Not hardware-tested: board acceptance is pending, so this asset must not be',
                  'published as a release until docs/ybx-hardware-acceptance.md is signed off.']
    return '\n'.join(lines) + '\n'


RELEASE_NOTES_TEMPLATE = """# YBX Reader {version} ({channel})

Draft produced by `scripts/package_release.py`. The fork owner writes and owns the
release notes; do not publish this template as-is.

{acceptance}

## Assets

| File | Use with | Size |
| --- | --- | --- |
| `{app}` | OTA update for this board, or `esptool write_flash {app_offset}` | {app_size} bytes |
| `{factory}` | {factory_role} | {factory_size} bytes |

SHA-256:

```
{checksums}```

## Installation

1. Back up the SD card and read the whole flash (`read_flash 0x0 0x1000000`).
2. Devices already on a stable YBX build: Settings -> Update firmware (OTA).
3. Devices on a preview build, or not running YBX: install `{app}` from the SD
   card, or flash it over USB at `{app_offset}`.
4. A device whose partition table or bootloader must be replaced: flash `{factory}`
   at `0x0`; {recovery_step}.

{notes}

## Build provenance

- source commit `{commit}` (branch `{branch}`)
- {sdk_description} — full pin `{sdk_pin}`
- images: {rebuilt}
- toolchain: {platform}, {core}
- board environment `{env}`, chip {chip}, compatibility tag `{tag}`

## Limitations to restate before publishing

{hardware_limitations}{tls_limitations}
- OTA carries stable builds only. Preview-to-preview updates use the SD card.
- Devices still on stock upstream CrossPoint must be flashed over USB or with the
  SD installer; OTA cannot cross that fork boundary.
"""

NOT_TESTED_BANNER = '**Not hardware-tested.** / **Не проверено на оборудовании.**'

RECORDED_BANNER = 'Hardware acceptance recorded as `{status}` in docs/ybx-hardware-acceptance.md.'

HARDWARE_LIMITATION_BULLETS = """- Not hardware-tested: no case of `docs/ybx-hardware-acceptance.md` (HW-01..HW-16) is recorded
  for this board, and board acceptance is `{status}`. A successful build is not evidence that a
  device works.
- Не проверено на оборудовании: для этой платы не отмечён ни один пункт `HW-01…HW-16` в
  `docs/ybx-hardware-acceptance.md`, статус платы — `{status}`. Успешная сборка не является
  доказательством работоспособности устройства."""

TLS_VERIFIED = """- HTTPS certificate verification is enabled in this build. The pinned SDK transport carries
  the reviewed YBX patch `{stage}-tls-verify`: it sets `WOLFSSL_VERIFY_PEER`, checks the host
  name, and refuses to connect without a usable CA bundle instead of handshaking
  (docs/ybx-sdk-patches.md).
- Проверка HTTPS-сертификатов включена: транспорт закреплённого SDK несёт проверенный патч
  YBX `{stage}-tls-verify` — `WOLFSSL_VERIFY_PEER`, проверка имени хоста и отказ соединения
  без CA-пакета (см. docs/ybx-sdk-patches.md).
- That is confirmed by host tests and by the source digests recorded above: no wolfSSL
  handshake against a real server has been run on a device, so do not describe the build as
  device-verified.
- Подтверждено хост-тестами и записанными выше дайджестами исходников: рукопожатия wolfSSL с
  реальным сервером на устройстве не было, поэтому не описывайте сборку как проверенную на
  устройстве."""

TLS_NOT_VERIFIED = """- HTTPS certificate verification is **not** claimed for this build: the FreeInk SDK working
  tree is at its pinned revision without the reviewed YBX patch series, so peer and host-name
  checking depends on what that revision does by itself (docs/ybx-sdk-patches.md).
- Проверка сертификатов для этой сборки **не** утверждается: дерево SDK находится на
  закреплённой ревизии без проверенной патч-серии YBX, поэтому поведение зависит только от
  самой этой ревизии (см. docs/ybx-sdk-patches.md)."""


def tls_limitations(build_state: dict) -> str:
    """The certificate-verification bullets, from the patch state packaging verified.

    The positive claim is about the TLS stage by name, so it appears only when that stage is
    part of the applied series; any other state gets the negative wording.
    """
    for name in build_state['sdk_patches']:
        if 'tls-verify' in name:
            return TLS_VERIFIED.format(stage=name.split('-')[0])
    return TLS_NOT_VERIFIED


def release_notes_text(version: str, channel: str, board: Board, app: tuple[str, int],
                       factory: tuple[str, int], checksums: str, build_state: dict) -> str:
    table = REPO_ROOT / board.partitions
    app_offset = app_partition_offset(table)
    vendor_layout = keeps_vendor_layout(table)
    return RELEASE_NOTES_TEMPLATE.format(
        version=version,
        channel=channel,
        acceptance=(RECORDED_BANNER.format(status=board.status) if board.status == 'ready'
                    else NOT_TESTED_BANNER),
        app=app[0],
        app_size=app[1],
        factory=factory[0],
        factory_size=factory[1],
        app_offset=f'0x{app_offset:X}',
        factory_role=('Full stock-layout restore: `esptool write_flash 0x0`, which also blanks the vendor '
                      'NVS, otadata and recovery slot — read step 4 first' if vendor_layout else
                      'First USB flash / recovery: `esptool write_flash 0x0`'),
        recovery_step=usb_recovery_step(table, app_offset),
        checksums=checksums,
        notes='<!-- Owner: what changed, known issues, who tested it, on which devices. -->',
        commit=build_state['commit'],
        branch=build_state['branch'],
        sdk_description=build_state['sdk_description'],
        sdk_pin=build_state['sdk_pin'],
        rebuilt=('built by this run from the source commit above' if build_state.get('rebuilt')
                 else 'reused from the existing build directory: the source commit above is the commit of '
                      'these documents, not evidence of what compiled the binaries, because a stable image '
                      'records no commit'),
        platform=build_state['platform'],
        core=build_state['core'],
        env=board.env,
        chip=board.esptool_chip,
        tag=board.board_tag,
        hardware_limitations=('' if board.status == 'ready'
                              else HARDWARE_LIMITATION_BULLETS.format(status=board.status) + '\n'),
        tls_limitations=tls_limitations(build_state),
    )

# --- builds and merges ------------------------------------------------------

def pio_command() -> list[str]:
    penv = Path.home() / '.platformio' / 'penv' / 'bin' / 'pio'
    return [str(penv)] if penv.exists() else ['pio']


def build_board(board: Board, preview: bool, commit: str, build_dir: Path) -> None:
    command = pio_command() + ['run', '-e', board.env, '-j1']
    environment = dict(os.environ)
    if preview:
        environment['CROSSPOINT_RC_HASH'] = commit
    print(f':: building {board.env} ({"preview" if preview else "stable"})')
    subprocess.run(command, cwd=build_dir, env=environment, check=True)


def merge_factory(esptool: list[str], board: Board, boot: Path, parts: Path, app: Path, app_offset: int,
                  destination: Path) -> None:
    command = esptool + ['--chip', board.esptool_chip, 'merge_bin', '-o', str(destination),
                         '--flash_mode', board.flash_mode, '--flash_size', board.flash_size,
                         '0x0', str(boot), hex(PARTITION_TABLE_OFFSET), str(parts),
                         hex(app_offset), str(app)]
    print(f':: merging {destination.name}')
    subprocess.run(command, check=True)


def find_esptool(explicit: str | None) -> list[str]:
    if explicit:
        return [explicit]
    packaged = Path.home() / '.platformio' / 'packages' / 'tool-esptoolpy' / 'esptool.py'
    if packaged.exists():
        return [sys.executable, str(packaged)]
    if shutil.which('esptool'):
        return ['esptool']
    if shutil.which('esptool.py'):
        return ['esptool.py']
    raise PackagingError('esptool not found; install it (pip install esptool) or pass --esptool')


def artefact_dir(build_root: Path, env: str) -> Path:
    directory = build_root / env
    if not directory.is_dir():
        raise PackagingError(f'{directory} does not exist; build {env} first or drop --skip-build')
    return directory


# --- orchestration ----------------------------------------------------------

def package(board: Board, version: str, channel: str, build_root: Path, output: Path, esptool: list[str],
            build_state: dict, now: str) -> list[Path]:
    source = artefact_dir(build_root, board.env)
    application = source / 'firmware.bin'
    bootloader = source / 'bootloader.bin'
    table = source / 'partitions.bin'
    for path in (application, bootloader, table):
        if not path.is_file():
            raise PackagingError(f'{path} is missing')

    app_bytes = application.read_bytes()
    boot_bytes = bootloader.read_bytes()
    app_offset = app_partition_offset(REPO_ROOT / board.partitions)
    classify_application_image(app_bytes, board.board_tag, board.esptool_chip)
    # The bootloader and the application must be built for the same silicon.
    if esp_image_info(boot_bytes)['chip_id'] != esp_image_info(app_bytes)['chip_id']:
        raise PackagingError(f'{board.env}: bootloader and application chip ids differ')

    output.mkdir(parents=True, exist_ok=True)
    app_name = app_asset_name(version, board.board_tag)
    factory_name = factory_asset_name(version, board.board_tag)
    if app_name == factory_name:
        raise PackagingError('asset naming collision between application and factory images')
    app_path = output / app_name
    factory_path = output / factory_name
    shutil.copyfile(application, app_path)
    merge_factory(esptool, board, bootloader, table, application, app_offset, factory_path)

    factory_bytes = factory_path.read_bytes()
    classify_factory_image(factory_bytes, app_bytes, board.esptool_chip, app_offset)
    if factory_bytes == app_bytes:
        raise PackagingError('factory image is identical to the application image')

    entries = [(app_name, sha256_hex(app_path)), (factory_name, sha256_hex(factory_path))]
    sums = checksums_text(entries)
    (output / f'SHA256SUMS-{board.asset_suffix}.txt').write_text(sums, encoding='utf-8')
    assets = [(app_name, len(app_bytes), 'OTA application image'),
              (factory_name, len(factory_bytes), 'USB factory image (flash at 0x0)')]
    (output / f'release-info-{board.asset_suffix}.txt').write_text(
        release_info_text(version, channel, board, assets, build_state, now), encoding='utf-8')
    (output / f'RELEASE_NOTES-{board.asset_suffix}.md').write_text(
        release_notes_text(version, channel, board, (app_name, len(app_bytes)),
                           (factory_name, len(factory_bytes)), sums, build_state), encoding='utf-8')
    return [app_path, factory_path]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tag', required=True, help='release tag, e.g. 2.0.2 or 2.0.2rc')
    parser.add_argument('--board', default='x3-x4', help='board asset suffix (see BOARDS)')
    parser.add_argument('--out', default=None, help='output folder (default dist/<tag>/)')
    parser.add_argument('--build-dir', default=None, help='repository root holding .pio/build (default: this repo)')
    parser.add_argument('--skip-build', action='store_true', help='package existing .pio artifacts only')
    parser.add_argument('--allow-pending', action='store_true',
                        help='package a board whose hardware acceptance is still pending')
    parser.add_argument('--esptool', default=None, help='path to esptool')
    args = parser.parse_args(argv)

    try:
        board = next((item for item in BOARDS if item.asset_suffix == args.board), None)
        if board is None:
            known = ', '.join(item.asset_suffix for item in BOARDS)
            raise PackagingError(f'unknown board {args.board!r}; known: {known}')
        if board.status != 'ready' and not args.allow_pending:
            raise PackagingError(
                f'board {board.asset_suffix} has not passed hardware acceptance; pass --allow-pending to '
                'package it as a test artifact (it must not be published as a release)')
        version, channel = resolve_release_tag(args.tag, configured_version(REPO_ROOT / 'platformio.ini'))
        build_state = provenance(REPO_ROOT)
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        build_root = (Path(args.build_dir) if args.build_dir else REPO_ROOT) / '.pio' / 'build'
        esptool = find_esptool(args.esptool)
        if not args.skip_build:
            build_board(board, channel == 'preview', build_state['short_commit'], REPO_ROOT)
            build_state['rebuilt'] = True
        output = Path(args.out) if args.out else REPO_ROOT / 'dist' / args.tag
        produced = package(board, version, channel, build_root, output, esptool, build_state, now)
    except PackagingError as error:
        print(f'error: {error}', file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as error:
        print(f'error: command failed: {" ".join(str(part) for part in error.cmd)}', file=sys.stderr)
        return 3

    for path in produced:
        print(f'ok: {path}')
    print(f'checksums: {output}')
    print('Publishing is the owner\'s step: review the notes, then create the release by hand.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
