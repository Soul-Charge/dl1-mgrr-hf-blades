#pragma once
#include <cstdint>

namespace MuraScabbard {
void Init(uintptr_t engineBase, uintptr_t gameBase);
void Tick(void* player, bool equipped, bool holding, bool prepare = false);
}
