from pathlib import Path
import hashlib

Import("env")


PROJECT_DIR = Path(env.subst("$PROJECT_DIR"))
MARKER = "/* CrossPoint wolfSSL compatibility overrides */"
OVERRIDES = f"""

{MARKER}
#undef NO_DH
#ifndef HAVE_FFDHE_2048
#define HAVE_FFDHE_2048
#endif
/* MEMFIX-PORT: 8192 handles up to RSA-4096 keys (the public-CA maximum,
   ISRG Root X1 included) with half the per-bignum heap of 16384: with
   WOLFSSL_SMALL_STACK each fast-math temp is FP_MAX_BITS/8 * 2 bytes on the
   heap, and TLS cert verification allocates dozens at once. */
#undef FP_MAX_BITS
#define FP_MAX_BITS 8192
/* Arduino-wolfSSL always defines DEBUG_WOLFSSL, but SecureClient turns the
   trace on only in FREEINK_WOLFSSL_DEBUG builds. Drop it otherwise so the trace
   code and strings are not linked. Set the flag for all sources (build_flags),
   not just SecureNet, to keep the trace. */
#ifndef FREEINK_WOLFSSL_DEBUG
#undef DEBUG_WOLFSSL
#endif
/* AirDrop reuses the firmware TLS library instead of linking a second stack. */
#if CROSSPOINT_AIRDROP
#undef NO_WOLFSSL_SERVER
#define HAVE_SERVER_RENEGOTIATION_INFO
#define CROSSPOINT_TLS12_SERVER_ONLY
#endif
"""


def patch_user_settings(path: Path) -> None:
    text = path.read_text()
    if MARKER in text:
        text = text.split(MARKER, 1)[0].rstrip()
    path.write_text(text + OVERRIDES + "\n")
    print(f"Patched wolfSSL settings: {path.relative_to(PROJECT_DIR)}")


TLS13_MARKER = "/* CrossPoint: TLS 1.2 server, TLS 1.3 client */"
TLS13_SHA256 = "9e780a7defaca54422dd02cdfc4029bcc3062268c7430c48f04cb4376034e4ab"
TLS13_PATCHED_SHA256 = "f6720b60d05ae4cbd00a92d0d656c844df4c8ca85908beac7028d8b447e0a190"


def patch_tls13(path: Path) -> None:
    text = path.read_text()
    digest = hashlib.sha256(text.encode()).hexdigest()
    if TLS13_MARKER in text:
        if digest != TLS13_PATCHED_SHA256:
            raise RuntimeError(f"Unrecognized patched wolfSSL tls13.c; review server-only patch: {path}")
        return
    if digest != TLS13_SHA256:
        raise RuntimeError(f"Unrecognized wolfSSL tls13.c; review server-only patch: {path}")
    # Change conditional compilation only, after headers have defined shared structs.
    # Never define NO_WOLFSSL_SERVER locally: that can change the library ABI.
    text = text.replace("#ifndef NO_WOLFSSL_SERVER", "#if !defined(NO_WOLFSSL_SERVER)")
    text = text.replace("#ifdef NO_WOLFSSL_SERVER", "#if defined(NO_WOLFSSL_SERVER)")
    text = text.replace("defined(NO_WOLFSSL_SERVER)",
                        "(defined(NO_WOLFSSL_SERVER) || defined(CROSSPOINT_TLS12_SERVER_ONLY))")
    # ssl.c dispatches here for a TLS 1.3 server. Reject it without linking the server.
    text += """
/* CrossPoint: TLS 1.2 server, TLS 1.3 client */
#if defined(WOLFSSL_TLS13) && defined(CROSSPOINT_TLS12_SERVER_ONLY) && !defined(NO_WOLFSSL_SERVER)
int wolfSSL_accept_TLSv13(WOLFSSL* ssl)
{
    if (ssl != NULL) ssl->error = VERSION_ERROR;
    return WOLFSSL_FATAL_ERROR;
}
#endif
"""
    path.write_text(text)


for settings in PROJECT_DIR.glob(".pio/libdeps/*/Arduino-wolfSSL/src/user_settings.h"):
    patch_user_settings(settings)
    patch_tls13(settings.parent / "src/tls13.c")


# SecureClient::reserveFullRecord() grows the input buffer once per download
# connection. Stock wolfSSL frees it again after every record, so these patches
# keep a reserved buffer until wolfSSL_free(), and free an empty buffer before
# growing it so a 16KB record does not need both blocks at once.
SHRINK_BEFORE = """    if (!forcedFree && (usedLength > STATIC_BUFFER_LEN ||
            ssl->buffers.clearOutputBuffer.length > 0))
        return;
"""

SHRINK_AFTER = SHRINK_BEFORE + """
#ifdef FREEINK_WOLFSSL_RETAIN_INPUT_BUFFER
    /* Keep only SecureClient's reservation; must equal kFullRecordCapacity. */
    if (!forcedFree && usedLength == 0 &&
            ssl->buffers.inputBuffer.bufferSize == MAX_RECORD_SIZE + 256 + 64) {
        ForceZero(ssl->buffers.inputBuffer.buffer,
            ssl->buffers.inputBuffer.length);
        ssl->buffers.inputBuffer.idx = 0;
        ssl->buffers.inputBuffer.length = 0;
        return;
    }
#endif
"""

GROW_BEFORE = """    if (usedLength < 0 || size < 0) {
        WOLFSSL_MSG("GrowInputBuffer() called with negative number");
        return BAD_FUNC_ARG;
    }
"""

GROW_AFTER = GROW_BEFORE + """
#ifdef FREEINK_WOLFSSL_RELEASE_EMPTY_INPUT_BUFFER
    /* Free a fully read buffer first, so the old and new blocks do not coexist. */
    if (usedLength == 0 && ssl->buffers.inputBuffer.dynamicFlag &&
            ssl->buffers.inputBuffer.idx == ssl->buffers.inputBuffer.length)
        ShrinkInputBuffer(ssl, FORCED_FREE);
#endif
"""

# The retained size above must match the SDK's reservation size.
SDK_CAPACITY = "constexpr int kFullRecordCapacity = (1 << 14) + 256 + 64;"
SDK_CLIENT = PROJECT_DIR / "freeink-sdk/libs/network/SecureNet/src/SecureClient.cpp"


# wolfSSL has shipped both layouts. Match the complete path so another
# internal.c in the library cannot silently bypass the compatibility patch.
EXPECTED_INTERNAL_PATHS = {
    Path("src/wolfssl/src/internal.c"),
    Path("src/src/internal.c"),
}


def patch_internal(env, node):
    upstream = Path(node.srcnode().get_abspath()).resolve()
    library = next((parent for parent in upstream.parents if parent.name == "Arduino-wolfSSL"), None)
    if library is None:
        return node
    relative = upstream.relative_to(library)
    if relative not in EXPECTED_INTERNAL_PATHS:
        raise RuntimeError(f"Unexpected wolfSSL internal source: {relative}")
    source = upstream.read_text(encoding="utf-8")
    version = (library / "library.properties").read_text(encoding="utf-8")
    if "\nversion=5.7.2\n" not in version or source.count(SHRINK_BEFORE) != 1 or source.count(GROW_BEFORE) != 1:
        raise RuntimeError("Review the wolfSSL input buffer patch for this wolfSSL version")
    if SDK_CAPACITY not in SDK_CLIENT.read_text(encoding="utf-8"):
        raise RuntimeError("Review the wolfSSL input buffer patch for this SDK's kFullRecordCapacity")

    patched = source.replace(SHRINK_BEFORE, SHRINK_AFTER).replace(GROW_BEFORE, GROW_AFTER)
    target = Path(env.subst("$BUILD_DIR")) / "patched/wolfssl_internal.c"
    if not target.is_file() or target.read_text(encoding="utf-8") != patched:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(patched, encoding="utf-8")
        print(f"Patched wolfSSL input buffer: {target}")
    return env.File(str(target))


env.AddBuildMiddleware(patch_internal, "*internal.c")
