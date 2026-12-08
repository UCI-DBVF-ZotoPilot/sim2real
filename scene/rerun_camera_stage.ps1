# rerun_camera_stage.ps1 - re-run only the camera model (twinRender after pbrt) on saved radiance.exr
# files, then the visible-only ablation, evaluation and comparison. No pbrt, no GPU.
# Use after any change to the optics/sensor model.
#   powershell -ExecutionPolicy Bypass -File %USERPROFILE%\projects\dbvf_studies\sim2real\scene\rerun_camera_stage.ps1
param(
    [string[]]$Fields = @('field_nir_base', 'field_rand1', 'field_rand2', 'field_rand3', 'field_rand4'),
    [string]$Views = 'H_30ft,ABC_30ft,S_overview_50ft,D_approach_tilt20'
)
$Fields = @($Fields | ForEach-Object { $_ -split ',' } | Where-Object { $_ })   # -File passes "a,b" as ONE string
$ErrorActionPreference = 'Continue'   # PS 5.1: 2>&1 on a native exe turns stderr into errors; check $LASTEXITCODE instead
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path (Split-Path -Parent $here) '.venv\Scripts\python.exe'
$log = Join-Path $here ("..\work\renders\camstage_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))
function Write-Log($s) { $s | Out-File -FilePath $log -Append -Encoding utf8; $s }   # UTF-8, not UTF-16

$hp = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $here 'host_preflight.ps1') -NeedGiB 2
Write-Log "host: $hp"
if ($LASTEXITCODE -ne 0) { throw "host RAM preflight failed: $hp" }
foreach ($f in $Fields) {
    Write-Log "=== $f ==="
    $env:FIELD = $f; $env:VIEWS = $Views; $env:SPP = '256'; $env:REUSE_EXR = '1'
    Remove-Item Env:SKIPDONE, Env:OUTTAG, Env:PBRT_DEVICE -ErrorAction SilentlyContinue
    matlab -batch "run('$here\render_field.m')" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "camera stage failed for $f (see $log)" }
    matlab -batch "run('$here\nir_ablation.m')" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "nir_ablation failed for $f (see $log)" }
    & $py "$here\evaluate_field.py" "$here\..\work\renders\$f" "$here\..\work\renders\${f}_vis" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    & $py "$here\compare_nir.py" "$here\..\work\renders\$f" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "compare_nir failed for $f (see $log)" }
    Write-Log "done $f"
}
Remove-Item Env:REUSE_EXR
