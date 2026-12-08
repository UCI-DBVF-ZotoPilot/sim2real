# gpu_preflight.ps1 - safe-to-launch check before a GPU pbrt render (called by piRenderLocalWin.m).
# Prints one line: "OK <used_MiB> <total_MiB>" or "FAIL <reason>". Never touches CUDA itself.
#   1. no pbrt.exe already running (one GPU job at a time; a second one only queues behind it)
#   2. nvidia-smi answers within 15 s (a hang = wedged driver: do NOT launch, reboot)
#   3. no NVIDIA driver / WHEA / Kernel-Power errors since boot (memory: crash vetting)
$ErrorActionPreference = 'Stop'
try {
    if (Get-Process pbrt -ErrorAction SilentlyContinue) { 'FAIL another pbrt.exe is running'; exit 1 }
    $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
    $bad = Get-WinEvent -FilterHashtable @{LogName = 'System'; StartTime = $boot} -ErrorAction SilentlyContinue |
        Where-Object { $_.ProviderName -match 'nvlddmkm|WHEA|Kernel-Power|BugCheck' -and $_.LevelDisplayName -in 'Error', 'Critical' }
    if ($bad) { "FAIL driver/power errors since boot: $(($bad | Select-Object -First 1).ProviderName)"; exit 1 }
    # quoted: PowerShell splits an unquoted a,b list into separate arguments
    $j = Start-Job { nvidia-smi '--query-gpu=memory.used,memory.total' '--format=csv,noheader,nounits' }
    if (-not (Wait-Job $j -Timeout 15)) { Stop-Job $j; 'FAIL nvidia-smi did not answer in 15 s: GPU driver wedged, reboot'; exit 1 }
    $r = (Receive-Job $j | Select-Object -First 1) -split ',\s*'
    "OK $($r[0]) $($r[1])"
} catch { "FAIL $($_.Exception.Message)"; exit 1 }
