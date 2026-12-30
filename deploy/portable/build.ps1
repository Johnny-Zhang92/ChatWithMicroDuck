#Requires -Version 5.1
<#
.SYNOPSIS
  Build a self-contained Windows x64 folder for the laptop side of Microduck AI Companion.

.DESCRIPTION
  The output folder contains:
    backend/            FastAPI backend + assets
    web/dist/           already-built frontend
    runtime/python/     embedded Python 3.12 + site-packages
    device/, shared/    reference copies (not needed to run the laptop backend)
    start.bat           launcher
    allow_firewall.bat  optional firewall helper
    README.md           end-user instructions

  The target laptop does NOT need Python or Node installed. It still needs Windows x64,
  network access to the Microduck and (for real Qwen sessions) outbound access to Alibaba Cloud.

  backend/.env is copied only when -IncludeEnv is given. It contains the API key and device
  token; never put a build that used -IncludeEnv on a public share or in Git.
#>
[CmdletBinding()]
param(
    [string]$OutputDir = '',
    [string]$PythonVersion = '3.12.10',
    [string]$PythonEmbedZip = '',
    [string]$PythonSha256 = '',
    [switch]$IncludeEnv,
    [switch]$Force,
    [switch]$InstallRequirements
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if (-not $OutputDir) {
    $OutputDir = Join-Path $RepoRoot 'dist\MicroduckVoice-win-x64'
}
$OutputDir = [IO.Path]::GetFullPath($OutputDir)

$BackendDir = Join-Path $RepoRoot 'backend'
$WebDistDir = Join-Path $RepoRoot 'web\dist'
$VenvPython = Join-Path $BackendDir '.venv\Scripts\python.exe'
$VenvSitePackages = Join-Path $BackendDir '.venv\Lib\site-packages'
$ExpectedSha256_31210 = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'

function Fail([string]$Message) {
    Write-Error $Message
    exit 1
}

function Assert-PathSafe([string]$Path) {
    $resolved = [IO.Path]::GetFullPath($Path)
    $root = [IO.Path]::GetFullPath($RepoRoot)
    $driveRoot = [IO.Path]::GetPathRoot($resolved)
    if ($resolved.TrimEnd('\') -eq $root.TrimEnd('\')) { Fail "Refusing to use the repository root as output: $resolved" }
    if ($resolved.TrimEnd('\') -eq $driveRoot.TrimEnd('\')) { Fail "Refusing to use a drive root as output: $resolved" }
}

function Copy-Tree {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$Destination,
        [string[]]$ExcludeDirs = @('__pycache__', '.pytest_cache')
    )
    if (-not (Test-Path -LiteralPath $Source)) { Fail "Missing source: $Source" }
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    Get-ChildItem -LiteralPath $Source -Force | ForEach-Object {
        if ($_.PSIsContainer) {
            if ($ExcludeDirs -contains $_.Name) { return }
            Copy-Tree -Source $_.FullName -Destination (Join-Path $Destination $_.Name) -ExcludeDirs $ExcludeDirs
        }
        else {
            Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $Destination $_.Name) -Force
        }
    }
}

function Copy-DirContents {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$Destination
    )
    if (-not (Test-Path -LiteralPath $Source)) { Fail "Missing source: $Source" }
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    Get-ChildItem -LiteralPath $Source -Force | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $Destination $_.Name) -Recurse -Force
    }
}

Assert-PathSafe $OutputDir

if (-not (Test-Path -LiteralPath (Join-Path $BackendDir 'requirements.txt'))) {
    Fail "backend/requirements.txt not found under $RepoRoot"
}
if (-not (Test-Path -LiteralPath (Join-Path $WebDistDir 'index.html'))) {
    Fail "web/dist/index.html not found. Build the frontend first: cd web; pnpm install; pnpm build"
}

if (Test-Path -LiteralPath $OutputDir) {
    if (-not $Force) {
        Fail "Output directory already exists: $OutputDir`nUse -Force to replace it, or pass a different -OutputDir."
    }
    Write-Host "Removing existing output: $OutputDir"
    Remove-Item -LiteralPath $OutputDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

# ---------------------------------------------------------------- Python runtime
if (-not $PythonEmbedZip) {
    $cacheDir = Join-Path $RepoRoot 'dist\.cache'
    New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null
    $zipName = "python-$PythonVersion-embed-amd64.zip"
    $PythonEmbedZip = Join-Path $cacheDir $zipName
    if (-not (Test-Path -LiteralPath $PythonEmbedZip)) {
        $urls = @(
            "https://npmmirror.com/mirrors/python/$PythonVersion/$zipName",
            "https://www.python.org/ftp/python/$PythonVersion/$zipName"
        )
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $downloaded = $false
        foreach ($url in $urls) {
            try {
                Write-Host "Downloading $url"
                Invoke-WebRequest -Uri $url -OutFile $PythonEmbedZip -UseBasicParsing -TimeoutSec 300
                if ((Test-Path -LiteralPath $PythonEmbedZip) -and ((Get-Item -LiteralPath $PythonEmbedZip).Length -gt 1000000)) {
                    $downloaded = $true
                    break
                }
            }
            catch {
                Write-Warning "Download failed: $url ($($_.Exception.Message))"
                if (Test-Path -LiteralPath $PythonEmbedZip) { Remove-Item -LiteralPath $PythonEmbedZip -Force -ErrorAction SilentlyContinue }
            }
        }
        if (-not $downloaded) { Fail "Could not download the Python embeddable zip. Pass -PythonEmbedZip <local zip>." }
    }
}
if (-not (Test-Path -LiteralPath $PythonEmbedZip)) { Fail "Python embeddable zip not found: $PythonEmbedZip" }

$expectedHash = $PythonSha256
if (-not $expectedHash -and $PythonVersion -eq '3.12.10') { $expectedHash = $ExpectedSha256_31210 }
if ($expectedHash) {
    $actualHash = (Get-FileHash -LiteralPath $PythonEmbedZip -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $expectedHash.ToLowerInvariant()) {
        Fail "SHA256 mismatch for $PythonEmbedZip`nExpected: $expectedHash`nActual:   $actualHash"
    }
    Write-Host "Python embeddable SHA256 OK"
}
else {
    Write-Warning "No expected SHA256 configured for Python $PythonVersion; skipping hash check."
}

$RuntimeDir = Join-Path $OutputDir 'runtime\python'
Write-Host "Extracting Python $PythonVersion to $RuntimeDir"
Expand-Archive -LiteralPath $PythonEmbedZip -DestinationPath $RuntimeDir -Force

$pth = Get-ChildItem -LiteralPath $RuntimeDir -Filter 'python*._pth' | Select-Object -First 1
if (-not $pth) { Fail "Embeddable python*._pth not found in $RuntimeDir" }
$newLines = New-Object System.Collections.Generic.List[string]
$sawImportSite = $false
foreach ($line in @(Get-Content -LiteralPath $pth.FullName)) {
    if ($line -match '^#?\s*import\s+site\s*$') {
        if (-not $sawImportSite) {
            $newLines.Add('import site')
            $sawImportSite = $true
        }
    }
    else {
        $newLines.Add($line)
    }
}
if (-not $sawImportSite) { $newLines.Add('import site') }
if (-not ($newLines -contains 'Lib\site-packages')) { $newLines.Add('Lib\site-packages') }
# The embeddable Python pins sys.path in the ._pth file and does not add the
# current directory for `-c`/`-m`; add the bundle's backend directory explicitly.
if (-not ($newLines -contains '..\..\backend')) { $newLines.Add('..\..\backend') }
Set-Content -LiteralPath $pth.FullName -Value $newLines -Encoding ASCII

New-Item -ItemType Directory -Force -Path (Join-Path $RuntimeDir 'Lib\site-packages') | Out-Null
$PipSourcePython = ''
if ($InstallRequirements) {
    if (Test-Path -LiteralPath $VenvPython) { $PipSourcePython = $VenvPython }
    else {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if ($cmd) { $PipSourcePython = $cmd.Source }
    }
    if (-not $PipSourcePython) { Fail "No Python found to run pip. Install Python $PythonVersion x64 first." }
    $ver = (& $PipSourcePython -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>$null).Trim()
    if ($ver -ne $PythonVersion) { Fail "pip source Python is $ver, but runtime is $PythonVersion" }
    Write-Host "Installing requirements into runtime site-packages with $PipSourcePython"
    & $PipSourcePython -m pip install --disable-pip-version-check --no-warn-script-location --target (Join-Path $RuntimeDir 'Lib\site-packages') -r (Join-Path $BackendDir 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { Fail "pip install failed with exit code $LASTEXITCODE" }
}
else {
    if (-not (Test-Path -LiteralPath $VenvSitePackages)) {
        Fail "backend/.venv/Lib/site-packages not found. Create the backend venv, or rerun with -InstallRequirements."
    }
    if (Test-Path -LiteralPath $VenvPython) {
        $ver = (& $VenvPython -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>$null).Trim()
        if ($ver -ne $PythonVersion) { Fail "backend/.venv uses Python $ver, but runtime is $PythonVersion. Use a matching runtime or recreate the venv." }
    }
    Write-Host "Copying tested backend/.venv site-packages"
    Copy-DirContents -Source $VenvSitePackages -Destination (Join-Path $RuntimeDir 'Lib\site-packages')
}

# ---------------------------------------------------------------- backend
$OutBackend = Join-Path $OutputDir 'backend'
New-Item -ItemType Directory -Force -Path $OutBackend | Out-Null
Copy-Tree -Source (Join-Path $BackendDir 'app') -Destination (Join-Path $OutBackend 'app') -ExcludeDirs @('__pycache__', '.pytest_cache')
Copy-Tree -Source (Join-Path $BackendDir 'assets') -Destination (Join-Path $OutBackend 'assets') -ExcludeDirs @('__pycache__', '.pytest_cache')
Copy-Item -LiteralPath (Join-Path $BackendDir 'requirements.txt') -Destination (Join-Path $OutBackend 'requirements.txt') -Force
if (Test-Path -LiteralPath (Join-Path $BackendDir '.env.example')) {
    Copy-Item -LiteralPath (Join-Path $BackendDir '.env.example') -Destination (Join-Path $OutBackend '.env.example') -Force
}
if ($IncludeEnv) {
    $envFile = Join-Path $BackendDir '.env'
    if (-not (Test-Path -LiteralPath $envFile)) { Fail "backend/.env not found; -IncludeEnv needs it." }
    Copy-Item -LiteralPath $envFile -Destination (Join-Path $OutBackend '.env') -Force
    Write-Host "Included backend/.env (contains secrets; do not upload this build)."
}

# ---------------------------------------------------------------- frontend
Copy-Tree -Source $WebDistDir -Destination (Join-Path $OutputDir 'web\dist') -ExcludeDirs @()

# ---------------------------------------------------------------- reference code
if (Test-Path -LiteralPath (Join-Path $RepoRoot 'shared')) {
    Copy-Tree -Source (Join-Path $RepoRoot 'shared') -Destination (Join-Path $OutputDir 'shared') -ExcludeDirs @('__pycache__')
}
$DeviceDir = Join-Path $RepoRoot 'device'
if (Test-Path -LiteralPath $DeviceDir) {
    $OutDevice = Join-Path $OutputDir 'device'
    New-Item -ItemType Directory -Force -Path $OutDevice | Out-Null
    if (Test-Path -LiteralPath (Join-Path $DeviceDir 'audio_bridge')) {
        Copy-Tree -Source (Join-Path $DeviceDir 'audio_bridge') -Destination (Join-Path $OutDevice 'audio_bridge') -ExcludeDirs @('__pycache__', '.pytest_cache')
    }
    if (Test-Path -LiteralPath (Join-Path $DeviceDir 'tests')) {
        Copy-Tree -Source (Join-Path $DeviceDir 'tests') -Destination (Join-Path $OutDevice 'tests') -ExcludeDirs @('__pycache__', '.pytest_cache')
    }
    foreach ($name in @('config.example.yaml', 'requirements.txt')) {
        $p = Join-Path $DeviceDir $name
        if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination (Join-Path $OutDevice $name) -Force }
    }
    Write-Host "Copied device reference code (device/config/config.yaml intentionally excluded)."
}

# ---------------------------------------------------------------- launchers / docs
foreach ($name in @('start.bat', 'open_browser.ps1', 'allow_firewall.ps1', 'allow_firewall.bat', 'update_duck_url.ps1')) {
    $p = Join-Path $PSScriptRoot $name
    if (Test-Path -LiteralPath $p) {
        Copy-Item -LiteralPath $p -Destination (Join-Path $OutputDir $name) -Force
    }
}
$bundleReadme = Join-Path $PSScriptRoot 'BUNDLE_README.md'
if (Test-Path -LiteralPath $bundleReadme) {
    Copy-Item -LiteralPath $bundleReadme -Destination (Join-Path $OutputDir 'README.md') -Force
}

$gitCommit = ''
try {
    $gitCommit = (& git -C $RepoRoot rev-parse --short HEAD 2>$null).Trim()
}
catch { $gitCommit = 'unknown' }
$versionText = @"
Microduck Voice portable (Windows x64)
Build time: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')
Python runtime: $PythonVersion (embeddable)
Git commit: $gitCommit
Included backend/.env: $([bool]$IncludeEnv)
"@
Set-Content -LiteralPath (Join-Path $OutputDir 'VERSION.txt') -Value $versionText -Encoding UTF8

# ---------------------------------------------------------------- smoke import
$RuntimePython = Join-Path $RuntimeDir 'python.exe'
Write-Host "Checking imports with the embedded runtime"
& $RuntimePython -c "import fastapi, uvicorn, pydantic, dotenv, yaml, websockets, dashscope, cv2, numpy; print('runtime_imports_ok')"
if ($LASTEXITCODE -ne 0) { Fail "Embedded runtime import check failed." }
Push-Location (Join-Path $OutputDir 'backend')
try {
    & $RuntimePython -c "import app.main; print('backend_import_ok')"
    if ($LASTEXITCODE -ne 0) { Fail "Backend import check failed." }
}
finally { Pop-Location }

Write-Host ''
Write-Host "Portable folder created: $OutputDir"
Write-Host "Run: $OutputDir\start.bat"
if ($IncludeEnv) {
    Write-Host 'WARNING: backend/.env is included. Do not upload/share this folder publicly.'
}
