// Standalone MinGW test. Compile this translation unit alone, without the game.
#include "mura_scabbard.cpp"
#include <cassert>

namespace {
alignas(16) unsigned char player[1024]{}, level[128]{}, rig[128]{}, weapon[128]{};
struct Model {
    unsigned char prefix[0x30]{};
    void* engine = rig;
} model;
static_assert(offsetof(Model, engine) == 0x30);
void* parent = nullptr;
int attachments = 0, shows = 0, hides = 0;
uint32_t flags = 0x20000001u;
}

int main() {
    using namespace MuraScabbard;
    g_api.ready = true;
    g_api.getLevel = [](void*) -> void* { return level; };
    g_api.isLoading = [](void*) { return false; };
    g_api.element = [](void*, const char*) { return 17; };
    g_api.getParent = [](const void*) { return parent; };
    g_api.attachElement = [](void* r, void*, int hand, bool) {
        assert(!parent && r == rig && hand == 17);
        parent = r;
        ++attachments;
    };
    g_api.setLocalXform = [](void*, const float*) {};
    g_api.enableRendering = [](void*, bool on) { on ? ++shows : ++hides; };
    g_api.enableShadows = [](void*, bool on) { assert(!on); };
    g_api.getFlags = [](const void* ctrl) -> uint32_t {
        if (ctrl == ModelToCtrl(rig)) return 0x58000;
        if (ctrl == ModelToCtrl(weapon)) return 0x100002;
        return flags;
    };
    g_api.setFlag = [](void*, uint32_t bits) { flags |= bits; };
    g_api.clearFlag = [](void*, uint32_t bits) { flags &= ~bits; };
    ResetLevelHandles(level);
    g_st.scabbardGs = model.prefix + 0x28;

    // Begin without a visible blade, then recover the weapon and a lost FPP bit.
    ShowOnRig(level, rig, nullptr);
    assert(shows == 1 && flags == 0x20058081u);
    ShowOnRig(level, rig, weapon);
    assert(flags == 0x20100081u);
    flags &= ~0x80u;
    ShowOnRig(level, rig, weapon);
    assert(flags == 0x20100081u);
    Tick(player, true, true); // No animation interface for this frame.
    assert(shows == 1 && !hides);

    for (int i = 0; i < 100; ++i) {
        if (i % 2) Tick(player, true, false); // Release before throwing.
        Tick(player, false, false);
        Tick(player, false, false);
        assert(parent == rig && !g_st.renderingEnabled && hides == i + 1);
        ShowOnRig(level, rig, nullptr);
        assert(attachments == 1 && shows == i + 2);
    }
    parent = nullptr; // Engine removed the attachment during a blend.
    ShowOnRig(level, rig, weapon);
    assert(attachments == 2 && g_st.renderingEnabled);
    Tick(nullptr, false, false);
    assert(!g_st.scabbardGs && !g_st.attachedRig && !g_st.renderingEnabled);
}
