# DL1 × MGRR 高频刀 · 中式弯刀外观版

[**📦 下载外观版 v0.1.0**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases/tag/khopesh-mp-v0.1.0) · [**📖 中文安装指南**](docs/INSTALL.md) · [**English Guide**](docs/INSTALL_EN.md) · [**🐛 问题反馈**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/issues)

把《消逝的光芒 1》里的**中式弯刀**换成雷电的**高频刀**或山姆的**高频村雨**。安装时二选一，装备任意品质的中式弯刀即可看到新外观。

## ✨ 外观变化

- 替换第一人称刀身和物品图标，隐藏蓝图管线与绑带，保留火焰、电击等原版元素特效。
- 检测到 `DW\DataJp.pak` 或 `DW\DataJp` 目录时，也会替换第三人称和掉落模型。
- 只有本机能看到替换效果。其他玩家仍看到原版中式弯刀，伤害、攻速和攻击距离保持不变。

## 🎬 视频预览

[哔哩哔哩](https://www.bilibili.com/video/BV1kW1MzZE6f/) · [YouTube](https://www.youtube.com/watch?v=SfkKlGHkf2c)

视频演示的是[主分支完整版](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/tree/main)，可参考两把刀的造型。外观版不新增武器或蓝图，也不包含居合、刀刃模式和自定义音效。

## 🚀 快速安装

1. 退出游戏，确认 Steam 版 DL1 1.55 已恢复原版。下载并完整解压 `DL1-MGRR-HF-Blades-Khopesh-MP-v0.1.0.zip`。
2. 建议先运行 `Backup_Saves.bat` 备份存档，再双击 `Install_Mod.bat`。
3. 选 `[1] 高频刀` 或 `[2] 高频村雨`。安装完成后进入游戏，装备中式弯刀。

**切换外观**时退出游戏，重跑 `Install_Mod.bat` 即可。**还原原版**时退出游戏，运行 `Uninstall_Mod.bat`。

> 请保留 `*.backup-vanilla` 备份，卸载前别手动删除 `DW\DataJp`。外观版不修改 `.pak`，也不注入 DLL，但无法保证联机时的反作弊风险为零。

## 🛠️ 从源码构建

仓库不含游戏解包素材。自备原版资源和两把刀的模型、贴图后，依次使用[模型构建脚本](tools/msh/build_khopesh_replacer.py)、[补丁器编译脚本](tools/patcher/build_patcher.ps1)和[打包脚本](tools/patcher/make_release_bundle.py)。
