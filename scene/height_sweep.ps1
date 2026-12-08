# height_sweep.ps1 - run the full twin (render -> distortion -> blur -> sensor -> MJPEG) at a series
# of camera heights, from 30 ft down to just above the payload. Results: scene/renders/sweep/h_<m>/
#   powershell -File scene/height_sweep.ps1 [-Heights 9.144,5,2] [-Spp 32]
param([double[]]$Heights = @(9.144, 7.0, 5.0, 3.5, 2.5, 1.75, 1.25, 0.9), [int]$Spp = 32)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $here '..\.venv\Scripts\python.exe'
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;$env:PATH"
$env:PREVIEW = '0'; $env:SPP = "$Spp"
foreach ($h in $Heights) {
    $tag = 'h_{0:00.00}m' -f $h
    $dst = Join-Path $here "..\work\renders\sweep\$tag"
    New-Item -ItemType Directory -Force $dst | Out-Null
    & $py (Join-Path $here 'write_pbrt_scene.py') --height-m $h | Out-Null
    $t = Measure-Command {
        matlab -batch "try, run('$here\render_payload.m'), catch e, disp(getReport(e)), exit(1), end" 2>&1 |
            Select-String 'pbrt finished|optics\]|sensor:|Error' | ForEach-Object { "  $($_.Line.Trim())" } | Write-Host
    }
    Copy-Item (Join-Path $here '..\work\renders\payload_scene\*.png') $dst -Force
    & $py (Join-Path $here 'mjpeg_stage.py') (Join-Path $dst '2_sensor_dn.png') | Select-Object -First 1 | ForEach-Object { "  $_" }
    "{0}: done in {1:N0} s" -f $tag, $t.TotalSeconds
}
& $py (Join-Path $here 'write_pbrt_scene.py') --height-m 9.144 | Out-Null   # leave the default scene in place
