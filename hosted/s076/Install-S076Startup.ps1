param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$supervisor = Join-Path $PSScriptRoot 'Supervise-S076Hosted.ps1'
if (!(Test-Path -LiteralPath $supervisor -PathType Leaf)) {
    throw 'The candidate startup supervisor is unavailable.'
}

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$settingsOptions = @{
    RestartCount = 3
    RestartInterval = New-TimeSpan -Minutes 1
    MultipleInstances = 'IgnoreNew'
    StartWhenAvailable = $true
    ExecutionTimeLimit = [TimeSpan]::Zero
    AllowStartIfOnBatteries = $true
    DontStopIfGoingOnBatteries = $true
}
$settings = New-ScheduledTaskSettingsSet @settingsOptions
$powershell = Join-Path $PSHOME 'powershell.exe'
$startup = @()

foreach ($mode in @('Tunnel', 'Claude')) {
    $name = "New Path S076 $mode"
    $arguments = '-NoProfile -WindowStyle Hidden -File "{0}" -Mode {1}' -f $supervisor, $mode
    $action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $PSScriptRoot
    $existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
    if ($existing -and ((@($existing.Actions)).Count -ne 1
                -or $existing.Actions[0].Execute -ne $action.Execute
                -or $existing.Actions[0].Arguments -ne $action.Arguments
                -or $existing.Actions[0].WorkingDirectory -ne $action.WorkingDirectory
                -or $existing.Principal.UserId -notin @($identity.Name, $identity.User.Value))) {
        throw "Existing task '$name' is not owned by this candidate. It was not changed."
    }
    $startup += [pscustomobject]@{Name = $name; Action = $action; Existing = $existing}
}

if ($Remove) {
    foreach ($spec in $startup) {
        if ($spec.Existing) {
            Unregister-ScheduledTask -TaskName $spec.Name -TaskPath '\' -Confirm:$false
        }
    }
    exit 0
}

$created = @()
try {
    foreach ($spec in $startup) {
        if (!$spec.Existing) {
            $taskOptions = @{
                Action = $spec.Action
                Principal = $principal
                Trigger = $trigger
                Settings = $settings
                Description = 'Starts the existing private S076 hosted candidate after this user signs in.'
            }
            $task = New-ScheduledTask @taskOptions
            Register-ScheduledTask -TaskName $spec.Name -TaskPath '\' -InputObject $task | Out-Null
            $created += $spec.Name
        }
    }
    $evidence = foreach ($spec in $startup) {
        $actual = Get-ScheduledTask -TaskName $spec.Name -TaskPath '\'
        $triggers = @($actual.Triggers)
        if ($actual.Principal.LogonType.ToString() -ne 'Interactive' -or $actual.Principal.RunLevel.ToString() -ne 'Limited'
                -or $triggers.Count -ne 1 -or $triggers[0].CimClass.CimClassName -ne 'MSFT_TaskLogonTrigger'
                -or $triggers[0].UserId -notin @($identity.Name, $identity.User.Value)
                -or !$triggers[0].Enabled -or !$actual.Settings.Enabled
                -or $actual.Settings.RestartCount -ne 3 -or $actual.Settings.RestartInterval -ne 'PT1M'
                -or $actual.Settings.MultipleInstances.ToString() -ne 'IgnoreNew') {
            throw "Task '$($spec.Name)' did not retain the same-user logon and restart settings."
        }
        [pscustomobject]@{
            task = $actual.TaskName
            state = $actual.State.ToString()
            identity = 'same installed user'
            logon = 'interactive only'
            restart_attempts = $actual.Settings.RestartCount
            restart_interval = $actual.Settings.RestartInterval
            created = $spec.Name -in $created
        }
    }
    $evidence | ConvertTo-Json -Depth 3 -Compress
} catch {
    foreach ($name in $created) {
        Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm:$false -ErrorAction SilentlyContinue
    }
    throw
}
