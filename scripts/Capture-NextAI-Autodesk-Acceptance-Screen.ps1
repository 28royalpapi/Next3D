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

    [Parameter(Mandatory = $true)]
    [ValidateSet("addin-loaded", "native-execution", "undo-restored", "reopened")]
    [string]$Stage
)

$ErrorActionPreference = "Stop"
$matrix = @{
    "2021" = @("net48"); "2022" = @("net48"); "2023" = @("net48"); "2024" = @("net48")
    "2025" = @("net8", "net10"); "2026" = @("net8", "net10"); "2027" = @("net10")
}
if ($Runtime -notin $matrix[$Year]) {
    throw "$AutodeskHost $Year does not support the selected $Runtime evidence target."
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$localAppData = [Environment]::GetFolderPath("LocalApplicationData")
$evidenceRoot = Join-Path $localAppData "NextAI/acceptance/evidence/$AutodeskHost/$Year/$Runtime"
New-Item -ItemType Directory -Force -Path $evidenceRoot | Out-Null

$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
if ($bounds.Width -le 0 -or $bounds.Height -le 0) {
    throw "The Windows virtual desktop dimensions could not be read."
}

$timestamp = [DateTimeOffset]::UtcNow.ToString("yyyyMMddTHHmmssfffZ")
$fileName = "$AutodeskHost-$Year-$Runtime-$Stage-$timestamp.png"
$screenshotPath = Join-Path $evidenceRoot $fileName
$bitmap = $null
$graphics = $null
try {
    $bitmap = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.CopyFromScreen($bounds.Left, $bounds.Top, 0, 0, $bounds.Size)
    $bitmap.Save($screenshotPath, [System.Drawing.Imaging.ImageFormat]::Png)
}
finally {
    if ($null -ne $graphics) { $graphics.Dispose() }
    if ($null -ne $bitmap) { $bitmap.Dispose() }
}

$hash = (Get-FileHash -LiteralPath $screenshotPath -Algorithm SHA256).Hash
$manifestPath = Join-Path $evidenceRoot "screenshot-evidence.v1.json"
$records = @()
if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
    $existing = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    if ($null -ne $existing) { $records = @($existing) }
}
$records += [ordered]@{
    host = $AutodeskHost.ToLowerInvariant()
    host_year = $Year
    runtime = $Runtime
    stage = $Stage
    captured_utc = [DateTimeOffset]::UtcNow.ToString("o")
    screenshot_file = $fileName
    screenshot_path = $screenshotPath
    sha256 = $hash
}
$records | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $manifestPath -Encoding utf8

Write-Host "NEXTAI_AUTODESK_SCREENSHOT_CAPTURE=PASS"
Write-Host "SCREENSHOT=$screenshotPath"
Write-Host "SHA256=$hash"
Write-Host "EVIDENCE_MANIFEST=$manifestPath"
