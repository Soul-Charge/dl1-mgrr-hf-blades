param(
    [Parameter(Mandatory=$true)][string[]]$Files,
    [string]$OutDir = '',
    [switch]$Json
)

# Dump the RP6L container headers of one or more files using the OFFICIAL
# RP6.dll (the .NET assembly shipped with the Dying-Light-ResourcePack-Tools).
# Nothing is written unless -OutDir is given (the extracted parts are written
# there).
#
#   pwsh -File rp6_reflect.ps1 -Files a.msh_obj,b.msh_obj
#   pwsh -File rp6_reflect.ps1 -Files a.msh_obj -Json

$ErrorActionPreference = 'Continue'
$rp6Dir = '<WORK_DIR>\temp\20261110-E-rpack\rp6tool'
if (-not (Test-Path -LiteralPath (Join-Path $rp6Dir 'RP6.dll'))) {
    Write-Error "RP6.dll not found under $rp6Dir"
    exit 2
}
$asm = [System.Reflection.Assembly]::LoadFrom((Join-Path $rp6Dir 'RP6.dll'))

$mainT = $asm.GetType('RP6.Format.ResourceDataPack.MainHeader')
$typeT = $asm.GetType('RP6.Format.ResourceDataPack.ResourceTypeHeader')
$entryT = $asm.GetType('RP6.Format.ResourceDataPack.ResourceEntryHeader')
$logT   = $asm.GetType('RP6.Format.ResourceDataPack.LogicalResourceEntryHeader')
$procT  = $asm.GetType('RP6.IO.Rp6Processor')

$SizeOfMethod = [System.Runtime.InteropServices.Marshal].GetMethod('SizeOf', [System.Reflection.BindingFlags]::Public -bor [System.Reflection.BindingFlags]::Static, $null, [type[]]@([System.Type]), $null)
$PtrToStruct = [System.Runtime.InteropServices.Marshal].GetMethod('PtrToStructure', [System.Reflection.BindingFlags]::Public -bor [System.Reflection.BindingFlags]::Static, $null, [type[]]@([System.IntPtr], [System.Type]), $null)

function Get-Size([System.Type]$t) { return $SizeOfMethod.Invoke($null, @($t)) }

function Read-Struct($br, $t) {
    $size = Get-Size $t
    $buf = New-Object byte[] $size
    [void]$br.Read($buf, 0, $size)
    $ptr = [System.Runtime.InteropServices.Marshal]::AllocHGlobal($size)
    try {
        [System.Runtime.InteropServices.Marshal]::Copy($buf, 0, $ptr, $size)
        return $PtrToStruct.Invoke($null, @($ptr, $t))
    } finally {
        [System.Runtime.InteropServices.Marshal]::FreeHGlobal($ptr)
    }
}

function Get-Name([byte[]]$names, [uint32]$ix) {
    $end = [int]$ix
    while ($end -lt $names.Length -and $names[$end] -ne 0) { $end++ }
    return [System.Text.Encoding]::ASCII.GetString($names, [int]$ix, $end - [int]$ix)
}

$results = @()

foreach ($file in $Files) {
    $fi = Get-Item -LiteralPath $file
    $fs = [System.IO.File]::OpenRead($file)
    $br = New-Object System.IO.BinaryReader($fs)
    try {
        $main = Read-Struct $br $mainT
        $nTypes = [int]$main.PhysResTypeCount
        $nPhys  = [int]$main.PhysResCount
        $nLog   = [int]$main.ResourceNamesCount

        $types = @()
        for ($i = 0; $i -lt $nTypes; $i++) { $types += ,(Read-Struct $br $typeT) }
        $entries = @()
        for ($i = 0; $i -lt $nPhys; $i++) { $entries += ,(Read-Struct $br $entryT) }
        $logicals = @()
        for ($i = 0; $i -lt $nLog; $i++) { $logicals += ,(Read-Struct $br $logT) }
        $nameIdx = @()
        for ($i = 0; $i -lt $nLog; $i++) { $nameIdx += ,($br.ReadUInt32()) }
        $names = New-Object byte[] ([int]$main.ResourceNamesBlockSize)
        [void]$br.Read($names, 0, $names.Length)
        $headerEnd = $fs.Position
    } finally {
        $br.Dispose(); $fs.Dispose()
    }

    $typeRows = @()
    for ($i = 0; $i -lt $nTypes; $i++) {
        $o = $types[$i]
        $typeRows += [ordered]@{
            index = $i
            bitfields = [int64]$o.Bitfields
            typeId = [int]($o.Bitfields -band 0xFF)
            dataFileOffset = [int64]$o.DataFileOffset
            dataByteSize = [int64]$o.DataByteSize
            compressedByteSize = [int64]$o.CompressedByteSize
            resourceCount = [int64]$o.ResourceCount
        }
    }
    $entryRows = @()
    for ($i = 0; $i -lt $nPhys; $i++) {
        $o = $entries[$i]
        $entryRows += [ordered]@{
            index = $i
            bitfields = [int64]$o.Bitfields
            sectionIndex = [int]($o.Bitfields -band 0xFF)
            dataOffset = [int64]$o.DataOffset
            dataByteSize = [int64]$o.DataByteSize
            compressedByteSize = [int]$o.CompressedByteSize
            referencedResource = [int]$o.ReferencedResource
        }
    }
    $logicalRows = @()
    for ($i = 0; $i -lt $nLog; $i++) {
        $o = $logicals[$i]
        $logicalRows += [ordered]@{
            index = $i
            bitfields = [int64]$o.Bitfields
            typeId = [int](($o.Bitfields -shr 16) -band 0xFF)
            entryCount = [int]($o.Bitfields -band 0xFF)
            firstNameIndex = [int64]$o.FirstNameIndex
            firstResource = [int64]$o.FirstResource
            name = Get-Name $names $nameIdx[$i]
        }
    }

    $parts = @()
    if ($OutDir -ne '') {
        if (-not (Test-Path -LiteralPath $OutDir)) { New-Item -ItemType Directory -Force -Path $OutDir | Out-Null }
        $fs2 = [System.IO.File]::OpenRead($file)
        try {
            $proc = [Activator]::CreateInstance($procT, @($fs2))
            $resources = $proc.Process($OutDir)
            foreach ($r in $resources) {
                for ($p = 0; $p -lt $r.Parts.Count; $p++) {
                    $bytes = $r.Parts[$p]
                    $ms = New-Object System.IO.MemoryStream(,$bytes)
                    $h = (Get-FileHash -InputStream $ms -Algorithm SHA256).Hash
                    $ms.Dispose()
                    $parts += [ordered]@{
                        logical = $r.LogicalIndex
                        name = $r.BaseName
                        typeId = $r.FileType
                        part = $p
                        length = $bytes.Length
                        sha256 = $h
                    }
                }
            }
        } catch {
            $parts += [ordered]@{ error = $_.Exception.Message }
        } finally {
            $fs2.Dispose()
        }
    }

    $results += [ordered]@{
        file = $file
        size = $fi.Length
        sha256 = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
        main = [ordered]@{
            magic = [System.Text.Encoding]::ASCII.GetString($main.Magic)
            version = [int64]$main.Version
            flags = [int64]$main.Flags
            physResCount = [int64]$main.PhysResCount
            physResTypeCount = [int64]$main.PhysResTypeCount
            resourceNamesCount = [int64]$main.ResourceNamesCount
            resourceNamesBlockSize = [int64]$main.ResourceNamesBlockSize
            logResCount = [int64]$main.LogResCount
            sectorAlignment = [int64]$main.SectorAlignment
        }
        headerEnd = [int64]$headerEnd
        types = $typeRows
        entries = $entryRows
        logicals = $logicalRows
        namesBlock = [System.Text.Encoding]::ASCII.GetString($names)
        parts = $parts
    }
}

if ($Json) {
    ($results | ConvertTo-Json -Depth 8)
} else {
    foreach ($r in $results) {
        Write-Output ("#################### {0}" -f $r.file)
        Write-Output ("  size={0}  sha256={1}" -f $r.size, $r.sha256)
        Write-Output ("  MainHeader: Magic={0} Version={1} Flags=0x{2:X8} PhysResCount={3} PhysResTypeCount={4} ResourceNamesCount={5} ResourceNamesBlockSize={6} LogResCount={7} SectorAlignment={8}" -f $r.main.magic, $r.main.version, $r.main.flags, $r.main.physResCount, $r.main.physResTypeCount, $r.main.resourceNamesCount, $r.main.resourceNamesBlockSize, $r.main.logResCount, $r.main.sectorAlignment)
        foreach ($t in $r.types) {
            Write-Output ("    type[{0}] Bitfields=0x{1:X8} type=0x{2:X2} DataFileOffset=0x{3:X} DataByteSize={4} CompressedByteSize={5} ResourceCount=0x{6:X8}" -f $t.index, $t.bitfields, $t.typeId, $t.dataFileOffset, $t.dataByteSize, $t.compressedByteSize, $t.resourceCount)
        }
        foreach ($e in $r.entries) {
            Write-Output ("    entry[{0}] Bitfields=0x{1:X8} section={2} DataOffset=0x{3:X} DataByteSize={4} CompressedByteSize={5} ReferencedResource={6}" -f $e.index, $e.bitfields, $e.sectionIndex, $e.dataOffset, $e.dataByteSize, $e.compressedByteSize, $e.referencedResource)
        }
        foreach ($l in $r.logicals) {
            Write-Output ("    logical[{0}] Bitfields=0x{1:X8} type={2} count={3} FirstNameIndex={4} FirstResource={5} name='{6}'" -f $l.index, $l.bitfields, $l.typeId, $l.entryCount, $l.firstNameIndex, $l.firstResource, $l.name)
        }
        foreach ($p in $r.parts) {
            if ($p.error) { Write-Output ("    processor error: {0}" -f $p.error) }
            else { Write-Output ("    part logical={0} '{1}' type={2} [{3}] len={4} sha256={5}" -f $p.logical, $p.name, $p.typeId, $p.part, $p.length, $p.sha256) }
        }
    }
}
