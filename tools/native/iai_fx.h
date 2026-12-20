#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace IaiFx {
constexpr unsigned duration = 290;
// Screen-space first-person effect. Anchor measured from the seated hold
// at 1920x1080. Scale around the optical centre with vertical resolution.
template<class Emit>
void draw(unsigned ms, float w, float h, unsigned seed, Emit emit) {
    if (ms < 16 || ms >= duration || w <= 0 || h <= 0) return;
    float t = (ms - 16) * .001f;
    float scale = h / 1080.f;
    float ox = std::max(.09f*w, .5f*w - 532.f*scale);
    float oy = .5f*h + 293.f*scale;
    auto rnd = [&]() {
        seed = seed*1664525u + 1013904223u;
        return float(seed >> 8) / 16777216.f;
    };
    auto vertex = [&](float x,float y,float r,float g,float b,float a) {
        emit(2*(ox+x*scale)/w-1, 1-2*(oy+y*scale)/h, r,g,b,a);
    };
    auto glow = [&](float x,float y,float radius,float r,float g,float b,float alpha) {
        for(int i=0; i<24; ++i) {
            float u=i*.26179939f, v=(i+1)*.26179939f;
            vertex(x,y,r,g,b,alpha);
            vertex(x+radius*std::cos(u),y+radius*std::sin(u),r,g,b,0);
            vertex(x+radius*std::cos(v),y+radius*std::sin(v),r,g,b,0);
        }
    };
    float f = std::max(0.f,1-t/.093f);
    if (f>0) {
        glow(0,0,245-90*f,1,.33f,.035f,.68f*f);
        glow(0,0,114*f,1,.68f,.14f,f);
        glow(0,0,61*f,1,1,.84f,f);
    }
    for (int i=0;i<64;++i) {
        float angle = -.62f + (rnd()-.5f)*(i<45 ? 1.18f : 6.28f);
        float speed = 580+2350*rnd();
        float life = .065f + .194f*rnd();
        float width = .7f + 2.5f*rnd();
        if (t>=life) continue;
        float a = 1-t/life, dx=std::cos(angle), dy=std::sin(angle);
        float d = 8+speed*t/(1+3*t);
        float x=dx*d, y=dy*d+910*t*t;
        float len=std::min(d,speed*.027f*a);
        vertex(x-dy*width*a,y+dx*width*a,1,.36f+.56f*a,.19f,a);
        vertex(x+dy*width*a,y-dx*width*a,1,.68f,.23f,a);
        vertex(x-dx*len,y-dy*len,1,.16f,.01f,0);
    }
    for(int i=0;i<7;++i) {
        float x=(rnd()-.4f)*(35+400*t), y=-t*(190+300*rnd());
        glow(x,y,25+265*t,.63f,.55f,.46f,.079f*std::sin(11.46f*t));
    }
}
}
