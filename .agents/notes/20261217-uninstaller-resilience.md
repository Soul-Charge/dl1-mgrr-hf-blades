# 2026-12-17 卸载器抗锁加固（uninstall.ps1）

## 背景
旧卸载器用裸 `Move-Item -Force`，遇只读/隐藏属性、杀软或 Explorer 占用即整脚本抛错中断，遗留半卸载状态；且 `mods.ini` 无条件重写、第三方 `avifil32.dll` 无保护。

## 决策
- 参数新增 `-ElevatedRetry`、`-QuarantineRoot`；`Test-ValidDyingLightDir` 同时校验 `DyingLightGame.exe` 与 `DW` 目录；进程检查在开头与写盘前各一次。
- 写盘前 `Test-HfDirectoryWritable` 探针：不可写且非管理员时交互模式 `Start-Process powershell.exe -Verb RunAs -Wait -PassThru` 提权并透传退出码；取消或 `-NonInteractive` 双语报错 `exit 2`。
- 归档目录优先 `-QuarantineRoot` 或 `$installerDir\uninstalled_archive\$stamp`，重名加 `-01`；不可写回退 `$env:TEMP\DL1-MGRR-HF-Blades-Uninstall\$stamp` 并黄色提示。
- 辅助函数：`Clear-HfFileAttributes`（剥离 ReadOnly/Hidden/System）、`Invoke-HfSafeRestore`（4 次退避 0/200/500/1000ms，失败保留备份）、`Invoke-HfSafeArchive`（防冲突目标名 + 复制备份 + 原地改名 `.__hf_removed_<stamp>` 腾空原路径）、`Register-HfDeleteOnReboot`（仅管理员且路径含 `.__hf_removed_` 才调 `MoveFileExW(..., 0x4)`，绝不对原名登记）。
- 失败项记入 `$blockedItems` 不中断后续步骤；汇总分级：阻塞 `exit 8`（同时文本失败 `exit 7`），仅文本失败 `exit 7`，无痕迹 `exit 0`。
- `[3/4]` `mods.ini` 仅在命中 `MGRR_HF_Blades\.pak` / `MGRR_HF_Blades_text_` 行时写 `.tmp-hfblades` 无 BOM UTF-8 并原子替换。
- `[4/4]` 第三方 DLL 判定：与发布包 `avifil32.dll` SHA256 不同且无 `.backup-before-hf`、无 `mods\MGRR_HF_Blades` 目录则 `[SKIP]`。发布包路径同时兼容 `$installerDir\files\` 与 `..\files\`（实测发布布局为前者，任务书写作后者，两者都查）。
- 模组目录整体归档失败降级为逐文件归档。

## 验证
- `temp\20261217-test_uninstall.ps1`（PS 5.1 实跑）6 组 46 项断言全 PASS：常规全量+词条移除+`mods.ini` 保留他模组；只读/隐藏/系统属性剥离；`FileStream` 独占锁 `avifil32.dll` 返回 `exit 8` 且其余清完、解锁重跑 `exit 0` 并还原 `.backup-before-hf`；不可写 `-QuarantineRoot` 回退 `$env:TEMP`；第三方 DLL `[SKIP]` 保护与空目录重跑 `exit 0`；BOM `EF BB BF` + AST 0 错。

## 影响文件
- `tools/patcher/templates/uninstall.ps1`（重构，UTF-8 BOM）
- 回滚：还原该模板文件即可（无其他源码依赖变更）。
