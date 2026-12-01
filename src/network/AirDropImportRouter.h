#pragma once

enum class AirDropFileKind { Book, SleepImage, Unsupported };

struct AirDropImportPaths {
  char destination[320];
  char staging[320];
};

bool airdropClassifyFile(const char* name, AirDropFileKind& kind);
bool airdropBuildImportPaths(const char* name, unsigned collision, AirDropImportPaths& paths);
