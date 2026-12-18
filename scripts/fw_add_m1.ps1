# Adds the dedicated M1 backend rule (does NOT reuse the M0 rule).
# Run elevated (UAC) after user authorization. Only the Microduck IP can reach TCP 8000.
$ErrorActionPreference = 'Stop'
$name = 'Microduck-M1-Backend-8000'
Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 `
    -RemoteAddress 192.168.1.111 -Profile Private `
    -Description 'Microduck AI Companion M1 backend (device WebSocket), bound to the Microduck IP only' | Out-Null
$r = Get-NetFirewallRule -DisplayName $name
$r | Select-Object DisplayName,Enabled,Action,Profile | Format-List
Get-NetFirewallPortFilter -AssociatedNetFirewallRule $r | Select-Object Protocol,LocalPort | Format-List
Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $r | Select-Object RemoteAddress | Format-List
