[CmdletBinding()]
param(
    [string[]]$AutoCADYears = @("2027", "2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014"),
    [string[]]$RevitYears = @("2027", "2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014"),
    [ValidateSet("net8", "net10")][string]$AutoCAD2025Runtime,
    [ValidateSet("net8", "net10")][string]$AutoCAD2026Runtime,
    [ValidateSet("net8", "net10")][string]$Revit2025Runtime,
    [ValidateSet("net8", "net10")][string]$Revit2026Runtime,
    [string]$OutputDirectory = "dist/NextAI-Windows",
    [string]$PythonExe = "python",
    [switch]$Install
)

$ErrorActionPreference = "Stop"
if ($env:OS -ne "Windows_NT") { throw "NextAI Autodesk add-ins must be built on Windows." }

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$packager = Join-Path $repoRoot "scripts/package_nextai_autodesk_addins.py"
$autoProject = Join-Path $repoRoot "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj"
$autoLegacyProject = Join-Path $repoRoot "adapters/autocad-legacy/NextAI.AutoCAD.Legacy.csproj"
$revitProject = Join-Path $repoRoot "adapters/revit/NextAI.Revit/NextAI.Revit.csproj"
$revitLegacyProject = Join-Path $repoRoot "adapters/revit-legacy/NextAI.Revit.Legacy.csproj"
$outputRoot = [System.IO.Path]::GetFullPath((Join-Path $repoRoot $OutputDirectory))
$script:built = 0

function Get-AutoCADRuntime([string]$year) {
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
            if (-not $AutoCAD2025Runtime) {
                throw "AutoCAD 2025 needs its update level: set -AutoCAD2025Runtime net8 (before Update 1.4) or net10 (Update 1.4+)."
            }
            return $AutoCAD2025Runtime
        }
        "2026" {
            if (-not $AutoCAD2026Runtime) {
                throw "AutoCAD 2026 needs its update level: set -AutoCAD2026Runtime net8 (through Update 1.1) or net10 (Update 1.2+)."
            }
            return $AutoCAD2026Runtime
        }
        "2027" { return "net10" }
        default { throw "Unsupported AutoCAD year: $year" }
    }
}
function Get-RevitRuntime([string]$year) {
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
            if (-not $Revit2025Runtime) {
                throw "Revit 2025 needs its update level: set -Revit2025Runtime net8 (before 2025.5) or net10 (2025.5+)."
            }
            return $Revit2025Runtime
        }
        "2026" {
            if (-not $Revit2026Runtime) {
                throw "Revit 2026 needs its update level: set -Revit2026Runtime net8 (before 2026.5) or net10 (2026.5+)."
            }
            return $Revit2026Runtime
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
    $installDir = Join-Path $env:ProgramFiles "Autodesk/AutoCAD $year"
    if (-not (Test-Path $installDir)) {
        Write-Host "Skipping AutoCAD $year; not installed."
        continue
    }
    $runtime = Get-AutoCADRuntime $year
    Invoke-NextAIBuild "AutoCAD" $year $runtime $autoProject $installDir
}
foreach ($year in $RevitYears) {
    $installDir = Join-Path $env:ProgramFiles "Autodesk/Revit $year"
    if (-not (Test-Path $installDir)) {
        Write-Host "Skipping Revit $year; not installed."
        continue
    }
    $runtime = Get-RevitRuntime $year
    Invoke-NextAIBuild "Revit" $year $runtime $revitProject $installDir
}

if ($script:built -eq 0) {
    throw "No supported AutoCAD/Revit installation was found. Install a supported Windows host or adjust its installation path."
}
Write-Host "NEXTAI_AUTODESK_BUILD_PASS=$script:built"
Write-Host "OUTPUT=$outputRoot"
Write-Host "The local model runtime is installed separately; Autodesk proprietary API DLLs are not redistributed."
if ($Install) { Write-Host "Restart the target application to load NextAI." }
