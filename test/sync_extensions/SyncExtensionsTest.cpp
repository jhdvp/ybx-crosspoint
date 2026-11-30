#include <ArduinoJson.h>
#include <HalMemory.h>
#include <HalStorage.h>
#include <KOReaderCredentialStore.h>
#include <KOReaderDocumentId.h>
#include <KOReaderSyncClient.h>
#include <TrustedTime.h>

#include <cassert>
#include <cstdio>
#include <string>
#include <vector>

#include "sync/BookmarkSync.h"
#include "sync/ReadingSessionLog.h"
#include "sync/SyncEngine.h"
#include "sync/SyncRequest.h"
#include "util/BookmarkFile.h"
#include "util/BookmarkUtil.h"
#include "util/YbxKosync.h"

// The KOSync progress client and document ids are replaced by fakes: the engine's sequencing is under test.
std::vector<std::string> progressFetches;
bool primaryProgressMissing = false;
int KOReaderSyncClient::lastHttpCode = 0;
KOReaderSyncClient::Error KOReaderSyncClient::getProgress(const std::string& documentHash, KOReaderProgress& out) {
  progressFetches.push_back(documentHash);
  const bool primary = documentHash == "filename-id";
  if (primary && primaryProgressMissing) return NOT_FOUND;
  out.progress = primary ? "/primary" : "/alternate";
  return OK;
}
KOReaderSyncClient::Error KOReaderSyncClient::updateProgress(const KOReaderProgress&) { return OK; }
std::string KOReaderDocumentId::calculate(const std::string&) { return "binary-id"; }
std::string KOReaderDocumentId::calculateFromFilename(const std::string&) { return "filename-id"; }

// Clipping sync has its own focused suite; keep this engine test isolated from SD/TLS clipping state.
namespace clippingSync {
bool run(const std::string&, const std::string&) { return true; }
}  // namespace clippingSync

namespace {
constexpr const char* book = "/book.epub";
const std::string document(32, 'a');
std::vector<std::string> uploads;

std::string hexId(const std::string& xpath) {
  char hex[BookmarkUtil::SYNC_ID_HEX_SIZE];
  BookmarkUtil::formatSyncId(BookmarkUtil::syncId(xpath), hex);
  return hex;
}

BookmarkEntry bookmark(const std::string& xpath, const bool synced) {
  BookmarkEntry entry;
  entry.xpath = xpath;
  entry.percentage = 0.5f;
  entry.summary = "summary";
  entry.synced = synced;
  return entry;
}

void resetSyncState() {
  fake::reset();
  syncCredentials.username = "reader";
  syncCredentials.password = "pass";
  syncCredentials.baseUrl = "https://sync.test";
  syncCredentials.serverType = KOReaderServerType::CROSSPOINT;
  syncCredentials.enabled = true;
  syncCredentials.customHeaders.clear();
  ybxkosync::testEnabled = true;
  ybxkosync::testActive = true;
  ybxkosync::testNativeAccount = true;
}

size_t acceptedCount(const std::string& body) {
  JsonDocument doc;
  deserializeJson(doc, body);
  return doc["items"].size();
}

void localDeletionIsRemembered() {
  resetSyncState();
  // Never synced: nothing to tell a server.
  assert(BookmarkFile::save(book, {bookmark("/unsynced", false)}));
  assert(BookmarkFile::save(book, {}));
  BookmarkFile::SyncState none;
  std::vector<BookmarkEntry> empty;
  BookmarkFile::load(book, empty, &none);
  assert(none.deleted.empty());

  // A renamed bookmark is saved without its synced flag; deleting it must still reach the server.
  assert(BookmarkFile::saveSynced(book, {bookmark("/kept", true), bookmark("/removed", true)}, "reader@server"));
  assert(BookmarkFile::save(book, {bookmark("/kept", true), bookmark("/removed", false)}));
  assert(BookmarkFile::save(book, {bookmark("/kept", true)}));

  std::vector<BookmarkEntry> bookmarks;
  BookmarkFile::SyncState state;
  assert(BookmarkFile::load(book, bookmarks, &state));
  assert(bookmarks.size() == 1 && bookmarks[0].synced);
  assert(state.deleted.size() == 1 && state.deleted[0] == BookmarkUtil::syncId("/removed"));
}

void bookmarksMerge() {
  resetSyncState();
  uploads.clear();
  const std::string account = SyncRequest::account() + "#" + document;
  BookmarkEntry renamed = bookmark("/renamed-there", true);
  renamed.name = "old name";
  assert(
      BookmarkFile::saveSynced(book, {bookmark("/gone-here", true), bookmark("/gone-there", true), renamed}, account));
  BookmarkEntry added = bookmark("/new-here", false);
  added.name = "mine";
  added.visibleTextOffset = 77;
  added.hasVisibleTextOffset = true;
  assert(BookmarkFile::save(book, {added, bookmark("/gone-there", true), renamed}));

  fake::server = [](const std::string& method, const std::string& url, const std::string& body) -> std::string {
    assert(url.find("/api/v1/bookmarks/" + document) != std::string::npos);
    if (method == "PUT") {
      uploads.push_back(body);
      return "{\"accepted\":" + std::to_string(acceptedCount(body)) + "}";
    }
    if (url.find("cursor=0") != std::string::npos) {
      return "{\"sync_version\":2,\"cursor\":5,\"more\":true,\"items\":[{\"id\":\"" + hexId("/new-there") +
             "\",\"xpath\":\"/new-there\",\"percentage\":0.25,\"summary\":\" far  away \",\"si\":3,\"pc\":9,\"pp\":2,"
             "\"name\":\"theirs\",\"vo\":1234,\"deleted\":0},{\"id\":\"" +
             hexId("/renamed-there") +
             "\",\"xpath\":\"/renamed-there\",\"percentage\":0.5,\"name\":\"new name\","
             "\"deleted\":0},{\"id\":\"" +
             hexId("/other") + "\",\"xpath\":\"/mismatch\",\"percentage\":0.1,\"deleted\":0}]}";
    }
    assert(url.find("cursor=5") != std::string::npos);
    return "{\"cursor\":9,\"more\":false,\"items\":[{\"id\":\"" + hexId("/gone-there") + "\",\"deleted\":1}]}";
  };

  SyncRequest sync;
  assert(sync.ready());
  assert(bookmarkSync::run(sync, book, document));

  // The local deletion is uploaded before the new bookmark.
  assert(uploads.size() == 2);
  assert(uploads[0] == "{\"items\":[{\"id\":\"" + hexId("/gone-here") + "\",\"deleted\":1}]}");
  assert(uploads[1].find("\"xpath\":\"/new-here\"") != std::string::npos);
  assert(uploads[1].find("\"name\":\"mine\",\"vo\":77") != std::string::npos);
  assert(uploads[1].find("/gone-there") == std::string::npos);

  std::vector<BookmarkEntry> bookmarks;
  BookmarkFile::SyncState state;
  assert(BookmarkFile::load(book, bookmarks, &state));
  assert(state.deleted.empty() && state.account == account);
  assert(bookmarks.size() == 3);
  assert(bookmarks[0].xpath == "/new-there" && bookmarks[0].synced && bookmarks[0].summary == "far away");
  assert(bookmarks[0].computedSpineIndex == 3 && bookmarks[0].computedChapterProgress == 2);
  assert(bookmarks[0].name == "theirs" && bookmarks[0].hasVisibleTextOffset && bookmarks[0].visibleTextOffset == 1234);
  assert(bookmarks[1].xpath == "/new-here" && bookmarks[1].synced && bookmarks[1].name == "mine");
  // A rename made on another device arrives; a server item without a name would leave it alone.
  assert(bookmarks[2].xpath == "/renamed-there" && bookmarks[2].name == "new name");

  // A second sync has nothing left to upload.
  uploads.clear();
  fake::server = [](const std::string& method, const std::string&, const std::string&) -> std::string {
    assert(method == "GET");
    return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
  };
  assert(bookmarkSync::run(sync, book, document));

  // Another account has none of these bookmarks, so all of them are uploaded again.
  syncCredentials.username = "other";
  fake::server = [](const std::string& method, const std::string&, const std::string& body) -> std::string {
    if (method == "GET") return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
    uploads.push_back(body);
    return "{\"accepted\":" + std::to_string(acceptedCount(body)) + "}";
  };
  assert(bookmarkSync::run(sync, book, document));
  assert(uploads.size() == 1 && acceptedCount(uploads[0]) == 3);
  syncCredentials.username = "reader";
}

void documentChangeRetainsPendingDeletions() {
  resetSyncState();
  const std::string firstDocument(32, 'a');
  const std::string secondDocument(32, 'b');
  const std::string firstAccount = SyncRequest::account() + "#" + firstDocument;
  assert(BookmarkFile::saveSynced(book, {bookmark("/kept", true), bookmark("/removed", true)}, firstAccount));
  assert(BookmarkFile::save(book, {bookmark("/kept", true)}));

  uploads.clear();
  fake::server = [](const std::string& method, const std::string&, const std::string& body) -> std::string {
    if (method == "PUT") {
      uploads.push_back(body);
      return "{\"accepted\":" + std::to_string(acceptedCount(body)) + "}";
    }
    return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
  };
  SyncRequest sync;
  assert(bookmarkSync::run(sync, book, secondDocument));

  JsonDocument persisted;
  const auto& stored = fake::files[BookmarkUtil::getBookmarkPath(book)]->bytes;
  assert(!deserializeJson(persisted, std::string(stored.begin(), stored.end())));
  assert(persisted["pending"].size() == 1);
  assert(persisted["pending"][0]["acct"].as<std::string>() == firstAccount);
  assert(persisted["pending"][0]["del"][0].as<std::string>() == hexId("/removed"));

  uploads.clear();
  assert(bookmarkSync::run(sync, book, firstDocument));
  assert(uploads.size() == 2);
  assert(uploads[0] == "{\"items\":[{\"id\":\"" + hexId("/removed") + "\",\"deleted\":1}]}");
  assert(uploads[1].find("\"xpath\":\"/kept\"") != std::string::npos);

  BookmarkFile::SyncState state;
  std::vector<BookmarkEntry> bookmarks;
  assert(BookmarkFile::load(book, bookmarks, &state));
  assert(state.deleted.empty());
  assert(state.pending.empty());
}

void legacyAccountScopeMigratesAndUploadsDeletion() {
  resetSyncState();
  const std::string legacyAccount = syncCredentials.username + "@" + syncCredentials.baseUrl + "#" + document;
  const std::string otherAccount = "other@" + syncCredentials.baseUrl + "#" + document;
  const std::string otherDocument(32, 'b');
  const std::string otherDocumentAccount =
      syncCredentials.username + "@" + syncCredentials.baseUrl + "#" + otherDocument;
  const uint64_t otherAccountDeletion = BookmarkUtil::syncId("/other-account");
  const uint64_t otherDocumentDeletion = BookmarkUtil::syncId("/other-document");
  const std::vector<BookmarkFile::DeletionScope> pending = {
      {otherAccount, {otherAccountDeletion}},
      {otherDocumentAccount, {otherDocumentDeletion}},
  };
  assert(BookmarkFile::saveSynced(book, {bookmark("/kept", true), bookmark("/removed", true)}, legacyAccount, pending));
  assert(BookmarkFile::save(book, {bookmark("/kept", true)}));

  uploads.clear();
  fake::server = [](const std::string& method, const std::string&, const std::string& body) -> std::string {
    if (method == "PUT") {
      uploads.push_back(body);
      return "{\"accepted\":" + std::to_string(acceptedCount(body)) + "}";
    }
    return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
  };
  SyncRequest sync;
  assert(sync.ready());
  assert(bookmarkSync::run(sync, book, document));

  assert(uploads.size() == 1);
  assert(uploads[0] == "{\"items\":[{\"id\":\"" + hexId("/removed") + "\",\"deleted\":1}]}");

  std::vector<BookmarkEntry> bookmarks;
  BookmarkFile::SyncState state;
  assert(BookmarkFile::load(book, bookmarks, &state));
  assert(state.account == SyncRequest::account() + "#" + document);
  assert(state.deleted.empty());
  assert(state.pending.size() == 2);
  assert(state.pending[0].account == otherAccount);
  assert(state.pending[0].deleted == std::vector<uint64_t>{otherAccountDeletion});
  assert(state.pending[1].account == otherDocumentAccount);
  assert(state.pending[1].deleted == std::vector<uint64_t>{otherDocumentDeletion});
}

void legacyAccountScopeMismatchRemainsPending() {
  const std::vector<std::string> legacyAccounts = {
      "other@https://sync.test#" + document,
      "reader@https://other.test#" + document,
      "reader@https://sync.test#" + std::string(32, 'b'),
  };
  for (const std::string& legacyAccount : legacyAccounts) {
    resetSyncState();
    assert(BookmarkFile::saveSynced(book, {bookmark("/kept", true), bookmark("/removed", true)}, legacyAccount));
    assert(BookmarkFile::save(book, {bookmark("/kept", true)}));

    uploads.clear();
    fake::server = [](const std::string& method, const std::string&, const std::string& body) -> std::string {
      if (method == "PUT") {
        uploads.push_back(body);
        return "{\"accepted\":" + std::to_string(acceptedCount(body)) + "}";
      }
      return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
    };
    SyncRequest sync;
    assert(bookmarkSync::run(sync, book, document));

    assert(uploads.size() == 1);
    assert(uploads[0].find("\"xpath\":\"/kept\"") != std::string::npos);
    assert(uploads[0].find("\"deleted\"") == std::string::npos);

    std::vector<BookmarkEntry> bookmarks;
    BookmarkFile::SyncState state;
    assert(BookmarkFile::load(book, bookmarks, &state));
    assert(state.account == SyncRequest::account() + "#" + document);
    assert(state.deleted.empty());
    assert(state.pending.size() == 1);
    assert(state.pending[0].account == legacyAccount);
    assert(state.pending[0].deleted == std::vector<uint64_t>{BookmarkUtil::syncId("/removed")});
  }
}

void accountIdentityTracksPairingChanges() {
  resetSyncState();
  const std::string first = SyncRequest::account();
  syncCredentials.password = "rotated-reader-key";
  const std::string second = SyncRequest::account();
  assert(first != second);
  assert(first.find("rotated-reader-key") == std::string::npos);
  assert(second.find("rotated-reader-key") == std::string::npos);
}

void pairingChangeResetsBookmarkSyncState() {
  resetSyncState();
  syncCredentials.password = "reader-key-one";
  const std::string firstAccount = SyncRequest::account() + "#" + document;
  assert(BookmarkFile::saveSynced(book, {bookmark("/paired", true)}, firstAccount));

  syncCredentials.password = "reader-key-two";
  uploads.clear();
  fake::server = [](const std::string& method, const std::string&, const std::string& body) -> std::string {
    if (method == "PUT") {
      uploads.push_back(body);
      return "{\"accepted\":" + std::to_string(acceptedCount(body)) + "}";
    }
    return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
  };
  SyncRequest sync;
  assert(bookmarkSync::run(sync, book, document));
  assert(uploads.size() == 1);
  assert(uploads[0].find("\"xpath\":\"/paired\"") != std::string::npos);
}

void pairingChangeResetsReadingSessionOffset() {
  resetSyncState();
  syncCredentials.password = "reader-key-one";
  assert(readingSessionLog::append(document, book, "Paired", 1700000000, 600, 0, 0));
  int requests = 0;
  fake::server = [&](const std::string& method, const std::string&, const std::string&) -> std::string {
    assert(method == "PUT");
    ++requests;
    return "{\"accepted_session_ids\":[\"1700000000-a0a1a2a3a4a5\"]}";
  };
  SyncRequest sync;
  assert(readingSessionLog::upload(sync));
  assert(requests == 1);

  syncCredentials.password = "reader-key-two";
  assert(readingSessionLog::upload(sync));
  assert(requests == 2);
}

void nativeOptOutStopsAllNetworkIo() {
  resetSyncState();
  syncCredentials.enabled = false;  // Sync Clippings off; progress sync is the remaining path.
  ybxkosync::testEnabled = false;
  ybxkosync::testActive = false;
  ybxkosync::testNativeAccount = true;
  int requests = 0;
  fake::server = [&](const std::string&, const std::string&, const std::string&) -> std::string {
    ++requests;
    return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
  };

  assert(!syncEngine::syncAllowed());
  assert(syncEngine::pull(book, false).documentHash.empty());
  assert(requests == 0);

  // A hand-configured server remains usable while the native YBX switch is off.
  ybxkosync::testNativeAccount = false;
  assert(!syncEngine::pull(book, false).documentHash.empty());
  assert(requests > 0);
}

void bookmarkFileSizeBoundaryIsExact() {
  resetSyncState();
  BookmarkEntry entry = bookmark("/boundary", true);
  entry.summary.clear();
  const std::string account = SyncRequest::account() + "#" + std::string(32, 'c');
  assert(BookmarkFile::saveSynced(book, {entry}, account));
  const auto path = BookmarkUtil::getBookmarkPath(book);
  const size_t emptySummaryBytes = fake::files[path]->bytes.size();

  for (const size_t target : {size_t{49999}, size_t{50000}}) {
    assert(target > emptySummaryBytes);
    entry.summary.assign(target - emptySummaryBytes, 'x');
    assert(BookmarkFile::saveSynced(book, {entry}, account));
    assert(fake::files[path]->bytes.size() == target);
    std::vector<BookmarkEntry> loaded;
    assert(BookmarkFile::load(book, loaded));
    assert(loaded.size() == 1 && loaded[0].summary.size() == entry.summary.size());
  }

  const std::vector<uint8_t> previous = fake::files[path]->bytes;
  entry.summary.assign(50001 - emptySummaryBytes, 'x');
  assert(!BookmarkFile::saveSynced(book, {entry}, account));
  assert(fake::files[path]->bytes == previous);
}

void invalidLinesConsumeTheScanBudget() {
  resetSyncState();
  assert(readingSessionLog::append(document, book, "Valid", 1700000000, 600, 0, 0));
  auto& bytes = fake::files["/.crosspoint/reading_sessions.jsonl"]->bytes;
  std::string invalid(250 * 9, 'x');
  for (size_t i = 0; i < 250; ++i) invalid[i * 9 + 8] = '\n';
  bytes.insert(bytes.begin(), invalid.begin(), invalid.end());

  int requests = 0;
  fake::server = [&](const std::string& method, const std::string&, const std::string&) -> std::string {
    assert(method == "PUT");
    ++requests;
    return "{\"accepted_session_ids\":[\"1700000000-a0a1a2a3a4a5\"]}";
  };
  SyncRequest sync;
  assert(readingSessionLog::upload(sync));
  assert(requests == 0);

  JsonDocument offset;
  const auto& offsetBytes = fake::files["/.crosspoint/reading_sessions_sync.json"]->bytes;
  assert(!deserializeJson(offset, std::string(offsetBytes.begin(), offsetBytes.end())));
  assert(offset["offset"].as<size_t>() == 200 * 9);

  assert(readingSessionLog::upload(sync));
  assert(requests == 1);
}

void engineGatesEveryUpload() {
  resetSyncState();
  assert(BookmarkFile::save(book, {bookmark("/local", false)}));
  assert(readingSessionLog::append(document, book, "A \"quoted\" title", 1700000000, 600, 0, 0));
  syncCredentials.enabled = false;  // Sync Clippings off
  progressFetches.clear();

  // A server without the extensions is probed, receives nothing else, and still syncs progress.
  int requests = 0;
  fake::server = [&](const std::string& method, const std::string&, const std::string&) -> std::string {
    assert(method == "GET");
    ++requests;
    return "{\"items\":[]}";
  };
  syncEngine::Pull pull = syncEngine::pull(book, false);
  assert(requests == 1 && pull.extensionsSynced);
  assert(pull.documentHash == "filename-id" && pull.result == KOReaderSyncClient::OK);
  assert(pull.remote.progress == "/primary" && !pull.alternate);

  // A plain KOSync server gets the standard progress request and no extension request at all.
  syncCredentials.serverType = KOReaderServerType::KOSYNC;
  progressFetches.clear();
  pull = syncEngine::pull(book, false);
  assert(requests == 1);
  assert(progressFetches == std::vector<std::string>{"filename-id"} && pull.remote.progress == "/primary");
  syncCredentials.serverType = KOReaderServerType::CROSSPOINT;

  // Smart sync adopts the record stored under the other document id when the primary has none.
  primaryProgressMissing = true;
  pull = syncEngine::pull(book, true);
  assert(pull.result == KOReaderSyncClient::OK && pull.remote.progress == "/alternate" && !pull.alternate);
  primaryProgressMissing = false;
  pull = syncEngine::pull(book, true);
  assert(pull.remote.progress == "/primary" && pull.alternate && pull.alternate->progress == "/alternate");

  // A supporting server receives the bookmark and the session.
  uploads.clear();
  fake::server = [](const std::string& method, const std::string& url, const std::string& body) -> std::string {
    if (method == "GET") return "{\"sync_version\":2,\"cursor\":0,\"more\":false,\"items\":[]}";
    uploads.push_back(url);
    if (url.find("/stats/sessions") != std::string::npos) {
      return "{\"accepted_session_ids\":[\"1700000000-a0a1a2a3a4a5\"]}";
    }
    return "{\"accepted\":" + std::to_string(acceptedCount(body)) + "}";
  };
  assert(syncEngine::pull(book, false).extensionsSynced);
  assert(uploads.size() == 2);
  assert(uploads[0].find("/api/v1/bookmarks/") != std::string::npos);
  assert(uploads[1].find("/api/v1/stats/sessions") != std::string::npos);
  syncCredentials.enabled = true;
}

void sessionsUploadOnce() {
  resetSyncState();
  uploads.clear();
  bool acknowledge = false;
  fake::server = [&](const std::string& method, const std::string& url, const std::string& body) -> std::string {
    assert(method == "PUT" && url == "https://sync.test/api/v1/stats/sessions");
    uploads.push_back(body);
    if (!acknowledge) return "{\"until\":1}";
    JsonDocument request;
    deserializeJson(request, body);
    JsonDocument response;
    for (JsonObjectConst item : request["items"].as<JsonArrayConst>()) {
      response["accepted_session_ids"].add(item["session_id"].as<std::string>());
    }
    std::string json;
    serializeJson(response, json);
    return json;
  };

  assert(!readingSessionLog::append("not-a-document", book, "Title", 1700000000, 60, 0, 10));
  assert(readingSessionLog::append(document, book, "A \"quoted\" title", 1700000000, 600, 100, 250));
  assert(readingSessionLog::append(document, book, "A \"quoted\" title", fake::now + 3600, 600, 250,
                                   300));  // wrong clock: kept, not uploaded
  for (int i = 1; i <= 21; ++i)
    assert(readingSessionLog::append(document, book, "A \"quoted\" title", 1700000000 + i * 1000, 30, 0, 0));

  // Path and title are stored escaped, and a path too long for one line is left out.
  const auto& log = fake::files["/.crosspoint/reading_sessions.jsonl"]->bytes;
  const std::string stored(log.begin(), log.end());
  assert(stored.find("\"title\":\"A \\\"quoted\\\" title\",\"path\":\"/book.epub\"}\n") != std::string::npos);
  assert(readingSessionLog::append(document, std::string(600, 'p'), "Long", 1700050000, 30, 0, 0));
  const std::string grown(log.begin(), log.end());
  assert(grown.find("\"title\":\"Long\"}\n") != std::string::npos && grown.find("ppp") == std::string::npos);

  SyncRequest sync;
  // A server that does not list the stored ids leaves everything queued.
  assert(!readingSessionLog::upload(sync));
  assert(uploads.size() == 1);

  uploads.clear();
  acknowledge = true;
  assert(readingSessionLog::upload(sync));
  assert(uploads.size() == 2);
  JsonDocument first;
  deserializeJson(first, uploads[0]);
  assert(first["device_id"] == "crosspoint-reader" && first["items"].size() == 19);
  assert(first["items"][0]["session_id"] == "1700000000-a0a1a2a3a4a5");
  assert(first["items"][0]["document"] == document);
  assert(uploads[0].find("title") == std::string::npos && uploads[0].find("/book.epub") == std::string::npos);
  assert(first["items"][0]["started_at"] == 1700000000 && first["items"][0]["ended_at"] == 1700000600);
  assert(first["items"][0]["seconds"] == 600 && first["items"][0]["utc_offset_minutes"].is<int>());
  assert(acceptedCount(uploads[1]) == 4);

  uploads.clear();
  assert(readingSessionLog::upload(sync));
  assert(uploads.empty());

  // Only sessions added since the last upload are sent.
  assert(readingSessionLog::append(document, book, "A \"quoted\" title", 1700100000, 45, 0, 0));
  assert(readingSessionLog::upload(sync));
  assert(uploads.size() == 1 && acceptedCount(uploads[0]) == 1);

  // A power cut left an unfinished line. The next session starts on its own line and is uploaded.
  auto& bytes = fake::files["/.crosspoint/reading_sessions.jsonl"]->bytes;
  const char cut[] = "{\"doc\":\"";
  bytes.insert(bytes.end(), cut, cut + sizeof(cut) - 1);
  assert(readingSessionLog::append(document, book, "After the cut", 1700200000, 45, 0, 0));
  uploads.clear();
  assert(readingSessionLog::upload(sync));
  assert(uploads.size() == 1 && acceptedCount(uploads[0]) == 1);

  // An unfinished last line is not uploaded, and the upload position stays in front of it.
  bytes.insert(bytes.end(), cut, cut + sizeof(cut) - 1);
  uploads.clear();
  assert(readingSessionLog::upload(sync));
  assert(uploads.empty());
  assert(readingSessionLog::append(document, book, "After the cut", 1700300000, 45, 0, 0));
  assert(readingSessionLog::upload(sync));
  assert(uploads.size() == 1 && acceptedCount(uploads[0]) == 1);
}

void summaryIsCutOnCharacterBoundary() {
  // 71 ASCII bytes and a two-byte character: a cut at 72 bytes would split it.
  assert(BookmarkUtil::sanitizeBookmarkSummary(std::string(71, 'a') + "\xC3\xA9").size() == 71);
  assert(BookmarkUtil::sanitizeBookmarkSummary(std::string(70, 'a') + "\xC3\xA9").size() == 72);
}
}  // namespace

int main() {
  fake::syncHeap = 100000;  // room for the heap transfer buffer and TLS
  localDeletionIsRemembered();
  bookmarksMerge();
  documentChangeRetainsPendingDeletions();
  legacyAccountScopeMigratesAndUploadsDeletion();
  legacyAccountScopeMismatchRemainsPending();
  accountIdentityTracksPairingChanges();
  pairingChangeResetsBookmarkSyncState();
  pairingChangeResetsReadingSessionOffset();
  nativeOptOutStopsAllNetworkIo();
  bookmarkFileSizeBoundaryIsExact();
  invalidLinesConsumeTheScanBudget();
  engineGatesEveryUpload();
  sessionsUploadOnce();
  summaryIsCutOnCharacterBoundary();
  puts("Sync extension tests passed");
}
