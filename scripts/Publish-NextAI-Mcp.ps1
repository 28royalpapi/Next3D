[CmdletBinding()]
param(
    [string]$OutputDirectory = (Join-Path $env:LOCALAPPDATA "NextAI\Mcp")
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$project = Join-Path $repoRoot "apps/NextAI.McpServer/NextAI.McpServer.csproj"

if (!(Test-Path $project -PathType Leaf)) {
    throw "The NextAI local MCP server project is missing: $project"
}
if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    throw "OutputDirectory could not be resolved."
}

New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null

Write-Host "Publishing the local NextAI MCP stdio server."
Write-Host "No network listener or cloud service will be installed."
Write-Host "Output: $OutputDirectory"

& dotnet publish $project -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -o $OutputDirectory

if ($LASTEXITCODE -ne 0) {
    throw "NextAI MCP server publish failed with exit code $LASTEXITCODE."
}

$server = Join-Path $OutputDirectory "NextAI.McpServer.exe"
if (!(Test-Path $server -PathType Leaf)) {
    throw "The published MCP executable was not found: $server"
}

$hash = (Get-FileHash $server -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "NEXTAI_MCP_SERVER_PUBLISH=PASS"
Write-Host "NEXTAI_MCP_SERVER_PATH=$server"
Write-Host "NEXTAI_MCP_SERVER_SHA256=$hash"
