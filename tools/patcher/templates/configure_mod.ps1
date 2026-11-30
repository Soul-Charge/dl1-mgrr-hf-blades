param(
    [string]$GameRoot = "",
    [ValidateSet("", "cn", "en")]
    [string]$UiLang = "",
    [ValidateSet("", "Standard", "Easy", "Free")]
    [string]$RecipePreset = "",
    [double]$HfSpeed = -1,
    [double]$MuraSpeed = -1,
    [double]$BmSpeed = -1,
    [int]$BmCost = -1,
    [int]$IaiCost = -1,
    [int]$EnableF8 = -1,
    [switch]$ApplyAndExit
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ([string]::IsNullOrWhiteSpace($UiLang)) {
    $cult = [System.Globalization.CultureInfo]::CurrentUICulture.Name
    if ($cult -match '^zh') { $UiLang = "cn" } else { $UiLang = "en" }
}
$isEn = ($UiLang -eq "en")
$inv = [System.Globalization.CultureInfo]::InvariantCulture

function Msg([string]$cn, [string]$en) {
    if ($isEn) { return $en } else { return $cn }
}

function Clamp-Double([double]$v, [double]$lo, [double]$hi) {
    if ([double]::IsNaN($v) -or [double]::IsInfinity($v)) { return $lo }
    if ($v -lt $lo) { return $lo }
    if ($v -gt $hi) { return $hi }
    return [math]::Round($v, 2)
}

function Clamp-Int([int]$v, [int]$lo, [int]$hi) {
    if ($v -lt $lo) { return $lo }
    if ($v -gt $hi) { return $hi }
    return $v
}

$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$filesDir     = Join-Path $installerDir "files"

function Test-ValidDyingLightDir([string]$dir) {
    if ([string]::IsNullOrWhiteSpace($dir)) { return $false }
    return (Test-Path -LiteralPath (Join-Path $dir "DyingLightGame.exe"))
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

# ==================== Read / Write mgrr_blades.ini Safely ====================
function Read-ModIniConfig([string]$iniPath) {
    $cfg = @{
        HFBladeSpeedMul              = 1.00
        MurasamaSpeedMul             = 1.00
        AccelerateDraw               = 1
        FixVanillaSpeedGlitch        = 1
        HFBladeDamageMul             = 1.00
        MurasamaDamageMul            = 1.00
        HFBladeAbsorbedDmg           = 0.00
        MurasamaAbsorbedDmg          = 0.00
        MurasamaQualityMulGreen      = 1.10
        MurasamaQualityMulBlue       = 1.35
        MurasamaQualityMulViolet     = 1.45
        MurasamaQualityMulOrange     = 1.55
        MurasamaQualityMulPlatinum   = 1.60
        InfiniteDurability           = 1
        DisableUpgradeSlots          = 1
        BM_Enabled                   = 1
        BM_HotkeyVK                  = 88
        BM_BatteryCost               = 10
        BM_DurationSec               = 10.0
        BM_SpeedMul                  = 1.40
        BM_DamageMul                 = 1.20
        BM_IgnoreArmor               = 1
        BM_SlowMoScale               = 1.00
        BM_CompensateSpeed           = 1
        BM_SfxVolume                 = 0.75
        EnableOverlay                = 1
        EnableTuningMenu             = 0
        MenuHotkeyVK                 = 119
        ShowHudWhenHoldingBlade      = 1
        Iai_Enabled                  = 1
        Iai_BatteryCost              = 10
        Iai_Radius                   = 6.00
        Iai_DamageMul                = 2.20
        Iai_Force                    = 65.0
        Iai_UpLift                   = 0.00
        Iai_BurstSpeedMul            = 1.85
        Iai_ZanshinSpeedMul          = 0.55
    }
    if (-not (Test-Path -LiteralPath $iniPath)) { return $cfg }

    $sec = ""
    foreach ($rawLine in [System.IO.File]::ReadAllLines($iniPath, [System.Text.Encoding]::UTF8)) {
        $line = $rawLine.Trim()
        if ($line -eq "" -or $line.StartsWith(";") -or $line.StartsWith("#")) { continue }
        if ($line -match '^\[([^\]]+)\]$') {
            $sec = $Matches[1].Trim()
            continue
        }
        if ($line -match '^([^=]+)=(.*)$') {
            $k = $Matches[1].Trim()
            $v = $Matches[2].Trim()
            $dv = 0.0
            $iv = 0
            $okD = [double]::TryParse($v, [System.Globalization.NumberStyles]::Float, $inv, [ref]$dv)
            $okI = [int]::TryParse($v, [System.Globalization.NumberStyles]::Integer, $inv, [ref]$iv)
            switch ("$sec.$k") {
                "Speed.HFBladeSpeedMul"              { if ($okD) { $cfg.HFBladeSpeedMul = Clamp-Double $dv 0.50 2.20 } }
                "Speed.MurasamaSpeedMul"             { if ($okD) { $cfg.MurasamaSpeedMul = Clamp-Double $dv 0.50 2.20 } }
                "Speed.AccelerateDraw"               { if ($okI) { $cfg.AccelerateDraw = $iv } }
                "Speed.FixVanillaSpeedGlitch"        { if ($okI) { $cfg.FixVanillaSpeedGlitch = $iv } }
                "Damage.HFBladeDamageMul"            { if ($okD) { $cfg.HFBladeDamageMul = Clamp-Double $dv 0.10 10.0 } }
                "Damage.MurasamaDamageMul"           { if ($okD) { $cfg.MurasamaDamageMul = Clamp-Double $dv 0.10 10.0 } }
                "WeaponPanel.HFBladeAbsorbedDmg"     { if ($okD) { $cfg.HFBladeAbsorbedDmg = [math]::Max(0.0, $dv) } }
                "WeaponPanel.MurasamaAbsorbedDmg"    { if ($okD) { $cfg.MurasamaAbsorbedDmg = [math]::Max(0.0, $dv) } }
                "WeaponPanel.MurasamaQualityMulGreen"    { if ($okD) { $cfg.MurasamaQualityMulGreen = $dv } }
                "WeaponPanel.MurasamaQualityMulBlue"     { if ($okD) { $cfg.MurasamaQualityMulBlue = $dv } }
                "WeaponPanel.MurasamaQualityMulViolet"   { if ($okD) { $cfg.MurasamaQualityMulViolet = $dv } }
                "WeaponPanel.MurasamaQualityMulOrange"   { if ($okD) { $cfg.MurasamaQualityMulOrange = $dv } }
                "WeaponPanel.MurasamaQualityMulPlatinum" { if ($okD) { $cfg.MurasamaQualityMulPlatinum = $dv } }
                "Protection.InfiniteDurability"      { if ($okI) { $cfg.InfiniteDurability = $iv } }
                "Protection.DisableUpgradeSlots"     { if ($okI) { $cfg.DisableUpgradeSlots = $iv } }
                "BladeMode.Enabled"                  { if ($okI) { $cfg.BM_Enabled = $iv } }
                "BladeMode.HotkeyVK"                 { if ($okI) { $cfg.BM_HotkeyVK = $iv } }
                "BladeMode.BatteryCost"              { if ($okI) { $cfg.BM_BatteryCost = Clamp-Int $iv 0 99 } }
                "BladeMode.DurationSec"              { if ($okD) { $cfg.BM_DurationSec = Clamp-Double $dv 1.0 60.0 } }
                "BladeMode.SpeedMul"                 { if ($okD) { $cfg.BM_SpeedMul = Clamp-Double $dv 1.00 2.50 } }
                "BladeMode.DamageMul"                { if ($okD) { $cfg.BM_DamageMul = Clamp-Double $dv 0.50 10.0 } }
                "BladeMode.IgnoreArmor"              { if ($okI) { $cfg.BM_IgnoreArmor = $iv } }
                "BladeMode.SlowMoScale"              { if ($okD) { $cfg.BM_SlowMoScale = Clamp-Double $dv 0.20 1.00 } }
                "BladeMode.CompensateBladeSpeedInSlowMo" { if ($okI) { $cfg.BM_CompensateSpeed = $iv } }
                "BladeMode.SfxVolume"                { if ($okD) { $cfg.BM_SfxVolume = Clamp-Double $dv 0.00 1.00 } }
                "Overlay.EnableOverlay"              { if ($okI) { $cfg.EnableOverlay = $iv } }
                "Overlay.EnableTuningMenu"           { if ($okI) { $cfg.EnableTuningMenu = $iv } }
                "Overlay.MenuHotkeyVK"               { if ($okI) { $cfg.MenuHotkeyVK = $iv } }
                "Overlay.ShowHudWhenHoldingBlade"    { if ($okI) { $cfg.ShowHudWhenHoldingBlade = $iv } }
                "MurasamaIai.Enabled"                { if ($okI) { $cfg.Iai_Enabled = $iv } }
                "MurasamaIai.BatteryCost"            { if ($okI) { $cfg.Iai_BatteryCost = Clamp-Int $iv 0 99 } }
                "MurasamaIai.Radius"                 { if ($okD) { $cfg.Iai_Radius = $dv } }
                "MurasamaIai.DamageMul"              { if ($okD) { $cfg.Iai_DamageMul = $dv } }
                "MurasamaIai.Force"                  { if ($okD) { $cfg.Iai_Force = $dv } }
                "MurasamaIai.UpLift"                 { if ($okD) { $cfg.Iai_UpLift = $dv } }
                "MurasamaIai.BurstSpeedMul"          { if ($okD) { $cfg.Iai_BurstSpeedMul = $dv } }
                "MurasamaIai.ZanshinSpeedMul"        { if ($okD) { $cfg.Iai_ZanshinSpeedMul = $dv } }
            }
        }
    }
    return $cfg
}

function FmtF([double]$v, [string]$fmt = "0.00") {
    return $v.ToString($fmt, $inv)
}

function Write-ModIniConfig([string]$iniPath, [hashtable]$cfg) {
    $dir = Split-Path -Parent $iniPath
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }
    $lines = @(
        "; ============================================================",
        "; MGRR High-Frequency Blades - Native Plugin Configuration",
        "; Set EnableTuningMenu=1 below to allow opening the F8 tuning panel.",
        "; Press X in-game (while holding HF Blade/Murasama) for Blade Mode.",
        "; ============================================================",
        "",
        "[Speed]",
        ("HFBladeSpeedMul=" + (FmtF (Clamp-Double $cfg.HFBladeSpeedMul 0.50 2.20))),
        ("MurasamaSpeedMul=" + (FmtF (Clamp-Double $cfg.MurasamaSpeedMul 0.50 2.20))),
        ("AccelerateDraw=" + $cfg.AccelerateDraw),
        ("FixVanillaSpeedGlitch=" + $cfg.FixVanillaSpeedGlitch),
        "",
        "[Damage]",
        ("HFBladeDamageMul=" + (FmtF $cfg.HFBladeDamageMul)),
        ("MurasamaDamageMul=" + (FmtF $cfg.MurasamaDamageMul)),
        "",
        "[WeaponPanel]",
        "; Absorbed raw base damage (0.00 = use default .scr Damage)",
        ("HFBladeAbsorbedDmg=" + (FmtF $cfg.HFBladeAbsorbedDmg)),
        ("MurasamaAbsorbedDmg=" + (FmtF $cfg.MurasamaAbsorbedDmg)),
        "; Murasama Resonance extra panel multipliers by donor weapon quality (vanilla inventory_gen.scr)",
        ("MurasamaQualityMulGreen=" + (FmtF $cfg.MurasamaQualityMulGreen)),
        ("MurasamaQualityMulBlue=" + (FmtF $cfg.MurasamaQualityMulBlue)),
        ("MurasamaQualityMulViolet=" + (FmtF $cfg.MurasamaQualityMulViolet)),
        ("MurasamaQualityMulOrange=" + (FmtF $cfg.MurasamaQualityMulOrange)),
        ("MurasamaQualityMulPlatinum=" + (FmtF $cfg.MurasamaQualityMulPlatinum)),
        "",
        "[Protection]",
        ("InfiniteDurability=" + $cfg.InfiniteDurability),
        ("DisableUpgradeSlots=" + $cfg.DisableUpgradeSlots),
        "",
        "[BladeMode]",
        ("Enabled=" + $cfg.BM_Enabled),
        "; Virtual-Key code in decimal (88=X, 67=C, 86=V, 66=B, 84=T)",
        ("HotkeyVK=" + $cfg.BM_HotkeyVK),
        ("BatteryCost=" + (Clamp-Int $cfg.BM_BatteryCost 0 99)),
        ("DurationSec=" + (FmtF $cfg.BM_DurationSec "0.0")),
        ("SpeedMul=" + (FmtF (Clamp-Double $cfg.BM_SpeedMul 1.00 2.50))),
        ("DamageMul=" + (FmtF $cfg.BM_DamageMul)),
        ("IgnoreArmor=" + $cfg.BM_IgnoreArmor),
        "; 1.00 = no slow-mo (default), 0.50 = 50% world speed",
        ("SlowMoScale=" + (FmtF $cfg.BM_SlowMoScale)),
        ("CompensateBladeSpeedInSlowMo=" + $cfg.BM_CompensateSpeed),
        ("SfxVolume=" + (FmtF $cfg.BM_SfxVolume)),
        "",
        "[Overlay]",
        ("EnableOverlay=" + $cfg.EnableOverlay),
        "; 0 = F8 in-game tuning menu disabled (default), 1 = allow F8 tuning menu",
        ("EnableTuningMenu=" + $cfg.EnableTuningMenu),
        "; 119 = F8, 120 = F9",
        ("MenuHotkeyVK=" + $cfg.MenuHotkeyVK),
        ("ShowHudWhenHoldingBlade=" + $cfg.ShowHudWhenHoldingBlade),
        "",
        "[MurasamaIai]",
        ("Enabled=" + $cfg.Iai_Enabled),
        ("BatteryCost=" + (Clamp-Int $cfg.Iai_BatteryCost 0 99)),
        ("Radius=" + (FmtF $cfg.Iai_Radius)),
        ("DamageMul=" + (FmtF $cfg.Iai_DamageMul)),
        ("Force=" + (FmtF $cfg.Iai_Force "0.0")),
        ("UpLift=" + (FmtF $cfg.Iai_UpLift)),
        ("BurstSpeedMul=" + (FmtF $cfg.Iai_BurstSpeedMul)),
        ("ZanshinSpeedMul=" + (FmtF $cfg.Iai_ZanshinSpeedMul))
    )
    [System.IO.File]::WriteAllLines($iniPath, $lines, (New-Object System.Text.UTF8Encoding($false)))
}

# ==================== Safe Blueprint .pak Rebuilder ====================
$script:AnyMeleeBaseLines = @(
    '        BaseItem("Melee_ShortSword", "", "");',
    '        BaseItem("Melee_LongSword", "", "");',
    '        BaseItem("Melee_Khopesh", "", "");',
    '        BaseItem("Melee_Machete", "", "");',
    '        BaseItem("Melee_Knife", "", "");',
    '        BaseItem("Melee_ShortKnife", "", "");',
    '        BaseItem("Melee_ReedKnife", "", "");',
    '        BaseItem("Melee_Scythe", "", "");',
    '        BaseItem("Melee_Sickle", "", "");',
    '        BaseItem("Melee_Cleaver", "", "");',
    '        BaseItem("Melee_Handsaw", "", "");',
    '        BaseItem("Melee_TahirsWeapon", "", "");',
    '        BaseItem("Melee_RaisMachete", "", "");',
    '        BaseItem("Melee_ShortAxe", "", "");',
    '        BaseItem("Melee_AxeBig", "", "");',
    '        BaseItem("Melee_Hammer", "", "");',
    '        BaseItem("Melee_BigHammer", "", "");',
    '        BaseItem("Melee_Crowbar", "", "");',
    '        BaseItem("Melee_Wrench", "", "");',
    '        BaseItem("Melee_Pick", "", "");',
    '        BaseItem("Melee_Pickaxe", "", "");',
    '        BaseItem("Melee_Pipe", "", "");',
    '        BaseItem("Melee_Baseball", "", "");',
    '        BaseItem("Melee_Baton", "", "");',
    '        BaseItem("Melee_MilitaryShovel", "", "");',
    '        BaseItem("Melee_", "", "");'
)

function Get-RecipePresetValues([string]$presetName) {
    switch ($presetName) {
        "Easy" {
            return @{
                HF_Bat=10; HF_Elec=5;  HF_Cable=10; HF_Scrap=15; HF_Blade=5
                Mura_Base="AnyMelee"
                Mura_Bat=15; Mura_Elec=10; Mura_Cable=15; Mura_Scrap=15; Mura_Blade=10
                Res_Bat=2
            }
        }
        "Free" {
            return @{
                HF_Bat=0; HF_Elec=0; HF_Cable=0; HF_Scrap=1; HF_Blade=0
                Mura_Base="None"
                Mura_Bat=0; Mura_Elec=0; Mura_Cable=0; Mura_Scrap=1; Mura_Blade=0
                Res_Bat=0
            }
        }
        default {
            return @{
                HF_Bat=30; HF_Elec=10; HF_Cable=30; HF_Scrap=30; HF_Blade=10
                Mura_Base="Tahir"
                Mura_Bat=50; Mura_Elec=25; Mura_Cable=30; Mura_Scrap=30; Mura_Blade=20
                Res_Bat=5
            }
        }
    }
}

function Build-BlueprintScrBlock([hashtable]$rcp, [ref]$autoFallbackTriggered) {
    $autoFallbackTriggered.Value = $false

    # 1. Craftplan_MGR_HF_Blade (no BaseItem -> ensure at least 1 RequiredItem for CE6 UI safety)
    $hfReqs = New-Object System.Collections.Generic.List[string]
    if ($rcp.HF_Bat   -gt 0) { $hfReqs.Add(('        RequiredItem("Craft_Batteries", {0});'  -f (Clamp-Int $rcp.HF_Bat 1 999))) }
    if ($rcp.HF_Elec  -gt 0) { $hfReqs.Add(('        RequiredItem("Craft_Electronics", {0});' -f (Clamp-Int $rcp.HF_Elec 1 999))) }
    if ($rcp.HF_Cable -gt 0) { $hfReqs.Add(('        RequiredItem("Craft_PowerCable", {0});'  -f (Clamp-Int $rcp.HF_Cable 1 999))) }
    if ($rcp.HF_Scrap -gt 0) { $hfReqs.Add(('        RequiredItem("Craft_MetalScrap", {0});'  -f (Clamp-Int $rcp.HF_Scrap 1 999))) }
    if ($rcp.HF_Blade -gt 0) { $hfReqs.Add(('        RequiredItem("Craft_RazorBlade", {0});'  -f (Clamp-Int $rcp.HF_Blade 1 999))) }
    if ($hfReqs.Count -eq 0) {
        $hfReqs.Add('        RequiredItem("Craft_MetalScrap", 1);')
        $autoFallbackTriggered.Value = $true
    }

    # 2. Craftplan_MGR_HF_Murasama
    $muraBaseLines = New-Object System.Collections.Generic.List[string]
    $hasMuraBase = $false
    if ($rcp.Mura_Base -eq "Tahir") {
        $muraBaseLines.Add('        BaseItem("Melee_TahirsWeapon", "", "");')
        $hasMuraBase = $true
    } elseif ($rcp.Mura_Base -eq "AnyMelee") {
        foreach ($bl in $script:AnyMeleeBaseLines) { $muraBaseLines.Add($bl) }
        $hasMuraBase = $true
    }

    $muraReqs = New-Object System.Collections.Generic.List[string]
    if ($rcp.Mura_Bat   -gt 0) { $muraReqs.Add(('        RequiredItem("Craft_Batteries", {0});'  -f (Clamp-Int $rcp.Mura_Bat 1 999))) }
    if ($rcp.Mura_Elec  -gt 0) { $muraReqs.Add(('        RequiredItem("Craft_Electronics", {0});' -f (Clamp-Int $rcp.Mura_Elec 1 999))) }
    if ($rcp.Mura_Cable -gt 0) { $muraReqs.Add(('        RequiredItem("Craft_PowerCable", {0});'  -f (Clamp-Int $rcp.Mura_Cable 1 999))) }
    if ($rcp.Mura_Scrap -gt 0) { $muraReqs.Add(('        RequiredItem("Craft_MetalScrap", {0});'  -f (Clamp-Int $rcp.Mura_Scrap 1 999))) }
    if ($rcp.Mura_Blade -gt 0) { $muraReqs.Add(('        RequiredItem("Craft_RazorBlade", {0});'  -f (Clamp-Int $rcp.Mura_Blade 1 999))) }
    if ((-not $hasMuraBase) -and ($muraReqs.Count -eq 0)) {
        $muraReqs.Add('        RequiredItem("Craft_MetalScrap", 1);')
        $autoFallbackTriggered.Value = $true
    }

    $resBat = Clamp-Int $rcp.Res_Bat 0 999

    $out = New-Object System.Collections.Generic.List[string]
    $out.Add('    Item("Craftplan_MGR_HF_Blade", CategoryType_Collectable)')
    $out.Add('    {')
    $out.Add('        Name("&Craftplan_MGR_HF_Blade_N&");')
    $out.Add('        Description("&Craftplan_MGR_HF_Blade_D&");')
    $out.Add('        ItemType(ItemType_CraftPlan);')
    $out.Add('        Price(6400);')
    $out.Add('        Mesh("blueprint.msh");')
    $out.Add('        Skin("default");')
    foreach ($l in $hfReqs) { $out.Add($l) }
    $out.Add('        CraftedItem("MGR_HF_Blade", 1, 1);')
    $out.Add('        CraftplanType("Developer");')
    $out.Add('        Color(Color_Orange);')
    $out.Add('        OwnedAtStart();')
    $out.Add('        UniqueSaveID(12001);')
    $out.Add('        HudIcon("blueprint_a");')
    $out.Add('        GameVersion(33);')
    $out.Add('    }')
    $out.Add('')
    $out.Add('    Item("Craftplan_MGR_HF_Murasama", CategoryType_Collectable)')
    $out.Add('    {')
    $out.Add('        Name("&Craftplan_MGR_HF_Murasama_N&");')
    $out.Add('        Description("&Craftplan_MGR_HF_Murasama_D&");')
    $out.Add('        ItemType(ItemType_CraftPlan);')
    $out.Add('        Price(6400);')
    $out.Add('        Mesh("blueprint.msh");')
    $out.Add('        Skin("default");')
    foreach ($l in $muraBaseLines) { $out.Add($l) }
    foreach ($l in $muraReqs) { $out.Add($l) }
    if ($hasMuraBase) { $out.Add('        InheritBaseStats();') }
    $out.Add('        CraftedItem("MGR_HF_Murasama", 1, 1);')
    $out.Add('        CraftplanType("Developer");')
    $out.Add('        Color(Color_Platinum);')
    $out.Add('        OwnedAtStart();')
    $out.Add('        UniqueSaveID(12002);')
    $out.Add('        HudIcon("blueprint_a");')
    $out.Add('        GameVersion(33);')
    $out.Add('    }')
    $out.Add('')
    $out.Add('    Item("Craftplan_MGR_HF_Blade_Resonance", CategoryType_Collectable)')
    $out.Add('    {')
    $out.Add('        Name("&Craftplan_MGR_HF_Blade_Resonance_N&");')
    $out.Add('        Description("&Craftplan_MGR_HF_Blade_Resonance_D&");')
    $out.Add('        ItemType(ItemType_CraftPlan);')
    $out.Add('        Price(3200);')
    $out.Add('        Mesh("blueprint.msh");')
    $out.Add('        Skin("default");')
    foreach ($l in $script:AnyMeleeBaseLines) { $out.Add($l) }
    if ($resBat -gt 0) { $out.Add(('        RequiredItem("Craft_Batteries", {0});' -f $resBat)) }
    $out.Add('        CraftedItem("MGR_HF_Blade", 1, 1);')
    $out.Add('        CraftplanType("Developer");')
    $out.Add('        Color(Color_Orange);')
    $out.Add('        OwnedAtStart();')
    $out.Add('        UniqueSaveID(12003);')
    $out.Add('        HudIcon("blueprint_a");')
    $out.Add('        GameVersion(33);')
    $out.Add('    }')
    $out.Add('')
    $out.Add('    Item("Craftplan_MGR_HF_Murasama_Resonance", CategoryType_Collectable)')
    $out.Add('    {')
    $out.Add('        Name("&Craftplan_MGR_HF_Murasama_Resonance_N&");')
    $out.Add('        Description("&Craftplan_MGR_HF_Murasama_Resonance_D&");')
    $out.Add('        ItemType(ItemType_CraftPlan);')
    $out.Add('        Price(3200);')
    $out.Add('        Mesh("blueprint.msh");')
    $out.Add('        Skin("default");')
    foreach ($l in $script:AnyMeleeBaseLines) { $out.Add($l) }
    if ($resBat -gt 0) { $out.Add(('        RequiredItem("Craft_Batteries", {0});' -f $resBat)) }
    $out.Add('        CraftedItem("MGR_HF_Murasama", 1, 1);')
    $out.Add('        CraftplanType("Developer");')
    $out.Add('        Color(Color_Platinum);')
    $out.Add('        OwnedAtStart();')
    $out.Add('        UniqueSaveID(12004);')
    $out.Add('        HudIcon("blueprint_a");')
    $out.Add('        GameVersion(33);')
    $out.Add('    }')

    return ($out -join "`r`n")
}

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Update-PakWithRecipe([string]$srcPak, [string]$dstPak, [string]$newBlueprintBlock) {
    $entryMap = @{}
    $zr = [System.IO.Compression.ZipFile]::OpenRead($srcPak)
    try {
        foreach ($ent in $zr.Entries) {
            if ($ent.FullName.EndsWith("/")) { continue }
            $ms = New-Object System.IO.MemoryStream
            $es = $ent.Open()
            $es.CopyTo($ms)
            $es.Dispose()
            $entryMap[$ent.FullName] = $ms.ToArray()
            $ms.Dispose()
        }
    } finally {
        $zr.Dispose()
    }

    $scrKey = "data/scripts/inventory/inventory_special.scr"
    if (-not $entryMap.ContainsKey($scrKey)) {
        throw "Missing $scrKey inside $srcPak"
    }

    $enc = New-Object System.Text.UTF8Encoding($false)
    $scrText = $enc.GetString($entryMap[$scrKey])

    $startMarker = '    Item("Craftplan_MGR_HF_Blade", CategoryType_Collectable)'
    $endMarker   = '    // Save-compatibility hidden stubs'
    $sIdx = $scrText.IndexOf($startMarker)
    $eIdx = $scrText.IndexOf($endMarker)
    if ($sIdx -lt 0 -or $eIdx -le $sIdx) {
        throw "Could not locate Craftplan_MGR_HF_Blade markers in inventory_special.scr"
    }

    $updatedScr = $scrText.Substring(0, $sIdx) + $newBlueprintBlock + "`r`n`r`n" + $scrText.Substring($eIdx)
    $entryMap[$scrKey] = $enc.GetBytes($updatedScr)

    # Repack using temp directory + CreateFromDirectory or explicit file entries without data descriptors
    $tmpStage = Join-Path ([System.IO.Path]::GetTempPath()) ("hf_cfg_pak_" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $tmpStage | Out-Null
    $tmpZip = $dstPak + ".tmp-cfg"
    try {
        $sortedKeys = $entryMap.Keys | Sort-Object
        foreach ($k in $sortedKeys) {
            $fullP = Join-Path $tmpStage ($k -replace '/', '\')
            $parentD = Split-Path -Parent $fullP
            if (-not (Test-Path -LiteralPath $parentD)) {
                New-Item -ItemType Directory -Force -Path $parentD | Out-Null
            }
            [System.IO.File]::WriteAllBytes($fullP, $entryMap[$k])
        }
        if (Test-Path -LiteralPath $tmpZip) {
            [System.IO.File]::WriteAllBytes($tmpZip, @())
        }
        $fsOut = [System.IO.File]::Create($tmpZip)
        $zw = New-Object System.IO.Compression.ZipArchive($fsOut, [System.IO.Compression.ZipArchiveMode]::Create, $false)
        try {
            foreach ($k in $sortedKeys) {
                $fullP = Join-Path $tmpStage ($k -replace '/', '\')
                [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zw, $fullP, $k, [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
            }
        } finally {
            $zw.Dispose()
            $fsOut.Dispose()
        }
        [System.IO.File]::Copy($tmpZip, $dstPak, $true)
    } finally {
        # Clean pure transient temp staging generated in this call
        if (Test-Path -LiteralPath $tmpZip) { [System.IO.File]::Delete($tmpZip) }
        if (Test-Path -LiteralPath $tmpStage) { [System.IO.Directory]::Delete($tmpStage, $true) }
    }
}

function Parse-CurrentRecipeFromPak([string]$pakPath) {
    $def = Get-RecipePresetValues "Standard"
    if (-not (Test-Path -LiteralPath $pakPath)) { return $def }
    try {
        $zr = [System.IO.Compression.ZipFile]::OpenRead($pakPath)
        try {
            $ent = $zr.GetEntry("data/scripts/inventory/inventory_special.scr")
            if (-not $ent) { return $def }
            $sr = New-Object System.IO.StreamReader($ent.Open(), [System.Text.Encoding]::UTF8)
            $txt = $sr.ReadToEnd()
            $sr.Dispose()
        } finally {
            $zr.Dispose()
        }

        function Extract-Block([string]$src, [string]$itemHeader) {
            $i = $src.IndexOf($itemHeader)
            if ($i -lt 0) { return "" }
            $end = $src.IndexOf("`n    }", $i)
            if ($end -lt 0) { return "" }
            return $src.Substring($i, $end - $i + 6)
        }
        function Get-Req([string]$blk, [string]$mat) {
            if ($blk -match ('RequiredItem\("' + [regex]::Escape($mat) + '",\s*(\d+)\)')) {
                return [int]$Matches[1]
            }
            return 0
        }

        $b1 = Extract-Block $txt 'Item("Craftplan_MGR_HF_Blade",'
        if ($b1) {
            $def.HF_Bat   = Get-Req $b1 "Craft_Batteries"
            $def.HF_Elec  = Get-Req $b1 "Craft_Electronics"
            $def.HF_Cable = Get-Req $b1 "Craft_PowerCable"
            $def.HF_Scrap = Get-Req $b1 "Craft_MetalScrap"
            $def.HF_Blade = Get-Req $b1 "Craft_RazorBlade"
        }
        $b2 = Extract-Block $txt 'Item("Craftplan_MGR_HF_Murasama",'
        if ($b2) {
            $def.Mura_Bat   = Get-Req $b2 "Craft_Batteries"
            $def.Mura_Elec  = Get-Req $b2 "Craft_Electronics"
            $def.Mura_Cable = Get-Req $b2 "Craft_PowerCable"
            $def.Mura_Scrap = Get-Req $b2 "Craft_MetalScrap"
            $def.Mura_Blade = Get-Req $b2 "Craft_RazorBlade"
            if ($b2 -match 'BaseItem\("Melee_ShortSword"') {
                $def.Mura_Base = "AnyMelee"
            } elseif ($b2 -match 'BaseItem\("Melee_TahirsWeapon"') {
                $def.Mura_Base = "Tahir"
            } else {
                $def.Mura_Base = "None"
            }
        }
        $b3 = Extract-Block $txt 'Item("Craftplan_MGR_HF_Blade_Resonance",'
        if ($b3) {
            $def.Res_Bat = Get-Req $b3 "Craft_Batteries"
        }
    } catch {}
    return $def
}

function Apply-AllSettings([string]$rootDir, [hashtable]$iniCfg, [hashtable]$rcpCfg) {
    if (-not (Test-ValidDyingLightDir $rootDir)) {
        throw (Msg "无效的游戏目录: $rootDir" "Invalid Dying Light directory: $rootDir")
    }
    $modSub = Join-Path $rootDir "mods\MGRR_HF_Blades"
    $iniFile = Join-Path $modSub "mgrr_blades.ini"
    Write-ModIniConfig $iniFile $iniCfg

    $fb = $false
    $bpBlock = Build-BlueprintScrBlock $rcpCfg ([ref]$fb)

    $dlmmIni = Join-Path $rootDir "mods\mods.ini"
    $pakUpdated = $false
    $pakLocked  = $false

    try {
        if (Test-Path -LiteralPath $dlmmIni) {
            $dstPak = Join-Path $modSub "MGRR_HF_Blades.pak"
            $srcPak = Join-Path $filesDir "MGRR_HF_Blades.pak"
            if (-not (Test-Path -LiteralPath $srcPak)) { $srcPak = $dstPak }
            if (Test-Path -LiteralPath $srcPak) {
                Update-PakWithRecipe $srcPak $dstPak $bpBlock
                $pakUpdated = $true
            }
        } else {
            $dstData3 = Join-Path $rootDir "DW\Data3.pak"
            $lang = "cn"
            $mf = Join-Path $modSub "install_manifest.json"
            if (Test-Path -LiteralPath $mf) {
                $mtxt = Get-Content -LiteralPath $mf -Raw -ErrorAction SilentlyContinue
                if ($mtxt -match '"lang"\s*:\s*"en"') { $lang = "en" }
            } elseif ($isEn) {
                $lang = "en"
            }
            $srcData3 = Join-Path $filesDir "Data3_$lang.pak"
            if (-not (Test-Path -LiteralPath $srcData3)) { $srcData3 = $dstData3 }
            if (Test-Path -LiteralPath $srcData3) {
                Update-PakWithRecipe $srcData3 $dstData3 $bpBlock
                $pakUpdated = $true
            }
        }
    } catch {
        if (Get-Process -Name "DyingLightGame" -ErrorAction SilentlyContinue) {
            $pakLocked = $true
        } else {
            throw
        }
    }

    # Save recipe snapshot for reference
    $rcpSnap = Join-Path $modSub "recipe_config.json"
    $snapJson = "{`n  `"Mura_Base`": `"$($rcpCfg.Mura_Base)`",`n  `"HF`": [$($rcpCfg.HF_Bat), $($rcpCfg.HF_Elec), $($rcpCfg.HF_Cable), $($rcpCfg.HF_Scrap), $($rcpCfg.HF_Blade)],`n  `"Mura`": [$($rcpCfg.Mura_Bat), $($rcpCfg.Mura_Elec), $($rcpCfg.Mura_Cable), $($rcpCfg.Mura_Scrap), $($rcpCfg.Mura_Blade)],`n  `"Res_Bat`": $($rcpCfg.Res_Bat)`n}`n"
    [System.IO.File]::WriteAllText($rcpSnap, $snapJson, (New-Object System.Text.UTF8Encoding($false)))

    return @{
        IniSaved        = $true
        PakUpdated      = $pakUpdated
        PakLockedByGame = $pakLocked
        AutoFallback    = $fb
    }
}

# ==================== CLI Non-Interactive Mode ====================
$initRoot = if (-not [string]::IsNullOrWhiteSpace($GameRoot)) { $GameRoot.Trim('"').Trim() } else { Find-DyingLightRoot }

if ($ApplyAndExit) {
    if (-not (Test-ValidDyingLightDir $initRoot)) {
        Write-Host (Msg "[错误] 未找到有效的游戏目录，请传入 -GameRoot。" "[ERROR] Valid game directory not found. Pass -GameRoot.") -ForegroundColor Red
        exit 1
    }
    $iniPath = Join-Path $initRoot "mods\MGRR_HF_Blades\mgrr_blades.ini"
    $curIni = Read-ModIniConfig $iniPath
    if ($HfSpeed   -ge 0) { $curIni.HFBladeSpeedMul  = Clamp-Double $HfSpeed 0.50 2.20 }
    if ($MuraSpeed -ge 0) { $curIni.MurasamaSpeedMul = Clamp-Double $MuraSpeed 0.50 2.20 }
    if ($BmSpeed   -ge 0) { $curIni.BM_SpeedMul      = Clamp-Double $BmSpeed 1.00 2.50 }
    if ($BmCost    -ge 0) { $curIni.BM_BatteryCost   = Clamp-Int $BmCost 0 99 }
    if ($IaiCost   -ge 0) { $curIni.Iai_BatteryCost  = Clamp-Int $IaiCost 0 99 }
    if ($EnableF8  -ge 0) { $curIni.EnableTuningMenu = if ($EnableF8 -ne 0) { 1 } else { 0 } }

    $installedPak = Join-Path $initRoot "mods\MGRR_HF_Blades\MGRR_HF_Blades.pak"
    if (-not (Test-Path -LiteralPath $installedPak)) { $installedPak = Join-Path $initRoot "DW\Data3.pak" }
    $curRcp = if (-not [string]::IsNullOrWhiteSpace($RecipePreset)) {
        Get-RecipePresetValues $RecipePreset
    } else {
        Parse-CurrentRecipeFromPak $installedPak
    }

    $res = Apply-AllSettings $initRoot $curIni $curRcp
    Write-Host (Msg "[OK] 配置已应用到: $initRoot" "[OK] Settings applied to: $initRoot") -ForegroundColor Green
    Write-Host ("     HFSpeed={0}x MuraSpeed={1}x BMSpeed={2}x BMCost={3} IaiCost={4} MuraBase={5}" -f `
        (FmtF $curIni.HFBladeSpeedMul), (FmtF $curIni.MurasamaSpeedMul), (FmtF $curIni.BM_SpeedMul), `
        $curIni.BM_BatteryCost, $curIni.Iai_BatteryCost, $curRcp.Mura_Base)
    exit 0
}

# ==================== WinForms GUI Mode ====================
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$form = New-Object System.Windows.Forms.Form
$form.Text = Msg "DL1 x MGRR 高频刀模组 - 攻速与材料可视化配置器 (v0.1.1)" "DL1 x MGRR HF Blades - Speed & Crafting Configurator (v0.1.1)"
$form.Size = New-Object System.Drawing.Size(700, 650)
$form.StartPosition = "CenterScreen"
$form.FormBorderStyle = "FixedDialog"
$form.MaximizeBox = $false
$form.Font = New-Object System.Drawing.Font("Microsoft YaHei UI", 9)

function New-NumBox([int]$x, [int]$y, [int]$w, [decimal]$min, [decimal]$max, [decimal]$step, [int]$dec, [decimal]$val) {
    $n = New-Object System.Windows.Forms.NumericUpDown
    $n.Location = New-Object System.Drawing.Point($x, $y)
    $n.Size = New-Object System.Drawing.Size($w, 24)
    $n.DecimalPlaces = $dec
    $n.Minimum = $min
    $n.Maximum = $max
    $n.Increment = $step
    if ($val -lt $min) { $val = $min }
    if ($val -gt $max) { $val = $max }
    $n.Value = $val
    return $n
}

function New-Lbl([string]$text, [int]$x, [int]$y, [int]$w, [int]$h = 22) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text
    $l.Location = New-Object System.Drawing.Point($x, $y)
    $l.Size = New-Object System.Drawing.Size($w, $h)
    return $l
}

function New-Btn([string]$text, [int]$x, [int]$y, [int]$w, [int]$h = 28) {
    $b = New-Object System.Windows.Forms.Button
    $b.Text = $text
    $b.Location = New-Object System.Drawing.Point($x, $y)
    $b.Size = New-Object System.Drawing.Size($w, $h)
    return $b
}

# --- Group 0: Game Directory ---
$lblDir = New-Lbl (Msg "游戏根目录:" "Game Folder:") 16 16 85
$txtDir = New-Object System.Windows.Forms.TextBox
$txtDir.Location = New-Object System.Drawing.Point(102, 13)
$txtDir.Size = New-Object System.Drawing.Size(470, 24)
$txtDir.Text = $initRoot
$btnBrowse = New-Btn (Msg "浏览..." "Browse...") 580 11 90 27
$form.Controls.AddRange(@($lblDir, $txtDir, $btnBrowse))

# --- Group 1: Attack Speed ---
$grpSpd = New-Object System.Windows.Forms.GroupBox
$grpSpd.Text = Msg "1. 武器攻速调整 (安全区间 0.50x ~ 2.20x，总上限 <=3.00x | 游戏运行中保存也可 1.5 秒热生效)" "1. Attack Speed (Safe Clamped 0.50x - 2.20x, Total <=3.00x | Live Hot-Reloads In-Game!)"
$grpSpd.Location = New-Object System.Drawing.Point(16, 48)
$grpSpd.Size = New-Object System.Drawing.Size(654, 118)

$btnSpd1 = New-Btn (Msg "原版标准 (1.00x)" "Vanilla (1.00x)") 16 24 142 27
$btnSpd2 = New-Btn (Msg "轻快手感 (1.25x)" "Agile (1.25x)")   168 24 142 27
$btnSpd3 = New-Btn (Msg "疾风连斩 (1.50x)" "Swift (1.50x)")   320 24 142 27
$btnSpd4 = New-Btn (Msg "超频极速 (1.85x)" "Hyper (1.85x)")   472 24 162 27

$lblHfSpd   = New-Lbl (Msg "高频刀平时攻速:" "HF Blade Speed:")     16 68 118
$numHfSpd   = New-NumBox 136 65 72 0.50 2.20 0.05 2 1.00
$lblMuraSpd = New-Lbl (Msg "高频村雨平时攻速:" "Murasama Speed:")   226 68 126
$numMuraSpd = New-NumBox 354 65 72 0.50 2.20 0.05 2 1.00
$lblBmSpd   = New-Lbl (Msg "刀刃模式倍率:" "Blade Mode Mul:")       444 68 112
$numBmSpd   = New-NumBox 558 65 76 1.00 2.50 0.05 2 1.40

$lblSpdNote = New-Lbl (Msg "注: 村雨「居合拔刀斩」蓄力定帧与刀波时序已独立隔离保护，修改平时攻速不会破坏拔刀斩演出与判定。" "Note: Murasama Iai Quick-Draw timing is isolated & protected from extreme normal swing speeds.") 16 95 625 18
$lblSpdNote.ForeColor = [System.Drawing.Color]::DimGray
$grpSpd.Controls.AddRange(@($btnSpd1, $btnSpd2, $btnSpd3, $btnSpd4, $lblHfSpd, $numHfSpd, $lblMuraSpd, $numMuraSpd, $lblBmSpd, $numBmSpd, $lblSpdNote))
$form.Controls.Add($grpSpd)

# --- Group 2: Skill Battery Cost & F8 Menu ---
$grpBat = New-Object System.Windows.Forms.GroupBox
$grpBat.Text = Msg "2. 技能电池消耗与调参面板 (设为 0 = 免电池无限释放 | 游戏内实时热生效)" "2. Skill Battery Cost & F8 Panel (Set 0 = Free Unlimited | Live Hot-Reloads In-Game)"
$grpBat.Location = New-Object System.Drawing.Point(16, 174)
$grpBat.Size = New-Object System.Drawing.Size(654, 96)

$btnBatDef  = New-Btn (Msg "默认耗电 (10 / 10)" "Default Cost (10 / 10)") 16 24 175 27
$btnBatHalf = New-Btn (Msg "减半耗电 (5 / 5)"   "Half Cost (5 / 5)")      202 24 165 27
$btnBatFree = New-Btn (Msg "免电池无限用 (0 / 0)" "Zero Cost Free (0 / 0)") 378 24 195 27

$lblBmCost  = New-Lbl (Msg "X键刀刃模式耗电:" "Blade Mode [X] Cost:") 16 64 125
$numBmCost  = New-NumBox 142 61 65 0 99 1 0 10
$lblIaiCost = New-Lbl (Msg "村雨拔刀斩耗电:" "Murasama Iai Cost:")    222 64 118
$numIaiCost = New-NumBox 342 61 65 0 99 1 0 10

$chkF8 = New-Object System.Windows.Forms.CheckBox
$chkF8.Text = Msg "开启游戏内 F8 调参面板" "Enable F8 In-Game Menu"
$chkF8.Location = New-Object System.Drawing.Point(428, 62)
$chkF8.Size = New-Object System.Drawing.Size(215, 24)

$grpBat.Controls.AddRange(@($btnBatDef, $btnBatHalf, $btnBatFree, $lblBmCost, $numBmCost, $lblIaiCost, $numIaiCost, $chkF8))
$form.Controls.Add($grpBat)

# --- Group 3: Blueprint Crafting Recipes ---
$grpRcp = New-Object System.Windows.Forms.GroupBox
$grpRcp.Text = Msg "3. 蓝图锻造配方与材料数量 (修改后需重启游戏生效；数量填 0 表示不需要该材料)" "3. Blueprint Crafting Materials (Restart game after changing; 0 = material not needed)"
$grpRcp.Location = New-Object System.Drawing.Point(16, 278)
$grpRcp.Size = New-Object System.Drawing.Size(654, 248)

$btnRcpStd  = New-Btn (Msg "预设1: 标准原版配方 (默认)" "Preset 1: Standard (Default)")           16 24 198 28
$btnRcpEasy = New-Btn (Msg "预设2: 轻量配方 (无需塔希尔武器)" "Preset 2: Easy (Any Melee Donor)") 224 24 214 28
$btnRcpFree = New-Btn (Msg "预设3: 极简免肝 (仅1个金属零件)" "Preset 3: Free (1 Metal Part Only)") 448 24 190 28

$lblMuraBase = New-Lbl (Msg "高频村雨锻造底材要求:" "HF Murasama Base Weapon:") 16 66 155
$cmbMuraBase = New-Object System.Windows.Forms.ComboBox
$cmbMuraBase.DropDownStyle = "DropDownList"
$cmbMuraBase.Location = New-Object System.Drawing.Point(175, 63)
$cmbMuraBase.Size = New-Object System.Drawing.Size(275, 24)
[void]$cmbMuraBase.Items.Add((Msg "限定：塔希尔的武器 (默认)" "Tahir's Weapon Only (Default)"))
[void]$cmbMuraBase.Items.Add((Msg "通用：任意近战武器 (推荐老档)" "Any Melee Weapon (Inherits Stats)"))
[void]$cmbMuraBase.Items.Add((Msg "免底材：无需任何底材武器" "None (Materials Only, Base 1100 Dmg)"))
$cmbMuraBase.SelectedIndex = 0

$lblResBat = New-Lbl (Msg "共振同调蓝图耗电:" "Resonance Battery:") 465 66 118
$numResBat = New-NumBox 584 63 54 0 99 1 0 5

# Column headers for 5 materials
$hMat1 = New-Lbl (Msg "电池"     "Batteries")   155 102 82
$hMat2 = New-Lbl (Msg "电子元件" "Electronics") 250 102 88
$hMat3 = New-Lbl (Msg "电线"     "PowerCable")  345 102 82
$hMat4 = New-Lbl (Msg "金属零件" "MetalParts")  440 102 82
$hMat5 = New-Lbl (Msg "剃须刀片" "RazorBlade")  535 102 88

$lblRowHf = New-Lbl (Msg "高频刀锻造材料:" "HF Blade Recipe:") 16 130 132
$nHfBat   = New-NumBox 155 127 72 0 999 1 0 30
$nHfElec  = New-NumBox 250 127 72 0 999 1 0 10
$nHfCable = New-NumBox 345 127 72 0 999 1 0 30
$nHfScrap = New-NumBox 440 127 72 0 999 1 0 30
$nHfBlade = New-NumBox 535 127 72 0 999 1 0 10

$lblRowMu = New-Lbl (Msg "高频村雨锻造材料:" "HF Murasama Recipe:") 16 166 132
$nMuBat   = New-NumBox 155 163 72 0 999 1 0 50
$nMuElec  = New-NumBox 250 163 72 0 999 1 0 25
$nMuCable = New-NumBox 345 163 72 0 999 1 0 30
$nMuScrap = New-NumBox 440 163 72 0 999 1 0 30
$nMuBlade = New-NumBox 535 163 72 0 999 1 0 20

$lblRcpSafe = New-Lbl (Msg "稳定性保障: 直接生成标准脚本包 (零内存硬改风险)，且 100% 保留你已同调的武器面板伤害与存档兼容性。" "Stability Guard: Rebuilds clean .scr inside .pak (zero memory corruption risk) & preserves absorbed damage.") 16 206 625 32
$lblRcpSafe.ForeColor = [System.Drawing.Color]::DimGray

$grpRcp.Controls.AddRange(@(
    $btnRcpStd, $btnRcpEasy, $btnRcpFree,
    $lblMuraBase, $cmbMuraBase, $lblResBat, $numResBat,
    $hMat1, $hMat2, $hMat3, $hMat4, $hMat5,
    $lblRowHf, $nHfBat, $nHfElec, $nHfCable, $nHfScrap, $nHfBlade,
    $lblRowMu, $nMuBat, $nMuElec, $nMuCable, $nMuScrap, $nMuBlade,
    $lblRcpSafe
))
$form.Controls.Add($grpRcp)

# --- Status & Apply Button ---
$lblStatus = New-Lbl "" 18 536 650 24
$lblStatus.ForeColor = [System.Drawing.Color]::DarkGreen

$btnApply = New-Btn (Msg "保存并应用到游戏 (Save & Apply to Game)" "Save & Apply to Game") 150 564 260 38
$btnApply.BackColor = [System.Drawing.Color]::FromArgb(28, 130, 75)
$btnApply.ForeColor = [System.Drawing.Color]::White
$btnApply.FlatStyle = "Flat"
$btnApply.Font = New-Object System.Drawing.Font("Microsoft YaHei UI", 10, [System.Drawing.FontStyle]::Bold)

$btnClose = New-Btn (Msg "关闭" "Close") 426 564 110 38
$form.Controls.AddRange(@($lblStatus, $btnApply, $btnClose))

function Set-RecipeControls([hashtable]$r) {
    $nHfBat.Value   = $r.HF_Bat
    $nHfElec.Value  = $r.HF_Elec
    $nHfCable.Value = $r.HF_Cable
    $nHfScrap.Value = $r.HF_Scrap
    $nHfBlade.Value = $r.HF_Blade

    $nMuBat.Value   = $r.Mura_Bat
    $nMuElec.Value  = $r.Mura_Elec
    $nMuCable.Value = $r.Mura_Cable
    $nMuScrap.Value = $r.Mura_Scrap
    $nMuBlade.Value = $r.Mura_Blade

    $numResBat.Value = $r.Res_Bat
    if ($r.Mura_Base -eq "AnyMelee") { $cmbMuraBase.SelectedIndex = 1 }
    elseif ($r.Mura_Base -eq "None") { $cmbMuraBase.SelectedIndex = 2 }
    else { $cmbMuraBase.SelectedIndex = 0 }
}

function Load-FromGameDir([string]$dir) {
    if (-not (Test-ValidDyingLightDir $dir)) { return }
    $iniP = Join-Path $dir "mods\MGRR_HF_Blades\mgrr_blades.ini"
    $c = Read-ModIniConfig $iniP
    $numHfSpd.Value   = [decimal](Clamp-Double $c.HFBladeSpeedMul 0.50 2.20)
    $numMuraSpd.Value = [decimal](Clamp-Double $c.MurasamaSpeedMul 0.50 2.20)
    $numBmSpd.Value   = [decimal](Clamp-Double $c.BM_SpeedMul 1.00 2.50)
    $numBmCost.Value  = [decimal](Clamp-Int $c.BM_BatteryCost 0 99)
    $numIaiCost.Value = [decimal](Clamp-Int $c.Iai_BatteryCost 0 99)
    $chkF8.Checked    = ($c.EnableTuningMenu -ne 0)

    $pakP = Join-Path $dir "mods\MGRR_HF_Blades\MGRR_HF_Blades.pak"
    if (-not (Test-Path -LiteralPath $pakP)) { $pakP = Join-Path $dir "DW\Data3.pak" }
    $rcp = Parse-CurrentRecipeFromPak $pakP
    Set-RecipeControls $rcp

    $absInfo = if ($c.HFBladeAbsorbedDmg -gt 0 -or $c.MurasamaAbsorbedDmg -gt 0) {
        Msg ("已读取当前配置（保留已同调基础值: 高频刀=" + (FmtF $c.HFBladeAbsorbedDmg) + " / 村雨=" + (FmtF $c.MurasamaAbsorbedDmg) + "）") `
            ("Loaded current config (Preserving absorbed base dmg: HF=" + (FmtF $c.HFBladeAbsorbedDmg) + " / Mura=" + (FmtF $c.MurasamaAbsorbedDmg) + ")")
    } else {
        Msg "已读取游戏目录当前模组配置。" "Loaded current mod settings from game folder."
    }
    $lblStatus.ForeColor = [System.Drawing.Color]::DarkSlateGray
    $lblStatus.Text = $absInfo
}

# Wire up preset buttons
$btnSpd1.Add_Click({ $numHfSpd.Value = 1.00; $numMuraSpd.Value = 1.00; $numBmSpd.Value = 1.40 })
$btnSpd2.Add_Click({ $numHfSpd.Value = 1.25; $numMuraSpd.Value = 1.25; $numBmSpd.Value = 1.40 })
$btnSpd3.Add_Click({ $numHfSpd.Value = 1.50; $numMuraSpd.Value = 1.50; $numBmSpd.Value = 1.45 })
$btnSpd4.Add_Click({ $numHfSpd.Value = 1.85; $numMuraSpd.Value = 1.85; $numBmSpd.Value = 1.50 })

$btnBatDef.Add_Click({  $numBmCost.Value = 10; $numIaiCost.Value = 10 })
$btnBatHalf.Add_Click({ $numBmCost.Value = 5;  $numIaiCost.Value = 5  })
$btnBatFree.Add_Click({ $numBmCost.Value = 0;  $numIaiCost.Value = 0  })

$btnRcpStd.Add_Click({  Set-RecipeControls (Get-RecipePresetValues "Standard") })
$btnRcpEasy.Add_Click({ Set-RecipeControls (Get-RecipePresetValues "Easy") })
$btnRcpFree.Add_Click({ Set-RecipeControls (Get-RecipePresetValues "Free") })

$btnBrowse.Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = Msg "请选择《消逝的光芒》(含 DyingLightGame.exe) 的游戏根目录" "Select Dying Light folder (containing DyingLightGame.exe)"
    $dlg.ShowNewFolderButton = $false
    if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        $txtDir.Text = $dlg.SelectedPath
        Load-FromGameDir $dlg.SelectedPath
    }
})

$btnClose.Add_Click({ $form.Close() })

$btnApply.Add_Click({
    $root = $txtDir.Text.Trim('"').Trim()
    if (-not (Test-ValidDyingLightDir $root)) {
        [System.Windows.Forms.MessageBox]::Show(
            (Msg "所选目录无效（未找到 DyingLightGame.exe），请先点击「浏览...」选择正确的游戏根目录！" "Invalid game folder (DyingLightGame.exe not found). Please click Browse first!"),
            (Msg "目录错误" "Invalid Directory"),
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Warning
        ) | Out-Null
        return
    }
    $modCheck = Join-Path $root "avifil32.dll"
    if (-not (Test-Path -LiteralPath $modCheck)) {
        [System.Windows.Forms.MessageBox]::Show(
            (Msg "检测到尚未安装高频刀模组（缺少 avifil32.dll），请先双击运行 Install_Mod.bat 安装模组！" "HF Blades mod is not installed yet (missing avifil32.dll). Please run Install_Mod.bat first!"),
            (Msg "请先安装模组" "Mod Not Installed"),
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Warning
        ) | Out-Null
        return
    }

    try {
        $iniP = Join-Path $root "mods\MGRR_HF_Blades\mgrr_blades.ini"
        $curIni = Read-ModIniConfig $iniP
        $curIni.HFBladeSpeedMul  = [double]$numHfSpd.Value
        $curIni.MurasamaSpeedMul = [double]$numMuraSpd.Value
        $curIni.BM_SpeedMul      = [double]$numBmSpd.Value
        $curIni.BM_BatteryCost   = [int]$numBmCost.Value
        $curIni.Iai_BatteryCost  = [int]$numIaiCost.Value
        $curIni.EnableTuningMenu = if ($chkF8.Checked) { 1 } else { 0 }

        $baseMode = switch ($cmbMuraBase.SelectedIndex) {
            1 { "AnyMelee" }
            2 { "None" }
            default { "Tahir" }
        }
        $rcp = @{
            HF_Bat=[int]$nHfBat.Value; HF_Elec=[int]$nHfElec.Value; HF_Cable=[int]$nHfCable.Value; HF_Scrap=[int]$nHfScrap.Value; HF_Blade=[int]$nHfBlade.Value
            Mura_Base=$baseMode
            Mura_Bat=[int]$nMuBat.Value; Mura_Elec=[int]$nMuElec.Value; Mura_Cable=[int]$nMuCable.Value; Mura_Scrap=[int]$nMuScrap.Value; Mura_Blade=[int]$nMuBlade.Value
            Res_Bat=[int]$numResBat.Value
        }

        $res = Apply-AllSettings $root $curIni $rcp
        Load-FromGameDir $root

        if ($res.PakLockedByGame) {
            $lblStatus.ForeColor = [System.Drawing.Color]::DarkOrange
            $lblStatus.Text = Msg "攻速与耗电已实时生效！蓝图材料需退出游戏后重按一次保存。" "Speed & battery live-updated! Close game and click Save again to update blueprint pak."
            [System.Windows.Forms.MessageBox]::Show(
                (Msg "攻速与技能电池消耗已成功保存并将在 1.5 秒内在游戏内热重载生效！`n`n注意：由于游戏正在运行锁住了 .pak 文件，蓝图锻造材料配方需在退出游戏后再点一次【保存】方可更新。" "Attack speeds & battery costs saved and will hot-reload in-game within 1.5s!`n`nNote: Because DyingLightGame.exe is running and locks .pak files, close the game and click Save again if you changed blueprint crafting recipes."),
                (Msg "部分已实时生效" "Live Settings Applied"),
                [System.Windows.Forms.MessageBoxButtons]::OK,
                [System.Windows.Forms.MessageBoxIcon]::Information
            ) | Out-Null
        } else {
            $fbNote = if ($res.AutoFallback) {
                Msg "`n(注：无底材蓝图材料全为 0 时已自动保底设为 金属零件x1，防止合成 UI 异常)" "`n(Note: Material-only blueprint with all 0s auto-kept Metal Parts x1 for UI safety)"
            } else { "" }
            $lblStatus.ForeColor = [System.Drawing.Color]::Green
            $lblStatus.Text = Msg "保存成功！攻速/耗电进游戏即生效（若改了蓝图配方重进游戏生效）。" "Saved successfully! Speeds & battery costs active immediately."
            [System.Windows.Forms.MessageBox]::Show(
                ((Msg "已成功保存并应用到游戏！`n- 攻速与电池消耗：立即生效（游戏运行中 1.5 秒自动热重载）`n- 蓝图锻造配方：下次启动游戏即生效" "Successfully saved and applied to Dying Light!`n- Attack Speeds & Battery Costs: Active immediately (hot-reloads in 1.5s)`n- Blueprint Recipes: Active on next game launch") + $fbNote),
                (Msg "保存成功" "Applied Successfully"),
                [System.Windows.Forms.MessageBoxButtons]::OK,
                [System.Windows.Forms.MessageBoxIcon]::Information
            ) | Out-Null
        }
    } catch {
        [System.Windows.Forms.MessageBox]::Show(
            $_.Exception.Message,
            (Msg "保存失败" "Save Error"),
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Error
        ) | Out-Null
    }
})

if (Test-ValidDyingLightDir $initRoot) {
    Load-FromGameDir $initRoot
}

[void]$form.ShowDialog()
exit 0
