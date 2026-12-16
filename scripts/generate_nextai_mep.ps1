[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$RequestJson,

    [Parameter(Mandatory = $true)]
    [string]$OutputMepJson,

    [string]$PythonExecutable = $env:NEXTAI_PYTHON_PATH
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$cliPath = Join-Path $repoRoot "adapters/universal-host/mep_drawing_cli.py"

if (-not (Test-Path -LiteralPath $RequestJson -PathType Leaf)) {
    throw "MEP request JSON was not found: $RequestJson"
}
if (-not (Test-Path -LiteralPath $cliPath -PathType Leaf)) {
    throw "NextAI MEP CLI was not found: $cliPath"
}
if ([string]::IsNullOrWhiteSpace($PythonExecutable)) {
    $pythonCommand = Get-Command "python" -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        throw "Python 3 is required for this offline MEP generation step. Set NEXTAI_PYTHON_PATH to python.exe."
    }
    $PythonExecutable = $pythonCommand.Source
}

$request = [System.IO.File]::ReadAllText((Resolve-Path -LiteralPath $RequestJson).Path)
$previousLocation = Get-Location
try {
    Set-Location -LiteralPath (Join-Path $repoRoot "adapters/universal-host")
    $output = $request | & $PythonExecutable $cliPath
    if ($LASTEXITCODE -ne 0) {
        throw "NextAI MEP generation failed with exit code $LASTEXITCODE. No output drawing was written."
    }
    $jsonText = ($output -join [Environment]::NewLine)
    $drawing = $jsonText | ConvertFrom-Json
    if ($drawing.schema_version -ne "1.0.0" -or
        $drawing.drawing_type -ne "coordinated_mep_floor_plan" -or
        $drawing.cli_receipt.approval_required_before_native_host_write -ne $true) {
        throw "The MEP engine returned an invalid or unapproved drawing contract."
    }
    $destination = [System.IO.Path]::GetFullPath($OutputMepJson)
    $directory = [System.IO.Path]::GetDirectoryName($destination)
    if (-not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($destination, $jsonText, $utf8)
    Write-Host "MEP schematic proposal generated: $destination"
    Write-Host ("Devices: {0}; routes: {1}; services: {2}" -f
        $drawing.elements.Count, $drawing.routes.Count, ($drawing.services -join ", "))
    Write-Host "Not for construction: discipline calculations, code review and coordination are outstanding."
}
finally {
    Set-Location -LiteralPath $previousLocation
}
