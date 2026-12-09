# =============================================================================
# lib_textsbin.ps1
#   DL1 x MGRR 高频刀 —— 本地化文本表 (common_texts_all.bin) 读写 / .pak 注入共享库
#
#   由 install.ps1 / uninstall.ps1 / configure_mod.ps1 通过 dot-source 引用：
#       . (Join-Path $PSScriptRoot 'lib_textsbin.ps1')
#
#   容器格式（对齐 tools/scripts/textsbin.py 的实测结论，非臆测）：
#       offset  size   meaning
#       0       4      u32   version      (必须 == 1)
#       4       4      u32   entry_count
#       8       ...    entry_count 条记录，背靠背排列：
#                        u16   key_len      (字节数)
#                        u8[]  key          (ASCII)
#                        u16   value_len    (UTF-16 码元数，不是字节数)
#                        u16[] value        (value_len * 2 字节, UTF-16LE)
#       末尾无索引区、无填充，最后一条记录正好落在 EOF。
#
#   兼容性约束：仅使用 Windows PowerShell 5.1 可用的语法与 API
#       * 禁用三元运算符 ?: / 空合并 ?? / Join-Path 多位置参数等 PS7 专有语法
#       * 压缩包 API 通过 Add-Type -AssemblyName System.IO.Compression
#         与 System.IO.Compression.FileSystem 加载
#       * 文件名统一 UTF-8 with BOM（防 5.1 按 GBK 解码吞中文）
# =============================================================================

# ------------------------------ 程序集加载 ------------------------------
try {
    Add-Type -AssemblyName System.IO.Compression -ErrorAction Stop
} catch {
    # 5.1 下通常已加载，忽略
}
try {
    Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction Stop
} catch {
    # 5.1 下通常已加载，忽略
}
if (-not ("System.IO.Compression.ZipFile" -as [type])) {
    throw "lib_textsbin.ps1: cannot load System.IO.Compression.FileSystem (ZipFile type missing)."
}

# ------------------------------ 内部辅助函数 ------------------------------

function Get-HfTbU16 {
    # 小端 u16
    param([byte[]]$Bytes, [int]$Offset)
    return ([int]$Bytes[$Offset]) -bor (([int]$Bytes[$Offset + 1]) -shl 8)
}

function Get-HfTbU32 {
    # 小端 u32
    param([byte[]]$Bytes, [int]$Offset)
    return ([uint32]$Bytes[$Offset]) `
        -bor (([uint32]$Bytes[$Offset + 1]) -shl 8) `
        -bor (([uint32]$Bytes[$Offset + 2]) -shl 16) `
        -bor (([uint32]$Bytes[$Offset + 3]) -shl 24)
}

function ConvertFrom-HfTbUtf16Le {
    # 严格 UTF-16LE 解码：拒绝孤立代理项（U+D800..U+DFFF），保证与 Python
    # decode('utf-16-le') 的严格行为一致，并保证重新编码后逐字节可还原。
    param([byte[]]$Bytes, [int]$Offset, [int]$ByteCount)
    if ($ByteCount % 2 -ne 0) {
        throw ("Invalid UTF-16LE block: byte length {0} is odd." -f $ByteCount)
    }
    $sb = New-Object System.Text.StringBuilder
    $i = 0
    while ($i -lt $ByteCount) {
        $cu = ([int]$Bytes[$Offset + $i]) -bor (([int]$Bytes[$Offset + $i + 1]) -shl 8)
        if ($cu -ge 0xD800 -and $cu -le 0xDBFF) {
            # 高代理项：必须紧跟一个低代理项
            if (($i + 4) -gt $ByteCount) {
                throw "Invalid UTF-16LE block: truncated high surrogate at byte {0}." -f ($Offset + $i)
            }
            $lo = ([int]$Bytes[$Offset + $i + 2]) -bor (([int]$Bytes[$Offset + $i + 3]) -shl 8)
            if ($lo -lt 0xDC00 -or $lo -gt 0xDFFF) {
                throw ("Invalid UTF-16LE block: unpaired high surrogate U+{0:X4}." -f $cu)
            }
            $sb.Append([char]$cu) | Out-Null
            $sb.Append([char]$lo) | Out-Null
            $i += 4
        }
        elseif ($cu -ge 0xDC00 -and $cu -le 0xDFFF) {
            throw ("Invalid UTF-16LE block: unexpected low surrogate U+{0:X4}." -f $cu)
        }
        else {
            $sb.Append([char]$cu) | Out-Null
            $i += 2
        }
    }
    return $sb.ToString()
}

function ConvertTo-HfTbUtf16Le {
    # 严格 UTF-16LE 编码：.NET 会把孤立代理项静默替换为 U+FFFD，这里显式拒绝。
    param([string]$Text)
    $bytes = [System.Text.Encoding]::Unicode.GetBytes($Text)
    $round = ConvertFrom-HfTbUtf16Le -Bytes $bytes -Offset 0 -ByteCount $bytes.Length
    if ($round -cne $Text) {
        throw "Value contains an unpaired UTF-16 surrogate and cannot be encoded losslessly."
    }
    return ,$bytes
}

function ConvertTo-HfTbLatin1 {
    # 键使用 Latin-1（对 ASCII 输入与 ASCII 完全等价），保证逐字节可还原。
    param([string]$Text)
    for ($i = 0; $i -lt $Text.Length; $i++) {
        $code = [int][char]$Text[$i]
        if ($code -gt 255) {
            throw ("Key contains a non-Latin-1 character (U+{0:X4}): {1}" -f $code, $Text)
        }
    }
    return ,([System.Text.Encoding]::GetEncoding(28591).GetBytes($Text))
}

function Get-HfTbNormalizedEntryName {
    # ZIP 条目名归一化：统一分隔符 + 小写，便于大小写不敏感匹配
    param([string]$FullName)
    return ($FullName -replace '\\', '/').ToLowerInvariant()
}

function Find-HfTbZipEntry {
    # 在 ZipArchive 中按归一化名查找条目（大小写不敏感），保留原始 FullName
    param($Archive, [string]$NormalizedName)
    foreach ($entry in $Archive.Entries) {
        if ((Get-HfTbNormalizedEntryName $entry.FullName) -eq $NormalizedName) {
            return $entry
        }
    }
    return $null
}

function Read-HfTbZipEntryBytes {
    # 读取单个 ZIP 条目的全部字节
    param($Entry)
    $ms = New-Object System.IO.MemoryStream
    $stream = $Entry.Open()
    try {
        $stream.CopyTo($ms)
    } finally {
        $stream.Dispose()
    }
    $bytes = $ms.ToArray()
    $ms.Dispose()
    return ,$bytes
}

function Write-HfTbPakCopy {
    # 按原条目顺序逐条复制一个 ZIP（pak），可覆盖/剔除指定条目。
    #   -OverrideNormalizedName : 该条目改写为 $OverrideBytes
    #   -SkipNormalizedName     : 该条目直接剔除
    param(
        [string]$SourcePak,
        [string]$TargetPak,
        [string]$OverrideNormalizedName = '',
        [byte[]]$OverrideBytes = $null,
        [string]$SkipNormalizedName = ''
    )
    $src = [System.IO.Compression.ZipFile]::OpenRead($SourcePak)
    $fsOut = [System.IO.File]::Create($TargetPak)
    $zipOut = New-Object System.IO.Compression.ZipArchive($fsOut, [System.IO.Compression.ZipArchiveMode]::Create, $false)
    try {
        foreach ($entry in $src.Entries) {
            $norm = Get-HfTbNormalizedEntryName $entry.FullName
            if ($SkipNormalizedName -ne '' -and $norm -eq $SkipNormalizedName) {
                continue
            }
            $newEntry = $zipOut.CreateEntry($entry.FullName, [System.IO.Compression.CompressionLevel]::Optimal)
            try { $newEntry.LastWriteTime = $entry.LastWriteTime } catch { }
            if ($entry.Name -eq '') {
                # 目录条目：保持空内容
                continue
            }
            $outStream = $newEntry.Open()
            try {
                if ($OverrideNormalizedName -ne '' -and $norm -eq $OverrideNormalizedName) {
                    $outStream.Write($OverrideBytes, 0, $OverrideBytes.Length)
                } else {
                    $inStream = $entry.Open()
                    try { $inStream.CopyTo($outStream) } finally { $inStream.Dispose() }
                }
            } finally {
                $outStream.Dispose()
            }
        }
    } finally {
        $zipOut.Dispose()
        $fsOut.Dispose()
        $src.Dispose()
    }
}

function Move-HfTbFileReplace {
    # 原子替换：优先 File.Replace（NTFS ReplaceFile），失败回退为覆盖复制，
    # 并保证临时文件被清理。
    param([string]$TempPath, [string]$TargetPath)
    $replaced = $false
    try {
        [System.IO.File]::Replace($TempPath, $TargetPath, $null)
        $replaced = $true
    } catch {
        [System.IO.File]::Copy($TempPath, $TargetPath, $true)
        $replaced = $true
    } finally {
        if (Test-Path -LiteralPath $TempPath) {
            try { [System.IO.File]::Delete($TempPath) } catch { }
        }
    }
    return $replaced
}

function ConvertTo-HfTbRelativePath {
    # 相对 GameRoot 的路径（保持反斜杠）
    param([string]$BasePath, [string]$Path)
    $out = $Path
    try {
        $baseFull = [System.IO.Path]::GetFullPath($BasePath)
        if ($baseFull.EndsWith('\') -or $baseFull.EndsWith('/')) {
            $baseFull = $baseFull.Substring(0, $baseFull.Length - 1)
        }
        $pathFull = [System.IO.Path]::GetFullPath($Path)
        if ($pathFull.StartsWith($baseFull + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
            $out = $pathFull.Substring($baseFull.Length + 1)
        }
    } catch {
        $out = $Path
    }
    return $out
}

function Resolve-HfTbPath {
    # 绝对路径原样使用，相对路径按 BasePath 拼接
    param([string]$BasePath, [string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) { return "" }
    if ([System.IO.Path]::IsPathRooted($Path)) { return $Path }
    return (Join-Path $BasePath $Path)
}

# ============================ 导出函数 ============================

function Test-DlmmEnabled {
    <#
    .SYNOPSIS
        判断游戏目录是否启用 Dying Light Mod Manager (DLMM)。
    .DESCRIPTION
        仅当 $GameRoot\mods\mods.ini 存在时才算启用；
        若 $GameRoot\mods\dlmm_config.ini 不存在则视为启用，
        否则读取 [General] 段的 EnableMod，值等于 "0" 时视为禁用。
        忽略以 ; 或 # 开头的注释行与行首尾空白。
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$GameRoot)

    if ([string]::IsNullOrWhiteSpace($GameRoot)) { return $false }

    $modsDir = Join-Path $GameRoot "mods"
    $modsIni = Join-Path $modsDir "mods.ini"
    if (-not (Test-Path -LiteralPath $modsIni)) { return $false }

    $cfgIni = Join-Path $modsDir "dlmm_config.ini"
    if (-not (Test-Path -LiteralPath $cfgIni)) { return $true }

    $section = ""
    $lines = [System.IO.File]::ReadAllLines($cfgIni, [System.Text.Encoding]::UTF8)
    foreach ($raw in $lines) {
        $line = $raw.Trim()
        if ($line.Length -eq 0) { continue }
        if ($line.StartsWith(";") -or $line.StartsWith("#")) { continue }
        if ($line.StartsWith("[") -and $line.EndsWith("]")) {
            $section = $line.Substring(1, $line.Length - 2).Trim()
            continue
        }
        $eq = $line.IndexOf("=")
        if ($eq -lt 0) { continue }
        if (-not $section.Equals("General", [System.StringComparison]::OrdinalIgnoreCase)) { continue }
        $key = $line.Substring(0, $eq).Trim()
        if (-not $key.Equals("EnableMod", [System.StringComparison]::OrdinalIgnoreCase)) { continue }
        $value = $line.Substring($eq + 1).Trim()
        if ($value -eq "0") { return $false }
        return $true
    }
    # [General] 下没有 EnableMod（不等于 0）-> 视为启用
    return $true
}

function Read-TextEntriesJson {
    <#
    .SYNOPSIS
        读取 newtexts_cn.json / newtexts_en.json 词条。
    .DESCRIPTION
        以 UTF-8 读取 JSON 对象，按原始键序返回 OrderedDictionary，值统一转为 [string]。
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$JsonPath)

    if (-not (Test-Path -LiteralPath $JsonPath)) {
        throw ("Text entries JSON not found: {0}" -f $JsonPath)
    }
    $raw = [System.IO.File]::ReadAllText($JsonPath, [System.Text.Encoding]::UTF8)
    if ([string]::IsNullOrWhiteSpace($raw)) {
        throw ("Text entries JSON is empty: {0}" -f $JsonPath)
    }
    $obj = ConvertFrom-Json -InputObject $raw
    if ($null -eq $obj) {
        throw ("Text entries JSON does not contain an object: {0}" -f $JsonPath)
    }
    if ($obj -is [System.Array]) {
        throw ("Text entries JSON must be a JSON object (not an array): {0}" -f $JsonPath)
    }

    $table = New-Object System.Collections.Specialized.OrderedDictionary
    foreach ($prop in $obj.PSObject.Properties) {
        $value = $prop.Value
        if ($null -eq $value) {
            $text = ""
        } else {
            $text = [string]$value
        }
        $table.Add([string]$prop.Name, $text)
    }
    return $table
}

function Read-TextsBinBytes {
    <#
    .SYNOPSIS
        解析 common_texts_all.bin 的字节流。
    .DESCRIPTION
        严格校验：版本必须为 1；每条记录不得越界；解析结束必须正好落在 EOF；
        不允许重复键（重复即抛异常）。
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][byte[]]$Bytes
    )

    if ($null -eq $Bytes) { throw "Cannot parse a null byte array." }
    $total = $Bytes.Length
    if ($total -lt 8) {
        throw ("common_texts_all.bin too short: {0} bytes (need at least 8)." -f $total)
    }

    $version = Get-HfTbU32 -Bytes $Bytes -Offset 0
    if ($version -ne 1) {
        throw ("Unexpected texts.bin version {0} (expected 1)." -f $version)
    }
    $count = Get-HfTbU32 -Bytes $Bytes -Offset 4
    if ($count -gt [uint32](($total - 8) / 4)) {
        throw ("Implausible entry count {0} for a {1} byte table." -f $count, $total)
    }

    $off = 8
    $table = New-Object System.Collections.Specialized.OrderedDictionary

    for ($i = 0; $i -lt [int]$count; $i++) {
        if (($off + 2) -gt $total) {
            throw ("Truncated: no key_len for record {0} at 0x{1:X}." -f $i, $off)
        }
        $keyLen = Get-HfTbU16 -Bytes $Bytes -Offset $off
        $off += 2
        if (($off + $keyLen + 2) -gt $total) {
            throw ("Truncated: key of record {0} at 0x{1:X}." -f $i, $off)
        }
        if ($keyLen -gt 0) {
            $keyBytes = New-Object byte[] $keyLen
            [System.Array]::Copy($Bytes, $off, $keyBytes, 0, $keyLen)
        } else {
            $keyBytes = New-Object byte[] 0
        }
        $key = [System.Text.Encoding]::GetEncoding(28591).GetString($keyBytes)
        $off += $keyLen

        if (($off + 2) -gt $total) {
            throw ("Truncated: no value_len for record {0} at 0x{1:X}." -f $i, $off)
        }
        $valLen = Get-HfTbU16 -Bytes $Bytes -Offset $off
        $off += 2
        $need = $valLen * 2
        if (($off + $need) -gt $total) {
            throw ("Truncated: value of record {0} at 0x{1:X}." -f $i, $off)
        }
        $value = ConvertFrom-HfTbUtf16Le -Bytes $Bytes -Offset $off -ByteCount $need
        $off += $need

        if ($table.Contains($key)) {
            throw ("Duplicate key in common_texts_all.bin: '{0}' (record {1})." -f $key, $i)
        }
        $table.Add($key, $value)
    }

    if ($off -ne $total) {
        throw ("Trailing garbage: {0} bytes after {1} records." -f ($total - $off), $count)
    }
    return $table
}

function Write-TextsBinBytes {
    <#
    .SYNOPSIS
        将 OrderedDictionary 序列化回 common_texts_all.bin 的字节流。
    .DESCRIPTION
        严格按 OrderedDictionary 的原有顺序写出：u32(1) + u32(count) + 逐条记录。
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][System.Collections.Specialized.OrderedDictionary]$Table)

    if ($null -eq $Table) { throw "Cannot serialise a null table." }

    $keys = @($Table.Keys)
    $count = $keys.Count
    if ($count -gt 65535) {
        throw ("Too many entries for a texts.bin table: {0}." -f $count)
    }

    $ms = New-Object System.IO.MemoryStream
    $bw = New-Object System.IO.BinaryWriter($ms)
    try {
        $bw.Write([uint32]1)
        $bw.Write([uint32]$count)
        foreach ($key in $keys) {
            $keyText = [string]$key
            $keyBytes = ConvertTo-HfTbLatin1 -Text $keyText
            if ($keyBytes.Length -gt 65535) {
                throw ("Key too long ({0} bytes): {1}" -f $keyBytes.Length, $keyText)
            }
            $valText = [string]$Table[$key]
            $valBytes = ConvertTo-HfTbUtf16Le -Text $valText
            $valLen = [int]($valBytes.Length / 2)
            if ($valLen -gt 65535) {
                throw ("Value too long ({0} chars) for key: {1}" -f $valLen, $keyText)
            }
            $bw.Write([uint16]$keyBytes.Length)
            $bw.Write($keyBytes)
            $bw.Write([uint16]$valLen)
            $bw.Write($valBytes)
        }
        $bw.Flush()
        $bytes = $ms.ToArray()
    } finally {
        $bw.Dispose()
        $ms.Dispose()
    }
    return ,$bytes
}

function Assert-TextsBinRoundTrip {
    <#
    .SYNOPSIS
        重序列化自检：逐字节比对原文件，任何不一致立即抛异常。
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][byte[]]$OriginalBytes,
        [Parameter(Mandatory = $true)][System.Collections.Specialized.OrderedDictionary]$Table
    )

    $rebuilt = Write-TextsBinBytes -Table $Table
    if ($rebuilt.Length -ne $OriginalBytes.Length) {
        throw ("Round-trip size mismatch: original {0} bytes, re-serialised {1} bytes." -f $OriginalBytes.Length, $rebuilt.Length)
    }
    for ($i = 0; $i -lt $rebuilt.Length; $i++) {
        if ($rebuilt[$i] -ne $OriginalBytes[$i]) {
            throw ("Round-trip byte mismatch at offset 0x{0:X}: original 0x{1:X2}, re-serialised 0x{2:X2}." -f $i, [int]$OriginalBytes[$i], [int]$rebuilt[$i])
        }
    }
    return $true
}

function Update-TextsBinLooseFile {
    <#
    .SYNOPSIS
        更新散装（未打包）common_texts_all.bin。
    .DESCRIPTION
        读取 -> 解析 -> RoundTrip 自检 -> Upsert/Remove -> 写临时文件 -> 重读校验
        -> 原子替换。无变化时直接返回 @{ Changed = $false }。
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][ValidateSet("Upsert", "Remove")][string]$Mode,
        [Parameter()][System.Collections.Specialized.OrderedDictionary]$Entries,
        [Parameter()][string[]]$KeysToRemove,
        [string]$BackupSuffix = ".backup-hfblades"
    )

    if (-not (Test-Path -LiteralPath $FilePath)) {
        throw ("Loose texts file not found: {0}" -f $FilePath)
    }

    $bytes = [System.IO.File]::ReadAllBytes($FilePath)
    $table = Read-TextsBinBytes -Bytes $bytes
    Assert-TextsBinRoundTrip -OriginalBytes $bytes -Table $table | Out-Null

    $added = New-Object System.Collections.Generic.List[string]
    $updated = New-Object System.Collections.Generic.List[string]
    $removed = New-Object System.Collections.Generic.List[string]

    if ($Mode -eq "Upsert") {
        if ($null -eq $Entries) {
            throw "Mode 'Upsert' requires -Entries."
        }
        foreach ($key in @($Entries.Keys)) {
            $keyText = [string]$key
            $valText = [string]$Entries[$key]
            if ($table.Contains($keyText)) {
                if ([string]$table[$keyText] -cne $valText) {
                    $table[$keyText] = $valText
                    $updated.Add($keyText)
                }
            } else {
                $table.Add($keyText, $valText)
                $added.Add($keyText)
            }
        }
    } else {
        foreach ($key in @($KeysToRemove)) {
            $keyText = [string]$key
            if ($table.Contains($keyText)) {
                $table.Remove($keyText)
                $removed.Add($keyText)
            }
        }
    }

    if (($added.Count + $updated.Count + $removed.Count) -eq 0) {
        return @{ Changed = $false }
    }

    $backupPath = ""
    if ($Mode -eq "Upsert" -and -not [string]::IsNullOrEmpty($BackupSuffix)) {
        $backupPath = $FilePath + $BackupSuffix
        if (-not (Test-Path -LiteralPath $backupPath)) {
            [System.IO.File]::Copy($FilePath, $backupPath, $false)
        }
    }

    $tmpPath = $FilePath + ".tmp-hfblades"
    try {
        $newBytes = Write-TextsBinBytes -Table $table
        [System.IO.File]::WriteAllBytes($tmpPath, $newBytes)

        # 重读校验：解析必须通过，且目标键状态必须正确
        $checkBytes = [System.IO.File]::ReadAllBytes($tmpPath)
        $checkTable = Read-TextsBinBytes -Bytes $checkBytes
        if ($Mode -eq "Upsert") {
            foreach ($key in @($Entries.Keys)) {
                $keyText = [string]$key
                if (-not $checkTable.Contains($keyText)) {
                    throw ("Verification failed: key '{0}' missing from rewritten file {1}." -f $keyText, $FilePath)
                }
                if ([string]$checkTable[$keyText] -cne [string]$Entries[$key]) {
                    throw ("Verification failed: key '{0}' value mismatch in rewritten file {1}." -f $keyText, $FilePath)
                }
            }
        } else {
            foreach ($key in @($KeysToRemove)) {
                if ($checkTable.Contains([string]$key)) {
                    throw ("Verification failed: key '{0}' still present after removal in {1}." -f [string]$key, $FilePath)
                }
            }
        }

        Move-HfTbFileReplace -TempPath $tmpPath -TargetPath $FilePath | Out-Null
    } catch {
        if (Test-Path -LiteralPath $tmpPath) {
            try { [System.IO.File]::Delete($tmpPath) } catch { }
        }
        throw
    }

    return @{
        Changed = $true
        Added   = $added.ToArray()
        Updated = $updated.ToArray()
        Removed = $removed.ToArray()
        Backup  = $backupPath
    }
}

function Update-TextsBinInPak {
    <#
    .SYNOPSIS
        更新 .pak 内的 data/maps/common_texts_all.bin。
    .DESCRIPTION
        只读打开原 pak 查找文本条目（大小写不敏感，保留原 FullName）；
        不存在 -> @{ Skipped = $true; Changed = $false }；
        无变化 -> @{ Skipped = $false; Changed = $false }；
        有变化 -> 备份 -> 同目录写 .tmp-hfblades 新 ZIP（严格按原条目顺序复制，
        非文本条目保留原 FullName 与 CompressionLevel::Optimal）-> 重开校验
        -> 原子替换。
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$PakPath,
        [Parameter(Mandatory = $true)][ValidateSet("Upsert", "Remove")][string]$Mode,
        [Parameter()][System.Collections.Specialized.OrderedDictionary]$Entries,
        [Parameter()][string[]]$KeysToRemove,
        [string]$BackupSuffix = ".backup-hfblades"
    )

    if (-not (Test-Path -LiteralPath $PakPath)) {
        throw ("Pak not found: {0}" -f $PakPath)
    }

    $textNorm = "data/maps/common_texts_all.bin"
    $origCount = 0
    $origBytes = $null

    $archive = [System.IO.Compression.ZipFile]::OpenRead($PakPath)
    try {
        $origCount = $archive.Entries.Count
        $target = Find-HfTbZipEntry -Archive $archive -NormalizedName $textNorm
        if ($null -eq $target) {
            return @{ Skipped = $true; Changed = $false }
        }
        $origBytes = Read-HfTbZipEntryBytes -Entry $target
    } finally {
        $archive.Dispose()
    }

    $table = Read-TextsBinBytes -Bytes $origBytes
    Assert-TextsBinRoundTrip -OriginalBytes $origBytes -Table $table | Out-Null

    $added = New-Object System.Collections.Generic.List[string]
    $updated = New-Object System.Collections.Generic.List[string]
    $removed = New-Object System.Collections.Generic.List[string]

    if ($Mode -eq "Upsert") {
        if ($null -eq $Entries) {
            throw "Mode 'Upsert' requires -Entries."
        }
        foreach ($key in @($Entries.Keys)) {
            $keyText = [string]$key
            $valText = [string]$Entries[$key]
            if ($table.Contains($keyText)) {
                if ([string]$table[$keyText] -cne $valText) {
                    $table[$keyText] = $valText
                    $updated.Add($keyText)
                }
            } else {
                $table.Add($keyText, $valText)
                $added.Add($keyText)
            }
        }
    } else {
        foreach ($key in @($KeysToRemove)) {
            $keyText = [string]$key
            if ($table.Contains($keyText)) {
                $table.Remove($keyText)
                $removed.Add($keyText)
            }
        }
    }

    if (($added.Count + $updated.Count + $removed.Count) -eq 0) {
        return @{ Skipped = $false; Changed = $false }
    }

    $backupPath = ""
    if ($Mode -eq "Upsert" -and -not [string]::IsNullOrEmpty($BackupSuffix)) {
        $backupPath = $PakPath + $BackupSuffix
        if (-not (Test-Path -LiteralPath $backupPath)) {
            [System.IO.File]::Copy($PakPath, $backupPath, $false)
        }
    }

    $tmpPath = $PakPath + ".tmp-hfblades"
    try {
        $newBytes = Write-TextsBinBytes -Table $table
        Write-HfTbPakCopy -SourcePak $PakPath -TargetPak $tmpPath -OverrideNormalizedName $textNorm -OverrideBytes $newBytes

        # 重开临时 pak 校验：条目总数一致 + 文本条目可解析 + 目标键状态正确
        $verify = [System.IO.Compression.ZipFile]::OpenRead($tmpPath)
        try {
            if ($verify.Entries.Count -ne $origCount) {
                throw ("Verification failed: rewritten pak has {0} entries, original had {1}." -f $verify.Entries.Count, $origCount)
            }
            $vEntry = Find-HfTbZipEntry -Archive $verify -NormalizedName $textNorm
            if ($null -eq $vEntry) {
                throw ("Verification failed: text entry missing from rewritten pak {0}." -f $PakPath)
            }
            $vBytes = Read-HfTbZipEntryBytes -Entry $vEntry
            $vTable = Read-TextsBinBytes -Bytes $vBytes
            if ($Mode -eq "Upsert") {
                foreach ($key in @($Entries.Keys)) {
                    $keyText = [string]$key
                    if (-not $vTable.Contains($keyText)) {
                        throw ("Verification failed: key '{0}' missing from rewritten pak {1}." -f $keyText, $PakPath)
                    }
                    if ([string]$vTable[$keyText] -cne [string]$Entries[$key]) {
                        throw ("Verification failed: key '{0}' value mismatch in rewritten pak {1}." -f $keyText, $PakPath)
                    }
                }
            } else {
                foreach ($key in @($KeysToRemove)) {
                    if ($vTable.Contains([string]$key)) {
                        throw ("Verification failed: key '{0}' still present after removal in {1}." -f [string]$key, $PakPath)
                    }
                }
            }
        } finally {
            $verify.Dispose()
        }

        Move-HfTbFileReplace -TempPath $tmpPath -TargetPath $PakPath | Out-Null
    } catch {
        if (Test-Path -LiteralPath $tmpPath) {
            try { [System.IO.File]::Delete($tmpPath) } catch { }
        }
        throw
    }

    return @{
        Skipped = $false
        Changed = $true
        Added   = $added.ToArray()
        Updated = $updated.ToArray()
        Removed = $removed.ToArray()
        Backup  = $backupPath
    }
}

function Remove-EntryFromPak {
    <#
    .SYNOPSIS
        从 .pak 中剔除指定条目（例如旧版遗留在 DW\Data3.pak 的
        data/maps/common_texts_all.bin）。
    .DESCRIPTION
        条目不存在 -> @{ Changed = $false }；
        存在 -> 备份 -> 按原条目顺序重写（剔除该条目）-> 原子替换。
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$PakPath,
        [Parameter(Mandatory = $true)][string]$EntryName,
        [string]$BackupSuffix = ".backup-hfblades"
    )

    if (-not (Test-Path -LiteralPath $PakPath)) {
        return @{ Changed = $false }
    }

    $skipNorm = Get-HfTbNormalizedEntryName $EntryName
    $found = $false
    $archive = [System.IO.Compression.ZipFile]::OpenRead($PakPath)
    try {
        $target = Find-HfTbZipEntry -Archive $archive -NormalizedName $skipNorm
        if ($null -ne $target) { $found = $true }
    } finally {
        $archive.Dispose()
    }
    if (-not $found) {
        return @{ Changed = $false }
    }

    $backupPath = ""
    if (-not [string]::IsNullOrEmpty($BackupSuffix)) {
        $backupPath = $PakPath + $BackupSuffix
        if (-not (Test-Path -LiteralPath $backupPath)) {
            [System.IO.File]::Copy($PakPath, $backupPath, $false)
        }
    }

    $tmpPath = $PakPath + ".tmp-hfblades"
    try {
        Write-HfTbPakCopy -SourcePak $PakPath -TargetPak $tmpPath -SkipNormalizedName $skipNorm

        $verify = [System.IO.Compression.ZipFile]::OpenRead($tmpPath)
        try {
            $still = Find-HfTbZipEntry -Archive $verify -NormalizedName $skipNorm
            if ($null -ne $still) {
                throw ("Verification failed: entry '{0}' still present in rewritten pak {1}." -f $EntryName, $PakPath)
            }
        } finally {
            $verify.Dispose()
        }

        Move-HfTbFileReplace -TempPath $tmpPath -TargetPath $PakPath | Out-Null
    } catch {
        if (Test-Path -LiteralPath $tmpPath) {
            try { [System.IO.File]::Delete($tmpPath) } catch { }
        }
        throw
    }

    return @{ Changed = $true; Removed = $EntryName; Backup = $backupPath }
}

function Invoke-HfBladesTextPatch {
    <#
    .SYNOPSIS
        把高频刀的本地化词条注入游戏目录的语言包与散装文本表。
    .DESCRIPTION
        扫描 $GameRoot\DW\Data*.pak，仅处理匹配 ^Data[A-Za-z]{2}\.pak$ 的语言包
        （自动排除 Data0/1/2/3.pak 与 DataDLC*.pak）：
          * DataCn.pak / DataTw.pak -> 注入中文词条
          * 其余语言包（DataEn.pak / DataJp.pak ...）-> 注入英文词条兜底
        同时同步更新对应的散装文件 $GameRoot\DW\Data<Lang>\Data\Maps\common_texts_all.bin。
        返回路径均相对 $GameRoot。
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$GameRoot,
        [Parameter(Mandatory = $true)][string]$CnJsonPath,
        [Parameter(Mandatory = $true)][string]$EnJsonPath
    )

    $cnTable = Read-TextEntriesJson -JsonPath $CnJsonPath
    $enTable = Read-TextEntriesJson -JsonPath $EnJsonPath

    $patchedPaks = New-Object System.Collections.Generic.List[string]
    $patchedLoose = New-Object System.Collections.Generic.List[string]
    $skippedPaks = New-Object System.Collections.Generic.List[string]
    $errors = New-Object System.Collections.Generic.List[string]
    $keys = New-Object System.Collections.Generic.List[string]

    foreach ($key in @($cnTable.Keys)) {
        $keys.Add([string]$key) | Out-Null
    }
    foreach ($key in @($enTable.Keys)) {
        if (-not $keys.Contains([string]$key)) {
            $keys.Add([string]$key) | Out-Null
        }
    }

    $dwDir = Join-Path $GameRoot "DW"
    $langPaks = @()
    if (Test-Path -LiteralPath $dwDir) {
        $langPaks = @(Get-ChildItem -LiteralPath $dwDir -Filter "Data*.pak" -File -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -match '^Data[A-Za-z]{2}\.pak$' })
    }

    $langCodes = New-Object System.Collections.Generic.List[string]

    foreach ($pak in $langPaks) {
        $m = [regex]::Match($pak.Name, '^Data([A-Za-z]{2})\.pak$')
        if (-not $m.Success) { continue }
        $lang = $m.Groups[1].Value
        if (-not $langCodes.Contains($lang)) { $langCodes.Add($lang) | Out-Null }

        $isChinese = ($lang -eq "Cn" -or $lang -eq "Tw")
        $entries = $cnTable
        if (-not $isChinese) { $entries = $enTable }

        $rel = ConvertTo-HfTbRelativePath -BasePath $GameRoot -Path $pak.FullName
        try {
            $res = Update-TextsBinInPak -PakPath $pak.FullName -Mode "Upsert" -Entries $entries
            if ($res.Changed) {
                $patchedPaks.Add($rel) | Out-Null
            } elseif ($res.Skipped) {
                $skippedPaks.Add($rel) | Out-Null
            }
        } catch {
            $errors.Add(("{0}: {1}" -f $rel, $_.Exception.Message)) | Out-Null
        }
    }

    # 散装文件：同时覆盖“存在对应语言包”与“存在对应语言目录”两种来源
    if (Test-Path -LiteralPath $dwDir) {
        foreach ($dir in @(Get-ChildItem -LiteralPath $dwDir -Directory -ErrorAction SilentlyContinue)) {
            $m = [regex]::Match($dir.Name, '^Data([A-Za-z]{2})$')
            if (-not $m.Success) { continue }
            $lang = $m.Groups[1].Value
            if (-not $langCodes.Contains($lang)) { $langCodes.Add($lang) | Out-Null }
        }
    }

    foreach ($lang in @($langCodes)) {
        $isChinese = ($lang -eq "Cn" -or $lang -eq "Tw")
        $entries = $cnTable
        if (-not $isChinese) { $entries = $enTable }

        $mapsDir = Join-Path (Join-Path (Join-Path (Join-Path $GameRoot "DW") ("Data" + $lang)) "Data") "Maps"
        $loosePath = Join-Path $mapsDir "common_texts_all.bin"
        if (-not (Test-Path -LiteralPath $loosePath)) { continue }

        $rel = ConvertTo-HfTbRelativePath -BasePath $GameRoot -Path $loosePath
        try {
            $res = Update-TextsBinLooseFile -FilePath $loosePath -Mode "Upsert" -Entries $entries
            if ($res.Changed) {
                $patchedLoose.Add($rel) | Out-Null
            }
        } catch {
            $errors.Add(("{0}: {1}" -f $rel, $_.Exception.Message)) | Out-Null
        }
    }

    return @{
        PatchedPaks  = $patchedPaks.ToArray()
        PatchedLoose = $patchedLoose.ToArray()
        Keys         = $keys.ToArray()
        SkippedPaks  = $skippedPaks.ToArray()
        Errors       = $errors.ToArray()
    }
}

function Invoke-HfBladesTextUnpatch {
    <#
    .SYNOPSIS
        从游戏目录的语言包与散装文本表中精准移除高频刀词条。
    .DESCRIPTION
        合并 manifest 记录与当前 DW\Data[A-Za-z]{2}.pak 及其对应散装路径，
        逐个移除 $Keys，返回相对 $GameRoot 的路径列表。
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$GameRoot,
        [Parameter()][string[]]$Keys,
        [Parameter()][string[]]$ManifestPaks,
        [Parameter()][string[]]$ManifestLoose
    )

    $unpatchedPaks = New-Object System.Collections.Generic.List[string]
    $unpatchedLoose = New-Object System.Collections.Generic.List[string]
    $errors = New-Object System.Collections.Generic.List[string]

    $keyList = @()
    if ($null -ne $Keys) { $keyList = @($Keys) }
    if ($keyList.Count -eq 0) {
        return @{
            UnpatchedPaks  = @()
            UnpatchedLoose = @()
            Errors         = @()
        }
    }

    $pakPaths = New-Object System.Collections.Generic.List[string]
    $loosePaths = New-Object System.Collections.Generic.List[string]

    foreach ($p in @($ManifestPaks)) {
        if ([string]::IsNullOrWhiteSpace($p)) { continue }
        $full = Resolve-HfTbPath -BasePath $GameRoot -Path $p
        if (-not $pakPaths.Contains($full)) { $pakPaths.Add($full) | Out-Null }
    }
    foreach ($p in @($ManifestLoose)) {
        if ([string]::IsNullOrWhiteSpace($p)) { continue }
        $full = Resolve-HfTbPath -BasePath $GameRoot -Path $p
        if (-not $loosePaths.Contains($full)) { $loosePaths.Add($full) | Out-Null }
    }

    $dwDir = Join-Path $GameRoot "DW"
    $langCodes = New-Object System.Collections.Generic.List[string]
    if (Test-Path -LiteralPath $dwDir) {
        foreach ($pak in @(Get-ChildItem -LiteralPath $dwDir -Filter "Data*.pak" -File -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -match '^Data[A-Za-z]{2}\.pak$' })) {
            $m = [regex]::Match($pak.Name, '^Data([A-Za-z]{2})\.pak$')
            if (-not $m.Success) { continue }
            $lang = $m.Groups[1].Value
            if (-not $langCodes.Contains($lang)) { $langCodes.Add($lang) | Out-Null }
            if (-not $pakPaths.Contains($pak.FullName)) { $pakPaths.Add($pak.FullName) | Out-Null }
        }
    }

    foreach ($lang in @($langCodes)) {
        $mapsDir = Join-Path (Join-Path (Join-Path (Join-Path $GameRoot "DW") ("Data" + $lang)) "Data") "Maps"
        $loosePath = Join-Path $mapsDir "common_texts_all.bin"
        if (Test-Path -LiteralPath $loosePath) {
            if (-not $loosePaths.Contains($loosePath)) { $loosePaths.Add($loosePath) | Out-Null }
        }
    }

    foreach ($pakPath in @($pakPaths)) {
        if (-not (Test-Path -LiteralPath $pakPath)) { continue }
        $rel = ConvertTo-HfTbRelativePath -BasePath $GameRoot -Path $pakPath
        try {
            $res = Update-TextsBinInPak -PakPath $pakPath -Mode "Remove" -KeysToRemove $keyList
            if ($res.Changed) {
                $unpatchedPaks.Add($rel) | Out-Null
            }
        } catch {
            $errors.Add(("{0}: {1}" -f $rel, $_.Exception.Message)) | Out-Null
        }
    }

    foreach ($loosePath in @($loosePaths)) {
        if (-not (Test-Path -LiteralPath $loosePath)) { continue }
        $rel = ConvertTo-HfTbRelativePath -BasePath $GameRoot -Path $loosePath
        try {
            $res = Update-TextsBinLooseFile -FilePath $loosePath -Mode "Remove" -KeysToRemove $keyList
            if ($res.Changed) {
                $unpatchedLoose.Add($rel) | Out-Null
            }
        } catch {
            $errors.Add(("{0}: {1}" -f $rel, $_.Exception.Message)) | Out-Null
        }
    }

    return @{
        UnpatchedPaks  = $unpatchedPaks.ToArray()
        UnpatchedLoose = $unpatchedLoose.ToArray()
        Errors         = $errors.ToArray()
    }
}
