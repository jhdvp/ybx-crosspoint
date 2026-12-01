from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
source = (ROOT / "src/activities/network/AirDropActivity.cpp").read_text()
assert "lastTransferActivity = accept ? millis() : 0" in source
assert "if (stats.rx_active || ad_upload_pending())" in source
assert "millis() - lastTransferActivity >= 30000" in source
timeout = source.split("millis() - lastTransferActivity >= 30000", 1)[1].split("recordDiagnostics", 1)[0]
assert "state = State::Waiting;" in timeout
assert "lastTransferActivity = 0;" in timeout
print("AirDrop abandoned-transfer timeout contract passed")
