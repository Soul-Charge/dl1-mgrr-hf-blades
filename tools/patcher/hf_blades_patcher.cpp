// hf_blades_patcher.cpp
// Zero-dependency x64 incremental container patcher for DL1 x MGRR HF Blades.
// Supports RP6L (.rpack) pure section-append patches and ABDM (.mp) incremental patches
// without redistributing any vanilla game payload bytes.
//
// Features:
// - Full UTF-16 wide-path support on Windows (safe with Chinese/non-ASCII paths)
// - 64-bit file offsets (_fseeki64 / uint64_t) for >2 GB archives (weapons_PC.rpack 3.2 GB)
// - Built-in streaming SHA-256 verification of both vanilla input and patched output
// - Automatic .backup-vanilla creation, idempotent re-runs, and atomic temp-file replacement

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <zlib.h>

#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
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

std::string hex_short(const uint8_t h[32]) {
    char buf[17];
    for (int i = 0; i < 8; ++i) std::snprintf(buf + i * 2, 3, "%02x", h[i]);
    buf[16] = 0;
    return std::string(buf);
}

// ==================== File Helpers ====================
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

// Compute fast fingerprint: SHA256 of first min(65536, fileSize) bytes + last min(65536, fileSize) bytes + u64 fileSize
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

bool copy_file_and_sha256(const std::wstring& src, const std::wstring& dst, uint8_t outSha[32]) {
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
    Sha256Ctx ctx;
    sha256_init(ctx);
    const size_t kBufSz = 4 * 1024 * 1024;
    std::vector<uint8_t> buf(kBufSz);
    while (true) {
        size_t n = std::fread(buf.data(), 1, kBufSz, fi);
        if (n > 0) {
            sha256_update(ctx, buf.data(), n);
            if (std::fwrite(buf.data(), 1, n, fo) != n) {
                std::printf("[ERR] fwrite failed while creating backup (errno=%d win32=%lu)\n", errno, (unsigned long)GetLastError());
                std::fclose(fi);
                std::fclose(fo);
                _wremove(tmp.c_str());
                return false;
            }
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
    sha256_final(ctx, outSha);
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

// Binary reader over patch buffer
struct BufReader {
    const uint8_t* p;
    size_t len;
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
};

bool zlib_inflate_exact(const uint8_t* src, size_t srcLen, std::vector<uint8_t>& dst, size_t rawLen) {
    dst.resize(rawLen);
    if (rawLen == 0) return true;
    uLongf destLen = static_cast<uLongf>(rawLen);
    int rc = uncompress(dst.data(), &destLen, src, static_cast<uLong>(srcLen));
    return (rc == Z_OK && destLen == static_cast<uLongf>(rawLen));
}

bool zlib_deflate_level9(const uint8_t* src, size_t srcLen, std::vector<uint8_t>& dst) {
    uLong bound = compressBound(static_cast<uLong>(srcLen));
    dst.resize(bound);
    uLongf destLen = bound;
    int rc = compress2(dst.data(), &destLen, src, static_cast<uLong>(srcLen), 9);
    if (rc != Z_OK) return false;
    dst.resize(destLen);
    return true;
}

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

struct PatchFileHeader {
    char magic[4];           // "HFBP"
    uint16_t version;        // 1
    uint16_t format;         // 1 = RP6L, 2 = RAW_PATCH
    uint64_t orig_size;
    uint8_t orig_fast_sig[32];
    uint8_t orig_full_sha[32];
    uint64_t patched_size;
    uint8_t patched_fast_sig[32];
    uint8_t patched_full_sha[32];
};
#pragma pack(pop)

// ==================== Apply RP6L Patch (format = 1) ====================
bool apply_rp6_patch(FILE* fi, BufReader& br, OutWriter& out) {
    Rp6MainHeader origMain{};
    if (_fseeki64(fi, 0, SEEK_SET) != 0) return false;
    if (std::fread(&origMain, sizeof(origMain), 1, fi) != 1) return false;
    if (std::memcmp(origMain.magic, "RP6L", 4) != 0) return false;

    uint32_t tCount = origMain.phys_res_type_count;
    uint32_t eCount = origMain.phys_res_count;
    uint32_t nCount = origMain.resource_names_count;
    uint32_t nBlkSz = origMain.resource_names_block_size;

    std::vector<Rp6TypeHeader> origTypes(tCount);
    if (tCount > 0 && std::fread(origTypes.data(), sizeof(Rp6TypeHeader), tCount, fi) != tCount) return false;

    std::vector<uint8_t> entriesBuf(size_t(eCount) * 16);
    if (eCount > 0 && std::fread(entriesBuf.data(), 1, entriesBuf.size(), fi) != entriesBuf.size()) return false;

    std::vector<uint8_t> logicalsBuf(size_t(nCount) * 12);
    if (nCount > 0 && std::fread(logicalsBuf.data(), 1, logicalsBuf.size(), fi) != logicalsBuf.size()) return false;

    std::vector<uint8_t> nameIdxBuf(size_t(nCount) * 4);
    if (nCount > 0 && std::fread(nameIdxBuf.data(), 1, nameIdxBuf.size(), fi) != nameIdxBuf.size()) return false;

    std::vector<uint8_t> namesBlk(nBlkSz);
    if (nBlkSz > 0 && std::fread(namesBlk.data(), 1, nBlkSz, fi) != nBlkSz) return false;

    // Read incremental header mutations from patch
    Rp6MainHeader newMain{};
    if (!br.read_pod(newMain)) return false;
    if (newMain.phys_res_type_count != tCount) return false;

    std::vector<Rp6TypeHeader> newTypes(tCount);
    for (uint32_t i = 0; i < tCount; ++i) {
        if (!br.read_pod(newTypes[i])) return false;
    }

    uint32_t modEntryCount = 0;
    if (!br.read_pod(modEntryCount)) return false;
    for (uint32_t i = 0; i < modEntryCount; ++i) {
        uint32_t idx = 0;
        uint8_t raw16[16];
        if (!br.read_pod(idx) || !br.read_bytes(raw16, 16)) return false;
        if (idx >= eCount) return false;
        std::memcpy(entriesBuf.data() + size_t(idx) * 16, raw16, 16);
    }

    uint32_t addEntryCount = 0;
    if (!br.read_pod(addEntryCount)) return false;
    if (eCount + addEntryCount != newMain.phys_res_count) return false;
    if (addEntryCount > 0) {
        std::vector<uint8_t> addEnt;
        if (!br.read_vec(addEnt, size_t(addEntryCount) * 16)) return false;
        entriesBuf.insert(entriesBuf.end(), addEnt.begin(), addEnt.end());
    }

    uint32_t addLogCount = 0;
    if (!br.read_pod(addLogCount)) return false;
    if (nCount + addLogCount != newMain.resource_names_count) return false;
    if (addLogCount > 0) {
        std::vector<uint8_t> addLog, addNIdx;
        if (!br.read_vec(addLog, size_t(addLogCount) * 12)) return false;
        if (!br.read_vec(addNIdx, size_t(addLogCount) * 4)) return false;
        logicalsBuf.insert(logicalsBuf.end(), addLog.begin(), addLog.end());
        nameIdxBuf.insert(nameIdxBuf.end(), addNIdx.begin(), addNIdx.end());
    }

    uint32_t addNamesBlobLen = 0;
    if (!br.read_pod(addNamesBlobLen)) return false;
    if (nBlkSz + addNamesBlobLen != newMain.resource_names_block_size) return false;
    if (addNamesBlobLen > 0) {
        std::vector<uint8_t> addNames;
        if (!br.read_vec(addNames, addNamesBlobLen)) return false;
        namesBlk.insert(namesBlk.end(), addNames.begin(), addNames.end());
    }

    // Write assembled new RP6L header
    if (!out.write(&newMain, sizeof(newMain))) return false;
    if (tCount > 0 && !out.write(newTypes.data(), sizeof(Rp6TypeHeader) * tCount)) return false;
    if (!out.write(entriesBuf.data(), entriesBuf.size())) return false;
    if (!out.write(logicalsBuf.data(), logicalsBuf.size())) return false;
    if (!out.write(nameIdxBuf.data(), nameIdxBuf.size())) return false;
    if (!out.write(namesBlk.data(), namesBlk.size())) return false;

    const size_t kStreamBuf = 4 * 1024 * 1024;
    std::vector<uint8_t> copyBuf(kStreamBuf);

    // Process each section
    for (uint32_t si = 0; si < tCount; ++si) {
        uint8_t mode = 0;
        if (!br.read_pod(mode)) return false;

        const Rp6TypeHeader& ot = origTypes[si];
        const Rp6TypeHeader& nt = newTypes[si];
        if (out.written != uint64_t(nt.data_file_offset)) {
            std::printf("[ERR] Section %u offset mismatch: written=%llu expected=%u\n",
                         si, (unsigned long long)out.written, nt.data_file_offset);
            return false;
        }

        if (mode == 0) {
            // Stream untouched section verbatim
            uint64_t rawSz = ot.compressed_byte_size > 0 ? ot.compressed_byte_size : ot.data_byte_size;
            if (_fseeki64(fi, int64_t(uint64_t(ot.data_file_offset)), SEEK_SET) != 0) return false;
            uint64_t rem = rawSz;
            while (rem > 0) {
                size_t chunk = size_t(rem < kStreamBuf ? rem : kStreamBuf);
                if (std::fread(copyBuf.data(), 1, chunk, fi) != chunk) return false;
                if (!out.write(copyBuf.data(), chunk)) return false;
                rem -= chunk;
            }
        } else if (mode == 1) {
            // Uncompressed section: stream vanilla base + write uncompressed tail
            uint32_t tailRawLen = 0, tailZLen = 0;
            if (!br.read_pod(tailRawLen) || !br.read_pod(tailZLen)) return false;
            std::vector<uint8_t> zTail, rawTail;
            if (!br.read_vec(zTail, tailZLen)) return false;
            if (!zlib_inflate_exact(zTail.data(), zTail.size(), rawTail, tailRawLen)) return false;

            uint64_t baseSz = ot.data_byte_size;
            if (baseSz + tailRawLen != uint64_t(nt.data_byte_size)) return false;
            if (_fseeki64(fi, int64_t(uint64_t(ot.data_file_offset)), SEEK_SET) != 0) return false;
            uint64_t rem = baseSz;
            while (rem > 0) {
                size_t chunk = size_t(rem < kStreamBuf ? rem : kStreamBuf);
                if (std::fread(copyBuf.data(), 1, chunk, fi) != chunk) return false;
                if (!out.write(copyBuf.data(), chunk)) return false;
                rem -= chunk;
            }
            if (!out.write(rawTail.data(), rawTail.size())) return false;
        } else if (mode == 2) {
            // Compressed section: inflate vanilla section, append tail, deflate at level 9
            uint32_t tailRawLen = 0, tailZLen = 0;
            if (!br.read_pod(tailRawLen) || !br.read_pod(tailZLen)) return false;
            std::vector<uint8_t> zTail, rawTail;
            if (!br.read_vec(zTail, tailZLen)) return false;
            if (!zlib_inflate_exact(zTail.data(), zTail.size(), rawTail, tailRawLen)) return false;

            std::vector<uint8_t> origComp(ot.compressed_byte_size);
            if (_fseeki64(fi, int64_t(uint64_t(ot.data_file_offset)), SEEK_SET) != 0) return false;
            if (ot.compressed_byte_size > 0 &&
                std::fread(origComp.data(), 1, origComp.size(), fi) != origComp.size()) return false;

            std::vector<uint8_t> payload;
            if (!zlib_inflate_exact(origComp.data(), origComp.size(), payload, ot.data_byte_size)) return false;
            std::vector<uint8_t>().swap(origComp);

            payload.insert(payload.end(), rawTail.begin(), rawTail.end());
            std::vector<uint8_t>().swap(rawTail);
            if (payload.size() != nt.data_byte_size) return false;

            std::vector<uint8_t> reComp;
            if (!zlib_deflate_level9(payload.data(), payload.size(), reComp)) return false;
            std::vector<uint8_t>().swap(payload);

            if (reComp.size() != nt.compressed_byte_size) {
                std::printf("[ERR] Section %u compressed size %zu != expected %u\n",
                             si, reComp.size(), nt.compressed_byte_size);
                return false;
            }
            if (!out.write(reComp.data(), reComp.size())) return false;
        } else {
            return false;
        }
    }
    return true;
}

// ==================== Apply RAW/ABDM Patch (format = 2) ====================
bool apply_raw_patch(FILE* fi, uint64_t origSize, BufReader& br, OutWriter& out) {
    if (_fseeki64(fi, 0, SEEK_SET) != 0) return false;
    std::vector<uint8_t> base(origSize);
    if (origSize > 0 && std::fread(base.data(), 1, origSize, fi) != origSize) return false;

    uint32_t regionCount = 0;
    if (!br.read_pod(regionCount)) return false;
    for (uint32_t i = 0; i < regionCount; ++i) {
        uint64_t off = 0;
        uint32_t len = 0;
        if (!br.read_pod(off) || !br.read_pod(len)) return false;
        if (off + len > base.size()) return false;
        if (!br.read_bytes(base.data() + off, len)) return false;
    }

    uint32_t tailRawLen = 0, tailZLen = 0;
    if (!br.read_pod(tailRawLen) || !br.read_pod(tailZLen)) return false;
    std::vector<uint8_t> zTail, rawTail;
    if (!br.read_vec(zTail, tailZLen)) return false;
    if (!zlib_inflate_exact(zTail.data(), zTail.size(), rawTail, tailRawLen)) return false;

    if (!out.write(base.data(), base.size())) return false;
    if (!out.write(rawTail.data(), rawTail.size())) return false;
    return true;
}

int load_patch_file(const std::wstring& patchPath, std::vector<uint8_t>& patchBytes, PatchFileHeader& hdr, BufReader& br) {
    if (!file_exists_w(patchPath)) {
        std::printf("[ERR] Patch file not found.\n");
        return 2;
    }
    uint64_t patchSz = 0;
    if (!get_file_size_w(patchPath, patchSz) || patchSz < sizeof(PatchFileHeader)) {
        std::printf("[ERR] Invalid patch file.\n");
        return 2;
    }
    patchBytes.resize(patchSz);
    FILE* fp = _wfopen(patchPath.c_str(), L"rb");
    if (!fp) return 2;
    if (std::fread(patchBytes.data(), 1, patchSz, fp) != patchSz) {
        std::fclose(fp);
        return 2;
    }
    std::fclose(fp);
    br = BufReader{patchBytes.data(), patchBytes.size(), 0};
    if (!br.read_pod(hdr) || std::memcmp(hdr.magic, "HFBP", 4) != 0 || hdr.version != 1) {
        std::printf("[ERR] Unsupported patch format.\n");
        return 2;
    }
    return 0;
}

// Pure read-only status check:
//   0  = target is already patched
//   1  = target matches Steam 1.55 vanilla
//   10 = target missing
//   20 = target matches neither vanilla nor patched
int cmd_check(const std::wstring& patchPath, const std::wstring& targetPath) {
    std::vector<uint8_t> patchBytes;
    PatchFileHeader hdr{};
    BufReader br{};
    int lrc = load_patch_file(patchPath, patchBytes, hdr, br);
    if (lrc != 0) return lrc;

    if (!file_exists_w(targetPath)) return 10;

    uint8_t sig[32];
    if (compute_fast_sig(targetPath, hdr.patched_size, sig) &&
        std::memcmp(sig, hdr.patched_fast_sig, 32) == 0) {
        std::printf("[SKIP] Already patched (sha256:%s)\n", hex_short(hdr.patched_full_sha).c_str());
        return 0;
    }
    if (compute_fast_sig(targetPath, hdr.orig_size, sig) &&
        std::memcmp(sig, hdr.orig_fast_sig, 32) == 0) {
        std::printf("[VANILLA] Ready to patch (vanilla sha256:%s)\n", hex_short(hdr.orig_full_sha).c_str());
        return 1;
    }
    std::printf("[MISMATCH] File is neither vanilla 1.55 nor patched.\n");
    return 20;
}

// Read-only from vanillaSrcPath -> write verified patched output to outPath
int cmd_build(const std::wstring& patchPath, const std::wstring& vanillaSrcPath, const std::wstring& outPath) {
    std::vector<uint8_t> patchBytes;
    PatchFileHeader hdr{};
    BufReader br{};
    int lrc = load_patch_file(patchPath, patchBytes, hdr, br);
    if (lrc != 0) return lrc;

    uint8_t origSig[32];
    if (!compute_fast_sig(vanillaSrcPath, hdr.orig_size, origSig) ||
        std::memcmp(origSig, hdr.orig_fast_sig, 32) != 0) {
        std::printf("[ERR] Source file does not match Steam DL1 1.55 vanilla file.\n");
        return 20;
    }

    FILE* fi = _wfopen(vanillaSrcPath.c_str(), L"rb");
    if (!fi) {
        std::printf("[ERR] Cannot open vanilla source for reading.\n");
        return 3;
    }
    OutWriter out;
    if (!out.open(outPath)) {
        std::fclose(fi);
        std::printf("[ERR] Cannot open output staging file for writing (errno=%d win32=%lu).\n",
                    errno, (unsigned long)GetLastError());
        return 3;
    }

    bool ok = false;
    if (hdr.format == 1) {
        ok = apply_rp6_patch(fi, br, out);
    } else if (hdr.format == 2) {
        ok = apply_raw_patch(fi, hdr.orig_size, br, out);
    }
    std::fclose(fi);

    if (!ok) {
        out.abort_and_close(outPath);
        std::printf("[ERR] Failed while applying binary patch.\n");
        return 4;
    }

    uint8_t outSha[32];
    uint64_t totalWritten = out.written;
    if (!out.finish(outSha)) {
        _wremove(outPath.c_str());
        std::printf("[ERR] Failed flushing staged output file.\n");
        return 4;
    }

    if (totalWritten != hdr.patched_size || std::memcmp(outSha, hdr.patched_full_sha, 32) != 0) {
        _wremove(outPath.c_str());
        std::printf("[ERR] Output SHA-256 verification failed (expected %s, got %s).\n",
                    hex_short(hdr.patched_full_sha).c_str(), hex_short(outSha).c_str());
        return 5;
    }

    std::printf("[OK] Patched (%llu B, sha256:%s)\n",
                (unsigned long long)totalWritten, hex_short(outSha).c_str());
    return 0;
}

int cmd_apply(const std::wstring& patchPath, const std::wstring& targetPath) {
    if (!file_exists_w(patchPath)) {
        std::printf("[ERR] Patch file not found.\n");
        return 2;
    }
    if (!file_exists_w(targetPath)) {
        // Exit code 10 signals missing optional target (e.g. The Following DLC wasteland_PC.rpack)
        return 10;
    }

    // Load patch file into memory (each .hfbp is between 22 KB and 1.5 MB)
    uint64_t patchSz = 0;
    if (!get_file_size_w(patchPath, patchSz) || patchSz < sizeof(PatchFileHeader)) {
        std::printf("[ERR] Invalid patch file.\n");
        return 2;
    }
    std::vector<uint8_t> patchBytes(patchSz);
    {
        FILE* fp = _wfopen(patchPath.c_str(), L"rb");
        if (!fp) return 2;
        if (std::fread(patchBytes.data(), 1, patchSz, fp) != patchSz) {
            std::fclose(fp);
            return 2;
        }
        std::fclose(fp);
    }

    BufReader br{patchBytes.data(), patchBytes.size(), 0};
    PatchFileHeader hdr{};
    if (!br.read_pod(hdr) || std::memcmp(hdr.magic, "HFBP", 4) != 0 || hdr.version != 1) {
        std::printf("[ERR] Unsupported patch format.\n");
        return 2;
    }

    std::wstring backupPath = targetPath + L".backup-vanilla";

    // Fast idempotency check: is targetPath ALREADY patched?
    uint8_t curPatchedSig[32];
    if (compute_fast_sig(targetPath, hdr.patched_size, curPatchedSig) &&
        std::memcmp(curPatchedSig, hdr.patched_fast_sig, 32) == 0) {
        std::printf("[SKIP] Already patched (sha256:%s)\n", hex_short(hdr.patched_full_sha).c_str());
        return 0;
    }

    // Determine vanilla source file
    if (file_exists_w(backupPath)) {
        uint8_t bkSig[32];
        if (!compute_fast_sig(backupPath, hdr.orig_size, bkSig) ||
            std::memcmp(bkSig, hdr.orig_fast_sig, 32) != 0) {
            std::printf("[ERR] Existing .backup-vanilla does not match Steam DL1 1.55 vanilla file.\n");
            return 20;
        }
    } else {
        uint8_t origSig[32];
        if (!compute_fast_sig(targetPath, hdr.orig_size, origSig) ||
            std::memcmp(origSig, hdr.orig_fast_sig, 32) != 0) {
            std::printf("[ERR] Target file does not match Steam DL1 1.55 vanilla file (modified by another mod or version mismatch).\n");
            return 20;
        }
        // Create verified .backup-vanilla copy
        uint8_t copiedSha[32];
        if (!copy_file_and_sha256(targetPath, backupPath, copiedSha)) {
            std::printf("[ERR] Failed to create .backup-vanilla backup (check disk space / permissions).\n");
            return 3;
        }
        if (std::memcmp(copiedSha, hdr.orig_full_sha, 32) != 0) {
            _wremove(backupPath.c_str());
            std::printf("[ERR] Full SHA-256 mismatch on vanilla file (expected %s, got %s).\n",
                         hex_short(hdr.orig_full_sha).c_str(), hex_short(copiedSha).c_str());
            return 20;
        }
    }

    // Apply patch from clean backupPath -> tmpPath
    FILE* fi = _wfopen(backupPath.c_str(), L"rb");
    if (!fi) {
        std::printf("[ERR] Cannot open .backup-vanilla for reading.\n");
        return 3;
    }
    std::wstring tmpOut = targetPath + L".tmp-hf-patch";
    OutWriter out;
    if (!out.open(tmpOut)) {
        std::fclose(fi);
        std::printf("[ERR] Cannot create temporary output file.\n");
        return 3;
    }

    bool ok = false;
    if (hdr.format == 1) {
        ok = apply_rp6_patch(fi, br, out);
    } else if (hdr.format == 2) {
        ok = apply_raw_patch(fi, hdr.orig_size, br, out);
    }
    std::fclose(fi);

    if (!ok) {
        out.abort_and_close(tmpOut);
        std::printf("[ERR] Failed while applying binary patch.\n");
        return 4;
    }

    uint8_t outSha[32];
    uint64_t totalWritten = out.written;
    if (!out.finish(outSha)) {
        _wremove(tmpOut.c_str());
        std::printf("[ERR] Failed flushing temporary output file.\n");
        return 4;
    }

    if (totalWritten != hdr.patched_size || std::memcmp(outSha, hdr.patched_full_sha, 32) != 0) {
        _wremove(tmpOut.c_str());
        std::printf("[ERR] Output SHA-256 verification failed (expected %s, got %s).\n",
                     hex_short(hdr.patched_full_sha).c_str(), hex_short(outSha).c_str());
        return 5;
    }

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
