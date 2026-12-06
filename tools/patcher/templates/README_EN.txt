======================================================================
  Dying Light 1 x MGRR Chinese Khopesh Cosmetic Replacer (MP/BTZ v0.1.0)
======================================================================

[ABOUT THIS EDITION]
  A pure client-side cosmetic branch of the MGRR HF Blades mod designed
  for public Co-op & Be the Zombie (Invasion) multiplayer:
  1. Replaces ONLY the vanilla Chinese Khopesh (wn_khopesh_a) mesh,
     textures, materials, and 256x256 shop/inventory icons.
     During installation, pick which blade replaces the Chinese Khopesh:
       [1] HF Blade    (Raiden's dark tactical steel)
       [2] HF Murasama (Sam's anodized crimson glowing steel)
     Re-run Install_Mod.bat anytime to switch between the two blades!
  2. Hides all 9 vanilla blueprint attachment submeshes (pipes/tape/mods)
     while keeping vanilla elemental particle FX (fire/electric/poison/etc.)
     fully intact.
  3. Zero .pak edits (Data3.pak untouched; no DLMM required).
  4. Zero native DLL injection (no avifil32.dll or memory hooks).
  5. Zero damage/reach/animation/audio changes; other players still see
     the vanilla Chinese Khopesh.

[HOW TO INSTALL]
  1. EXTRACT ALL files from the ZIP archive into a normal folder first.
  2. (Recommended) Run Backup_Saves.bat to back up your Dying Light saves.
  3. Close Dying Light completely and double-click Install_Mod.bat:
     - Confirm the auto-detected Dying Light directory;
     - Choose [1] HF Blade or [2] HF Murasama;
     - First run automatically backs up vanilla containers as *.backup-vanilla
       (weapons_PC ~3.2 GB takes a few seconds). Launch the game when done.

[MULTIPLAYER / INVASION NOTES]
  - Ensure your Dying Light folder has no other .pak script mods (modified
    DW\Data3.pak) or third-party proxy DLLs before joining public VAC/BTZ
    lobbies. The installer runs a read-only pre-flight check automatically.
  - Supports Steam 1.55 across all regional depots / retail CDKeys.
  - If your build lacks DW\DataJp.pak / DW\DataJp, the installer will
    automatically skip common_meshes_PC.rpack to avoid startup CRC errors
    (1P viewmodel, materials & icons still work; ground/3P mesh stays vanilla).

[UNINSTALL / RESTORE VANILLA]
  Close the game and double-click Uninstall_Mod.bat to restore 100%
  byte-identical vanilla archives from *.backup-vanilla (or run Steam's
  "Verify integrity of game files").
