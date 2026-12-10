[CmdletBinding()]
param([switch]$NoBrowser, [ValidateRange(1024, 65535)][int]$Port = 3220)

$ErrorActionPreference = 'Stop'
$lumenRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$lumenData = Join-Path $lumenRoot 'data'
$lumenUrl = "http://127.0.0.1:$Port"
$lumenLock = Join-Path $lumenData 'server.lock'
$lumenMutex = $null
$lumenOwnsMutex = $false

function Show-Lumen2Notice([string]$Message) {
    Write-Error -Message $Message -ErrorAction Continue
    if (-not $NoBrowser) {
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show($Message, 'Lumen 2', 'OK', 'Information')
    }
}

function Test-Lumen2Port {
    $client = New-Object Net.Sockets.TcpClient
    try {
        $connection = $client.ConnectAsync('127.0.0.1', $Port)
        if (-not $connection.Wait(600)) { return $false }
        return $client.Connected
    } catch { return $false } finally { $client.Dispose() }
}

function Get-Lumen2Instance {
    return Invoke-RestMethod -Uri "$lumenUrl/api/instance" -TimeoutSec 3 -ErrorAction Stop
}

function Assert-Lumen2Instance($Instance) {
    if ($Instance.app -ne 'lumen-si-2' -or $Instance.protocol -ne 2 -or -not $Instance.shutdownSupported -or -not $Instance.instanceId) {
        throw 'The service at Lumen 2''s address does not support this launcher. No process was stopped.'
    }
    if (-not [string]::Equals([IO.Path]::GetFullPath([string]$Instance.root), $lumenRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Another workspace is using Lumen 2''s address. It was left untouched.'
    }
    $recordedPid = 0
    if (-not (Test-Path -LiteralPath $lumenLock) -or -not [int]::TryParse((Get-Content -LiteralPath $lumenLock -Raw).Trim(), [ref]$recordedPid) -or $recordedPid -le 0 -or $recordedPid -ne $Instance.pid) {
        throw 'Lumen 2''s running instance and saved process record do not agree. No process was stopped.'
    }
}

try {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $identity = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($lumenRoot.ToLowerInvariant())))).Replace('-', '').Substring(0, 24) }
    finally { $sha.Dispose() }
    $lumenMutex = New-Object Threading.Mutex($false, "Local\LumenSI2-Launcher-$identity")
    try { $lumenOwnsMutex = $lumenMutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $lumenOwnsMutex = $true }
    if (-not $lumenOwnsMutex) { exit 0 }

    [void][IO.Directory]::CreateDirectory($lumenData)
    if (Test-Lumen2Port) {
        $previous = Get-Lumen2Instance
        Assert-Lumen2Instance $previous
        $previousProcess = Get-Process -Id ([int]$previous.pid) -ErrorAction Stop
        if ($previousProcess.ProcessName -ne 'node') { throw 'The recorded Lumen 2 process is not Node. It was left untouched.' }
        $previousStarted = $previousProcess.StartTime.ToUniversalTime().Ticks
        $previousProcess.Dispose()
        $state = Invoke-RestMethod -Uri "$lumenUrl/api/state" -TimeoutSec 5
        if (-not $state.csrf) { throw 'Lumen 2 did not provide its local restart token. No process was stopped.' }
        $receipt = Invoke-RestMethod -Uri "$lumenUrl/api/shutdown" -Method Post -TimeoutSec 160 -ContentType 'application/json' -Headers @{'X-Lumen-Token' = $state.csrf} -Body '{}'
        if (-not $receipt.saved -or -not $receipt.closing -or $receipt.instanceId -ne $previous.instanceId) {
            throw 'Lumen 2 did not confirm that memory was saved. A second instance will not be opened.'
        }
        $deadline = [DateTime]::UtcNow.AddSeconds(25)
        do {
            $sameProcess = $false
            $candidate = Get-Process -Id ([int]$previous.pid) -ErrorAction SilentlyContinue
            if ($candidate) {
                try { $sameProcess = $candidate.StartTime.ToUniversalTime().Ticks -eq $previousStarted }
                finally { $candidate.Dispose() }
            }
            if (-not $sameProcess -and -not (Test-Lumen2Port)) { break }
            Start-Sleep -Milliseconds 250
        } while ([DateTime]::UtcNow -lt $deadline)
        if ($sameProcess -or (Test-Lumen2Port)) { throw 'Lumen 2 is still closing. Wait a moment and click the icon again; no second instance was started.' }
    }

    if (Test-Path -LiteralPath $lumenLock) {
        $lockedPid = 0
        if (-not [int]::TryParse((Get-Content -LiteralPath $lumenLock -Raw).Trim(), [ref]$lockedPid) -or $lockedPid -le 0) {
            throw 'Lumen 2 has an uncertain process record. Nothing was removed or restarted.'
        }
        $lockedProcess = Get-Process -Id $lockedPid -ErrorAction SilentlyContinue
        if ($lockedProcess) { $lockedProcess.Dispose(); throw 'A recorded Lumen 2 instance is still running or starting. Wait and try again; it was left untouched.' }
    }
    $nodeCommand = Get-Command node.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1
    $nodePath = $nodeCommand.Source
    $nodeVersion = & $nodePath --version
    if ($LASTEXITCODE -ne 0 -or $nodeVersion -notmatch '^v(\d+)\.' -or [int]$Matches[1] -lt 24) { throw 'Lumen 2 needs Node.js 24 or newer.' }
    $oldPort = [Environment]::GetEnvironmentVariable('LUMEN2_PORT', 'Process')
    try {
        [Environment]::SetEnvironmentVariable('LUMEN2_PORT', [string]$Port, 'Process')
        $started = Start-Process -FilePath $nodePath -ArgumentList 'src/server.mjs' -WorkingDirectory $lumenRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $lumenData 'launcher-server.log') -RedirectStandardError (Join-Path $lumenData 'launcher-server-error.log')
    } finally { [Environment]::SetEnvironmentVariable('LUMEN2_PORT', $oldPort, 'Process') }
    $deadline = [DateTime]::UtcNow.AddSeconds(25)
    $ready = $false
    do {
        $started.Refresh()
        if ($started.HasExited) { throw "Lumen 2 could not start. See data\launcher-server-error.log in its folder." }
        try {
            $current = Get-Lumen2Instance
            Assert-Lumen2Instance $current
            if ($current.pid -ne $started.Id) { throw 'A different process answered at Lumen 2''s address.' }
            $ready = $true
        } catch { $lastStartupIssue = $_.Exception.Message }
        if ($ready) { break }
        Start-Sleep -Milliseconds 250
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $ready) { throw "Lumen 2 did not become ready in time. It was left running to protect its state. $lastStartupIssue" }
    [IO.File]::WriteAllText((Join-Path $lumenData 'last-launch.json'), (@{ instanceId = $current.instanceId; pid = $current.pid; startedAt = [DateTime]::UtcNow.ToString('o'); url = $lumenUrl } | ConvertTo-Json))
    if (-not $NoBrowser) { Start-Process -FilePath $lumenUrl }
    Write-Output "Lumen 2 is ready at $lumenUrl"
    $started.Dispose()
} catch {
    Show-Lumen2Notice $_.Exception.Message
    exit 1
} finally {
    if ($lumenOwnsMutex) { $lumenMutex.ReleaseMutex() }
    if ($lumenMutex) { $lumenMutex.Dispose() }
}
