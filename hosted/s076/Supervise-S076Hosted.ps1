param(
    [Parameter(Mandatory)]
    [ValidateSet('Tunnel', 'Claude')]
    [string]$Mode
)

$ErrorActionPreference = 'Stop'
$runner = Join-Path $PSScriptRoot 'Stage-S076Hosted.ps1'
if (!(Test-Path -LiteralPath $runner -PathType Leaf)) {
    throw 'The existing staged hosted runner is unavailable.'
}

$port = if ($Mode -eq 'Tunnel') { 8790 } else { 8789 }
$existing = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
if ($existing) {
    # A surviving launch must not compete with an existing tunnel or worker.
    Write-Output "$Mode listener is already bound. Existing process left in place."
    exit 0
}

$logs = Join-Path $PSScriptRoot 'logs'
[System.IO.Directory]::CreateDirectory($logs) | Out-Null
$stamp = '{0}-{1}' -f (Get-Date -Format 'yyyyMMddTHHmmss'), $PID
$processOptions = @{
    FilePath = Join-Path $PSHOME 'powershell.exe'
    ArgumentList = @('-NoProfile', '-File', ('"' + $runner + '"'), '-Mode', $Mode)
    NoNewWindow = $true
    WorkingDirectory = $PSScriptRoot
    PassThru = $true
    Wait = $true
    RedirectStandardOutput = Join-Path $logs "$stamp-$Mode.stdout"
    RedirectStandardError = Join-Path $logs "$stamp-$Mode.stderr"
}

# Wait keeps Task Scheduler's restart-on-failure policy attached to this launch.
$process = Start-Process @processOptions
exit $process.ExitCode
