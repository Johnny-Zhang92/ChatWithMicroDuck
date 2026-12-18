$ErrorActionPreference = 'Stop'
$rules = Get-NetFirewallRule -DisplayName 'Microduck-M0-TCP-Temp' -ErrorAction SilentlyContinue
if ($rules) {
    $rules | Remove-NetFirewallRule
    Write-Output 'REMOVED Microduck-M0-TCP-Temp'
} else {
    Write-Output 'NOT_FOUND Microduck-M0-TCP-Temp'
}
$check = Get-NetFirewallRule -DisplayName 'Microduck-M0-TCP-Temp' -ErrorAction SilentlyContinue
if ($check) { Write-Output 'STILL_PRESENT'; exit 2 } else { Write-Output 'VERIFIED_ABSENT' }
