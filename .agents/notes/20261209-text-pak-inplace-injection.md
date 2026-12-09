# 2026-12-09 高频刀文本表改为语言包原地增量注入（方案 A+）

- **问题**：无 DLMM 纯原版直装时，原版 `DW\DataCn.pak`/`DataEn.pak` 在 `DW\Data3.pak` 之后以同级 `PREPEND 0x109` 挂载，导致合并进 `Data3.pak` 的 `common_texts_all.bin` 被整表遮蔽，高频刀/村雨及对应蓝图名称与描述全部空白；且整表替换与多武器 mod（如 `DMC5_Yamato`）互斥。
- **决策**：采用方案 A+——脚本与文本彻底解耦，`DW\Data3.pak` 与 DLMM `mods.ini` 仅保留纯脚本包；安装时由 PowerShell 共享模块 `lib_textsbin.ps1`（内联 C# 5 编解码器）自动扫描 `DW\Data[A-Za-z]{2}.pak` 及散装 `DW\Data<Lang>\Data\Maps\common_texts_all.bin`，对 `DataCn`/`DataTw` 增量 upsert 中文 14 键、其余语言包注入英文 14 键兜底；卸载时仅精准移除 14 个新增键，不整包回滚语言包；同步修复 `Test-DlmmEnabled`（校验 `dlmm_config.ini` 的 `EnableMod != 0`）。
- **否决选项**：
  1. 静态整表替换 `DataCn/DataEn.pak`（方案 B）：仍会抹掉其他 mod 自定义词条，且受游戏版本词条快照差异影响；
  2. DLMM 改挂 `DataCn.pak = ...`：实测 `dlmm.log` 显示 DLMM 先挂语言包后挂 `Data3.pak`，会被任何挂在 `Data3` 的文本 mod 反杀；
  3. C++ `hf_blades_patcher.cpp` 内置 ZIP 重写：补丁器仅引 `zlib.h` 无 ZIP 容器层，改造成本与回归面远大于 PowerShell + 内联 C#。
- **影响文件**：
  - 新增：`tools/patcher/templates/lib_textsbin.ps1`
  - 修改：`tools/patcher/templates/{install,uninstall,configure_mod}.ps1`、`tools/patcher/make_release_bundle.py`
- **验证证据**：
  - 4 个 `.ps1` 均为 UTF-8 BOM (`EF BB BF`)，Windows PowerShell 5.1 `Parser::ParseFile` 均 0 错误；
  - 内联 C# 提速后，PS 5.1 下 4 语言包 + 1 散装表首次注入 3.5s（原纯 PS 循环 180s+ 卡死），Python `zipfile`+`textsbin.py` 交叉校验 49/49 PASS；
  - 重复安装 1.7s 幂等零写入；`Test-DlmmEnabled` 4 组合与旧 `Data3.pak` 剥离 11/11 PASS；
  - 精准卸载 3.0s，14 键全清且 `DataCn`（含 `DMC5_Yamato` 6 键）/`DataEn` 文本表 SHA256 与安装前 100% 逐字节一致（25/25 PASS）；
  - `make_release_bundle.py` `py_compile` 与 `--help` 通过，6 类坏 JSON 校验通过。
- **回滚**：切回 `main`（`v0.1.2`）或 `git revert` 本分支合并提交；玩家端各语言包首次修改前均留存 `.backup-hfblades` 备份。
