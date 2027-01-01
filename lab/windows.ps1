<#
Prepare a Windows laptop for the lab. Run in PowerShell as administrator,
from the project folder:

  powershell -ExecutionPolicy Bypass -File lab\windows.ps1 A       Fatimah's laptop
  powershell -ExecutionPolicy Bypass -File lab\windows.ps1 B       Sidrah's laptop
  powershell -ExecutionPolicy Bypass -File lab\windows.ps1 block   drop ANNOUNCE replies
  powershell -ExecutionPolicy Bypass -File lab\windows.ps1 unblock
  powershell -ExecutionPolicy Bypass -File lab\windows.ps1 undo    remove all of it

Add  -Ethernet "Name"  if the wired adapter is not called Ethernet.
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('A', 'B', 'block', 'unblock', 'undo')][string]$Action,
    [string]$Ethernet = 'Ethernet'
)
$ErrorActionPreference = 'Stop'

$conf = @{}
foreach ($line in Get-Content (Join-Path $PSScriptRoot 'lab.conf')) {
    if ($line -match '^\s*([A-Z0-9_]+)=(.*)$') { $conf[$Matches[1]] = $Matches[2].Trim() }
}
if ($conf['G'] -notmatch '^\d{1,3}$' -or [int]$conf['G'] -gt 255) {
    throw 'Set G in lab\lab.conf to your group number (0 to 255).'
}
$net = '10.1.' + [int]$conf['G']
$lanB = "$net.0/27"
$group = 'LANTalk lab'
$blockName = 'LANTalk drop ANNOUNCE'

function Remove-LabRules {
    Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue | Remove-NetFirewallRule
}

function Add-LabRules {
    Remove-LabRules
    New-NetFirewallRule -DisplayName 'LANTalk ping' -Group $group -Direction Inbound `
        -Protocol ICMPv4 -IcmpType 8 -RemoteAddress "$net.0/24" -Action Allow | Out-Null
    New-NetFirewallRule -DisplayName 'LANTalk discovery' -Group $group -Direction Inbound `
        -Protocol UDP -RemotePort $conf['UDP_PORT'] -RemoteAddress "$net.0/24" -Action Allow | Out-Null
}

switch ($Action) {
    'A' {
        $hostOnly = Get-NetIPAddress -IPAddress "$net.35" -ErrorAction SilentlyContinue
        if (-not $hostOnly) {
            throw "Set the VirtualBox host-only adapter to $net.35, mask 255.255.255.240, first."
        }
        Add-LabRules
        Get-NetRoute -DestinationPrefix $lanB -ErrorAction SilentlyContinue |
            Remove-NetRoute -Confirm:$false
        New-NetRoute -DestinationPrefix $lanB -NextHop "$net.33" `
            -InterfaceIndex $hostOnly.InterfaceIndex | Out-Null
        # R1 uses this port through the bridge. Windows must not join LAN-B itself,
        # or traffic could go around R1.
        Disable-NetAdapterBinding -Name $Ethernet -ComponentID ms_tcpip
        "Laptop A is ready: $lanB goes through R1 at $net.33."
    }
    'B' {
        Add-LabRules
        Set-NetIPInterface -InterfaceAlias $Ethernet -AddressFamily IPv4 -Dhcp Enabled
        $card = Get-NetAdapter -Name $Ethernet
        'Laptop B is ready. Turn Wi-Fi off during the lab.'
        'CLIENT_B_MAC=' + $card.MacAddress.Replace('-', ':').ToLower()
        'Link speed: ' + $card.LinkSpeed
    }
    'block' {
        # A block rule wins over the allow rule above.
        New-NetFirewallRule -DisplayName $blockName -Group $group -Direction Inbound `
            -Protocol UDP -RemotePort $conf['UDP_PORT'] -Action Block | Out-Null
        'ANNOUNCE replies are now dropped.'
    }
    'unblock' {
        Remove-NetFirewallRule -DisplayName $blockName
        'ANNOUNCE replies get through again.'
    }
    'undo' {
        Remove-LabRules
        Get-NetRoute -DestinationPrefix $lanB -ErrorAction SilentlyContinue |
            Where-Object NextHop -eq "$net.33" | Remove-NetRoute -Confirm:$false
        Enable-NetAdapterBinding -Name $Ethernet -ComponentID ms_tcpip
        'Lab settings removed.'
    }
}
