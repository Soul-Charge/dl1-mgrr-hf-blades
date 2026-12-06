// hf_blades_patcher.cpp
// Zero-dependency x64 dynamic structural container patcher (HFBP v2) for DL1 x MGRR HF Blades.
//
// Supports structure-aware, zero-vanilla-payload dynamic injection across ALL Dying Light 1.55
// Steam depots and third-party retail CDKeys (Store direct, Global ROW, JP Depot 302108,
// Low-Violence regional depots, Definitive/Enhanced editions):
//   - RP6L (.rpack): type_id-addressed zero-shift logical additions, lossless FX (0x50) table
//     merging, and dynamic AnimScript track/action relocation (streaming >2 GB sections in 4 MB chunks).
//   - ABDM (.mp): hash-indexed material & string table dynamic merging and binary-search resorting.
//
// Features:
//   - Full UTF-16 wide-path support on Windows (safe with Chinese/non-ASCII paths)
//   - 64-bit file offsets (_fseeki64 / uint64_t) for >3 GB archives (weapons_PC.rpack 3.3 GB)
//   - Structural idempotency verification, automatic .backup-vanilla creation, upgrade re-patching,
//     post-write readback verification, and atomic temp-file replacement

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <zlib.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cwchar>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {

// ==================== Minimal Streaming SHA-256 ====================
struct Sha256Ctx {
    uint32_t state[8];
    uint64_t bitlen;
    uint8_t data[64];
    size_t datalen;
};

static const uint32_t kSha256K[64] = {
    0x428a2f98u,0x71374491u,0xb5c0fbcfu,0xe9b5dba5u,0x3956c25bu,0x59f111f1u,0x923f82a4u,0xab1c5ed5u,
    0xd807aa98u,0x12835b01u,0x243185beu,0x550c7dc3u,0x72be5d74u,0x80deb1feu,0x9bdc06a7u,0xc19bf174u,
    0xe49b69c1u,0xefbe4786u,0x0fc19dc6u,0x240ca1ccu,0x2de92c6fu,0x4a7484aau,0x5cb0a9dcu,0x76f988dau,
    0x983e5152u,0xa831c66du,0xb00327c8u,0xbf597fc7u,0xc6e00bf3u,0xd5a79147u,0x06ca6351u,0x14292967u,
    0x27b70a85u,0x2e1b2138u,0x4d2c6dfcu,0x53380d13u,0x650a7354u,0x766a0abbu,0x81c2c92eu,0x92722c85u,
    0xa2bfe8a1u,0xa81a664bu,0xc24b8b70u,0xc76c51a3u,0xd192e819u,0xd6990624u,0xf40e3585u,0x106aa070u,
    0x19a4c116u,0x1e376c08u,0x2748774cu,0x34b0bcb5u,0x391c0cb3u,0x4ed8aa4au,0x5b9cca4fu,0x682e6ff3u,
    0x748f82eeu,0x78a5636fu,0x84c87814u,0x8cc70208u,0x90befffau,0xa4506cebu,0xbef9a3f7u,0xc67178f2u
};

inline uint32_t rotr32(uint32_t x, uint32_t n) { return (x >> n) | (x << (32 - n)); }

void sha256_transform(Sha256Ctx& ctx, const uint8_t data[64]) {
    uint32_t m[64];
    for (int i = 0, j = 0; i < 16; ++i, j += 4) {
        m[i] = (uint32_t(data[j]) << 24) | (uint32_t(data[j + 1]) << 16) |
               (uint32_t(data[j + 2]) << 8) | uint32_t(data[j + 3]);
    }
    for (int i = 16; i < 64; ++i) {
        uint32_t s0 = rotr32(m[i - 15], 7) ^ rotr32(m[i - 15], 18) ^ (m[i - 15] >> 3);
        uint32_t s1 = rotr32(m[i - 2], 17) ^ rotr32(m[i - 2], 19) ^ (m[i - 2] >> 10);
        m[i] = m[i - 16] + s0 + m[i - 7] + s1;
    }
    uint32_t a = ctx.state[0], b = ctx.state[1], c = ctx.state[2], d = ctx.state[3];
    uint32_t e = ctx.state[4], f = ctx.state[5], g = ctx.state[6], h = ctx.state[7];
    for (int i = 0; i < 64; ++i) {
        uint32_t S1 = rotr32(e, 6) ^ rotr32(e, 11) ^ rotr32(e, 25);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t temp1 = h + S1 + ch + kSha256K[i] + m[i];
        uint32_t S0 = rotr32(a, 2) ^ rotr32(a, 13) ^ rotr32(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t temp2 = S0 + maj;
        h = g; g = f; f = e; e = d + temp1;
        d = c; c = b; b = a; a = temp1 + temp2;
    }
    ctx.state[0] += a; ctx.state[1] += b; ctx.state[2] += c; ctx.state[3] += d;
    ctx.state[4] += e; ctx.state[5] += f; ctx.state[6] += g; ctx.state[7] += h;
}

void sha256_init(Sha256Ctx& ctx) {
    ctx.datalen = 0;
    ctx.bitlen = 0;
    ctx.state[0] = 0x6a09e667u; ctx.state[1] = 0xbb67ae85u;
    ctx.state[2] = 0x3c6ef372u; ctx.state[3] = 0xa54ff53au;
    ctx.state[4] = 0x510e527fu; ctx.state[5] = 0x9b05688cu;
    ctx.state[6] = 0x1f83d9abu; ctx.state[7] = 0x5be0cd19u;
}

void sha256_update(Sha256Ctx& ctx, const void* raw, size_t len) {
    const uint8_t* p = static_cast<const uint8_t*>(raw);
    if (ctx.datalen > 0) {
        size_t need = 64 - ctx.datalen;
        if (len < need) {
            std::memcpy(ctx.data + ctx.datalen, p, len);
            ctx.datalen += len;
            return;
        }
        std::memcpy(ctx.data + ctx.datalen, p, need);
        sha256_transform(ctx, ctx.data);
        ctx.bitlen += 512;
        p += need;
        len -= need;
        ctx.datalen = 0;
    }
    while (len >= 64) {
        sha256_transform(ctx, p);
        ctx.bitlen += 512;
        p += 64;
        len -= 64;
    }
    if (len > 0) {
        std::memcpy(ctx.data, p, len);
        ctx.datalen = len;
    }
}

void sha256_final(Sha256Ctx& ctx, uint8_t hash[32]) {
    size_t i = ctx.datalen;
    ctx.bitlen += uint64_t(ctx.datalen) * 8;
    ctx.data[i++] = 0x80;
    if (i > 56) {
        std::memset(ctx.data + i, 0, 64 - i);
        sha256_transform(ctx, ctx.data);
        i = 0;
    }
    std::memset(ctx.data + i, 0, 56 - i);
    for (int b = 0; b < 8; ++b) {
        ctx.data[63 - b] = uint8_t((ctx.bitlen >> (b * 8)) & 0xFF);
    }
    sha256_transform(ctx, ctx.data);
    for (int j = 0; j < 8; ++j) {
        hash[j * 4 + 0] = uint8_t((ctx.state[j] >> 24) & 0xFF);
        hash[j * 4 + 1] = uint8_t((ctx.state[j] >> 16) & 0xFF);
        hash[j * 4 + 2] = uint8_t((ctx.state[j] >> 8) & 0xFF);
        hash[j * 4 + 3] = uint8_t(ctx.state[j] & 0xFF);
    }
}

void sha256_buffer(const void* data, size_t len, uint8_t out[32]) {
    Sha256Ctx ctx;
    sha256_init(ctx);
    if (len > 0) sha256_update(ctx, data, len);
    sha256_final(ctx, out);
}

std::string hex_short(const uint8_t h[32]) {
    char buf[17];
    for (int i = 0; i < 8; ++i) std::snprintf(buf + i * 2, 3, "%02x", h[i]);
    buf[16] = 0;
    return std::string(buf);
}

// ==================== File & Zlib Helpers ====================
bool compute_full_sha256(const std::wstring& path, uint8_t outSha[32]);

bool file_exists_w(const std::wstring& path) {
    DWORD attr = GetFileAttributesW(path.c_str());
    return (attr != INVALID_FILE_ATTRIBUTES) && !(attr & FILE_ATTRIBUTE_DIRECTORY);
}

bool get_file_size_w(const std::wstring& path, uint64_t& outSize) {
    WIN32_FILE_ATTRIBUTE_DATA fad{};
    if (!GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &fad)) return false;
    outSize = (uint64_t(fad.nFileSizeHigh) << 32) | uint64_t(fad.nFileSizeLow);
    return true;
}

bool compute_fast_sig(const std::wstring& path, uint64_t expectedSize, uint8_t outSig[32]) {
    uint64_t sz = 0;
    if (!get_file_size_w(path, sz) || sz != expectedSize) return false;
    FILE* f = _wfopen(path.c_str(), L"rb");
    if (!f) return false;
    Sha256Ctx ctx;
    sha256_init(ctx);
    sha256_update(ctx, &sz, sizeof(sz));
    std::vector<uint8_t> buf(65536);
    size_t headLen = size_t(sz < 65536 ? sz : 65536);
    if (headLen > 0 && std::fread(buf.data(), 1, headLen, f) != headLen) {
        std::fclose(f);
        return false;
    }
    if (headLen > 0) sha256_update(ctx, buf.data(), headLen);
    if (sz > 65536) {
        if (_fseeki64(f, int64_t(sz - 65536), SEEK_SET) != 0) {
            std::fclose(f);
            return false;
        }
        if (std::fread(buf.data(), 1, 65536, f) != 65536) {
            std::fclose(f);
            return false;
        }
        sha256_update(ctx, buf.data(), 65536);
    }
    std::fclose(f);
    sha256_final(ctx, outSig);
    return true;
}

bool compute_sampled_fingerprint(const std::wstring& path, uint64_t& outSz, uint8_t outDigest[32]) {
    if (!get_file_size_w(path, outSz)) return false;
    if (outSz <= (256ull << 20)) {
        return compute_full_sha256(path, outDigest);
    }
    FILE* f = _wfopen(path.c_str(), L"rb");
    if (!f) return false;
    Sha256Ctx ctx;
    sha256_init(ctx);
    sha256_update(ctx, &outSz, sizeof(outSz));
    const size_t kChunk = 65536;
    std::vector<uint8_t> buf(kChunk);
    // Hash first 512 KB (covers entire RP6 header/entry/logical/name tables) + 16 evenly spaced 64 KB slices + tail 64 KB
    size_t initLen = static_cast<size_t>(outSz < 524288ull ? outSz : 524288ull);
    size_t rem = initLen;
    while (rem > 0) {
        size_t n = rem < kChunk ? rem : kChunk;
        if (std::fread(buf.data(), 1, n, f) != n) { std::fclose(f); return false; }
        sha256_update(ctx, buf.data(), n);
        rem -= n;
    }
    for (int i = 1; i <= 16; ++i) {
        uint64_t off = ((outSz - kChunk) * uint64_t(i)) / 17ull;
        if (_fseeki64(f, int64_t(off), SEEK_SET) != 0 || std::fread(buf.data(), 1, kChunk, f) != kChunk) {
            std::fclose(f);
            return false;
        }
        sha256_update(ctx, buf.data(), kChunk);
    }
    if (_fseeki64(f, int64_t(outSz - kChunk), SEEK_SET) != 0 || std::fread(buf.data(), 1, kChunk, f) != kChunk) {
        std::fclose(f);
        return false;
    }
    sha256_update(ctx, buf.data(), kChunk);
    std::fclose(f);
    sha256_final(ctx, outDigest);
    return true;
}

std::wstring make_timestamp_suffix_w() {
    SYSTEMTIME st{};
    GetLocalTime(&st);
    wchar_t buf[32];
    std::swprintf(buf, 32, L"%04u%02u%02u-%02u%02u%02u",
                  unsigned(st.wYear), unsigned(st.wMonth), unsigned(st.wDay),
                  unsigned(st.wHour), unsigned(st.wMinute), unsigned(st.wSecond));
    return std::wstring(buf);
}

bool atomic_replace_with_retry(const std::wstring& src, const std::wstring& dst) {
    for (int attempt = 0; attempt < 10; ++attempt) {
        if (MoveFileExW(src.c_str(), dst.c_str(), MOVEFILE_REPLACE_EXISTING)) {
            return true;
        }
        DWORD err = GetLastError();
        if (err != ERROR_SHARING_VIOLATION && err != ERROR_ACCESS_DENIED && err != ERROR_LOCK_VIOLATION) {
            std::printf("[ERR] MoveFileExW failed (win32=%lu)\n", (unsigned long)err);
            return false;
        }
        Sleep(100);
    }
    std::printf("[ERR] MoveFileExW failed after retries (win32=%lu)\n", (unsigned long)GetLastError());
    return false;
}

bool copy_file_verified(const std::wstring& src, const std::wstring& dst, uint64_t expectedSz) {
    FILE* fi = _wfopen(src.c_str(), L"rb");
    if (!fi) {
        std::printf("[ERR] Cannot open source for backup (errno=%d win32=%lu)\n", errno, (unsigned long)GetLastError());
        return false;
    }
    std::wstring tmp = dst + L".tmp-copy";
    FILE* fo = _wfopen(tmp.c_str(), L"wb");
    if (!fo) {
        std::printf("[ERR] Cannot open backup temp file for write (errno=%d win32=%lu)\n", errno, (unsigned long)GetLastError());
        std::fclose(fi);
        return false;
    }
    const size_t kBufSz = 4 * 1024 * 1024;
    std::vector<uint8_t> buf(kBufSz);
    uint64_t total = 0;
    while (true) {
        size_t n = std::fread(buf.data(), 1, kBufSz, fi);
        if (n > 0) {
            if (std::fwrite(buf.data(), 1, n, fo) != n) {
                std::printf("[ERR] fwrite failed while creating backup (errno=%d win32=%lu)\n", errno, (unsigned long)GetLastError());
                std::fclose(fi);
                std::fclose(fo);
                _wremove(tmp.c_str());
                return false;
            }
            total += n;
        }
        if (n < kBufSz) {
            if (std::ferror(fi)) {
                std::printf("[ERR] fread failed while creating backup (errno=%d)\n", errno);
                std::fclose(fi);
                std::fclose(fo);
                _wremove(tmp.c_str());
                return false;
            }
            break;
        }
    }
    std::fclose(fi);
    if (std::fflush(fo) != 0) {
        std::fclose(fo);
        _wremove(tmp.c_str());
        return false;
    }
    std::fclose(fo);
    if (total != expectedSz) {
        _wremove(tmp.c_str());
        return false;
    }
    if (!atomic_replace_with_retry(tmp, dst)) {
        _wremove(tmp.c_str());
        return false;
    }
    return true;
}

bool compute_full_sha256(const std::wstring& path, uint8_t outSha[32]) {
    FILE* fi = _wfopen(path.c_str(), L"rb");
    if (!fi) return false;
    Sha256Ctx ctx;
    sha256_init(ctx);
    const size_t kBufSz = 4 * 1024 * 1024;
    std::vector<uint8_t> buf(kBufSz);
    while (true) {
        size_t n = std::fread(buf.data(), 1, kBufSz, fi);
        if (n > 0) sha256_update(ctx, buf.data(), n);
        if (n < kBufSz) {
            if (std::ferror(fi)) { std::fclose(fi); return false; }
            break;
        }
    }
    std::fclose(fi);
    sha256_final(ctx, outSha);
    return true;
}

struct OutWriter {
    FILE* f = nullptr;
    Sha256Ctx sha{};
    uint64_t written = 0;

    bool open(const std::wstring& path) {
        f = _wfopen(path.c_str(), L"wb");
        if (!f) return false;
        sha256_init(sha);
        written = 0;
        return true;
    }
    bool write(const void* data, size_t len) {
        if (len == 0) return true;
        if (std::fwrite(data, 1, len, f) != len) return false;
        sha256_update(sha, data, len);
        written += len;
        return true;
    }
    bool write_zeros(size_t len) {
        static const uint8_t kZeros[4096] = {0};
        while (len > 0) {
            size_t chunk = len < sizeof(kZeros) ? len : sizeof(kZeros);
            if (!write(kZeros, chunk)) return false;
            len -= chunk;
        }
        return true;
    }
    bool finish(uint8_t outHash[32]) {
        if (!f) return false;
        if (std::fflush(f) != 0) { std::fclose(f); f = nullptr; return false; }
        std::fclose(f);
        f = nullptr;
        sha256_final(sha, outHash);
        return true;
    }
    void abort_and_close(const std::wstring& path) {
        if (f) { std::fclose(f); f = nullptr; }
        _wremove(path.c_str());
    }
};

struct BufReader {
    const uint8_t* p = nullptr;
    size_t len = 0;
    size_t pos = 0;

    bool read_bytes(void* dst, size_t n) {
        if (pos + n > len) return false;
        if (n > 0) std::memcpy(dst, p + pos, n);
        pos += n;
        return true;
    }
    template <typename T>
    bool read_pod(T& out) {
        return read_bytes(&out, sizeof(T));
    }
    bool read_vec(std::vector<uint8_t>& out, size_t n) {
        if (pos + n > len) return false;
        out.resize(n);
        if (n > 0) std::memcpy(out.data(), p + pos, n);
        pos += n;
        return true;
    }
    bool read_u16_str(std::string& out) {
        uint16_t slen = 0;
        if (!read_pod(slen)) return false;
        if (pos + slen > len) return false;
        out.assign(reinterpret_cast<const char*>(p + pos), slen);
        pos += slen;
        return true;
    }
};

bool zlib_inflate_exact(const uint8_t* src, size_t srcLen, std::vector<uint8_t>& dst, size_t rawLen) {
    dst.resize(rawLen);
    if (rawLen == 0) return true;
    if (srcLen > 0xFFFFFFFFull || rawLen > 0xFFFFFFFFull) return false;
    uLongf destLen = static_cast<uLongf>(rawLen);
    int rc = uncompress(dst.data(), &destLen, src, static_cast<uLong>(srcLen));
    return (rc == Z_OK && destLen == static_cast<uLongf>(rawLen));
}

bool zlib_deflate_level9(const uint8_t* src, size_t srcLen, std::vector<uint8_t>& dst) {
    if (srcLen > 0xFFFFFFFFull) return false;
    uLong bound = compressBound(static_cast<uLong>(srcLen));
    dst.resize(bound);
    uLongf destLen = bound;
    int rc = compress2(dst.data(), &destLen, src, static_cast<uLong>(srcLen), 9);
    if (rc != Z_OK) return false;
    dst.resize(destLen);
    return true;
}

inline uint64_t align_up_u64(uint64_t val, uint64_t align) {
    if (align <= 1) return val;
    uint64_t rem = val % align;
    return rem == 0 ? val : (val + (align - rem));
}

inline uint32_t read_u32_le(const uint8_t* p) {
    uint32_t v;
    std::memcpy(&v, p, 4);
    return v;
}

inline void write_u32_le(uint8_t* p, uint32_t v) {
    std::memcpy(p, &v, 4);
}

// ==================== Binary Container Headers ====================
#pragma pack(push, 1)
struct Rp6MainHeader {
    char magic[4];
    uint32_t version;
    uint32_t flags;
    uint32_t phys_res_count;
    uint32_t phys_res_type_count;
    uint32_t resource_names_count;
    uint32_t resource_names_block_size;
    uint32_t log_res_count;
    uint32_t sector_alignment;
};

struct Rp6TypeHeader {
    uint32_t bitfields;
    uint32_t data_file_offset;
    uint32_t data_byte_size;
    uint32_t compressed_byte_size;
    uint32_t resource_count;
};

struct Rp6EntryHeader {
    uint32_t bitfields;
    uint32_t data_offset;
    uint32_t data_byte_size;
    int16_t compressed_byte_size;
    int16_t referenced_resource;
};

struct Rp6LogicalHeader {
    uint32_t bitfields;
    uint32_t first_name_index;
    uint32_t first_resource;
};

struct PatchFileHeaderV2 {
    char magic[4];              // "HFBP"
    uint16_t version;           // 2
    uint16_t format;            // 1 = RP6L_DYNAMIC, 2 = ABDM_DYNAMIC
    uint8_t spec_sha[32];       // SHA-256 of raw patch body following header
    uint64_t ref_orig_size;
    uint8_t ref_orig_fast_sig[32];
    uint64_t ref_patched_size;
    uint8_t ref_patched_fast_sig[32];
};

struct AnimEventRaw {
    uint16_t fx5;
    uint16_t eid;
    int32_t action_idx;
    uint16_t p3;
    uint16_t pad;
};
#pragma pack(pop)

static_assert(sizeof(Rp6MainHeader) == 36, "Rp6MainHeader size");
static_assert(sizeof(Rp6TypeHeader) == 20, "Rp6TypeHeader size");
static_assert(sizeof(Rp6EntryHeader) == 16, "Rp6EntryHeader size");
static_assert(sizeof(Rp6LogicalHeader) == 12, "Rp6LogicalHeader size");
static_assert(sizeof(PatchFileHeaderV2) == 120, "PatchFileHeaderV2 size");
static_assert(sizeof(AnimEventRaw) == 12, "AnimEventRaw size");

enum TargetState : int {
    STATE_ALREADY_PATCHED = 0,
    STATE_READY_VANILLA   = 1,
    STATE_NEEDS_UPGRADE   = 2,
    STATE_MISSING         = 10,
    STATE_INCOMPATIBLE    = 20,
};

// ==================== Patch Specification Structures ====================
struct AddedPartSpec {
    uint8_t target_type_id = 0;
    uint8_t entry_mid8 = 0;
    uint32_t raw_len = 0;
    std::vector<uint8_t> z_data;
};

struct AddedLogicalSpec {
    std::string name;
    uint32_t lg_bitfields = 0;
    std::vector<AddedPartSpec> parts;
};

struct AnimActionRefSpec {
    int32_t preferred_orig_idx = -1;
    std::vector<uint8_t> bytes;
};

struct AddedAnimTrackSpec {
    std::string name;
    uint8_t rec_raw[56]{};
    std::vector<AnimEventRaw> events; // action_idx >= 0 indexes action_refs[]
    std::string anm_name;
};

struct AnimMergeSpec {
    std::string logical_name;
    std::vector<AnimActionRefSpec> action_refs;
    std::vector<AddedAnimTrackSpec> added_tracks;
};

struct ReplacedPartSpec {
    uint8_t replace_flag = 0;
    uint8_t expected_type_id = 0;
    uint32_t raw_len = 0;
    std::vector<uint8_t> z_data;
    uint8_t target_sha256[32]{};
    std::vector<std::array<uint8_t, 32>> alt_sha256s;
};

struct ReplacedLogicalSpec {
    std::string name;
    std::vector<ReplacedPartSpec> parts;
};

struct Rp6PatchSpec {
    bool has_fx = false;
    std::string fx_sentinel;
    std::vector<uint8_t> fx_append_raw;

    std::vector<AnimMergeSpec> anim_merges;
    std::vector<AddedLogicalSpec> added_logicals;
    std::vector<ReplacedLogicalSpec> replaced_logicals;
};

struct AbdmOpSpec {
    uint8_t op_code = 0; // 1 = string (with trailing NUL), 2 = material blob
    uint32_t hash = 0;
    std::vector<uint8_t> payload;
};

struct AbdmPatchSpec {
    std::vector<AbdmOpSpec> ops;
    std::vector<uint32_t> stale_mat_hashes;
};

bool parse_rp6_patch_spec(BufReader& br, Rp6PatchSpec& out) {
    uint8_t hasFx = 0;
    if (!br.read_pod(hasFx)) return false;
    out.has_fx = (hasFx != 0);
    if (out.has_fx) {
        uint32_t rawLen = 0, zLen = 0;
        std::vector<uint8_t> zBuf;
        if (!br.read_u16_str(out.fx_sentinel)) return false;
        if (!br.read_pod(rawLen) || !br.read_pod(zLen)) return false;
        if (!br.read_vec(zBuf, zLen)) return false;
        if (!zlib_inflate_exact(zBuf.data(), zBuf.size(), out.fx_append_raw, rawLen)) return false;
    }

    uint8_t hasAnim = 0;
    if (!br.read_pod(hasAnim)) return false;
    if (hasAnim != 0) {
        uint32_t rawLen = 0, zLen = 0;
        std::vector<uint8_t> zBuf, rawBuf;
        if (!br.read_pod(rawLen) || !br.read_pod(zLen)) return false;
        if (!br.read_vec(zBuf, zLen)) return false;
        if (!zlib_inflate_exact(zBuf.data(), zBuf.size(), rawBuf, rawLen)) return false;

        BufReader abr{rawBuf.data(), rawBuf.size(), 0};
        uint32_t mergeCount = 0;
        if (!abr.read_pod(mergeCount)) return false;
        out.anim_merges.resize(mergeCount);
        for (uint32_t m = 0; m < mergeCount; ++m) {
            AnimMergeSpec& ms = out.anim_merges[m];
            if (!abr.read_u16_str(ms.logical_name)) return false;
            uint32_t actCnt = 0;
            if (!abr.read_pod(actCnt)) return false;
            ms.action_refs.resize(actCnt);
            for (uint32_t a = 0; a < actCnt; ++a) {
                uint32_t blen = 0;
                if (!abr.read_pod(ms.action_refs[a].preferred_orig_idx)) return false;
                if (!abr.read_pod(blen)) return false;
                if (!abr.read_vec(ms.action_refs[a].bytes, blen)) return false;
            }
            uint32_t trkCnt = 0;
            if (!abr.read_pod(trkCnt)) return false;
            ms.added_tracks.resize(trkCnt);
            for (uint32_t t = 0; t < trkCnt; ++t) {
                AddedAnimTrackSpec& ts = ms.added_tracks[t];
                if (!abr.read_u16_str(ts.name)) return false;
                if (!abr.read_bytes(ts.rec_raw, 56)) return false;
                uint32_t evCnt = 0;
                if (!abr.read_pod(evCnt)) return false;
                ts.events.resize(evCnt);
                if (evCnt > 0 && !abr.read_bytes(ts.events.data(), size_t(evCnt) * sizeof(AnimEventRaw))) return false;
                for (const auto& ev : ts.events) {
                    if (ev.action_idx >= 0 && uint32_t(ev.action_idx) >= actCnt) return false;
                }
                if (!abr.read_u16_str(ts.anm_name)) return false;
            }
        }
        if (abr.pos != abr.len) return false;
    }

    uint32_t addCnt = 0;
    if (!br.read_pod(addCnt)) return false;
    out.added_logicals.resize(addCnt);
    for (uint32_t i = 0; i < addCnt; ++i) {
        AddedLogicalSpec& ls = out.added_logicals[i];
        uint32_t pCnt = 0;
        if (!br.read_u16_str(ls.name)) return false;
        if (!br.read_pod(ls.lg_bitfields) || !br.read_pod(pCnt)) return false;
        ls.parts.resize(pCnt);
        for (uint32_t p = 0; p < pCnt; ++p) {
            uint32_t zLen = 0;
            if (!br.read_pod(ls.parts[p].target_type_id)) return false;
            if (!br.read_pod(ls.parts[p].entry_mid8)) return false;
            if (!br.read_pod(ls.parts[p].raw_len) || !br.read_pod(zLen)) return false;
            if (!br.read_vec(ls.parts[p].z_data, zLen)) return false;
        }
    }
    if (br.pos < br.len) {
        uint32_t repCnt = 0;
        if (!br.read_pod(repCnt) || repCnt > 4096) return false;
        out.replaced_logicals.resize(repCnt);
        for (uint32_t i = 0; i < repCnt; ++i) {
            ReplacedLogicalSpec& rl = out.replaced_logicals[i];
            uint32_t pCnt = 0;
            if (!br.read_u16_str(rl.name)) return false;
            if (!br.read_pod(pCnt) || pCnt > 64) return false;
            rl.parts.resize(pCnt);
            for (uint32_t p = 0; p < pCnt; ++p) {
                ReplacedPartSpec& ps = rl.parts[p];
                if (!br.read_pod(ps.replace_flag)) return false;
                if (ps.replace_flag != 0) {
                    uint32_t zLen = 0;
                    uint8_t altCnt = 0;
                    if (!br.read_pod(ps.expected_type_id)) return false;
                    if (!br.read_pod(ps.raw_len) || !br.read_pod(zLen)) return false;
                    if (!br.read_vec(ps.z_data, zLen)) return false;
                    if (!br.read_bytes(ps.target_sha256, 32)) return false;
                    if (!br.read_pod(altCnt)) return false;
                    ps.alt_sha256s.resize(altCnt);
                    for (uint8_t a = 0; a < altCnt; ++a) {
                        if (!br.read_bytes(ps.alt_sha256s[a].data(), 32)) return false;
                    }
                }
            }
        }
    }
    return br.pos == br.len;
}

bool parse_abdm_patch_spec(BufReader& br, AbdmPatchSpec& out) {
    uint32_t rawLen = 0, zLen = 0;
    std::vector<uint8_t> zBuf, rawBuf;
    if (!br.read_pod(rawLen) || !br.read_pod(zLen)) return false;
    if (!br.read_vec(zBuf, zLen)) return false;
    if (br.pos < br.len) {
        uint32_t staleCnt = 0;
        if (!br.read_pod(staleCnt) || staleCnt > 4096) return false;
        out.stale_mat_hashes.resize(staleCnt);
        for (uint32_t i = 0; i < staleCnt; ++i) {
            if (!br.read_pod(out.stale_mat_hashes[i])) return false;
        }
    }
    if (br.pos != br.len) return false;
    if (!zlib_inflate_exact(zBuf.data(), zBuf.size(), rawBuf, rawLen)) return false;

    BufReader obr{rawBuf.data(), rawBuf.size(), 0};
    uint32_t opCnt = 0;
    if (!obr.read_pod(opCnt)) return false;
    out.ops.resize(opCnt);
    for (uint32_t i = 0; i < opCnt; ++i) {
        uint32_t plen = 0;
        if (!obr.read_pod(out.ops[i].op_code) || !obr.read_pod(out.ops[i].hash) || !obr.read_pod(plen)) return false;
        if (out.ops[i].op_code != 1 && out.ops[i].op_code != 2) return false;
        if (!obr.read_vec(out.ops[i].payload, plen)) return false;
    }
    return obr.pos == obr.len;
}

int load_patch_v2(const std::wstring& patchPath, std::vector<uint8_t>& patchBytes, PatchFileHeaderV2& hdr, BufReader& bodyReader) {
    if (!file_exists_w(patchPath)) {
        std::printf("[ERR] Patch file not found.\n");
        return 2;
    }
    uint64_t patchSz = 0;
    if (!get_file_size_w(patchPath, patchSz) || patchSz <= sizeof(PatchFileHeaderV2)) {
        std::printf("[ERR] Invalid patch file.\n");
        return 2;
    }
    patchBytes.resize(static_cast<size_t>(patchSz));
    FILE* fp = _wfopen(patchPath.c_str(), L"rb");
    if (!fp) return 2;
    if (std::fread(patchBytes.data(), 1, patchBytes.size(), fp) != patchBytes.size()) {
        std::fclose(fp);
        return 2;
    }
    std::fclose(fp);

    std::memcpy(&hdr, patchBytes.data(), sizeof(hdr));
    if (std::memcmp(hdr.magic, "HFBP", 4) != 0 || hdr.version != 2 || (hdr.format != 1 && hdr.format != 2)) {
        std::printf("[ERR] Unsupported patch format (expected HFBP v2).\n");
        return 2;
    }
    const uint8_t* bodyPtr = patchBytes.data() + sizeof(PatchFileHeaderV2);
    size_t bodyLen = patchBytes.size() - sizeof(PatchFileHeaderV2);
    uint8_t calcSha[32];
    sha256_buffer(bodyPtr, bodyLen, calcSha);
    if (std::memcmp(calcSha, hdr.spec_sha, 32) != 0) {
        std::printf("[ERR] Corrupted patch file (checksum mismatch).\n");
        return 2;
    }
    bodyReader = BufReader{bodyPtr, bodyLen, 0};
    return 0;
}

// ==================== RP6L Dynamic Reader, Checker & Injector ====================
struct Rp6ArchiveHeaders {
    Rp6MainHeader main{};
    std::vector<Rp6TypeHeader> types;
    std::vector<Rp6EntryHeader> entries;
    std::vector<Rp6LogicalHeader> logicals;
    std::vector<uint32_t> names_indices;
    std::vector<uint8_t> names_block;
    std::unordered_map<std::string, uint32_t> name_to_logical;

    std::string logical_name(uint32_t li) const {
        if (li >= names_indices.size()) return std::string();
        uint32_t off = names_indices[li];
        if (off >= names_block.size()) return std::string();
        const uint8_t* start = names_block.data() + off;
        const void* nul = std::memchr(start, 0, names_block.size() - off);
        size_t len = nul ? size_t(static_cast<const uint8_t*>(nul) - start) : (names_block.size() - off);
        return std::string(reinterpret_cast<const char*>(start), len);
    }

    int find_section_by_type_id(uint8_t tid) const {
        for (size_t i = 0; i < types.size(); ++i) {
            if ((types[i].bitfields & 0xFFu) == tid) return static_cast<int>(i);
        }
        return -1;
    }

    uint64_t header_byte_size() const {
        return uint64_t(sizeof(Rp6MainHeader))
             + uint64_t(types.size()) * sizeof(Rp6TypeHeader)
             + uint64_t(entries.size()) * sizeof(Rp6EntryHeader)
             + uint64_t(logicals.size()) * sizeof(Rp6LogicalHeader)
             + uint64_t(names_indices.size()) * sizeof(uint32_t)
             + uint64_t(names_block.size());
    }
};

bool read_rp6_headers(FILE* f, uint64_t fileSz, Rp6ArchiveHeaders& rp) {
    if (fileSz < sizeof(Rp6MainHeader)) return false;
    if (_fseeki64(f, 0, SEEK_SET) != 0) return false;
    if (std::fread(&rp.main, sizeof(rp.main), 1, f) != 1) return false;
    if (std::memcmp(rp.main.magic, "RP6L", 4) != 0 || rp.main.version != 1) return false;

    uint32_t tCnt = rp.main.phys_res_type_count;
    uint32_t eCnt = rp.main.phys_res_count;
    uint32_t nCnt = rp.main.resource_names_count;
    uint32_t nBlk = rp.main.resource_names_block_size;
    if (tCnt > 256 || eCnt > 2000000 || nCnt > 1000000 || nBlk > (64u << 20)) return false;

    uint64_t hdrTotal = uint64_t(sizeof(Rp6MainHeader)) + uint64_t(tCnt) * 20 + uint64_t(eCnt) * 16 +
                        uint64_t(nCnt) * 12 + uint64_t(nCnt) * 4 + uint64_t(nBlk);
    if (hdrTotal > fileSz) return false;

    rp.types.resize(tCnt);
    rp.entries.resize(eCnt);
    rp.logicals.resize(nCnt);
    rp.names_indices.resize(nCnt);
    rp.names_block.resize(nBlk);

    if (tCnt > 0 && std::fread(rp.types.data(), sizeof(Rp6TypeHeader), tCnt, f) != tCnt) return false;
    if (eCnt > 0 && std::fread(rp.entries.data(), sizeof(Rp6EntryHeader), eCnt, f) != eCnt) return false;
    if (nCnt > 0 && std::fread(rp.logicals.data(), sizeof(Rp6LogicalHeader), nCnt, f) != nCnt) return false;
    if (nCnt > 0 && std::fread(rp.names_indices.data(), sizeof(uint32_t), nCnt, f) != nCnt) return false;
    if (nBlk > 0 && std::fread(rp.names_block.data(), 1, nBlk, f) != nBlk) return false;

    rp.name_to_logical.clear();
    rp.name_to_logical.reserve(nCnt);
    for (uint32_t i = 0; i < nCnt; ++i) {
        rp.name_to_logical[rp.logical_name(i)] = i;
    }
    return true;
}

bool read_rp6_section_payload(FILE* f, const Rp6TypeHeader& th, std::vector<uint8_t>& outPayload) {
    if (_fseeki64(f, int64_t(uint64_t(th.data_file_offset)), SEEK_SET) != 0) return false;
    if (th.compressed_byte_size > 0) {
        std::vector<uint8_t> comp(th.compressed_byte_size);
        if (std::fread(comp.data(), 1, comp.size(), f) != comp.size()) return false;
        return zlib_inflate_exact(comp.data(), comp.size(), outPayload, th.data_byte_size);
    } else {
        outPayload.resize(th.data_byte_size);
        if (th.data_byte_size > 0 && std::fread(outPayload.data(), 1, th.data_byte_size, f) != th.data_byte_size) return false;
        return true;
    }
}

bool read_rp6_part_cached(FILE* f, const Rp6ArchiveHeaders& rp, uint32_t ei,
                          std::unordered_map<uint32_t, std::vector<uint8_t>>& secCache,
                          std::vector<uint8_t>& outPart) {
    if (ei >= rp.entries.size()) return false;
    const Rp6EntryHeader& e = rp.entries[ei];
    uint32_t si = e.bitfields & 0xFFu;
    if (si >= rp.types.size()) return false;
    const Rp6TypeHeader& th = rp.types[si];
    if (uint64_t(e.data_offset) + uint64_t(e.data_byte_size) > uint64_t(th.data_byte_size)) return false;

    if (th.compressed_byte_size == 0) {
        outPart.resize(e.data_byte_size);
        if (_fseeki64(f, int64_t(uint64_t(th.data_file_offset) + uint64_t(e.data_offset)), SEEK_SET) != 0) return false;
        if (e.data_byte_size > 0 && std::fread(outPart.data(), 1, e.data_byte_size, f) != e.data_byte_size) return false;
        return true;
    }
    auto it = secCache.find(si);
    if (it == secCache.end()) {
        std::vector<uint8_t> payload;
        if (!read_rp6_section_payload(f, th, payload)) return false;
        it = secCache.emplace(si, std::move(payload)).first;
    }
    const std::vector<uint8_t>& sec = it->second;
    outPart.assign(sec.begin() + e.data_offset, sec.begin() + e.data_offset + e.data_byte_size);
    return true;
}

// ==================== FX (0x50) Parser & Merger ====================
bool find_fx_entry_index(const Rp6ArchiveHeaders& rp, uint32_t& outEi) {
    int64_t fxLi = -1;
    auto it = rp.name_to_logical.find("FX");
    if (it != rp.name_to_logical.end()) {
        fxLi = it->second;
    } else {
        for (size_t i = 0; i < rp.logicals.size(); ++i) {
            if (((rp.logicals[i].bitfields >> 16) & 0xFFu) == 0x50u) {
                fxLi = static_cast<int64_t>(i);
                break;
            }
        }
    }
    if (fxLi < 0) return false;
    const Rp6LogicalHeader& lh = rp.logicals[static_cast<size_t>(fxLi)];
    if (((lh.bitfields >> 16) & 0xFFu) != 0x50u) return false;
    if ((lh.bitfields & 0xFFu) != 1u) return false;
    if (lh.first_resource >= rp.entries.size()) return false;
    outEi = lh.first_resource;
    return true;
}

bool scan_fx_blob(const std::vector<uint8_t>& data, const std::string& sentinel,
                  size_t& outTrailerPos, bool& outHasSentinel, bool& outHasAnyMgr) {
    size_t pos = 0;
    size_t n = data.size();
    outHasSentinel = false;
    outHasAnyMgr = false;
    while (pos < n) {
        if (data[pos] == 0) break;
        const void* nul1p = std::memchr(data.data() + pos, 0, n - pos);
        if (!nul1p) return false;
        size_t nul1 = size_t(static_cast<const uint8_t*>(nul1p) - data.data());
        size_t nameLen = nul1 - pos;
        if (nameLen == sentinel.size() && std::memcmp(data.data() + pos, sentinel.data(), nameLen) == 0) {
            outHasSentinel = true;
        }
        if (nameLen >= 7 && std::memcmp(data.data() + pos, "mgr_hf_", 7) == 0) {
            outHasAnyMgr = true;
        }
        size_t tagPos = nul1 + 1;
        if (tagPos >= n) return false;
        size_t bodyStart = tagPos + 1;
        if (bodyStart >= n) return false;
        const void* nul2p = std::memchr(data.data() + bodyStart, 0, n - bodyStart);
        if (!nul2p) return false;
        size_t nul2 = size_t(static_cast<const uint8_t*>(nul2p) - data.data());
        pos = nul2 + 1;
    }
    outTrailerPos = pos;
    return true;
}

// ==================== AnimScript (0x42 / 0x43) Parser & Merger ====================
struct ParsedAnimTrack {
    std::string name;
    uint8_t rec_raw[56]{};
    std::vector<AnimEventRaw> events;
    std::string anm_name;
};

struct ParsedAnimScript {
    std::vector<ParsedAnimTrack> tracks;
    std::vector<std::vector<uint8_t>> actions;
};

bool parse_compiled_animscript(const std::vector<uint8_t>& d0, const std::vector<uint8_t>& d1, ParsedAnimScript& out) {
    if (d1.size() < 8) return false;
    uint32_t numTracks = read_u32_le(d1.data());
    uint32_t numActions = read_u32_le(d1.data() + 4);
    size_t pos = 8;
    out.actions.clear();
    out.actions.reserve(numActions);

    for (uint32_t ai = 0; ai < numActions; ++ai) {
        size_t start = pos;
        if (pos + 4 > d1.size()) return false;
        uint32_t ncalls = read_u32_le(d1.data() + pos);
        pos += 4;
        for (uint32_t c = 0; c < ncalls; ++c) {
            const void* fnEnd = std::memchr(d1.data() + pos, 0, d1.size() - pos);
            if (!fnEnd) return false;
            pos = size_t(static_cast<const uint8_t*>(fnEnd) - d1.data()) + 1;
            if (pos + 4 > d1.size()) return false;
            uint32_t nargs = read_u32_le(d1.data() + pos);
            pos += 4;
            for (uint32_t a = 0; a < nargs; ++a) {
                if (pos >= d1.size()) return false;
                uint8_t tag = d1[pos++];
                if (tag == 'i' || tag == 'f') {
                    if (pos + 4 > d1.size()) return false;
                    pos += 4;
                } else if (tag == 's') {
                    const void* sEnd = std::memchr(d1.data() + pos, 0, d1.size() - pos);
                    if (!sEnd) return false;
                    pos = size_t(static_cast<const uint8_t*>(sEnd) - d1.data()) + 1;
                } else if (tag == 'v') {
                    if (pos + 12 > d1.size()) return false;
                    pos += 12;
                } else if (tag == 'b') {
                    if (pos + 1 > d1.size()) return false;
                    pos += 1;
                } else {
                    return false;
                }
            }
        }
        out.actions.emplace_back(d1.begin() + start, d1.begin() + pos);
    }

    std::vector<std::string> anmNames(numTracks);
    for (uint32_t i = 0; i < numTracks; ++i) {
        const void* aEnd = std::memchr(d1.data() + pos, 0, d1.size() - pos);
        if (!aEnd) return false;
        size_t endIdx = size_t(static_cast<const uint8_t*>(aEnd) - d1.data());
        anmNames[i].assign(reinterpret_cast<const char*>(d1.data() + pos), endIdx - pos);
        pos = endIdx + 1;
    }
    if (pos != d1.size()) return false;

    size_t tEnd = size_t(numTracks) * 56;
    if (tEnd > d0.size()) return false;
    uint64_t totalEvents = 0;
    for (uint32_t i = 0; i < numTracks; ++i) {
        totalEvents += read_u32_le(d0.data() + size_t(i) * 56 + 48); // fields[12]
    }
    uint64_t evEnd64 = uint64_t(tEnd) + totalEvents * 12;
    if (evEnd64 > d0.size()) return false;
    size_t evEnd = static_cast<size_t>(evEnd64);
    const uint8_t* strTab = d0.data() + evEnd;
    size_t strTabLen = d0.size() - evEnd;

    out.tracks.clear();
    out.tracks.resize(numTracks);
    size_t evCursor = 0;
    for (uint32_t i = 0; i < numTracks; ++i) {
        ParsedAnimTrack& trk = out.tracks[i];
        std::memcpy(trk.rec_raw, d0.data() + size_t(i) * 56, 56);
        uint32_t sOff = read_u32_le(trk.rec_raw);
        if (sOff >= strTabLen) return false;
        const void* sEnd = std::memchr(strTab + sOff, 0, strTabLen - sOff);
        if (!sEnd) return false;
        size_t sLen = size_t(static_cast<const uint8_t*>(sEnd) - (strTab + sOff));
        trk.name.assign(reinterpret_cast<const char*>(strTab + sOff), sLen);

        uint32_t nEv = read_u32_le(trk.rec_raw + 48);
        trk.events.resize(nEv);
        if (nEv > 0) {
            std::memcpy(trk.events.data(), d0.data() + tEnd + evCursor * 12, size_t(nEv) * 12);
        }
        evCursor += nEv;
        trk.anm_name = std::move(anmNames[i]);
    }
    return true;
}

void serialize_compiled_animscript(ParsedAnimScript& script, std::vector<uint8_t>& outD0, std::vector<uint8_t>& outD1) {
    std::sort(script.tracks.begin(), script.tracks.end(),
              [](const ParsedAnimTrack& a, const ParsedAnimTrack& b) { return a.name < b.name; });

    size_t nTracks = script.tracks.size();
    size_t totalEvs = 0;
    size_t strBytes = 0;
    size_t anmBytes = 0;
    for (const auto& t : script.tracks) {
        totalEvs += t.events.size();
        strBytes += t.name.size() + 1;
        anmBytes += t.anm_name.size() + 1;
    }

    outD0.clear();
    outD0.resize(nTracks * 56 + totalEvs * 12 + strBytes);
    uint8_t* pRec = outD0.data();
    uint8_t* pEv  = outD0.data() + nTracks * 56;
    uint8_t* pStr = outD0.data() + nTracks * 56 + totalEvs * 12;

    uint32_t curStrOff = 0;
    for (auto& t : script.tracks) {
        write_u32_le(t.rec_raw, curStrOff);
        write_u32_le(t.rec_raw + 48, static_cast<uint32_t>(t.events.size()));
        std::memcpy(pRec, t.rec_raw, 56);
        pRec += 56;
        if (!t.events.empty()) {
            size_t eb = t.events.size() * 12;
            std::memcpy(pEv, t.events.data(), eb);
            pEv += eb;
        }
        std::memcpy(pStr, t.name.data(), t.name.size());
        pStr[t.name.size()] = 0;
        pStr += t.name.size() + 1;
        curStrOff += static_cast<uint32_t>(t.name.size() + 1);
    }

    size_t actBlobBytes = 0;
    for (const auto& ab : script.actions) actBlobBytes += ab.size();
    outD1.clear();
    outD1.resize(8 + actBlobBytes + anmBytes);
    write_u32_le(outD1.data(), static_cast<uint32_t>(nTracks));
    write_u32_le(outD1.data() + 4, static_cast<uint32_t>(script.actions.size()));
    uint8_t* pAct = outD1.data() + 8;
    for (const auto& ab : script.actions) {
        if (!ab.empty()) {
            std::memcpy(pAct, ab.data(), ab.size());
            pAct += ab.size();
        }
    }
    for (const auto& t : script.tracks) {
        std::memcpy(pAct, t.anm_name.data(), t.anm_name.size());
        pAct[t.anm_name.size()] = 0;
        pAct += t.anm_name.size() + 1;
    }
}

// ==================== RP6L State Inspection & Dynamic Rewrite ====================
bool contains_ascii(const std::vector<uint8_t>& buf, const char* needle) {
    size_t nlen = std::strlen(needle);
    if (nlen == 0 || buf.size() < nlen) return false;
    const uint8_t* first = buf.data();
    const uint8_t* last = buf.data() + buf.size();
    const uint8_t* nd = reinterpret_cast<const uint8_t*>(needle);
    return std::search(first, last, nd, nd + nlen) != last;
}

TargetState inspect_rp6_state(const std::wstring& targetPath, const PatchFileHeaderV2& hdr, const Rp6PatchSpec& spec) {
    if (!file_exists_w(targetPath)) return STATE_MISSING;
    uint64_t fileSz = 0;
    if (!get_file_size_w(targetPath, fileSz)) return STATE_INCOMPATIBLE;

    // Fast path for exact reference patched output
    uint8_t fastSig[32];
    if (hdr.ref_patched_size > 0 && compute_fast_sig(targetPath, hdr.ref_patched_size, fastSig) &&
        std::memcmp(fastSig, hdr.ref_patched_fast_sig, 32) == 0) {
        return STATE_ALREADY_PATCHED;
    }

    FILE* f = _wfopen(targetPath.c_str(), L"rb");
    if (!f) return STATE_INCOMPATIBLE;

    Rp6ArchiveHeaders rp;
    if (!read_rp6_headers(f, fileSz, rp)) {
        std::fclose(f);
        return STATE_INCOMPATIBLE;
    }

    bool anyClean = false;
    bool anyPatched = false;
    bool anyUpgrade = false;
    std::unordered_map<uint32_t, std::vector<uint8_t>> secCache;

    // 1. Check added logicals (+ stale opposite-blade mgr_hf_* logicals)
    if (!spec.added_logicals.empty() || !spec.replaced_logicals.empty()) {
        std::unordered_set<std::string> expectedAdded;
        expectedAdded.reserve(spec.added_logicals.size());
        for (const auto& add : spec.added_logicals) expectedAdded.insert(add.name);
        for (const auto& kv : rp.name_to_logical) {
            if (kv.first.size() >= 7 && std::memcmp(kv.first.data(), "mgr_hf_", 7) == 0 &&
                !expectedAdded.count(kv.first)) {
                anyUpgrade = true;
                break;
            }
        }
    }
    if (!spec.added_logicals.empty()) {
        size_t presentCnt = 0;
        bool allMatch = true;
        for (const auto& add : spec.added_logicals) {
            for (const auto& ps : add.parts) {
                if (rp.find_section_by_type_id(ps.target_type_id) < 0) {
                    std::fclose(f);
                    return STATE_INCOMPATIBLE;
                }
            }
            auto it = rp.name_to_logical.find(add.name);
            if (it != rp.name_to_logical.end()) {
                ++presentCnt;
                const Rp6LogicalHeader& lh = rp.logicals[it->second];
                uint32_t pCnt = lh.bitfields & 0xFFu;
                if (lh.bitfields != add.lg_bitfields || pCnt != add.parts.size() ||
                    uint64_t(lh.first_resource) + pCnt > rp.entries.size()) {
                    allMatch = false;
                } else {
                    for (uint32_t p = 0; p < pCnt; ++p) {
                        const Rp6EntryHeader& e = rp.entries[lh.first_resource + p];
                        uint32_t si = e.bitfields & 0xFFu;
                        uint8_t mid8 = static_cast<uint8_t>((e.bitfields >> 8) & 0xFFu);
                        if (si >= rp.types.size() ||
                            (rp.types[si].bitfields & 0xFFu) != add.parts[p].target_type_id ||
                            mid8 != add.parts[p].entry_mid8 ||
                            e.data_byte_size != add.parts[p].raw_len) {
                            allMatch = false;
                            break;
                        }
                    }
                }
            }
        }
        if (presentCnt == 0) anyClean = true;
        else if (presentCnt == spec.added_logicals.size() && allMatch) anyPatched = true;
        else anyUpgrade = true;
    }

    // 2. Check FX merge
    if (spec.has_fx) {
        uint32_t fxEi = 0;
        std::vector<uint8_t> fxBytes;
        size_t trailerPos = 0;
        bool hasSentinel = false, hasAnyMgr = false;
        if (!find_fx_entry_index(rp, fxEi) ||
            !read_rp6_part_cached(f, rp, fxEi, secCache, fxBytes) ||
            !scan_fx_blob(fxBytes, spec.fx_sentinel, trailerPos, hasSentinel, hasAnyMgr)) {
            std::fclose(f);
            return STATE_INCOMPATIBLE;
        }
        if (!hasAnyMgr && !hasSentinel) {
            anyClean = true;
        } else if (hasSentinel && trailerPos >= spec.fx_append_raw.size() &&
                   std::memcmp(fxBytes.data() + trailerPos - spec.fx_append_raw.size(),
                               spec.fx_append_raw.data(), spec.fx_append_raw.size()) == 0) {
            anyPatched = true;
        } else {
            anyUpgrade = true;
        }
    }

    // 3. Check AnimScript merges
    for (const auto& am : spec.anim_merges) {
        auto it = rp.name_to_logical.find(am.logical_name);
        if (it == rp.name_to_logical.end()) {
            std::fclose(f);
            return STATE_INCOMPATIBLE;
        }
        const Rp6LogicalHeader& lh = rp.logicals[it->second];
        if ((lh.bitfields & 0xFFu) != 2u || uint64_t(lh.first_resource) + 2 > rp.entries.size()) {
            std::fclose(f);
            return STATE_INCOMPATIBLE;
        }
        std::vector<uint8_t> d0, d1;
        ParsedAnimScript parsed;
        if (!read_rp6_part_cached(f, rp, lh.first_resource, secCache, d0) ||
            !read_rp6_part_cached(f, rp, lh.first_resource + 1, secCache, d1) ||
            !parse_compiled_animscript(d0, d1, parsed)) {
            std::fclose(f);
            return STATE_INCOMPATIBLE;
        }
        std::unordered_map<std::string, size_t> trkMap;
        size_t mgrCount = 0;
        for (size_t i = 0; i < parsed.tracks.size(); ++i) {
            const std::string& tn = parsed.tracks[i].name;
            trkMap[tn] = i;
            if (tn.find("_mgrblade_") != std::string::npos || tn.find("_mgrmura_") != std::string::npos) {
                ++mgrCount;
            }
        }
        if (mgrCount == 0) {
            anyClean = true;
        } else if (mgrCount == am.added_tracks.size()) {
            bool ok = true;
            for (const auto& at : am.added_tracks) {
                auto tit = trkMap.find(at.name);
                if (tit == trkMap.end()) { ok = false; break; }
                const ParsedAnimTrack& got = parsed.tracks[tit->second];
                if (std::memcmp(got.rec_raw + 4, at.rec_raw + 4, 52) != 0 ||
                    got.anm_name != at.anm_name ||
                    got.events.size() != at.events.size()) {
                    ok = false;
                    break;
                }
                for (size_t j = 0; j < at.events.size(); ++j) {
                    const AnimEventRaw& expEv = at.events[j];
                    const AnimEventRaw& gotEv = got.events[j];
                    if (expEv.fx5 != gotEv.fx5 || expEv.eid != gotEv.eid || expEv.p3 != gotEv.p3 || expEv.pad != gotEv.pad) {
                        ok = false;
                        break;
                    }
                    if (expEv.action_idx < 0) {
                        if (gotEv.action_idx != expEv.action_idx) { ok = false; break; }
                    } else {
                        if (gotEv.action_idx < 0 || size_t(gotEv.action_idx) >= parsed.actions.size() ||
                            parsed.actions[size_t(gotEv.action_idx)] != am.action_refs[size_t(expEv.action_idx)].bytes) {
                            ok = false;
                            break;
                        }
                    }
                }
                if (!ok) break;
            }
            if (ok) anyPatched = true;
            else anyUpgrade = true;
        } else {
            anyUpgrade = true;
        }
    }

    // 4. Check replaced logicals (zero-shift cosmetic replacement & blade switching)
    if (!spec.replaced_logicals.empty()) {
        size_t totalRepParts = 0;
        size_t matchedTarget = 0;
        size_t matchedVanilla = 0;
        bool otherMod = false;
        for (const auto& rl : spec.replaced_logicals) {
            auto it = rp.name_to_logical.find(rl.name);
            if (it == rp.name_to_logical.end()) {
                std::fclose(f);
                return STATE_INCOMPATIBLE;
            }
            const Rp6LogicalHeader& lh = rp.logicals[it->second];
            uint32_t pCnt = lh.bitfields & 0xFFu;
            if (pCnt != rl.parts.size() || uint64_t(lh.first_resource) + pCnt > rp.entries.size()) {
                std::fclose(f);
                return STATE_INCOMPATIBLE;
            }
            for (uint32_t p = 0; p < pCnt; ++p) {
                const ReplacedPartSpec& ps = rl.parts[p];
                if (ps.replace_flag == 0) continue;
                ++totalRepParts;
                uint32_t ei = lh.first_resource + p;
                const Rp6EntryHeader& e = rp.entries[ei];
                uint32_t si = e.bitfields & 0xFFu;
                if (si >= rp.types.size() || (rp.types[si].bitfields & 0xFFu) != ps.expected_type_id) {
                    std::fclose(f);
                    return STATE_INCOMPATIBLE;
                }
                std::vector<uint8_t> partData;
                if (!read_rp6_part_cached(f, rp, ei, secCache, partData)) {
                    std::fclose(f);
                    return STATE_INCOMPATIBLE;
                }
                uint8_t gotSha[32];
                sha256_buffer(partData.data(), partData.size(), gotSha);
                if (std::memcmp(gotSha, ps.target_sha256, 32) == 0) {
                    ++matchedTarget;
                } else {
                    bool isAlt = false;
                    for (const auto& altSha : ps.alt_sha256s) {
                        if (std::memcmp(gotSha, altSha.data(), 32) == 0) {
                            isAlt = true;
                            break;
                        }
                    }
                    if (!isAlt && ps.expected_type_id == 0x10u && contains_ascii(partData, "mgr_hf_")) {
                        isAlt = true;
                    }
                    if (isAlt) otherMod = true;
                    else ++matchedVanilla;
                }
            }
        }
        if (otherMod) {
            anyUpgrade = true;
        } else if (totalRepParts > 0 && matchedTarget == totalRepParts) {
            anyPatched = true;
        } else if (totalRepParts > 0 && matchedVanilla == totalRepParts) {
            anyClean = true;
        } else if (totalRepParts > 0) {
            anyUpgrade = true;
        }
    }

    std::fclose(f);
    if (anyUpgrade || (anyClean && anyPatched)) return STATE_NEEDS_UPGRADE;
    if (anyPatched && !anyClean) return STATE_ALREADY_PATCHED;
    if (anyClean && !anyPatched) return STATE_READY_VANILLA;
    return STATE_INCOMPATIBLE;
}

struct SectionBlockLayout {
    bool is_appended = false;
    uint32_t orig_offset = 0;
    uint32_t orig_size = 0;
    uint32_t new_offset = 0;
    const std::vector<uint8_t>* replacement = nullptr;

    uint32_t effective_size() const {
        return replacement ? static_cast<uint32_t>(replacement->size()) : orig_size;
    }
};

uint32_t infer_section_align(const std::vector<SectionBlockLayout>& sortedOrigBlocks) {
    static const uint32_t kCands[4] = {32, 16, 8, 4};
    for (uint32_t cand : kCands) {
        uint64_t cur = 0;
        bool ok = true;
        for (const auto& blk : sortedOrigBlocks) {
            if (uint64_t(blk.orig_offset) != align_up_u64(cur, cand)) {
                ok = false;
                break;
            }
            cur = uint64_t(blk.orig_offset) + uint64_t(blk.orig_size);
        }
        if (ok) return cand;
    }
    return 4;
}

struct PreparedRp6Section {
    enum Mode { COPY_RAW, STREAM_APPEND_UNCOMP, BUFFERED_BLOB } mode = COPY_RAW;
    uint64_t src_file_off = 0;
    uint64_t src_copy_len = 0;
    std::vector<uint8_t> blob; // full compressed/uncompressed blob OR appended tail for STREAM_APPEND_UNCOMP
};

bool apply_rp6_dynamic(FILE* fi, uint64_t fileSz, const Rp6PatchSpec& spec, OutWriter& out) {
    Rp6ArchiveHeaders rp;
    if (!read_rp6_headers(fi, fileSz, rp)) return false;

    const uint32_t origEntryCount = static_cast<uint32_t>(rp.entries.size());
    std::unordered_map<uint32_t, std::vector<uint8_t>> secCache;
    std::unordered_map<uint32_t, std::vector<uint8_t>> replacements;
    std::unordered_map<uint32_t, std::vector<uint8_t>> addedEntryData;

    // 1. Prepare FX merge replacement
    if (spec.has_fx) {
        uint32_t fxEi = 0;
        std::vector<uint8_t> fxOrig;
        size_t trailerPos = 0;
        bool hasSentinel = false, hasAnyMgr = false;
        if (!find_fx_entry_index(rp, fxEi)) return false;
        if (!read_rp6_part_cached(fi, rp, fxEi, secCache, fxOrig)) return false;
        if (!scan_fx_blob(fxOrig, spec.fx_sentinel, trailerPos, hasSentinel, hasAnyMgr)) return false;
        if (hasAnyMgr || hasSentinel) return false;

        std::vector<uint8_t> fxMerged;
        fxMerged.reserve(fxOrig.size() + spec.fx_append_raw.size());
        fxMerged.insert(fxMerged.end(), fxOrig.begin(), fxOrig.begin() + trailerPos);
        fxMerged.insert(fxMerged.end(), spec.fx_append_raw.begin(), spec.fx_append_raw.end());
        fxMerged.insert(fxMerged.end(), fxOrig.begin() + trailerPos, fxOrig.end());
        replacements[fxEi] = std::move(fxMerged);
    }

    // 2. Prepare AnimScript dynamic merges
    for (const auto& am : spec.anim_merges) {
        auto it = rp.name_to_logical.find(am.logical_name);
        if (it == rp.name_to_logical.end()) return false;
        const Rp6LogicalHeader& lh = rp.logicals[it->second];
        if ((lh.bitfields & 0xFFu) != 2u) return false;
        uint32_t p0Ei = lh.first_resource;
        uint32_t p1Ei = lh.first_resource + 1;
        if (p1Ei >= origEntryCount) return false;

        std::vector<uint8_t> d0, d1;
        ParsedAnimScript parsed;
        if (!read_rp6_part_cached(fi, rp, p0Ei, secCache, d0)) return false;
        if (!read_rp6_part_cached(fi, rp, p1Ei, secCache, d1)) return false;
        if (!parse_compiled_animscript(d0, d1, parsed)) return false;

        std::unordered_set<std::string> existingNames;
        existingNames.reserve(parsed.tracks.size() + am.added_tracks.size());
        for (const auto& t : parsed.tracks) existingNames.insert(t.name);

        // Map action references: reuse exact vanilla action or append new action
        std::vector<int32_t> slotToLocal(am.action_refs.size(), -1);
        for (size_t r = 0; r < am.action_refs.size(); ++r) {
            const auto& ref = am.action_refs[r];
            if (ref.preferred_orig_idx >= 0) {
                if (size_t(ref.preferred_orig_idx) < parsed.actions.size() &&
                    parsed.actions[size_t(ref.preferred_orig_idx)] == ref.bytes) {
                    slotToLocal[r] = ref.preferred_orig_idx;
                } else {
                    int32_t found = -1;
                    for (size_t k = 0; k < parsed.actions.size(); ++k) {
                        if (parsed.actions[k] == ref.bytes) {
                            found = static_cast<int32_t>(k);
                            break;
                        }
                    }
                    if (found >= 0) {
                        slotToLocal[r] = found;
                    } else {
                        slotToLocal[r] = static_cast<int32_t>(parsed.actions.size());
                        parsed.actions.push_back(ref.bytes);
                    }
                }
            } else {
                // Newly added mod PlayFx action: append deterministically
                slotToLocal[r] = static_cast<int32_t>(parsed.actions.size());
                parsed.actions.push_back(ref.bytes);
            }
        }

        for (const auto& at : am.added_tracks) {
            if (existingNames.count(at.name)) return false;
            existingNames.insert(at.name);
            ParsedAnimTrack nt;
            nt.name = at.name;
            std::memcpy(nt.rec_raw, at.rec_raw, 56);
            nt.events = at.events;
            for (auto& ev : nt.events) {
                if (ev.action_idx >= 0) {
                    ev.action_idx = slotToLocal[size_t(ev.action_idx)];
                }
            }
            nt.anm_name = at.anm_name;
            parsed.tracks.push_back(std::move(nt));
        }

        std::vector<uint8_t> newD0, newD1;
        serialize_compiled_animscript(parsed, newD0, newD1);
        replacements[p0Ei] = std::move(newD0);
        replacements[p1Ei] = std::move(newD1);
    }

    // 2.5. Prepare direct logical part replacements (zero-shift copy-on-write)
    for (const auto& rl : spec.replaced_logicals) {
        auto it = rp.name_to_logical.find(rl.name);
        if (it == rp.name_to_logical.end()) return false;
        const Rp6LogicalHeader& lh = rp.logicals[it->second];
        uint32_t pCnt = lh.bitfields & 0xFFu;
        if (pCnt != rl.parts.size() || uint64_t(lh.first_resource) + pCnt > origEntryCount) return false;
        for (uint32_t p = 0; p < pCnt; ++p) {
            const ReplacedPartSpec& ps = rl.parts[p];
            if (ps.replace_flag == 0) continue;
            uint32_t ei = lh.first_resource + p;
            uint32_t si = rp.entries[ei].bitfields & 0xFFu;
            if (si >= rp.types.size() || (rp.types[si].bitfields & 0xFFu) != ps.expected_type_id) return false;
            std::vector<uint8_t> rawPart;
            if (!zlib_inflate_exact(ps.z_data.data(), ps.z_data.size(), rawPart, ps.raw_len)) return false;
            uint8_t gotSha[32];
            sha256_buffer(rawPart.data(), rawPart.size(), gotSha);
            if (std::memcmp(gotSha, ps.target_sha256, 32) != 0) return false;
            replacements[ei] = std::move(rawPart);
        }
    }

    // Release cached section payloads before large section processing
    secCache.clear();

    // 3. Register new logical resources (type_id-addressed, zero shift)
    for (const auto& add : spec.added_logicals) {
        if (rp.name_to_logical.count(add.name)) return false;
        uint32_t newLi = static_cast<uint32_t>(rp.logicals.size());
        if (newLi > 0xFFFFu) return false;

        uint32_t nameOff = static_cast<uint32_t>(rp.names_block.size());
        rp.names_block.insert(rp.names_block.end(), add.name.begin(), add.name.end());
        rp.names_block.push_back(0);
        rp.names_indices.push_back(nameOff);
        rp.name_to_logical[add.name] = newLi;

        uint32_t firstRes = static_cast<uint32_t>(rp.entries.size());
        rp.logicals.push_back(Rp6LogicalHeader{add.lg_bitfields, newLi, firstRes});

        for (const auto& ps : add.parts) {
            int secIdx = rp.find_section_by_type_id(ps.target_type_id);
            if (secIdx < 0) return false;
            std::vector<uint8_t> rawPart;
            if (!zlib_inflate_exact(ps.z_data.data(), ps.z_data.size(), rawPart, ps.raw_len)) return false;

            uint32_t ei = static_cast<uint32_t>(rp.entries.size());
            uint32_t bf = ((newLi & 0xFFFFu) << 16) | (uint32_t(ps.entry_mid8) << 8) | uint32_t(secIdx);
            rp.entries.push_back(Rp6EntryHeader{bf, 0, ps.raw_len, 0, 0});
            addedEntryData.emplace(ei, std::move(rawPart));
        }

        rp.main.phys_res_count += static_cast<uint32_t>(add.parts.size());
        rp.main.resource_names_count += 1;
        rp.main.resource_names_block_size += static_cast<uint32_t>(add.name.size() + 1);
        rp.main.log_res_count += 1;
    }

    // 4. Rebuild touched sections and plan streaming layout (mirrors rpack.py write_rpack 1:1)
    const size_t tCount = rp.types.size();
    std::vector<Rp6TypeHeader> newTypes(tCount);
    std::vector<PreparedRp6Section> prepared(tCount);

    for (size_t si = 0; si < tCount; ++si) {
        const Rp6TypeHeader& th = rp.types[si];
        std::vector<uint32_t> origEis, newEis;
        for (uint32_t ei = 0; ei < static_cast<uint32_t>(rp.entries.size()); ++ei) {
            if ((rp.entries[ei].bitfields & 0xFFu) == si) {
                if (ei < origEntryCount) origEis.push_back(ei);
                else newEis.push_back(ei);
            }
        }

        bool hasReplace = false;
        for (uint32_t ei : origEis) {
            if (replacements.count(ei)) { hasReplace = true; break; }
        }

        if (!hasReplace && newEis.empty()) {
            uint64_t rawSz = th.compressed_byte_size > 0 ? th.compressed_byte_size : th.data_byte_size;
            prepared[si].mode = PreparedRp6Section::COPY_RAW;
            prepared[si].src_file_off = th.data_file_offset;
            prepared[si].src_copy_len = rawSz;
            newTypes[si] = th;
            newTypes[si].data_file_offset = 0;
            continue;
        }

        // Deduplicate & sort original blocks by data_offset
        std::vector<SectionBlockLayout> blocks;
        std::unordered_map<uint32_t, size_t> offToBlkIdx;
        std::unordered_map<uint32_t, size_t> entryBlkIdx;

        struct OffSize { uint32_t off; uint32_t sz; };
        std::vector<OffSize> uniqOffs;
        for (uint32_t ei : origEis) {
            const Rp6EntryHeader& e = rp.entries[ei];
            auto it = offToBlkIdx.find(e.data_offset);
            if (it == offToBlkIdx.end()) {
                offToBlkIdx[e.data_offset] = uniqOffs.size();
                uniqOffs.push_back({e.data_offset, e.data_byte_size});
            } else if (uniqOffs[it->second].sz != e.data_byte_size) {
                return false;
            }
        }
        std::sort(uniqOffs.begin(), uniqOffs.end(), [](const OffSize& a, const OffSize& b) { return a.off < b.off; });
        blocks.resize(uniqOffs.size());
        offToBlkIdx.clear();
        for (size_t bi = 0; bi < uniqOffs.size(); ++bi) {
            blocks[bi].is_appended = false;
            blocks[bi].orig_offset = uniqOffs[bi].off;
            blocks[bi].orig_size = uniqOffs[bi].sz;
            offToBlkIdx[uniqOffs[bi].off] = bi;
        }
        for (uint32_t ei : origEis) {
            entryBlkIdx[ei] = offToBlkIdx[rp.entries[ei].data_offset];
        }

        const uint32_t align = infer_section_align(blocks);

        // Zero-RAM streaming append path for large uncompressed sections (e.g. 3.2GB weapons_PC, 2.0GB wasteland_PC)
        if (th.compressed_byte_size == 0 && !hasReplace && !newEis.empty()) {
            uint64_t baseLen = th.data_byte_size;
            uint64_t cur = baseLen;
            std::vector<uint8_t> tail;
            for (uint32_t ei : newEis) {
                const std::vector<uint8_t>& partBytes = addedEntryData[ei];
                uint64_t newOff = align_up_u64(cur, align);
                if (newOff > 0xFFFFFFFFull) return false;
                uint64_t pad = newOff - (baseLen + tail.size());
                tail.insert(tail.end(), static_cast<size_t>(pad), 0);
                tail.insert(tail.end(), partBytes.begin(), partBytes.end());
                cur = newOff + partBytes.size();
                rp.entries[ei].data_offset = static_cast<uint32_t>(newOff);
                rp.entries[ei].data_byte_size = static_cast<uint32_t>(partBytes.size());
            }
            uint64_t payloadLen = align_up_u64(cur, align);
            if (payloadLen > 0xFFFFFFFFull) return false;
            tail.insert(tail.end(), static_cast<size_t>(payloadLen - (baseLen + tail.size())), 0);

            uint32_t usedBlocks = static_cast<uint32_t>(blocks.size() + newEis.size());
            if (usedBlocks > 0xFFFFu) return false;

            prepared[si].mode = PreparedRp6Section::STREAM_APPEND_UNCOMP;
            prepared[si].src_file_off = th.data_file_offset;
            prepared[si].src_copy_len = baseLen;
            prepared[si].blob = std::move(tail);

            newTypes[si].bitfields = th.bitfields;
            newTypes[si].data_file_offset = 0;
            newTypes[si].data_byte_size = static_cast<uint32_t>(payloadLen);
            newTypes[si].compressed_byte_size = 0;
            newTypes[si].resource_count = (th.resource_count & 0xFFFF0000u) | (usedBlocks & 0xFFFFu);
            continue;
        }

        // Standard touched section rebuild (copy-on-write append_replaced=true + deflate level 9)
        for (uint32_t ei : origEis) {
            auto rit = replacements.find(ei);
            if (rit == replacements.end()) continue;
            size_t bi = entryBlkIdx[ei];
            size_t users = 0;
            for (uint32_t oei : origEis) {
                if (entryBlkIdx[oei] == bi) ++users;
            }
            if (users == 1 && rit->second.size() == blocks[bi].orig_size) {
                blocks[bi].replacement = &rit->second;
            } else {
                SectionBlockLayout nb;
                nb.is_appended = true;
                nb.orig_offset = 0;
                nb.orig_size = blocks[bi].orig_size;
                nb.replacement = &rit->second;
                entryBlkIdx[ei] = blocks.size();
                blocks.push_back(nb);
            }
        }
        for (uint32_t ei : newEis) {
            SectionBlockLayout nb;
            nb.is_appended = true;
            nb.orig_offset = 0;
            nb.orig_size = 0;
            nb.replacement = &addedEntryData[ei];
            entryBlkIdx[ei] = blocks.size();
            blocks.push_back(nb);
        }

        uint64_t cur = 0;
        for (auto& blk : blocks) {
            if (!blk.is_appended) {
                if (uint64_t(blk.orig_offset) < cur) return false;
                blk.new_offset = blk.orig_offset;
            } else {
                uint64_t noff = align_up_u64(cur, align);
                if (noff > 0xFFFFFFFFull) return false;
                blk.new_offset = static_cast<uint32_t>(noff);
            }
            cur = uint64_t(blk.new_offset) + uint64_t(blk.effective_size());
        }
        uint64_t payloadLen = align_up_u64(cur, align);
        if (payloadLen > 0xFFFFFFFFull) return false;

        std::vector<uint8_t> origPayload;
        if (!read_rp6_section_payload(fi, th, origPayload)) return false;

        std::vector<uint8_t> newPayload;
        newPayload.resize(static_cast<size_t>(payloadLen), 0);
        for (const auto& blk : blocks) {
            uint32_t eff = blk.effective_size();
            if (eff == 0) continue;
            if (blk.replacement) {
                std::memcpy(newPayload.data() + blk.new_offset, blk.replacement->data(), eff);
            } else {
                if (uint64_t(blk.orig_offset) + eff > origPayload.size()) return false;
                std::memcpy(newPayload.data() + blk.new_offset, origPayload.data() + blk.orig_offset, eff);
            }
        }
        std::vector<uint8_t>().swap(origPayload);

        std::unordered_set<size_t> distinctUsedBlocks;
        for (uint32_t ei : origEis) {
            size_t bi = entryBlkIdx[ei];
            rp.entries[ei].data_offset = blocks[bi].new_offset;
            rp.entries[ei].data_byte_size = blocks[bi].effective_size();
            distinctUsedBlocks.insert(bi);
        }
        for (uint32_t ei : newEis) {
            size_t bi = entryBlkIdx[ei];
            rp.entries[ei].data_offset = blocks[bi].new_offset;
            rp.entries[ei].data_byte_size = blocks[bi].effective_size();
            distinctUsedBlocks.insert(bi);
        }
        if (distinctUsedBlocks.size() > 0xFFFFu) return false;

        prepared[si].mode = PreparedRp6Section::BUFFERED_BLOB;
        if (th.compressed_byte_size > 0) {
            if (!zlib_deflate_level9(newPayload.data(), newPayload.size(), prepared[si].blob)) return false;
            std::vector<uint8_t>().swap(newPayload);
            newTypes[si].compressed_byte_size = static_cast<uint32_t>(prepared[si].blob.size());
        } else {
            prepared[si].blob = std::move(newPayload);
            newTypes[si].compressed_byte_size = 0;
        }
        newTypes[si].bitfields = th.bitfields;
        newTypes[si].data_file_offset = 0;
        newTypes[si].data_byte_size = static_cast<uint32_t>(payloadLen);
        newTypes[si].resource_count = (th.resource_count & 0xFFFF0000u) |
                                      (static_cast<uint32_t>(distinctUsedBlocks.size()) & 0xFFFFu);
    }

    // Free uncompressed added part buffers once all buffered sections are built
    // (STREAM_APPEND_UNCOMP already copied its tail into prepared[si].blob)
    addedEntryData.clear();
    replacements.clear();

    // 5. Finalize section file offsets and stream output
    uint64_t cursor = rp.header_byte_size();
    for (size_t si = 0; si < tCount; ++si) {
        if (cursor > 0xFFFFFFFFull) return false;
        newTypes[si].data_file_offset = static_cast<uint32_t>(cursor);
        uint64_t diskSz = newTypes[si].compressed_byte_size > 0 ? newTypes[si].compressed_byte_size : newTypes[si].data_byte_size;
        cursor += diskSz;
    }

    if (!out.write(&rp.main, sizeof(rp.main))) return false;
    if (tCount > 0 && !out.write(newTypes.data(), tCount * sizeof(Rp6TypeHeader))) return false;
    if (!rp.entries.empty() && !out.write(rp.entries.data(), rp.entries.size() * sizeof(Rp6EntryHeader))) return false;
    if (!rp.logicals.empty() && !out.write(rp.logicals.data(), rp.logicals.size() * sizeof(Rp6LogicalHeader))) return false;
    if (!rp.names_indices.empty() && !out.write(rp.names_indices.data(), rp.names_indices.size() * sizeof(uint32_t))) return false;
    if (!rp.names_block.empty() && !out.write(rp.names_block.data(), rp.names_block.size())) return false;

    const size_t kStreamChunk = 4 * 1024 * 1024;
    std::vector<uint8_t> copyBuf(kStreamChunk);

    for (size_t si = 0; si < tCount; ++si) {
        if (out.written != uint64_t(newTypes[si].data_file_offset)) {
            std::printf("[ERR] Section %zu offset mismatch (written=%llu expected=%u)\n",
                        si, (unsigned long long)out.written, newTypes[si].data_file_offset);
            return false;
        }
        const PreparedRp6Section& ps = prepared[si];
        if (ps.mode == PreparedRp6Section::COPY_RAW || ps.mode == PreparedRp6Section::STREAM_APPEND_UNCOMP) {
            if (_fseeki64(fi, int64_t(ps.src_file_off), SEEK_SET) != 0) return false;
            uint64_t rem = ps.src_copy_len;
            while (rem > 0) {
                size_t n = static_cast<size_t>(rem < kStreamChunk ? rem : kStreamChunk);
                if (std::fread(copyBuf.data(), 1, n, fi) != n) return false;
                if (!out.write(copyBuf.data(), n)) return false;
                rem -= n;
            }
            if (ps.mode == PreparedRp6Section::STREAM_APPEND_UNCOMP && !ps.blob.empty()) {
                if (!out.write(ps.blob.data(), ps.blob.size())) return false;
            }
        } else {
            if (!ps.blob.empty() && !out.write(ps.blob.data(), ps.blob.size())) return false;
        }
        std::vector<uint8_t>().swap(prepared[si].blob);
    }

    return out.written == cursor;
}

// ==================== ABDM (.mp) Dynamic Reader, Checker & Merger ====================
struct AbdmIdxEntry {
    uint32_t hash;
    uint32_t off;
    uint32_t l1;
    uint32_t l2;
};

struct AbdmHeaderInfo {
    uint32_t sec_count = 0;
    uint32_t hdr_off = 0;
    int str_sec_idx = -1;
    int mat_sec_idx = -1;
    uint32_t str_count = 0;
    uint32_t str_table_off = 0;
    uint32_t mat_count = 0;
    uint32_t mat_table_off = 0;
};

bool read_abdm_header_info(FILE* f, uint64_t fileSz, AbdmHeaderInfo& info) {
    if (fileSz < 16 || fileSz > (512ull << 20)) return false;
    if (_fseeki64(f, 0, SEEK_SET) != 0) return false;
    uint8_t top[16];
    if (std::fread(top, 1, 16, f) != 16) return false;
    if (std::memcmp(top, "ABDM", 4) != 0) return false;
    info.sec_count = read_u32_le(top + 4);
    info.hdr_off = read_u32_le(top + 8);
    if (info.sec_count == 0 || info.sec_count > 64) return false;
    if (uint64_t(info.hdr_off) + uint64_t(info.sec_count) * 48 > fileSz) return false;

    if (_fseeki64(f, int64_t(info.hdr_off), SEEK_SET) != 0) return false;
    std::vector<uint8_t> dir(size_t(info.sec_count) * 48);
    if (std::fread(dir.data(), 1, dir.size(), f) != dir.size()) return false;

    info.str_sec_idx = -1;
    info.mat_sec_idx = -1;
    for (uint32_t i = 0; i < info.sec_count; ++i) {
        const uint8_t* p = dir.data() + size_t(i) * 48;
        const void* nul = std::memchr(p, 0, 32);
        size_t nlen = nul ? size_t(static_cast<const uint8_t*>(nul) - p) : 32;
        std::string sname(reinterpret_cast<const char*>(p), nlen);
        uint32_t c1 = read_u32_le(p + 32);
        uint32_t doff = read_u32_le(p + 40);
        if (sname == "strings") {
            info.str_sec_idx = static_cast<int>(i);
            info.str_count = c1;
            info.str_table_off = doff;
        } else if (sname == "materials") {
            info.mat_sec_idx = static_cast<int>(i);
            info.mat_count = c1;
            info.mat_table_off = doff;
        }
    }
    if (info.str_sec_idx < 0 || info.mat_sec_idx < 0) return false;
    if (uint64_t(info.str_table_off) + uint64_t(info.str_count) * 16 > fileSz) return false;
    if (uint64_t(info.mat_table_off) + uint64_t(info.mat_count) * 16 > fileSz) return false;
    return true;
}

TargetState inspect_abdm_state(const std::wstring& targetPath, const PatchFileHeaderV2& hdr, const AbdmPatchSpec& spec) {
    if (!file_exists_w(targetPath)) return STATE_MISSING;
    uint64_t fileSz = 0;
    if (!get_file_size_w(targetPath, fileSz)) return STATE_INCOMPATIBLE;

    uint8_t fastSig[32];
    if (hdr.ref_patched_size > 0 && compute_fast_sig(targetPath, hdr.ref_patched_size, fastSig) &&
        std::memcmp(fastSig, hdr.ref_patched_fast_sig, 32) == 0) {
        return STATE_ALREADY_PATCHED;
    }

    FILE* f = _wfopen(targetPath.c_str(), L"rb");
    if (!f) return STATE_INCOMPATIBLE;
    AbdmHeaderInfo info;
    if (!read_abdm_header_info(f, fileSz, info)) {
        std::fclose(f);
        return STATE_INCOMPATIBLE;
    }

    std::vector<AbdmIdxEntry> mats(info.mat_count);
    if (_fseeki64(f, int64_t(info.mat_table_off), SEEK_SET) != 0 ||
        (info.mat_count > 0 && std::fread(mats.data(), 16, info.mat_count, f) != info.mat_count)) {
        std::fclose(f);
        return STATE_INCOMPATIBLE;
    }

    std::unordered_map<uint32_t, AbdmIdxEntry> matByHash;
    matByHash.reserve(info.mat_count);
    for (const auto& m : mats) matByHash[m.hash] = m;

    bool hasStale = false;
    for (uint32_t sh : spec.stale_mat_hashes) {
        if (matByHash.find(sh) != matByHash.end()) {
            hasStale = true;
            break;
        }
    }

    size_t matTotal = 0, matPresent = 0;
    bool allBytesMatch = true;
    for (const auto& op : spec.ops) {
        if (op.op_code != 2) continue;
        ++matTotal;
        auto it = matByHash.find(op.hash);
        if (it != matByHash.end()) {
            ++matPresent;
            if (it->second.l1 != op.payload.size() ||
                uint64_t(it->second.off) + it->second.l1 > fileSz) {
                allBytesMatch = false;
            } else {
                std::vector<uint8_t> curBlob(op.payload.size());
                if (_fseeki64(f, int64_t(it->second.off), SEEK_SET) != 0 ||
                    std::fread(curBlob.data(), 1, curBlob.size(), f) != curBlob.size() ||
                    curBlob != op.payload) {
                    allBytesMatch = false;
                }
            }
        }
    }
    std::fclose(f);

    if (hasStale) return STATE_NEEDS_UPGRADE;
    if (matPresent == 0) return STATE_READY_VANILLA;
    if (matPresent == matTotal && allBytesMatch) return STATE_ALREADY_PATCHED;
    return STATE_NEEDS_UPGRADE;
}

bool apply_abdm_dynamic(FILE* fi, uint64_t fileSz, const AbdmPatchSpec& spec, OutWriter& out) {
    AbdmHeaderInfo info;
    if (!read_abdm_header_info(fi, fileSz, info)) return false;

    std::vector<uint8_t> buf(static_cast<size_t>(fileSz));
    if (_fseeki64(fi, 0, SEEK_SET) != 0) return false;
    if (std::fread(buf.data(), 1, buf.size(), fi) != buf.size()) return false;

    std::vector<AbdmIdxEntry> strEntries(info.str_count);
    std::vector<AbdmIdxEntry> matEntries(info.mat_count);
    if (info.str_count > 0) std::memcpy(strEntries.data(), buf.data() + info.str_table_off, size_t(info.str_count) * 16);
    if (info.mat_count > 0) std::memcpy(matEntries.data(), buf.data() + info.mat_table_off, size_t(info.mat_count) * 16);

    std::unordered_set<uint32_t> strHashes, matHashes;
    strHashes.reserve(info.str_count + 64);
    matHashes.reserve(info.mat_count + 64);
    for (const auto& e : strEntries) strHashes.insert(e.hash);
    for (const auto& e : matEntries) matHashes.insert(e.hash);

    for (const auto& op : spec.ops) {
        if (op.op_code == 1) {
            if (strHashes.count(op.hash)) continue;
            uint32_t off = static_cast<uint32_t>(buf.size());
            uint32_t len = static_cast<uint32_t>(op.payload.size());
            buf.insert(buf.end(), op.payload.begin(), op.payload.end());
            strEntries.push_back({op.hash, off, len, len});
            strHashes.insert(op.hash);
        } else if (op.op_code == 2) {
            if (matHashes.count(op.hash)) return false;
            while (buf.size() % 4 != 0) buf.push_back(0);
            uint32_t moff = static_cast<uint32_t>(buf.size());
            uint32_t mlen = static_cast<uint32_t>(op.payload.size());
            buf.insert(buf.end(), op.payload.begin(), op.payload.end());
            matEntries.push_back({op.hash, moff, mlen, mlen});
            matHashes.insert(op.hash);
        }
    }

    std::sort(strEntries.begin(), strEntries.end(), [](const AbdmIdxEntry& a, const AbdmIdxEntry& b) { return a.hash < b.hash; });
    std::sort(matEntries.begin(), matEntries.end(), [](const AbdmIdxEntry& a, const AbdmIdxEntry& b) { return a.hash < b.hash; });

    while (buf.size() % 4 != 0) buf.push_back(0);
    uint32_t newStrTableOff = static_cast<uint32_t>(buf.size());
    size_t strTabBytes = strEntries.size() * sizeof(AbdmIdxEntry);
    buf.resize(buf.size() + strTabBytes);
    if (strTabBytes > 0) std::memcpy(buf.data() + newStrTableOff, strEntries.data(), strTabBytes);

    uint32_t newMatTableOff = static_cast<uint32_t>(buf.size());
    size_t matTabBytes = matEntries.size() * sizeof(AbdmIdxEntry);
    buf.resize(buf.size() + matTabBytes);
    if (matTabBytes > 0) std::memcpy(buf.data() + newMatTableOff, matEntries.data(), matTabBytes);

    uint8_t* strHdr = buf.data() + info.hdr_off + size_t(info.str_sec_idx) * 48 + 32;
    write_u32_le(strHdr + 0, static_cast<uint32_t>(strEntries.size()));
    write_u32_le(strHdr + 4, static_cast<uint32_t>(strEntries.size()));
    write_u32_le(strHdr + 8, newStrTableOff);

    uint8_t* matHdr = buf.data() + info.hdr_off + size_t(info.mat_sec_idx) * 48 + 32;
    write_u32_le(matHdr + 0, static_cast<uint32_t>(matEntries.size()));
    write_u32_le(matHdr + 4, static_cast<uint32_t>(matEntries.size()));
    write_u32_le(matHdr + 8, newMatTableOff);

    return out.write(buf.data(), buf.size());
}

// ==================== Unified CLI Commands ====================
struct LoadedPatch {
    std::vector<uint8_t> raw;
    PatchFileHeaderV2 hdr{};
    Rp6PatchSpec rp6;
    AbdmPatchSpec abdm;
};

int load_and_parse_patch(const std::wstring& patchPath, LoadedPatch& lp) {
    BufReader br{};
    int rc = load_patch_v2(patchPath, lp.raw, lp.hdr, br);
    if (rc != 0) return rc;
    bool ok = (lp.hdr.format == 1) ? parse_rp6_patch_spec(br, lp.rp6) : parse_abdm_patch_spec(br, lp.abdm);
    if (!ok) {
        std::printf("[ERR] Malformed patch specification.\n");
        return 2;
    }
    return 0;
}

TargetState inspect_target_state(const LoadedPatch& lp, const std::wstring& path) {
    if (lp.hdr.format == 1) return inspect_rp6_state(path, lp.hdr, lp.rp6);
    return inspect_abdm_state(path, lp.hdr, lp.abdm);
}

int build_patched_file(const LoadedPatch& lp, const std::wstring& cleanSrcPath, const std::wstring& outPath, uint64_t& outSize, uint8_t outSha[32]) {
    TargetState srcState = inspect_target_state(lp, cleanSrcPath);
    if (srcState != STATE_READY_VANILLA) {
        std::printf("[ERR] Source archive is not a clean compatible Dying Light container (state=%d).\n", int(srcState));
        return 20;
    }
    uint64_t srcSz = 0;
    if (!get_file_size_w(cleanSrcPath, srcSz)) return 3;

    FILE* fi = _wfopen(cleanSrcPath.c_str(), L"rb");
    if (!fi) {
        std::printf("[ERR] Cannot open source archive for reading.\n");
        return 3;
    }
    OutWriter out;
    if (!out.open(outPath)) {
        std::fclose(fi);
        std::printf("[ERR] Cannot open output file for writing (errno=%d win32=%lu).\n", errno, (unsigned long)GetLastError());
        return 3;
    }

    bool ok = (lp.hdr.format == 1)
                ? apply_rp6_dynamic(fi, srcSz, lp.rp6, out)
                : apply_abdm_dynamic(fi, srcSz, lp.abdm, out);
    std::fclose(fi);

    if (!ok) {
        out.abort_and_close(outPath);
        std::printf("[ERR] Failed while injecting dynamic container patch.\n");
        return 4;
    }

    outSize = out.written;
    if (!out.finish(outSha)) {
        _wremove(outPath.c_str());
        std::printf("[ERR] Failed flushing output archive.\n");
        return 4;
    }

    // Structural post-write readback verification across all regional/CDK variants
    TargetState postState = inspect_target_state(lp, outPath);
    if (postState != STATE_ALREADY_PATCHED) {
        _wremove(outPath.c_str());
        std::printf("[ERR] Post-write structural verification failed (state=%d).\n", int(postState));
        return 5;
    }
    return 0;
}

// Pure read-only status check:
//   0  = target is already patched (current spec)
//   1  = target is clean compatible container (any Steam region / retail CDK depot)
//   2  = target has older/partial mod entries (can re-patch from .backup-vanilla)
//   10 = target missing
//   20 = target corrupted or incompatible format
int cmd_check(const std::wstring& patchPath, const std::wstring& targetPath) {
    LoadedPatch lp;
    int lrc = load_and_parse_patch(patchPath, lp);
    if (lrc != 0) return lrc;

    TargetState st = inspect_target_state(lp, targetPath);
    if (st == STATE_MISSING) return 10;
    if (st == STATE_ALREADY_PATCHED) {
        std::printf("[SKIP] Already patched\n");
        return 0;
    }
    if (st == STATE_READY_VANILLA) {
        std::printf("[VANILLA] Compatible archive ready to patch\n");
        return 1;
    }
    if (st == STATE_NEEDS_UPGRADE) {
        std::printf("[UPGRADE] Existing mod entries need update from backup\n");
        return 2;
    }
    std::printf("[MISMATCH] Corrupt or unrecognized container format.\n");
    return 20;
}

int cmd_build(const std::wstring& patchPath, const std::wstring& vanillaSrcPath, const std::wstring& outPath) {
    LoadedPatch lp;
    int lrc = load_and_parse_patch(patchPath, lp);
    if (lrc != 0) return lrc;

    uint64_t totalWritten = 0;
    uint8_t outSha[32];
    int brc = build_patched_file(lp, vanillaSrcPath, outPath, totalWritten, outSha);
    if (brc != 0) return brc;

    std::printf("[OK] Patched (%llu B, sha256:%s)\n",
                (unsigned long long)totalWritten, hex_short(outSha).c_str());
    return 0;
}

int cmd_apply(const std::wstring& patchPath, const std::wstring& targetPath) {
    if (!file_exists_w(targetPath)) return 10;

    LoadedPatch lp;
    int lrc = load_and_parse_patch(patchPath, lp);
    if (lrc != 0) return lrc;

    TargetState curState = inspect_target_state(lp, targetPath);
    if (curState == STATE_ALREADY_PATCHED) {
        std::printf("[SKIP] Already patched\n");
        return 0;
    }

    std::wstring backupPath = targetPath + L".backup-vanilla";
    if (curState == STATE_READY_VANILLA) {
        uint64_t targetSz = 0;
        uint8_t targetFp[32];
        if (!compute_sampled_fingerprint(targetPath, targetSz, targetFp)) {
            std::printf("[ERR] Cannot read target archive for backup verification.\n");
            return 3;
        }
        bool needFreshBackup = true;
        if (file_exists_w(backupPath)) {
            uint64_t bkSz = 0;
            uint8_t bkFp[32];
            TargetState bkState = inspect_target_state(lp, backupPath);
            if (bkState == STATE_READY_VANILLA &&
                compute_sampled_fingerprint(backupPath, bkSz, bkFp) &&
                bkSz == targetSz &&
                std::memcmp(bkFp, targetFp, 32) == 0) {
                needFreshBackup = false;
            } else {
                std::wstring stalePath = backupPath + L".stale-" + make_timestamp_suffix_w();
                if (!atomic_replace_with_retry(backupPath, stalePath)) {
                    std::printf("[ERR] Failed to archive stale .backup-vanilla before refreshing.\n");
                    return 3;
                }
                std::printf("[INFO] Archived outdated .backup-vanilla -> refreshed from current vanilla archive.\n");
            }
        }
        if (needFreshBackup) {
            if (!copy_file_verified(targetPath, backupPath, targetSz)) {
                std::printf("[ERR] Failed to create .backup-vanilla backup (check disk space / permissions).\n");
                return 3;
            }
        }
    } else if (file_exists_w(backupPath)) {
        TargetState bkState = inspect_target_state(lp, backupPath);
        if (bkState != STATE_READY_VANILLA) {
            std::printf("[ERR] Existing .backup-vanilla is not a clean compatible container (state=%d).\n", int(bkState));
            return 20;
        }
    } else {
        std::printf("[ERR] Target archive cannot be patched without a clean .backup-vanilla (state=%d).\n", int(curState));
        return 20;
    }

    std::wstring tmpOut = targetPath + L".tmp-hf-patch";
    uint64_t totalWritten = 0;
    uint8_t outSha[32];
    int brc = build_patched_file(lp, backupPath, tmpOut, totalWritten, outSha);
    if (brc != 0) return brc;

    if (!atomic_replace_with_retry(tmpOut, targetPath)) {
        _wremove(tmpOut.c_str());
        std::printf("[ERR] Cannot replace target file (make sure DyingLightGame.exe is closed).\n");
        return 6;
    }

    std::printf("[OK] Patched (%llu B, sha256:%s)\n",
                (unsigned long long)totalWritten, hex_short(outSha).c_str());
    return 0;
}

int cmd_restore(const std::wstring& targetPath) {
    std::wstring backupPath = targetPath + L".backup-vanilla";
    if (!file_exists_w(backupPath)) {
        std::printf("[SKIP] No .backup-vanilla found.\n");
        return 0;
    }
    uint64_t bkSz = 0;
    if (!get_file_size_w(backupPath, bkSz) || bkSz == 0) {
        std::printf("[ERR] Backup file is empty or unreadable.\n");
        return 3;
    }
    if (!atomic_replace_with_retry(backupPath, targetPath)) {
        std::printf("[ERR] Failed to restore backup (make sure DyingLightGame.exe is closed).\n");
        return 6;
    }
    uint8_t sha[32];
    if (compute_full_sha256(targetPath, sha)) {
        std::printf("[OK] Restored vanilla (%llu B, sha256:%s)\n",
                    (unsigned long long)bkSz, hex_short(sha).c_str());
    } else {
        std::printf("[OK] Restored vanilla (%llu B)\n", (unsigned long long)bkSz);
    }
    return 0;
}

} // namespace

extern "C" int wmain(int argc, wchar_t** argv) {
    if (!argv || argc < 3) {
        std::printf(
            "Usage:\n"
            "  hf_blades_patcher.exe check   <patch.hfbp> <target_file>\n"
            "  hf_blades_patcher.exe build   <patch.hfbp> <vanilla_src> <out_file>\n"
            "  hf_blades_patcher.exe apply   <patch.hfbp> <target_file>\n"
            "  hf_blades_patcher.exe restore <target_file>\n");
        return 1;
    }

    std::wstring mode = argv[1];
    int rc = 1;
    if (mode == L"check" && argc == 4) {
        rc = cmd_check(argv[2], argv[3]);
    } else if (mode == L"build" && argc == 5) {
        rc = cmd_build(argv[2], argv[3], argv[4]);
    } else if (mode == L"apply" && argc == 4) {
        rc = cmd_apply(argv[2], argv[3]);
    } else if (mode == L"restore" && argc == 3) {
        rc = cmd_restore(argv[2]);
    } else {
        std::printf("[ERR] Invalid arguments.\n");
    }

    return rc;
}
