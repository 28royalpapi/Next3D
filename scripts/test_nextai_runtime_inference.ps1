[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$RuntimeDirectory,
    [Parameter(Mandatory = $true)]
    [string]$OutputPath
)
$ErrorActionPreference = "Stop"
$runtime = (Resolve-Path -LiteralPath $RuntimeDirectory).Path
$manifestPath = Join-Path $runtime "nextai-model-manifest.json"
$receiptPath = Join-Path $runtime "runtime-package-receipt.json"
if (!(Test-Path $manifestPath) -or !(Test-Path $receiptPath)) { throw "The packaged NextAI model manifest or runtime receipt is missing." }
$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
$receipt = Get-Content -LiteralPath $receiptPath -Raw | ConvertFrom-Json
if ($manifest.optimizer_steps -ne 6000 -or $receipt.optimizer_steps -ne 6000) { throw "Runtime smoke test accepts only the evaluated 6,000-step model." }
if ($manifest.language_model_quantization -ne "Q4_K_M" -or $manifest.vision_projector_quantization -ne "Q8_0") { throw "The packaged runtime is not the expected Q4_K_M/Q8_0 model pair." }
if ($receipt.model_alias -ne "next3d-nextai") { throw "The runtime model alias is incorrect." }
$files = @($manifest.files)
$modelEntry = $files | Where-Object { $_.file -match "Q4_K_M" -and $_.file -notmatch "mmproj" } | Select-Object -First 1
$projectorEntry = $files | Where-Object { $_.file -match "mmproj-Q8_0" } | Select-Object -First 1
if (!$modelEntry -or !$projectorEntry) { throw "Model or vision projector entry is missing from the manifest." }
$model = Join-Path $runtime $modelEntry.file
$projector = Join-Path $runtime $projectorEntry.file
$server = Join-Path $runtime $receipt.server_binary
foreach ($file in @($model, $projector, $server)) { if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Runtime file is missing: $file" } }
if (Get-NetTCPConnection -LocalPort 8001 -State Listen -ErrorAction SilentlyContinue) { throw "Port 8001 is already occupied; refusing to test against an unknown model server." }
$state = Join-Path $runtime "state"
New-Item -ItemType Directory -Force -Path $state | Out-Null
$stdout = Join-Path $state "inference-smoke.stdout.log"
$stderr = Join-Path $state "inference-smoke.stderr.log"
Remove-Item $stdout, $stderr -Force -ErrorAction SilentlyContinue
$threads = [Math]::Max(1, [Math]::Min([Environment]::ProcessorCount, 8)).ToString()
$arguments = @("--model", $model, "--mmproj", $projector, "--alias", "next3d-nextai", "--host", "127.0.0.1", "--port", "8001", "--jinja", "--ctx-size", "8192", "--threads", $threads, "--threads-batch", $threads, "--timeout", "1800", "--n-gpu-layers", "0")
$argumentString = ($arguments | ForEach-Object { '"' + ([string]$_).Replace('"', '\"') + '"' }) -join " "
$process = $null
$started = [DateTime]::UtcNow
$testResult = [ordered]@{
    result = "FAIL"
    model_alias = "next3d-nextai"
    optimizer_steps = 6000
    language_model_quantization = "Q4_K_M"
    vision_projector_quantization = "Q8_0"
    local_endpoint = "http://127.0.0.1:8001/v1/chat/completions"
    cloud_fallback = $false
    completion_tokens = $null
    finish_reason = $null
    response_characters = 0
    elapsed_seconds = $null
    error = $null
}
try {
    $process = Start-Process -FilePath $server -ArgumentList $argumentString -WorkingDirectory $runtime -PassThru -NoNewWindow -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    $deadline = [DateTime]::UtcNow.AddMinutes(5)
    $ready = $false
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($process.HasExited) { throw "llama-server exited with code $($process.ExitCode). See $stderr" }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:8001/health" -TimeoutSec 3
            if ($health.status -eq "ok") { $ready = $true; break }
        } catch { }
        Start-Sleep -Seconds 2
    }
    if (!$ready) { throw "The packaged local model did not become healthy within five minutes." }
    $schema = @{
        type = "object"
        additionalProperties = $false
        required = @("message", "plan")
        properties = @{
            message = @{ type = "string" }
            plan = @{
                type = "array"
                maxItems = 20
                items = @{
                    type = "object"
                    additionalProperties = $false
                    required = @("tool", "args")
                    properties = @{ tool = @{ type = "string"; minLength = 1 }; args = @{ type = "object" } }
                }
            }
        }
    }
    $body = @{
        model = "next3d-nextai"
        messages = @(
            @{ role = "system"; content = "You are NextAI. Return one JSON object with message and plan. For this smoke test, plan must be an empty array." },
            @{ role = "user"; content = "Return a short confirmation that the local NextAI inference runtime is working. Do not create a CAD plan." }
        )
        temperature = 0.1
        max_tokens = 512
        reasoning_effort = "none"
        response_format = @{ type = "json_schema"; json_schema = @{ name = "nextai_runtime_smoke"; strict = $true; schema = $schema } }
        stream = $false
    } | ConvertTo-Json -Depth 20 -Compress
    $response = Invoke-RestMethod -Uri "http://127.0.0.1:8001/v1/chat/completions" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 180
    $choice = $response.choices | Select-Object -First 1
    $message = $choice.message
    $content = [string]$message.content
    $testResult.finish_reason = $choice.finish_reason
    $testResult.completion_tokens = $response.usage.completion_tokens
    $testResult.response_characters = $content.Length
    if ([string]::IsNullOrWhiteSpace($content)) {
        $reasoningLength = if ($message.reasoning_content) { $message.reasoning_content.Length } else { 0 }
        throw "Model returned empty final content (finish_reason=$($choice.finish_reason), reasoning_chars=$reasoningLength, completion_tokens=$($response.usage.completion_tokens))."
    }
    $parsed = $content | ConvertFrom-Json
    if ([string]::IsNullOrWhiteSpace([string]$parsed.message) -or $null -eq $parsed.plan) { throw "Model response did not satisfy the required NextAI message/plan contract." }
    if (@($parsed.plan).Count -ne 0) { throw "Smoke-test request unexpectedly generated native tool operations." }
    $testResult.result = "PASS"
}
catch {
    $testResult.error = $_.Exception.Message
    if (Test-Path $stderr) {
        $tail = (Get-Content $stderr -Tail 20 -ErrorAction SilentlyContinue) -join [Environment]::NewLine
        if ($tail) { $testResult.error += [Environment]::NewLine + "llama-server stderr:" + [Environment]::NewLine + $tail }
    }
    throw
}
finally {
    $testResult.elapsed_seconds = [Math]::Round(([DateTime]::UtcNow - $started).TotalSeconds, 2)
    $destination = [System.IO.Path]::GetFullPath($OutputPath)
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
    $testResult | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $destination -Encoding utf8
    if ($process -and !$process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue; $process.WaitForExit(10000) | Out-Null }
}
if ($testResult.result -ne "PASS") { throw "NEXTAI_RUNTIME_INFERENCE_SMOKE=FAIL" }
Write-Host "NEXTAI_RUNTIME_INFERENCE_SMOKE=PASS"
Write-Host "Model responded with a valid structured NextAI message/plan contract."
