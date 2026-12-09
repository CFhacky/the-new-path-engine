param(
    [ValidateSet('Prepare','Smoke','Tunnel','Claude')]
    [string]$Mode = 'Prepare',
    [string]$Original = (Join-Path $env:LOCALAPPDATA 'NewPathGM\hosted')
)

$ErrorActionPreference = 'Stop'
$Original = (Resolve-Path -LiteralPath $Original).Path
$base = Split-Path $Original
$python = Join-Path $base 'python-env\Scripts\python.exe'
$wrapper = Join-Path $PSScriptRoot 's076_hosted_wrapper.py'
$profileName = 'new-path-private-gm'
$profileDirectory = Join-Path $PSScriptRoot 'profiles'
$originalProfile = Join-Path (Join-Path $Original 'profiles') "$profileName.yaml"
$candidateProfile = Join-Path $profileDirectory "$profileName.yaml"
$payload = Join-Path $PSScriptRoot 'payload\scripts'

foreach ($required in @(
    $python, $wrapper, $originalProfile, (Join-Path $Original 'Initialize-U2ReadCredentials.ps1'),
    (Join-Path $Original 'production-fixture.py'), (Join-Path $payload 'gm_s076_hosted.py')
)) {
    if (!(Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "Missing additive candidate prerequisite: $required"
    }
}
if ($PSScriptRoot -eq $Original) {
    throw 'Place the candidate in a separate directory from the installed hosted files.'
}

function Read-InstalledCredential([string]$Name) {
    $path = Join-Path $Original "$Name.dpapi"
    $secured = (Get-Content -Raw -LiteralPath $path).Trim() | ConvertTo-SecureString
    return [PSCredential]::new($Name, $secured).GetNetworkCredential().Password
}

function Assert-PortFree([int]$Port) {
    $active = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
    if ($active) {
        throw "Port $Port is in use. Leave the existing service running."
    }
}

if ($Mode -eq 'Prepare') {
    $prior = Get-Content -Raw -LiteralPath $originalProfile
    $line = [regex]::new('(?m)^([ \t]*command:[ \t]*).+production-fixture\.py["'']?[ \t]*$')
    if ($line.Matches($prior).Count -ne 1) {
        throw 'The installed tunnel profile does not contain exactly one known fixture command.'
    }
    $run = '"{0}" "{1}"' -f $python.Replace('\', '/'), $wrapper.Replace('\', '/')
    $serialized = ConvertTo-Json -InputObject $run -Compress
    $new = $line.Replace($prior, [System.Text.RegularExpressions.MatchEvaluator]{
        param($match) $match.Groups[1].Value + $serialized
    })
    [System.IO.Directory]::CreateDirectory($profileDirectory) | Out-Null
    [System.IO.File]::WriteAllText($candidateProfile, $new, [System.Text.UTF8Encoding]::new($false))
    [pscustomobject][ordered]@{
        Status = 'prepared'
        Directory = $PSScriptRoot
        OriginalProfileHash = (Get-FileHash -LiteralPath $originalProfile -Algorithm SHA256).Hash
        CandidateProfileHash = (Get-FileHash -LiteralPath $candidateProfile -Algorithm SHA256).Hash
        InstalledFixtureHash = (Get-FileHash -LiteralPath (Join-Path $Original 'production-fixture.py') -Algorithm SHA256).Hash
    } | ConvertTo-Json -Compress
    exit 0
}

$env:GM_S076_ORIGINAL_HOSTED = $Original
$env:GM_S076_CANDIDATE_ENTRY = $wrapper
$settings = Get-Content -Raw -LiteralPath (Join-Path $base 'settings.json') | ConvertFrom-Json
$env:GM_TOOLS_SKILL_CACHE = $settings.GM_TOOLS_SKILL_CACHE
if (!$env:GM_TOOLS_SKILL_CACHE -or !(Test-Path -LiteralPath (Join-Path $env:GM_TOOLS_SKILL_CACHE 'manifest.json'))) {
    throw 'The existing verified skill cache is required.'
}
. (Join-Path $Original 'Initialize-U2ReadCredentials.ps1')

switch ($Mode) {
    'Smoke' {
        @'
import asyncio
import json
import os
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    variables = {name: os.environ[name] for name in (
        "GM_TOOLS_NOTION_TOKEN", "GM_HOSTED_U2_SEED", "GM_TOOLS_SKILL_CACHE",
        "GM_S076_ORIGINAL_HOSTED",
    )}
    params = StdioServerParameters(command=sys.executable, args=[os.environ["GM_S076_CANDIDATE_ENTRY"]], env=variables)
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            tools = {entry.name: entry for entry in (await client.list_tools()).tools}
            required = {"preview_gm_continuity", "preview_gm_rule", "read_gm_npc", "route_campaign_recovery"}
            if set(tools) != required or not tools["route_campaign_recovery"].annotations.readOnlyHint:
                raise RuntimeError("Candidate tool registry failed.")

            async def call(tool, args):
                result = await client.call_tool(tool, args)
                if result.isError:
                    raise RuntimeError(f"{tool} failed")
                return result.structuredContent or json.loads(result.content[0].text)

            wording = "Where are we at Skyreach, who is involved, and what is next? Hold the scene."
            denied = await call("route_campaign_recovery", {"scope": "hosted-acceptance", "request": wording})
            held = await call("route_campaign_recovery", {"scope": "universe-2-readonly", "request": wording})
            if denied["status"] != "not_configured" or held.get("status") not in {"prepared", "source_required", "collecting_sources"}:
                raise RuntimeError("Scope restriction or held route failed.")
            advance = held.get("time_advanced", held.get("time_advance"))
            if held.get("writes") != 0 or held.get("rolls") != 0 or advance not in (False, 0):
                raise RuntimeError("The candidate does not prove read-only recovery.")
            print(json.dumps({"tools": sorted(tools), "scope_restriction": denied["status"],
                              "held_route": held["status"], "writes": held["writes"],
                              "rolls": held["rolls"], "time_advance": advance}))

asyncio.run(main())
'@ | & $python -
        exit $LASTEXITCODE
    }
    'Tunnel' {
        if (!(Test-Path -LiteralPath $candidateProfile -PathType Leaf)) {
            throw 'Prepare the candidate-specific tunnel profile first.'
        }
        Assert-PortFree 8790
        $env:CONTROL_PLANE_API_KEY = Read-InstalledCredential 'platform-runtime-key'
        $bin = Get-ChildItem -LiteralPath (Join-Path $Original 'tunnel-client-v0.0.22') -Filter tunnel-client.exe -Recurse |
            Select-Object -First 1 -ExpandProperty FullName
        if (!$bin) { throw 'The approved Secure MCP Tunnel client is missing.' }
        & $bin run --profile $profileName --profile-dir $profileDirectory
        exit $LASTEXITCODE
    }
    'Claude' {
        Assert-PortFree 8789
        $env:GM_RELAY_URL = 'https://baen-private-gm-acceptance.onrender.com'
        $env:GM_RELAY_WORKER_KEY = Read-InstalledCredential 'relay-worker'
        $env:GM_HOSTED_CLAUDE_BEARER = Read-InstalledCredential 'relay-fixture'
        $worker = Join-Path $PSScriptRoot 'relay\private_mcp_relay.mjs'
        if (!(Test-Path -LiteralPath $worker -PathType Leaf)) {
            throw 'The reviewed candidate relay worker is required.'
        }
        $node = (Get-Command node -ErrorAction Stop).Source
        $backend = Start-Process -FilePath $python -ArgumentList @(('"' + $wrapper + '"'), '--http') -NoNewWindow -PassThru
        try {
            $deadline = [DateTime]::UtcNow.AddSeconds(20)
            do {
                if ($backend.HasExited) { throw 'The candidate HTTP backend stopped before opening its listener.' }
                $listener = Get-NetTCPConnection -State Listen -LocalPort 8789 -ErrorAction SilentlyContinue
                if (!$listener) { Start-Sleep -Milliseconds 250 }
            } while (!$listener -and [DateTime]::UtcNow -lt $deadline)
            if (!$listener) { throw 'The candidate HTTP backend did not open its private listener.' }
            & $node $worker worker
            exit $LASTEXITCODE
        } finally {
            if (!$backend.HasExited) { & taskkill.exe /PID $backend.Id /T /F | Out-Null }
        }
    }
}
