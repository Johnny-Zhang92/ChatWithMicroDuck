# Removes the dedicated M1 backend firewall rule. Run elevated.
$ErrorActionPreference = 'Stop'
$name = 'Microduck-M1-Backend-8000'
$rules = Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue
if ($rules) {
    $rules | Remove-NetFirewallRule
    Write-Output "REMOVED $name"
} else {
    Write-Output "NOT_FOUND $name"
}
if (Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue) {
    Write-Output 'STILL_PRESENT'; exit 2
} else {
    Write-Output 'VERIFIED_ABSENT'
}
