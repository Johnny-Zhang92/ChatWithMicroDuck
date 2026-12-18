$ErrorActionPreference = 'Stop'
$existing = Get-NetFirewallRule -DisplayName 'Microduck-M0-TCP-Temp' -ErrorAction SilentlyContinue
if ($existing) {
    $existing | Remove-NetFirewallRule
}
New-NetFirewallRule -DisplayName 'Microduck-M0-TCP-Temp' `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort 18080-18081 `
    -RemoteAddress 192.168.1.111 -Profile Private `
    -Description 'Temporary M0 validation rule; delete after test' | Out-Null
$r = Get-NetFirewallRule -DisplayName 'Microduck-M0-TCP-Temp'
$r | Select-Object DisplayName,Enabled,Action,Profile | Format-List
Get-NetFirewallPortFilter -AssociatedNetFirewallRule $r | Select-Object Protocol,LocalPort | Format-List
Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $r | Select-Object RemoteAddress | Format-List
