[CmdletBinding()]
param(
    [string]$DuckIp = '10.89.136.4',
    [string]$DuckUser = 'radxa',
    [string]$LaptopIp = '',
    [string]$SshKey = '',
    [string]$RemoteConfig = '/home/radxa/microduck-ai-companion/device/config/config.yaml',
    [switch]$RestartBridge,
    [switch]$WhatIf
)
$ErrorActionPreference = 'Stop'

if (-not $LaptopIp) {
    $candidates = @(
        Get-NetIPConfiguration -ErrorAction SilentlyContinue |
            Where-Object { $_.IPv4Address -and $_.IPv4DefaultGateway } |
            ForEach-Object { $_.IPv4Address.IPAddress } |
            Where-Object { $_ -notmatch '^(127\.|169\.254\.)' }
    )
    if (-not $candidates -or $candidates.Count -eq 0) {
        throw 'Could not determine the laptop IP. Pass -LaptopIp <ip>.'
    }
    $LaptopIp = $candidates[0]
    if ($candidates.Count -gt 1) {
        Write-Host "Multiple candidate laptop IPs: $($candidates -join ', '); using $LaptopIp. Pass -LaptopIp to choose another."
    }
}

$url = "ws://${LaptopIp}:8000/ws/device"
Write-Host "Target: $DuckUser@$DuckIp  ->  $url"
if ($WhatIf) {
    Write-Host 'WhatIf: no SSH command was executed.'
    return
}

$ssh = Get-Command ssh -ErrorAction SilentlyContinue
if (-not $ssh) { throw 'OpenSSH client (ssh) was not found in PATH.' }

$remoteScript = @'
import pathlib, re
p = pathlib.Path('__CONFIG__')
url = '__URL__'
text = p.read_text(encoding='utf-8')
p.with_name(p.name + '.bak').write_text(text, encoding='utf-8')
new, n = re.subn(r'(?m)^(\s*url:\s*).*$', lambda m: m.group(1) + '"' + url + '"', text, count=1)
if n != 1:
    raise SystemExit('server.url line not found; config unchanged')
p.write_text(new, encoding='utf-8')
print('server.url updated:', url)
'@
$remoteScript = $remoteScript.Replace('__CONFIG__', $RemoteConfig).Replace('__URL__', $url)

$sshBase = @('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8')
if ($SshKey) { $sshBase += @('-i', $SshKey) }
$sshUpdateArgs = $sshBase + @("$DuckUser@$DuckIp", 'python3 -')

$remoteScript | & $ssh.Source @sshUpdateArgs
if ($LASTEXITCODE -ne 0) { throw "Remote config update failed (ssh exit $LASTEXITCODE)." }

if ($RestartBridge) {
    $startScript = "pkill -f '^python3 -u -m audio_bridge.main' || true; " +
        "cd /home/radxa/microduck-ai-companion/device && " +
        "nohup python3 -u -m audio_bridge.main --config '$RemoteConfig' " +
        ">> /home/radxa/microduck-ai-companion/logs/audio_bridge.nohup.log 2>&1 < /dev/null &"
    $sshExecArgs = $sshBase + @("$DuckUser@$DuckIp", $startScript)
    & $ssh.Source @sshExecArgs
    if ($LASTEXITCODE -ne 0) { throw "Could not restart audio_bridge (ssh exit $LASTEXITCODE)." }
    Write-Host 'audio_bridge restart requested. Check the duck log before starting a voice session.'
}
else {
    Write-Host 'Config updated. Start/restart audio_bridge on the duck for the new URL to take effect.'
}
