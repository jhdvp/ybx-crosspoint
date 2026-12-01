"""Run the AirDrop host checks, including sanitizer coverage, without device hardware."""

from pathlib import Path
import os
import shlex
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    with tempfile.TemporaryDirectory(prefix="crosspoint-airdrop-") as directory:
        for name in (
            "memory_guard_test.cpp",
            "serve_test.c",
            "stream_test.cpp",
            "gauge_test.c",
            "ack_test.c",
            "request_path_test.c",
            "import_router_test.cpp",
            "consent_test.cpp",
            "storage_policy_test.cpp",
        ):
            cpp = name.endswith(".cpp")
            compiler = shlex.split(os.environ.get("CXX" if cpp else "CC", "c++" if cpp else "cc"))
            binary = Path(directory) / Path(name).stem
            sources = [str(HERE / name)]
            if name == "memory_guard_test.cpp":
                sources += ["-I", str(HERE.parent.parent / "src"),
                            "-DCROSSPOINT_AIRDROP=1",
                            str(HERE.parent.parent / "src/network/AirDropMemoryGuard.cpp")]
            elif name == "import_router_test.cpp":
                sources += ["-I", str(HERE.parent.parent / "src"),
                            "-DCROSSPOINT_AIRDROP=1",
                            str(HERE.parent.parent / "src/network/AirDropImportRouter.cpp")]
            elif name == "consent_test.cpp":
                sources += ["-I", str(HERE.parent.parent / "src"),
                            "-I", str(HERE.parent.parent / "vendor/esp32drop/src"),
                            "-DCROSSPOINT_AIRDROP=1",
                            str(HERE.parent.parent / "src/network/AirDropConsent.cpp"),
                            str(HERE.parent.parent / "src/network/AirDropImportRouter.cpp")]
            elif name == "storage_policy_test.cpp":
                sources += ["-I", str(HERE / "stubs"),
                            "-I", str(HERE / "stubs/Epub"),
                            "-I", str(HERE / "stubs/Xtc"),
                            "-I", str(HERE.parent.parent / "src"),
                            "-DCROSSPOINT_AIRDROP=1",
                            str(HERE.parent.parent / "src/network/AirDropStorage.cpp"),
                            str(HERE.parent.parent / "src/network/AirDropImportRouter.cpp")]
            subprocess.run(compiler + ["-std=c++17" if cpp else "-std=c11", "-g",
                           "-fsanitize=address,undefined", "-fno-omit-frame-pointer"] + sources +
                           ["-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)
        for name in ("ask_test.py", "mailbox_test.py", "content_length_test.py", "identity_test.py", "approval_test.py", "port_policy_test.py", "activity_timeout_test.py"):
            subprocess.run([sys.executable, str(HERE / name)], check=True)


if __name__ == "__main__":
    main()
