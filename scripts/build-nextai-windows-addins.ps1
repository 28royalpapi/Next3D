[CmdletBinding()]
param(
    [string[]]$AutoCADYears = @(),
    [string[]]$RevitYears = @(),
    [ValidateSet("net8", "net10")][string]$AutoCAD2025Runtime,
    [ValidateSet("net8", "net10")][string]$AutoCAD2026Runtime,
    [ValidateSet("net8", "net10")][string]$Revit2025Runtime,
    [ValidateSet("net8", "net10")][string]$Revit2026Runtime,
    [string[]]$AutoCADInstallOverrides = @(),
    [string[]]$RevitInstallOverrides = @(),
    [string]$OutputDirectory = "dist/NextAI-Windows",
    [string]$PythonExe = "python",
    [switch]$Install
)

$ErrorActionPreference = "Stop"
# With no year lists, preserve the script's original all-supported-years
# behaviour. The customer installer now passes only missing prebuilt years.
if ($AutoCADYears.Count -eq 0 -and $RevitYears.Count -eq 0) {
    $AutoCADYears = @("2027", "2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014")
    $RevitYears = @("2027", "2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014")
}
if ($env:OS -ne "Windows_NT") { throw "NextAI Autodesk add-ins must be built on Windows." }

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$packager = Join-Path $repoRoot "scripts/package_nextai_autodesk_addins.py"
$autoProject = Join-Path $repoRoot "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj"
$autoLegacyProject = Join-Path $repoRoot "adapters/autocad-legacy/NextAI.AutoCAD.Legacy.csproj"
$revitProject = Join-Path $repoRoot "adapters/revit/NextAI.Revit/NextAI.Revit.csproj"
$revitLegacyProject = Join-Path $repoRoot "adapters/revit-legacy/NextAI.Revit.Legacy.csproj"
$outputRoot = [System.IO.Path]::GetFullPath((Join-Path $repoRoot $OutputDirectory))
$script:built = 0

function Resolve-AutodeskInstallDirectory([string]$hostName, [string]$year) {
    $overrides = if ($hostName -eq "AutoCAD") { $AutoCADInstallOverrides } else { $RevitInstallOverrides }
    $overrideMatches = @($overrides | Where-Object { $_ -match ('^' + [regex]::Escape($year) + '\|') })
    if ($overrideMatches.Count -gt 1) {
        throw "Multiple $hostName $year install-directory overrides were supplied."
    }
    if ($overrideMatches.Count -eq 1) {
        $path = $overrideMatches[0].Substring($overrideMatches[0].IndexOf('|') + 1)
        if (-not (Test-Path $path)) {
            throw "The detected $hostName $year install directory no longer exists: $path"
        }
        return (Resolve-Path $path).Path
    }
    $defaultRoot = Join-Path $env:ProgramFiles "Autodesk"
    return Join-Path $defaultRoot "$hostName $year"
}

function Get-InstalledProductVersion([string]$installDir, [string]$hostName) {
    $exeName = if ($hostName -eq "AutoCAD") { "acad.exe" } else { "Revit.exe" }
    $candidates = @(
        (Join-Path $installDir $exeName),
        (Join-Path $installDir $(if ($hostName -eq "AutoCAD") { "AcCoreMgd.dll" } else { "RevitAPI.dll" }))
    )
    foreach ($candidate in $candidates) {
        if (-not (Test-Path $candidate)) { continue }
        $info = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($candidate)
        foreach ($value in @($info.ProductVersion, $info.FileVersion)) {
            if (-not [string]::IsNullOrWhiteSpace($value) -and $value -match '\d+\.\d+') {
                return $value.Trim()
            }
        }
    }
    throw "Could not read the installed $hostName build from $exeName or its API assembly in $installDir. Update detection stopped safely; no runtime will be guessed."
}

function Get-AutoCADRuntime([string]$year, [string]$installDir) {

    switch ($year) {
        "2014" { return "net40" }
        "2015" { return "net45" }
        "2016" { return "net45" }
        "2017" { return "net46" }
        "2018" { return "net46" }
        "2019" { return "net47" }
        "2020" { return "net47" }
        "2021" { return "net48" }
        "2022" { return "net48" }
        "2023" { return "net48" }
        "2024" { return "net48" }
        "2025" {
            if ($AutoCAD2025Runtime) { return $AutoCAD2025Runtime }
            $versionText = Get-InstalledProductVersion $installDir "AutoCAD"
            $numbers = @([regex]::Matches($versionText, '\d+') | ForEach-Object { [int]$_.Value })
            $build = if ($versionText -match '^\s*[A-Za-z]\.') { $numbers[0] } elseif ($numbers.Count -ge 3) { $numbers[2] } else { -1 }
            if ($build -lt 0) { throw "Could not determine the AutoCAD 2025 update from installed build '$versionText'." }
            $runtime = if ($build -ge 189) { "net10" } else { "net8" }
            Write-Host "Detected AutoCAD 2025 build $versionText -> $runtime"
            return $runtime
        }
        "2026" {
            if ($AutoCAD2026Runtime) { return $AutoCAD2026Runtime }
            $versionText = Get-InstalledProductVersion $installDir "AutoCAD"
            $numbers = @([regex]::Matches($versionText, '\d+') | ForEach-Object { [int]$_.Value })
            $build = if ($versionText -match '^\s*[A-Za-z]\.') { $numbers[0] } elseif ($numbers.Count -ge 3) { $numbers[2] } else { -1 }
            if ($build -lt 0) { throw "Could not determine the AutoCAD 2026 update from installed build '$versionText'." }
            $runtime = if ($build -ge 179) { "net10" } else { "net8" }
            Write-Host "Detected AutoCAD 2026 build $versionText -> $runtime"
            return $runtime
        }
        "2027" { return "net10" }
        default { throw "Unsupported AutoCAD year: $year" }
    }
}
function Get-RevitRuntime([string]$year, [string]$installDir) {
    switch ($year) {
        "2014" { return "net40" }
        "2015" { return "net45" }
        "2016" { return "net452" }
        "2017" { return "net452" }
        "2018" { return "net452" }
        "2019" { return "net47" }
        "2020" { return "net472" }
        "2021" { return "net48" }
        "2022" { return "net48" }
        "2023" { return "net48" }
        "2024" { return "net48" }
        "2025" {
            if ($Revit2025Runtime) { return $Revit2025Runtime }
            $versionText = Get-InstalledProductVersion $installDir "Revit"
            $numbers = @([regex]::Matches($versionText, '\d+') | ForEach-Object { [int]$_.Value })
            $index = if ($numbers.Count -ge 2 -and $numbers[0] -eq 2025) { 1 } elseif ($numbers.Count -ge 2 -and $numbers[0] -eq 25) { 1 } else { -1 }
            if ($index -lt 0) { throw "Could not determine the Revit 2025 update from installed build '$versionText'." }
            $runtime = if ($numbers[$index] -ge 5) { "net10" } else { "net8" }
            Write-Host "Detected Revit 2025 build $versionText -> $runtime"
            return $runtime
        }
        "2026" {
            if ($Revit2026Runtime) { return $Revit2026Runtime }
            $versionText = Get-InstalledProductVersion $installDir "Revit"
            $numbers = @([regex]::Matches($versionText, '\d+') | ForEach-Object { [int]$_.Value })
            $index = if ($numbers.Count -ge 2 -and $numbers[0] -eq 2026) { 1 } elseif ($numbers.Count -ge 2 -and $numbers[0] -eq 26) { 1 } else { -1 }
            if ($index -lt 0) { throw "Could not determine the Revit 2026 update from installed build '$versionText'." }
            $runtime = if ($numbers[$index] -ge 5) { "net10" } else { "net8" }
            Write-Host "Detected Revit 2026 build $versionText -> $runtime"
            return $runtime
        }
        "2027" { return "net10" }
        default { throw "Unsupported Revit year: $year" }
    }
}
function Invoke-NextAIBuild([string]$hostName, [string]$year, [string]$runtime, [string]$project, [string]$installDir) {
    if (-not (Test-Path $installDir)) {
        Write-Warning "$hostName $year not installed at $installDir; skipping that host version."
        return
    }
    $requiredApi = if ($hostName -eq "AutoCAD") {
        @("AcCoreMgd.dll", "AcDbMgd.dll", "AcMgd.dll")
    } else {
        @("RevitAPI.dll", "RevitAPIUI.dll")
    }
    foreach ($dll in $requiredApi) {
        if (-not (Test-Path (Join-Path $installDir $dll))) {
            throw "$hostName $year API assembly missing: $(Join-Path $installDir $dll)"
        }
    }

    $legacy = [int]$year -lt 2021
    if ($legacy) {
        $project = if ($hostName -eq "AutoCAD") { $autoLegacyProject } else { $revitLegacyProject }
        if (-not (Test-Path $project)) { throw "Legacy $hostName $year project is missing: $project" }
    } else {
        $project = if ($hostName -eq "AutoCAD") { $autoProject } else { $revitProject }
    }

    $buildOut = Join-Path $repoRoot "build/nextai-autodesk/$hostName/$year/$runtime"
    New-Item -ItemType Directory -Force -Path $buildOut | Out-Null
    $propertyName = if ($hostName -eq "AutoCAD") { "AutoCAD" } else { "Revit" }
    $args = @(
        "build", $project, "--configuration", "Release", "--output", $buildOut,
        "-p:InstallDir=$installDir"
    )
    if ($legacy) {
        $args += "-p:LegacyTargetFramework=$runtime"
    } else {
        $args += @("-p:$($propertyName)Year=$year", "-p:$($propertyName)Runtime=$runtime")
    }
    Write-Host "Building $hostName $year ($runtime) using $(if ($legacy) { 'legacy connector' } else { 'current connector' }) against $installDir"
    & dotnet @args
    if ($LASTEXITCODE -ne 0) { throw "$hostName $year ($runtime) add-in build failed with exit code $LASTEXITCODE." }

    if ($hostName -eq "AutoCAD") {
        $assemblyName = if ($legacy) { "NextAI.AutoCAD.Legacy.dll" } else { "NextAI.AutoCAD.dll" }
    } else {
        $assemblyName = if ($legacy) { "NextAI.Revit.Legacy.dll" } else { "NextAI.Revit.dll" }
    }
    $assembly = Join-Path $buildOut $assemblyName
    if (-not (Test-Path $assembly)) { throw "Build output is missing $assembly" }
    $packageArgs = @(
        $packager, "--host", $hostName.ToLowerInvariant(), "--year", $year,
        "--runtime", $runtime, "--assembly", $assembly, "--destination-root", $outputRoot
    )
    if ($Install) { $packageArgs += "--install" }
    & $PythonExe @packageArgs
    if ($LASTEXITCODE -ne 0) { throw "Packaging $hostName $year ($runtime) failed with exit code $LASTEXITCODE." }
    $script:built++
}

foreach ($year in $AutoCADYears) {
    $installDir = Resolve-AutodeskInstallDirectory "AutoCAD" $year
    if (-not (Test-Path $installDir)) {
        Write-Host "Skipping AutoCAD $year; not installed."
        continue
    }
    $runtime = Get-AutoCADRuntime $year $installDir
    Invoke-NextAIBuild "AutoCAD" $year $runtime $autoProject $installDir
}
foreach ($year in $RevitYears) {
    $installDir = Resolve-AutodeskInstallDirectory "Revit" $year
    if (-not (Test-Path $installDir)) {
        Write-Host "Skipping Revit $year; not installed."
        continue
    }
    $runtime = Get-RevitRuntime $year $installDir
    Invoke-NextAIBuild "Revit" $year $runtime $revitProject $installDir
}

if ($script:built -eq 0) {
    throw "No supported AutoCAD/Revit installation was found. Install a supported Windows host or adjust its installation path."
}
Write-Host "NEXTAI_AUTODESK_BUILD_PASS=$script:built"
Write-Host "OUTPUT=$outputRoot"
Write-Host "The local model runtime is installed separately; Autodesk proprietary API DLLs are not redistributed."
if ($Install) { Write-Host "Restart the target application to load NextAI." }
