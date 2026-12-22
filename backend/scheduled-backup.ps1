# Run on a dedicated, secured Windows account with a trusted checkout.
[CmdletBinding()]
param([Parameter(Mandatory)][ValidateSet('Install', 'Run', 'Check')][string]$Mode)

$ErrorActionPreference = 'Stop'
$homeDir = Join-Path $env:LOCALAPPDATA 'GGU Hostels'
$settingsFile = Join-Path $homeDir 'daily-backup.xml'
$python = (Resolve-Path (Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe')).Path
$scriptPath = Join-Path $PSScriptRoot 'backup_job.py'

function Invoke-EncryptedSnapshot($Settings, [string]$Operation) {
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $python
    $start.Arguments = '-E -s "' + $scriptPath + '" ' + $Operation
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    foreach ($key in @($start.EnvironmentVariables.Keys)) {
        if ($key -like 'PG*' -or $key -eq 'DATABASE_URL') {
            $start.EnvironmentVariables.Remove($key)
        }
    }
    $child = [System.Diagnostics.Process]::Start($start)
    try {
        foreach ($item in @($Settings.Url, $Settings.Passphrase)) {
            $secret = [System.Net.NetworkCredential]::new('', [Security.SecureString]$item)
            $child.StandardInput.WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($secret.Password)))
        }
        $child.StandardInput.Close()
        $child.WaitForExit()
        if ($child.ExitCode -ne 0) { throw 'Encrypted backup failed. Check the recovery guide.' }
    } finally {
        $child.StandardInput.Close()
        $child.Dispose()
    }
}

if ($Mode -eq 'Install') {
    $taskName = 'GGU Hostels Daily Backup'
    if (Test-Path -LiteralPath $settingsFile) { throw 'Already configured. Follow the rotation procedure.' }
    $null = New-Item -ItemType Directory -Path $homeDir -Force
    $null = Read-Host 'Copy the restricted Render DATABASE_URL now. Press Enter without pasting'
    try {
        $url = ConvertTo-SecureString (Get-Clipboard -Raw).Trim() -AsPlainText -Force
    } finally {
        Set-Clipboard -Value 'Cleared'
    }
    $password = Read-Host 'Enter your saved backup passphrase (at least 16 characters)' -AsSecureString
    $again = Read-Host 'Repeat the passphrase' -AsSecureString
    if ([Net.NetworkCredential]::new('', $password).Password -cne [Net.NetworkCredential]::new('', $again).Password) {
        throw 'Passphrases differ.'
    }
    $settings = [PSCustomObject]@{Url=$url; Passphrase=$password}
    Invoke-EncryptedSnapshot $settings 'run'
    # Windows Export-Clixml encrypts SecureStrings for the current user and computer with DPAPI.
    $settings | Export-Clixml -LiteralPath $settingsFile -NoClobber
    Invoke-EncryptedSnapshot (Import-Clixml -LiteralPath $settingsFile) 'check'
    $shell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $action = New-ScheduledTaskAction -Execute $shell -Argument ('-NoProfile -NonInteractive -File "' + $PSCommandPath + '" -Mode Run')
    $trigger = New-ScheduledTaskTrigger -Daily -At '02:00'
    $options = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 30)
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $options -Principal $principal
} else {
    Invoke-EncryptedSnapshot (Import-Clixml -LiteralPath $settingsFile) $Mode.ToLowerInvariant()
}
