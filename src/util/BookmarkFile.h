#pragma once
#include <cstdint>
#include <string>
#include <vector>

#include "../BookmarkEntry.h"

// Per-book bookmark persistence. Takes the book's path; bookmark-file path
// derivation (BookmarkUtil) and directory creation are hidden inside.
namespace BookmarkFile {

// Loads the bookmarks for bookPath. The vector is cleared first; a missing or
// empty bookmark file yields an empty list and returns false.
// Sync bookkeeping stored beside the bookmarks.
struct DeletionScope {
  std::string account;            // account and document these deletions belong to
  std::vector<uint64_t> deleted;  // sync ids removed before the scope changed
};

struct SyncState {
  std::vector<uint64_t> deleted;       // sync ids of removed bookmarks the server has not been told about
  std::string account;                 // account the synced flags and deletions belong to
  std::vector<DeletionScope> pending;  // deletions retained for other accounts or documents
};

bool load(const std::string& bookPath, std::vector<BookmarkEntry>& bookmarks, SyncState* state = nullptr);

// Saves the bookmarks for bookPath, creating the bookmarks directory as needed.
// Once the book has been synced, a bookmark missing from the list is recorded as a pending deletion.
bool save(const std::string& bookPath, const std::vector<BookmarkEntry>& bookmarks);

// Saves the list a sync with account produced and clears the active scope's pending deletions.
// Deletion scopes for other accounts or documents remain queued.
bool saveSynced(const std::string& bookPath, const std::vector<BookmarkEntry>& bookmarks, const std::string& account,
                const std::vector<DeletionScope>& pending = {});

}  // namespace BookmarkFile
