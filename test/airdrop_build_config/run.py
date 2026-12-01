from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]

PREVIEW = [
    "-DCROSSPOINT_AIRDROP=1",
    "-DCONFIG_IDF_TARGET_ESP32S3=1",
]
X4PRO = ["-DFREEINK_DEVICE_X4PRO=1"]
X4C = ["-DFREEINK_DEVICE_X4CLASSIC=1"]
USB_MSC = ["-DFREEINK_CAP_USB_MSC=1"]
PSRAM = ["-DBOARD_HAS_PSRAM=1"]


def main():
    cases = [
        ("default off without capabilities", [], None),
        ("X4 Pro Preview", PREVIEW + X4PRO + USB_MSC + PSRAM, None),
        ("X4C Preview", PREVIEW + X4C + USB_MSC + PSRAM, None),
        ("X4C with explicit-zero X4 Pro", PREVIEW + ["-DFREEINK_DEVICE_X4PRO=0"] + X4C + USB_MSC + PSRAM, None),
        ("missing ESP32-S3 guard", ["-DCROSSPOINT_AIRDROP=1"] + X4PRO + USB_MSC + PSRAM,
         "AirDrop requires ESP32-S3"),
        ("missing device guard", PREVIEW + USB_MSC + PSRAM, "AirDrop requires X4 Pro or X4C"),
        ("explicit-zero device guards", PREVIEW + ["-DFREEINK_DEVICE_X4PRO=0", "-DFREEINK_DEVICE_X4CLASSIC=0"] +
         USB_MSC + PSRAM, "AirDrop requires X4 Pro or X4C"),
        ("missing USB MSC guard", PREVIEW + X4PRO + PSRAM, "AirDrop requires USB MSC"),
        ("explicit-zero USB MSC guard", PREVIEW + X4PRO + ["-DFREEINK_CAP_USB_MSC=0"] + PSRAM,
         "AirDrop requires USB MSC"),
        ("missing PSRAM guard", PREVIEW + X4PRO + USB_MSC, "AirDrop requires PSRAM"),
        ("explicit-zero PSRAM guard", PREVIEW + X4PRO + USB_MSC + ["-DBOARD_HAS_PSRAM=0"],
         "AirDrop requires PSRAM"),
    ]

    failures = []
    with tempfile.TemporaryDirectory(prefix="airdrop-build-config-") as td:
        source = Path(td) / "check.cpp"
        source.write_text('#include "network/AirDropBuildConfig.h"\nint main() { return 0; }\n')
        base = ["c++", "-std=c++17", "-I", str(ROOT / "src"), str(source), "-o", str(Path(td) / "check")]
        for name, flags, expected_error in cases:
            result = subprocess.run(base + flags, capture_output=True, text=True)
            if expected_error is None:
                if result.returncode != 0:
                    failures.append(f"{name}: expected success\n{result.stderr}")
            elif result.returncode == 0:
                failures.append(f"{name}: expected rejection for {expected_error!r}, but compilation succeeded")
            elif expected_error not in result.stderr:
                failures.append(f"{name}: expected {expected_error!r}\n{result.stderr}")

    if failures:
        raise SystemExit("AirDrop build guard failures:\n" + "\n".join(failures))
    print(f"AirDrop build guards passed ({len(cases)} cases)")


if __name__ == "__main__":
    main()
