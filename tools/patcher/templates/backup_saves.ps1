param(
    [string]$OutputRoot = "",
    [ValidateSet("", "cn", "en")]
    [string]$UiLang = "",
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ([string]::IsNullOrWhiteSpace($UiLang)) {
    $cult = [System.Globalization.CultureInfo]::CurrentUICulture.Name
    if ($cult -match '^zh') { $UiLang = "cn" } else { $UiLang = "en" }
}
$isEn = ($UiLang -eq "en")

function Msg([string]$cn, [string]$en) {
    if ($isEn) { return $en } else { return $cn }
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host (Msg "  《消逝的光芒 1》(Dying Light) 玩家存档一键自动备份工具" "  Dying Light 1 - One-Click Save File Backup Tool") -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    $OutputRoot = (Get-Location).Path
}
$OutputRoot = $OutputRoot.Trim('"').TrimEnd('\', '/')
if (-not (Test-Path -LiteralPath $OutputRoot)) {
    New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
}
$OutputRoot = (Resolve-Path -LiteralPath $OutputRoot).Path

if (Get-Process -Name "DyingLightGame" -ErrorAction SilentlyContinue) {
    Write-Host (Msg "[提示] 检测到游戏正在运行，建议在主菜单或退出游戏时备份以避免存档正在写入。" "[NOTICE] DyingLightGame.exe is running. Backing up while at main menu or after exiting is recommended.") -ForegroundColor Yellow
    Write-Host ""
}

$steamDirs = New-Object System.Collections.Generic.List[string]

foreach ($reg in @("HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam", "HKLM:\SOFTWARE\Valve\Steam")) {
    if (Test-Path $reg) {
        try {
            $p1 = (Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue).SteamPath
            $p2 = (Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue).InstallPath
            if ($p1) { $steamDirs.Add(($p1 -replace '/', '\')) }
            if ($p2) { $steamDirs.Add(($p2 -replace '/', '\')) }
        } catch {}
    }
}

try {
    $steamProc = Get-Process -Name "steam" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($steamProc -and $steamProc.Path) {
        $steamDirs.Add((Split-Path -Parent $steamProc.Path))
    }
} catch {}

foreach ($d in (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue)) {
    $r = $d.Root
    $steamDirs.Add((Join-Path $r "Steam"))
    $steamDirs.Add((Join-Path $r "Program Files (x86)\Steam"))
    $steamDirs.Add((Join-Path $r "Program Files\Steam"))
}

$foundSources = New-Object System.Collections.Generic.List[object]
$seenPaths = @{}

function Add-SaveSource([string]$label, [string]$srcDir, [string]$restoreHint) {
    if ([string]::IsNullOrWhiteSpace($srcDir)) { return }
    if (-not (Test-Path -LiteralPath $srcDir)) { return }
    $resolved = (Resolve-Path -LiteralPath $srcDir).Path
    $key = $resolved.ToLowerInvariant()
    if ($seenPaths.ContainsKey($key)) { return }
    $savFiles = @(Get-ChildItem -LiteralPath $resolved -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in @(".sav", ".pro") })
    if ($savFiles.Count -gt 0) {
        $seenPaths[$key] = $true
        $foundSources.Add([PSCustomObject]@{
            Label       = $label
            SourcePath  = $resolved
            RestoreHint = $restoreHint
            Files       = $savFiles
        })
    }
}

foreach ($sd in ($steamDirs | Select-Object -Unique)) {
    $ud = Join-Path $sd "userdata"
    if (Test-Path -LiteralPath $ud) {
        $accDirs = @(Get-ChildItem -LiteralPath $ud -Directory -ErrorAction SilentlyContinue)
        foreach ($acc in $accDirs) {
            $remote239140 = Join-Path $acc.FullName "239140\remote"
            if (Test-Path -LiteralPath $remote239140) {
                Add-SaveSource ("Steam_" + $acc.Name) $remote239140 $remote239140
            }
        }
    }
}

$myDocs = [Environment]::GetFolderPath("MyDocuments")
if ($myDocs) {
    $docDl = Join-Path $myDocs "DyingLight\out"
    Add-SaveSource "Documents_DyingLight" $docDl $docDl
}
if ($env:PUBLIC) {
    $pubCodex = Join-Path $env:PUBLIC "Documents\Steam\CODEX\239140\remote"
    Add-SaveSource "Public_239140" $pubCodex $pubCodex
}
if ($env:APPDATA) {
    $appSteam = Join-Path $env:APPDATA "Steam\CODEX\239140\remote"
    Add-SaveSource "AppData_239140" $appSteam $appSteam
}

if ($foundSources.Count -eq 0 -and (-not $NonInteractive)) {
    Write-Host (Msg "[提示] 未能自动扫描到 239140 存档目录，请手动选择你的 Steam 目录或存档所在的文件夹..." "[INFO] Could not auto-detect AppID 239140 saves. Please select your Steam folder or save folder...") -ForegroundColor Yellow
    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
        $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
        $dlg.Description = Msg "请选择你的 Steam 安装目录，或包含 save_coop_*.sav 的存档文件夹" "Select your Steam installation folder or folder containing save_coop_*.sav"
        $dlg.ShowNewFolderButton = $false
        if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
            $picked = $dlg.SelectedPath
            $udPicked = Join-Path $picked "userdata"
            if (Test-Path -LiteralPath $udPicked) {
                foreach ($acc in (Get-ChildItem -LiteralPath $udPicked -Directory -ErrorAction SilentlyContinue)) {
                    $r = Join-Path $acc.FullName "239140\remote"
                    Add-SaveSource ("Steam_" + $acc.Name) $r $r
                }
            } else {
                Add-SaveSource "Manual_Selected" $picked $picked
            }
        }
    } catch {}
}

if ($foundSources.Count -eq 0) {
    Write-Host (Msg "[未找到存档] 本机未检测到《消逝的光芒 1》(AppID 239140) 的存档文件 (*.sav)。" "[NO SAVES FOUND] Could not find any Dying Light 1 (AppID 239140) *.sav files on this PC.") -ForegroundColor Red
    Write-Host (Msg "如果你刚买游戏尚未建立存档，可先进入游戏开始新战役后再运行备份。" "If you haven't started a campaign yet, create a save in-game first.") -ForegroundColor Yellow
    exit 1
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backupFolderName = "DL1_SaveBackup_$stamp"
$backupRoot = Join-Path $OutputRoot $backupFolderName
New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null

$totalCopied = 0
$totalBytes  = 0L
$reportLines = New-Object System.Collections.Generic.List[string]
$reportLines.Add("======================================================================")
$reportLines.Add("  Dying Light 1 Save Backup Manifest & Restore Guide / 存档备份与还原说明")
$reportLines.Add("  Created At / 备份时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')")
$reportLines.Add("======================================================================")
$reportLines.Add("")

foreach ($src in $foundSources) {
    $subDst = Join-Path $backupRoot $src.Label
    New-Item -ItemType Directory -Force -Path $subDst | Out-Null
    Copy-Item -Path (Join-Path $src.SourcePath "*") -Destination $subDst -Recurse -Force

    Write-Host ((Msg "[已备份存档源] " "[Backed Up Source] ") + $src.Label) -ForegroundColor Green
    Write-Host ((Msg "  原始路径: " "  Original Path: ") + $src.SourcePath) -ForegroundColor Gray

    $reportLines.Add("[" + $src.Label + "]")
    $reportLines.Add("  Backup Subfolder / 备份子目录 : " + $src.Label + "\")
    $reportLines.Add("  Original Path    / 原始存档路径: " + $src.RestoreHint)
    $reportLines.Add("  Files / 包含文件:")

    foreach ($f in $src.Files) {
        $totalCopied++
        $totalBytes += $f.Length
        $kb = [math]::Round($f.Length / 1KB, 1)
        $mtime = $f.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        if ($isEn) {
            Write-Host ("    - {0,-24} ({1,6} KB | Modified: {2})" -f $f.Name, $kb, $mtime) -ForegroundColor White
        } else {
            Write-Host ("    - {0,-24} ({1,6} KB | 修改时间: {2})" -f $f.Name, $kb, $mtime) -ForegroundColor White
        }
        $reportLines.Add(("    * {0} ({1} B, Modified: {2})" -f $f.Name, $f.Length, $mtime))
    }
    $reportLines.Add("")
}

foreach ($sd in ($steamDirs | Select-Object -Unique)) {
    $cands = @((Join-Path $sd "steamapps\common\Dying Light"))
    $vdf = Join-Path $sd "steamapps\libraryfolders.vdf"
    if (Test-Path -LiteralPath $vdf) {
        foreach ($line in (Get-Content -LiteralPath $vdf -ErrorAction SilentlyContinue)) {
            if ($line -match '"path"\s+"([^"]+)"') {
                $lib = $Matches[1] -replace '\\\\', '\'
                $cands += (Join-Path $lib "steamapps\common\Dying Light")
            }
        }
    }
    foreach ($gDir in ($cands | Select-Object -Unique)) {
        $modIni = Join-Path $gDir "mods\MGRR_HF_Blades\mgrr_blades.ini"
        if (Test-Path -LiteralPath $modIni) {
            $modBkDir = Join-Path $backupRoot "ModConfig_MGRR_HF_Blades"
            New-Item -ItemType Directory -Force -Path $modBkDir | Out-Null
            Copy-Item -LiteralPath $modIni -Destination (Join-Path $modBkDir "mgrr_blades.ini") -Force
            Write-Host (Msg "[附加备份] 已同步备份高频刀共鸣同调配置 -> ModConfig_MGRR_HF_Blades\mgrr_blades.ini" "[Extra Backup] Saved HF Blades resonance config -> ModConfig_MGRR_HF_Blades\mgrr_blades.ini") -ForegroundColor Cyan
            $reportLines.Add("[ModConfig_MGRR_HF_Blades]")
            $reportLines.Add("  Original Config / 原始配置路径: " + $modIni)
            $reportLines.Add("")
            break
        }
    }
}

$reportLines.Add("----------------------------------------------------------------------")
$reportLines.Add("[HOW TO RESTORE SAVES (English)]")
$reportLines.Add("1. Completely exit Dying Light.")
$reportLines.Add("2. Open the backup subfolder above (e.g. Steam_xxxxxx\), and copy its")
$reportLines.Add("   contents ('out' folder) back into the [Original Path] listed above,")
$reportLines.Add("   overwriting existing files.")
$reportLines.Add("")
$reportLines.Add("【如何还原存档 (简体中文)】")
$reportLines.Add("1. 完全退出《消逝的光芒》游戏。")
$reportLines.Add("2. 打开上方对应账号的【备份子目录】（例如 Steam_xxxxxx\），")
$reportLines.Add("   将其内部的 out 文件夹复制并覆盖回上方记录的【原始存档路径】即可！")
$reportLines.Add("======================================================================")

$readmeRestore = Join-Path $backupRoot "HOW_TO_RESTORE.txt"
[System.IO.File]::WriteAllLines($readmeRestore, $reportLines, (New-Object System.Text.UTF8Encoding($false)))

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
if ($isEn) {
    Write-Host ("  Backup Complete! Saved {0} file(s) ({1} KB total)" -f $totalCopied, [math]::Round($totalBytes / 1KB, 1)) -ForegroundColor Green
    Write-Host "  Backup stored directly in script directory:" -ForegroundColor Cyan
    Write-Host "  $backupRoot" -ForegroundColor Yellow
    Write-Host "  (Includes HOW_TO_RESTORE.txt with your exact original save paths)" -ForegroundColor Gray
} else {
    Write-Host ("  存档备份完成！共备份 {0} 个核心存档文件 ({1} KB)" -f $totalCopied, [math]::Round($totalBytes / 1KB, 1)) -ForegroundColor Green
    Write-Host "  备份已保存在当前目录:" -ForegroundColor Cyan
    Write-Host "  $backupRoot" -ForegroundColor Yellow
    Write-Host "  (目录内已附带《HOW_TO_RESTORE.txt》自动记录了你的原存档路径)" -ForegroundColor Gray
}
Write-Host "============================================================" -ForegroundColor Green
exit 0
