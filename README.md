<div align="center">

# DL1 × MGRR 高频刀模组

《消逝的光芒 1》（Dying Light）自制近战武器模组 —— 将 **高频刀** 与 **高频村雨（带鞘居合）** 完整做进哈兰市，**零污染原版武士刀**。

[**📦 下载最新版**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases) · [**🎬 B站更新演示**](https://www.bilibili.com/video/BV1exUrzjE1j/) · [**📖 中文保姆教程**](docs/INSTALL.md) · [**🌐 English README**](README_EN.md) · [**🐛 问题反馈**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/issues)

<br>

![高频村雨 · 带鞘居合蓄势](docs/screenshots/07-murasama-sheath-charge.jpg)

</div>

> [!IMPORTANT]
> 当前版本 **`v0.2.2`**（测试版）· 安装与游玩前请先双击压缩包内的 **`Backup_Saves.bat`** 备份存档。  
> 已测试环境：**Windows 10（64 位）+ Steam 1.55**（兼容全区服直购与零售 CDK）；Windows 11 暂未实测。

---

## ✨ 核心特性

- **双刀独立模型与材质**：独立世界模与 1P 高模、BC3 贴图、阳极红钢自发光材质、256×256 预览图与独立音频银行。
- **村雨带鞘居合（`v0.2` 重制）**：长按左键收刀入鞘、左手持鞘按柄蓄势（360° 聚拢红电弧）；松手耗 10 节电池释放四层 3D 红波与 `6.0m` 360° 击倒斩击。
- **`X` 键刀刃模式**：耗 10 节电池开启 `10s`，提供 `1.40×` 攻速、`1.20×` 伤害、无视护甲与极简 DX11 边缘微光 / 电池 HUD（菜单态自动屏蔽）。
- **开发者蓝图 & 共振同调**：4 张专属蓝图开局解锁，吞噬任意近战武器继承完整面板（村雨额外吃 `1.10×–1.60×` 品质倍率），真无限耐久且 `0` 升级槽。
- **全渠道兼容与多模组共存**：支持纯净原版（`DW\Data3.pak`）与 DLMM（`mods\mods.ini`），采用按资源动态注入与安全卸载，不影响共存模组。

---

## 🖼️ 实机预览

- **更新演示（带鞘居合 & 挥刀修复）**：[https://www.bilibili.com/video/BV1exUrzjE1j/](https://www.bilibili.com/video/BV1exUrzjE1j/)
- **初发布完整功能介绍**：[https://www.bilibili.com/video/BV1kW1MzZE6f/](https://www.bilibili.com/video/BV1kW1MzZE6f/)

| 村雨 · 带鞘居合拔刀斩 | 双刀独立 3D 模型 |
| :---: | :---: |
| ![村雨带鞘居合拔刀斩](docs/screenshots/04-murasama-iai-slash.jpg) | ![双刀独立模型](docs/screenshots/01-dual-blades-models.jpg) |
| **`X` 键刀刃模式与红刃自发光** | **开局解锁 4 张专属蓝图** |
| ![刀刃模式与HUD](docs/screenshots/05-blade-mode-hud.jpg) | ![专属蓝图面板](docs/screenshots/06-blueprints-panel.jpg) |

<details>
<summary>查看更多实机刀光与村雨刀鞘 3D 预览</summary>

<br>

| 高频刀 · 电青弯月刀光 | 村雨 · 熔岩赤红弯月刀光 |
| :---: | :---: |
| ![高频刀电青刀光](docs/screenshots/02-hf-blade-slash-fx.jpg) | ![村雨赤红刀光](docs/screenshots/03-murasama-slash-fx.jpg) |
| **村雨刀鞘组合（MGRR `pl1404`）** | **鞘口与弹射扳机特写** |
| ![村雨刀鞘组合预览](docs/saya-preview/03-blade-in-scabbard.png) | ![鞘口与扳机特写](docs/saya-preview/05-mouth-trigger-closeup.png) |

</details>

> 实机演示图中的敌人血条与伤害数字来自同作者另一款模组 `dl1-hp-damage-numbers`，非本模组自带。

---

## 🚀 快速安装与配置

1. **下载安装包**：前往 [**Releases**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases) 下载最新 `DL1-MGRR-HF-Blades-v*.zip`（**切勿**点击绿色 `<> Code -> Download ZIP`）。
2. **解压并备份**：退出游戏后将压缩包全部解压，先双击 **`Backup_Saves.bat`** 自动备份游戏存档。
3. **一键安装**：双击 **`Install_Mod.bat`**，回车确认游戏目录并选择语言（`Enter` 简体中文 / `2` 英文），等待校验完成即可。

- **自定义配置**：双击 **`Configure_Mod.bat`** 可调整锻造材料数量、切换村雨底材，或开启游戏内 **`F8`** 攻速调参面板（默认关闭）。
- **安全卸载**：退出游戏后运行新版 **`Uninstall_Mod.bat`** 按资源移除高频刀并保留共存模组（建议预留 15 GB，备份位于游戏目录 `HF-archive`）。
- **图文排查**：详见 [docs/INSTALL.md](docs/INSTALL.md)（中文）或 [docs/INSTALL_EN.md](docs/INSTALL_EN.md)（English）。

---

## ⚔️ 双刀参数速查

| 项目 | 高频刀（HF Blade） | 高频村雨（HF Murasama） |
| :--- | :--- | :--- |
| **品质 / 基础伤害** | 橙色 · `520`（全长 `1.150m`） | 白金 · `1100`（全长 `1.241m`） |
| **获取方式** | 纯材料直造（无需底材武器） | 塔希尔的武器为底材 + 材料升阶 |
| **共振同调** | 吞噬任意近战武器，1:1 铭刻面板 | 同左，额外按品质加成 `1.10×–1.60×` |
| **专属重击** | 高速蓄力横斩 | **带鞘居合拔刀斩**（耗 10 电池 · 四层红波 · `2.20×` 斩伤） |
| **`X` 键刀刃模式** | 耗 10 电池 / `10s` / `1.40×` 攻速 / 无视护甲 | 同左（支持 `Configure_Mod.bat` 开 `F8` 调参） |
| **耐久 / 升级槽** | 真无限耐久 · 不可维修 · `0` 槽 | 同左 |

---

## 🛠️ 开发者指南

<details>
<summary>仓库目录结构</summary>

<br>

| 目录 / 文件 | 说明 |
| :--- | :--- |
| `docs/` | 安装教程（`INSTALL.md` / `INSTALL_EN.md`）、实机截图（`screenshots/`）、刀鞘离线预览（`saya-preview/`） |
| `patches/` | 增量脚本补丁（`scripts/*.patch`）、新增音频（`new_files/`）与中英词条（`texts/`） |
| `tools/native/` | 原生 x64 C++ 插件源码（`avifil32.dll` 代理、Detour Hook、居合状态机、DX11 HUD） |
| `tools/patcher/` | 零依赖容器补丁器（`hf_blades_patcher.cpp`）、安装/卸载脚本模板与 Release 打包器 |
| `tools/scripts/` | 补丁应用、`.pak` 打包校验、动画补丁、音频银行与刀鞘装配脚本 |
| `tools/rp6/` · `msh/` · `model/` · `tex/` · `fx/` · `ui/` | Chrome Engine 6 容器、模型导出、材质纹理、多地图特效与预览图工具链 |
| `research/` | 引擎机制调研、刀光规格与村雨刀鞘重构报告 |
| `dist/mod-entry.txt` | 简要构建、安装与按键说明 |

</details>

<details>
<summary>从源码与本地正版游戏复现构建</summary>

<br>

构建与安装前请先关闭游戏；二次构建任何 `.rpack` / `.mp` 时，**永远以游戏原版备份文件作为输入源**。

```powershell
# 1. 应用增量补丁并打包脚本 .pak（Python 3.8+）
python tools/scripts/apply_patches.py --game-root "<YOUR_DYING_LIGHT_DIR>" --pack
python tools/scripts/verify_pak.py dist/MGRR_HF_Blades.pak --source build/pak

# 2. 编译原生插件 avifil32.dll 与增量补丁器（MinGW-w64 g++）
pwsh -NoProfile -File tools/native/build_plugin.ps1
pwsh -NoProfile -File tools/patcher/build_patcher.ps1

# 3. 动画与三张主地图特效注入
python tools/scripts/patch_anims_rpack.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\common_anims_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\common_anims_PC.rpack" `
  --spec MGRBlade:1.0:trim --spec MGRMura:1.0:notrim --swing-fx

python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\slums_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\slums_PC.rpack"
python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\old_town_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\old_town_PC.rpack" --fx-tex-dir ""
python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW_DLC17\Data\wasteland_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\wasteland_PC.rpack" --tex-template alberto_equipment_a_dif

# 4. 提取纯增量 .hfbp 并打包免环境依赖 Release ZIP
python tools/patcher/make_release_bundle.py `
  --game-root "<YOUR_DYING_LIGHT_DIR>" `
  --dist-dir "<DIST_DIR>" `
  --patcher-exe dist/hf_blades_patcher.exe `
  --out-dir "<OUT_RELEASE_DIR>" `
  --version 0.2.2
```

</details>

<details>
<summary>Chrome Engine 6 关键逆向机制备忘</summary>

<br>

| 主题 | 核心结论 |
| :--- | :--- |
| RP6L 扩容零闪屏 | 必须使用 `append_replaced=True` 段尾追加 + 32 字节对齐，严禁原地挤压后续资源偏移 |
| `SequenceDef` `Repeat` / `Delay` | 含非零 `Delay` 的序列必须写 `Repeat(1)`；顶层 `Delay(x)` 为累加增量，同波次并行项仅首条写 `Δt` |
| `GenArea("radial")` 周身气场 | 垂直于 `Direction` 的圆周 `r == Radius` 上生成粒子，负初速度 + 零重力实现向内聚拢能量环 |
| `player_1_fpp` `pelvis` 坐标系 | `pelvis` 局部 `+X` 精确等于世界正上 `(0, +1, 0)`，传 `direction=(1,0,0)` 可构建世界水平面基准 |
| 原版武士刀零污染 | 常态攻速默认 `1.0×`，仅在刀刃模式或拔刀斩帧段内动态调整 `AnimTrackInstance::Update` 倍速 |
| 快捷栏越界崩溃防护 | 启动时签名校验并将读档清理快捷栏的 `jg` 差一越界 bug 热补为无符号 `jae` |

</details>

---

## 📄 关于与开源协议

- **开源协议**：本仓库原创代码、构建工具与文档采用 [MIT License](LICENSE) 开源。
- **版权声明（Public Edition）**：Git 历史仅包含原创工具链、源码、补丁定义、文档与实机截图，**不含**第三方游戏原始大包。
- **AI 辅助开发（Vibe Coding）**：本模组主要以 **Gemini 4 Neon**、**Carbon**、**Opus 5.5** 协作编写，并经作者本机 Windows 10 实机测试验收。
