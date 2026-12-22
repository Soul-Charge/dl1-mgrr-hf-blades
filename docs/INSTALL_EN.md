# Installation, Gameplay & Uninstall Guide (English)

> [**🏠 English README**](../README_EN.md) · [**🇨🇳 简体中文教程**](INSTALL.md) · [**📦 Releases**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases)

> [!IMPORTANT]
> **Release Notice (`v0.2.2`, beta) & Compatibility**
> - **Back up saves first**: Unknown bugs may exist — run the included **`Backup_Saves.bat`** before installing.
> - **Environment**: Tested on **Windows 10 (64-bit) + Steam *Dying Light 1* `1.55`** (all regional depots & retail CDKeys). Windows 11 is untested.
> - **Bug reports**: Open an issue on [GitHub Issues](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/issues) and attach `mods\MGRR_HF_Blades\mgrr_blades.log` when possible.

---

## 0. Back Up Your Saves (`Backup_Saves.bat`)

1. Completely exit *Dying Light*.
2. Double-click **`Backup_Saves.bat`** in the extracted mod folder (also available separately as `DL1-Save-Backup-Tool.zip` on Releases).
3. It scans Steam `userdata\<AccountID>\239140\remote`, `default.pro`, and existing HF Blades config, saving them into `DL1_SaveBackup_<timestamp>\` right beside the script with a `HOW_TO_RESTORE.txt`.

---

## 1. 3-Step One-Click Installation

No Python, Git, or developer tools required.

1. **Download the right archive**: Go to [**Releases**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases) → expand **`Assets`** → download **`DL1-MGRR-HF-Blades-v*.zip`**.  
   *(Do **NOT** click the green `<> Code` → `Download ZIP` button — that is source code only.)*
2. **Extract all files**: Right-click the `.zip` → **Extract All** to any folder (do not run `.bat` files from inside a zip preview).
3. **Run `Install_Mod.bat`**:
   - Press **`Enter`** to confirm your *Dying Light* folder (if not auto-detected, pick the folder containing `DyingLightGame.exe`).
   - Press **`Enter`** for **English** in-game text (or type `2` + `Enter` for Simplified Chinese).
   - Keep ~15 GB free. Wait until green **`Installation Complete!`** appears, then launch the game.

<details>
<summary>Extracted folder layout & automatic compatibility details</summary>

<br>

```text
├── Backup_Saves.bat         # One-click save backup into this folder
├── Install_Mod.bat          # Automatic installer
├── Configure_Mod.bat        # GUI: material counts, donor sword & F8 speed panel switch
├── Uninstall_Mod.bat        # Resource-level safe uninstaller
├── README_EN.txt            # Offline English guide
├── 安装说明_README.txt       # Offline Simplified Chinese guide
├── LICENSE.txt
└── installer\               # Patcher & mod assets (do NOT move or delete)
```

- **All Steam Depots & Retail CDKeys**: Dynamic RP6L/ABDM injection works across Global ROW, JP Depot 302108, Low-Violence builds, Enhanced, and Definitive Editions.
- **Vanilla & DLMM**: Automatically detects `mods\mods.ini` for multi-mod coexistence, or installs into `DW\Data3.pak` if no mod manager is present.
- **No *The Following* DLC**: Automatically skips `wasteland_PC.rpack`; Slums and Old Town work normally.
- **Backups**: Previous files are preserved in `HF-archive` under the game directory.

</details>

---

## 2. Crafting & Controls

### 2.1 Starter Blueprints (Auto-Unlocked)

Press **`I`** in-game → **[Blueprints]**. All 4 custom blueprints are unlocked from the start with **true infinite durability** and `0` upgrade slots:

![In-Game Blueprints Panel](screenshots/06-blueprints-panel.jpg)

| Blueprint | Recipe & Effect |
| :--- | :--- |
| **HF Blade** (Orange) | Pure materials (Batteries ×30, Electronic Parts ×10, Power Cable ×30, Metal Parts ×30, Blade ×10) — no base weapon required |
| **HF Murasama** (Platinum) | **Tahir's Weapon** (`Melee_TahirsWeapon`) + materials (Batteries ×50, Electronic Parts ×25, Power Cable ×30, Metal Parts ×30, Blade ×20); inherits donor damage |
| **HF Blade · Resonance Tuning** | Any melee weapon + 5 Batteries → **1:1 imprint** of full panel damage (auto-deduplicates existing blade) |
| **HF Murasama · Resonance Tuning** | Any melee weapon + 5 Batteries → full panel damage **plus** rarity multiplier (`1.10×` Green up to `1.60×` Platinum) |

### 2.2 Moves & Configuration

- **Blade Mode (`X`)**: Press **`X`** while holding either blade (requires 10 Batteries) for **`10s`** of `1.40×` swing speed, **armor-piercing true damage**, and `1.20×` damage bonus with a subtle edge glow and countdown bar.
- **HF Murasama · Sheathed Iai Slash (`v0.2` rework)**: Requires the vanilla **Power Attack** skill and 10 Batteries.
  - **Hold LMB**: Sheathes Murasama into its custom mechanical scabbard at your left hip and charges inside a 360° inward crimson arc.
  - **Release LMB**: Spends 10 Batteries to draw and fire 4 staggered 3D crimson waves, knocking down and slicing enemies within **`6.0m` 360°** (`2.20×` damage).

| Sheathed Iai · Charge Stance | Sheathed Iai · Four-Wave Draw |
| :---: | :---: |
| ![HF Murasama Sheathed Iai Charge](screenshots/07-murasama-sheath-charge.jpg) | ![HF Murasama Iai Slash](screenshots/04-murasama-iai-slash.jpg) |

> Enemy HP bars and damage numbers shown above come from another mod by the same author (`dl1-hp-damage-numbers`), not this mod.

- **Customize (`Configure_Mod.bat`)**: Run from the extracted folder to adjust crafting material counts (Default / Half / Minimum), switch Murasama's donor sword (**Tahir's Weapon** / **Medieval Long Sword** / **Katana**), or toggle the in-game **`F8`** speed tuning panel (**off by default**; after enabling and saving, press `F8` in-game and switch `SPEED OVERRIDE` to `ON`).

---

## 3. Clean Uninstallation

1. Completely exit *Dying Light*.
2. Double-click **`Uninstall_Mod.bat`** in your extracted mod folder and press **`Enter`**.
3. The uninstaller removes matching HF Blades resources from live files and Yamato snapshots while keeping coexisting mods intact. Avoid older uninstallers that overwrite entire archives, and keep `HF-archive` backups until you confirm everything is clean.

---

## 4. Troubleshooting (FAQ)

- **`wasteland_PC.rpack` or archive mismatch**: Regional/CDKey depot differences have been resolved since `v0.1.2`. Use the latest `DL1-MGRR-HF-Blades-v*.zip`. If an archive is corrupted on disk, run Steam → *Dying Light* → **Properties** → **Installed Files** → **Verify integrity of game files**, then re-run `Install_Mod.bat`.
- **Antivirus flags `avifil32.dll` or `hf_blades_patcher.exe`**: Unsigned native x64 DLLs and static C++ binaries can trigger heuristic false positives. Full source code is open in this repo (`tools/native/` and `tools/patcher/`); add an exclusion or compile from source yourself.
- **Co-op / Multiplayer**: Single-player / offline play is recommended. For private co-op, all players must install the exact same version; avoid public VAC-secured lobbies.
