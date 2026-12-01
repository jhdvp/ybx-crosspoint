from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
awdl = (ROOT / "vendor/esp32drop/src/awdl/port/awdl_port_esp32.cpp").read_text()
assert "esp_fill_random(g_awdl_mac, sizeof(g_awdl_mac))" in awdl
assert "esp_wifi_get_mac(WIFI_IF_AP, g_awdl_mac)" not in awdl
assert "(g_awdl_mac[0] | 0x02) & 0xfe" in awdl

port = (ROOT / "vendor/esp32drop/src/airdrop/port/ad_port_esp32.cpp").read_text()
assert "AD_MDNS_REPLY_INTERVAL_MS = 50" in port
assert "else if (!ad_mdns_reply_due())" in port
assert "g_resp_err++;" in port
print("AirDrop port privacy and reply-budget contracts passed")
