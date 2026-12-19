# host_peak.ps1 - peak private bytes (commit charge) of one render's pbrt, for the launch gate's host reservation.
# Started by s2r.renderLocal just before pbrt, only while the render's kind has no measured host figure. Holds a
# query handle on pbrt, waits for it to exit by itself and reads the peak Windows kept. Never stops anything.
#   writes <Out>.ready once it is looking, then <Out> with the peak in GiB (nothing if pbrt was not seen)
param([int]$MatlabPid, [string]$Scene, [string]$Out, [double]$FindSec = 120)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'find_pbrt.ps1')
Add-Type -Namespace S2R -Name Mem -MemberDefinition @'
[StructLayout(LayoutKind.Sequential)]
public struct Counters { public uint cb; public uint faults; public UIntPtr peakWs, ws, q1, q2, q3, q4, pagefile, peakPagefile; }
[DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);
[DllImport("kernel32.dll")] public static extern uint WaitForSingleObject(IntPtr h, uint ms);
[DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
[DllImport("psapi.dll")] static extern bool GetProcessMemoryInfo(IntPtr h, out Counters m, uint cb);
public static double PeakGiB(IntPtr h) {
    Counters m; uint n = (uint)Marshal.SizeOf(typeof(Counters));
    return GetProcessMemoryInfo(h, out m, n) ? m.peakPagefile.ToUInt64() / 1073741824.0 : 0.0;
}
'@
Set-Content "$Out.ready" 1
$t0 = Get-Date
$h = [IntPtr]::Zero
while ($h -eq [IntPtr]::Zero) {
    $found = @(Find-Pbrt @(Get-CimInstance Win32_Process -Filter "Name='pbrt.exe' OR Name='cmd.exe'") $MatlabPid $Scene)
    if ($found.Count) { $h = [S2R.Mem]::OpenProcess(0x101000, $false, [uint32]$found[0].ProcessId) }   # wait + limited query
    elseif (((Get-Date) - $t0).TotalSeconds -gt $FindSec) { exit 1 }
    else { Start-Sleep -Milliseconds 50 }
}
[void][S2R.Mem]::WaitForSingleObject($h, [uint32]::MaxValue)
$peak = [S2R.Mem]::PeakGiB($h)
[void][S2R.Mem]::CloseHandle($h)
if ($peak -gt 0) { $peak.ToString('F3', [Globalization.CultureInfo]::InvariantCulture) | Set-Content $Out }
