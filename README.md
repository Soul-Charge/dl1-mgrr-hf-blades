# Dying Light 1 × MGRR — 中式弯刀纯外观替换分支（联机 / 入侵可用版）

> **分支说明**：本分支（`khopesh-mp-replacer`）是 `dl1-mgrr-hf-blades` 的**纯外观客户端替换版本**，专为希望在**公开合作联机与「我是僵尸 / 入侵模式 (Be the Zombie)」**中使用的玩家构建。
> 若需完整的独立武器、蓝图、刀光特效、村雨居合拔刀斩、刀刃模式与 MGRR 音效（单人/私房），请切换至 [`main`](../../tree/main) 分支。

---

## 核心特性

- **仅替换原版中式弯刀 (`wn_khopesh_a`)**：覆盖所有中式弯刀变体（含金色/橙色/蓝图附魔版本及双皮肤 `Default` / `wn_khopesh_a_hq_2`），不影响其他任何武器。
- **安装时二选一，随时无损切换**：运行 `Install_Mod.bat` 时按需选择：
  - `[1]` **高频刀 (HF Blade / `pl1012`)** — 雷电同款战术暗钢
  - `[2]` **高频村雨 (HF Murasama / `pl3005`)** — 山姆同款猩红锻钢与刃纹微自发光
  - 今后随时重跑 `Install_Mod.bat` 即可在两把刀之间直接切换，自动从 `.backup-vanilla` 无损重建。
- **隐藏原版蓝图管线 / 绑带模型**：将中式弯刀 1P 高模与战损模型上的全部 9 组蓝图附件子网格（`acid` / `critical` / `critical_damage` / `damage` / `duralibity` / `electric` / `fire` / `freeze` / `poison`）折叠为零面积退化三角形（0 像素且无空缓冲风险），同时完整保留全部挂点骨骼，原版火焰、电击、剧毒、冰冻等元素粒子特效依然正常显示。
- **单手握持人体工学校准**：按中式弯刀 `holder` 骨骼单手握姿校准刀柄中心与护手位置，第一人称持刀零穿模。
- **联机 / 入侵友好设计（基于 DL1 1.55 引擎二进制逆向验证）**：
  - **零 `.pak` 修改**：不碰 `DW\Data3.pak`，无需 DLMM `mods.ini`，不触发 `engine_x64_rwdi.dll` 的联机 `data_crc` 校验隔离；
  - **零 DLL 注入**：不含 `avifil32.dll` 或任何内存 Hook；
  - **零动画 / 特效 / 音效修改**：`common_anims_PC.rpack`、地图 `*_PC.rpack` 与音频银行全原版；
  - **`DW\DataJp` 自动守卫**：安装器自动检测 `DW\DataJp.pak` / `DW\DataJp`，存在时安全替换 3P/世界模型（注：打补丁期间**切勿手动删除 `DW\DataJp`**，否则会触发启动校验弹窗；高生存者等级手持同款中式弯刀的人形 AI 也会连带显示新刀外观，不改攻距）；缺失时自动跳过 `common_meshes_PC.rpack`（1P 手持高模、材质与图标仍完全生效）；
  - **全面联机洁净度预检与陈旧备份自刷新**：只读检测 `Data0~3.pak`、22 类常见代理/钩子 DLL（含 ReShade `dxgi.dll`、`winmm.dll`、`avifil32.dll` 等）、`*.addon64`/`*.asi`、`mods\*.pak`、`DW\out\` 与第三方 `.rpack` 备份残留；当 Steam 更新游戏或验证完整性后重装时，自动归档旧备份并从最新原版文件刷新 `.backup-vanilla`。
  - **反作弊边界声明**：本分支零 DLL、零 PE 修改且已通过引擎二进制验证不触碰任何联机 CRC；但 Valve VAC 为闭源动态下发模块，修改受 VAC 保护游戏的静态磁盘资产在理论上仍保留无法离线证明绝对为零的极低边界风险，联机前请确保游戏目录无任何第三方注入残留。

---

## 修改的容器范围

| 游戏文件 | 修改内容 | 原版联机 CRC 校验 |
|---------|---------|------------------|
| `DW\Data\weapons_PC.rpack` | 替换 `wn_khopesh_a_hq` + `_dm_a_hq` + `_dm_b_hq`（隐藏 9 组管线/绑带）+ 追加所选刀的 2 或 4 张贴图 | 无校验 |
| `DW\Data\optimized_dx11.mp` | 追加所选刀的 4 条材质记录（`mgr_hf_blade*.mat` 或 `mgr_hf_murasama*.mat`） | 无校验 |
| `DW\Data\menu_shop_items_PC.rpack` | 原位替换 `wn_khopesh_a#default` 与 `wn_khopesh_a#wn_khopesh_a_hq_2` 256×256 预览图 | 无校验 |
| `DW\Data\common_meshes_PC.rpack` | 替换第三人称/掉落模型 `wn_khopesh_a`（仅当检测到 `DW\DataJp` 时注入，否则自动跳过） | 存在 `DataJp` 时跳过 |

> 说明：仅替换客户端渲染资源，不改变武器伤害、攻速与攻击距离；其他玩家看到的仍是原版中式弯刀。

---

## 快速安装与卸载

详细步骤请见 [中文安装指南 (docs/INSTALL.md)](docs/INSTALL.md) 或 [English Guide (docs/INSTALL_EN.md)](docs/INSTALL_EN.md)。

1. 将 Release 压缩包**完整解压**到普通文件夹；
2. 建议先运行 `Backup_Saves.bat` 备份存档；
3. 退出游戏，双击 `Install_Mod.bat`，选择 `[1] 高频刀` 或 `[2] 高频村雨`；
4. 需要还原原版时，退出游戏后双击 `Uninstall_Mod.bat`，即可从 `*.backup-vanilla` 100% 字节无损还原。

---

## 从源码构建（开发者）

> 版权声明：本仓库仅包含工具链源码、补丁器与文档，不含《消逝的光芒》或《合金装备崛起：复仇》解包资源。

```powershell
# 1. 生成两把刀的中式弯刀替换模型、贴图、材质与预览图（仅只读读取 *.backup-vanilla）
python tools/msh/build_khopesh_replacer.py `
  --common-rpack "<DL1>\DW\Data\common_meshes_PC.rpack.backup-vanilla" `
  --weapons-rpack "<DL1>\DW\Data\weapons_PC.rpack.backup-vanilla" `
  --mp-src "<DL1>\DW\Data\optimized_dx11.mp.backup-vanilla" `
  --pl1012-json "<EXPORT>\pl1012_ha.json" `
  --pl3005-json "<EXPORT>\pl3005_item.json" `
  --pl1012-tex-dir "<UNPACK>\pl1012\textures" `
  --pl3005-tex-dir "<UNPACK>\pl3005\textures" `
  --pl1012-render "<RENDERS>\pl1012_preview_noshell.png" `
  --pl3005-render "<RENDERS>\pl3005_preview_noshell.png" `
  --out-dir "<BUILD_DIR>"

# 2. 编译零依赖静态 x64 动态补丁器
pwsh -NoProfile -File tools/patcher/build_patcher.ps1 -OutExe "<BUILD_DIR>\hf_blades_patcher.exe"

# 3. 打包零原版载荷 Release ZIP
python tools/patcher/make_release_bundle.py `
  --build-dir "<BUILD_DIR>" `
  --weapons-rpack "<DL1>\DW\Data\weapons_PC.rpack.backup-vanilla" `
  --mp-src "<DL1>\DW\Data\optimized_dx11.mp.backup-vanilla" `
  --patcher-exe "<BUILD_DIR>\hf_blades_patcher.exe" `
  --out-dir "<OUT_DIR>" `
  --version 0.1.0
```
