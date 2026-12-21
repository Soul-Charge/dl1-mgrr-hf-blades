======================================================================
  Dying Light 1 x Metal Gear Rising: Revengeance - HF Blades Mod
  Version: v0.2.1 | Quick Install & Usage Guide
======================================================================

[IMPORTANT NOTICE - PLEASE READ FIRST]
1. SAVE BACKUP NOTICE: This mod has not yet undergone extensive full-playthrough
   testing across all setups. Bugs may exist!
   Please run [Backup_Saves.bat] first to back up your save files!
2. OS COMPATIBILITY: Developed and tested on [Windows 10 64-bit] with Steam
   Dying Light (latest v1.55, all regional depots & retail CDKeys supported).
   [Windows 11 compatibility is UNTESTED].
3. Bug reports & feedback:
   https://github.com/Soul-Charge/dl1-mgrr-hf-blades/issues

----------------------------------------------------------------------
1. 3-Step Easy Installation (No Python or extra tools required)
----------------------------------------------------------------------
Step 1: Completely close Dying Light, then EXTRACT ALL files from this ZIP
        archive into any folder (do NOT run directly inside WinRAR/7-Zip!).
Step 2 (Recommended): Double-click [Backup_Saves.bat] to back up your saves!
        - Automatically locates your Steam (AppID 239140) & local saves and
          backs them up directly into this folder (DL1_SaveBackup_<timestamp>\).
Step 3: Double-click [Install_Mod.bat]:
        - Auto-detects your Steam Dying Light folder -> press [Enter] to confirm
          (or pick the folder containing DyingLightGame.exe if prompted).
        - Choose in-game text language -> press [Enter] for English (on non-Chinese
          Windows) or select [1]/[2] as prompted.
        - Wait ~10-30 seconds until "Installation Complete!" appears, then launch!

  * Automatic Compatibility (v0.1.4):
    - **v0.1.4 fixes**: uninstaller crash on read-only/locked avifil32.dll, with anti-lock hardening (attribute stripping, retry backoff, and in-place rename fallback).
    - **v0.1.3 fixes**: missing UI text on vanilla (no DLMM) installs, and multi-mod text coexistence.
    - All Steam Depots & Retail CDKeys: Structure-aware dynamic injection supports
      Store direct, Global ROW, JP Depot 302108, Low-Violence & Definitive Editions.
    - Vanilla game (no mod manager): Automatically backs up and installs into
      DW\Data3.pak out of the box.
    - DLMM (Dying Light Mod Manager) users: Automatically detects mods\mods.ini
      and mounts alongside your existing mods without conflict.
    - Players without "The Following" DLC: Automatically skips wasteland_PC.rpack.

----------------------------------------------------------------------
2. How to Craft Weapons & Use Skills In-Game
----------------------------------------------------------------------
1. Crafting Blueprints (Press [I] -> Blueprints tab; 4 blueprints unlocked by default):
   - [HF Blade (Orange)]: Crafted from materials (Batteries x30, Electronic Parts x10,
     Power Cable x30, Metal Parts x30, Blade x10). No base weapon needed.
   - [HF Murasama (Platinum)]: Crafted using [Tahir's Weapon] + materials (Batteries x50,
     Electronic Parts x25, Power Cable x30, Metal Parts x30, Blade x20).
   - [HF Blade - Resonance Tuning]: Consumes any melee weapon + 5 Batteries to 1:1
     imprint the donor weapon's full panel damage onto HF Blade.
   - [HF Murasama - Resonance Tuning]: Consumes any melee weapon + 5 Batteries to
     inherit its panel damage PLUS an extra quality multiplier (1.10x to 1.60x).

2. Special Controls & Abilities:
   - [Press X - Blade Mode]:
     While holding either blade, press [X] to spend 10 Batteries for 10s of
     overdrive (1.40x swing speed + armor-piercing true damage + 1.20x damage
     multiplier, with minimal battery & timer HUD).
   - [Hold Left Mouse Button - Murasama Iai Quick-Draw Slash]:
     Requires the vanilla "Power Attack" melee skill & 10 Batteries.
     While holding HF Murasama, [HOLD LMB] to sheathe at your left hip (360-degree
     crimson HF arc aura), then [RELEASE LMB] to spend 10 Batteries and unleash
     a high-speed horizontal slash with 4 staggered 3D crimson slash waves,
     knocking down and slicing enemies within a 6.0m radius (2.20x damage)!
   - [Crafting Material GUI & In-Game F8 Speed Panel Switch]:
     Double-click [Configure_Mod.bat] to open the visual configuration GUI:
     1) Adjust existing crafting material counts for HF Blade, HF Murasama & Resonance,
        and switch HF Murasama's base sword between [Tahir's Weapon], [Medieval Long Sword],
        or [Katana] (exit game before saving);
     2) Master switch for the in-game [F8] Speed Panel (OFF by default for stability):
        only when enabled here can you press [F8] in-game, turn [SPEED OVERRIDE] ON,
        and modify HF Blade, Murasama & [X] Blade Mode swing speeds!

----------------------------------------------------------------------
3. One-Click Clean Uninstallation
----------------------------------------------------------------------
1. Completely exit Dying Light.
2. Double-click [Uninstall_Mod.bat] and press [Enter].
3. Only matching HF resources are removed from shared archives and Yamato
   snapshots. Originals are retained in HF-archive under the game folder.
   Allow about 15 GB per install or uninstall. If a patch does not match,
   keep the backups and avoid older uninstallers.
