param(
    [string]$OutputRoot = "",
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  《消逝的光芒 1》(Dying Light) 玩家存档一键自动备份工具" -ForegroundColor Cyan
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
    Write-Host "[提示] 检测到游戏正在运行，建议在主菜单或退出游戏时备份以避免存档正在写入。" -ForegroundColor Yellow
    Write-Host ""
}

# 1. 自动搜集本机所有 Steam 主目录与常见存档位置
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

# 扫描 Steam userdata\<AccountID>\239140\remote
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

# 扫描我的文档及 Epic / 离线常见位置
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

# 若未自动找到，允许交互选择目录
if ($foundSources.Count -eq 0 -and (-not $NonInteractive)) {
    Write-Host "[提示] 未能自动扫描到 239140 存档目录，请手动选择你的 Steam 目录或存档所在的文件夹..." -ForegroundColor Yellow
    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
        $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
        $dlg.Description = "请选择你的 Steam 安装目录，或包含 save_coop_*.sav 的存档文件夹"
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
    Write-Host "[未找到存档] 本机未检测到《消逝的光芒 1》(AppID 239140) 的存档文件 (*.sav)。" -ForegroundColor Red
    Write-Host "如果你刚买游戏尚未建立存档，可先进入游戏开始新战役后再运行备份。" -ForegroundColor Yellow
    exit 1
}

# 2. 在脚本执行目录创建带时间戳的备份文件夹
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backupFolderName = "DL1_SaveBackup_$stamp"
$backupRoot = Join-Path $OutputRoot $backupFolderName
New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null

$totalCopied = 0
$totalBytes  = 0L
$reportLines = New-Object System.Collections.Generic.List[string]
$reportLines.Add("======================================================================")
$reportLines.Add("  《消逝的光芒 1》存档备份记录与还原说明")
$reportLines.Add("  备份时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')")
$reportLines.Add("======================================================================")
$reportLines.Add("")

foreach ($src in $foundSources) {
    $subDst = Join-Path $backupRoot $src.Label
    New-Item -ItemType Directory -Force -Path $subDst | Out-Null
    Copy-Item -Path (Join-Path $src.SourcePath "*") -Destination $subDst -Recurse -Force

    Write-Host ("[已备份存档源] " + $src.Label) -ForegroundColor Green
    Write-Host ("  原始路径: " + $src.SourcePath) -ForegroundColor Gray

    $reportLines.Add("[" + $src.Label + "]")
    $reportLines.Add("  备份子目录 : " + $src.Label + "\")
    $reportLines.Add("  原始存档路径: " + $src.RestoreHint)
    $reportLines.Add("  包含文件:")

    foreach ($f in $src.Files) {
        $totalCopied++
        $totalBytes += $f.Length
        $kb = [math]::Round($f.Length / 1KB, 1)
        $mtime = $f.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        Write-Host ("    - {0,-24} ({1,6} KB | 修改时间: {2})" -f $f.Name, $kb, $mtime) -ForegroundColor White
        $reportLines.Add(("    * {0} ({1} B, 修改时间: {2})" -f $f.Name, $f.Length, $mtime))
    }
    $reportLines.Add("")
}

# 顺带检测并备份已安装高频刀模组的同调养成文件 mgrr_blades.ini（如存在）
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
            Write-Host "[附加备份] 已同步备份高频刀共鸣同调配置 -> ModConfig_MGRR_HF_Blades\mgrr_blades.ini" -ForegroundColor Cyan
            $reportLines.Add("[ModConfig_MGRR_HF_Blades]")
            $reportLines.Add("  原始配置路径: " + $modIni)
            $reportLines.Add("")
            break
        }
    }
}

$reportLines.Add("----------------------------------------------------------------------")
$reportLines.Add("【如何还原存档】")
$reportLines.Add("1. 完全退出《消逝的光芒》游戏（如开启了 Steam 云同步，可在退出游戏后直接覆盖）。")
$reportLines.Add("2. 打开上方对应账号的【备份子目录】（例如 Steam_xxxxxx\），")
$reportLines.Add("   将其内部的 out 文件夹复制并覆盖回上方记录的【原始存档路径】即可！")
$reportLines.Add("======================================================================")

$readmeRestore = Join-Path $backupRoot "还原说明_HOW_TO_RESTORE.txt"
[System.IO.File]::WriteAllLines($readmeRestore, $reportLines, (New-Object System.Text.UTF8Encoding($false)))

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host ("  存档备份完成！共备份 {0} 个核心存档文件 ({1} KB)" -f $totalCopied, [math]::Round($totalBytes / 1KB, 1)) -ForegroundColor Green
Write-Host "  备份已保存在当前目录:" -ForegroundColor Cyan
Write-Host "  $backupRoot" -ForegroundColor Yellow
Write-Host "  (目录内已附带《还原说明_HOW_TO_RESTORE.txt》自动记录了你的原存档路径)" -ForegroundColor Gray
Write-Host "============================================================" -ForegroundColor Green
exit 0
