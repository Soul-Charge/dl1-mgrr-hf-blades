<div align="center">

# DL1 × MGRR High-Frequency Blades Mod

Custom native weapon mod for *Dying Light 1* — brings **HF Blade** and **HF Murasama (Sheathed Iai)** into Harran with **zero overwrite of vanilla katanas**.

[**📦 Latest Release**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases) · [**🎬 Update Showcase (YouTube)**](https://youtu.be/LsR51dNjneI) · [**📖 Full Install & FAQ**](docs/INSTALL_EN.md) · [**🇨🇳 简体中文**](README.md) · [**🐛 Issues**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/issues)

<br>

![HF Murasama · Sheathed Iai Stance](docs/screenshots/07-murasama-sheath-charge.jpg)

</div>

> [!IMPORTANT]
> Current build: **`v0.2.2`** (beta) · Run **`Backup_Saves.bat`** from the extracted archive before installing or playing.  
> Tested on: **Windows 10 (64-bit) + Steam 1.55** (all regional Steam depots & retail CDKeys). Windows 11 is untested.

---

## ✨ Highlights

- **Independent 3D Models & Materials**: Custom world and 1P HQ meshes, BC3 textures, anodized crimson-steel emissive shading, 256×256 icons, and a standalone swing audio bank.
- **Sheathed Iai Quick-Draw (`v0.2` Rework)**: Hold LMB to sheathe the blade at your left hip and charge inside a 360° inward crimson arc; release to spend 10 Batteries for 4 staggered 3D slash waves and a `6.0m` 360° knockdown cleave.
- **`X`-Key Blade Mode**: Spend 10 Batteries for `10s` of `1.40×` swing speed, `1.20×` damage, armor-piercing strikes, and a minimal DX11 edge-glow / battery HUD (auto-disabled in menus).
- **Starter Blueprints & Resonance Tuning**: 4 custom developer blueprints unlocked from the start; consume any melee weapon to inherit its full panel damage (Murasama adds a `1.10×–1.60×` rarity bonus), with true infinite durability and `0` upgrade slots.
- **All-Depot & Multi-Mod Coexistence**: Supports vanilla (`DW\Data3.pak`) and DLMM (`mods\mods.ini`) setups with structure-aware dynamic injection and resource-level safe uninstallation.

---

## 🖼️ In-Game Showcase

- **Update Showcase (Sheathed Iai & Swing Fix)**: [https://youtu.be/LsR51dNjneI](https://youtu.be/LsR51dNjneI)
- **Original Release Full Showcase**: [https://www.youtube.com/watch?v=SfkKlGHkf2c](https://www.youtube.com/watch?v=SfkKlGHkf2c)

| HF Murasama · Sheathed Iai Slash | Dual Independent 3D Models |
| :---: | :---: |
| ![HF Murasama Sheathed Iai Slash](docs/screenshots/04-murasama-iai-slash.jpg) | ![Dual Independent 3D Models](docs/screenshots/01-dual-blades-models.jpg) |
| **`X` Blade Mode & Crimson Edge Glow** | **4 Starter Blueprints** |
| ![Blade Mode and HUD](docs/screenshots/05-blade-mode-hud.jpg) | ![Starter Blueprints Panel](docs/screenshots/06-blueprints-panel.jpg) |

<details>
<summary>More slash VFX screenshots & 3D scabbard renders</summary>

<br>

| HF Blade · Electric Cyan Crescent | HF Murasama · Molten Crimson Crescent |
| :---: | :---: |
| ![HF Blade Cyan Slash FX](docs/screenshots/02-hf-blade-slash-fx.jpg) | ![HF Murasama Crimson Slash FX](docs/screenshots/03-murasama-slash-fx.jpg) |
| **Murasama Scabbard Assembly (MGRR `pl1404`)** | **Mouth & Trigger Housing Close-Up** |
| ![Murasama Blade in Scabbard](docs/saya-preview/03-blade-in-scabbard.png) | ![Scabbard Mouth and Trigger](docs/saya-preview/05-mouth-trigger-closeup.png) |

</details>

> Enemy HP bars and damage numbers shown in the screenshots come from another mod by the same author (`dl1-hp-damage-numbers`), not this mod.

---

## 🚀 Quick Install & Config

1. **Download**: Go to [**Releases**](https://github.com/Soul-Charge/dl1-mgrr-hf-blades/releases) and grab the latest `DL1-MGRR-HF-Blades-v*.zip` (**do NOT** click the green `<> Code -> Download ZIP` button).
2. **Extract & Back Up**: Exit *Dying Light*, extract the entire archive, and double-click **`Backup_Saves.bat`** to back up your saves.
3. **Install**: Double-click **`Install_Mod.bat`**, press `Enter` to confirm your game directory and language (`Enter` for English / `2` for Simplified Chinese), and wait for verification to finish.

- **Customize**: Run **`Configure_Mod.bat`** to tweak crafting material counts, swap Murasama's donor sword, or enable the in-game **`F8`** speed tuning panel (off by default).
- **Uninstall**: Exit the game and run the updated **`Uninstall_Mod.bat`** to remove HF Blades while preserving coexisting mods (keep ~15 GB free; backups live under `HF-archive` in your game folder).
- **Full Guide & FAQ**: See [docs/INSTALL_EN.md](docs/INSTALL_EN.md) (English) or [docs/INSTALL.md](docs/INSTALL.md) (中文).

---

## ⚔️ Blade Specs at a Glance

| Spec | HF Blade | HF Murasama |
| :--- | :--- | :--- |
| **Rarity / Base DMG** | Orange · `520` (`1.150m`) | Platinum · `1100` (`1.241m`) |
| **Crafting** | Materials only (no base weapon) | Tahir's Weapon + materials |
| **Resonance Tuning** | Consume any melee weapon, 1:1 damage imprint | Same + `1.10×–1.60×` rarity bonus |
| **Signature Heavy** | Fast charged horizontal slash | **Sheathed Iai Slash** (10 Batteries · 4 crimson waves · `2.20×` DMG) |
| **`X` Blade Mode** | 10 Batteries / `10s` / `1.40×` speed / armor pierce | Same (`F8` tuning toggle via `Configure_Mod.bat`) |
| **Durability / Slots** | True infinite · non-repairable · `0` slots | Same |

---

## 🛠️ Developer Guide

<details>
<summary>Repository Structure</summary>

<br>

| Path | Description |
| :--- | :--- |
| `docs/` | Install guides (`INSTALL.md` / `INSTALL_EN.md`), screenshots (`screenshots/`), offline scabbard renders (`saya-preview/`) |
| `patches/` | Incremental script diffs (`scripts/*.patch`), new audio (`new_files/`), and CN/EN strings (`texts/`) |
| `tools/native/` | Native x64 C++ plugin source (`avifil32.dll` proxy, detour hooks, Iai state machine, DX11 HUD) |
| `tools/patcher/` | Zero-dependency container patcher (`hf_blades_patcher.cpp`), installer/uninstaller templates, release bundler |
| `tools/scripts/` | Patch applier, `.pak` builder/verifier, animation patcher, audio bank & scabbard assembly scripts |
| `tools/rp6/` · `msh/` · `model/` · `tex/` · `fx/` · `ui/` | Chrome Engine 6 RP6L container, mesh export, textures/materials, multi-map VFX & icon tooling |
| `research/` | Engine research notes, trail specs, and Murasama scabbard rebuild reports |
| `dist/mod-entry.txt` | Brief build, install, and controls reference |

</details>

<details>
<summary>Build from Source (Requires Local Steam DL1)</summary>

<br>

Close the game before building or installing. Always pass **vanilla backup files** as inputs when rebuilding any `.rpack` or `.mp` container.

```powershell
# 1. Apply incremental script patches and pack script .pak (Python 3.8+)
python tools/scripts/apply_patches.py --game-root "<YOUR_DYING_LIGHT_DIR>" --pack
python tools/scripts/verify_pak.py dist/MGRR_HF_Blades.pak --source build/pak

# 2. Build native plugin avifil32.dll and incremental patcher (MinGW-w64 g++)
pwsh -NoProfile -File tools/native/build_plugin.ps1
pwsh -NoProfile -File tools/patcher/build_patcher.ps1

# 3. Patch animations and inject VFX into the three main maps
python tools/scripts/patch_anims_rpack.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\common_anims_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\common_anims_PC.rpack" `
  --spec MGRBlade:1.0:trim --spec MGRMura:1.0:notrim --swing-fx

python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\slums_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\slums_PC.rpack"
python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW\Data\old_town_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\old_town_PC.rpack" --fx-tex-dir ""
python tools/fx/build_blade_trails.py `
  --src "<YOUR_DYING_LIGHT_DIR>\DW_DLC17\Data\wasteland_PC.rpack.backup-vanilla" `
  --out "<OUT_DIR>\wasteland_PC.rpack" --tex-template alberto_equipment_a_dif

# 4. Extract pure .hfbp deltas and package standalone release ZIP
python tools/patcher/make_release_bundle.py `
  --game-root "<YOUR_DYING_LIGHT_DIR>" `
  --dist-dir "<DIST_DIR>" `
  --patcher-exe dist/hf_blades_patcher.exe `
  --out-dir "<OUT_RELEASE_DIR>" `
  --version 0.2.2
```

</details>

<details>
<summary>Chrome Engine 6 Reverse-Engineering Notes</summary>

<br>

| Topic | Key Finding |
| :--- | :--- |
| RP6L zero-glitch expansion | Use `append_replaced=True` tail-append with 32-byte alignment; never shift existing resource offsets in place |
| `SequenceDef` `Repeat` / `Delay` | Sequences with non-zero `Delay` must set `Repeat(1)`; top-level `Delay(x)` accumulates sequentially |
| `GenArea("radial")` aura | Spawns particles on a ring perpendicular to `Direction`; negative velocity + zero gravity produces inward convergence |
| `player_1_fpp` `pelvis` frame | Local `+X` aligns with world up `(0, +1, 0)`; pass `direction=(1,0,0)` for horizontal world-plane VFX |
| Zero vanilla katana pollution | Normal speed stays `1.0×`; `AnimTrackInstance::Update` is scaled only during Blade Mode / Iai frames |
| Quickslot bounds crash fix | Runtime signature check patches the off-by-one `jg` bug on save-load quickslot cleanup to unsigned `jae` |

</details>

---

## 📄 About & License

- **License**: Original code, tooling, and documentation in this repo are released under the [MIT License](LICENSE).
- **Copyright Notice (Public Edition)**: Git history contains only original tooling, source code, incremental patch diffs, docs, and screenshots — **no** third-party game archives.
- **AI-Assisted Development (Vibe Coding)**: Built primarily with **Gemini 4 Neon**, **Carbon**, and **Opus 5.5**, and verified in-game on the author's Windows 10 machine.
