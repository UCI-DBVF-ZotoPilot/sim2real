# run_pending_renders.ps1 - the render queue left after the 2026-12-06 GPU wedge. Resumable: rerun it
# and finished views are skipped (SkipDone). Each field: NIR render (GPU) -> visible-only ablation
# from the same EXRs (CPU) -> s2r.eval.field -> s2r.eval.compare_nir. Logs: work\renders\queue_<time>.log
#
#   powershell -ExecutionPolicy Bypass -File experiments\run_pending_renders.ps1 [-Fields a,b] [-Views v1,v2]
param(
    [string[]]$Fields = @('field_nir_base', 'field_rand1', 'field_rand2', 'field_rand3', 'field_rand4'),
    [string]$Views = 'H_30ft,ABC_30ft,S_overview_50ft,D_approach_tilt20',
    [string]$SmokeField = ''          # default: the first field (smoke-test the geometry about to render)
)
$Fields = @($Fields | ForEach-Object { $_ -split ',' } | Where-Object { $_ })   # -File passes "a,b" as ONE string
if (-not $SmokeField) { $SmokeField = $Fields[0] }
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$py = Join-Path $root '.venv\Scripts\python.exe'
$renders = Join-Path $root 'work\renders'
$log = Join-Path $renders ("queue_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))
$viewCell = "{'" + ($Views -split ',' -join "','") + "'}"          # MATLAB cell array of view names

# GPU safety (memory: crash vetting): no driver/power errors since boot, nvidia-smi answers, no stray pbrt.
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
$bad = Get-WinEvent -FilterHashtable @{LogName = 'System'; StartTime = $boot} -ErrorAction SilentlyContinue |
    Where-Object { $_.ProviderName -match 'nvlddmkm|WHEA|Kernel-Power|BugCheck' -and $_.LevelDisplayName -in 'Error', 'Critical' }
if ($bad) { $bad | Format-Table TimeCreated, ProviderName, Id -AutoSize; throw 'GPU/power errors since boot: vet them first' }
if (Get-Process pbrt -ErrorAction SilentlyContinue) { throw 'a pbrt process is already running' }
$j = Start-Job { nvidia-smi '--query-gpu=name,memory.used' '--format=csv,noheader' }   # quoted: PS splits a,b
if (-not (Wait-Job $j -Timeout 20)) { Stop-Job $j; throw 'nvidia-smi does not answer: the GPU is wedged, reboot first' }
"GPU: $(Receive-Job $j)" | Tee-Object -FilePath $log -Append
# host RAM: the largest lint estimate is ~8.3 GiB; refuse to start the queue into a paging machine
$hp = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'matlab\+s2r\private\host_preflight.ps1') -NeedGiB 9
"host: $hp" | Tee-Object -FilePath $log -Append
if ($LASTEXITCODE -ne 0) { throw "host RAM preflight failed: $hp" }

# Small first: one GPU view at 16 spp, then check the measured peak against the lint estimate
# before any full-size render (s2r.renderLocal logs work\renders\vram_log.csv).
"=== smoke test: $SmokeField H_30ft, GPU, 16 spp ===" | Tee-Object -FilePath $log -Append
$env:PBRT_DEVICE = 'gpu'
Remove-Item Env:PBRT_EXE -ErrorAction SilentlyContinue
matlab -batch "run('$root\startup_sim2real.m'); renderField('Field', '$SmokeField', 'Views', {'H_30ft'}, 'Spp', 16, 'OutTag', '_smoke')" *>> $log
if ($LASTEXITCODE -ne 0) { throw "smoke test failed (see $log)" }
$v = Import-Csv (Join-Path $renders 'vram_log.csv') | Select-Object -Last 1
$used = ([double]$v.peak_mib - [double]$v.baseline_mib) / 1024
"smoke: pbrt used ~$([math]::Round($used, 2)) GiB vs lint estimate $($v.est_gib) GiB in $($v.seconds) s" | Tee-Object -FilePath $log -Append
if ($used -gt 1.25 * [double]$v.est_gib) { throw 'measured GPU memory exceeds the lint estimate by >25%: recalibrate python/s2r/render/lint.py before full renders' }
Remove-Item Env:PBRT_DEVICE

foreach ($f in $Fields) {
    "=== $f ===" | Tee-Object -FilePath $log -Append
    Remove-Item Env:PBRT_EXE, Env:PBRT_DEVICE -ErrorAction SilentlyContinue
    matlab -batch "run('$root\startup_sim2real.m'); renderField('Field', '$f', 'Views', $viewCell, 'Spp', 256, 'SkipDone', true)" *>> $log
    if ($LASTEXITCODE -ne 0) { throw "renderField failed for $f (see $log)" }
    matlab -batch "run('$root\startup_sim2real.m'); nirAblation('Field', '$f', 'Views', $viewCell)" *>> $log
    if ($LASTEXITCODE -ne 0) { throw "nirAblation failed for $f (see $log)" }
    & $py -m s2r.eval.field "$renders\$f" "$renders\${f}_vis" *>> $log
    & $py -m s2r.eval.compare_nir "$renders\$f" *>> $log
    "done $f" | Tee-Object -FilePath $log -Append
}
Select-String -Path $log -Pattern '\[twin\]|\[ablation\]|done ' | ForEach-Object { $_.Line }
