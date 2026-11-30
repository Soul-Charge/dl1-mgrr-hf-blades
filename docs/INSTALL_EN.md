# Beginner-Friendly Installation, Gameplay & Uninstall Guide

> **🌐 语言切换 / Language**: **[简体中文教程 (INSTALL.md)](INSTALL.md)** | **English Guide**

> [!WARNING]
> **Release Notice (`v0.1.2`) & OS Compatibility**
> 1. **Save Backup Advice**: This mod has not yet undergone extensive full-playthrough testing across all hardware setups. **Unknown bugs may exist.** Always back up your save files before installing (use the included one-click `Backup_Saves.bat`!).
> 2. **OS Compatibility**: Developed and tested on **Windows 10 (64-bit)**; **Windows 11 compatibility has NOT been tested**.
> 3. **Target Game Version**: Steam *Dying Light 1* latest version (`1.55`, compatible with all regional Steam depots and retail CDKey editions).
> 4. If you encounter crashes, visual glitches, or balance issues, please open an issue on [GitHub Issues](https://github.com/Soul-Charge/dl1-mgrr-hf-blades-public/issues) (attaching `mods\MGRR_HF_Blades\mgrr_blades.log` helps a lot).

---

## 0. Before Installing: 1-Second Save Backup (`Backup_Saves.bat`)

No need to hunt down your Steam numeric ID manually! The release archive includes an automatic save backup script (also available separately on Releases as a tiny `4.5 KB` `DL1-Save-Backup-Tool.zip`):

1. Completely exit *Dying Light*.
2. Double-click **`Backup_Saves.bat`** inside the extracted folder.
3. It automatically scans your Steam `userdata\<AccountID>\239140\remote` saves, player profile (`default.pro`), and any existing HF Blades resonance config, creating a timestamped **`DL1_SaveBackup_<timestamp>\`** folder **directly in the same directory as the script**, complete with `HOW_TO_RESTORE.txt` recording your exact original paths.

---

## 1. 3-Step One-Click Installation (No Python / Git / Dev Tools Needed)

### ❌ Common Mistake: Do NOT Click the Wrong Download Button!
- **WRONG**: Clicking the green **`<> Code` → `Download ZIP`** button on the repo homepage, or downloading `Source code (zip)` — those only contain raw C++/Python source code for developers, **NOT** the playable mod or installer!
- **RIGHT**: Go to the **[Releases Page](https://github.com/Soul-Charge/dl1-mgrr-hf-blades-public/releases)**, expand **`Assets`** under the latest release, and download **`DL1-MGRR-HF-Blades-v0.1.2.zip`**.

---

### ✅ Step 1: Extract All Files
Right-click `DL1-MGRR-HF-Blades-v0.1.2.zip` and **Extract All** into any folder (for example, a folder on your Desktop).

> ⚠️ **Do NOT** double-click `.bat` files directly inside WinRAR / 7-Zip / File Explorer's archive preview window — extract the entire folder first!

Extracted folder contents:
```text
├── Backup_Saves.bat         <-- Double-click: Back up your game saves into this folder
├── Install_Mod.bat          <-- Double-click: One-click automatic mod installer
├── Configure_Mod.bat        <-- Double-click: GUI for Crafting Material Counts, Base Sword & F8 Speed Panel Switch!
├── Uninstall_Mod.bat        <-- Double-click: One-click clean uninstall & vanilla restore
├── README_EN.txt            <-- Offline English guide
├── 安装说明_README.txt       <-- Offline Simplified Chinese guide
├── LICENSE.txt
└── installer\               <-- Patcher & mod assets (do NOT delete or move)
```

---

### ✅ Step 2: Double-Click `Install_Mod.bat`
Double-click **`Install_Mod.bat`**. On non-Chinese Windows systems, the installer automatically runs in **pure English** and defaults to **English in-game weapon text**:

1. **Confirm Game Directory**:
   - The installer automatically scans your Steam libraries to find *Dying Light* (e.g., `D:\SteamLibrary\steamapps\common\Dying Light`). Press **`Enter`** to confirm.
   - *If not auto-detected*: A folder picker window will pop up — select the folder containing `DyingLightGame.exe` (in Steam Library: right-click *Dying Light* → **Manage** → **Browse local files**).
2. **Select In-Game Language**:
   - Press **`Enter`** to install **English** weapon & blueprint descriptions (or type `2` + `Enter` for Simplified Chinese).
3. **Wait ~10–30 Seconds for Injection**:
   - Vanilla archives are automatically backed up as `*.backup-vanilla` (`weapons_PC.rpack` is ~3.2 GB, so first-time backup takes a few seconds — please don't close the window), followed by SHA-256 verified injection of custom meshes, textures, emissive materials, shop icons, animations, multi-map FX, custom audio, and `avifil32.dll`.

> **💡 Automatic Environment & Multi-Depot Compatibility (`v0.1.2`)**:
> - **All Steam Depots & Retail CDKeys Supported**: Uses structure-aware RP6L/ABDM dynamic injection — works seamlessly across Steam Store purchases and third-party retail CDKeys (Global ROW, JP Depot 302108, Low-Violence builds, Enhanced & Definitive Editions).
> - **Clean Vanilla Players (No Mod Manager)**: Automatically backs up and installs into `DW\Data3.pak` — zero prerequisite mods required.
> - **DLMM (Dying Light Mod Manager) Users**: Automatically detects `mods\mods.ini` and mounts alongside your other mods without conflict.
> - **Players Without *The Following* DLC**: Automatically skips `wasteland_PC.rpack`; Slums and Old Town work normally.

---

### ✅ Step 3: Launch Dying Light!
Once you see green **`Installation Complete! You can now launch Dying Light and play!`**, press any key to close the window and start the game from Steam.

---

## 2. How to Craft the Blades & Use Special Moves

### 2.1 Crafting & Resonance Blueprints (Unlocked Automatically)
Press **`I`** in-game and switch to the **[Blueprints]** tab. All 4 custom developer blueprints are unlocked from the start:

![In-Game Blueprints Panel](screenshots/06-blueprints-panel.jpg)

| Blueprint | Recipe & Effect |
|---|---|
| **HF Blade** (Orange) | Crafted directly from materials (Batteries ×30, Electronic Parts ×10, Power Cable ×30, Metal Parts ×30, Blade ×10) — no base weapon required |
| **HF Murasama** (Platinum) | Crafted using **Tahir's Weapon** (`Melee_TahirsWeapon`) + materials (Batteries ×50, Electronic Parts ×25, Power Cable ×30, Metal Parts ×30, Blade ×20); inherits donor base damage |
| **HF Blade · Resonance Tuning** | Consumes any melee weapon + 5 Batteries to **1:1 imprint** that donor weapon's full panel damage onto your HF Blade (auto-deduplicates existing blade) |
| **HF Murasama · Resonance Tuning** | Consumes any melee weapon + 5 Batteries to inherit full panel damage **plus** an extra quality multiplier (`1.10x` Green up to `1.60x` Platinum) |

> 💡 Both blades feature **true infinite durability** (never degrade, never need repairs) and 0 upgrade slots.

---

### 2.2 Controls & Signature Moves

1. **Blade Mode — Press `X`**
   - While holding HF Blade or HF Murasama, your current **Battery count** is shown on the bottom-right HUD.
   - Press **`X`**: Spends **10 Batteries** to activate **10 seconds** of Blade Mode (`1.40x` swing speed + **armor-piercing true damage** + `1.20x` damage bonus), accompanied by a subtle edge glow and countdown bar.
2. **HF Murasama Signature Heavy Attack · Iai Quick-Draw Slash — Hold LMB, Release to Slash**
   - *Requirements*: Vanilla **"Power Attack"** melee skill unlocked + at least **10 Batteries** in inventory.
   - While holding **HF Murasama**, **Hold Left Mouse Button**: Sheathes the blade at your left hip in a ready stance surrounded by a 360° inward-converging crimson HF lightning aura.
   - **Release Left Mouse Button**: Spends 10 Batteries to execute a high-speed horizontal draw, firing 4 staggered 3D MGRR crimson slash waves and knocking down / slicing all enemies within a **6.0m 360° radius** (`2.20x` damage)!
3. **Crafting Material GUI & In-Game Speed Panel Switch — Double-Click `Configure_Mod.bat`**
   - Need fewer crafting parts, already sold *Tahir's Weapon* on an old save, or want to tune swing speeds in-game?
   - Double-click **`Configure_Mod.bat`** in your extracted mod folder to open the standalone configuration GUI:
     - **Crafting Material Quantities**: Freely adjust existing material counts for HF Blade, HF Murasama, and Resonance blueprints (with Default / Half / Minimum quick buttons; takes effect on next game launch while preserving absorbed weapon damage);
     - **HF Murasama Base Sword**: Switch the required donor sword between **Tahir's Weapon** (default), **Medieval Long Sword**, or **Katana**;
     - **In-Game Speed Panel Master Switch (`F8`)**: Disabled by default to guarantee vanilla stability (pressing `F8` does nothing and standard speeds are enforced). Only after checking this switch and saving can you press **`F8`** in-game, toggle **`SPEED OVERRIDE`** to **`ON`**, and modify HF Blade, Murasama, and **Blade Mode** (`X`) swing speeds!

---

## 3. One-Click Clean Uninstallation

1. Completely exit *Dying Light*.
2. Double-click **`Uninstall_Mod.bat`** in your extracted mod folder and press `Enter`.
3. All modified game archives are losslessly restored from `*.backup-vanilla`, and the plugin/audio files are cleanly archived (no need to re-download the game on Steam!).

---

## 4. Troubleshooting (FAQ)

### Q1: Previously hit a `wasteland_PC.rpack` mismatch on `v0.1.0`, or got an archive structure error?
- **`v0.1.2` fully resolves regional / retail CDKey depot differences** (including `DW_DLC17\Data\wasteland_PC.rpack` variants)! Simply extract `DL1-MGRR-HF-Blades-v0.1.2.zip` and run `Install_Mod.bat` directly.
- If a required archive is corrupted on disk: Open Steam → right-click *Dying Light* → **Properties** → **Installed Files** → click **[Verify integrity of game files]**, then run `Install_Mod.bat` again.

### Q2: Windows Defender / Antivirus flags `avifil32.dll` or `hf_blades_patcher.exe`?
Unsigned native x64 DLL hooks and statically linked C++ tools can trigger heuristic false positives. Every line of C++ and Python source code is 100% open-source in this repository (`tools/native/` and `tools/patcher/`). Add an exclusion or compile from source yourself using `build_plugin.ps1` / `build_patcher.ps1`.

### Q3: Co-op / Multiplayer Support?
This mod alters game scripts (disabling PLS overrides) and local resource packs. **Single-player / offline play is recommended.** If playing private co-op with friends, all players must have the exact same mod version installed; avoid joining VAC-secured public matchmaking lobbies.
