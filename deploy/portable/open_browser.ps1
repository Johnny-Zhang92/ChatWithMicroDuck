$ErrorActionPreference = 'SilentlyContinue'
$url = 'http://127.0.0.1:8000/'
$health = 'http://127.0.0.1:8000/api/health'
for ($i = 0; $i -lt 60; $i++) {
    try {
        $r = Invoke-WebRequest -Uri $health -UseBasicParsing -TimeoutSec 1
        if ($r.StatusCode -eq 200) { break }
    }
    catch { }
    Start-Sleep -Milliseconds 500
}
Start-Process $url
