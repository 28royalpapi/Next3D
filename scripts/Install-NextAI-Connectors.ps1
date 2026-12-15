[CmdletBinding()]
param(
    [ValidateSet("net8","net10")][string]$AutoCAD2025Runtime,
    [ValidateSet("net8","net10")][string]$AutoCAD2026Runtime,
    [ValidateSet("net8","net10")][string]$Revit2025Runtime,
    [ValidateSet("net8","net10")][string]$Revit2026Runtime
)

$ErrorActionPreference = "Stop"
$sourceRoot = Join-Path $PSScriptRoot "connectors/source"
if (!(Test-Path $sourceRoot)) { throw "The packaged native connector sources are missing: $sourceRoot" }
$freecadMod = Join-Path $env:APPDATA "FreeCAD/Mod"
$freecadInstaller = Join-Path $sourceRoot "scripts/install-nextai-freecad-workbench.py"
$autodeskBuilder = Join-Path $sourceRoot "scripts/build-nextai-windows-addins.ps1"

Write-Host "Installing NextAI native connectors for applications already installed on this Windows PC."
Write-Host "The local model stays in the NextAI folder and is shared by all four host connectors."

# FreeCAD uses its own embedded Python/Qt APIs and the upstream native Workbench mechanism.
if (Test-Path $freecadInstaller) {
    New-Item -ItemType Directory -Force -Path $freecadMod | Out-Null
    & python $freecadInstaller $freecadMod
    if ($LASTEXITCODE -ne 0) { throw "FreeCAD Workbench installation failed." }
} else {
    throw "The standalone package is missing its FreeCAD Workbench installer."
}

# AutoCAD and Revit use the exact API assemblies from the applications installed by the user.
# Those Autodesk API binaries are proprietary and are deliberately not bundled with NextAI.
$autodeskRoot = Join-Path $env:ProgramFiles "Autodesk"
$foundAutodeskHost = $false
foreach ($year in @("2014","2015","2016","2017","2018","2019","2020","2021","2022","2023","2024","2025","2026","2027")) {
    if ((Test-Path (Join-Path $autodeskRoot "AutoCAD $year")) -or
        (Test-Path (Join-Path $autodeskRoot "Revit $year"))) {
        $foundAutodeskHost = $true
    }
}
if ($foundAutodeskHost) {
    $packageRoot = Split-Path -Parent (Split-Path -Parent $sourceRoot)
    $autodeskOutput = Join-Path $packageRoot "connectors/Autodesk"
    $buildArgs = @("-AutoCADYears","2014","2015","2016","2017","2018","2019","2020","2021","2022","2023","2024","2025","2026","2027",
                   "-RevitYears","2014","2015","2016","2017","2018","2019","2020","2021","2022","2023","2024","2025","2026","2027",
                   "-OutputDirectory",$autodeskOutput,"-Install")
    if ($AutoCAD2025Runtime) { $buildArgs += @("-AutoCAD2025Runtime",$AutoCAD2025Runtime) }
    if ($AutoCAD2026Runtime) { $buildArgs += @("-AutoCAD2026Runtime",$AutoCAD2026Runtime) }
    if ($Revit2025Runtime) { $buildArgs += @("-Revit2025Runtime",$Revit2025Runtime) }
    if ($Revit2026Runtime) { $buildArgs += @("-Revit2026Runtime",$Revit2026Runtime) }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $autodeskBuilder @buildArgs
    if ($LASTEXITCODE -ne 0) {
        throw "AutoCAD/Revit connector build or installation failed. Check the installed product version/update level and use the required Runtime parameter for 2025/2026."
    }
} else {
    Write-Host "No supported AutoCAD/Revit installation was detected. Their native add-ins remain available in connectors/source for a later install."
}

Write-Host ""
Write-Host "NEXTAI_CONNECTOR_INSTALL=PASS"
Write-Host "FreeCAD: installed into $freecadMod"
Write-Host "AutoCAD/Revit: built against locally installed proprietary API assemblies where detected"
Write-Host "BIMCraft: selected inside NextAI; requires its desktop project open and bimcraft-cli available on PATH or BIMCRAFT_CLI."
Write-Host "AutoCAD and Revit extensions are registered for host startup. FreeCAD uses NextAI as its startup workbench. BIMCraft activates NextAI in its native Assistant dock."
