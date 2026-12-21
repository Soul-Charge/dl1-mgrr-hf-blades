# DXGI 共享 vtable 决策

- 问题：与 winmm.dll 等同开时，dummy CreateSwapChain 引发 Steam Overlay Present 环路，导致 0 帧黑屏。
- 决策：在 `tools/native/overlay_dx11.cpp` 接入 `Local\DL1_Mod_DXGI_VTable_Init_<pid>` 互斥锁、`DL1_MOD_DXGI_VTBL` 共享 vtable 与 Present/Resize 重入保护，并同步在 `DL1ModSwitcher.ps1` 新增 winmm.dll 开关与纯高频刀预设。
- 影响：`tools/native/overlay_dx11.cpp`、`dist/avifil32.dll`。
- 证据：MinGW g++ 编译通过，sha256=1441F3B6334570C6；部署至游戏目录 SHA-256 一致；实机同开 avifil32.dll + winmm.dll 3.9s 进主界面；日志确认 shared=1 跳过 dummy CreateSwapChain。
- 回滚：git revert 本次提交并重编译部署。
