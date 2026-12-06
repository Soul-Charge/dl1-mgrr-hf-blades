param(
    [string]$GameRoot = "",
    [ValidateSet("", "blade", "murasama")]
    [string]$Blade = "",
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
Write-Host (Msg "  DL1 x MGRR 中式弯刀纯外观替换 (联机/入侵可用版 v0.1.0)" "  DL1 x MGRR Chinese Khopesh Cosmetic Replacer (MP/BTZ Edition v0.1.0)") -ForegroundColor Cyan
Write-Host (Msg "  仅替换原版中式弯刀模型/贴图/图标，隐藏蓝图管线绑带" "  Replaces vanilla Chinese Khopesh mesh/textures/icons; hides pipe/tape attachments") -ForegroundColor Yellow
Write-Host (Msg "  零 .pak 脚本修改 | 零 DLL 注入 | 随时重跑本脚本无损换刀" "  Zero .pak edits | Zero DLL injection | Re-run anytime to switch blades") -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

if (Get-Process -Name "DyingLightGame" -ErrorAction SilentlyContinue) {
    Write-Host (Msg "[错误] 检测到《消逝的光芒》(DyingLightGame.exe) 正在运行！" "[ERROR] DyingLightGame.exe is currently running!") -ForegroundColor Red
    Write-Host (Msg "请先完全退出游戏，再重新双击 Install_Mod.bat 进行安装。" "Please close the game completely and run Install_Mod.bat again.") -ForegroundColor Yellow
    exit 1
}

$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$patcherExe   = Join-Path $installerDir "hf_blades_patcher.exe"
$patchesRoot  = Join-Path $installerDir "patches"

if (-not (Test-Path -LiteralPath $patcherExe)) {
    Write-Host (Msg "[错误] 缺少补丁程序: $patcherExe" "[ERROR] Missing patcher executable: $patcherExe") -ForegroundColor Red
    Write-Host (Msg "请确保已将压缩包【完整解压】到文件夹后再运行，不要直接在压缩包预览窗口内双击！" "Please EXTRACT ALL files from the ZIP archive into a folder before running!") -ForegroundColor Yellow
    exit 1
}

function Test-ValidDyingLightDir([string]$dir) {
    if ([string]::IsNullOrWhiteSpace($dir)) { return $false }
    $exe = Join-Path $dir "DyingLightGame.exe"
    $wp  = Join-Path $dir "DW\Data\weapons_PC.rpack"
    return ((Test-Path -LiteralPath $exe) -and (Test-Path -LiteralPath $wp))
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
    Write-Host (Msg "该目录下未找到 DyingLightGame.exe 或 DW\Data\weapons_PC.rpack。" "Could not find DyingLightGame.exe or DW\Data\weapons_PC.rpack in that folder.") -ForegroundColor Yellow
    exit 1
}
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path

# 2. Multiplayer / VAC environment pre-flight check (read-only)
Write-Host ""
Write-Host (Msg "[2/4] 正在检测联机/入侵环境洁净度..." "[2/4] Checking multiplayer / Invasion (BTZ) environment cleanliness...") -ForegroundColor Cyan

$mpWarnings = New-Object System.Collections.Generic.List[string]
$vanillaPaks = @(
    @{ Rel="DW\Data0.pak"; Len=19062892 },
    @{ Rel="DW\Data1.pak"; Len=2276 },
    @{ Rel="DW\Data2.pak"; Len=67836532 },
    @{ Rel="DW\Data3.pak"; Len=132 }
)
foreach ($pk in $vanillaPaks) {
    $pkPath = Join-Path $GameRoot $pk.Rel
    if (Test-Path -LiteralPath $pkPath) {
        $pkLen = (Get-Item -LiteralPath $pkPath).Length
        if ($pkLen -ne $pk.Len) {
            $mpWarnings.Add((Msg "$($pk.Rel) 已被修改 ($pkLen B，原版为 $($pk.Len) B) —— 修改 .pak 会触发引擎联机 CRC 隔离，无法正常匹配公开入侵！" "$($pk.Rel) is modified ($pkLen B; vanilla is $($pk.Len) B) -- modified .pak files fail engine MP CRC authentication!"))
        }
    }
}

$proxyDlls = @(
    "avifil32.dll", "dsound.dll", "msvfw32.dll", "msacm32.dll", "version.dll",
    "xinput1_3.dll", "xinput1_4.dll", "xinput9_1_0.dll",
    "dxgi.dll", "d3d11.dll", "d3d9.dll", "d3d12.dll", "opengl32.dll",
    "dinput8.dll", "winmm.dll", "wininet.dll", "winhttp.dll",
    "dbghelp.dll", "hid.dll", "dwmapi.dll", "iphlpapi.dll"
)
foreach ($dll in $proxyDlls) {
    if (Test-Path -LiteralPath (Join-Path $GameRoot $dll)) {
        $mpWarnings.Add((Msg "游戏根目录存在第三方代理/钩子 DLL: $dll (如原生插件或 ReShade) —— 严禁携带注入 DLL 进入开启 VAC 的公开联机/入侵房间！" "Found third-party proxy/hook DLL in game root: $dll (e.g. native plugin / ReShade) -- Do NOT enter VAC-secured public MP/BTZ lobbies with injected DLLs!"))
    }
}

$extraHooks = Get-ChildItem -LiteralPath $GameRoot -File -ErrorAction SilentlyContinue | Where-Object {
    $_.Extension -in @(".addon64", ".addon32", ".asi") -or $_.Name -like "ReShade*.ini"
}
foreach ($eh in $extraHooks) {
    $mpWarnings.Add((Msg "游戏根目录存在第三方渲染/插件文件: $($eh.Name) —— 进公开联机前请移出所有第三方插件！" "Found third-party plugin/shader config in game root: $($eh.Name) -- remove before joining VAC public lobbies!"))
}

$modsDirCheck = Join-Path $GameRoot "mods"
if (Test-Path -LiteralPath (Join-Path $modsDirCheck "mods.ini")) {
    $mpWarnings.Add((Msg "检测到 mods\mods.ini (DLMM 脚本模组管理器) —— 请确保公开联机/入侵前未挂载任何 .pak 脚本模组。" "Detected mods\mods.ini (DLMM) -- ensure no .pak script mods are mounted before joining Invasion."))
}
if (Test-Path -LiteralPath $modsDirCheck) {
    $modPaks = Get-ChildItem -LiteralPath $modsDirCheck -Filter "*.pak" -File -ErrorAction SilentlyContinue
    if ($modPaks -and $modPaks.Count -gt 0) {
        $names = ($modPaks | Select-Object -ExpandProperty Name) -join ", "
        $mpWarnings.Add((Msg "检测到 mods\ 目录下存在第三方脚本包 ($names) —— 请确认未通过加载器挂载进公开联机。" "Found .pak mod archive(s) under mods\ ($names) -- ensure they are not loaded in public MP."))
    }
}

$dwOutDir = Join-Path $GameRoot "DW\out"
if (Test-Path -LiteralPath $dwOutDir) {
    $outOverrides = Get-ChildItem -LiteralPath $dwOutDir -Recurse -File -ErrorAction SilentlyContinue | Where-Object {
        -not ($_.Name -eq "check" -and $_.Length -eq 0)
    }
    if ($outOverrides -and $outOverrides.Count -gt 0) {
        $mpWarnings.Add((Msg "检测到 DW\out\ 下存在 $($outOverrides.Count) 个本地覆写文件 —— 可能影响联机一致性。" "Detected $($outOverrides.Count) unpacked override file(s) under DW\out\ -- may affect MP consistency."))
    }
}

$dwDataDir = Join-Path $GameRoot "DW\Data"
if (Test-Path -LiteralPath $dwDataDir) {
    $foreignBks = Get-ChildItem -LiteralPath $dwDataDir -File -ErrorAction SilentlyContinue | Where-Object {
        ($_.Name -match '\.backup-' -or $_.Name -match '\.bak') -and ($_.Name -notmatch '\.backup-vanilla(\.stale-|$)')
    }
    if ($foreignBks -and $foreignBks.Count -gt 0) {
        $bNames = (($foreignBks | Select-Object -First 3 -ExpandProperty Name) -join ", ")
        $mpWarnings.Add((Msg "检测到 DW\Data\ 下存在其他模组留下的备份 ($bNames 等) —— 若资源包已被其他模型/特效 mod 修改过，建议先在 Steam 验证完整性恢复纯原版后再装本模组，以免污染 .backup-vanilla。" "Found backup files from other mods in DW\Data\ ($bNames, etc.) -- if archives were modified by other mods, run Steam Verify Integrity first so .backup-vanilla stays 100% clean."))
    }
}

if ($mpWarnings.Count -eq 0) {
    Write-Host (Msg "  [OK] 未发现修改过的 Data0~3.pak、第三方代理 DLL 或外挂插件，联机环境洁净。" "  [OK] No modified Data0..3.pak, proxy DLLs, or addon plugins detected.") -ForegroundColor Green
} else {
    Write-Host (Msg "  [提醒] 检测到以下可能影响公开联机/VAC 或纯净备份的已有模组残留（本安装器不会自动删除你的其他文件）：" "  [WARNING] Detected pre-existing mod files that may affect public MP/VAC or clean backups (this installer will NOT delete them):") -ForegroundColor Yellow
    foreach ($w in $mpWarnings) {
        Write-Host ("    - " + $w) -ForegroundColor Yellow
    }
}

# Check DW\DataJp.pak or DW\DataJp\ (controls engine common_meshes_PC.rpack startup CRC bypass)
$hasDataJp = (Test-Path -LiteralPath (Join-Path $GameRoot "DW\DataJp.pak")) -or (Test-Path -LiteralPath (Join-Path $GameRoot "DW\DataJp"))
if ($hasDataJp) {
    Write-Host (Msg "  [OK] 已检测到 DW\DataJp，支持安全替换第三人称/掉落世界模型 (common_meshes_PC.rpack)。" "  [OK] DW\DataJp detected -- safe to patch 3P/world mesh (common_meshes_PC.rpack).") -ForegroundColor Green
    Write-Host (Msg "       (重要：打上补丁后请勿手动删除 DW\DataJp.pak 或 DW\DataJp 目录，否则下次启动游戏会触发数据校验弹窗；如需移除请先运行 Uninstall_Mod.bat)" "       (Important: Do NOT manually delete DW\DataJp.pak or DW\DataJp while this mod is installed, or the game will show a startup CRC error; run Uninstall_Mod.bat first.)") -ForegroundColor Gray
} else {
    Write-Host (Msg "  [提示] 未检测到 DW\DataJp.pak / DW\DataJp：为防止游戏启动报数据损坏，将自动跳过 common_meshes_PC.rpack（仅第一人称手持模型、材质与图标生效，地面掉落模型保持原版）。" "  [INFO] DW\DataJp.pak / DW\DataJp not found: automatically skipping common_meshes_PC.rpack to prevent startup CRC block (1P viewmodel, materials & icons will still work; ground/3P mesh stays vanilla).") -ForegroundColor DarkYellow
}

# 3. Choose which blade replaces the Chinese Khopesh (wn_khopesh_a)
if ([string]::IsNullOrWhiteSpace($Blade)) {
    if ($NonInteractive) {
        $Blade = "blade"
    } else {
        Write-Host ""
        Write-Host (Msg "[3/4] 请选择要用来替换【原版中式弯刀】的武器外观：" "[3/4] Choose which blade replaces the vanilla [Chinese Khopesh]:") -ForegroundColor Cyan
        Write-Host (Msg "  [1] 高频刀 (HF Blade · 雷电同款战术暗钢) [默认，直接按 Enter]" "  [1] HF Blade (Raiden's dark tactical steel) [Default, press Enter]") -ForegroundColor White
        Write-Host (Msg "  [2] 高频村雨 (HF Murasama · 山姆同款猩红锻钢微自发光)" "  [2] HF Murasama (Sam's anodized crimson glowing steel)") -ForegroundColor White
        Write-Host (Msg "      (提示：今后随时双击 Install_Mod.bat 可在两把刀之间无损切换)" "      (Tip: Re-run Install_Mod.bat anytime to switch blades losslessly)") -ForegroundColor Gray
        $bAns = Read-Host (Msg "请输入序号 [1/2]" "Select [1/2]")
        if ($bAns -eq "2") { $Blade = "murasama" } else { $Blade = "blade" }
    }
}

$variantDirName = if ($Blade -eq "murasama") { "hf_murasama" } else { "hf_blade" }
$bladeLabel = if ($Blade -eq "murasama") {
    Msg "高频村雨 (HF Murasama)" "HF Murasama"
} else {
    Msg "高频刀 (HF Blade)" "HF Blade"
}
$patchesDir = Join-Path $patchesRoot $variantDirName
if (-not (Test-Path -LiteralPath $patchesDir)) {
    Write-Host (Msg "[错误] 缺少补丁目录: $patchesDir" "[ERROR] Missing patch directory: $patchesDir") -ForegroundColor Red
    exit 1
}

Write-Host (Msg "      已选择替换外观: $bladeLabel -> 覆盖原版中式弯刀 (wn_khopesh_a)" "      Selected replacement: $bladeLabel -> vanilla Chinese Khopesh (wn_khopesh_a)") -ForegroundColor Green
Write-Host ""

# 4. Patch up to 4 cosmetic containers
Write-Host (Msg "[4/4] 正在无损注入中式弯刀替换模型、贴图、材质与预览图标..." "[4/4] Patching Chinese Khopesh meshes, textures, materials & preview icons...") -ForegroundColor Cyan
Write-Host (Msg "      (首次安装会自动备份原版文件为 *.backup-vanilla；weapons_PC 约 3.2GB 需数秒，请勿关闭窗口)" "      (First run backs up vanilla files as *.backup-vanilla; weapons_PC ~3.2GB takes a few seconds)") -ForegroundColor Gray

$patchItems = @(
    @{ Patch="common_meshes_PC.rpack.hfbp";   Rel="DW\Data\common_meshes_PC.rpack";    SkipNoJp=$true;  DescCn="第三人称/掉落中式弯刀模型";     DescEn="3P / world Khopesh mesh" },
    @{ Patch="weapons_PC.rpack.hfbp";         Rel="DW\Data\weapons_PC.rpack";          SkipNoJp=$false; DescCn="第一人称高模+去管线绑带+专属贴图"; DescEn="1P HQ mesh + hide attachments + textures" },
    @{ Patch="optimized_dx11.mp.hfbp";        Rel="DW\Data\optimized_dx11.mp";         SkipNoJp=$false; DescCn="对应高光/自发光材质定义";         DescEn="Blade specular / emissive materials" },
    @{ Patch="menu_shop_items_PC.rpack.hfbp"; Rel="DW\Data\menu_shop_items_PC.rpack";  SkipNoJp=$false; DescCn="背包与商店中式弯刀预览图标";      DescEn="Inventory & shop Khopesh preview icons" }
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
    $pFile  = Join-Path $patchesDir $item.Patch
    $tFile  = Join-Path $GameRoot $item.Rel
    $bkFile = $tFile + ".backup-vanilla"
    $desc   = if ($isEn) { $item.DescEn } else { $item.DescCn }
    Write-Host ("  [{0}/{1}] {2} ({3}) ..." -f $idx, $total, $item.Rel, $desc) -NoNewline

    if ($item.SkipNoJp -and (-not $hasDataJp)) {
        Write-Host (Msg " [跳过: 未检测到 DW\DataJp]" " [SKIP: DW\DataJp not present]") -ForegroundColor DarkYellow
        continue
    }

    if (-not (Test-Path -LiteralPath $tFile)) {
        Write-Host (Msg " [失败]" " [FAILED]") -ForegroundColor Red
        Write-Host (Msg "[错误] 找不到必需的游戏文件: $tFile" "[ERROR] Missing required game archive: $tFile") -ForegroundColor Red
        exit 2
    }

    $chk = Invoke-PatcherSafe @("check", $pFile, $tFile)
    if ($chk.Code -eq 0) {
        Write-Host (" " + $chk.Text) -ForegroundColor Green
        continue
    }

    $canProceed = $false
    if ($chk.Code -eq 1) {
        # Target is clean vanilla: hf_blades_patcher.exe apply will atomically create .backup-vanilla
        # (or archive any outdated .backup-vanilla after a Steam update / Verify Integrity and refresh it!)
        $canProceed = $true
    } elseif ($chk.Code -eq 2 -and (Test-Path -LiteralPath $bkFile)) {
        $bkChk = Invoke-PatcherSafe @("check", $pFile, $bkFile)
        if ($bkChk.Code -eq 1) {
            $canProceed = $true
        }
    }

    if (-not $canProceed) {
        Write-Host (Msg " [容器结构校验失败]" " [Archive structure check failed]") -ForegroundColor Red
        Write-Host ""
        Write-Host (Msg "[安装安全中止] $($item.Rel) 已被其他模组修改或缺少干净的原版备份！" "[ABORTED SAFELY] $($item.Rel) was modified by another mod or lacks a clean vanilla backup!") -ForegroundColor Red
        Write-Host (Msg "解决方法: 打开 Steam -> 右键《Dying Light》-> 属性 -> 已安装文件 -> 点击【验证游戏文件的完整性】，待修复完成后重新运行本安装程序即可。" "Solution: In Steam -> right-click Dying Light -> Properties -> Installed Files -> click [Verify integrity of game files], then run Install_Mod.bat again.") -ForegroundColor Yellow
        exit 20
    }

    $res = Invoke-PatcherSafe @("apply", $pFile, $tFile)
    if ($res.Code -eq 3 -or $res.Code -eq 6) {
        if (-not (Test-Path -LiteralPath $workDir)) {
            New-Item -ItemType Directory -Force -Path $workDir | Out-Null
        }
        if (-not (Test-Path -LiteralPath $bkFile) -and $chk.Code -eq 1) {
            [System.IO.File]::Copy($tFile, $bkFile, $false)
        }
        $stageOut = Join-Path $workDir ((Split-Path $tFile -Leaf) + ".patched")
        try {
            $res = Invoke-PatcherSafe @("build", $pFile, $bkFile, $stageOut)
            if ($res.Code -eq 0) {
                [System.IO.File]::Copy($stageOut, $tFile, $true)
            }
        } finally {
            if (Test-Path -LiteralPath $stageOut) {
                Remove-Item -LiteralPath $stageOut -Force -ErrorAction SilentlyContinue
            }
        }
    }

    if ($res.Code -eq 0) {
        Write-Host (" " + $res.Text) -ForegroundColor Green
    } else {
        Write-Host ((Msg " [失败: 退出码 " " [FAILED: exit code ") + $res.Code + "]") -ForegroundColor Red
        Write-Host $res.Text -ForegroundColor Red
        exit $res.Code
    }
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host (Msg "  安装完成！当前中式弯刀外观已替换为: $bladeLabel" "  Installation Complete! Chinese Khopesh replaced with: $bladeLabel") -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host (Msg "  生效范围 : 所有原版中式弯刀 (含金色/橙色/蓝图附魔版本)，原版蓝图管线绑带已隐藏，元素火焰/电击粒子特效正常保留" "  Scope    : All vanilla Chinese Khopesh variants (incl. Gold/Orange & blueprints); pipe/tape attachments hidden while elemental VFX stay intact") -ForegroundColor White
Write-Host (Msg "  联机说明 : 未修改任何 .pak 与 DLL；仅替换客户端外观，其他玩家仍看到原版中式弯刀" "  Online   : Zero .pak / DLL changes; client-side cosmetic only (other players still see vanilla Khopesh)") -ForegroundColor White
Write-Host (Msg "  切换武器 : 随时重新双击 Install_Mod.bat 即可在【高频刀】与【高频村雨】之间无损切换" "  Switch   : Re-run Install_Mod.bat anytime to switch between HF Blade and HF Murasama") -ForegroundColor White
Write-Host (Msg "  还原原版 : 双击 Uninstall_Mod.bat 即可从 *.backup-vanilla 100% 字节无损还原" "  Restore  : Run Uninstall_Mod.bat to restore 100% byte-identical vanilla files") -ForegroundColor White
Write-Host ""
exit 0
