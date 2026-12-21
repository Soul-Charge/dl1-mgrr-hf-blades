#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace IaiAudio {
// Bake into the private PCM buffer once at load. Unsupported custom WAVs
// retain their original sound. No allocation or mixing on the release path.
inline bool mix(std::vector<uint8_t>& wav, float volume) {
    auto get = [&](size_t off) {
        uint32_t n;
        std::memcpy(&n, wav.data() + off, 4);
        return n;
    };
    bool pcm = false;
    for (size_t pos = 12; pos + 8 <= wav.size();) {
        const size_t bytes = get(pos + 4);
        const size_t data = pos + 8;
        if (bytes > wav.size() - data) return false;
        if (!std::memcmp(wav.data() + pos, "fmt ", 4) && bytes >= 16)
            pcm = get(data) == 0x00020001 && get(data + 4) == 44100 &&
                  get(data + 12) == 0x00100004;
        if (pcm && !std::memcmp(wav.data() + pos, "data", 4)) {
            constexpr int frames = 44100 * 3 / 10;
            if (bytes < frames * 4) return false;
            uint32_t rng = 0x51a73;
            double low = 0, last = 0;
            constexpr double tau = 6.28318530718;
            for (int i = 0; i < frames; ++i) {
                double t = i / 44100.0;
                rng = 1664525u * rng + 1013904223u;
                double noise = double(rng >> 8) / 8388608.0 - 1;
                low += .18 * (noise - low);
                double click = (.31 * std::sin(tau * 3480 * t) +
                    .19 * std::sin(tau * 5770 * t) + .25 * (noise-last)) *
                    std::exp(-240*t) * std::min(1., t*6000);
                last = noise;
                double u = std::max(0., t - .018);
                double burst = (.69 * noise * std::exp(-62*u) +
                    1.45 * low * std::exp(-23*u) +
                    .49 * std::sin(tau*(79*u + 2.7*(1-std::exp(-67*u)))) *
                    std::exp(-28*u)) * std::min(1., u*2800);
                double fade = std::clamp((.30-t)*20, 0., 1.);
                double fx = .94 * std::tanh((click + burst)*1.35) * std::clamp(volume,0.f,1.f);
                double duck = .88 * std::exp(-16*u);
                for (size_t ch = 0; ch < 2; ++ch) {
                    auto p = wav.data() + data + i*4 + ch*2;
                    int16_t sample;
                    std::memcpy(&sample,p,2);
                    double dry = sample/32768.;
                    double mixed = dry + fade * (fx - dry * duck);
                    if (std::abs(mixed) > .88 && fade > 0) {
                        double limited = .88 + .119 * std::tanh((std::abs(mixed)-.88)/.119);
                        mixed += fade * (std::copysign(limited,mixed)-mixed);
                    }
                    sample = int16_t(std::clamp(mixed*32768.,-32768.,32767.));
                    std::memcpy(p,&sample,2);
                }
            }
            return true;
        }
        pos = data + bytes + (bytes & 1);
    }
    return false;
}
}
