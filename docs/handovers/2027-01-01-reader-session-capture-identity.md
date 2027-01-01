# Preserve capture-time reader.session identity (design HOLD)

Scope: source-only design for YBX firmware fork `ybx/main-20261112`
`5fd5fed40eb00c93250b6f9983d83360dcc17934`, plugin
`jhdvp/ybx-crosspoint-plugin` `93abf61cbb9b7c183a6133309b926fca85cabdbf`,
XTApp `8e515273f41666e430aa37555536362b752f6ded`, and server
`jhdvp/xteink-yandex-books` `cba10e4abcd32a0ee2b8e9b00486dc654dd7c4eb`.
No firmware change, runtime authorization, release, migration, provider
transport, reading-time credit or actual device test is proposed here.
This is independent of the reading-history/clippings archive PR #29, the
generated XTApp stock position fixes #23–25 and server #480–485.

## Observed contract defects

1. **Crash checkpoint copy identity is mutable.** `ReaderSessionJournal.h`
   `Record` / CPRS1 retains firmware event ID, epoch, duration, progress and
   book path, but no binary copy identity. `ReaderActivity.cpp`
   `checkpointReaderSession` (153–184) and `flushReaderSession` (190–250)
   write only those facts. `ReaderSessionJournal.cpp` `queueEvent` (73–97)
   computes the binary partial-MD5 from that path when it later runs; if the
   book was replaced at the same path, an old event can acquire a different
   copy identity. If the file is absent, current code reports success and
   permits checkpoint deletion. Original copy is not reconstructible from
   CPRS1. An existing accepted event can conflict on retry; an unaccepted
   event can acquire the wrong raw copy. Neither outcome is a safe time
   receipt. This is a source finding, not a reported physical incident.

2. **Queued hint is mutable across attempts.** `PluginEvents.cpp` `emit`
   (201–305) freezes the event vars and ID into the outbox line, but
   `deliverLine` (428–441) reloads the current book sidecar. The YBX
   plugin's `device.json` sends `{meta.book_id}`. The server's
   `measured_ingress35.measurement` includes the validated hint in its
   immutable Measure; missing exact placeholder becomes null (#480),
   while changing a previously recorded nonempty hint is a conflict
   (#413/#480). A sidecar edit between send and retry therefore changes
   the measured evidence under the same event ID. The server may reject
   with 409; ordinary firmware FIFO retains non-2xx at head. Do not ignore
   a different hint in the server or claim the old attempt was not stored.

3. **Zone is not identified by current plugin contract.** The event fields
   in `docs/plugin-events.md` and both YBX manifests have no original zone
   field. `Timezones.cpp` has grouped display labels and POSIX rules,
   fixed offsets, legacy offset migration, and forced DST modes; a group
   such as Berlin/Paris/Madrid/Rome is not a unique IANA identifier.
   `ReadingSessionLog.cpp` calculates a UTC offset at append using the
   then-current setting, for a different CrossPoint Sync history protocol.
   That is not proof of an original IANA zone for YBX; neither a current
   timezone nor a historical offset may be substituted for an old session.
   Server `measured_source` v1 can retain a supplied original IANA name and
   edition, but both must stay unknown until legitimately captured.

4. **Compact timestamps are not trusted wall bounds.**
   `ReaderSession.cpp` `estimatedStartEpoch` subtracts accumulated counted
   seconds from a later known epoch (SNTP may arrive mid-session).
   `addInterval` sums separate page dwells with a 1800-second cap;
   `pause` / covered screens omit gaps. `ReaderSessionJournal.cpp`
   computes end_time as start_epoch + duration_seconds, not actual last
   trusted wall time (documented compact end). A known positive epoch
   does not establish a continuous wall interval or its original calendar
   boundaries. Clock jump, clock acquisition after unknown dwell, long
   capped dwell, pause, cross-midnight activity and timezone changes
   can make the compact interval inaccurate. Preserve the supplied
   compact fields as legacy evidence, separately retain true observed
   wall bounds and monotonic active-sum/clock-quality when available;
   never fill gaps, squeeze active dwell into fabricated wall times,
   infer historic dates or call the compressed interval a verified
   original wall span. Uncertain/discontinuous or multiple-date
   intervals stay blocked from dated measured accounting until a
   separately qualified capture contract represents them.

5. **Current enqueue/recovery can return success without retention.**
   `PluginEvents.cpp` `emit` returns true when no subscriber, when the
   1024-byte line limit is exceeded, and when all per-plugin
   `require_meta` filters skip the event. `ReaderSessionJournal.cpp`
   `queueEvent` also returns true when the source book is missing;
   `recoverPending` discards if no subscriber. CPRS1 `load=false` can
   mean absent, unreadable, corrupt or incompatible—not an empty
   checkpoint. Delivery drops malformed JSON or missing handlers;
   drain deletes an existing queue if the loaded manifest has no
   handlers. The 4 KiB drop-oldest cap and tail repair can lose records.
   These ordinary legacy behaviors cannot count as a measured durable
   append or local receipt. A new measured envelope needs explicit
   accepted/blocked/absent/error outcomes and a new durable retention
   policy, not a boolean success wrapper.

6. **Separate short-session threshold.** Firmware `ReaderSession.h`
   `MIN_SESSION_SECONDS=5` and documentation allow 5–9s events, while
   server V35 `measurement` and core DDL require >=10 seconds.
   In capture mode (currently not authorized for production), a dated
   5–9s session is refused before normal position handling; firmware
   `deliverLine` returns false for non-2xx and ordinary FIFO stops
   (see `PluginEventQueue.h`). Disabled/retain capture returns before
   measurement and old position handling treats it as position-only.
   The generated XTApp native drain is different: receipt-pinned Legacy
   and Studio `sync_reader_events` requires `start > 0` and `duration >= 10`.
   Its #25 overlay protects the observed queue snapshot/owner/token but
   leaves those pre-send conditions and current file-to-book lookup intact.
   If a short row appears in `reader-events.jsonl`, it is skipped before
   any POST and may be removed by a later acknowledged-prefix or ineligible-
   tail rewrite. This is a conditional source finding, not evidence that the
   physical XTApp producer emits such a row. Its ineligible cleanup is not
   a durable measured disposition. Do not equate it with the firmware
   plugin's retained 422 head. See [server #488](https://github.com/jhdvp/xteink-yandex-books/pull/488).
   This discrepancy requires an explicit compatibility/disposition decision
   **separate** from frozen identity. Do not lower existing acceptance
   thresholds, invent time, pad durations, drop, retry blindly, or return
   a positive time ACK for existing queued short sessions. Future measured
   eligibility and local observation history/position may be distinct;
   any wire response needs an explicitly reviewed contract for each outcome.

## Proposed additive path; no implementation until gates are agreed

- Establish a capture-time binding from the actual opened/reading copy,
  authenticated owner/device epoch if the host supplies it, and the
  original event ID **before the first counted dwell**. The wire binary
  partial-MD5 remains unchanged for existing protocol mapping, never the
  configured filename sync ID. It is not a full-copy witness:
  `lib/KOReaderSync/KOReaderDocumentId.cpp` reads sparse offsets, skips
  failed seeks and accepts short nonnegative reads; a same-size edit
  outside samples can keep the same digest, and partial reads can
  produce a misleading digest. Require an independently reviewed strong
  full-copy integrity witness over the actual opened file/stream and
  exact length (every byte, exact read completeness and stable
  file/handle identity). Bind that witness to the opened handle before
  first eligible dwell and verify it remains the same throughout the
  session/after interruption. A current path, size, partial digest, or
  re-opened replacement is insufficient. Capture-time full hashing,
  resources, immutable access and wire compatibility require their own
  proof; do not substitute a new wire hash or rehash during recovery.
  If unavailable or uncertain, retain an explicit unknown/blocked
  observation, not an accepted measured session. Freeze the verified
  binding before the first durable checkpoint or queue creation.
- Use an independently versioned additive checkpoint/outbox record or
  parallel namespace that cannot be overwritten by older firmware. Keep
  immutable id/copy/owner binding, observed wall bounds (or explicit
  unknown), monotonic active sum, compact legacy fields separately,
  progress, source edition and original zone only when known. Freeze the
  negotiated wire capability, exact manifest/handler identity and envelope
  schema/version at capture; bind these to the captured owner/device/epoch.
  Unknown capability is blocked, never automatically promoted by a newer
  manifest, server response, upgrade or rollback. A future limited capture
  trial must use a server-controlled, independently reviewed admission for
  the exact account/device/binding epoch and frozen producer capability.
  The existing server's `measured_time35: {oid, mode}` pin is global, and
  optional `measured_source` v1 fields do not select a qualified producer.
  Keep global capture off/retain until a narrow gate is implemented and
  qualified; unqualified clients retain ordinary position behavior without
  a measured ACK. The active checkpoint can
  extend interval duration only until its terminal event is durably sealed.
  Seal exact terminal payload bytes and identity before enqueue and before
  any possible network send; checked persistence/readback and qualified
  crash durability are required, not an unchecked flush or boolean return.
  Separate mutable progress/position handling. Today's firmware consumes
  any 2xx, while the server's `local_time` scope/status alone does not bind
  the immutable position payload or prove provider delivery. A new measured
  queue must consume only the correlated, negotiated durable disposition
  for the exact frozen event and handle a still-pending position separately.
  A lost ACK must retry the exact frozen measured payload/owner; no new
  event ID for a previously possibly accepted event. Token rotation is eligible only with independent
  proof of the same captured owner/device binding epoch and unchanged
  negotiated contract; absent proof, relink or owner change is HOLD.
  Do not assume a boot nonce makes event IDs unique: collision or ambiguous
  prior ownership/content is held without minting a replacement event ID.
- Snapshot only the allowlisted YBX metadata actually needed (optional
  valid book hint; edition only if independently bound to that copy). Do
  not persist whole generic sidecars, tokens, credentials or other plugin
  fields. Use an explicit unknown field state; never reload metadata under
  an old event ID. Generic plugin handler semantics and legacy YBX position
  compatibility are separate; a new measured envelope/capability must not
  be presumed accepted by old server or firmware.
- For timezone, capture only trusted explicitly selected original IANA
  identity at first counted dwell when the platform truly exposes it.
  Current grouped POSIX rule/offset can be retained as separate local
  diagnostic evidence if useful, not passed as IANA. Missing/unset zone,
  clock discontinuity, forced DST or ambiguous setting must remain
  unknown unless a separately reviewed capture contract proves it.
  Record actual wall and monotonic anchors only while qualified; do not
  backdate from later clock acquisition, join disjoint dwell into a
  fabricated continuous wall interval, or assign minutes to an original
  date from compact bounds. A cross-date/clock-jump observation remains
  blocked until accounting can consume proven per-window evidence without
  overlap or reconstruction.
- Treat CPRS1 and old outbox lines without frozen provenance as
  **unknown/blocked** in any new measured mode. Preserve exact original
  bytes and IDs for authorized reconciliation; no regeneration from
  current files, sidecars, timezone or account, no new positive ACK,
  deletion, discard or silent substitution. Do not let old ambiguous
  records force new observations to overwrite them. A durable bounded
  quarantine/retention and visible capacity/error policy is needed before
  introducing the new queue. The current 4 KiB outbox drops oldest under
  pressure and the single checkpoint can be overwritten by an older
  reader; new measured retention must explicitly preserve existing records
  through crash, full/read-only SD, upgrade and rollback or fail closed
  with recoverable evidence. Distinguish missing from corrupt/unreadable
  legacy checkpoints and explicitly reject success from no-subscriber,
  filtered-out, oversized, missing-book, malformed/no-handler and empty-
  manifest paths. Do not silently use the existing drop-oldest policy.
  A parallel new namespace does not protect old uncertain queues from an
  adverse rollback boot: older firmware can still re-read CPRS1, drop a
  queue or replay using current metadata. Require a reviewed rollback boot and egress execution fence whenever
  originals remain reachable by an older reader, **plus** independently
  verified protected exact copies before migration. Copies alone cannot
  prevent older firmware replaying with current metadata/credentials or
  dropping reachable originals. The only alternative to the execution fence
  is independently proving that the old queue is inaccessible/non-runnable
  while every original byte and ID remains preserved, without deletion or
  destructive relocation. No authorized deletion or destructive move here.
  Inventory journal live and `.pending` separately, queue canonical, `.bak`,
  `.pending` and any torn tail separately, including exact byte lengths and
  digests before upgrade/rollback. Do not select one as authoritative by
  filename or successful parse, do not trim uncertain tails or overwrite a
  conflicting generation, and preserve independently verified copies with
  recoverable custody under the rollback fence. Distinct ReadingSessionLog
  histories are separate local/CrossPoint Sync records, not YBX journal or
  outbox receipts; preserve them independently, never use them to synthesize
  a terminal event, deduplication witness or measured ACK.

No strictly additive small runtime patch is safe by itself: changing the
journal format without rollback fencing risks erasing a pending record;
only storing the hash at queue time still reconstructs a crash checkpoint;
only changing the manifest can change the payload of pre-upgrade queued
events with a lost ACK. A standalone serializer is not an implemented
retention or recovery contract. Keep this design HOLD until the producer,
queue, migration and receiver boundaries are reviewed together.

## Deterministic synthetic regression matrix

Use existing native host C++ suites in `test/reader_session_journal`,
`test/reader_session_delivery`, `test/plugin_event_queue` and companion
server pure measured-ingress tests; add actual shared serializer/drain
helpers to fixtures when implementation is approved. No provider/physical
reader required for these cases; physical SD/suspend and upgrade/rollback
qualification remain separate.

| Case | Expected observable result |
|---|---|
| Capture book A, checkpoint, simulated crash, replace same path with B (same byte size) | New format retains frozen A identity or blocks if unproven; old CPRS1 remains unchanged, no B receipt |
| Captured copy unavailable, deleted, moved or changed during reading | No recomputation from replacement path, no fabricated ACK; preserved blocked original record and explicit state |
| Captured hint A, queue, lost local ACK, sidecar changed to B or removed | Retry exact frozen hint A, copy and event ID; exact duplicate locally; no second receipt and no newly inferred hint |
| Unknown hint/edition or zone at capture, later becomes available | Unknown stays unknown for same event; no enrichment after possible send, no account attribution from current credentials |
| Change device timezone or DST setting before checkpoint/recovery/overnight retry | Original authoritative captured zone unchanged or null; no IANA inference from offset/grouped label; original epoch unchanged |
| Clock unavailable at first dwell or jumps before final checkpoint | Preserve explicit unknown/unresolved original facts; no synthesized time from delivery clock |
| Same original ID with genuinely different copy/interval/edition/zone | Refuse conflicting measured event; no replacement, no second event ID to obtain credit |
| Owner or token replaced while queued, same device or after re-link | Keep exact original owner/epoch if known; otherwise blocked, never restore/send under another owner |
| CPRS1 read plus malformed/torn record and old/new mixed queue | Preserve exact old bytes; parse failures do not erase, rewrite or send; bounded visible failure/quarantine |
| Power cut at pending write, checkpoint promotion, enqueue, ACK and removal; SD full/read-only | At least one exact recoverable copy until proven local acknowledgement; no premature deletion/overwrite; no new unbounded retry |
| Upgrade or rollback with pending old and new queue records | Existing versions cannot overwrite new protected namespace; no replay/ack across unqualified version, original bytes retained |
| Short 5s/9s vs 10s session, before and after V35 enable | Distinguish position/local history from measured eligibility; preserve original interval and stable ID, no blind time ACK/drop; explicit policy for blocked firmware plugin FIFO head |
| Generated XTApp native drain receives synthetic short/unknown-clock row before a valid row or in an ineligible-only tail | Preserve unresolved original bytes or a proven durable explicit position/noncredit disposition; pre-send ineligible cleanup cannot be a measured ACK. No assumption of physical short-row production, ordinary >=10s and stock positions unchanged |
| One admitted and one unqualified account/device on the same release; then revoke/relink | Only independent still-current admitted binding and frozen capability may enter measured capture; ordinary authorized legacy positions remain compatible, no global automatic capture or positive receipt for the unqualified producer |
| Standalone generic plugin with current mutable sidecar contract | Behavior unchanged unless explicitly negotiated; no secret values captured in new YBX envelope |
| Same-size replacement changes only an unsampled byte range; injected skipped seek, short or zero read | Wire partial digest may be unchanged or misleading; independent full-copy witness/handle fails or is unknown; no new verified measured identity, original bytes retained |
| An already-open handle replaced at its path before first dwell or mid-session | Identity bound to actual opened content, not current path; unverifiable handle mutation blocks measured qualification |
| Pause/menu between counted dwells, >1800s capped dwell, midnight gap, SNTP arrives mid-session | Original supplied compact fields remain legacy evidence; no synthesized wall bounds/date or continuous credited interval, active sum separately retained and unresolved dates blocked |
| No subscribers, all meta filters miss, oversized event line, source book absent | None is a durable measured append/ACK; retain exact blocked observation and report bounded failure |
| Corrupt/unreadable CPRS1 vs truly absent; malformed outbox line, missing handler or empty subscription manifest | Explicit distinct unknown/error/absent; do not treat as delivered, discard or replace; keep old bytes |
| Roll back to existing firmware while old CPRS1/outbox still reachable | Even if new namespace is safe, old queue can be replayed/dropped; rollback boot/egress must be fenced whenever originals are reachable, plus exact protected copies; only independently proven inaccessible/non-runnable old queue with preservation is equivalent; never rely solely on namespace version or backups |
| Capability/manifest/handler changes before enqueue or after lost ACK; old event has unknown capability | Exact frozen agreed wire identity/envelope only; no promotion or re-render with new manifest; unknown blocked |
| Same-epoch credential rotation with independent proof vs relink/new owner/unknown epoch | Only former may use fresh authentication for unchanged captured payload and identity; others remain held, no credential persistence |
| Divergent journal live/.pending and queue canonical/.bak/.pending, torn tail, no durable flush proof | Exact separate lengths/digests and protected custody before upgrade/rollback, no presumed authoritative generation or lost tail; terminal sealed before enqueue, failure holds |
| Distinct ReadingSessionLog history survives but checkpoint/outbox is missing; reboot/reset collides on event ID/boot nonce | History is not a YBX event receipt or reconstruction source; unresolved collision held with original evidence, no replacement ID or new ACK |

A positive host result proves only the synthetic local capture/retention
contract. Native physical device, real slow SD, ABI/firmware and package,
auth/epoch rollout, local receipt reconciliation and any provider time
delivery are separate acceptance gates.
