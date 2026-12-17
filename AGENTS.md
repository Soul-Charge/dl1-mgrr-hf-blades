# AGENTS.md — dl1-mgrr-hf-blades 模组守则

> 继承全局规则（`C:/Users/NaE/.agents/AGENTS.md` / `C:/Users/NaE/.gemini/GEMINI.md`）与上级工作区规则 `F:/DL1-ModDev/AGENTS.md`（独立建仓、禁止跨仓批操作、MGRR 等非开源衍生版权素材只留本地禁入公开仓）。

## Git 工作流

- 启用：是（细则见 C:/Users/NaE/.agents/references/git-workflow.md）
- 主干：main
- 直提主干：禁止
- 验证命令：人工验收
- 合并审批：需确认
- 版本文件：无

## 本地化文本铁律（防空心方块复发）

- 严格遵守上级 `F:/DL1-ModDev/AGENTS.md`「本地化文本与语言包铁律」：保持**方案 A+（`lib_textsbin.ps1` 语言包原地增量注入）**，`mods\mods.ini` 与 `DW\Data3.pak` 仅挂载纯脚本包 `MGRR_HF_Blades.pak`，**严禁**回退为挂载 `MGRR_HF_Blades_text_*.pak` 或把 `common_texts_all.bin` 塞入 `Data3.pak`。

