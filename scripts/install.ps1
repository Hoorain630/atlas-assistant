<#
.SYNOPSIS
    One-shot installer for Atlas (no Poetry required).

.DESCRIPTION
    Verifies prerequisites, creates a .venv, installs the app + chosen extras,
    prompts for API keys (written to .env), and runs a first-run smoke test.

.PARAMETER Extras
    Comma-separated optional feature groups to install.
    Default: automation,vision,voice,desktop,web
    Others:  voice-streaming (wake word; pulls torch), spotify, google-calendar

.PARAMETER Pinned
    Install exact pinned versions from requirements-full.txt instead of resolving.

.PARAMETER Browser
    Also run 'playwright install chromium' (for the web browser plugin).

.PARAMETER NoKeys
    Skip the interactive API-key prompt (for automated / unattended installs).

.PARAMETER SkipSmoke
    Skip the first-run smoke test.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Extras "voice,desktop" -Browser
#>
[CmdletBinding()]
param(
    [string]$Extras = "automation,vision,voice,desktop,web",
    [switch]$Pinned,
    [switch]$Browser,
    [switch]$NoKeys,
    [switch]$SkipSmoke
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot          # repo root (scripts/..)
Set-Location $root

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "    [ok] $m"   -ForegroundColor Green }
function Warn($m) { Write-Host "    [warn] $m" -ForegroundColor Yellow }
function Die($m)  { Write-Host "    [error] $m" -ForegroundColor Red; exit 1 }

# --- 1. locate Python 3.13 -------------------------------------------------
Step "Locating Python 3.13"
# Try a range of ways Python 3.13 can be exposed (py launcher tag, versioned
# name, plain python) and verify the actual version of each - the PATH
# 'python' is often a different minor.
$pyLauncher = $null
foreach ($cand in @(@("py", "-3.13"), @("python3.13"), @("python"), @("python3"))) {
    $exe = $cand[0]
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    $pre = @($cand | Select-Object -Skip 1)
    try { $ver = & $exe @pre -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null } catch { $ver = "" }
    if ($ver -eq "3.13") { $pyLauncher = $cand; break }
}
if (-not $pyLauncher) {
    Die ("Python 3.13 not found on PATH (tried: py -3.13, python3.13, python, python3). " +
         "Install it (winget install Python.Python.3.13) or add your 3.13 to PATH, then re-run.")
}
$bootExe = $pyLauncher[0]; $bootPre = @($pyLauncher | Select-Object -Skip 1)
Ok "using $bootExe $($bootPre -join ' ')"

# --- 2. pre-install dependency check --------------------------------------
Step "Checking system prerequisites"
& $bootExe @bootPre "scripts\check_deps.py"
if ($LASTEXITCODE -ne 0) { Die "Prerequisite check failed (see above)." }

# --- 3. create the virtual environment ------------------------------------
Step "Creating virtual environment (.venv)"
$py = Join-Path $root ".venv\Scripts\python.exe"
if (Test-Path $py) {
    Ok ".venv already exists (reusing)"
} else {
    & $bootExe @bootPre -m venv .venv
    if (-not (Test-Path $py)) { Die "venv creation failed." }
    Ok ".venv created"
}

# --- 4. install dependencies ----------------------------------------------
Step "Installing dependencies (this can take a few minutes)"
& $py -m pip install --upgrade pip setuptools wheel | Out-Null
if ($Pinned) {
    & $py -m pip install -r requirements-full.txt
    & $py -m pip install -e . --no-deps
} else {
    $spec = if ($Extras.Trim()) { ".[$Extras]" } else { "." }
    Write-Host "    installing: $spec"
    & $py -m pip install -e $spec
}
if ($LASTEXITCODE -ne 0) { Die "pip install failed." }
Ok "package installed"

if ($Browser) {
    Step "Installing the Playwright Chromium browser"
    & $py -m playwright install chromium
    if ($LASTEXITCODE -eq 0) { Ok "chromium installed" } else { Warn "playwright install failed (web browser plugin will be unavailable)" }
}

# --- 5. API keys -> .env ---------------------------------------------------
if ($NoKeys) {
    Step "Skipping API-key prompt (-NoKeys)"
    Warn "Set keys later in .env or via 'assistant secrets set <KEY>'."
}
else {
Step "API keys (stored in .env; press Enter to skip any)"
$envFile = Join-Path $root ".env"
$vals = [ordered]@{}
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile) {
        if ($line -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)$') { $vals[$matches[1]] = $matches[2] }
    }
}
function Prompt-Key($name, $desc) {
    if ($vals[$name]) { Ok "$name already set (keeping)"; return }
    $v = Read-Host "    $name  ($desc)"
    if ($v.Trim()) { $vals[$name] = $v.Trim() }
}
Prompt-Key "GROQ_API_KEY"     "default LLM provider - recommended"
Prompt-Key "CARTESIA_API_KEY" "text-to-speech for voice mode - optional"
if ((Read-Host "    Add other provider keys (Anthropic/Gemini/OpenAI)? [y/N]") -match '^(y|yes)$') {
    Prompt-Key "ANTHROPIC_API_KEY" "optional"
    Prompt-Key "GEMINI_API_KEY"    "optional"
    Prompt-Key "OPENAI_API_KEY"    "optional"
}
$lines = "# Atlas secrets - do not commit. Env vars override config + secret store."
foreach ($k in $vals.Keys) { $lines += "`n$k=$($vals[$k])" }
Set-Content -Path $envFile -Value $lines -Encoding UTF8
Ok "wrote $envFile"
if (-not $vals["GROQ_API_KEY"]) { Warn "No GROQ_API_KEY set - chat will error until a provider key is configured." }
}

# --- 6. first-run smoke test ----------------------------------------------
if (-not $SkipSmoke) {
    Step "First-run smoke test"
    & $py scripts\check_deps.py --strict | Out-Null   # informational; don't fail install on warnings
    & $py -c "from assistant.core.container import Container; print('import OK')"
    if ($LASTEXITCODE -ne 0) { Die "Import smoke test failed." }
    & $py -m assistant --help | Out-Null
    if ($LASTEXITCODE -ne 0) { Die "CLI smoke test failed." }
    Ok "import + CLI OK"
}

# --- done ------------------------------------------------------------------
Write-Host "`nAtlas is installed." -ForegroundColor Green
Write-Host "Activate the venv, then run:" -ForegroundColor Green
Write-Host "    .\.venv\Scripts\Activate.ps1"
Write-Host "    assistant chat        # terminal chat"
Write-Host "    assistant desktop     # glass desktop UI (needs the 'desktop' extra)"
Write-Host "    assistant listen      # push-to-talk voice (needs the 'voice' extra + ffmpeg)"
Write-Host "See README.md for configuration, wake words, and adding plugins."
