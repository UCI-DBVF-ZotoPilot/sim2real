# host_preflight.ps1 - host-RAM gate before ANY pbrt launch, CPU or GPU (called by piRenderLocalWin.m
# and run_pending_renders.ps1). Prints "OK <avail_GiB> <commit_free_GiB>" or "FAIL <reason>".
# Why: on 2026-12-06 host RAM sat at 99% (31.1/31.4 GB) with the disk paging at 100%. Starting a
# render into that state thrashes the machine, and on WDDM a CUDA managed allocation also needs host
# backing. Rule: never launch unless physical RAM AND commit charge both have room for the job.
#   -NeedGiB  memory the job may need (lint estimate); a fixed 4 GiB is added for MATLAB/ISET + the OS
param([double]$NeedGiB = 0)
$ErrorActionPreference = 'Stop'
try {
    $os = Get-CimInstance Win32_OperatingSystem                       # KB units
    $availGiB = $os.FreePhysicalMemory / 1MB
    $c = Get-Counter '\Memory\Committed Bytes', '\Memory\Commit Limit'
    $commitFreeGiB = ($c.CounterSamples[1].CookedValue - $c.CounterSamples[0].CookedValue) / 1GB
    $want = $NeedGiB + 4
    $a = [math]::Round($availGiB, 1); $f = [math]::Round($commitFreeGiB, 1)
    if ($availGiB -lt $want) {
        "FAIL host RAM: $a GiB available, need $([math]::Round($want, 1)) GiB. Top users: " +
        ((Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 3 |
            ForEach-Object { "$($_.ProcessName) $([math]::Round($_.WorkingSet64 / 1GB, 1))G" }) -join ', ') +
        '. Also check WSL/Hyper-V VMs (Get-Counter "\Hyper-V VM Vid Partition(*)\Physical Pages Allocated")'
        exit 1
    }
    if ($commitFreeGiB -lt $want) { "FAIL commit charge: $f GiB free, need $([math]::Round($want, 1)) GiB"; exit 1 }
    "OK $a $f"
} catch { "FAIL $($_.Exception.Message)"; exit 1 }
