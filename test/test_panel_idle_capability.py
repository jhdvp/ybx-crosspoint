"""Which panel drivers actually park the controller when the device stays awake.

`HalDisplay::controllerIdle()` is called from the idle-parking and aborted-sleep
paths in src/main.cpp. The SDK base class is a no-op, so a board only benefits
once its driver overrides the hook. This test pins the real coverage set: adding
an override without updating the documented status, or dropping one silently,
fails here.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVERS = ROOT / "freeink-sdk/libs/display/FreeInkDisplay/src/driver"
DOC = ROOT / "docs/ybx-validation-status.md"

EXPECTED_OVERRIDES = {"PaperMonoDriver.h", "Uc8279cA4Driver.h"}

if not DRIVERS.is_dir():
    print("Panel idle capability: SKIP (freeink-sdk not checked out)")
    raise SystemExit(0)

base = (DRIVERS / "PanelDriver.h").read_text(encoding="utf-8")
assert "virtual void controllerIdle(EpdBus& bus)" in base, "SDK renamed the idle hook"
base_body = base.split("virtual void controllerIdle(EpdBus& bus)", 1)[1].split("}", 1)[0]
assert "(void)bus;" in base_body, "SDK base class now parks the panel itself"

overriding = {
    path.name
    for path in DRIVERS.glob("*.h")
    if "controllerIdle" in path.read_text(encoding="utf-8") and path.name != "PanelDriver.h"
}
assert overriding == EXPECTED_OVERRIDES, (
    f"panel drivers overriding controllerIdle changed: {sorted(overriding)}; "
    "update EXPECTED_OVERRIDES and docs/ybx-validation-status.md together"
)

doc = DOC.read_text(encoding="utf-8")
assert "controllerIdle()" in doc, "docs/ybx-validation-status.md must record the idle-parking coverage"
for header in sorted(EXPECTED_OVERRIDES):
    board = "Paper Mono" if header.startswith("PaperMono") else "EEGO A4"
    assert board in doc, f"{board} must stay named in the idle-parking note"

print("Panel idle capability: PASS")
