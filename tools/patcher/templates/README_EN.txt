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
  - Start from a 100% clean vanilla Dying Light folder (no modified Data0..3.pak,
    no other .rpack/.mp mods, and NO proxy/ReShade DLLs or .addon64/.asi plugins).
    The installer automatically runs a comprehensive read-only cleanliness check.
  - Supports Steam 1.55 across all regional depots / retail CDKeys (if Steam
    updates the game or you run Verify Integrity, re-installing automatically
    archives any outdated .backup-vanilla and refreshes from the new vanilla file).
  - When DW\DataJp.pak / DW\DataJp is present, 3P/world meshes are also patched
    (high-level human AI carrying wn_khopesh_a will visually hold the blade too,
    with zero reach/damage change). Do NOT manually delete DW\DataJp while the
    mod is installed -- run Uninstall_Mod.bat first to avoid startup CRC errors.
  - If your build lacks DW\DataJp, common_meshes_PC.rpack is skipped automatically
    (1P viewmodel, materials & icons still work; ground/3P mesh stays vanilla).
  - Anti-cheat boundary: Zero DLLs, zero PE edits, and zero engine MP CRC changes
    (binary-verified). However, Valve VAC rules are closed-source server-delivered
    modules, so modifying disk assets of a VAC-secured game always carries a small
    theoretical non-zero risk. Never mix with DLL hooks or .pak script mods.

[UNINSTALL / RESTORE VANILLA]
  Close the game and double-click Uninstall_Mod.bat to restore 100%
  byte-identical vanilla archives from *.backup-vanilla (or run Steam's
  "Verify integrity of game files").
