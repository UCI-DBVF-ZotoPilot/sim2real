# run_mix_bisect.ps1 - render scene/lint_tests/mix_bisect/t*.pbrt on CPU and GPU, one at a time, behind
# the host and GPU preflights. No timeout, no kill (GPU safety rules).
param([string]$Tests = 't1,t2,t3,t4,t5,t6')
$ErrorActionPreference = 'Continue'
$s = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$d = Join-Path $s 'lint_tests\mix_bisect'
$pbrt = Join-Path $env:USERPROFILE 'projects\pbrt-v4-cu129\build_nir\pbrt.exe'
$env:PBRT_MAX_SAMPLES = '524288'
Push-Location $d
foreach ($t in ($Tests -split ',')) {
    & $pbrt --nthreads 8 --outfile "${t}_cpu.exr" "$t.pbrt" 2>$null | Out-Null
    $h = & powershell -NoProfile -ExecutionPolicy Bypass -File "$s\host_preflight.ps1" -NeedGiB 0.2
    $g = & powershell -NoProfile -ExecutionPolicy Bypass -File "$s\gpu_preflight.ps1"
    if ($h -notlike 'OK*' -or $g -notlike 'OK*') { "preflight refused before $t GPU: $h / $g"; break }
    & $pbrt --gpu --outfile "${t}_gpu.exr" "$t.pbrt" 2>$null | Out-Null
    "$t cpu+gpu exit $LASTEXITCODE"
}
Pop-Location
Remove-Item Env:PBRT_MAX_SAMPLES
