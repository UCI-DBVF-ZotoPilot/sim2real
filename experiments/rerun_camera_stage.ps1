# rerun_camera_stage.ps1 - re-run only the camera model (s2r.twinRender after pbrt) on saved radiance.exr
# files, then the visible-only ablation, evaluation and comparison. No pbrt, no GPU.
# Use after any change to the optics/sensor model.
#   powershell -ExecutionPolicy Bypass -File experiments\rerun_camera_stage.ps1 [-Fields a,b] [-Views v1,v2]
param(
    [string[]]$Fields = @('field_nir_base', 'field_rand1', 'field_rand2', 'field_rand3', 'field_rand4'),
    [string]$Views = 'H_30ft,ABC_30ft,S_overview_50ft,D_approach_tilt20'
)
$Fields = @($Fields | ForEach-Object { $_ -split ',' } | Where-Object { $_ })   # -File passes "a,b" as ONE string
$ErrorActionPreference = 'Continue'   # PS 5.1: 2>&1 on a native exe turns stderr into errors; check $LASTEXITCODE instead
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$py = Join-Path $root '.venv\Scripts\python.exe'
$renders = Join-Path $root 'work\renders'
$log = Join-Path $renders ("camstage_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))
$viewCell = "{'" + ($Views -split ',' -join "','") + "'}"          # MATLAB cell array of view names
function Write-Log($s) { $s | Out-File -FilePath $log -Append -Encoding utf8; $s }   # UTF-8, not UTF-16

$hp = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'matlab\+s2r\private\host_preflight.ps1') -NeedGiB 2
Write-Log "host: $hp"
if ($LASTEXITCODE -ne 0) { throw "host RAM preflight failed: $hp" }
Remove-Item Env:PBRT_DEVICE -ErrorAction SilentlyContinue
foreach ($f in $Fields) {
    Write-Log "=== $f ==="
    matlab -batch "run('$root\startup_sim2real.m'); renderField('Field', '$f', 'Views', $viewCell, 'Spp', 256, 'ReuseExr', true)" 2>&1 |
        Out-File -FilePath $log -Append -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "camera stage failed for $f (see $log)" }
    matlab -batch "run('$root\startup_sim2real.m'); nirAblation('Field', '$f', 'Views', $viewCell)" 2>&1 |
        Out-File -FilePath $log -Append -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "nirAblation failed for $f (see $log)" }
    & $py -m s2r.eval.field "$renders\$f" "$renders\${f}_vis" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    & $py -m s2r.eval.compare_nir "$renders\$f" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "compare_nir failed for $f (see $log)" }
    Write-Log "done $f"
}
