param(
    [string]$GameRoot = "",
    [ValidateSet("", "cn", "en")]
    [string]$Lang = "",
    [ValidateSet("", "cn", "en")]
    [string]$UiLang = "",
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# 共享库：common_texts_all.bin 读写 / .pak 文本注入（Test-DlmmEnabled 等）
. (Join-Path $PSScriptRoot "lib_textsbin.ps1")

if ([string]::IsNullOrWhiteSpace($UiLang)) {
    $cult = [System.Globalization.CultureInfo]::CurrentUICulture.Name
    if ($cult -match '^zh') { $UiLang = "cn" } else { $UiLang = "en" }
}
$isEn = ($UiLang -eq "en")

function Msg([string]$cn, [string]$en) {
    if ($isEn) { return $en } else { return $cn }
}

function Test-HfBladesOwnedPak([string]$pakPath) {
    # 判断某个 pak 是否为“本模组自有包”（含高频刀蓝图脚本标记）：
    # 只有自有包才允许剥离其中的文本表，避免误伤原版 DW\Data3.pak。
    try {
        $zip = [System.IO.Compression.ZipFile]::OpenRead($pakPath)
        try {
            $entry = $null
            foreach ($e in $zip.Entries) {
                $n = ($e.FullName -replace '\\', '/').ToLowerInvariant()
                if ($n -eq "data/scripts/inventory/inventory_special.scr") { $entry = $e; break }
            }
            if ($null -eq $entry) { return $false }
            $sr = New-Object System.IO.StreamReader($entry.Open(), [System.Text.Encoding]::UTF8)
            try { $txt = $sr.ReadToEnd() } finally { $sr.Dispose() }
            return ($txt.IndexOf("Craftplan_MGR_HF_Blade", [System.StringComparison]::Ordinal) -ge 0)
        } finally {
            $zip.Dispose()
        }
    } catch {
        return $false
    }
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host (Msg "  DL1 x MGRR 高频刀模组 一键安装程序 (v0.1.2)" "  DL1 x MGRR HF Blades One-Click Installer (v0.1.2)") -ForegroundColor Cyan
Write-Host (Msg "  开发与实测环境: Windows 10 (64位) | 全区服/第三方 CDK 自动兼容" "  Tested on Windows 10 (64-bit) | All Steam Depots & Retail CDKs Supported") -ForegroundColor Yellow
Write-Host (Msg "  提示: Windows 11 未测试兼容性，安装前建议先运行 Backup_Saves.bat 备份存档" "  Notice: Win11 untested. Please run Backup_Saves.bat to back up saves first!") -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

if (Get-Process -Name "DyingLightGame" -ErrorAction SilentlyContinue) {
    Write-Host (Msg "[错误] 检测到《消逝的光芒》(DyingLightGame.exe) 正在运行！" "[ERROR] DyingLightGame.exe is currently running!") -ForegroundColor Red
    Write-Host (Msg "请先完全退出游戏，再重新双击 Install_Mod.bat 进行安装。" "Please close the game completely and run Install_Mod.bat again.") -ForegroundColor Yellow
    exit 1
}

$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$patcherExe   = Join-Path $installerDir "hf_blades_patcher.exe"
$patchesDir   = Join-Path $installerDir "patches"
$filesDir     = Join-Path $installerDir "files"

if (-not (Test-Path -LiteralPath $patcherExe)) {
    Write-Host (Msg "[错误] 缺少补丁程序: $patcherExe" "[ERROR] Missing patcher executable: $patcherExe") -ForegroundColor Red
    Write-Host (Msg "请确保已将压缩包【完整解压】到文件夹后再运行，不要直接在压缩包预览窗口内双击！" "Please EXTRACT ALL files from the ZIP archive into a folder before running!") -ForegroundColor Yellow
    exit 1
}

function Test-ValidDyingLightDir([string]$dir) {
    if ([string]::IsNullOrWhiteSpace($dir)) { return $false }
    $exe = Join-Path $dir "DyingLightGame.exe"
    $rp  = Join-Path $dir "DW\Data\common_meshes_PC.rpack"
    return ((Test-Path -LiteralPath $exe) -and (Test-Path -LiteralPath $rp))
}

function Find-DyingLightRoot {
    $candidates = New-Object System.Collections.Generic.List[string]

    $steamPaths = @()
    foreach ($reg in @("HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam", "HKLM:\SOFTWARE\Valve\Steam")) {
        if (Test-Path $reg) {
            try {
                $p1 = (Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue).SteamPath
                $p2 = (Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue).InstallPath
                if ($p1) { $steamPaths += ($p1 -replace '/', '\') }
                if ($p2) { $steamPaths += ($p2 -replace '/', '\') }
            } catch {}
        }
    }

    foreach ($sp in ($steamPaths | Select-Object -Unique)) {
        $candidates.Add((Join-Path $sp "steamapps\common\Dying Light"))
        $vdf = Join-Path $sp "steamapps\libraryfolders.vdf"
        if (Test-Path -LiteralPath $vdf) {
            try {
                $lines = Get-Content -LiteralPath $vdf -ErrorAction SilentlyContinue
                foreach ($line in $lines) {
                    if ($line -match '"path"\s+"([^"]+)"') {
                        $lib = $Matches[1] -replace '\\\\', '\'
                        $candidates.Add((Join-Path $lib "steamapps\common\Dying Light"))
                    }
                }
            } catch {}
        }
    }

    $drives = Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue
    foreach ($d in $drives) {
        $r = $d.Root
        $candidates.Add((Join-Path $r "SteamLibrary\steamapps\common\Dying Light"))
        $candidates.Add((Join-Path $r "Program Files (x86)\Steam\steamapps\common\Dying Light"))
        $candidates.Add((Join-Path $r "Steam\steamapps\common\Dying Light"))
        $candidates.Add((Join-Path $r "Games\Dying Light"))
    }

    foreach ($c in ($candidates | Select-Object -Unique)) {
        if (Test-ValidDyingLightDir $c) {
            return (Resolve-Path -LiteralPath $c).Path
        }
    }
    return ""
}

function Select-FolderDialog([string]$desc) {
    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
        $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
        $dlg.Description = $desc
        $dlg.ShowNewFolderButton = $false
        $res = $dlg.ShowDialog()
        if ($res -eq [System.Windows.Forms.DialogResult]::OK) {
            return $dlg.SelectedPath
        }
    } catch {}
    return ""
}

# 1. Locate Dying Light directory
if ([string]::IsNullOrWhiteSpace($GameRoot)) {
    $detected = Find-DyingLightRoot
    $dlgTitle = Msg "请选择《消逝的光芒》(含 DyingLightGame.exe) 的游戏根目录" "Select your Dying Light root folder (containing DyingLightGame.exe)"
    if ($detected) {
        Write-Host (Msg "[1/4] 自动检测到《消逝的光芒》安装目录:" "[1/4] Auto-detected Dying Light installation directory:") -ForegroundColor Green
        Write-Host "      $detected" -ForegroundColor White
        if ($NonInteractive) {
            $GameRoot = $detected
        } else {
            $ans = Read-Host (Msg "直接按 [Enter] 确认安装到此目录，或输入 N 手动选择其他目录" "Press [Enter] to confirm this folder, or type N to choose another folder")
            if ($ans -match '^[Nn]') {
                $picked = Select-FolderDialog $dlgTitle
                if ($picked) {
                    $GameRoot = $picked
                } else {
                    $GameRoot = (Read-Host (Msg "请粘贴《消逝的光芒》安装目录完整路径" "Paste the full path to your Dying Light directory")).Trim('"').Trim()
                }
            } else {
                $GameRoot = $detected
            }
        }
    } else {
        if ($NonInteractive) {
            Write-Host (Msg "[错误] 未能自动定位游戏目录，请通过 -GameRoot 指定路径。" "[ERROR] Could not auto-detect game directory. Specify -GameRoot.") -ForegroundColor Red
            exit 1
        }
        Write-Host (Msg "[提示] 未能自动定位 Steam 游戏目录，请在弹出的窗口中选择 DyingLightGame.exe 所在的文件夹..." "[INFO] Could not auto-locate Steam folder. Please select the Dying Light folder in the dialog...") -ForegroundColor Yellow
        $picked = Select-FolderDialog $dlgTitle
        if ($picked) {
            $GameRoot = $picked
        } else {
            $GameRoot = (Read-Host (Msg "或者直接粘贴《消逝的光芒》安装目录路径后回车" "Or paste the full path to your Dying Light folder and press Enter")).Trim('"').Trim()
        }
    }
}

$GameRoot = $GameRoot.Trim('"').Trim()
if (-not (Test-ValidDyingLightDir $GameRoot)) {
    Write-Host (Msg "[错误] 无效的游戏目录: $GameRoot" "[ERROR] Invalid Dying Light directory: $GameRoot") -ForegroundColor Red
    Write-Host (Msg "该目录下未找到 DyingLightGame.exe 或 DW\Data\common_meshes_PC.rpack。" "Could not find DyingLightGame.exe or DW\Data\common_meshes_PC.rpack in that folder.") -ForegroundColor Yellow
    exit 1
}
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path

# 2. Choose in-game text localization
if ([string]::IsNullOrWhiteSpace($Lang)) {
    if ($NonInteractive) {
        if ($isEn) { $Lang = "en" } else { $Lang = "cn" }
    } else {
        Write-Host ""
        if ($isEn) {
            Write-Host "Select in-game weapon & blueprint text language:" -ForegroundColor Cyan
            Write-Host "  [1] English (Default, press Enter)"
            Write-Host "  [2] Simplified Chinese (zh-CN)"
            $lAns = Read-Host "Select [1/2]"
            if ($lAns -eq "2") { $Lang = "cn" } else { $Lang = "en" }
        } else {
            Write-Host "请选择模组武器与蓝图的显示语言:" -ForegroundColor Cyan
            Write-Host "  [1] 简体中文 (默认，直接按 Enter)"
            Write-Host "  [2] English"
            $lAns = Read-Host "请输入序号 [1/2]"
            if ($lAns -eq "2") { $Lang = "en" } else { $Lang = "cn" }
        }
    }
}
if ($isEn) {
    Write-Host ("      Selected language: " + $(if ($Lang -eq "en") { "English" } else { "Simplified Chinese (zh-CN)" })) -ForegroundColor Gray
} else {
    Write-Host ("      已选择语言: " + $(if ($Lang -eq "en") { "English" } else { "简体中文" })) -ForegroundColor Gray
}
Write-Host (Msg "      提示: 简体中文 / English 及其它【已安装】的语言包都会自动注入对应本地化文本，无需额外操作。" "      Note: Simplified Chinese, English and every other INSTALLED language pack are injected automatically.") -ForegroundColor DarkYellow
Write-Host ""

# 3. Patch 8 container archives
Write-Host (Msg "[2/4] 正在注入双刀模型、贴图、发光材质、动画与多地图刀光特效..." "[2/4] Injecting blade meshes, textures, materials, animations & map FX...") -ForegroundColor Cyan
Write-Host (Msg "      (首次安装会自动备份原版文件为 *.backup-vanilla，weapons_PC 约 3.2GB 需数秒，请勿关闭窗口)" "      (First run backs up vanilla files as *.backup-vanilla; weapons_PC ~3.2GB takes a few seconds)") -ForegroundColor Gray

$patchItems = @(
    @{ Patch="common_meshes_PC.rpack.hfbp";   Rel="DW\Data\common_meshes_PC.rpack";    Optional=$false; DescCn="世界模型与全局刀光贴图";     DescEn="World meshes & global FX textures" },
    @{ Patch="weapons_PC.rpack.hfbp";         Rel="DW\Data\weapons_PC.rpack";          Optional=$false; DescCn="第一人称高模与双刀专属贴图"; DescEn="1P HQ meshes & custom blade textures" },
    @{ Patch="optimized_dx11.mp.hfbp";        Rel="DW\Data\optimized_dx11.mp";         Optional=$false; DescCn="战术暗钢与村雨红刃自发光材质"; DescEn="Dark steel & Murasama emissive materials" },
    @{ Patch="menu_shop_items_PC.rpack.hfbp"; Rel="DW\Data\menu_shop_items_PC.rpack";  Optional=$false; DescCn="背包与商店 256x256 武器预览图"; DescEn="256x256 inventory/shop preview icons" },
    @{ Patch="common_anims_PC.rpack.hfbp";    Rel="DW\Data\common_anims_PC.rpack";     Optional=$false; DescCn="独立挥砍与村雨居合拔刀斩动画"; DescEn="Custom swings & Murasama Iai animations" },
    @{ Patch="slums_PC.rpack.hfbp";           Rel="DW\Data\slums_PC.rpack";            Optional=$false; DescCn="贫民窟地图刀光与拔刀斩特效"; DescEn="Slums blade trails & Iai slash FX" },
    @{ Patch="old_town_PC.rpack.hfbp";        Rel="DW\Data\old_town_PC.rpack";         Optional=$false; DescCn="老城区地图刀光与拔刀斩特效"; DescEn="Old Town blade trails & Iai slash FX" },
    @{ Patch="wasteland_PC.rpack.hfbp";       Rel="DW_DLC17\Data\wasteland_PC.rpack";  Optional=$true;  DescCn="信徒乡村地图刀光与拔刀斩特效"; DescEn="The Following Countryside FX" }
)

$idx = 0
$total = $patchItems.Count
$workDir = Join-Path $installerDir "work"

function Invoke-PatcherSafe([string[]]$argList) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $o = & $patcherExe @argList 2>&1
        $c = $LASTEXITCODE
        return @{ Code = $c; Text = (($o | ForEach-Object { "$_" }) -join " ").Trim() }
    } finally {
        $ErrorActionPreference = $prev
    }
}

foreach ($item in $patchItems) {
    $idx++
    $pFile = Join-Path $patchesDir $item.Patch
    $tFile = Join-Path $GameRoot $item.Rel
    $bkFile = $tFile + ".backup-vanilla"
    $desc = if ($isEn) { $item.DescEn } else { $item.DescCn }
    Write-Host ("  [{0}/{1}] {2} ({3}) ..." -f $idx, $total, $item.Rel, $desc) -NoNewline

    if (-not (Test-Path -LiteralPath $tFile)) {
        if ($item.Optional) {
            Write-Host (Msg " [跳过: 未检测到《信徒》DLC]" " [SKIP: The Following DLC not installed]") -ForegroundColor DarkYellow
            continue
        } else {
            Write-Host (Msg " [失败]" " [FAILED]") -ForegroundColor Red
            Write-Host (Msg "[错误] 找不到必需的游戏文件: $tFile" "[ERROR] Missing required game archive: $tFile") -ForegroundColor Red
            exit 2
        }
    }

    $chk = Invoke-PatcherSafe @("check", $pFile, $tFile)
    if ($chk.Code -eq 0) {
        Write-Host (" " + $chk.Text) -ForegroundColor Green
        continue
    }

    $canProceed = $false
    if ($chk.Code -eq 1) {
        if (-not (Test-Path -LiteralPath $bkFile)) {
            [System.IO.File]::Copy($tFile, $bkFile, $false)
            $canProceed = $true
        } else {
            $bkChk = Invoke-PatcherSafe @("check", $pFile, $bkFile)
            if ($bkChk.Code -eq 1) {
                $canProceed = $true
            }
        }
    } elseif ($chk.Code -eq 2 -and (Test-Path -LiteralPath $bkFile)) {
        $bkChk = Invoke-PatcherSafe @("check", $pFile, $bkFile)
        if ($bkChk.Code -eq 1) {
            $canProceed = $true
        }
    }

    if (-not $canProceed) {
        if ($item.Optional) {
            Write-Host (Msg " [跳过: 可选地图包校验异常，不影响本体与双刀核心功能]" " [SKIP: Optional DLC archive check failed; base game & blades unaffected]") -ForegroundColor DarkYellow
            continue
        }
        Write-Host (Msg " [容器结构校验失败]" " [Archive structure check failed]") -ForegroundColor Red
        Write-Host ""
        Write-Host (Msg "[安装安全中止] $($item.Rel) 文件已损坏或缺少干净的原版备份！" "[ABORTED SAFELY] $($item.Rel) is corrupted or missing a clean vanilla backup!") -ForegroundColor Red
        Write-Host (Msg "解决方法: 打开 Steam -> 右键《Dying Light》-> 属性 -> 已安装文件 -> 点击【验证游戏文件的完整性】，待修复完成后重新运行本安装程序即可。" "Solution: In Steam -> right-click Dying Light -> Properties -> Installed Files -> click [Verify integrity of game files], then run Install_Mod.bat again.") -ForegroundColor Yellow
        exit 20
    }

    $res = Invoke-PatcherSafe @("apply", $pFile, $tFile)
    if ($res.Code -eq 3 -or $res.Code -eq 6) {
        if (-not (Test-Path -LiteralPath $workDir)) {
            New-Item -ItemType Directory -Force -Path $workDir | Out-Null
        }
        $stageOut = Join-Path $workDir ((Split-Path $tFile -Leaf) + ".patched")
        $res = Invoke-PatcherSafe @("build", $pFile, $bkFile, $stageOut)
        if ($res.Code -eq 0) {
            [System.IO.File]::Copy($stageOut, $tFile, $true)
            [System.IO.File]::WriteAllBytes($stageOut, @())
        }
    }

    if ($res.Code -eq 0) {
        Write-Host (" " + $res.Text) -ForegroundColor Green
    } elseif ($item.Optional) {
        Write-Host (Msg " [跳过: 可选地图包注入异常，不影响本体游玩]" " [SKIP: Optional DLC archive patch failed; base game unaffected]") -ForegroundColor DarkYellow
    } else {
        Write-Host ((Msg " [失败: 退出码 " " [FAILED: exit code ") + $res.Code + "]") -ForegroundColor Red
        Write-Host $res.Text -ForegroundColor Red
        exit $res.Code
    }
}

# 4. Deploy audio bank, WAVs, and native plugin DLL
Write-Host ""
Write-Host (Msg "[3/4] 正在部署独立音频银行、刀刃模式/拔刀斩音效与原生插件..." "[3/4] Deploying custom audio bank, sound effects & native x64 plugin...") -ForegroundColor Cyan

$modsDir = Join-Path $GameRoot "mods"
$modSubDir = Join-Path $modsDir "MGRR_HF_Blades"
if (-not (Test-Path -LiteralPath $modSubDir)) {
    New-Item -ItemType Directory -Force -Path $modSubDir | Out-Null
}

$wavList = @(
    "blade_mode_enter.wav",
    "blade_mode_exit.wav",
    "murasama_iai_charge.wav",
    "murasama_iai_slash.wav"
)
foreach ($w in $wavList) {
    Copy-Item -LiteralPath (Join-Path $filesDir $w) -Destination (Join-Path $modSubDir $w) -Force
}
Write-Host (Msg "  [OK] 已安装 4 个专属音效 WAV -> mods\MGRR_HF_Blades\" "  [OK] Installed 4 custom WAV sound effects -> mods\MGRR_HF_Blades\") -ForegroundColor Green

$csbDst = Join-Path $GameRoot "DW\Data\mgrr_hf_blades.csb"
Copy-Item -LiteralPath (Join-Path $filesDir "mgrr_hf_blades.csb") -Destination $csbDst -Force
Write-Host (Msg "  [OK] 已安装挥砍音频银行 -> DW\Data\mgrr_hf_blades.csb" "  [OK] Installed swing audio bank -> DW\Data\mgrr_hf_blades.csb") -ForegroundColor Green

function Get-Sha256Hex([string]$filePath) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($filePath)
    try {
        $bytes = $sha.ComputeHash($fs)
        return [System.BitConverter]::ToString($bytes).Replace("-", "")
    } finally {
        $fs.Dispose()
        $sha.Dispose()
    }
}

$dllSrc = Join-Path $filesDir "avifil32.dll"
$dllDst = Join-Path $GameRoot "avifil32.dll"
if (Test-Path -LiteralPath $dllDst) {
    $srcHash = Get-Sha256Hex $dllSrc
    $dstHash = Get-Sha256Hex $dllDst
    if ($srcHash -ne $dstHash) {
        $dllBk = Join-Path $GameRoot "avifil32.dll.backup-before-hf"
        if (-not (Test-Path -LiteralPath $dllBk)) {
            Copy-Item -LiteralPath $dllDst -Destination $dllBk -Force
        }
    }
}
Copy-Item -LiteralPath $dllSrc -Destination $dllDst -Force
Write-Host (Msg "  [OK] 已安装原生插件 -> avifil32.dll (保留已有 mgrr_blades.ini 配置不覆盖)" "  [OK] Installed native plugin -> avifil32.dll (existing mgrr_blades.ini preserved)") -ForegroundColor Green

# 5. Mount script pak & inject localization text tables
Write-Host ""
Write-Host (Msg "[4/4] 正在配置脚本包挂载与本地化文本注入..." "[4/4] Configuring script pak mount & localization text injection...") -ForegroundColor Cyan

$scriptPakSrc = Join-Path $filesDir "MGRR_HF_Blades.pak"
if (-not (Test-Path -LiteralPath $scriptPakSrc)) {
    Write-Host (Msg "[错误] 缺少脚本包: $scriptPakSrc" "[ERROR] Missing script pak: $scriptPakSrc") -ForegroundColor Red
    exit 3
}

# 5.1 旧版独立语言 pak 退役：就地改名为 *.deprecated（不物理删除，避免被误挂载）
$retiredList = New-Object System.Collections.Generic.List[string]
foreach ($oldPak in @(Get-ChildItem -LiteralPath $modSubDir -Filter "MGRR_HF_Blades_text_*.pak" -File -ErrorAction SilentlyContinue)) {
    if (Test-Path -LiteralPath ($oldPak.FullName + ".deprecated")) { continue }
    try {
        Rename-Item -LiteralPath $oldPak.FullName -NewName ($oldPak.Name + ".deprecated") -Force
        $retiredList.Add($oldPak.Name + ".deprecated") | Out-Null
    } catch {
        Write-Host (Msg "  [警告] 旧版语言包改名失败: $($oldPak.FullName)" "  [WARN] Failed to rename legacy text pak: $($oldPak.FullName)") -ForegroundColor Yellow
    }
}
foreach ($rp in @($retiredList)) {
    Write-Host (Msg "  [OK] 旧版独立语言包已退役（改名保留）: $rp" "  [OK] Legacy standalone text pak retired (renamed, kept): $rp") -ForegroundColor Gray
}

$dlmmEnabled = Test-DlmmEnabled -GameRoot $GameRoot
$dlmmIni = Join-Path $modsDir "mods.ini"
$mountMode = "Data3"

if ($dlmmEnabled) {
    $mountMode = "DLMM"
    Copy-Item -LiteralPath $scriptPakSrc -Destination (Join-Path $modSubDir "MGRR_HF_Blades.pak") -Force

    $iniBk = Join-Path $modSubDir "mods.ini.backup-before-hf"
    if (-not (Test-Path -LiteralPath $iniBk)) {
        Copy-Item -LiteralPath $dlmmIni -Destination $iniBk -Force
    }

    # mods.ini 只保留 1 行挂载条目（脚本包彻底不含文本）
    $lineMain = "Data3.pak = mods\MGRR_HF_Blades\MGRR_HF_Blades.pak"

    $rawLines = [System.IO.File]::ReadAllLines($dlmmIni, [System.Text.Encoding]::UTF8)
    $outLines = New-Object System.Collections.Generic.List[string]
    $hasHeader = $false
    foreach ($l in $rawLines) {
        if ($l.Trim() -eq "[PakMounts]") { $hasHeader = $true }
        if ($l -notmatch 'MGRR_HF_Blades\.pak' -and $l -notmatch 'MGRR_HF_Blades_text_') {
            $outLines.Add($l)
        }
    }
    while ($outLines.Count -gt 0 -and $outLines[$outLines.Count - 1].Trim() -eq "") {
        $outLines.RemoveAt($outLines.Count - 1)
    }
    if (-not $hasHeader) {
        $outLines.Add("[PakMounts]")
    }
    $outLines.Add($lineMain)
    $outLines.Add("")
    [System.IO.File]::WriteAllLines($dlmmIni, $outLines, (New-Object System.Text.UTF8Encoding($false)))

    Write-Host (Msg "  [OK] 已启用 DLMM 多模组兼容挂载模式（脚本包不含任何文本）" "  [OK] DLMM multi-mod compatible mount mode enabled (script pak carries no text)") -ForegroundColor Green
    Write-Host "       -> $lineMain" -ForegroundColor Gray

    # 旧版非 DLMM 安装可能在 DW\Data3.pak 残留文本表 -> 剥离（仅移除条目，不整包还原）
    $data3Legacy = Join-Path $GameRoot "DW\Data3.pak"
    if (Test-Path -LiteralPath $data3Legacy) {
        if (Test-HfBladesOwnedPak $data3Legacy) {
            try {
                $stripRes = Remove-EntryFromPak -PakPath (Join-Path $GameRoot "DW\Data3.pak") -EntryName "data/maps/common_texts_all.bin"
                if ($stripRes.Changed) {
                    Write-Host (Msg "  [OK] 已从 DW\Data3.pak 剥离旧版残留文本表" "  [OK] Stripped the legacy text table from DW\Data3.pak") -ForegroundColor Green
                }
            } catch {
                Write-Host (Msg "  [警告] 剥离 DW\Data3.pak 旧文本表失败: $($_.Exception.Message)" "  [WARN] Failed to strip the legacy text table from DW\Data3.pak: $($_.Exception.Message)") -ForegroundColor Yellow
            }
        } else {
            Write-Host (Msg "  [提示] DW\Data3.pak 非本模组自有包（疑似原版），已跳过文本表剥离以免误伤" "  [INFO] DW\Data3.pak is not owned by this mod (looks vanilla) - legacy text table strip skipped to avoid collateral damage") -ForegroundColor Gray
        }
    }
} else {
    $mountMode = "Data3"
    $data3Dst = Join-Path $GameRoot "DW\Data3.pak"
    $data3Bk  = Join-Path $GameRoot "DW\Data3.pak.backup-vanilla"

    if (-not (Test-Path -LiteralPath $data3Bk) -and (Test-Path -LiteralPath $data3Dst)) {
        $curLen = (Get-Item -LiteralPath $data3Dst).Length
        if ($curLen -gt 4096 -and (-not $NonInteractive)) {
            Write-Host (Msg "  [注意] 检测到 DW\Data3.pak 体积为 $curLen 字节，可能已装有其他覆盖 Data3.pak 的模组。" "  [NOTICE] DW\Data3.pak is $curLen bytes and may contain another Data3.pak mod.") -ForegroundColor Yellow
            $cAns = Read-Host (Msg "  是否先将其备份为 Data3.pak.backup-vanilla 并继续安装？(直接回车继续 / 输入 N 取消)" "  Back it up as Data3.pak.backup-vanilla and continue? (Press Enter to continue / N to cancel)")
            if ($cAns -match '^[Nn]') {
                Write-Host (Msg "已取消 Data3.pak 覆盖。如需多模组共存，建议先安装 Dying Light Mod Manager (DLMM) 后再运行安装。" "Cancelled. To use multiple pak mods together, install Dying Light Mod Manager (DLMM) first.") -ForegroundColor Yellow
                exit 0
            }
        }
        Copy-Item -LiteralPath $data3Dst -Destination $data3Bk -Force
    }
    Copy-Item -LiteralPath $scriptPakSrc -Destination $data3Dst -Force
    Write-Host (Msg "  [OK] 未安装 DLMM，已自动采用纯净原版直装模式 -> DW\Data3.pak (纯脚本包，已备份原文件)" "  [OK] No DLMM found - installed the pure script package -> DW\Data3.pak (vanilla backed up)") -ForegroundColor Green
}

# 5.2 统一语言包增量注入（DLMM 与非 DLMM 均执行）
$cnJsonPath = Join-Path $filesDir "newtexts_cn.json"
$enJsonPath = Join-Path $filesDir "newtexts_en.json"
foreach ($jPath in @($cnJsonPath, $enJsonPath)) {
    if (-not (Test-Path -LiteralPath $jPath)) {
        Write-Host (Msg "[错误] 缺少本地化词条文件: $jPath" "[ERROR] Missing localization entries file: $jPath") -ForegroundColor Red
        exit 4
    }
}

$textResult = $null
try {
    $textResult = Invoke-HfBladesTextPatch -GameRoot $GameRoot -CnJsonPath $cnJsonPath -EnJsonPath $enJsonPath
} catch {
    Write-Host (Msg "[错误] 本地化文本注入失败: $($_.Exception.Message)" "[ERROR] Localization text injection failed: $($_.Exception.Message)") -ForegroundColor Red
    exit 5
}

$patchedPakList   = @($textResult.PatchedPaks)
$patchedLooseList = @($textResult.PatchedLoose)
$textErrList      = @($textResult.Errors)

Write-Host (Msg "  [OK] 已向已安装语言包增量注入 14 条高频刀本地化词条：" "  [OK] Injected 14 HF Blades localization entries into the installed language packs:") -ForegroundColor Green
foreach ($tp in $patchedPakList)   { Write-Host ("       -> (pak)   " + $tp) -ForegroundColor Gray }
foreach ($tl in $patchedLooseList) { Write-Host ("       -> (loose) " + $tl) -ForegroundColor Gray }
if ($patchedPakList.Count -eq 0 -and $patchedLooseList.Count -eq 0) {
    Write-Host (Msg "       (未发现可注入的语言包或散装文本表，请确认游戏已安装对应语言包)" "       (No injectable language pack or loose text table found - please check the installed language packs)") -ForegroundColor Yellow
}
if ($textErrList.Count -gt 0) {
    Write-Host (Msg "  [错误] 本地化文本注入出现错误：" "  [ERROR] Localization text injection reported errors:") -ForegroundColor Red
    foreach ($te in $textErrList) { Write-Host ("       " + $te) -ForegroundColor Red }
    exit 6
}

# 5.3 manifest 账本（含文本注入账目，供卸载脚本精准回滚）
$manifestObj = [ordered]@{
    version            = "0.1.2"
    mode               = $mountMode
    lang               = $Lang
    installed_at       = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
    text_patch_mode    = "inplace_14keys"
    text_keys          = @($textResult.Keys)
    text_patched_paks  = @($patchedPakList)
    text_patched_loose = @($patchedLooseList)
}
$manifestJson = ($manifestObj | ConvertTo-Json -Depth 6)
$manifestPath = Join-Path $modSubDir "hf_blades_manifest.json"
[System.IO.File]::WriteAllText($manifestPath, $manifestJson, (New-Object System.Text.UTF8Encoding($false)))
# 兼容旧工具链：同名同内容再写一份 install_manifest.json
[System.IO.File]::WriteAllText((Join-Path $modSubDir "install_manifest.json"), $manifestJson, (New-Object System.Text.UTF8Encoding($false)))
Write-Host (Msg "  [OK] 已写入安装账本 -> mods\MGRR_HF_Blades\hf_blades_manifest.json" "  [OK] Wrote the install ledger -> mods\MGRR_HF_Blades\hf_blades_manifest.json") -ForegroundColor Green

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host (Msg "  安装成功！现在可以直接启动《消逝的光芒》体验模组了！" "  Installation Complete! You can now launch Dying Light and play!") -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
if ($isEn) {
    Write-Host "  [How to Obtain the Blades In-Game]" -ForegroundColor Cyan
    Write-Host "  Press [I] -> open the [Blueprints] tab (4 blueprints unlocked automatically):"
    Write-Host "  1. HF Blade (Orange)          : Craft directly from common materials"
    Write-Host "  2. HF Murasama (Platinum)     : Craft using [Tahir's Weapon] + materials"
    Write-Host "  3. HF Blade - Resonance       : Any melee weapon + 5 Batteries -> 1:1 damage imprint"
    Write-Host "  4. HF Murasama - Resonance    : Any melee weapon + 5 Batteries -> up to 1.60x quality bonus"
    Write-Host ""
    Write-Host "  [Key Controls & Configurator]" -ForegroundColor Cyan
    Write-Host "  - Press [X]                   : Spend 10 Batteries for 10s [Blade Mode] (speed + armor pierce)"
    Write-Host "  - Hold LMB (with HF Murasama) : Charge sheathed stance, release LMB for [Iai Quick-Draw Slash]!"
    Write-Host "  - Run Configure_Mod.bat       : Adjust crafting material counts, donor sword & F8 Speed Panel"
    Write-Host "  - To uninstall cleanly        : Close game and run Uninstall_Mod.bat."
} else {
    Write-Host "  【游戏内如何获取两把刀】" -ForegroundColor Cyan
    Write-Host "  进入游戏按 I 打开【蓝图】页面，初始已自动解锁 4 张蓝图:"
    Write-Host "  1. 高频刀 (橙色)         : 消耗电池/电子元件/电线/金属零件/剃须刀片直接锻造"
    Write-Host "  2. 高频村雨 (白金)       : 以【塔希尔的武器】为底材 + 材料锻造"
    Write-Host "  3. 高频刀·共振同调       : 消耗任意近战武器 + 5节电池，1:1 继承该武器面板伤害"
    Write-Host "  4. 高频村雨·共振同调     : 消耗任意近战武器 + 5节电池，继承伤害并获最高 1.60x 品质加成"
    Write-Host ""
    Write-Host "  【核心操作按键与配置工具】" -ForegroundColor Cyan
    Write-Host "  - 按 [X] 键              : 消耗 10 节电池开启 10 秒【刀刃模式】(加速+无视护甲真伤+增伤)"
    Write-Host "  - 手持村雨长按鼠标左键   : 收刀入鞘蓄力，松开左键消耗 10 节电池释放【居合拔刀斩】！"
    Write-Host "  - 双击 Configure_Mod.bat : 图形化修改制作材料数量、切换底材剑及开启游戏内 F8 攻速面板"
    Write-Host "  - 如需卸载还原原版       : 关闭游戏后双击本文件夹下的 Uninstall_Mod.bat 即可。"
}
exit 0
