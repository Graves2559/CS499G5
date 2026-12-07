$ErrorActionPreference = "Stop"

Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    & docker compose stop ollama
    if ($LASTEXITCODE -ne 0) {
        throw "Could not stop the containerized Ollama service."
    }

    try {
        $nativeOllama = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -TimeoutSec 3
    }
    catch {
        throw "Native Ollama is not responding at http://localhost:11434. Start the Ollama Windows app and try again."
    }

    $modelNames = @($nativeOllama.models | ForEach-Object { $_.name })
    if ($modelNames -notcontains "qwen2.5:7b") {
        Write-Warning "qwen2.5:7b is not installed in native Ollama. Install it with: ollama pull qwen2.5:7b"
    }

    & docker compose up -d postgres mongo
    if ($LASTEXITCODE -ne 0) {
        throw "Could not start the Postgres and MongoDB services."
    }

    $previousOllamaHost = $env:WI29_OLLAMA_HOST
    try {
        $env:WI29_OLLAMA_HOST = "http://host.docker.internal:11434"
        & docker compose up -d --build --no-deps wi29-server
        if ($LASTEXITCODE -ne 0) {
            throw "Could not build or start wi29-server."
        }
    }
    finally {
        if ($null -eq $previousOllamaHost) {
            Remove-Item Env:WI29_OLLAMA_HOST -ErrorAction SilentlyContinue
        }
        else {
            $env:WI29_OLLAMA_HOST = $previousOllamaHost
        }
    }

    $connected = $false
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        & docker compose exec -T wi29-server python -c "import urllib.request; urllib.request.urlopen('http://host.docker.internal:11434/api/tags', timeout=3).read()"
        if ($LASTEXITCODE -eq 0) {
            $connected = $true
            break
        }
        Start-Sleep -Seconds 2
    }

    if (-not $connected) {
        throw "The app is running, but the container cannot reach native Ollama. Set the Windows Ollama OLLAMA_HOST environment variable to 0.0.0.0:11434, restart Ollama, and allow Docker/WSL traffic through Windows Firewall."
    }

    Write-Host "Started wi29-server using native Ollama. Open http://localhost:8000."
}
finally {
    Pop-Location
}
