# gpu_preflight.ps1 - safe-to-launch check before a GPU pbrt render (called by s2r.renderLocal).
# Prints one line: "OK <used_MiB> <total_MiB>" or "FAIL <reason>". Never touches CUDA itself.
#   1. no pbrt.exe already running (one GPU job at a time; a second one only queues behind it)
#   2. nvidia-smi answers within 15 s (a hang = wedged driver: do NOT launch, reboot)
#   3. no NVIDIA driver / WHEA / Kernel-Power errors since boot (memory: crash vetting)
$ErrorActionPreference = 'Stop'
try {
    if (Get-Process pbrt -ErrorAction SilentlyContinue) { 'FAIL another pbrt.exe is running'; exit 1 }
    $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
    # Level 1 = Critical, 2 = Error, filtered in the query (same events as LevelDisplayName, checked
    # 2026-12-08: 1415 = 1415 over 3 days); the provider match is unchanged
    $bad = Get-WinEvent -FilterHashtable @{LogName = 'System'; StartTime = $boot; Level = 1, 2} -ErrorAction SilentlyContinue |
        Where-Object { $_.ProviderName -match 'nvlddmkm|WHEA|Kernel-Power|BugCheck' }
    if ($bad) { "FAIL driver/power errors since boot: $(($bad | Select-Object -First 1).ProviderName)"; exit 1 }
    # a direct process with the same 15 s guard, not Start-Job (which starts a second PowerShell: ~1 s)
    $tmp = [IO.Path]::GetTempFileName()
    $p = Start-Process nvidia-smi -ArgumentList '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits' `
        -NoNewWindow -PassThru -RedirectStandardOutput $tmp
    if (-not $p.WaitForExit(15000)) { 'FAIL nvidia-smi did not answer in 15 s: GPU driver wedged, reboot'; exit 1 }
    $r = (Get-Content $tmp | Select-Object -First 1) -split ',\s*'; Remove-Item $tmp
    "OK $($r[0]) $($r[1])"
} catch { "FAIL $($_.Exception.Message)"; exit 1 }
