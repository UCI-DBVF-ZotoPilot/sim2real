# GPU test on the frozen grass pose (1344x840, 128 spp), one render at a time through the gates.
# Usage: gpu_grass.ps1 -Tags ref,ref2,k16   (tag -> build: ref*/s2r -> build_nir_s2r, kN -> build_nir_kN)
param([Parameter(Mandatory)][string]$Tags)
$ErrorActionPreference = 'Stop'
$d = "$env:USERPROFILE\AppData\Local\Temp\claude\2181a7ec59fffac7\342d8faf-359f-4cb2-91f8-a239b8526d4b\scratchpad"
$run = "$d\devfilm_test\run_gated.ps1"
$scene = "$d\ktest\scene\payload_grass.pbrt"
$out = "$d\ktest\grass"
New-Item -ItemType Directory -Force $out | Out-Null
foreach ($t in ($Tags -split ',')) {
    # tag = build name + optional run suffix (k16b = 2nd run of k16)
    $b = if ($t -like 'ref*') { 'build_nir_s2r' } else { 'build_nir_' + ($t -replace '^(k\d+).*$', '$1') }
    $exe = "$env:USERPROFILE\projects\pbrt-v4-cu129\$b\pbrt.exe"
    if (-not (Test-Path $exe)) { throw "no pbrt for tag $t at $exe" }
    Write-Output "=== $t ($b) $(Get-Date -Format HH:mm:ss)"
    & powershell -NoProfile -ExecutionPolicy Bypass -File $run -Exe $exe -Scene $scene -Out "$out\gpu_$t.exr" -MaxSamples 524288
    Select-String -Path "$out\gpu_$t.stdout.txt" -Pattern '\[sim2real\]' | ForEach-Object { $_.Line }
}
