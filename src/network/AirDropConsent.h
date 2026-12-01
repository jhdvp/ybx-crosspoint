#pragma once

#if defined(CROSSPOINT_AIRDROP) && CROSSPOINT_AIRDROP
#include "airdrop/core/ad_ask.h"

bool airdropValidateRequest(const AdAskInfo& request);
bool airdropManifestMatches(const AdAskInfo& request, uint32_t index, const char* name, uint32_t size);
#endif
