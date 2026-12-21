# All outputs are built beside the game on the same volume. Do not trust
# .backup-vanilla: it predates other mods in some installation orders.
function Invoke-HfContainerUpdate {
    param([string]$GameRoot, [string]$InstallerDir, [switch]$Uninstall)
    $ErrorActionPreference = 'Stop'
    $PSNativeCommandUseErrorActionPreference = $false # check returns 1 for clean
    $exe = Join-Path $InstallerDir 'hf_blades_patcher.exe'
    $names = 'common_meshes_PC.rpack','weapons_PC.rpack','optimized_dx11.mp',
             'menu_shop_items_PC.rpack','common_anims_PC.rpack','slums_PC.rpack',
             'old_town_PC.rpack','wasteland_PC.rpack'
    $mode = if ($Uninstall) { 'strip' } else { 'build' }
    $skip = if ($Uninstall) { 1 } else { 0 }
    $plan = @()
    $archive = Join-Path $GameRoot ('HF-archive\' + (Get-Date -Format yyyyMMdd-HHmmss) + '-' + [guid]::NewGuid().ToString('N'))
    if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Missing $exe" }
    foreach ($name in $names) {
        $dir = if ($name -eq 'wasteland_PC.rpack') { 'DW_DLC17\Data' } else { 'DW\Data' }
        $live = Join-Path (Join-Path $GameRoot $dir) $name
        $patch = Join-Path $InstallerDir "patches\$name.hfbp"
        if (!(Test-Path -LiteralPath $patch -PathType Leaf)) { throw "Missing $patch" }
        $paths = @($live)
        # Otherwise a later Yamato uninstall could resurrect HF resources.
        if ($Uninstall) { $paths += "$live.backup-pre-yamato" }
        foreach ($path in $paths) {
            if (!(Test-Path -LiteralPath $path -PathType Leaf)) {
                if ($path -ne $live -or $dir -eq 'DW_DLC17\Data') { continue }
                throw "Missing $path"
            }
            $file = Get-Item -LiteralPath $path
            if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked file: $path" }
            $result = & $exe check $patch $path
            $code = $LASTEXITCODE
            $legacy = $null
            if ($code -eq 2 -and $name -eq 'common_anims_PC.rpack' -and
                (Test-Path -LiteralPath "$patch.v020" -PathType Leaf)) {
                # Only accept a fully matched legacy patch. Keep unknown changes intact.
                $null = & $exe check "$patch.v020" $path
                if ($LASTEXITCODE -eq 0) {
                    $legacy = "$patch.v020"
                    $code = 1 - $skip
                }
            }
            if ($code -eq $skip) { Write-Host "[SKIP] $path"; continue }
            if ($code -ne (1 - $skip)) {
                throw "补丁与资源不匹配，已停止。Patch mismatch ($code) $path $result"
            }
            $plan += [pscustomobject]@{
                Legacy = $legacy
                Path = $path; Patch = $patch; Hash = (Get-FileHash -LiteralPath $path).Hash
                Output = Join-Path $archive ($file.Name + '.new')
                Backup = Join-Path $archive $file.Name
            }
        }
    }
    if (!$plan.Count) { return 0 }
    $required = 0L
    foreach ($item in $plan) {
        $size = (Get-Item -LiteralPath $item.Path).Length
        $required += $size
        if ($item.Legacy -and !$Uninstall) { $required += $size }
    }
    $volume = New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($GameRoot))
    if ($volume.AvailableFreeSpace -lt ($required + 128MB)) {
        throw "共享容器暂存空间不足。Not enough free space on $($volume.Name)"
    }
    New-Item -ItemType Directory -Path $archive -Force | Out-Null
    Write-Host "[HF] $mode / $archive"
    foreach ($item in $plan) {
        Write-Host "[HF] $($item.Path)"
        $source = $item.Path
        $spec = $item.Patch
        if ($item.Legacy) {
            if ($Uninstall) { $spec = $item.Legacy }
            else {
                $source = $item.Output + '.base'
                & $exe strip $item.Legacy $item.Path $source | Out-Host
                if ($LASTEXITCODE -ne 0) { throw "Failed to stage legacy removal: $($item.Path)" }
            }
        }
        & $exe $mode $spec $source $item.Output | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "Failed to stage $($item.Path). Originals unchanged." }
    }
    # Commit only after every output has passed native structural readback.
    $done = New-Object System.Collections.Stack
    try {
        foreach ($item in $plan) {
            if ((Get-FileHash -LiteralPath $item.Path).Hash -ne $item.Hash) {
                throw "Concurrent change: $($item.Path)"
            }
            if (Get-Process | Where-Object ProcessName -eq 'DyingLightGame') { throw 'Close Dying Light first.' }
            [IO.File]::Replace($item.Output, $item.Path, $item.Backup)
            $done.Push($item)
        }
    } catch {
        $reason = $_.Exception.Message
        while ($done.Count) {
            $item = $done.Pop()
            try { [IO.File]::Replace($item.Backup, $item.Path, $item.Output) }
            catch { Write-Warning "Rollback failed: $($item.Backup) -> $($item.Path)" }
        }
        throw "$reason / $archive"
    }
    return $plan.Count
}
