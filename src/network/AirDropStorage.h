#pragma once

#include <HalStorage.h>

#include <cstdint>

#include "network/AirDropImportRouter.h"

bool airdropIsStaleStagingName(const char* name);
void airdropCleanupStale(const char* root);
bool airdropFormatPreflight(const char* name, const char* path);
bool airdropSelectImportPaths(const char* name, AirDropImportPaths& paths, AirDropFileKind& kind);
bool airdropCommitStaged(const AirDropImportPaths& paths, HalFile& output, uint32_t expectedSize);
