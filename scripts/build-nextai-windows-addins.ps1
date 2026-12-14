[CmdletBinding()]
param(
    [string[]]$AutoCADYears = @("2027", "2026", "2025"),
    [string[]]$RevitYears = @("2027", "2026", "2025"),
    [ValidateSet("net8", "net10")][string]$AutoCAD2025Runtime = "net10",
    [ValidateSet("net8", "net10")][string]$AutoCAD2026Runtime = "net10",
    [ValidateSet("net8", "net10")][string]$Revit2025Runtime = "net10",
    [ValidateSet("net8", "net10")][string]$Revit2026Runtime = "net10",
    [string]$OutputDirectory = "dist/NextAI-Windows",
    [switch]$Install
)

$ErrorActionPreference = "Stop"
if ($env:OS -ne "Windows_NT") { throw "NextAI Autodesk add-ins must be built on Windows." }

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$packager = Join-Path $repoRoot "scripts/package_nextai_autodesk_addins.py"
$autoProject = Join-Path $repoRoot "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj"
$revitProject = Join-Path $repoRoot "adapters/revit/NextAI.Revit/NextAI.Revit.csproj"
$outputRoot = [System.IO.Path]::GetFullPath((Join-Path $repoRoot $OutputDirectory))
$script:built = 0

function Get-AutoCADRuntime([string]$year) {
    switch ($year) {
        "2025" { return $AutoCAD2025Runtime }
        "2026" { return $AutoCAD2026Runtime }
        "2027" { return "net10" }
        default { throw "Unsupported AutoCAD year: $year" }
    }
}
function Get-RevitRuntime([string]$year) {
    switch ($year) {
        "2025" { return $Revit2025Runtime }
        "2026" { return $Revit2026Runtime }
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

    $buildOut = Join-Path $repoRoot "build/nextai-autodesk/$hostName/$year/$runtime"
    New-Item -ItemType Directory -Force -Path $buildOut | Out-Null
    $propertyName = if ($hostName -eq "AutoCAD") { "AutoCAD" } else { "Revit" }
    $args = @(
        "build", $project, "--configuration", "Release", "--output", $buildOut,
        "-p:$($propertyName)Year=$year",
        "-p:$($propertyName)Runtime=$runtime",
        "-p:$($propertyName)InstallDir=$installDir"
    )
    Write-Host "Building $hostName $year ($runtime) against $installDir"
    & dotnet @args
    if ($LASTEXITCODE -ne 0) { throw "$hostName $year ($runtime) add-in build failed with exit code $LASTEXITCODE." }

    $assemblyName = if ($hostName -eq "AutoCAD") { "NextAI.AutoCAD.dll" } else { "NextAI.Revit.dll" }
    $assembly = Join-Path $buildOut $assemblyName
    if (-not (Test-Path $assembly)) { throw "Build output is missing $assembly" }
    $packageArgs = @(
        $packager, "--host", $hostName.ToLowerInvariant(), "--year", $year,
        "--runtime", $runtime, "--assembly", $assembly, "--destination-root", $outputRoot
    )
    if ($Install) { $packageArgs += "--install" }
    & python @packageArgs
    if ($LASTEXITCODE -ne 0) { throw "Packaging $hostName $year ($runtime) failed with exit code $LASTEXITCODE." }
    $script:built++
}

foreach ($year in $AutoCADYears) {
    $installDir = Join-Path $env:ProgramFiles "Autodesk/AutoCAD $year"
    Invoke-NextAIBuild "AutoCAD" $year (Get-AutoCADRuntime $year) $autoProject $installDir
}
foreach ($year in $RevitYears) {
    $installDir = Join-Path $env:ProgramFiles "Autodesk/Revit $year"
    Invoke-NextAIBuild "Revit" $year (Get-RevitRuntime $year) $revitProject $installDir
}

if ($script:built -eq 0) {
    throw "No supported AutoCAD or Revit installation was found. Install a supported Windows host or adjust the installation path before building."
}
Write-Host "NEXTAI_AUTODESK_BUILD_PASS=$script:built"
Write-Host "OUTPUT=$outputRoot"
Write-Host "Install the NextAI local model runtime separately; Autodesk API DLLs are not redistributed."
if ($Install) { Write-Host "Restart the target Autodesk application to load NextAI." }
