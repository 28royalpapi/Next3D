param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("AutoCAD", "Revit")]
    [string]$AutodeskHost,
    [Parameter(Mandatory = $true)]
    [ValidateSet("2021", "2022", "2023", "2024", "2025", "2026", "2027")]
    [string]$Year,
    [Parameter(Mandatory = $true)]
    [ValidateSet("net48", "net8", "net10")]
    [string]$Runtime,
    [string]$PackageRoot = $PSScriptRoot
)

$ErrorActionPreference = "Stop"
$autocadMatrix = @{
    "2021" = @("net48"); "2022" = @("net48"); "2023" = @("net48"); "2024" = @("net48")
    "2025" = @("net8", "net10"); "2026" = @("net8", "net10"); "2027" = @("net10")
}
$revitMatrix = @{
    "2021" = @("net48"); "2022" = @("net48"); "2023" = @("net48"); "2024" = @("net48")
    "2025" = @("net8", "net10"); "2026" = @("net8", "net10"); "2027" = @("net10")
}
$matrix = if ($AutodeskHost -eq "AutoCAD") { $autocadMatrix } else { $revitMatrix }
if ($Runtime -notin $matrix[$Year]) {
    throw "$AutodeskHost $Year does not support the requested $Runtime package. Choose one of: $($matrix[$Year] -join ', ')."
}

$PackageRoot = (Resolve-Path -LiteralPath $PackageRoot).Path
$appData = [Environment]::GetFolderPath("ApplicationData")
if ([string]::IsNullOrWhiteSpace($appData)) {
    throw "Windows roaming AppData could not be located."
}

if ($AutodeskHost -eq "AutoCAD") {
    $sourceBundle = Join-Path $PackageRoot "$AutodeskHost/$Year/$Runtime/NextAI.bundle"
    $manifest = Join-Path $sourceBundle "PackageContents.xml"
    if (!(Test-Path -LiteralPath $manifest -PathType Leaf)) {
        throw "The packaged AutoCAD AppBundle is incomplete: $sourceBundle"
    }
    $targetRoot = Join-Path $appData "Autodesk/ApplicationPlugins"
    New-Item -ItemType Directory -Force -Path $targetRoot | Out-Null
    # Remove only NextAI's other runtime bundle for this same AutoCAD year.
    Get-ChildItem -LiteralPath $targetRoot -Directory -Filter "NextAI-$Year-*.bundle" |
        Remove-Item -Recurse -Force
    $targetBundle = Join-Path $targetRoot "NextAI-$Year-$Runtime.bundle"
    Copy-Item -LiteralPath $sourceBundle -Destination $targetBundle -Recurse -Force
    if (!(Test-Path -LiteralPath (Join-Path $targetBundle "PackageContents.xml") -PathType Leaf)) {
        throw "AutoCAD AppBundle copy verification failed."
    }
    Write-Host "NEXTAI_AUTOCAD_ACCEPTANCE_PACKAGE_INSTALLED=$targetBundle"
    Write-Host "Restart AutoCAD $Year, open a blank drawing, and run NEXTAIACCEPTANCE."
    exit 0
}

$sourceAddins = Join-Path $PackageRoot "Revit/$Year/$Runtime/Addins"
$sourcePayload = Join-Path $sourceAddins "NextAI-$Runtime"
$sourceManifest = Join-Path $sourceAddins "NextAI-$Runtime.addin"
$sourceAssembly = Join-Path $sourcePayload "NextAI.Revit.dll"
if (!(Test-Path -LiteralPath $sourceManifest -PathType Leaf) -or
    !(Test-Path -LiteralPath $sourceAssembly -PathType Leaf)) {
    throw "The packaged Revit add-in is incomplete: $sourceAddins"
}

$targetRoot = Join-Path $appData "Autodesk/Revit/Addins/$Year"
New-Item -ItemType Directory -Force -Path $targetRoot | Out-Null
# Revit must have one NextAI runtime variant for this product year only.
$otherRuntimes = @("net48", "net8", "net10") | Where-Object { $_ -ne $Runtime }
foreach ($otherRuntime in $otherRuntimes) {
    $stalePayload = Join-Path $targetRoot "NextAI-$otherRuntime"
    $staleManifest = Join-Path $targetRoot "NextAI-$otherRuntime.addin"
    if (Test-Path -LiteralPath $stalePayload) {
        Remove-Item -LiteralPath $stalePayload -Recurse -Force
    }
    if (Test-Path -LiteralPath $staleManifest) {
        Remove-Item -LiteralPath $staleManifest -Force
    }
}
$targetPayload = Join-Path $targetRoot "NextAI-$Runtime"
$targetManifest = Join-Path $targetRoot "NextAI-$Runtime.addin"
if (Test-Path -LiteralPath $targetPayload) {
    Remove-Item -LiteralPath $targetPayload -Recurse -Force
}
if (Test-Path -LiteralPath $targetManifest) {
    Remove-Item -LiteralPath $targetManifest -Force
}
Copy-Item -LiteralPath $sourcePayload -Destination $targetPayload -Recurse -Force
Copy-Item -LiteralPath $sourceManifest -Destination $targetManifest -Force

$installedAssembly = Join-Path $targetPayload "NextAI.Revit.dll"
if (!(Test-Path -LiteralPath $installedAssembly -PathType Leaf)) {
    throw "The installed Revit connector assembly is missing."
}
[xml]$addinXml = Get-Content -LiteralPath $targetManifest -Raw
$assemblyNode = $addinXml.SelectSingleNode("/RevitAddIns/AddIn/Assembly")
if ($null -eq $assemblyNode) {
    throw "The Revit .addin manifest has no AddIn/Assembly entry."
}
$assemblyNode.InnerText = [System.IO.Path]::GetFullPath($installedAssembly)
$addinXml.Save($targetManifest)

[xml]$verifiedManifest = Get-Content -LiteralPath $targetManifest -Raw
if ($verifiedManifest.SelectSingleNode("/RevitAddIns/AddIn/Assembly").InnerText -ne
    [System.IO.Path]::GetFullPath($installedAssembly)) {
    throw "Revit .addin manifest path verification failed."
}
Write-Host "NEXTAI_REVIT_ACCEPTANCE_PACKAGE_INSTALLED=$targetRoot"
Write-Host "Restart Revit $Year and use the NextAI ribbon's Native Test button.";
