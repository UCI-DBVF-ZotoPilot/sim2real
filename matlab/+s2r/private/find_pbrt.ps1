# Find-Pbrt - the pbrt.exe of one render in flight (dot-sourced by launch_gate.ps1 and host_peak.ps1).
#   -Procs      Get-CimInstance Win32_Process
#   -MatlabPid  the render's MATLAB
#   -Scene      the render's name in the ledger: <base>, or <base>_seq for a sequence
# s2r.renderLocal has two launch chains:
#   one frame   MATLAB -> cmd.exe -> pbrt.exe
#   sequence    MATLAB -> cmd.exe (start /b, gone at once) -> cmd.exe running <base>_seq.cmd -> pbrt.exe,
#               so MATLAB is not an ancestor any more and pbrt is known by its batch file. Scene folders are
#               per worker, so the names are unique among renders in flight.
function Find-Pbrt($Procs, [int]$MatlabPid, [string]$Scene) {
    $by = @{}
    foreach ($p in $Procs) { $by[[int]$p.ProcessId] = $p }
    foreach ($q in $Procs) {
        if ($q.Name -ne 'pbrt.exe') { continue }
        $par = $by[[int]$q.ParentProcessId]
        if ($null -eq $par -or $par.Name -ne 'cmd.exe') { continue }
        if ($par.CreationDate -gt $q.CreationDate) { continue }          # a reused process id
        $mine = if ($Scene -like '*_seq') { "$($par.CommandLine)".Contains('\' + $Scene + '.cmd') }
                else { [int]$par.ParentProcessId -eq $MatlabPid }
        if ($mine) { $q }
    }
}
