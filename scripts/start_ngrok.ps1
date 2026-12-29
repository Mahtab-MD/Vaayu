param(
  [int]$Port = 8001
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

# 1. Verify ngrok CLI is installed
$ngrokCmd = Get-Command ngrok -ErrorAction SilentlyContinue
if (-not $ngrokCmd) {
  Write-Host "ngrok is not installed yet." -ForegroundColor Yellow
  Write-Host "Install it with:  winget install Ngrok.Ngrok" -ForegroundColor Cyan
  Write-Host "Then sign in at https://dashboard.ngrok.com/get-started/your-authtoken and run:" -ForegroundColor Cyan
  Write-Host "  ngrok config add-authtoken YOUR_TOKEN_HERE" -ForegroundColor White
  exit 1
}

# 2. Load NGROK_AUTHTOKEN from .env if present (never prints token value)
$envFile = Join-Path $RepoRoot ".env"
if (Test-Path $envFile) {
  $line = Get-Content $envFile | Where-Object { $_ -match '^\s*NGROK_AUTHTOKEN\s*=' } | Select-Object -First 1
  if ($line) {
    $tok = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'")
    if ($tok -and -not $env:NGROK_AUTHTOKEN) {
      $env:NGROK_AUTHTOKEN = $tok
    }
  }
}

# 3. Check if Vaayu is already listening on $Port; remind if not
$listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
  Write-Host "Starting Vaayu server on http://127.0.0.1:$Port in a new window..." -ForegroundColor Cyan
  $pythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
  Start-Process -FilePath $pythonExe -ArgumentList "-m", "uvicorn", "server:app", "--port", "$Port" -WorkingDirectory $RepoRoot | Out-Null
  Start-Sleep -Seconds 3
}

# 4. Launch ngrok tunnel in background window and fetch live HTTPS URL
Write-Host "Starting ngrok HTTPS tunnel for port $Port..." -ForegroundColor Cyan
Start-Process -FilePath $ngrokCmd.Source -ArgumentList "http", "$Port" | Out-Null

$publicUrl = $null
for ($i = 0; $i -lt 15; $i++) {
  Start-Sleep -Seconds 1
  try {
    $res = Invoke-RestMethod -Uri "http://127.0.0.1:4040/api/tunnels" -TimeoutSec 2
    $httpsTunnel = $res.tunnels | Where-Object { $_.public_url -like "https://*" } | Select-Object -First 1
    if ($httpsTunnel) {
      $publicUrl = $httpsTunnel.public_url
      break
    }
  } catch { }
}

if ($publicUrl) {
  try { Set-Clipboard -Value $publicUrl } catch { }
  Write-Host ""
  Write-Host "Vaayu HTTPS URL (copied to clipboard):" -ForegroundColor Green
  Write-Host "  $publicUrl" -ForegroundColor White
  Write-Host ""
  Write-Host "Open that link on your phone -> click 'Visit Site' -> tap 'Install App'!" -ForegroundColor Cyan
  Write-Host "(Tip: Set ACCESS_CODE in .env before sharing publicly to protect API quota.)" -ForegroundColor Yellow
} else {
  Write-Host "Could not read ngrok tunnel URL from http://127.0.0.1:4040/api/tunnels." -ForegroundColor Yellow
  Write-Host "Check the ngrok window for errors (e.g., missing authtoken or another active ngrok session)." -ForegroundColor Yellow
}
