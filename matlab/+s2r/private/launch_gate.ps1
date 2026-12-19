# launch_gate.ps1 - the gate before every pbrt launch when renders run concurrently (S2R_MAX_PBRT > 1;
# called by s2r.renderLocal). It replaces host_preflight.ps1 + gpu_preflight.ps1 + renderLocal's VRAM check
# there (user 2026-12-17: the one-GPU-job rule is lifted, "no other pbrt" becomes this VRAM-total check).
# Planned with a validator: sim2real docs/pipelining.md.
#
# Every render in flight has a ledger entry (<Ledger>\entry_<matlabPID>_<ticks>.json), written here under a
# machine-wide mutex before pbrt starts and deleted by renderLocal after pbrt exits. Under the mutex:
#   1. drop entries whose MATLAB is gone; wait while entries >= MaxPbrt (or pbrt.exe processes >= MaxPbrt)
#   2. nvidia-smi must answer in 15 s (else FAIL: wedged driver)
#   3. VRAM: used_now + sum over entries of max(0, R_e - dedicated_e) + R_new <= card - 3 GiB, and
#      used_now + R_new <= card - 3 GiB. R = the kind's measured pbrt peak + 0.5 GiB (<RFile>); dedicated_e =
#      that entry's pbrt's own VRAM (WDDM counter \GPU Process Memory(pid_*)\Dedicated Usage), so memory a
#      pbrt has not allocated yet is still counted.
#   4. a kind never measured runs EXCLUSIVE: it waits for an empty ledger (a pending marker stops new
#      admissions meanwhile), reserves the whole budget, and renderLocal records its peak.
#   5. host: avail RAM >= H_new + 8 + outstanding, commit free >= H_new + 4 + outstanding, outstanding =
#      sum over entries of max(0, H_e - that pbrt's private bytes). H = the kind's measured peak of pbrt's
#      private bytes + 1.5 GiB (<RFile> host_gib, written by renderLocal), the lint estimate until then
#      (user 2026-12-19: the estimate is of VRAM, 23.3 GiB for a render that holds 14.1 GiB of host memory)
# Before the mutex: no NVIDIA driver / WHEA / Kernel-Power / BugCheck errors since boot (as gpu_preflight).
# Waits (re-checking every 2 s) while it does not fit; FAIL only on driver trouble or after WaitMin minutes.
# Prints progress lines, then "OK <used_MiB> <total_MiB> <reserved_GiB> <exclusive 0|1> <entry file>" or
# "FAIL <reason>".
param([string]$Ledger, [string]$RFile, [string]$Key, [string]$Scene, [double]$NeedGiB = 0,
      [int]$MaxPbrt = 2, [int]$MatlabPid, [int]$Gpu = 1, [double]$WaitMin = 120)
$ErrorActionPreference = 'Stop'
$reserveGiB = 3.0                         # lint.py VRAM_RESERVE_GIB (user 2026-12-08), applied to the sum
try {
    if ($Gpu) {
        $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
        $bad = Get-WinEvent -FilterHashtable @{LogName = 'System'; StartTime = $boot; Level = 1, 2} -ErrorAction SilentlyContinue |
            Where-Object { $_.ProviderName -match 'nvlddmkm|WHEA|Kernel-Power|BugCheck' }
        if ($bad) { "FAIL driver/power errors since boot: $(($bad | Select-Object -First 1).ProviderName)"; exit 1 }
    }
    # Ledger files are deleted by renderLocal without the mutex and the measured file is written by
    # MATLAB: a file can vanish or be half-written between listing and reading. Unreadable = skip it
    # (a vanished entry's render has finished; a half-written one is re-read on the next pass).
    function Read-JsonFile([string]$path) {
        try { Get-Content $path -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop } catch { $null }
    }
    . (Join-Path $PSScriptRoot 'find_pbrt.ps1')
    $pending = Join-Path $Ledger 'pending_exclusive.json'
    $mutex = New-Object System.Threading.Mutex($false, 'Local\s2r_launch_gate')
    $t0 = Get-Date; $lastWhy = ''
    while ($true) {
        try { [void]$mutex.WaitOne() } catch [System.Threading.AbandonedMutexException] { }   # acquired anyway
        $why = $null
        try {
            # re-read every pass: another worker may have measured this kind while we waited
            $R = $null; $hostNew = $NeedGiB
            if (Test-Path $RFile) {
                $rj = Read-JsonFile $RFile
                if ($rj -and $rj.r_gib) { $R = [double]$rj.r_gib }
                if ($rj -and $rj.host_gib) { $hostNew = [double]$rj.host_gib }
            }
            $exclusive = ($null -eq $R)
            $procs = @(Get-CimInstance Win32_Process)
            $alive = @{}; foreach ($p in $procs) { $alive[[int]$p.ProcessId] = $p }
            $entries = @()
            foreach ($f in @(Get-ChildItem $Ledger -Filter 'entry_*.json' -ErrorAction SilentlyContinue)) {
                $e = Read-JsonFile $f.FullName
                if ($null -eq $e) { continue }
                if (-not $alive.ContainsKey([int]$e.matlab_pid)) { Remove-Item $f.FullName -ErrorAction SilentlyContinue; continue }
                $e | Add-Member -NotePropertyName file -NotePropertyValue $f.FullName
                $entries += $e
            }
            if (Test-Path $pending) {                  # an exclusive launch is waiting: hold new admissions
                $pe = Read-JsonFile $pending           # written and removed only under the mutex
                if ($pe -and -not $alive.ContainsKey([int]$pe.matlab_pid)) { Remove-Item $pending; $pe = $null }
                # our own marker, but the kind got measured meanwhile: no longer exclusive
                if ($pe -and [int]$pe.matlab_pid -eq $MatlabPid -and -not $exclusive) { Remove-Item $pending; $pe = $null }
            } else { $pe = $null }
            $nPbrt = @($procs | Where-Object { $_.Name -eq 'pbrt.exe' }).Count
            if ($pe -and [int]$pe.matlab_pid -ne $MatlabPid) { $why = "waiting: an unmeasured render ($($pe.scene)) runs alone first" }
            elseif (@($entries | Where-Object { $_.exclusive }).Count) { $why = 'waiting: a render is being measured alone' }
            elseif ($exclusive -and ($entries.Count -or $nPbrt)) {
                if (-not $pe) { @{matlab_pid = $MatlabPid; scene = $Scene; key = $Key} | ConvertTo-Json | Set-Content $pending }
                $why = "waiting: $Scene is unmeasured, runs alone once ($($entries.Count) in flight)"
            }
            elseif ($entries.Count -ge $MaxPbrt -or $nPbrt -ge $MaxPbrt) { $why = "waiting: $($entries.Count) renders in flight (max $MaxPbrt)" }
            if (-not $why) {
                # each pbrt's own VRAM FIRST, the card's total after it (Get-Counter takes ~1 s, and a sequence
                # allocates ~9 GiB within 1-2 s): an allocation in between is then counted twice, which only
                # makes the gate wait. The other way round it would be missed and the card could be overfilled.
                $ded = @{}
                if ($entries.Count -and $Gpu) {
                    foreach ($s in (Get-Counter '\GPU Process Memory(*)\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples) {
                        if ($s.InstanceName -match '^pid_(\d+)_') { $ded[[int]$Matches[1]] += $s.CookedValue / 1GB }
                    }
                }
                # nvidia-smi responsiveness + used/total (a direct process with a 15 s guard, as gpu_preflight)
                $used = 0; $total = 0
                if ($Gpu) {
                    $tmp = [IO.Path]::GetTempFileName()
                    $p = Start-Process nvidia-smi -ArgumentList '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits' `
                        -NoNewWindow -PassThru -RedirectStandardOutput $tmp
                    if (-not $p.WaitForExit(15000)) { 'FAIL nvidia-smi did not answer in 15 s: GPU driver wedged, reboot'; exit 1 }
                    $smi = (Get-Content $tmp | Select-Object -First 1) -split ',\s*'; Remove-Item $tmp   # not $r: PowerShell names ignore case ($R)
                    $used = [double]$smi[0]; $total = [double]$smi[1]
                }
                # what an entry's pbrt already holds is in used / avail / commit: reserve only the rest
                # ([math]::Max(0, x) with an integer 0 rounds x to a whole number in PowerShell: write 0.0)
                $outVram = 0.0; $outHost = 0.0; $holds = @()
                foreach ($e in $entries) {
                    $pb = @(Find-Pbrt $procs ([int]$e.matlab_pid) ([string]$e.scene))
                    $d = 0.0; $priv = 0.0
                    foreach ($q in $pb) {
                        if ($ded.ContainsKey([int]$q.ProcessId)) { $d += $ded[[int]$q.ProcessId] }
                        $priv += [double]$q.PrivatePageCount / 1GB
                    }
                    $outVram += [math]::Max(0.0, [double]$e.r_gib - $d)
                    $hostE = if ($e.host_gib) { [double]$e.host_gib } else { [double]$e.est_gib }
                    $outHost += [math]::Max(0.0, $hostE - $priv)
                    $holds += '{0} holds {1:N1} VRAM, {2:N1} host' -f $e.scene, $d, $priv
                }
                $budget = $total / 1024 - $reserveGiB
                $rNew = if ($exclusive) { [math]::Max(0.0, $budget - $used / 1024) } else { $R }
                $usedG = $used / 1024
                if ($Gpu -and -not $exclusive -and (($usedG + $outVram + $rNew) -gt $budget -or ($usedG + $rNew) -gt $budget)) {
                    $why = "waiting: VRAM {0:N1} used + {1:N1} reserved + {2:N1} new > {3:N1} GiB" -f $usedG, $outVram, $rNew, $budget
                }
                # an unmeasured kind still gets the serial path's overflow model (user 2026-12-07):
                # 1.25 x the lint estimate + what is in use must fit the card
                if ($Gpu -and $exclusive -and -not $why -and ($used + 1.25 * $NeedGiB * 1024) -gt $total) {
                    $why = "waiting: unmeasured kind, 1.25 x {0:N1} GiB estimated + {1:N1} GiB in use > {2:N1} GiB VRAM" -f $NeedGiB, $usedG, ($total / 1024)
                }
                $os = Get-CimInstance Win32_OperatingSystem
                $avail = $os.FreePhysicalMemory / 1MB; $commit = $os.FreeVirtualMemory / 1MB
                if (-not $why -and $avail -lt ($hostNew + 8 + $outHost)) {
                    $why = "waiting: host RAM {0:N1} GiB available < {1:N1} need + 8 + {2:N1} reserved" -f $avail, $hostNew, $outHost
                }
                if (-not $why -and $commit -lt ($hostNew + 4 + $outHost)) {
                    $why = "waiting: commit {0:N1} GiB free < {1:N1} need + 4 + {2:N1} reserved" -f $commit, $hostNew, $outHost
                }
                if (-not $why) {
                    $entry = Join-Path $Ledger ("entry_{0}_{1}.json" -f $MatlabPid, (Get-Date).Ticks)
                    @{matlab_pid = $MatlabPid; scene = $Scene; key = $Key; est_gib = $NeedGiB; host_gib = $hostNew; r_gib = $rNew;
                      exclusive = $exclusive; started = (Get-Date -Format o)} | ConvertTo-Json | Set-Content $entry
                    if ($exclusive -and (Test-Path $pending)) { Remove-Item $pending }
                    $waited = ((Get-Date) - $t0).TotalSeconds
                    "admitted after {0:N1} s: VRAM {1:N1} used + {2:N1} reserved + {3:N1} new of {4:N1} GiB; host {5:N1} GiB avail, {6:N1} commit free; {7} in flight{8}" -f `
                        $waited, $usedG, $outVram, $rNew, $budget, $avail, $commit, $entries.Count, $(if ($exclusive) { '; EXCLUSIVE (unmeasured kind)' } else { '' })
                    "host reservation: {0:N1} outstanding + {1:N1} new GiB{2}" -f $outHost, $hostNew, $(if ($holds.Count) { '; ' + ($holds -join '; ') } else { '' })
                    "OK $used $total $([math]::Round($rNew, 3)) $([int]$exclusive) $entry"
                    exit 0
                }
            }
        } finally { $mutex.ReleaseMutex() }
        if ($why -ne $lastWhy) { $why; $lastWhy = $why }
        if (((Get-Date) - $t0).TotalMinutes -gt $WaitMin) { "FAIL gate waited $WaitMin min: $why"; exit 1 }
        Start-Sleep -Milliseconds 500        # a freed slot is reused within ~0.5 s (waiting passes are cheap)
    }
} catch { "FAIL $($_.Exception.Message)"; exit 1 }
finally {
    # giving up (time limit, wedged driver, error): do not leave our own 'runs alone' marker to hold up others
    if ($pending -and (Test-Path $pending)) {
        $mine = Read-JsonFile $pending
        if ($mine -and [int]$mine.matlab_pid -eq $MatlabPid) { Remove-Item $pending -ErrorAction SilentlyContinue }
    }
}
