# run.ps1 - start the Social Posts Tracker on http://127.0.0.1:5000
# Usage:  powershell -ExecutionPolicy Bypass -File .\run.ps1
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# 1. Stop any old server still holding the port (otherwise the browser keeps
#    hitting a stale process with old code - this caused a "videos missing" bug).
Get-CimInstance Win32_Process -Filter "Name like '%python%'" |
  Where-Object { $_.CommandLine -like '*app.py*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 500

# 2. Pick a Python that has Flask: local .venv, then the sibling venv, then py -3.
$localVenv  = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$siblingVenv = "D:\Track-system\Track-system--main\.venv\Scripts\python.exe"

if (Test-Path $localVenv) {
  $exe, $pre = $localVenv, @()
} elseif (Test-Path $siblingVenv) {
  $exe, $pre = $siblingVenv, @()
} else {
  $exe, $pre = "py", @("-3")
}

# 3. Make sure the dependencies are installed in that interpreter.
& $exe @pre -c "import flask, requests, openpyxl, yt_dlp" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "Installing requirements..." -ForegroundColor Cyan
  & $exe @pre -m pip install -r requirements.txt
}

# 4. First run: create .env from the example.
if (-not (Test-Path (Join-Path $PSScriptRoot ".env"))) {
  Copy-Item ".env.example" ".env"
  Write-Host "Created .env - put APIFY_TOKEN=... in it, then run again." -ForegroundColor Yellow
  exit 1
}

# 5. Start the app (keep this window open; Ctrl+C stops it).
Write-Host "Starting on http://127.0.0.1:5000 ..." -ForegroundColor Green
& $exe @pre app.py
