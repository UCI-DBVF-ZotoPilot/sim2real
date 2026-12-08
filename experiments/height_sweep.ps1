# height_sweep.ps1 - run the full twin (render -> distortion -> blur -> sensor -> MJPEG) at a series
# of camera heights, from 30 ft down to just above the payload. Results: work/renders/sweep/h_<m>/
#   powershell -File experiments/height_sweep.ps1 [-Heights 9.144,5,2] [-Spp 32]
param([double[]]$Heights = @(9.144, 7.0, 5.0, 3.5, 2.5, 1.75, 1.25, 0.9), [int]$Spp = 32)
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$py = Join-Path $root '.venv\Scripts\python.exe'
$renders = Join-Path $root 'work\renders'
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;$env:PATH"
foreach ($h in $Heights) {
    $tag = 'h_{0:00.00}m' -f $h
    $dst = Join-Path $renders "sweep\$tag"
    New-Item -ItemType Directory -Force $dst | Out-Null
    & $py -m s2r.scene.payload_ground --height-m $h | Out-Null
    $t = Measure-Command {
        matlab -batch "try, run('$root\startup_sim2real.m'); renderPayload('Spp', $Spp), catch e, disp(getReport(e)), exit(1), end" 2>&1 |
            Select-String 'pbrt finished|optics\]|sensor:|Error' | ForEach-Object { "  $($_.Line.Trim())" } | Write-Host
    }
    Copy-Item (Join-Path $renders 'payload_scene\*.png') $dst -Force
    & $py -m s2r.camera.mjpeg (Join-Path $dst '2_sensor_dn.png') | Select-Object -First 1 | ForEach-Object { "  $_" }
    "{0}: done in {1:N0} s" -f $tag, $t.TotalSeconds
}
& $py -m s2r.scene.payload_ground --height-m 9.144 | Out-Null   # leave the default scene in place
