[CmdletBinding()]
param(
    [ValidateSet("net8","net10")][string]$AutoCAD2025Runtime,
    [ValidateSet("net8","net10")][string]$AutoCAD2026Runtime,
    [ValidateSet("net8","net10")][string]$Revit2025Runtime,
    [ValidateSet("net8","net10")][string]$Revit2026Runtime
)

$ErrorActionPreference = "Stop"
$nextaiLogRoot = Join-Path $env:LOCALAPPDATA "NextAI/Logs"
New-Item -ItemType Directory -Force -Path $nextaiLogRoot | Out-Null
$nextaiConnectorLog = Join-Path $nextaiLogRoot "connector-install.log"
try {
    Start-Transcript -Path $nextaiConnectorLog -Append | Out-Null
} catch {
    # Transcript is diagnostic only; connector installation must still report
    # its real errors through the installer exit code.
}
trap {
    $failureDetails = $_ | Out-String
    # Stop the transcript before appending: Windows PowerShell holds the
    # transcript file open, so Add-Content must not target it first.
    try { Stop-Transcript | Out-Null } catch { }
    try { Add-Content -Path $nextaiConnectorLog -Value $failureDetails } catch { }
    exit 1
}
$sourceRoot = Join-Path $PSScriptRoot "connectors/source"
if (!(Test-Path $sourceRoot)) { throw "The packaged native connector sources are missing: $sourceRoot" }
$autodeskBuilder = Join-Path $sourceRoot "scripts/build-nextai-windows-addins.ps1"

Write-Host "Installing NextAI native connectors for applications already installed on this Windows PC."
Write-Host "The local model stays in the NextAI folder and is shared by all four host connectors."

# Expose the packaged model at one stable per-user location so every in-host
# connector can start the same local llama.cpp service without opening NextAI.exe.
$packagedRuntime = Join-Path $PSScriptRoot "runtime/NextAI"
$runtimeParent = Join-Path $env:LOCALAPPDATA "NextAI/runtime"
$sharedRuntime = Join-Path $runtimeParent "NextAI"
if (Test-Path (Join-Path $packagedRuntime "nextai-model-manifest.json")) {
    New-Item -ItemType Directory -Force -Path $runtimeParent | Out-Null
    if (!(Test-Path $sharedRuntime)) {
        $null = & cmd.exe /c mklink /J "$sharedRuntime" "$packagedRuntime"
        if ($LASTEXITCODE -ne 0) {
            # A junction normally avoids a second 640 MB model copy. If Windows
            # or the filesystem refuses it, fall back to a real per-user copy.
            New-Item -ItemType Directory -Force -Path $sharedRuntime | Out-Null
            Copy-Item -Path (Join-Path $packagedRuntime "*") -Destination $sharedRuntime -Recurse -Force
            Write-Host "NEXTAI_RUNTIME_INSTALL=COPIED"
        } else {
            Write-Host "NEXTAI_RUNTIME_INSTALL=JUNCTION"
        }
    } else {
        $existingManifest = Join-Path $sharedRuntime "nextai-model-manifest.json"
        if (!(Test-Path $existingManifest)) {
            throw "An existing NextAI runtime folder is incomplete: $sharedRuntime. Preserve it and repair it before installing a different runtime."
        }
        $sourceHash = (Get-FileHash (Join-Path $packagedRuntime "nextai-model-manifest.json") -Algorithm SHA256).Hash
        $targetHash = (Get-FileHash $existingManifest -Algorithm SHA256).Hash
        if ($sourceHash -ne $targetHash) {
            $item = Get-Item $sharedRuntime -Force
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "A different NextAI runtime junction already exists. Close NextAI and reinstall the complete standalone package."
            }
            throw "A different local NextAI model is already installed. Close all CAD/BIM hosts and replace the shared runtime using the official installer."
        }
        Write-Host "NEXTAI_RUNTIME_INSTALL=ALREADY_PRESENT"
    }
    if (!(Test-Path (Join-Path $sharedRuntime "runtime-package-receipt.json"))) {
        throw "The shared NextAI runtime receipt is missing: $sharedRuntime"
    }
} else {
    throw "The complete standalone NextAI package is required; runtime/NextAI is missing."
}

# FreeCAD 1.1+ moved per-user data into versioned directories (for example
# %APPDATA%\FreeCAD\v1-1). Never create the legacy unversioned user.cfg for a
# current FreeCAD build: it triggers the first-run migration dialog and the
# workbench would be installed into the wrong Mod directory.
function Get-NextAIFreeCADCommandPaths {
    $roots = @()
    if ($env:NEXTAI_FREECAD_EXE -and (Test-Path $env:NEXTAI_FREECAD_EXE -PathType Leaf)) {
        $roots += (Split-Path -Parent $env:NEXTAI_FREECAD_EXE)
    }
    foreach ($processName in @("freecad", "FreeCAD")) {
        foreach ($hostProcess in @(Get-Process -Name $processName -ErrorAction SilentlyContinue)) {
            try { $roots += (Split-Path -Parent $hostProcess.MainModule.FileName) } catch { }
        }
    }

    $programRoots = @($env:ProgramFiles, [Environment]::GetFolderPath("ProgramFilesX86")) |
        Where-Object { $_ -and (Test-Path $_) }
    foreach ($programRoot in $programRoots) {
        foreach ($directory in @(Get-ChildItem $programRoot -Directory -Filter "FreeCAD*" -ErrorAction SilentlyContinue)) {
            $roots += $directory.FullName
        }
    }
    $localPrograms = Join-Path $env:LOCALAPPDATA "Programs"
    if (Test-Path $localPrograms) {
        foreach ($directory in @(Get-ChildItem $localPrograms -Directory -Filter "FreeCAD*" -ErrorAction SilentlyContinue)) {
            $roots += $directory.FullName
        }
    }

    foreach ($registryRoot in @(
        "HKLM:/SOFTWARE/Microsoft/Windows/CurrentVersion/Uninstall/*",
        "HKLM:/SOFTWARE/WOW6432Node/Microsoft/Windows/CurrentVersion/Uninstall/*",
        "HKCU:/SOFTWARE/Microsoft/Windows/CurrentVersion/Uninstall/*",
        "HKCU:/SOFTWARE/WOW6432Node/Microsoft/Windows/CurrentVersion/Uninstall/*"
    )) {
        foreach ($entry in @(Get-ItemProperty -Path $registryRoot -ErrorAction SilentlyContinue)) {
            if ([string]$entry.DisplayName -match "FreeCAD" -and $entry.InstallLocation) {
                $roots += [string]$entry.InstallLocation
            }
        }
    }

    $commands = @()
    foreach ($root in @($roots | Where-Object { $_ } | Select-Object -Unique)) {
        $candidateDirs = @($root, (Join-Path $root "bin"))
        foreach ($candidateDir in $candidateDirs) {
            foreach ($commandName in @("FreeCADCmd.exe", "freecadcmd.exe")) {
                $candidate = Join-Path $candidateDir $commandName
                if (Test-Path $candidate -PathType Leaf) {
                    $commands += (Resolve-Path $candidate).Path
                }
            }
        }
    }
    return @($commands | Select-Object -Unique)
}

function Get-NextAIFreeCADConfig([string]$commandPath, [int]$index) {
    $probeMacro = Join-Path $env:TEMP "NextAI-FreeCAD-ConfigProbe-$index.FCMacro"
    $probeOutput = Join-Path $env:TEMP "NextAI-FreeCAD-ConfigProbe-$index.json"
    if (Test-Path $probeOutput) { Remove-Item $probeOutput -Force }
    $probeSource = @'
import json
import os
import FreeCAD as App

destination = os.environ.get("NEXTAI_FREECAD_CONFIG_PROBE_OUTPUT")
if not destination:
    raise RuntimeError("NEXTAI_FREECAD_CONFIG_PROBE_OUTPUT is missing")
result = {
    "application_version": ".".join(str(part) for part in App.Version()[:3]),
    "user_app_data_dir": str(App.getUserAppDataDir()),
    "user_config_dir": str(App.getUserConfigDir()),
}
with open(destination, "w", encoding="utf-8") as stream:
    json.dump(result, stream)
'@
    $utf8NoBom = New-Object System.Text.UTF8Encoding -ArgumentList $false
    [System.IO.File]::WriteAllText($probeMacro, $probeSource, $utf8NoBom)
    $previousProbeOutput = $env:NEXTAI_FREECAD_CONFIG_PROBE_OUTPUT
    $env:NEXTAI_FREECAD_CONFIG_PROBE_OUTPUT = $probeOutput
    try {
        Write-Host "NEXTAI_FREECAD_CONFIG_PROBE=$commandPath"
        & $commandPath $probeMacro 2>&1 | ForEach-Object { Write-Host "FREECAD_CONFIG_PROBE: $_" }
        $probeExitCode = $LASTEXITCODE
    } finally {
        if ($null -eq $previousProbeOutput) {
            Remove-Item Env:NEXTAI_FREECAD_CONFIG_PROBE_OUTPUT -ErrorAction SilentlyContinue
        } else {
            $env:NEXTAI_FREECAD_CONFIG_PROBE_OUTPUT = $previousProbeOutput
        }
    }
    if (!(Test-Path $probeOutput -PathType Leaf)) {
        throw "FreeCAD's own command-line runtime did not return its versioned user directories: $commandPath (exit $probeExitCode)."
    }
    $result = Get-Content $probeOutput -Raw | ConvertFrom-Json
    foreach ($field in @("application_version", "user_app_data_dir", "user_config_dir")) {
        if ([string]::IsNullOrWhiteSpace([string]$result.$field)) {
            throw "FreeCAD config probe returned an empty $field value: $commandPath"
        }
    }
    return $result
}

$freecadCommandPaths = @(Get-NextAIFreeCADCommandPaths)
$freecadInstallations = @()
$seenFreeCADConfigs = @{}
$freecadIndex = 0
foreach ($commandPath in $freecadCommandPaths) {
    $freecadIndex++
    $config = Get-NextAIFreeCADConfig $commandPath $freecadIndex
    $identity = ([string]$config.user_app_data_dir).TrimEnd("\") + "|" +
                ([string]$config.user_config_dir).TrimEnd("\")
    if (!$seenFreeCADConfigs.ContainsKey($identity)) {
        $seenFreeCADConfigs[$identity] = $true
        $freecadInstallations += [pscustomobject]@{
            command_path = $commandPath
            application_version = [string]$config.application_version
            user_app_data_dir = [string]$config.user_app_data_dir
            user_config_dir = [string]$config.user_config_dir
        }
    }
}

if ($freecadInstallations.Count -eq 0) {
    Write-Host "NEXTAI_FREECAD_INSTALL=NOT_CONFIGURED_NO_FREECADCMD_FOUND"
    Write-Warning "No FreeCAD command-line runtime was found. FreeCAD integration is not configured; install or repair FreeCAD, then run NextAI Setup > Repair."
} else {
    $freecadSourceComponents = @(
        @{ Source = "adapters/freecad/NextAIWorkbench"; Target = "NextAIWorkbench" },
        @{ Source = "adapters/nextcad-ai/NextAI/next_ai"; Target = "NextAIWorkbench/next_ai" },
        @{ Source = "adapters/nextcad-ai/NextAI/knowledge_packs"; Target = "NextAIWorkbench/knowledge_packs" },
        @{ Source = "adapters/universal-host"; Target = "NextAIWorkbench/universal-host" }
    )
    $freecadReceipts = @()
    foreach ($installation in $freecadInstallations) {
        $freecadMod = Join-Path $installation.user_app_data_dir "Mod"
        $userCfg = Join-Path $installation.user_config_dir "user.cfg"
        New-Item -ItemType Directory -Force -Path $freecadMod | Out-Null
        foreach ($entry in $freecadSourceComponents) {
            $from = Join-Path $sourceRoot $entry.Source
            if (!(Test-Path $from)) { throw "FreeCAD connector component is missing: $($entry.Source)" }
            $to = Join-Path $freecadMod $entry.Target
            New-Item -ItemType Directory -Force -Path (Split-Path $to) | Out-Null
            if (Test-Path $to -PathType Leaf) {
                throw "FreeCAD connector destination is a file, not a folder: $to. Move that conflicting file and run NextAI Setup > Repair."
            }
            New-Item -ItemType Directory -Force -Path $to | Out-Null
            Copy-Item -Path (Join-Path $from "*") -Destination $to -Recurse -Force
        }

        New-Item -ItemType Directory -Force -Path (Split-Path $userCfg) | Out-Null
        $backup = "$userCfg.before-nextai"
        $xml = New-Object System.Xml.XmlDocument
        if (Test-Path $userCfg) {
            $xml.PreserveWhitespace = $false
            $xml.Load($userCfg)
            if (!(Test-Path $backup)) { Copy-Item $userCfg $backup }
        } else {
            $root = $xml.CreateElement("FCParameters")
            [void]$xml.AppendChild($root)
        }
        function Get-OrCreateFreeCADGroup([System.Xml.XmlDocument]$document, [System.Xml.XmlNode]$parent, [string]$name) {
            $node = $parent.SelectSingleNode("FCParamGroup[@Name='$name']")
            if ($null -eq $node) {
                $node = $document.CreateElement("FCParamGroup")
                $node.SetAttribute("Name", $name)
                [void]$parent.AppendChild($node)
            }
            return $node
        }
        # FreeCAD's user.cfg nests all user parameters beneath the Root group.
        # Keep the existing preferences in place and create/repair that group
        # before editing BaseApp. A sibling BaseApp at the document root is
        # ignored by FreeCAD even though a naive XML-only check can find it.
        $parameterRoot = Get-OrCreateFreeCADGroup $xml $xml.DocumentElement "Root"
        $rootBaseApp = $parameterRoot.SelectSingleNode("FCParamGroup[@Name='BaseApp']")
        $legacyBaseApp = $xml.DocumentElement.SelectSingleNode("FCParamGroup[@Name='BaseApp']")
        if ($null -ne $legacyBaseApp) {
            [void]$xml.DocumentElement.RemoveChild($legacyBaseApp)
            if ($null -eq $rootBaseApp) {
                [void]$parameterRoot.AppendChild($legacyBaseApp)
            }
            # Otherwise this is the misplaced sibling written by earlier
            # NextAI setup builds. Discard it; preserve FreeCAD's real Root tree.
        }
        $baseApp = Get-OrCreateFreeCADGroup $xml $parameterRoot "BaseApp"
        $preferences = Get-OrCreateFreeCADGroup $xml $baseApp "Preferences"
        $general = Get-OrCreateFreeCADGroup $xml $preferences "General"

        # Load NextAI as a background workbench, not as the customer's primary
        # startup workbench. FreeCAD activates BackgroundAutoloadModules during
        # startup and then restores the user's selected AutoloadModule.
        $backgroundSetting = $general.SelectSingleNode(
            "FCText[@Name='BackgroundAutoloadModules'] | FCString[@Name='BackgroundAutoloadModules']"
        )
        if ($null -eq $backgroundSetting) {
            $backgroundSetting = $xml.CreateElement("FCText")
            $backgroundSetting.SetAttribute("Name", "BackgroundAutoloadModules")
            [void]$general.AppendChild($backgroundSetting)
        }
        $backgroundModules = @()
        if (![string]::IsNullOrWhiteSpace($backgroundSetting.InnerText)) {
            $backgroundModules = @(
                $backgroundSetting.InnerText -split "," |
                    ForEach-Object { $_.Trim() } |
                    Where-Object { $_ }
            )
        }
        if ($backgroundModules -notcontains "NextAIWorkbench") {
            $backgroundModules += "NextAIWorkbench"
        }
        $backgroundSetting.InnerText = $backgroundModules -join ","

        # Migrate older NextAI installations that replaced the customer's
        # primary workbench. Restore the pre-NextAI value from our first backup.
        $primarySetting = $general.SelectSingleNode(
            "FCText[@Name='AutoloadModule'] | FCString[@Name='AutoloadModule']"
        )
        if ($null -ne $primarySetting -and $primarySetting.InnerText -eq "NextAIWorkbench") {
            $originalPrimary = $null
            if (Test-Path $backup -PathType Leaf) {
                try {
                    $backupXml = New-Object System.Xml.XmlDocument
                    $backupXml.Load($backup)
                    $backupPrimary = $backupXml.SelectSingleNode(
                        "/FCParameters/FCParamGroup[@Name='Root']/FCParamGroup[@Name='BaseApp']/FCParamGroup[@Name='Preferences']/FCParamGroup[@Name='General']/*[@Name='AutoloadModule']"
                    )
                    if ($null -ne $backupPrimary) {
                        $originalPrimary = [string]$backupPrimary.InnerText
                    }
                } catch {
                    throw "The original FreeCAD preferences backup could not be read; it was preserved: $backup"
                }
            }
            if ([string]::IsNullOrWhiteSpace($originalPrimary)) {
                [void]$general.RemoveChild($primarySetting)
            } else {
                $primarySetting.InnerText = $originalPrimary
            }
        }
        $xml.Save($userCfg)

        $verified = New-Object System.Xml.XmlDocument
        $verified.Load($userCfg)
        $loadedBackground = $verified.SelectSingleNode(
            "/FCParameters/FCParamGroup[@Name='Root']/FCParamGroup[@Name='BaseApp']/FCParamGroup[@Name='Preferences']/FCParamGroup[@Name='General']/*[@Name='BackgroundAutoloadModules']"
        )
        $verifiedBackgroundModules = @()
        if ($null -ne $loadedBackground -and ![string]::IsNullOrWhiteSpace($loadedBackground.InnerText)) {
            $verifiedBackgroundModules = @(
                $loadedBackground.InnerText -split "," |
                    ForEach-Object { $_.Trim() }
            )
        }
        if ($null -eq $loadedBackground -or $verifiedBackgroundModules -notcontains "NextAIWorkbench") {
            throw "FreeCAD's background workbench autoload preference could not be verified: $userCfg"
        }
        $freecadReceipts += [pscustomobject]@{
            application_version = $installation.application_version
            command_path = $installation.command_path
            user_app_data_dir = $installation.user_app_data_dir
            user_config_dir = $installation.user_config_dir
            user_cfg_path = $userCfg
            workbench_path = (Join-Path $freecadMod "NextAIWorkbench")
            workbench_initgui_path = (Join-Path $freecadMod "NextAIWorkbench/InitGui.py")
            background_autoload_modules = @($verifiedBackgroundModules)
        }
        Write-Host "NEXTAI_FREECAD_VERSIONED_CONFIG=$($installation.application_version)"
        Write-Host "NEXTAI_FREECAD_USER_APP_DATA=$($installation.user_app_data_dir)"
        Write-Host "NEXTAI_FREECAD_USER_CONFIG=$($installation.user_config_dir)"
        Write-Host "NEXTAI_FREECAD_WORKBENCH_INSTALL=PASS"
        Write-Host "NEXTAI_FREECAD_BACKGROUND_AUTOLOAD=PASS"
    }

    $freecadReceiptPath = Join-Path $nextaiLogRoot "freecad-installations.json"
    $freecadReceipt = @{
        schema_version = "nextai.freecad.installation-receipt.v1"
        recorded_at_utc = [DateTime]::UtcNow.ToString("o")
        installations = @($freecadReceipts)
    } | ConvertTo-Json -Depth 12
    [System.IO.File]::WriteAllText($freecadReceiptPath, $freecadReceipt, (New-Object System.Text.UTF8Encoding -ArgumentList $false))
    Write-Host "NEXTAI_FREECAD_INSTALL=PASS"
    Write-Host "NEXTAI_FREECAD_INSTALLATION_RECEIPT=$freecadReceiptPath"
}

# AutoCAD and Revit use the exact API assemblies from the applications installed by the user.
# Those Autodesk API binaries are proprietary and are deliberately not bundled with NextAI.
function Resolve-NextAIBIMCraftCli {
    # Prefer the CLI that sits beside the currently running desktop. This avoids
    # connecting to a different side-by-side BIMCraft installation.
    foreach ($processName in @("bimcraft", "nextbim")) {
        foreach ($hostProcess in @(Get-Process -Name $processName -ErrorAction SilentlyContinue)) {
            try {
                $hostPath = $hostProcess.MainModule.FileName
                $folder = Split-Path -Parent $hostPath
                foreach ($name in @("bimcraft-cli.exe", "nextbim-cli.exe")) {
                    $candidate = Join-Path $folder $name
                    if (Test-Path $candidate -PathType Leaf) { return (Resolve-Path $candidate).Path }
                }
            } catch {
                # Access to MainModule can be restricted; continue with registered paths.
            }
        }
    }

    $candidates = @()
    if ($env:BIMCRAFT_CLI -and (Test-Path $env:BIMCRAFT_CLI -PathType Leaf)) {
        $candidates += (Resolve-Path $env:BIMCRAFT_CLI).Path
    }
    $pathCommand = Get-Command "bimcraft-cli.exe" -ErrorAction SilentlyContinue
    if ($pathCommand -and (Test-Path $pathCommand.Source -PathType Leaf)) {
        $candidates += (Resolve-Path $pathCommand.Source).Path
    }

    $roots = @(
        (Join-Path $env:ProgramFiles "BIMCraft"),
        (Join-Path $env:ProgramFiles "Next BIM"),
        (Join-Path $env:ProgramFiles "NextBIM"),
        (Join-Path $env:LOCALAPPDATA "Programs/BIMCraft"),
        (Join-Path $env:LOCALAPPDATA "Programs/Next BIM"),
        (Join-Path $env:LOCALAPPDATA "Programs/NextBIM")
    )
    $programFilesX86 = [Environment]::GetFolderPath("ProgramFilesX86")
    if ($programFilesX86) {
        $roots += @(
            (Join-Path $programFilesX86 "BIMCraft"),
            (Join-Path $programFilesX86 "Next BIM"),
            (Join-Path $programFilesX86 "NextBIM")
        )
    }
    foreach ($registryRoot in @(
        "HKLM:/SOFTWARE/Microsoft/Windows/CurrentVersion/Uninstall/*",
        "HKLM:/SOFTWARE/WOW6432Node/Microsoft/Windows/CurrentVersion/Uninstall/*",
        "HKCU:/SOFTWARE/Microsoft/Windows/CurrentVersion/Uninstall/*",
        "HKCU:/SOFTWARE/WOW6432Node/Microsoft/Windows/CurrentVersion/Uninstall/*"
    )) {
        foreach ($entry in @(Get-ItemProperty -Path $registryRoot -ErrorAction SilentlyContinue)) {
            if ([string]$entry.DisplayName -match "BIMCraft|Next BIM|NextBIM") {
                if ($entry.InstallLocation) { $roots += [string]$entry.InstallLocation }
            }
        }
    }

    foreach ($folder in @($roots | Where-Object { $_ } | Select-Object -Unique)) {
        foreach ($name in @("bimcraft-cli.exe", "nextbim-cli.exe")) {
            $candidate = Join-Path $folder $name
            if (Test-Path $candidate -PathType Leaf) {
                $candidates += (Resolve-Path $candidate).Path
            }
        }
    }
    $unique = @($candidates | Where-Object { $_ } | Select-Object -Unique)
    if ($unique.Count -eq 1) { return $unique[0] }
    if ($unique.Count -gt 1) {
        Write-Warning "More than one BIMCraft CLI is installed. NextAI will not guess which project host to connect to."
    }
    return $null
}

function Enable-NextAIBIMCraftBridge {
    $cli = Resolve-NextAIBIMCraftCli
    if (!$cli) {
        Write-Host "NEXTAI_BIMCRAFT_BRIDGE=NOT_CONFIGURED_NO_UNAMBIGUOUS_CLI"
        return $false
    }

    # BIMCraft's settings.json is stored beside favorites.json. Respect the
    # documented BIMCRAFT_FAVORITES override rather than writing to the
    # default profile when this user has chosen a custom favorites location.
    $favoritesFile = [Environment]::GetEnvironmentVariable("BIMCRAFT_FAVORITES", "User")
    if ([string]::IsNullOrWhiteSpace($favoritesFile)) {
        $favoritesFile = $env:BIMCRAFT_FAVORITES
    }
    if (![string]::IsNullOrWhiteSpace($favoritesFile)) {
        $favoritesPath = [System.IO.Path]::GetFullPath($favoritesFile)
        $settingsRoot = Split-Path -Parent $favoritesPath
        if ([string]::IsNullOrWhiteSpace($settingsRoot)) { $settingsRoot = (Get-Location).Path }
        Write-Host "NEXTAI_BIMCRAFT_FAVORITES_OVERRIDE=HONOURED"
    } else {
        $settingsRoot = Join-Path $env:APPDATA "BIMCraft"
    }
    $settingsPath = Join-Path $settingsRoot "settings.json"
    New-Item -ItemType Directory -Force -Path $settingsRoot | Out-Null
    if (Test-Path $settingsPath -PathType Leaf) {
        try {
            $settings = Get-Content $settingsPath -Raw | ConvertFrom-Json
        } catch {
            throw "BIMCraft settings.json is not valid JSON; it was preserved. Repair that file before enabling the NextAI bridge."
        }
        if ($null -eq $settings -or $settings -isnot [pscustomobject]) {
            throw "BIMCraft settings.json is not a JSON object; it was preserved."
        }
        $backup = "$settingsPath.before-nextai"
        if (!(Test-Path $backup)) { Copy-Item $settingsPath $backup -Force }
    } else {
        $settings = [pscustomobject]@{}
    }

    $agentsProperty = $settings.PSObject.Properties["agents"]
    if (!$agentsProperty -or $null -eq $settings.agents -or $settings.agents -isnot [pscustomobject]) {
        if ($agentsProperty) { $settings.PSObject.Properties.Remove("agents") }
        $settings | Add-Member -MemberType NoteProperty -Name "agents" -Value ([pscustomobject]@{})
    }
    $agents = $settings.agents
    foreach ($setting in @(
        @{ Name = "listen"; Value = $true },
        @{ Name = "port"; Value = 0 },
        @{ Name = "edit"; Value = $true }
    )) {
        $property = $agents.PSObject.Properties[$setting.Name]
        if ($property) { $property.Value = $setting.Value }
        else { $agents | Add-Member -MemberType NoteProperty -Name $setting.Name -Value $setting.Value }
    }

    $temporary = "$settingsPath.nextai.tmp"
    $jsonText = $settings | ConvertTo-Json -Depth 100
    # Windows PowerShell 5's -Encoding UTF8 writes a BOM. serde_json in the
    # pinned BIMCraft build reads UTF-8 JSON directly, so write strict UTF-8
    # without a BOM to keep the customer's settings file readable.
    $utf8NoBom = New-Object System.Text.UTF8Encoding -ArgumentList $false
    [System.IO.File]::WriteAllText($temporary, $jsonText, $utf8NoBom)
    Move-Item -Path $temporary -Destination $settingsPath -Force

    # Make the CLI discoverable to the NextAI desktop service after sign-in.
    [Environment]::SetEnvironmentVariable("BIMCRAFT_CLI", $cli, "User")
    $verified = Get-Content $settingsPath -Raw | ConvertFrom-Json
    if (!$verified.agents.listen -or $verified.agents.port -ne 0 -or !$verified.agents.edit) {
        throw "BIMCraft's local NextAI bridge settings could not be verified."
    }
    Write-Host "NEXTAI_BIMCRAFT_CLI=$cli"
    Write-Host "NEXTAI_BIMCRAFT_SETTINGS=$settingsPath"
    Write-Host "NEXTAI_BIMCRAFT_BRIDGE=CONFIGURED_FOR_NEXT_START"
    return $true
}

$script:bimCraftBridgeConfigured = Enable-NextAIBIMCraftBridge

$autoCADYears = @("2014","2015","2016","2017","2018","2019","2020","2021","2022","2023","2024","2025","2026","2027")
$revitYears = @("2014","2015","2016","2017","2018","2019","2020","2021","2022","2023","2024","2025","2026","2027")

function Test-NextAIHostInstallDirectory([string]$product, [string]$path) {
    if ([string]::IsNullOrWhiteSpace($path) -or !(Test-Path $path)) { return $false }
    $required = if ($product -eq "AutoCAD") {
        @("acad.exe", "AcCoreMgd.dll", "AcDbMgd.dll", "AcMgd.dll")
    } else {
        @("Revit.exe", "RevitAPI.dll", "RevitAPIUI.dll")
    }
    foreach ($file in $required) {
        if (!(Test-Path (Join-Path $path $file))) { return $false }
    }
    return $true
}

function Get-NextAIRegisteredAutodeskPaths([string]$product, [string[]]$years) {
    $result = @{}
    $registryRoots = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKCU:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    foreach ($registryRoot in $registryRoots) {
        $entries = Get-ItemProperty -Path $registryRoot -ErrorAction SilentlyContinue
        foreach ($entry in $entries) {
            $displayName = [string]$entry.DisplayName
            if ([string]::IsNullOrWhiteSpace($displayName)) { continue }
            if ($product -eq "AutoCAD" -and $displayName -notmatch "AutoCAD") { continue }
            if ($product -eq "Revit" -and $displayName -notmatch "Revit") { continue }
            $yearMatch = [regex]::Match($displayName, "20(?:1[4-9]|2[0-7])")
            if (!$yearMatch.Success) { continue }
            $year = $yearMatch.Value
            if ($year -notin $years) { continue }
            $installPath = [string]$entry.InstallLocation
            if ([string]::IsNullOrWhiteSpace($installPath)) { continue }
            if (Test-NextAIHostInstallDirectory $product $installPath) {
                if (!$result.ContainsKey($year)) { $result[$year] = @() }
                $resolved = (Resolve-Path $installPath).Path
                if ($result[$year] -notcontains $resolved) { $result[$year] += $resolved }
            }
        }
    }
    return $result
}

# Standard Autodesk paths are preferred. Registry discovery adds supported
# custom-drive installs without asking the engineer to browse for folders.
$autocadInstallPaths = @{}
$revitInstallPaths = @{}
$programRoots = @($env:ProgramFiles, [Environment]::GetFolderPath("ProgramFilesX86")) | Where-Object { $_ }
foreach ($year in $autoCADYears) {
    foreach ($root in $programRoots) {
        $autoPath = Join-Path $root "Autodesk/AutoCAD $year"
        if (!$autocadInstallPaths.ContainsKey($year) -and (Test-NextAIHostInstallDirectory "AutoCAD" $autoPath)) {
            $autocadInstallPaths[$year] = (Resolve-Path $autoPath).Path
        }
    }
}
foreach ($year in $revitYears) {
    foreach ($root in $programRoots) {
        $revitPath = Join-Path $root "Autodesk/Revit $year"
        if (!$revitInstallPaths.ContainsKey($year) -and (Test-NextAIHostInstallDirectory "Revit" $revitPath)) {
            $revitInstallPaths[$year] = (Resolve-Path $revitPath).Path
        }
    }
}

$registeredAutoCAD = Get-NextAIRegisteredAutodeskPaths "AutoCAD" $autoCADYears
$registeredRevit = Get-NextAIRegisteredAutodeskPaths "Revit" $revitYears
foreach ($year in $autoCADYears) {
    if (!$autocadInstallPaths.ContainsKey($year) -and $registeredAutoCAD.ContainsKey($year)) {
        if ($registeredAutoCAD[$year].Count -eq 1) {
            $autocadInstallPaths[$year] = $registeredAutoCAD[$year][0]
        } elseif ($registeredAutoCAD[$year].Count -gt 1) {
            Write-Warning "AutoCAD $year has multiple registered install locations. NextAI will not guess which copy to modify."
        }
    }
}
foreach ($year in $revitYears) {
    if (!$revitInstallPaths.ContainsKey($year) -and $registeredRevit.ContainsKey($year)) {
        if ($registeredRevit[$year].Count -eq 1) {
            $revitInstallPaths[$year] = $registeredRevit[$year][0]
        } elseif ($registeredRevit[$year].Count -gt 1) {
            Write-Warning "Revit $year has multiple registered install locations. NextAI will not guess which copy to modify."
        }
    }
}

$AutoCADInstallOverrides = @($autocadInstallPaths.GetEnumerator() | ForEach-Object { "$($_.Key)|$($_.Value)" })
$RevitInstallOverrides = @($revitInstallPaths.GetEnumerator() | ForEach-Object { "$($_.Key)|$($_.Value)" })
$foundAutodeskHost = ($AutoCADInstallOverrides.Count + $RevitInstallOverrides.Count) -gt 0
function Ensure-NextAIBuildTools {
    $toolRoot = Join-Path $env:LOCALAPPDATA "NextAI/BuildTools"
    New-Item -ItemType Directory -Force -Path $toolRoot | Out-Null

    # A private .NET 10 SDK is installed under the user profile only when no
    # compatible SDK is present. No machine-wide installer or administrator rights.
    $dotnetCommand = Get-Command dotnet.exe -ErrorAction SilentlyContinue
    $dotnetExe = $null
    if ($dotnetCommand) {
        $availableSdks = @(& $dotnetCommand.Source --list-sdks 2>$null)
        if ($availableSdks | Where-Object { $_ -match '^10\.' }) {
            $dotnetExe = $dotnetCommand.Source
        }
    }
    if (-not $dotnetExe) {
        $dotnetRoot = Join-Path $toolRoot "dotnet"
        New-Item -ItemType Directory -Force -Path $dotnetRoot | Out-Null
        $bootstrap = Join-Path $toolRoot "dotnet-install.ps1"
        if (!(Test-Path $bootstrap)) {
            Invoke-WebRequest -UseBasicParsing -Uri "https://dot.net/v1/dotnet-install.ps1" -OutFile $bootstrap
        }
        & $bootstrap -Channel "10.0" -InstallDir $dotnetRoot -NoPath
        $dotnetExe = Join-Path $dotnetRoot "dotnet.exe"
        if (!(Test-Path $dotnetExe)) { throw "The private .NET 10 SDK could not be installed." }
    }
    $env:DOTNET_ROOT = Split-Path -Parent $dotnetExe
    $env:PATH = "$($env:DOTNET_ROOT);$env:PATH"

    # The AppBundle/.addin packager uses Python's standard library only. If the
    # customer has no Python, use the official embeddable build privately.
    $pythonExe = $null
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCommand) {
        $pythonOutput = & $pythonCommand.Source --version 2>&1
        if ($LASTEXITCODE -eq 0 -and "$pythonOutput" -match '^Python 3\.') {
            $pythonExe = $pythonCommand.Source
        }
    }
    if (-not $pythonExe) {
        $pythonRoot = Join-Path $toolRoot "python-3.12.16"
        $pythonExe = Join-Path $pythonRoot "python.exe"
        if (!(Test-Path $pythonExe)) {
            $archive = Join-Path $toolRoot "python-3.12.16-embed-amd64.zip"
            Invoke-WebRequest -UseBasicParsing -Uri "https://www.python.org/ftp/python/3.12.16/python-3.12.16-embed-amd64.zip" -OutFile $archive
            New-Item -ItemType Directory -Force -Path $pythonRoot | Out-Null
            Expand-Archive -Path $archive -DestinationPath $pythonRoot -Force
        }
        if (!(Test-Path $pythonExe)) { throw "The private Python packager could not be installed." }
    }
    return @{ DotNet = $dotnetExe; Python = $pythonExe }
}

function Install-NextAIPrebuiltAutoCAD([string]$year, [string]$runtime) {
    $prebuiltRoot = Join-Path $PSScriptRoot "connectors/Autodesk/AutoCAD/$year/$runtime/NextAI.bundle"
    $manifest = Join-Path $prebuiltRoot "PackageContents.xml"
    if (!(Test-Path $manifest)) { return $false }
    $plugins = Join-Path $env:APPDATA "Autodesk/ApplicationPlugins"
    New-Item -ItemType Directory -Force -Path $plugins | Out-Null
    $target = Join-Path $plugins "NextAI-$year-$runtime.bundle"
    $temporary = "$target.installing"
    if (Test-Path $temporary) { Remove-Item $temporary -Recurse -Force }
    Copy-Item -Path $prebuiltRoot -Destination $temporary -Recurse -Force
    if (!(Test-Path (Join-Path $temporary "PackageContents.xml"))) {
        Remove-Item $temporary -Recurse -Force
        throw "The prebuilt AutoCAD $year/$runtime package is incomplete."
    }
    $module = Get-ChildItem (Join-Path $temporary "Contents/Windows/$year/$runtime") -Filter "NextAI.AutoCAD*.dll" -File |
        Select-Object -First 1
    if (!$module) {
        Remove-Item $temporary -Recurse -Force
        throw "The prebuilt AutoCAD $year/$runtime assembly is missing."
    }
    foreach ($sibling in @(Get-ChildItem $plugins -Directory -Filter "NextAI-$year-*.bundle" -ErrorAction SilentlyContinue)) {
        Remove-Item $sibling.FullName -Recurse -Force
    }
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
    Move-Item $temporary $target
    Write-Host "NEXTAI_AUTOCAD_PREBUILT_INSTALLED=$year/$runtime"
    return $true
}

function Install-NextAIPrebuiltRevit([string]$year, [string]$runtime) {
    $sourceRoot = Join-Path $PSScriptRoot "connectors/Autodesk/Revit/$year/$runtime/Addins"
    $sourceManifest = Join-Path $sourceRoot "NextAI-$runtime.addin"
    $sourcePayload = Join-Path $sourceRoot "NextAI-$runtime"
    if (!(Test-Path $sourceManifest) -or !(Test-Path $sourcePayload -PathType Container)) { return $false }
    $sourceAssembly = Get-ChildItem $sourcePayload -Filter "NextAI.Revit*.dll" -File |
        Select-Object -First 1
    if (!$sourceAssembly) { throw "The prebuilt Revit $year/$runtime assembly is missing." }

    $targetRoot = Join-Path $env:APPDATA "Autodesk/Revit/Addins/$year"
    New-Item -ItemType Directory -Force -Path $targetRoot | Out-Null
    $targetPayloadName = "NextAI-$runtime"
    $targetPayload = Join-Path $targetRoot $targetPayloadName
    $temporaryPayload = "$targetPayload.installing"
    if (Test-Path $temporaryPayload) { Remove-Item $temporaryPayload -Recurse -Force }
    Copy-Item -Path $sourcePayload -Destination $temporaryPayload -Recurse -Force
    $targetAssembly = Join-Path $targetPayload $sourceAssembly.Name
    $stagedAssembly = Join-Path $temporaryPayload $sourceAssembly.Name
    if (!(Test-Path $stagedAssembly)) {
        Remove-Item $temporaryPayload -Recurse -Force
        throw "The staged Revit $year/$runtime assembly is missing."
    }

    [xml]$addin = Get-Content $sourceManifest -Raw
    $assemblyNode = $addin.SelectSingleNode("/RevitAddIns/AddIn/Assembly")
    if ($null -eq $assemblyNode) {
        Remove-Item $temporaryPayload -Recurse -Force
        throw "The prebuilt Revit $year/$runtime manifest has no Assembly entry."
    }
    $assemblyNode.InnerText = $targetAssembly
    $temporaryManifest = Join-Path $targetRoot "NextAI-$runtime.addin.installing"
    $addin.Save($temporaryManifest)

    foreach ($oldManifest in @(Get-ChildItem $targetRoot -Filter "NextAI-*.addin" -File -ErrorAction SilentlyContinue)) {
        Remove-Item $oldManifest.FullName -Force
    }
    foreach ($oldPayload in @(Get-ChildItem $targetRoot -Directory -Filter "NextAI-*" -ErrorAction SilentlyContinue)) {
        Remove-Item $oldPayload.FullName -Recurse -Force
    }
    Move-Item $temporaryPayload $targetPayload
    $installedManifest = Join-Path $targetRoot "NextAI-$runtime.addin"
    Move-Item $temporaryManifest $installedManifest
    [xml]$verified = Get-Content $installedManifest -Raw
    $installedAssembly = $verified.SelectSingleNode("/RevitAddIns/AddIn/Assembly")
    if ($null -eq $installedAssembly -or !(Test-Path $installedAssembly.InnerText)) {
        throw "The installed Revit $year/$runtime add-in manifest does not resolve to its assembly."
    }
    Write-Host "NEXTAI_REVIT_PREBUILT_INSTALLED=$year/$runtime"
    return $true
}

$missingAutoCADYears = @()
$missingRevitYears = @()
foreach ($year in @($autocadInstallPaths.Keys | Sort-Object)) {
    $runtime = Get-AutoCADRuntime $year $autocadInstallPaths[$year]
    if (!(Install-NextAIPrebuiltAutoCAD $year $runtime)) {
        $missingAutoCADYears += $year
        Write-Warning "No prebuilt AutoCAD $year/$runtime package is bundled; this version requires a local API build."
    }
}
foreach ($year in @($revitInstallPaths.Keys | Sort-Object)) {
    $runtime = Get-RevitRuntime $year $revitInstallPaths[$year]
    if (!(Install-NextAIPrebuiltRevit $year $runtime)) {
        $missingRevitYears += $year
        Write-Warning "No prebuilt Revit $year/$runtime package is bundled; this version requires a local API build."
    }
}

if ($missingAutoCADYears.Count -gt 0 -or $missingRevitYears.Count -gt 0) {
    $buildTools = Ensure-NextAIBuildTools
    $packageRoot = Split-Path -Parent (Split-Path -Parent $sourceRoot)
    $autodeskOutput = Join-Path $packageRoot "connectors/Autodesk"
    $buildArgs = @("-OutputDirectory",$autodeskOutput,"-PythonExe",$buildTools.Python,"-Install")
    if ($missingAutoCADYears.Count -gt 0) {
        $buildArgs += @("-AutoCADYears") + $missingAutoCADYears
        $missingAutoOverrides = @($AutoCADInstallOverrides | Where-Object {
            $candidateYear = $_.Split("|",2)[0]
            $candidateYear -in $missingAutoCADYears
        })
        if ($missingAutoOverrides.Count -gt 0) {
            $buildArgs += @("-AutoCADInstallOverrides") + $missingAutoOverrides
        }
    }
    if ($missingRevitYears.Count -gt 0) {
        $buildArgs += @("-RevitYears") + $missingRevitYears
        $missingRevitOverrides = @($RevitInstallOverrides | Where-Object {
            $candidateYear = $_.Split("|",2)[0]
            $candidateYear -in $missingRevitYears
        })
        if ($missingRevitOverrides.Count -gt 0) {
            $buildArgs += @("-RevitInstallOverrides") + $missingRevitOverrides
        }
    }
    if ($AutoCAD2025Runtime) { $buildArgs += @("-AutoCAD2025Runtime",$AutoCAD2025Runtime) }
    if ($AutoCAD2026Runtime) { $buildArgs += @("-AutoCAD2026Runtime",$AutoCAD2026Runtime) }
    if ($Revit2025Runtime) { $buildArgs += @("-Revit2025Runtime",$Revit2025Runtime) }
    if ($Revit2026Runtime) { $buildArgs += @("-Revit2026Runtime",$Revit2026Runtime) }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $autodeskBuilder @buildArgs
    if ($LASTEXITCODE -ne 0) {
        throw "A missing prebuilt AutoCAD/Revit connector could not be built against the locally installed host API."
    }
} elseif ($foundAutodeskHost) {
    Write-Host "NEXTAI_AUTODESK_PREBUILT_CONNECTORS=PASS"
} else {
    Write-Host "No supported AutoCAD/Revit installation was detected. Their versioned prebuilt add-ins remain bundled for a later installation."
}

Write-Host ""
# Register the shared local runtime for this Windows user. This is also
# executed when users install/repair connectors later from the NextAI desktop UI.
$runtimeHost = Join-Path $PSScriptRoot "NextAI.RuntimeHost.exe"
if (!(Test-Path $runtimeHost)) {
    throw "The shared NextAI runtime supervisor is missing from the installed package."
}
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
New-Item -Path $runKey -Force | Out-Null
$runCommand = '"' + $runtimeHost + '" --background'
New-ItemProperty -Path $runKey -Name "NextAI Runtime Host" -Value $runCommand -PropertyType String -Force | Out-Null
Start-Process -FilePath $runtimeHost -ArgumentList "--background" -WindowStyle Hidden
Write-Host "NEXTAI_RUNTIME_HOST=REGISTERED"

Write-Host "NEXTAI_CONNECTOR_INSTALL=PASS"
Write-Host "FreeCAD: installed into $freecadMod"
Write-Host "AutoCAD/Revit: built against locally installed proprietary API assemblies where detected"
if ($foundAutodeskHost) {
    Write-Host "NextAI provisioned private .NET/Python build tools under $env:LOCALAPPDATA\NextAI\BuildTools when required."
}
if ($script:bimCraftBridgeConfigured) { Write-Host "BIMCraft: local active-project bridge is enabled automatically for the next desktop start. NextAI connects using the verified sibling/registered CLI." } else { Write-Host "BIMCraft: no unambiguous CLI was found; the installer preserved all settings and did not guess an installation." }
Write-Host "AutoCAD and Revit add-ins are installed for detected supported versions. FreeCAD background-loads NextAI while preserving the preferred workbench. BIMCraft receives its local active-project bridge; native Assistant palette availability is tracked separately by release acceptance."

try {
    Stop-Transcript | Out-Null
} catch { }
