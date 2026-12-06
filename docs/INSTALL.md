# 安装与卸载指南（中式弯刀纯外观联机版）

## 适用环境

- **游戏版本**：Steam 正版《消逝的光芒 1》(Dying Light 1.55，全区服 / 第三方 CDK 均自动兼容)
- **联机模式**：适用于公开合作联机与「我是僵尸 / 入侵模式 (Be the Zombie)」
- **前提要求**：你的游戏目录需为干净原版（无其他修改 `DW\Data3.pak` 的脚本 mod，无第三方代理 DLL）

---

## 安装步骤

1. 将下载的 `DL1-MGRR-HF-Blades-Khopesh-MP-v0.1.0.zip` **完整解压**到任意文件夹（切勿在压缩包内直接双击）。
2. （建议）双击 `Backup_Saves.bat` 备份本地存档。
3. 确认《消逝的光芒》已完全关闭，双击 **`Install_Mod.bat`**：
   - 确认自动检测到的游戏目录（或手动指定含 `DyingLightGame.exe` 的目录）；
   - 查看联机环境洁净度检查结果；
   - 输入 **`1`**（高频刀 HF Blade）或 **`2`**（高频村雨 HF Murasama）并回车；
   - 首次安装会自动创建 `*.backup-vanilla` 原版备份（`weapons_PC.rpack` 约 3.2 GB，流式写入需数秒）。
4. 看到绿色「安装完成」后即可启动游戏，装备任意原版中式弯刀即可生效。

---

## 切换高频刀 ↔ 高频村雨

无需先卸载！随时退出游戏后重新双击 **`Install_Mod.bat`**，选择另一把刀即可自动从 `.backup-vanilla` 无损重建切换。

---

## 命令行静默用法（进阶）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File installer\install.ps1 -GameRoot "G:\SteamLibrary\steamapps\common\Dying Light" -Blade murasama -NonInteractive
```

- `-Blade blade` 或 `-Blade murasama`
- `-UiLang cn` 或 `-UiLang en`

---

## 卸载与无损还原

退出游戏后双击 **`Uninstall_Mod.bat`**，自动将已修改的容器从 `*.backup-vanilla` 100% 字节无损还原；或者在 Steam 中右键《Dying Light》→ 属性 → 已安装文件 → **验证游戏文件的完整性**。
