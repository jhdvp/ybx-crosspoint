#pragma once

#ifndef CROSSPOINT_AIRDROP
#define CROSSPOINT_AIRDROP 0
#endif

#if CROSSPOINT_AIRDROP
#if !defined(CONFIG_IDF_TARGET_ESP32S3)
#error "AirDrop requires ESP32-S3"
#endif
#if !(FREEINK_DEVICE_X4PRO || FREEINK_DEVICE_X4CLASSIC)
#error "AirDrop requires X4 Pro or X4C"
#endif
#if !FREEINK_CAP_USB_MSC
#error "AirDrop requires USB MSC"
#endif
#if !defined(BOARD_HAS_PSRAM) || !BOARD_HAS_PSRAM
#error "AirDrop requires PSRAM"
#endif
#endif
