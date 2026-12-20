# DL1 × MGRR 高频刀模组（公开版）

> 🌐 **English Guide (Installation, Controls & FAQ)**: **[docs/INSTALL_EN.md](docs/INSTALL_EN.md)** | **[Download Latest Release (`v0.1.4`)](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases)**

> [!WARNING]
> **版本风险提示（`v0.1.4`）与系统兼容性声明**
> - **备份与风险提示**：本模组尚未经过大规模全面实测，**可能存在未知 Bug**。安装与游玩前**请先双击压缩包自带的 `Backup_Saves.bat` 一键自动备份游戏存档**（备份直接保存在脚本执行目录），遇到问题欢迎在 [Issues](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/issues) 反馈。
> - **开发与测试环境**：**Windows 10（64 位）** + Steam 正版《消逝的光芒 1》最新版（`1.55`，全面兼容各区服直购与小黑盒/杉果等全渠道零售 CDK 分包）；**Windows 11 尚未测试兼容性**。

> **版权与内容声明（Public Edition）**：  
> 本源码仓库（Git 历史）仅包含**原创工具链、原生 C++ 插件与增量补丁器源码、增量脚本补丁定义、技术调研文档与实机截图**，**不包含**游戏原始脚本/本地化表或第三方游戏原始大包。普通玩家直接前往右侧 **[Releases](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases)** 下载打包好的测试版一键安装包即可直接游玩。

> **AI 辅助开发声明（Vibe Coding）**：  
> 本模组（含逆向调研、二进制容器/特效构建工具链、脚本补丁、原生 C++ 插件源码与文档）**完全采用 Vibe Coding 方式生产**，主要以 **Gemini 4 Neon**、**Carbon**、**Opus 5.5** 为主力模型协作完成，并经作者本机 Windows 10 实机测试验收。

《消逝的光芒 1》(Dying Light) 的自制近战武器模组：将《合金装备崛起：复仇》(MGRR) 的**高频刀（`MGR_HF_Blade`）**与**高频村雨（`MGR_HF_Murasama`）**完整做进 DL1——包含独立世界模与第一人称 HQ 高模、专属 BC3 贴图与阳极红钢自发光材质、256×256 预览图、MGRR 侧刃刀光与多地图特效、高频村雨重击**居合拔刀斩**（左下收刀定帧蓄势 + 360° 周身向内聚拢高频红气场 + 四层错位 3D 扩散弯月波 + 360° 布娃娃微飞击倒与斩击）、独立挥砍音频银行与专属音效、原生 x64 C++ 插件（`avifil32.dll`：独立攻速 / `X` 键耗电刀刃模式 / 游戏内蓝图「共振同调」面板继承与品质加成 / 极简电池与刀刃模式 DX11 HUD / 可选 `F8` 调参面板 / 真无限耐久 / 0 升级槽 / 崩溃防护）以及中英双语支持，**零污染原版武士刀**。

---

## 🚀 普通玩家三步安装指南（无需安装 Python 或任何前置工具）

> 📖 **更详细的图文/分步排查说明与按键玩法请看 👉 [《小白保姆级安装、游玩与卸载教程》(docs/INSTALL.md)](docs/INSTALL.md)**

1. **下载成品安装包（⚠️ 切勿点错按钮）**：
   - 点击本页面右侧的 **[Releases](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases)**，在最新版本下方的 `Assets` 中下载 **`DL1-MGRR-HF-Blades-v0.1.4.zip`**（内含全部双刀模型、贴图、发光材质、动画、刀光、音效、脚本包、一键存档备份、**可视化锻造材料与攻速面板配置工具**与**跨区服/全 CDK 动态一键安装程序**）。
   - ❌ **不要**点击页面右上角绿色的 `<> Code -> Download ZIP`，也不要点 `Source code (zip)`（那是给开发者看的纯源代码，不含模组成品）。
2. **完整解压并一键备份存档**：先完全退出游戏，将下载的 `.zip` 压缩包**全部解压**到任意文件夹；建议先双击运行文件夹中的 **`Backup_Saves.bat`**，脚本会自动扫描你的 Steam / 本地存档并直接备份在当前文件夹下的 `DL1_SaveBackup_<时间戳>\` 目录中。
3. **双击一键安装**：双击运行解压文件夹中的 **`Install_Mod.bat`**：
   - 程序会自动识别你的 Steam《消逝的光芒》目录（直接按 `Enter` 回车确认；若未自动找到会弹窗让你点选含 `DyingLightGame.exe` 的目录）；
   - 按 `Enter` 回车选择 **简体中文**（输入 `2` 回车为英文）；
   - **自动兼容全环境与全渠道 CDK（`v0.1.4` 升级）**：支持**纯净原版**（自动备份并直装 `DW\Data3.pak`）与**已装 DLMM 模组管理器**（自动挂载 `mods\mods.ini` 多模组共存），采用 RP6L/ABDM 结构化动态注入，**通吃 Steam 各区服直购与小黑盒/杉果等全部零售 CDK 版本（含日区 Depot 302108 / 全球 ROW / 增强版 / 决定版）**；未购买《信徒》DLC 时自动跳过乡村地图。
   - 等待约 10～30 秒提示绿色 **「安装成功！」** 即可启动游戏！（此前安装 `v0.1.0` 卡在第 8 项的玩家直接解压 `v0.1.4` 双击 `Install_Mod.bat` 即可无缝补全。）
4. **自定义武器制作材料数量与开启游戏内攻速面板**：
   - 双击附带的 **`Configure_Mod.bat`** 即可打开图形界面：
     - **武器制作材料数量调整**（不在游戏内调整）：自由修改高频刀、高频村雨与共振同调所需的各项现有材料数量（支持一键减半或最低数量），并可将高频村雨所需的**「塔希尔的武器」切换为「中古长剑」或「武士刀」**；
     - **游戏内攻速面板总开关**：默认关闭以保障原版稳定性；勾选开启并保存后，方可在游戏内按 **`F8`** 呼出面板，将首行 **`SPEED OVERRIDE`** 开关拨至 **`ON`** 后实时调整双刀与 `X` 键**刀刃模式**的挥刀攻速逻辑。

- **如何一键干净卸载**：完全退出游戏后，双击解压目录中的 **`Uninstall_Mod.bat`** 回车即可秒级还原所有原版文件，无需在 Steam 重新下载游戏。

### 实机截图预览

| 高频村雨 · 居合拔刀斩（四层 3D 扩散刀波） | 双刀独立模型（村雨 & 高频刀 1:1 比例） |
|---|---|
| ![高频村雨居合拔刀斩](docs/screenshots/04-murasama-iai-slash.jpg) | ![双刀独立模型预览](docs/screenshots/01-dual-blades-models.jpg) |
| **高频刀 · 电青弯月刀光与电弧** | **高频村雨 · 熔岩赤红弯月刀光** |
| ![高频刀电青刀光](docs/screenshots/02-hf-blade-slash-fx.jpg) | ![高频村雨赤红刀光](docs/screenshots/03-murasama-slash-fx.jpg) |
| **`X` 键刀刃模式（红刃自发光 & 能量 HUD）** | **游戏内初始解锁 4 张专属蓝图** |
| ![刀刃模式实机视角](docs/screenshots/05-blade-mode-hud.jpg) | ![专属锻造与同调蓝图](docs/screenshots/06-blueprints-panel.jpg) |

---

## 1. 游戏内获取与核心功能一览

进入游戏打开 **【蓝图】** 页面，4 张专属蓝图初始自动解锁；手持双刀按 **`X`** 开启刀刃模式，手持高频村雨**长按鼠标左键蓄力、松开出刀**释放居合拔刀斩（需习得力量系蓄力重击技能且背包有 10 节电池）：

| 属性 | 高频刀（HF Blade） | 高频村雨（HF Murasama） |
|---|---|---|
| 物品 ID / 数字 ID / 品质 | `MGR_HF_Blade` / `3180` / 橙色（`Color_Orange`，基础伤害 `520`） | `MGR_HF_Murasama` / `3190` / 白金（`Color_Platinum`，基础伤害 `1100`） |
| 锻造蓝图（初始解锁） | `Craftplan_MGR_HF_Blade`（ID `3185` / `UniqueSaveID 12001`）：纯材料锻造（电池×30、电子元件×10、电线×30、金属零件×30、剃须刀片×10） | `Craftplan_MGR_HF_Murasama`（ID `3195` / `UniqueSaveID 12002`）：底材限定**塔希尔的武器**（`Melee_TahirsWeapon`）+ 材料（电池×50、电子元件×25、电线×30、金属零件×30、剃须刀片×20），锻造时继承底材面板 |
| 共振同调蓝图（初始解锁） | `Craftplan_MGR_HF_Blade_Resonance`（ID `3186` / `UniqueSaveID 12003`）：消耗任意近战武器 + 5 节电池，1:1 铭刻祭品完整面板伤害（已有双刀时自动去重） | `Craftplan_MGR_HF_Murasama_Resonance`（ID `3198` / `UniqueSaveID 12004`）：消耗任意近战武器 + 5 节电池，继承祭品面板并按祭品品质额外加成（绿 `1.10x` / 蓝 `1.35x` / 紫 `1.45x` / 橙 `1.55x` / 白金 `1.60x`） |
| 独立模型 | `mgr_hf_blade` / `mgr_hf_blade_hq`（全长 `1.150m`） | `mgr_hf_murasama` / `mgr_hf_murasama_hq`（全长 `1.241m`） |
| 材质特征 | 暗战术钢无自发光 + 冷白高光 | 血钢导体底色 + 绯红有色金属高光 + 烧刃/刃口梯度红刃自发光 |
| 轻击刀光 | 冰白 → 电青 → 深电蓝侧刃切面弯月 + 刀尖电弧与待机微弧 | 血墨压底 + 熔岩橙红侧刃切面弯月 + 绯红火星与待机红弧 |
| 重击 / 专属招式 | 高速蓄力横斩 | **居合拔刀斩**：左下收刀定帧蓄势（360° 周身向内红电弧气场）→ 耗 `10` 电池高速横拔 + 四层错位 3D 赤红扩散刀波 + 半径 `6.0m` 360° 双通道布娃娃击倒与 `2.20x` 断肢斩击 |
| 刀刃模式（`X` 键） | 耗 `10` 节电池开启 `10s`：`1.40x` 攻速 + 无视护甲真伤 + `1.20x` 增伤 + 可选子弹时间（默认关闭）；进入菜单态自动屏蔽热键 | 同左 |
| HUD 与攻速调参面板 | 手持双刀时右下角自动显示电池余量，开启刀刃模式时显示屏幕边缘微光与倒计时微条；`F8` 游戏内攻速调参面板默认关闭（在附带的 `Configure_Mod.bat` 图形界面中勾选开启后，才能在游戏内按 `F8` 打开 `SPEED OVERRIDE` 开关并修改攻速逻辑） | 同左 |
| 耐久 / 维修 / 升级槽 | `Condition(99999)` + 原生插件真无限耐久、`Reparable(false)`、强制 `0` 升级槽 | 同左 |

---

## 2. 仓库目录结构（面向开发者与技术审查）

| 目录 / 文件 | 内容说明 |
|---|---|
| `docs/INSTALL.md` | 面向普通玩家的保姆级安装、按键操作、卸载与常见问题排查指南 |
| `docs/screenshots/` | DL1 实机运行截图 |
| `docs/saya-preview/` | 村雨正式刀鞘（MGRR pl1404）离线预览：左右两侧、刀身+刀鞘组合、鞘口/扳机特写、鞘口轴向、鞘尾、贴图四联（从最终 rpack 读回渲染） |
| `patches/` | 增量脚本补丁（`scripts/*.patch`，8 份标准 unified diff）、纯自研新增音频组（`new_files/`）及中英文本地化增量词条（`texts/newtexts_{cn,en}.json`） |
| `tools/patcher/` | 零依赖原生 x64 增量容器补丁器（`hf_blades_patcher.cpp`、`build_patcher.ps1`）、一键安装/卸载脚本模板（`templates/`）与 Release 打包器（`make_release_bundle.py`） |
| `tools/native/` | 原生 x64 C++ DLL 插件源码与 MinGW-w64 构建脚本（`avifil32.dll` 代理、Detour Hook、蓝图共振同调挂钩、村雨拔刀斩状态机、DX11 极简 HUD 与可选 `F8` 调参面板） |
| `tools/scripts/` | 增量补丁应用器（`apply_patches.py`）、`.pak` 打包/校验（`make_pak.py`、`verify_pak.py`）、本地化表工具（`textsbin.py`）、动画补丁（`patch_anims_rpack.py`）、音频银行构建（`build_audio_csb.py`）与开发机部署脚本（`install_mod.ps1`） |
| `tools/rp6/` | Chrome Engine 6 RP6L 容器读写、零移位段尾追加与资源包构建（`rpack.py`、`build_release_packs.py`、`rp6_reflect.ps1`） |
| `tools/msh/` | 世界模与 1P HQ 高模几何移植工具（`msh_io.py`、`transplant.py`、`transplant_hq.py`、`build_murasama.py`） |
| `tools/model/` | MGRR 原模型 Blender 导出（`export_pl1012.py`、`export_pl1404.py`） |
| `tools/scripts/`（刀鞘） | 正式村雨刀鞘构建（`build_mura_scabbard.py`：pl1404→DL1 网格 + 新 UV 贴图 + ABDM 材质 + rpack 装配）与离线预览（`render_mura_scabbard_preview.py`） |
| `tools/tex/` | 纯 NumPy BC1/BC3/DXT5nm 纹理编码与 `ABDM` 材质库补丁（`rp6_tex.py`、`mp_mat.py`、`build_blade_textures.py`） |
| `tools/fx/` | `FX (0x50)` 无损打包器与双刀刀光/拔刀斩多地图特效生成器（`fx_pack.py`、`build_mgrr_fx_assets.py`、`build_blade_trails.py`） |
| `tools/ui/` | 256×256 军需官/背包预览图生成与注入（`make_shop_preview.py`） |
| `research/` | 引擎机制调研底稿、刀光视觉规格与设计定稿；村雨刀鞘资源调查/重构报告、坐标接口、部署校验（2026-12-20） |
| `dist/mod-entry.txt` | 简要构建、安装与游戏内操作说明 |

---

## 3. 从源码与本地正版游戏复现构建（仅限开发者）

> 普通玩家无需阅读本节，直接前往 [Releases](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases) 下载 ZIP 双击 `Install_Mod.bat` 即可。  
> 构建与安装前请先关闭游戏；二次构建任何 `.rpack` / `.mp` 时，**永远以游戏原版备份文件作为输入源**，切勿在已修改包上叠加注入。

### 3.1 一键应用增量补丁并打包脚本 `.pak`

使用 Python 3.8+，传入本机 Dying Light 安装目录（只读访问 `DW/Data0.pak`、`DW/DataCn.pak`、`DW/DataEn.pak`）：

```powershell
python tools/scripts/apply_patches.py --game-root "<YOUR_DYING_LIGHT_DIR>" --pack
python tools/scripts/verify_pak.py dist/MGRR_HF_Blades.pak --source build/pak
```

### 3.2 编译原生插件 `avifil32.dll` 与增量补丁器 `hf_blades_patcher.exe`

需要 MinGW-w64 `g++`（支持 C++17，自带静态 `libz.a`，目标 Steam DL1 1.55 x64）：

```powershell
pwsh -NoProfile -File tools/native/build_plugin.ps1
pwsh -NoProfile -File tools/patcher/build_patcher.ps1
```

### 3.3 构建动画、多地图特效包与生成独立 Release 安装包

```powershell
# 动画包补丁（独立动画前缀 MGRBlade / MGRMura + 村雨拔刀斩轨道）
python tools/scripts/patch_anims_rpack.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\common_anims_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\common_anims_PC.rpack" `
  --spec MGRBlade:1.0:trim --spec MGRMura:1.0:notrim --swing-fx

# 三张主地图（贫民窟 / 老城区 / 信徒乡村）刀光与拔刀斩特效注入
python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\slums_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\slums_PC.rpack"

python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\old_town_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\old_town_PC.rpack" --fx-tex-dir ""

python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW_DLC17\Data\wasteland_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\wasteland_PC.rpack" --tex-template alberto_equipment_a_dif

# 从已注入容器与原版备份提取纯增量 .hfbp 并打包免环境依赖 Release ZIP
python tools/patcher/make_release_bundle.py `
  --game-root "<YOUR_DYING_LIGHT_DIR>" `
  --dist-dir "<DIST_DIR>" `
  --patcher-exe dist/hf_blades_patcher.exe `
  --out-dir "<OUT_RELEASE_DIR>" `
  --version 0.1.4
```

---

## 4. 关键 Chrome Engine 6 逆向机制备忘

| 主题 | 核心结论 |
|---|---|
| RP6L 扩容零闪屏 | 禁止原地挤压后续资源偏移（会触发全屏顶点爆炸），必须采用 `append_replaced=True` 段尾追加 + 32 字节对齐 |
| `SequenceDef` `Repeat` / `Delay` | `Repeat(N)` 表示播放总轮数（含非零 `Delay` 的序列必须写 `Repeat(1)`）；顶层 `Delay(x)` 为逐条累加增量，同波次并行项仅首条写 `Δt` |
| `GenArea("radial")` 周身气场 | 在垂直于 `Direction` 的中空圆周 `r == Radius` 上生成粒子，`StartVelocity < 0` + `GravityMul(0.0)` 可实现 360° 水平向内聚拢能量环 |
| `player_1_fpp` `pelvis` 坐标系 | `pelvis` 局部 `+X` 精确等于世界正上 `(0, +1, 0)`，`playfx` 传 `direction=(1,0,0)` 可构建世界水平面特效基准 |
| 原版武士刀零污染 | 常规攻速默认 `1.0x`，仅在模组双刀开启刀刃模式或拔刀斩阶段按帧段动态控制 `AnimTrackInstance::Update` 倍速 |
| 存档快捷栏越界崩溃防护 | 读档清理快捷栏存在 `jg` 差一越界 bug（`count == quickslotIdx` 时 `0xC0000005`），插件启动时签名校验热补为无符号 `jae` |

---

## 5. 开源协议

本仓库原创代码、构建工具与文档采用 [MIT License](LICENSE) 开源。
