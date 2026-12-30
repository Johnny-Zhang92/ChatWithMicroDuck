[CmdletBinding()]
param(
    [string]$DuckIp = '10.89.136.4',
    [int]$Port = 8000,
    [string]$RuleName = 'MicroduckVoice-Backend-8000'
)
$ErrorActionPreference = 'Stop'

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error 'Please run this script as Administrator (right-click the .bat, Run as administrator).'
    exit 1
}

$existing = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
if ($existing) {
    $existing | Remove-NetFirewallRule
}

New-NetFirewallRule -DisplayName $RuleName `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
    -RemoteAddress $DuckIp -Profile Private `
    -Description 'Microduck Voice laptop backend WebSocket/UI (restricted to the Microduck IP)' | Out-Null

Write-Host "Firewall rule '$RuleName' created: TCP $Port from $DuckIp (Private profile)."
Get-NetFirewallRule -DisplayName $RuleName | Select-Object DisplayName, Enabled, Action, Profile | Format-List
Get-NetFirewallAddressFilter -AssociatedNetFirewallRule (Get-NetFirewallRule -DisplayName $RuleName) | Select-Object RemoteAddress | Format-List
