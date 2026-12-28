[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$InputJson,
    [Parameter(Mandatory = $true)][string]$OutputJson
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$cli = Join-Path $repoRoot "adapters/universal-host/mep_drawing_cli.py"
if (-not (Test-Path -LiteralPath $cli)) {
    throw "NextAI MEP drawing CLI is missing: $cli"
}

$python = $env:NEXTAI_PYTHON_PATH
if ([string]::IsNullOrWhiteSpace($python)) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        throw "Python was not found. Set NEXTAI_PYTHON_PATH to the NextAI local Python runtime."
    }
    $python = $pythonCommand.Source
}
if (-not (Test-Path -LiteralPath $InputJson -PathType Leaf)) {
    throw "MEP request JSON does not exist: $InputJson"
}

$request = Get-Content -LiteralPath $InputJson -Raw | ConvertFrom-Json
if ($null -eq $request.architectural_plan -or $request.architectural_plan_approved -ne $true) {
    throw "The architectural plan must be explicitly approved before preparing a coordinated MEP proposal."
}
if ($null -eq $request.brief -or $null -eq $request.requested_services -or $request.requested_services.Count -lt 1) {
    throw "The MEP request must include a jurisdiction-aware brief and at least one requested service."
}

Push-Location $repoRoot
try {
    $raw = Get-Content -LiteralPath $InputJson -Raw | & $python $cli
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "NextAI MEP proposal generation failed with exit code $exitCode. CLI output: $raw"
    }
    $result = $raw | ConvertFrom-Json
    if ($result.status -eq "error" -or $result.cli_receipt.approval_required_before_native_host_write -ne $true) {
        throw "MEP CLI did not return a valid approval-gated proposal."
    }
    if ($result.cli_receipt.construction_approved -ne $false -or $result.cli_receipt.engineering_compliance_certified -ne $false) {
        throw "MEP proposal returned an unsafe construction/compliance status."
    }
    $destination = [System.IO.Path]::GetFullPath($OutputJson)
    $parent = Split-Path -Parent $destination
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $result | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath $destination -Encoding utf8
    Write-Host "NEXTAI_MEP_PROPOSAL=PASS"
    Write-Host "approval_required_before_native_host_write=$($result.cli_receipt.approval_required_before_native_host_write)"
    Write-Host "construction_approved=$($result.cli_receipt.construction_approved)"
    Write-Host "Output: $destination"
}
finally {
    Pop-Location
}
