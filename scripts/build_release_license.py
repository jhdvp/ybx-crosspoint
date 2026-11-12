#!/usr/bin/env python3
"""Collect source references and original notices for a firmware release.

A notice the pinned SDK checkout does not carry (its nested submodules are never
initialized) is replaced by a section that names the upstream source and commit.
--strict fails instead, for a run that must be complete.
"""

from __future__ import annotations

import argparse
import configparser
import json
import os
from pathlib import Path
import re
import subprocess


PROJECT_DIR = Path(__file__).resolve().parent.parent
LIBRARY_NOTICES = {
    "Arduino-wolfSSL": ("LICENSING", "COPYING"),
    "ArduinoJson": ("LICENSE.txt",),
    "JPEGDEC": ("LICENSE",),
    "NimBLE-Arduino": ("LICENSE", "NOTICE"),
    "PNGdec": ("LICENSE",),
    "QRCode": ("LICENSE.txt",),
    "SdFat": ("LICENSE.md",),
    "WebSockets": ("LICENSE",),
}
SDK_NOTICES = (
    "LICENSE",
    "NOTICE",
    "libs/assets/Icons/lucide/LICENSE",
    "libs/font/FreeInkFont/third_party/freetype/LICENSE.TXT",
    "libs/font/FreeInkFont/third_party/freetype/FTL.TXT",
)


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=PROJECT_DIR, text=True
    ).strip()


def section(title: str, body: str) -> str:
    return f"\n{'=' * 72}\n{title}\n{'=' * 72}\n\n{body.rstrip()}\n"


def source_reference(directory: Path) -> str:
    metadata_path = directory / ".piopm"
    if metadata_path.is_file():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        spec = metadata["spec"]
        if spec.get("uri"):
            return spec["uri"]
        owner = spec["owner"]
        name = metadata["name"]
        version = metadata["version"]
        return (
            f"https://dl.registry.platformio.org/download/{owner}/library/"
            f"{name}/{version}/{name}-{version}.tar.gz"
        )
    # Git dependencies keep their exact URL and revision in platformio.ini.
    if directory.name == "JPEGDEC":
        return "See the JPEGDEC URL and commit in platformio.ini."
    raise ValueError(f"Missing source package metadata: {directory}")


def nested_submodule(sdk: Path, relative_dir: str) -> tuple[str, str] | None:
    """Upstream URL and recorded commit when the SDK keeps `relative_dir` as a nested
    submodule, else None."""
    fields = git("-C", "freeink-sdk", "ls-files", "-s", "--", relative_dir).split()
    if len(fields) < 2 or fields[0] != "160000":
        return None
    modules = configparser.ConfigParser()
    modules.read(sdk / ".gitmodules", encoding="utf-8")
    for name in modules.sections():
        if modules.get(name, "path", fallback=None) == relative_dir:
            return modules.get(name, "url", fallback="").removesuffix(".git"), fields[1]
    return None


def missing_notice(relative_path: str, sdk: Path) -> str:
    """Say what is absent, and where the text actually lives, instead of shipping a
    notice collection that quietly omits a license."""
    directory = str(Path(relative_path).parent)
    origin = nested_submodule(sdk, "." if directory == "." else directory)
    if origin is None:
        return (
            f"freeink-sdk/{relative_path} is not present in the pinned SDK checkout.\n"
            "Identify its upstream source and license before publishing this release."
        )
    url, commit = origin
    return (
        f"freeink-sdk/{relative_path} is not present in the pinned SDK checkout.\n"
        f"{directory} is a nested submodule of the SDK: {url} at {commit}. The firmware build does not "
        "initialize nested submodules, so the notice exists only upstream.\n"
        f"Fetch it from {url}/blob/{commit}/{Path(relative_path).name} before publishing: assets under "
        "src/components/icons are generated from this icon set, so its notice has to travel with them. "
        "This section records an incomplete collection: a run with --strict refuses to produce it. "
        "See docs/ybx-release-packaging.md."
    )


def sdk_notices(sdk: Path, strict: bool = False) -> str:
    """The notices the pinned SDK checkout carries, plus an explicit record for each
    it does not, so the collection states what it is missing instead of hiding it."""
    text = ""
    for filename in SDK_NOTICES:
        notice = sdk / filename
        if notice.is_file():
            text += section(f"FreeInk SDK/{filename}", notice.read_text(encoding="utf-8"))
        elif strict:
            raise ValueError(f"Missing SDK license notice: freeink-sdk/{filename}")
        else:
            text += section(f"FreeInk SDK/{filename} (absent)", missing_notice(filename, sdk))
    return text


def build_license(environment: str, repository: str, packages_dir: Path, strict: bool = False) -> str:
    revision = git("rev-parse", "HEAD")
    sdk_revision = git("rev-parse", "HEAD:freeink-sdk")
    if git("-C", "freeink-sdk", "rev-parse", "HEAD") != sdk_revision:
        raise ValueError("The SDK checkout differs from the recorded source revision.")
    source_url = f"https://github.com/{repository}"
    text = (
        "CrossPoint Reader firmware licenses\n\n"
        "Original CrossPoint code uses MIT, except where a file states other terms.\n"
        "Third-party code and assets keep their own licenses.\n"
        "The combined firmware executable uses GPLv3 because it includes wolfSSL.\n\n"
        f"Firmware source revision: {revision}\n"
        f"Notice collection environment: {environment}\n"
        f"Source archive: {source_url}/archive/{revision}.tar.gz\n"
        f"Source and patches: {source_url}/tree/{revision}\n"
        f"SDK source: https://github.com/Free-Ink/freeink-sdk/tree/{sdk_revision}\n"
        f"Build instructions: {source_url}/blob/{revision}/licenses/README.md\n\n"
        "GitHub's source archive omits SDK contents and downloaded libraries.\n"
        "Use the SDK revision and library source packages listed in this file.\n"
        "platformio.ini selects the platform, flags, and dependency patch scripts.\n"
    )
    text += section("CrossPoint MIT license", (PROJECT_DIR / "LICENSE").read_text())
    for path in sorted((PROJECT_DIR / "licenses").iterdir()):
        if path.is_file():
            text += section(f"licenses/{path.name}", path.read_text(encoding="utf-8"))

    dependencies = PROJECT_DIR / ".pio" / "libdeps" / environment
    dependency_sources = []
    for name, filenames in LIBRARY_NOTICES.items():
        directory = dependencies / name
        dependency_sources.extend(
            path for path in (directory / "src").rglob("*")
            if path.suffix in {".h", ".c", ".cpp"}
        )
        text += section(f"{name}: source package", source_reference(directory))
        for filename in filenames:
            text += section(
                f"{name}/{filename}",
                (directory / filename).read_text(encoding="utf-8-sig"),
            )
        for path in sorted(directory.rglob("*")):
            if path.is_file() and path.name.upper() in {"LICENSE", "NOTICE", "COPYING"}:
                if path.parent != directory:
                    text += section(f"{name}/{path.relative_to(directory)}", path.read_text())

    framework = packages_dir / "framework-arduinoespressif32"
    text += section("Arduino-ESP32: source package", source_reference(framework))
    idf = packages_dir / "framework-espidf"
    if idf.is_dir():
        text += section("ESP-IDF: source package", source_reference(idf))
    text += section(
        "ESP-IDF source",
        "https://github.com/espressif/esp-idf/tree/v5.5.5\n"
        "Some platform libraries arrive as binaries. Their source obligations remain open.\n"
        "See licenses/README.md for the remaining license questions.",
    )

    sdk = PROJECT_DIR / "freeink-sdk"
    text += sdk_notices(sdk, strict)
    text += section(
        "FreeType credit",
        "This software is based in part on the work of the FreeType Team.",
    )

    # Preserve notices that vendored libraries keep in source comments.
    paths = [
        *PROJECT_DIR.glob("lib/expat/*.[ch]"),
        *PROJECT_DIR.glob("lib/miniz/third_party/*.[ch]"),
        *PROJECT_DIR.glob("lib/uzlib/src/*.[ch]"),
        sdk / "libs/font/FreeInkFont/third_party/stb/stb_truetype.h",
        sdk / "libs/font/FreeInkFont/third_party/freetype/src/base/fthash.c",
        sdk / "libs/font/FreeInkFont/third_party/freetype/include/freetype/internal/fthash.h",
        *framework.glob("cores/esp32/**/*.[ch]"),
        *framework.glob("cores/esp32/**/*.cpp"),
        *dependency_sources,
    ]
    tinyusb = packages_dir / "framework-arduinoespressif32-libs/esp32s3/include/arduino_tinyusb/tinyusb/src/tusb.h"
    if tinyusb.is_file():
        paths.append(tinyusb)
    for name in (
        "AsyncUDP", "DNSServer", "ESPmDNS", "Ethernet", "FS", "Hash", "Network",
        "NetworkClientSecure", "Preferences", "SPI", "WebServer", "WiFi", "Wire",
    ):
        paths.extend((framework / "libraries" / name / "src").rglob("*.h"))
        paths.extend((framework / "libraries" / name / "src").rglob("*.cpp"))
    notices = set()
    for path in sorted(paths):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"/\*.*?\*/", source, re.DOTALL):
            notice = match.group()
            if re.search(r"copyright|permission is|ALTERNATIVE [AB]", notice, re.IGNORECASE):
                if notice not in notices:
                    if path.is_relative_to(framework):
                        label = Path("Arduino-ESP32") / path.relative_to(framework)
                    elif path.is_relative_to(packages_dir):
                        label = path.relative_to(packages_dir)
                    else:
                        label = path.relative_to(PROJECT_DIR)
                    text += section(str(label), notice)
                    notices.add(notice)
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--packages-dir", type=Path,
        default=Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio")) / "packages",
    )
    parser.add_argument(
        "--repository",
        default=os.environ.get("GITHUB_REPOSITORY", "crosspoint-reader/crosspoint-reader"),
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="fail on a notice the SDK checkout does not carry, instead of recording where to fetch it",
    )
    args = parser.parse_args()
    text = build_license(args.env, args.repository, args.packages_dir, args.strict)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
