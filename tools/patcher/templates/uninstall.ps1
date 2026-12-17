param(
    [string]$GameRoot = "",
    [ValidateSet("", "cn", "en")]
    [string]$UiLang = "",
    [switch]$NonInteractive,
    [switch]$ElevatedRetry,
    [string]$QuarantineRoot = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# 共享库：common_texts_all.bin 逐键读写 / .pak 文本注入与回滚
. (Join-Path $PSScriptRoot "lib_textsbin.ps1")

if ([string]::IsNullOrWhiteSpace($UiLang)) {
    $cult = [System.Globalization.CultureInfo]::CurrentUICulture.Name
    if ($cult -match '^zh') { $UiLang = "cn" } else { $UiLang = "en" }
}
$isEn = ($UiLang -eq "en")

function Msg([string]$cn, [string]$en) {
    if ($isEn) { return $en } else { return $cn }
}

# ------------------------------ 全局状态 ------------------------------
$script:blockedItems = New-Object System.Collections.Generic.List[string]
$script:IsAdmin = $false
try {
    $wi = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $wp = New-Object System.Security.Principal.WindowsPrincipal($wi)
    $script:IsAdmin = $wp.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)
} catch {
    $script:IsAdmin = $false
}

# ------------------------------ 原生 API（重启删除） ------------------------------
if (-not ('HfBladesNativeMoveFile' -as [type])) {
    try {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class HfBladesNativeMoveFile
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool MoveFileExW(string lpExistingFileName, string lpNewFileName, int dwFlags);
}
'@ -ErrorAction Stop
    } catch { }
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host (Msg "  DL1 x MGRR 高频刀模组 一键卸载与原版还原程序" "  DL1 x MGRR HF Blades One-Click Uninstaller & Vanilla Restore") -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

function Test-HfGameRunning {
    return [bool](Get-Process -Name "DyingLightGame" -ErrorAction SilentlyContinue)
}

function Assert-HfGameNotRunning {
    if (Test-HfGameRunning) {
        Write-Host (Msg "[错误] 检测到《消逝的光芒》(DyingLightGame.exe) 正在运行！" "[ERROR] DyingLightGame.exe is currently running!") -ForegroundColor Red
        Write-Host (Msg "请先完全退出游戏，再重新双击 Uninstall_Mod.bat 进行卸载。" "Please close the game completely and run Uninstall_Mod.bat again.") -ForegroundColor Yellow
        exit 1
    }
}

# 进程检查（1/2）：脚本开头
Assert-HfGameNotRunning

$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path

function Test-ValidDyingLightDir([string]$dir) {
    if ([string]::IsNullOrWhiteSpace($dir)) { return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $dir "DyingLightGame.exe") -PathType Leaf)) { return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $dir "DW") -PathType Container)) { return $false }
    return $true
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
                foreach ($line in (Get-Content -LiteralPath $vdf -ErrorAction SilentlyContinue)) {
                    if ($line -match '"path"\s+"([^"]+)"') {
                        $lib = $Matches[1] -replace '\\\\', '\'
                        $candidates.Add((Join-Path $lib "steamapps\common\Dying Light"))
                    }
                }
            } catch {}
        }
    }
    foreach ($d in (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue)) {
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

if ([string]::IsNullOrWhiteSpace($GameRoot)) {
    $detected = Find-DyingLightRoot
    if ($detected) {
        Write-Host (Msg "检测到《消逝的光芒》安装目录: $detected" "Detected Dying Light directory: $detected") -ForegroundColor Green
        if ($NonInteractive) {
            $GameRoot = $detected
        } else {
            $ans = Read-Host (Msg "直接按 [Enter] 确认卸载该目录中的高频刀模组，或输入其他路径" "Press [Enter] to uninstall from this folder, or paste another path")
            if ([string]::IsNullOrWhiteSpace($ans)) {
                $GameRoot = $detected
            } else {
                $GameRoot = $ans.Trim('"').Trim()
            }
        }
    } else {
        if ($NonInteractive) {
            Write-Host (Msg "[错误] 未指定 -GameRoot。" "[ERROR] -GameRoot not specified.") -ForegroundColor Red
            exit 1
        }
        $GameRoot = (Read-Host (Msg "请粘贴《消逝的光芒》安装目录完整路径" "Paste the full path to your Dying Light directory")).Trim('"').Trim()
    }
}

if (-not (Test-ValidDyingLightDir $GameRoot)) {
    Write-Host (Msg "[错误] 无效的游戏目录（需同时存在 DyingLightGame.exe 与 DW 目录）: $GameRoot" "[ERROR] Invalid game directory (requires both DyingLightGame.exe and DW folder): $GameRoot") -ForegroundColor Red
    exit 1
}
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path

# ------------------------------ 通用辅助函数 ------------------------------
function Clear-HfFileAttributes {
    param(
        [string]$Path,
        [switch]$Recurse
    )
    try {
        if ([string]::IsNullOrWhiteSpace($Path)) { return }
        if (-not (Test-Path -LiteralPath $Path)) { return }
        $stripMask = [int]([System.IO.FileAttributes]::ReadOnly -bor [System.IO.FileAttributes]::Hidden -bor [System.IO.FileAttributes]::System)
        $dirMask = [int][System.IO.FileAttributes]::Directory
        $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        if ($item.PSIsContainer) {
            if ($Recurse) {
                foreach ($child in @(Get-ChildItem -LiteralPath $Path -Recurse -Force -ErrorAction SilentlyContinue)) {
                    try {
                        $attrs = [int]$child.Attributes
                        $newVal = $attrs -band (-bnot $stripMask)
                        if ($newVal -eq 0) { $newVal = [int][System.IO.FileAttributes]::Normal }
                        if ($newVal -ne $attrs) { [System.IO.File]::SetAttributes($child.FullName, [System.IO.FileAttributes]$newVal) }
                    } catch {}
                }
            }
            $dAttrs = [int]$item.Attributes
            $dNew = $dAttrs -band (-bnot $stripMask)
            if ($dNew -eq 0) { $dNew = $dirMask }
            if ($dNew -ne $dAttrs) { [System.IO.File]::SetAttributes($Path, [System.IO.FileAttributes]$dNew) }
        } else {
            $fAttrs = [int]$item.Attributes
            $fNew = $fAttrs -band (-bnot $stripMask)
            if ($fNew -eq 0) { $fNew = [int][System.IO.FileAttributes]::Normal }
            if ($fNew -ne $fAttrs) { [System.IO.File]::SetAttributes($Path, [System.IO.FileAttributes]$fNew) }
        }
    } catch {}
}

function Test-HfDirectoryWritable {
    param([string]$Dir)
    if ([string]::IsNullOrWhiteSpace($Dir)) { return $false }
    if (-not (Test-Path -LiteralPath $Dir -PathType Container)) { return $false }
    $probe = Join-Path $Dir (".hf_write_probe_" + [System.Guid]::NewGuid().ToString("N") + ".tmp")
    try {
        [System.IO.File]::WriteAllText($probe, "probe", [System.Text.Encoding]::ASCII)
        [System.IO.File]::Delete($probe)
        return $true
    } catch {
        try { if (Test-Path -LiteralPath $probe) { [System.IO.File]::Delete($probe) } } catch {}
        return $false
    }
}

function Register-HfDeleteOnReboot {
    param([string]$Path)
    try {
        if (-not $script:IsAdmin) { return $false }
        if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
        if ($Path -notmatch '\.__hf_removed_') { return $false }
        if (-not (Test-Path -LiteralPath $Path)) { return $false }
        if (-not ('HfBladesNativeMoveFile' -as [type])) { return $false }
        $ok = [HfBladesNativeMoveFile]::MoveFileExW($Path, $null, 0x4)
        return [bool]$ok
    } catch {
        return $false
    }
}

function Get-HfSha256Hex {
    param([string]$FilePath)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($FilePath)
    try {
        $bytes = $sha.ComputeHash($fs)
        return [System.BitConverter]::ToString($bytes).Replace("-", "")
    } finally {
        $fs.Dispose()
        $sha.Dispose()
    }
}

# 还原备份：清属性 + 4 次退避重试 Move-Item -Force；失败保留备份、记入 blockedItems、不中断
function Invoke-HfSafeRestore {
    param(
        [string]$Backup,
        [string]$Target
    )
    if (-not (Test-Path -LiteralPath $Backup)) { return $false }
    Clear-HfFileAttributes -Path $Backup
    if (Test-Path -LiteralPath $Target) { Clear-HfFileAttributes -Path $Target }
    $delays = @(0, 200, 500, 1000)
    for ($i = 0; $i -lt $delays.Count; $i++) {
        if ($delays[$i] -gt 0) { Start-Sleep -Milliseconds $delays[$i] }
        try {
            Move-Item -LiteralPath $Backup -Destination $Target -Force -ErrorAction Stop
            return $true
        } catch { }
    }
    $script:blockedItems.Add($Target + "  (备份保留: " + $Backup + ")") | Out-Null
    return $false
}

# 归档：清属性 + 防冲突目标名 + 4 次退避重试 Move-Item -Force；
# 失败时尝试 Copy-Item 备份 -> 可选原地改名 .__hf_removed_ -> 管理员登记重启删除；
# 仍失败返回 Blocked 记入 blockedItems，绝不抛未捕获异常
function Invoke-HfSafeArchive {
    param(
        [string]$Source,
        [string]$Dest,
        [bool]$AllowInPlaceRename = $false,
        [string]$Stamp = ""
    )
    if (-not (Test-Path -LiteralPath $Source)) { return "Missing" }
    Clear-HfFileAttributes -Path $Source -Recurse
    $finalDest = $Dest
    $n = 0
    while (Test-Path -LiteralPath $finalDest) {
        $n++
        if ($n -gt 99) { break }
        $finalDest = $Dest + "-" + $n.ToString("00")
    }
    $delays = @(0, 200, 500, 1000)
    for ($i = 0; $i -lt $delays.Count; $i++) {
        if ($delays[$i] -gt 0) { Start-Sleep -Milliseconds $delays[$i] }
        try {
            $parent = Split-Path -Parent $finalDest
            if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path -LiteralPath $parent)) {
                New-Item -ItemType Directory -Force -Path $parent -ErrorAction Stop | Out-Null
            }
            Move-Item -LiteralPath $Source -Destination $finalDest -Force -ErrorAction Stop
            return "Moved"
        } catch { }
    }
    # 移动失败：先尝试复制备份到归档目录（尽量保留数据）
    try {
        $parent = Split-Path -Parent $finalDest
        if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path -LiteralPath $parent)) {
            New-Item -ItemType Directory -Force -Path $parent -ErrorAction Stop | Out-Null
        }
        if (Test-Path -LiteralPath $Source -PathType Container) {
            Copy-Item -LiteralPath $Source -Destination $finalDest -Recurse -Force -ErrorAction Stop
        } else {
            Copy-Item -LiteralPath $Source -Destination $finalDest -Force -ErrorAction Stop
        }
    } catch { }
    # 可选：同目录原地改名为 .__hf_removed_<stamp>，腾空原路径（解除 DLL 劫持）
    if ($AllowInPlaceRename -and -not [string]::IsNullOrWhiteSpace($Stamp)) {
        $inPlace = $Source + ".__hf_removed_" + $Stamp
        $n2 = 0
        while (Test-Path -LiteralPath $inPlace) {
            $n2++
            if ($n2 -gt 99) { break }
            $inPlace = $Source + ".__hf_removed_" + $Stamp + "-" + $n2.ToString("00")
        }
        $renamed = $false
        for ($j = 0; $j -lt $delays.Count; $j++) {
            if ($delays[$j] -gt 0) { Start-Sleep -Milliseconds $delays[$j] }
            try {
                Move-Item -LiteralPath $Source -Destination $inPlace -Force -ErrorAction Stop
                $renamed = $true
                break
            } catch { }
        }
        if ($renamed) {
            Register-HfDeleteOnReboot -Path $inPlace | Out-Null
            return "Renamed"
        }
    }
    $script:blockedItems.Add($Source) | Out-Null
    return "Blocked"
}

function Get-HfQuarantineDir {
    param(
        [string]$InstallerDir,
        [string]$PreferredRoot,
        [string]$Stamp
    )
    $base = $PreferredRoot
    if ([string]::IsNullOrWhiteSpace($base)) { $base = Join-Path $InstallerDir "uninstalled_archive" }
    $candidate = Join-Path $base $Stamp
    $idx = 0
    while (Test-Path -LiteralPath $candidate) {
        $idx++
        if ($idx -gt 99) { break }
        $candidate = Join-Path $base ($Stamp + "-" + $idx.ToString("00"))
    }
    $ok = $false
    try {
        if (-not (Test-Path -LiteralPath $base)) { New-Item -ItemType Directory -Force -Path $base -ErrorAction Stop | Out-Null }
        New-Item -ItemType Directory -Force -Path $candidate -ErrorAction Stop | Out-Null
        if (Test-HfDirectoryWritable $candidate) { $ok = $true }
    } catch {
        $ok = $false
    }
    if ($ok) {
        return @{ Path = $candidate; Fallback = $false }
    }
    $fbBase = Join-Path $env:TEMP "DL1-MGRR-HF-Blades-Uninstall"
    $fbCand = Join-Path $fbBase $Stamp
    $idx2 = 0
    while (Test-Path -LiteralPath $fbCand) {
        $idx2++
        if ($idx2 -gt 99) { break }
        $fbCand = Join-Path $fbBase ($Stamp + "-" + $idx2.ToString("00"))
    }
    try {
        if (-not (Test-Path -LiteralPath $fbBase)) { New-Item -ItemType Directory -Force -Path $fbBase -ErrorAction Stop | Out-Null }
        New-Item -ItemType Directory -Force -Path $fbCand -ErrorAction Stop | Out-Null
    } catch {
        $fbCand = $env:TEMP
    }
    return @{ Path = $fbCand; Fallback = $true }
}

# ------------------------------ 写盘前检查（2/2）与提权 ------------------------------
Assert-HfGameNotRunning

if (-not (Test-HfDirectoryWritable $GameRoot)) {
    if ((-not $script:IsAdmin) -and (-not $NonInteractive) -and (-not $ElevatedRetry)) {
        Write-Host (Msg "游戏目录不可写，正在请求管理员权限续跑卸载..." "Game folder is not writable; requesting administrator elevation to continue...") -ForegroundColor Yellow
        $argParts = New-Object System.Collections.Generic.List[string]
        $argParts.Add("-NoProfile") | Out-Null
        $argParts.Add("-ExecutionPolicy") | Out-Null
        $argParts.Add("Bypass") | Out-Null
        $argParts.Add("-File") | Out-Null
        $argParts.Add('"' + $PSCommandPath + '"') | Out-Null
        $argParts.Add("-GameRoot") | Out-Null
        $argParts.Add('"' + $GameRoot + '"') | Out-Null
        if ($UiLang -ne "") {
            $argParts.Add("-UiLang") | Out-Null
            $argParts.Add($UiLang) | Out-Null
        }
        if (-not [string]::IsNullOrWhiteSpace($QuarantineRoot)) {
            $argParts.Add("-QuarantineRoot") | Out-Null
            $argParts.Add('"' + $QuarantineRoot + '"') | Out-Null
        }
        $argParts.Add("-ElevatedRetry") | Out-Null
        $argString = ($argParts.ToArray() -join " ")
        $proc = $null
        try {
            $proc = Start-Process -FilePath "powershell.exe" -Verb RunAs -Wait -PassThru -ArgumentList $argString -ErrorAction Stop
        } catch {
            Write-Host (Msg "[错误] 管理员提权被取消或失败: $($_.Exception.Message)" "[ERROR] Elevation was cancelled or failed: $($_.Exception.Message)") -ForegroundColor Red
            Write-Host (Msg "请右键 Uninstall_Mod.bat 选择“以管理员身份运行”。" "Please right-click Uninstall_Mod.bat and choose 'Run as administrator'.") -ForegroundColor Yellow
            exit 2
        }
        if ($null -eq $proc) {
            Write-Host (Msg "[错误] 无法启动提权后的卸载进程。" "[ERROR] Could not start the elevated uninstaller process.") -ForegroundColor Red
            exit 2
        }
        exit $proc.ExitCode
    }
    Write-Host (Msg "[错误] 游戏目录不可写且无法自动提权（非交互模式或已尝试提权）: $GameRoot" "[ERROR] Game folder is not writable and elevation is unavailable (non-interactive or already retried): $GameRoot") -ForegroundColor Red
    Write-Host (Msg "请以管理员身份运行本卸载程序。" "Please run this uninstaller as Administrator.") -ForegroundColor Yellow
    exit 2
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$qInfo = Get-HfQuarantineDir -InstallerDir $installerDir -PreferredRoot $QuarantineRoot -Stamp $stamp
$quarantineDir = $qInfo.Path
if ($qInfo.Fallback) {
    Write-Host (Msg "[警告] 归档目录不可写，已回退到系统临时目录: $quarantineDir" "[WARNING] Archive folder is not writable; fell back to TEMP: $quarantineDir") -ForegroundColor Yellow
}

$tracesFound = 0

# ------------------------------ [1/4] 还原 8 个原版容器 ------------------------------
Write-Host (Msg "[1/4] 正在从 *.backup-vanilla 还原原版游戏资源包..." "[1/4] Restoring vanilla game archives from *.backup-vanilla...") -ForegroundColor Cyan
$rels = @(
    "DW\Data\common_meshes_PC.rpack",
    "DW\Data\weapons_PC.rpack",
    "DW\Data\optimized_dx11.mp",
    "DW\Data\menu_shop_items_PC.rpack",
    "DW\Data\common_anims_PC.rpack",
    "DW\Data\slums_PC.rpack",
    "DW\Data\old_town_PC.rpack",
    "DW_DLC17\Data\wasteland_PC.rpack"
)
foreach ($rel in $rels) {
    $tFile = Join-Path $GameRoot $rel
    $bkFile = $tFile + ".backup-vanilla"
    if (Test-Path -LiteralPath $bkFile) {
        $tracesFound++
        Write-Host ("  {0} ..." -f $rel) -NoNewline
        $bkLen = 0
        try { $bkLen = (Get-Item -LiteralPath $bkFile -Force).Length } catch {}
        if (Invoke-HfSafeRestore -Backup $bkFile -Target $tFile) {
            Write-Host (Msg (" [OK] 已无损还原原版 ($bkLen B)") (" [OK] Restored vanilla ($bkLen B)")) -ForegroundColor Green
        } else {
            Write-Host (Msg " [阻塞] 目标被占用，备份已保留" " [BLOCKED] Target locked; backup kept") -ForegroundColor Yellow
        }
    }
}

# ------------------------------ [2/4] 精准移除词条（方案 A+） ------------------------------
Write-Host (Msg "[2/4] 正在从语言包与散装文本表中精准移除高频刀词条..." "[2/4] Precisely removing HF Blades text entries from language packs & loose text tables...") -ForegroundColor Cyan

$modSubDir = Join-Path $GameRoot "mods\MGRR_HF_Blades"
$manifestPath = Join-Path $modSubDir "hf_blades_manifest.json"

$manifestKeys  = @()
$manifestPaks  = @()
$manifestLoose = @()

if (Test-Path -LiteralPath $manifestPath) {
    try {
        $rawManifest = [System.IO.File]::ReadAllText($manifestPath, [System.Text.Encoding]::UTF8)
        $mObj = ConvertFrom-Json -InputObject $rawManifest
        $propNames = @($mObj.PSObject.Properties | ForEach-Object { $_.Name })
        if ($propNames -contains "text_keys")         { $manifestKeys  = @($mObj.text_keys) }
        if ($propNames -contains "text_patched_paks")  { $manifestPaks  = @($mObj.text_patched_paks) }
        if ($propNames -contains "text_patched_loose") { $manifestLoose = @($mObj.text_patched_loose) }
    } catch {
        Write-Host (Msg "  [警告] 读取 manifest 失败，将使用内置 14 词条清单: $($_.Exception.Message)" "  [WARN] Failed to read manifest; using the built-in 14-entry list: $($_.Exception.Message)") -ForegroundColor Yellow
    }
} else {
    Write-Host (Msg "  [提示] 未找到 hf_blades_manifest.json，将使用内置 14 词条清单" "  [INFO] hf_blades_manifest.json not found; using the built-in 14-entry list") -ForegroundColor Yellow
}

# 回退清单：与 patches/texts/newtexts_cn.json 完全一致的 14 个 key
$keysToRemove = @($manifestKeys)
if ($keysToRemove.Count -eq 0) {
    $keysToRemove = @(
        "MGR_HF_Blade_N",
        "MGR_HF_Blade_D",
        "Craftplan_MGR_HF_Blade_N",
        "Craftplan_MGR_HF_Blade_D",
        "MGR_HF_Murasama_N",
        "MGR_HF_Murasama_D",
        "Craftplan_MGR_HF_Murasama_N",
        "Craftplan_MGR_HF_Murasama_D",
        "Craftplan_MGR_HF_Blade_Resonance_N",
        "Craftplan_MGR_HF_Blade_Resonance_D",
        "Craftplan_MGR_HF_Murasama_Resonance_N",
        "Craftplan_MGR_HF_Murasama_Resonance_D",
        "Base_Wpn_Melee_LongSwordB",
        "Base_Wpn_Melee_ShortSwordC"
    )
    Write-Host (Msg "  [提示] manifest 缺失或无 text_keys，回退使用内置 14 个词条键" "  [INFO] manifest missing text_keys; falling back to the built-in 14 entry keys") -ForegroundColor Yellow
}

# 候选语言包与散装文本表先剥离只读/隐藏/系统属性，避免写回失败
$attrTargets = New-Object System.Collections.Generic.List[string]
$dwDir = Join-Path $GameRoot "DW"
if (Test-Path -LiteralPath $dwDir) {
    foreach ($pak in @(Get-ChildItem -LiteralPath $dwDir -Filter "Data*.pak" -File -Force -ErrorAction SilentlyContinue)) {
        if ($pak.Name -match '^Data[A-Za-z]{2}\.pak$') { $attrTargets.Add($pak.FullName) | Out-Null }
    }
    foreach ($d in @(Get-ChildItem -LiteralPath $dwDir -Directory -Force -ErrorAction SilentlyContinue)) {
        if ($d.Name -match '^Data[A-Za-z]{2}$') {
            $lp = Join-Path (Join-Path $d.FullName "Data\Maps") "common_texts_all.bin"
            if (Test-Path -LiteralPath $lp) { $attrTargets.Add($lp) | Out-Null }
        }
    }
}
foreach ($mp in (@($manifestPaks) + @($manifestLoose))) {
    if ([string]::IsNullOrWhiteSpace($mp)) { continue }
    $full = $mp
    if (-not [System.IO.Path]::IsPathRooted($full)) { $full = Join-Path $GameRoot $mp }
    if (Test-Path -LiteralPath $full) { $attrTargets.Add($full) | Out-Null }
}
foreach ($at in @($attrTargets | Select-Object -Unique)) {
    Clear-HfFileAttributes -Path $at
}

$textCleanupFailed = $false
try {
    $unpatchResult = Invoke-HfBladesTextUnpatch -GameRoot $GameRoot -Keys $keysToRemove -ManifestPaks $manifestPaks -ManifestLoose $manifestLoose
    $upPaks  = @($unpatchResult.UnpatchedPaks)
    $upLoose = @($unpatchResult.UnpatchedLoose)
    $upErrs  = @($unpatchResult.Errors)

    if ($upPaks.Count -gt 0 -or $upLoose.Count -gt 0) { $tracesFound++ }
    Write-Host (Msg ("  [OK] 已逐键移除 {0} 条词条：语言包 {1} 个，散装文本表 {2} 个" -f $keysToRemove.Count, $upPaks.Count, $upLoose.Count) ("  [OK] Removed the {0} entries key-by-key: {1} language pack(s), {2} loose text table(s)" -f $keysToRemove.Count, $upPaks.Count, $upLoose.Count)) -ForegroundColor Green
    foreach ($up in $upPaks)   { Write-Host ("       -> (pak)   " + $up) -ForegroundColor Gray }
    foreach ($up in $upLoose) { Write-Host ("       -> (loose) " + $up) -ForegroundColor Gray }
    if ($upPaks.Count -eq 0 -and $upLoose.Count -eq 0) {
        Write-Host (Msg "       (未发现需要清理的词条，可能未曾注入或已被还原)" "       (No entries found to clean - maybe never injected or already restored)") -ForegroundColor Gray
    }
    if ($upErrs.Count -gt 0) {
        $textCleanupFailed = $true
        Write-Host (Msg "  [错误] 文本词条清理出现错误：" "  [ERROR] Text entry cleanup reported errors:") -ForegroundColor Red
        foreach ($ue in $upErrs) { Write-Host ("       " + $ue) -ForegroundColor Red }
    }
} catch {
    $textCleanupFailed = $true
    Write-Host (Msg "[错误] 文本词条清理失败: $($_.Exception.Message)" "[ERROR] Text entry cleanup failed: $($_.Exception.Message)") -ForegroundColor Red
}

# ------------------------------ [3/4] 还原脚本加载配置 ------------------------------
Write-Host (Msg "[3/4] 正在还原脚本加载配置..." "[3/4] Restoring script loader configuration...") -ForegroundColor Cyan
$data3Bk  = Join-Path $GameRoot "DW\Data3.pak.backup-vanilla"
$data3Dst = Join-Path $GameRoot "DW\Data3.pak"
if (Test-Path -LiteralPath $data3Bk) {
    $tracesFound++
    $vacated = $true
    if (Test-Path -LiteralPath $data3Dst) {
        $d3Arch = Invoke-HfSafeArchive -Source $data3Dst -Dest (Join-Path $quarantineDir "Data3.pak.mod") -AllowInPlaceRename $false -Stamp $stamp
        if ($d3Arch -eq "Moved" -or $d3Arch -eq "Renamed") {
            $vacated = $true
        } else {
            $vacated = $false
            Write-Host (Msg "  [阻塞] DW\Data3.pak 被占用，无法归档，原版备份保留" "  [BLOCKED] DW\Data3.pak is locked and could not be archived; vanilla backup kept") -ForegroundColor Yellow
        }
    }
    if ($vacated) {
        if (Invoke-HfSafeRestore -Backup $data3Bk -Target $data3Dst) {
            Write-Host (Msg "  [OK] 已还原原版 DW\Data3.pak" "  [OK] Restored vanilla DW\Data3.pak") -ForegroundColor Green
        } else {
            Write-Host (Msg "  [阻塞] 还原 DW\Data3.pak 失败，备份保留" "  [BLOCKED] Failed to restore DW\Data3.pak; backup kept") -ForegroundColor Yellow
        }
    }
}

$dlmmIni = Join-Path $GameRoot "mods\mods.ini"
if (Test-Path -LiteralPath $dlmmIni) {
    try {
        $rawLines = [System.IO.File]::ReadAllLines($dlmmIni, [System.Text.Encoding]::UTF8)
        $outLines = New-Object System.Collections.Generic.List[string]
        $removedHits = 0
        foreach ($l in $rawLines) {
            if ($l -notmatch 'MGRR_HF_Blades\.pak' -and $l -notmatch 'MGRR_HF_Blades_text_') {
                $outLines.Add($l)
            } else {
                $removedHits++
            }
        }
        if ($removedHits -gt 0) {
            $tracesFound++
            Clear-HfFileAttributes -Path $dlmmIni
            $tmpIni = $dlmmIni + ".tmp-hfblades"
            $encNoBom = New-Object System.Text.UTF8Encoding($false)
            [System.IO.File]::WriteAllLines($tmpIni, $outLines, $encNoBom)
            $replaced = $false
            try {
                [System.IO.File]::Replace($tmpIni, $dlmmIni, $null)
                $replaced = $true
            } catch { }
            if (-not $replaced) {
                try {
                    Move-Item -LiteralPath $tmpIni -Destination $dlmmIni -Force -ErrorAction Stop
                    $replaced = $true
                } catch { }
            }
            if ($replaced) {
                Write-Host (Msg ("  [OK] 已从 mods\mods.ini 移除 {0} 条高频刀挂载条目（保留其他模组条目）" -f $removedHits) ("  [OK] Removed {0} HF Blades mount entr(ies) from mods\mods.ini (other mods kept)" -f $removedHits)) -ForegroundColor Green
            } else {
                $script:blockedItems.Add($dlmmIni) | Out-Null
                Write-Host (Msg "  [阻塞] mods\mods.ini 无法写回，已保留原文件" "  [BLOCKED] Could not update mods\mods.ini; original kept") -ForegroundColor Yellow
            }
        } else {
            Write-Host (Msg "  [提示] mods\mods.ini 未包含高频刀挂载条目，保持不变" "  [INFO] mods\mods.ini contains no HF Blades mount entries; left unchanged") -ForegroundColor Gray
        }
    } catch {
        $script:blockedItems.Add($dlmmIni) | Out-Null
        Write-Host (Msg "  [阻塞] 处理 mods\mods.ini 失败: $($_.Exception.Message)" "  [BLOCKED] Failed to process mods\mods.ini: $($_.Exception.Message)") -ForegroundColor Yellow
    }
}

# ------------------------------ [4/4] 清理原生插件与模组文件 ------------------------------
Write-Host (Msg "[4/4] 正在清理原生插件、音频文件与模组目录..." "[4/4] Removing native plugin, audio bank & mod folder...") -ForegroundColor Cyan

# 4.1 顺手归档已解锁的历史 *.__hf_removed_* 残留
$histFiles = New-Object System.Collections.Generic.List[string]
foreach ($scanDir in @($GameRoot, (Join-Path $GameRoot "DW\Data"))) {
    if (Test-Path -LiteralPath $scanDir -PathType Container) {
        foreach ($hf in @(Get-ChildItem -LiteralPath $scanDir -Filter "*.__hf_removed_*" -File -Force -ErrorAction SilentlyContinue)) {
            if (-not $histFiles.Contains($hf.FullName)) { $histFiles.Add($hf.FullName) | Out-Null }
        }
    }
}
foreach ($hfPath in @($histFiles)) {
    $tracesFound++
    $hfDest = Join-Path $quarantineDir (Split-Path -Leaf $hfPath)
    $hfRes = Invoke-HfSafeArchive -Source $hfPath -Dest $hfDest -AllowInPlaceRename $false -Stamp $stamp
    if ($hfRes -eq "Moved" -or $hfRes -eq "Renamed") {
        Write-Host (Msg ("  [OK] 已归档历史残留: " + (Split-Path -Leaf $hfPath)) ("  [OK] Archived historical leftover: " + (Split-Path -Leaf $hfPath))) -ForegroundColor Green
    } else {
        $script:blockedItems.Remove($hfPath) | Out-Null
        Write-Host (Msg ("  [警告] 历史残留暂时无法移动，已跳过: " + (Split-Path -Leaf $hfPath)) ("  [WARN] Could not move historical leftover; skipped: " + (Split-Path -Leaf $hfPath))) -ForegroundColor Yellow
    }
}

# 4.2 avifil32.dll：第三方保护 + 归档 + 还原 .backup-before-hf
$dllDst = Join-Path $GameRoot "avifil32.dll"
$dllBk  = Join-Path $GameRoot "avifil32.dll.backup-before-hf"
$dllPkgCandidates = @(
    (Join-Path $installerDir "files\avifil32.dll"),
    (Join-Path (Split-Path -Parent $installerDir) "files\avifil32.dll")
)
$dllPkg = ""
foreach ($cand in $dllPkgCandidates) {
    if (Test-Path -LiteralPath $cand -PathType Leaf) { $dllPkg = $cand; break }
}
$skipDll = $false
if (Test-Path -LiteralPath $dllDst) {
    $tracesFound++
    if ($dllPkg -ne "") {
        $pkgHash = ""
        $dstHash = ""
        try { $pkgHash = Get-HfSha256Hex -FilePath $dllPkg } catch {}
        try { $dstHash = Get-HfSha256Hex -FilePath $dllDst } catch {}
        if ($pkgHash -ne "" -and $dstHash -ne "" -and $pkgHash -ne $dstHash -and (-not (Test-Path -LiteralPath $dllBk)) -and (-not (Test-Path -LiteralPath $modSubDir))) {
            $skipDll = $true
            Write-Host (Msg "  [SKIP] 检测到第三方 avifil32.dll（哈希与发布包不同，且无 .backup-before-hf 与模组目录），已保护不处理" "  [SKIP] Third-party avifil32.dll detected (hash differs from package, no .backup-before-hf, no mod folder); protected and left untouched") -ForegroundColor Yellow
        }
    } else {
        Write-Host (Msg "  [提示] 未找到发布包 avifil32.dll，无法比对哈希，按本模组文件处理" "  [INFO] Release package avifil32.dll not found; hash check skipped, treating as mod file") -ForegroundColor Gray
    }
    if (-not $skipDll) {
        $dllArch = Invoke-HfSafeArchive -Source $dllDst -Dest (Join-Path $quarantineDir "avifil32.dll") -AllowInPlaceRename $true -Stamp $stamp
        if ($dllArch -eq "Moved" -or $dllArch -eq "Renamed") {
            Write-Host (Msg "  [OK] 已归档 avifil32.dll（原路径已腾空）" "  [OK] Archived avifil32.dll (original path vacated)") -ForegroundColor Green
        } elseif ($dllArch -eq "Blocked") {
            Write-Host (Msg "  [阻塞] avifil32.dll 被占用，无法移动或改名，已记入阻塞清单" "  [BLOCKED] avifil32.dll is locked; could not move or rename, recorded as blocked") -ForegroundColor Yellow
        }
    }
}
if ((-not $skipDll) -and (-not (Test-Path -LiteralPath $dllDst)) -and (Test-Path -LiteralPath $dllBk)) {
    $tracesFound++
    if (Invoke-HfSafeRestore -Backup $dllBk -Target $dllDst) {
        Write-Host (Msg "  [OK] 已还原 avifil32.dll（来自 avifil32.dll.backup-before-hf）" "  [OK] Restored avifil32.dll from avifil32.dll.backup-before-hf") -ForegroundColor Green
    } else {
        Write-Host (Msg "  [阻塞] 还原 avifil32.dll.backup-before-hf 失败，备份保留" "  [BLOCKED] Failed to restore avifil32.dll.backup-before-hf; backup kept") -ForegroundColor Yellow
    }
}

# 4.3 音频银行
$csbDst = Join-Path $GameRoot "DW\Data\mgrr_hf_blades.csb"
if (Test-Path -LiteralPath $csbDst) {
    $tracesFound++
    $csbRes = Invoke-HfSafeArchive -Source $csbDst -Dest (Join-Path $quarantineDir "mgrr_hf_blades.csb") -AllowInPlaceRename $false -Stamp $stamp
    if ($csbRes -eq "Moved" -or $csbRes -eq "Renamed") {
        Write-Host (Msg "  [OK] 已归档 DW\Data\mgrr_hf_blades.csb" "  [OK] Archived DW\Data\mgrr_hf_blades.csb") -ForegroundColor Green
    } else {
        Write-Host (Msg "  [阻塞] DW\Data\mgrr_hf_blades.csb 被占用，无法归档" "  [BLOCKED] DW\Data\mgrr_hf_blades.csb is locked and could not be archived") -ForegroundColor Yellow
    }
}

# 4.4 模组目录（保存 mgrr_blades.ini.saved，整目录失败退化为逐文件归档）
if (Test-Path -LiteralPath $modSubDir) {
    $tracesFound++
    $userIni = Join-Path $modSubDir "mgrr_blades.ini"
    if (Test-Path -LiteralPath $userIni) {
        try {
            Clear-HfFileAttributes -Path $userIni
            Copy-Item -LiteralPath $userIni -Destination (Join-Path $quarantineDir "mgrr_blades.ini.saved") -Force -ErrorAction Stop
        } catch {
            Write-Host (Msg "  [警告] 保存 mgrr_blades.ini 失败: $($_.Exception.Message)" "  [WARN] Failed to save mgrr_blades.ini: $($_.Exception.Message)") -ForegroundColor Yellow
        }
    }
    $modRes = Invoke-HfSafeArchive -Source $modSubDir -Dest (Join-Path $quarantineDir "MGRR_HF_Blades") -AllowInPlaceRename $false -Stamp $stamp
    if ($modRes -eq "Moved" -or $modRes -eq "Renamed") {
        Write-Host (Msg "  [OK] 已归档 mods\MGRR_HF_Blades 目录" "  [OK] Archived mods\MGRR_HF_Blades folder") -ForegroundColor Green
    } elseif ($modRes -eq "Blocked") {
        $script:blockedItems.Remove($modSubDir) | Out-Null
        Write-Host (Msg "  [警告] 模组目录整体归档失败，降级为逐文件归档..." "  [WARN] Whole-folder archive failed; falling back to per-file archiving...") -ForegroundColor Yellow
        $modFiles = @(Get-ChildItem -LiteralPath $modSubDir -Recurse -File -Force -ErrorAction SilentlyContinue)
        $anyFileBlocked = $false
        foreach ($mf in $modFiles) {
            $relPath = $mf.FullName.Substring($modSubDir.Length).TrimStart('\')
            $fileDest = Join-Path (Join-Path $quarantineDir "MGRR_HF_Blades") $relPath
            $fRes = Invoke-HfSafeArchive -Source $mf.FullName -Dest $fileDest -AllowInPlaceRename $false -Stamp $stamp
            if ($fRes -eq "Blocked") { $anyFileBlocked = $true }
        }
        if ($anyFileBlocked) {
            $script:blockedItems.Add($modSubDir) | Out-Null
            Write-Host (Msg "  [阻塞] mods\MGRR_HF_Blades 中仍有文件被占用" "  [BLOCKED] Some files inside mods\MGRR_HF_Blades are still locked") -ForegroundColor Yellow
        } else {
            $emptyRes = Invoke-HfSafeArchive -Source $modSubDir -Dest (Join-Path $quarantineDir "MGRR_HF_Blades.dir") -AllowInPlaceRename $false -Stamp $stamp
            if ($emptyRes -eq "Moved" -or $emptyRes -eq "Renamed") {
                Write-Host (Msg "  [OK] 模组目录已逐文件归档并移走空目录" "  [OK] Mod folder archived file-by-file and emptied") -ForegroundColor Green
            } else {
                $script:blockedItems.Remove($modSubDir) | Out-Null
                Write-Host (Msg "  [警告] 模组文件已全部归档，但空目录未能移走，可稍后手动删除" "  [WARN] All mod files archived, but the empty folder could not be moved; remove it manually later") -ForegroundColor Yellow
            }
        }
    }
}

# ------------------------------ 诚实分级汇总 ------------------------------
Write-Host ""
if ($script:blockedItems.Count -gt 0) {
    Write-Host "============================================================" -ForegroundColor Yellow
    Write-Host (Msg "  卸载未完全完成：以下路径被占用或无法移动/还原" "  Uninstall incomplete: the following paths are locked or could not be moved/restored") -ForegroundColor Yellow
    foreach ($bi in $script:blockedItems) { Write-Host ("    - " + $bi) -ForegroundColor Yellow }
    Write-Host (Msg "  三步手动收尾指引：" "  Three manual finishing steps:") -ForegroundColor Cyan
    Write-Host (Msg "    1) 完全退出游戏、Steam 云同步及占用这些文件的程序（杀毒/资源管理器预览），再重新运行 Uninstall_Mod.bat。" "    1) Fully exit the game, Steam cloud sync and any program locking these files, then run Uninstall_Mod.bat again.") -ForegroundColor Gray
    Write-Host (Msg "    2) 若仍被锁，请重启 Windows 后再次运行卸载器（已登记重启删除的 .__hf_removed_ 文件会被系统自动清理）。" "    2) If still locked, restart Windows and run the uninstaller again (.__hf_removed_ files registered for delete-on-reboot are cleaned by Windows).") -ForegroundColor Gray
    Write-Host (Msg "    3) 或手动把上列残留的 .backup-vanilla / .backup-before-hf 改回原名，并删除对应的 .__hf_removed_ 与模组残留文件。" "    3) Or manually rename the listed .backup-vanilla / .backup-before-hf files back and remove the matching .__hf_removed_ / mod leftovers.") -ForegroundColor Gray
    if ($textCleanupFailed) {
        Write-Host (Msg "  [警告] 文本词条清理也出现错误，请检查上方输出。" "  [WARNING] Text entry cleanup also reported errors; check the output above.") -ForegroundColor Yellow
        Write-Host "============================================================" -ForegroundColor Yellow
        exit 7
    }
    Write-Host "============================================================" -ForegroundColor Yellow
    exit 8
}
if ($textCleanupFailed) {
    Write-Host "============================================================" -ForegroundColor Yellow
    Write-Host (Msg "  [警告] 文件还原与清理已完成，但部分语言包文本词条未能自动清理，请参照上方错误手动检查。" "  [WARNING] Files restored/cleaned, but some language pack text entries could not be cleaned - check the errors above.") -ForegroundColor Yellow
    Write-Host "============================================================" -ForegroundColor Yellow
    exit 7
}
if ($tracesFound -eq 0) {
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host (Msg "  未发现高频刀模组的待还原/清理痕迹，游戏目录保持原样。" "  No HF Blades restore/cleanup traces found; game folder left unchanged.") -ForegroundColor Cyan
    Write-Host (Msg "  (归档目录: $quarantineDir)" "  (Archive folder: $quarantineDir)") -ForegroundColor Gray
    Write-Host "============================================================" -ForegroundColor Cyan
    exit 0
}
Write-Host "============================================================" -ForegroundColor Green
Write-Host (Msg "  卸载完成！所有原版文件已完整还原。" "  Uninstall Complete! All vanilla files have been restored.") -ForegroundColor Green
Write-Host (Msg "  (原模组配置与卸载归档已保存在: $quarantineDir)" "  (Saved mod config & archive stored at: $quarantineDir)") -ForegroundColor Gray
Write-Host "============================================================" -ForegroundColor Green
exit 0
