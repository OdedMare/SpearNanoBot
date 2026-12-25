# Installs as a user in a closed network would: the installer beside a file of internal addresses.
param([string]$Screenshot = "")

$ErrorActionPreference = "Stop"

if (-not $IsWindows) { throw "This smoke test requires native Windows." }
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "release-manifest.ps1")
. (Join-Path $PSScriptRoot "smoke-process.ps1")
$installer = (Get-DesktopPackagePaths $root (Get-ReleaseManifest -Root $root) "stable").Installer
if ((Test-Path -LiteralPath "HKCU:\Software\Nanobot\DesktopAgent") -or $env:NANOBOT_DESKTOP_DATA_DIR) {
    throw "Use a disposable Windows user account with no registered nanobot Desktop."
}

$share = Join-Path ([IO.Path]::GetTempPath()) ("nanobot-share-" + [guid]::NewGuid())
$installDir = Join-Path ([IO.Path]::GetTempPath()) "nb-site"
if (Test-Path -LiteralPath $installDir) { throw "Use a fresh install path: $installDir" }
New-Item -ItemType Directory -Path $share | Out-Null
$package = Copy-Item -LiteralPath $installer -Destination $share -PassThru
$site = @{ ollamaUrl = "http://models.example.invalid:11434"; model = "site-model"; skillhubUrl = "http://hub.example.invalid"; allowedNetworks = @("10.20.0.0/16") }
$site | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $share "site_defaults.json") -Encoding utf8BOM

$setup = Start-Process -FilePath $package.FullName -ArgumentList @("/S", "/D=$installDir") -Wait -PassThru
if ($setup.ExitCode -ne 0) {
    Get-Content (Join-Path $installDir "data\logs\tray.log") -Tail 40 -ErrorAction SilentlyContinue | Write-Host
    throw "Install returned exit code $($setup.ExitCode)."
}
$tray = Join-Path $installDir "NanobotTray.exe"
try {
    $config = Get-Content -LiteralPath (Join-Path $installDir "data\config.json") -Raw | ConvertFrom-Json
    if ($config.providers.anthropic.apiBase -ne $site.ollamaUrl -or
        $config.modelPresets.primary.model -ne $site.model -or
        $config.tools.skillhub.url -ne $site.skillhubUrl -or
        $config.tools.ssrfWhitelist[0] -ne $site.allowedNetworks[0]) {
        throw "The first configuration does not use the addresses beside the installer."
    }
    if ($config.tools.exec.enable) { throw "Shell commands must start disabled." }

    if ($Screenshot) {
        Start-Process -FilePath $tray -ArgumentList "--open"
        Start-Sleep -Seconds 40
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
        $bitmap = [System.Drawing.Bitmap]::new($bounds.Width, $bounds.Height)
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
        $bitmap.Save($Screenshot)
        Get-Content (Join-Path $installDir "data\logs\tray.log") -Tail 40 | Write-Host
    }
    elseif ((Invoke-ProcessOnly $tray @("--start-gateway")) -ne 0) {
        throw "The installed app could not start its gateway."
    }
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$($config.gateway.port)/health" -TimeoutSec 10
    if ($health.status -ne "ok") { throw "The installed gateway did not become healthy." }
    $page = Invoke-WebRequest -Uri "http://127.0.0.1:$($config.channels.websocket.port)/" -TimeoutSec 10
    if ($page.Content -notmatch 'id="root"') { throw "The installed app did not serve its web interface." }
}
finally {
    [void](Invoke-ProcessOnly $tray @("--stop"))
    [void](Invoke-ProcessOnly $tray @("--exit"))
}
$removal = Start-Process -FilePath (Join-Path $installDir "Uninstall.exe") -ArgumentList @("/S", "/REMOVEDATA") -Wait -PassThru
if ($removal.ExitCode -ne 0) { throw "Uninstall returned exit code $($removal.ExitCode)." }
Write-Host "The installer applied the addresses beside it."
