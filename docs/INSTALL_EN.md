# Installation & Uninstall Guide (Chinese Khopesh MP Cosmetic Edition)

## Requirements

- **Game Version**: Steam Dying Light 1 (1.55, all regional depots & retail CDKeys supported)
- **Multiplayer / Invasion (BTZ)**: Client-side cosmetic only — zero `.pak` edits and zero DLL injection
- **Clean Environment**: Start from a **100% clean vanilla** Dying Light folder (no modified `DW\Data0..3.pak`, no proxy/ReShade DLLs such as `dxgi.dll` / `avifil32.dll` / `winmm.dll`, no `.addon64`/`.asi` plugins, and no leftover `.rpack` edits from other weapon mods).
- **`DW\DataJp` Retention**: When `DW\DataJp.pak` or `DW\DataJp` is present, 3P/world meshes are also patched; **do NOT manually delete `DW\DataJp` while the mod is installed** (run `Uninstall_Mod.bat` first), or the game will show a startup CRC error.

---

## Installation

1. **Extract all files** from `DL1-MGRR-HF-Blades-Khopesh-MP-v0.1.0.zip` into a normal folder.
2. (Recommended) Double-click `Backup_Saves.bat` to back up your saves.
3. Close Dying Light completely and double-click **`Install_Mod.bat`**:
   - Confirm your auto-detected Dying Light root folder;
   - Review the read-only multiplayer cleanliness check output;
   - Choose **`[1] HF Blade`** or **`[2] HF Murasama`**;
   - First run automatically backs up vanilla containers as `*.backup-vanilla` (`weapons_PC.rpack` ~3.2 GB takes a few seconds).
4. Launch the game and equip any vanilla Chinese Khopesh!

---

## Switching Between HF Blade and HF Murasama

No uninstall needed — close the game and re-run **`Install_Mod.bat`**, then pick the other blade. The patcher rebuilds cleanly from `*.backup-vanilla`.

---

## Non-Interactive CLI Usage

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File installer\install.ps1 -GameRoot "C:\Steam\steamapps\common\Dying Light" -Blade murasama -NonInteractive
```

---

## Uninstall / Restore Vanilla

Close the game and double-click **`Uninstall_Mod.bat`** to restore 100% byte-identical vanilla files from `*.backup-vanilla`, or run Steam's **Verify integrity of game files**.
