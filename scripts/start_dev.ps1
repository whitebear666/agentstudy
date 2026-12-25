param(
    [int]$ApiPort = 8000,
    [int]$WebPort = 5173
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Frontend = Join-Path $Root "frontend"

function Stop-PortProcess {
    param([int]$Port, [ValidateSet("Api", "Web")][string]$Kind)
    $connections = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    foreach ($processId in ($connections | Select-Object -ExpandProperty OwningProcess -Unique)) {
        $process = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $processId" -ErrorAction Stop
        $commandLine = [string]$process.CommandLine
        $isProjectProcess = $false
        if ($Kind -eq "Api") {
            $isProjectProcess = ($process.ExecutablePath -ieq $Python) -and
                ($commandLine -match "(?i)(-m\s+uvicorn|uvicorn\.exe)") -and
                ($commandLine -match "api_server:app")
        } else {
            $viteEntry = Join-Path $Frontend "node_modules\vite\bin\vite.js"
            $isProjectProcess = ($commandLine -like "*$viteEntry*") -and
                ($commandLine -match "(?i)--port\s+$Port(?:\s|$)")
        }

        if (!$isProjectProcess) {
            throw "Port $Port is occupied by an unrecognized process (PID $processId). It was not stopped; stop it manually or choose another port."
        }
        Write-Host "Stopping this project's previous $Kind process on port $Port (PID $processId)"
        Stop-Process -Id $processId -Force
    }
}

function Test-Http {
    param([string]$Url)
    try {
        return (Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5).StatusCode
    } catch {
        return "DOWN"
    }
}

function Wait-ForHttp {
    param([string]$Url, [int]$Attempts = 20)
    for ($attempt = 0; $attempt -lt $Attempts; $attempt++) {
        if ((Test-Http $Url) -eq 200) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

if (!(Test-Path $Python)) {
    throw "Python venv not found: $Python. Create it first, then install requirements.txt."
}

if (!(Test-Path (Join-Path $Frontend "node_modules"))) {
    Write-Host "frontend/node_modules not found. Running npm install..."
    Start-Process -FilePath "npm.cmd" -ArgumentList @("install") -WorkingDirectory $Frontend -Wait -NoNewWindow
}

$env:VITE_API_PROXY_TARGET = "http://127.0.0.1:$ApiPort"
$allowedOrigins = @($env:MEAL_AGENT_ALLOWED_ORIGINS -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$allowedOrigins += "http://127.0.0.1:$WebPort", "http://localhost:$WebPort"
$env:MEAL_AGENT_ALLOWED_ORIGINS = ($allowedOrigins | Select-Object -Unique) -join ","

Write-Host "检查默认模型接口配置..."
& $Python (Join-Path $Root "scripts\check_qwen_key.py")
if ($LASTEXITCODE -ne 0) {
    Write-Warning "没有可初始化的默认模型接口；继续启动，本地规则功能仍可使用。"
}

Stop-PortProcess -Port $ApiPort -Kind Api
Stop-PortProcess -Port $WebPort -Kind Web

Write-Host "Starting FastAPI on http://127.0.0.1:$ApiPort"
$ApiLog = Join-Path $env:TEMP "meal-agent-api-$ApiPort.log"
$ApiErrorLog = Join-Path $env:TEMP "meal-agent-api-$ApiPort-error.log"
Start-Process -FilePath $Python -ArgumentList @("-m", "uvicorn", "api_server:app", "--host", "127.0.0.1", "--port", "$ApiPort") -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $ApiLog -RedirectStandardError $ApiErrorLog

if (!(Wait-ForHttp "http://127.0.0.1:$ApiPort/api/health")) {
    $detail = if (Test-Path $ApiErrorLog) { Get-Content $ApiErrorLog -Raw } else { "no stderr log" }
    throw "FastAPI did not start. See $ApiErrorLog`n$detail"
}

Write-Host "Starting Vite on http://127.0.0.1:$WebPort"
$ViteLog = Join-Path $env:TEMP "meal-agent-vite-$WebPort.log"
$ViteErrorLog = Join-Path $env:TEMP "meal-agent-vite-$WebPort-error.log"
Start-Process -FilePath "npm.cmd" -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "$WebPort") -WorkingDirectory $Frontend -WindowStyle Hidden -RedirectStandardOutput $ViteLog -RedirectStandardError $ViteErrorLog

if (!(Wait-ForHttp "http://127.0.0.1:$WebPort") -or !(Wait-ForHttp "http://127.0.0.1:$WebPort/api/health")) {
    $detail = if (Test-Path $ViteErrorLog) { Get-Content $ViteErrorLog -Raw } else { "no stderr log" }
    throw "Vite or its API proxy did not start. See $ViteErrorLog`n$detail"
}
$webStatus = Test-Http "http://127.0.0.1:$WebPort"
$proxyStatus = Test-Http "http://127.0.0.1:$WebPort/api/health"

Write-Host ""
Write-Host "Development services are ready."
Write-Host "- API: http://127.0.0.1:$ApiPort"
Write-Host "- Web: http://127.0.0.1:$WebPort"
Write-Host "- API docs: http://127.0.0.1:$ApiPort/docs"
Write-Host "- Web status: $webStatus"
Write-Host "- API proxy status: $proxyStatus"
