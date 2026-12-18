<#
.SYNOPSIS
  Sets up a Windows 11 + NVIDIA RTX 50-series machine to render the DBVF digital twin with exactly the
  reference laptop's toolchain: Git, GitHub CLI, Python 3.14.7, Visual Studio + MSVC 14.44, CUDA 12.9.0,
  OptiX 8.0.0 (you download it), GSL via vcpkg, MATLAB R2026b + toolboxes (MathWorks mpm), ISETCam,
  ISET3d, the three DBVF repos, our pbrt-v4 NIR build, the Python venv and the machine config.

.DESCRIPTION
  Run it in a NORMAL (not elevated) PowerShell, so the repos and the venv belong to you. Installers that
  need admin rights (Git, Python, Visual Studio, CUDA, MATLAB) ask through Windows' UAC prompt: about 6
  prompts on a fresh machine. Every stage first checks whether its job is already done and skips if so,
  so re-running is safe. Steps only you can do (driver, OptiX download, MATLAB sign-in) are listed at the
  end as NEEDS YOU; the stages that don't depend on them still run. Do those, then run it again.
  It never renders anything and never touches the GPU beyond reading nvidia-smi. Sign-ins (NVIDIA
  developer, MathWorks) are done by you in your browser or in MATLAB.

  Log: <Root>\_setup\setup_log_<time>.txt. Downloads: <Root>\_setup\downloads (outside every repo).

.PARAMETER Root
  Parent folder for everything. Default: $env:USERPROFILE\projects
.PARAMETER CheckOnly
  Only report what is present and what would be installed. Needs no admin rights. Run this first.
.PARAMETER Stage
  Run only these stages (names as printed by -CheckOnly).
.PARAMETER PbrtDir
  Where the pbrt-v4 source and build go. Default: <Root>\pbrt-v4-s2r
.PARAMETER VcpkgDir
  Where vcpkg goes. Default: <Root>\vcpkg

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\setup_workstation.ps1 -CheckOnly
  powershell -ExecutionPolicy Bypass -File .\setup_workstation.ps1
#>
[CmdletBinding()]
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'projects'),
    [switch]$CheckOnly,
    [string[]]$Stage,
    [string]$PbrtDir,
    [string]$VcpkgDir
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

# ---- pinned versions (the reference laptop, verified 2026-12-15) ---------------------------------
$PIN = @{
    PythonWinget = 'Python.Python.3.14'; PythonVersion = '3.14.7'
    CudaUrl      = 'https://developer.download.nvidia.com/compute/cuda/12.9.0/local_installers/cuda_12.9.0_576.02_windows.exe'
    CudaBytes    = 3556838488
    CudaRoot     = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.9'
    OptixRoot    = 'C:\ProgramData\NVIDIA Corporation\OptiX SDK 8.0.0'
    OptixPage    = 'https://developer.nvidia.com/designworks/optix/downloads/legacy'
    MinDriver    = [version]'576.02'
    VcpkgCommit  = '2b79905a'
    IsetcamCommit = '111564fa'; Iset3dCommit = 'b26f005'
    PbrtBase     = 'db02147'
    PbrtTree     = '9b82980d91413ea464d48a9bd1146c8bdd4b0de3'
    MatlabRelease = 'R2026b'
    MatlabRoot   = 'C:\Program Files\MATLAB\R2026b'
    MpmUrl       = 'https://www.mathworks.com/mpm/win64/mpm'
    MatlabProducts = @('MATLAB', 'Image_Processing_Toolbox', 'Signal_Processing_Toolbox',
        'Statistics_and_Machine_Learning_Toolbox', 'Computer_Vision_Toolbox',
        'Navigation_Toolbox', 'UAV_Toolbox', 'ROS_Toolbox',
        # R2026b no longer ships Java; s2r.renderLocal needs it (id from MathWorks' mpm-input-r2026b.txt)
        'MATLAB_Support_for_OpenJDK')
    OpenCV       = 'opencv-python==5.1.0.95'
    NoReply      = '46701665+sam6fa50@users.noreply.github.com'
}
# CUDA subpackages: the toolkit without the display driver, profilers, Nsight or docs.
$CUDA_PKGS = @('nvcc','cudart','nvrtc','nvrtc_dev','nvjitlink','nvfatbin','nvtx','thrust','cuobjdump',
    'nvdisasm','nvprune','cuxxfilt','cupti','nvml_dev','cuda_profiler_api','sanitizer','cublas','cublas_dev',
    'curand','curand_dev','visual_studio_integration') | ForEach-Object { "${_}_12.9" }

# The three DBVF repos sit side by side; this script lives in sim2real\setup\windows.
$Sim     = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Studies = Split-Path $Sim -Parent
if (-not $PbrtDir)  { $PbrtDir  = Join-Path $Root 'pbrt-v4-s2r' }
if (-not $VcpkgDir) { $VcpkgDir = Join-Path $Root 'vcpkg' }
$Iset    = Join-Path $Root 'isetcam'
$Iset3d  = Join-Path $Root 'iset3d'
$Work    = Join-Path $Root '_setup'
$Dl      = Join-Path $Work 'downloads'
$GslRoot = Join-Path $VcpkgDir 'installed\x64-windows-static-md'
$PbrtExe = Join-Path $PbrtDir 'build_nir_k16\pbrt.exe'
$Venv    = Join-Path $Sim '.venv\Scripts\python.exe'
$MatlabExe = Join-Path $PIN.MatlabRoot 'bin\matlab.exe'

# ---- helpers --------------------------------------------------------------------------------------
function Write-Step([string]$m) { Write-Host "`n=== $m" -ForegroundColor Cyan }
function Write-Ok([string]$m)   { Write-Host "  ok    $m" -ForegroundColor Green }
function Write-Todo([string]$m) { Write-Host "  TODO  $m" -ForegroundColor Yellow }
function Stop-Setup([string]$m) { Write-Host "  STOP  $m" -ForegroundColor Red; throw "setup stopped: $m" }
function Update-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Test-Admin {
    ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}
function Invoke-Native([string]$exe, [string[]]$argv) {
    Write-Host "  > $exe $($argv -join ' ')" -ForegroundColor DarkGray
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { Stop-Setup "$exe exited with $LASTEXITCODE" }
}
function Invoke-Elevated([string]$exe, [string[]]$argv, [int[]]$okCodes = @(0)) {
    # One UAC prompt; the installer runs in its own window. Returns when it finishes.
    Write-Host "  > (admin) $exe $($argv -join ' ')" -ForegroundColor DarkGray
    $p = Start-Process -FilePath $exe -ArgumentList $argv -Verb RunAs -Wait -PassThru
    if ($p.ExitCode -notin $okCodes) { Stop-Setup "$exe exited with $($p.ExitCode)" }
}
function Request-User([string]$m) { throw "NEEDS YOU: $m" }
function Get-Download([string]$url, [string]$name, [string]$signer, [long]$bytes = 0) {
    New-Item -ItemType Directory -Force $Dl | Out-Null
    $f = Join-Path $Dl $name
    if (-not (Test-Path $f) -or ($bytes -and (Get-Item $f).Length -ne $bytes)) {
        Write-Host "  downloading $url" -ForegroundColor DarkGray
        Invoke-Native 'curl.exe' @('-L', '--fail', '--retry', '3', '-o', $f, $url)
    }
    if ($bytes -and (Get-Item $f).Length -ne $bytes) { Stop-Setup "$name has the wrong size" }
    $sig = Get-AuthenticodeSignature $f
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch $signer) {
        Stop-Setup "$name is not validly signed by $signer ($($sig.Status))"
    }
    Write-Ok "$name downloaded, signed by $signer"
    $f
}
function Find-VS {
    $vswhere = 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path $vswhere)) { return $null }
    foreach ($p in (& $vswhere -all -products * -property installationPath)) {
        if (Get-ChildItem (Join-Path $p 'VC\Tools\MSVC') -Directory -Filter '14.44.*' -ErrorAction SilentlyContinue) { return $p }
    }
    return $null
}
function Get-GitTree([string]$dir) { (& git -C $dir rev-parse 'HEAD^{tree}' 2>$null) }
function Test-Python314 {
    # The py launcher can exist without any Python ("No installed Python found!" on stderr). Under
    # Windows PowerShell 5.1 with $ErrorActionPreference = 'Stop', a native command's stderr is a
    # terminating error even with 2>$null, so ask with errors downgraded and treat failure as "no".
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) { return $false }
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $v = (& py -3.14 --version 2>$null) | Out-String } catch { $v = '' } finally { $ErrorActionPreference = $eap }
    $v -match '3\.14'
}

# ---- stages: each is @{Name; Test = {done?}; Run = {install}} --------------------------------------
$stages = [ordered]@{}

$stages['gpu'] = @{
    Test = {
        $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
        if (-not $smi) { return $false }
        $q = (& nvidia-smi --query-gpu=name,driver_version,compute_cap,memory.total --format=csv,noheader) -split ',\s*'
        Write-Host "  GPU: $($q -join ' | ')"
        ([version]$q[1] -ge $PIN.MinDriver) -and ([double]$q[2] -ge 12.0)
    }
    Run = { Request-User "Install the current NVIDIA Game Ready or Studio driver (>= $($PIN.MinDriver)) from nvidia.com yourself, reboot, then re-run. Plug the monitor into the motherboard if it has an integrated GPU. Leave TDR and GPU scheduling at their Windows defaults." }
}
$stages['disk'] = @{
    Test = {
        $drv = (Split-Path -Qualifier $Root).TrimEnd(':')
        $free = [math]::Round((Get-PSDrive $drv).Free / 1GB)
        $c = [math]::Round((Get-PSDrive C).Free / 1GB)
        $needC = 0   # GB still to install on C: (VS ~15, CUDA ~10 incl. installer, MATLAB + toolboxes ~35, slack 20)
        if (-not (Find-VS)) { $needC += 15 }
        if (-not (Test-Path (Join-Path $PIN.CudaRoot 'bin\nvcc.exe'))) { $needC += 10 }
        if (-not (Test-Path $MatlabExe)) { $needC += 35 }
        if ($needC) { $needC += 20 }
        $needRoot = 30   # repos, ISET, pbrt build, vcpkg, renders of the remaining sweep
        if (Test-Path $PbrtExe) { $needRoot = 5 }
        Write-Host "  free: C: $c GB (need $needC GB), $drv`: $free GB (need $needRoot GB under Root)"
        ($c -ge $needC) -and ($free -ge $needRoot)
    }
    Run = { Stop-Setup 'Free up disk space, then re-run.' }
}
$stages['git-gh-python'] = @{
    Test = {
        Update-Path
        $py = Test-Python314
        [bool](Get-Command git -ErrorAction SilentlyContinue) -and [bool](Get-Command gh -ErrorAction SilentlyContinue) -and $py
    }
    Run = {
        $common = @('--exact', '--silent', '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity')
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Invoke-Native 'winget' (@('install', '--id', 'Git.Git') + $common) }
        if (-not (Get-Command gh -ErrorAction SilentlyContinue))  { Invoke-Native 'winget' (@('install', '--id', 'GitHub.cli') + $common) }
        $py = Test-Python314
        if (-not $py) { Invoke-Native 'winget' (@('install', '--id', $PIN.PythonWinget, '--version', $PIN.PythonVersion, '--scope', 'machine') + $common) }
        Update-Path
    }
}
$stages['visual-studio'] = @{
    Test = { [bool](Find-VS) }
    Run = {
        $cfg = Join-Path $PSScriptRoot 'vs_components.vsconfig'
        $setup = 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\setup.exe'
        $vswhere = 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
        $existing = $null
        if (Test-Path $vswhere) { $existing = & $vswhere -latest -products * -property installationPath }
        if ($existing) {
            Write-Host "  adding MSVC 14.44 + CMake tools to $existing"
            Invoke-Elevated $setup @('modify', '--installPath', "`"$existing`"", '--config', "`"$cfg`"",
                '--passive', '--norestart', '--wait') @(0, 3010)
        } else {
            Invoke-Native 'winget' @('install', '--id', 'Microsoft.VisualStudio.Community', '--exact',
                '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity',
                '--override', "--passive --wait --norestart --config `"$cfg`"")
        }
    }
}
$stages['cuda-12.9.0'] = @{
    Test = {
        $nvcc = Join-Path $PIN.CudaRoot 'bin\nvcc.exe'
        (Test-Path $nvcc) -and ((& $nvcc --version) -match 'V12\.9\.41')
    }
    Run = {
        $f = Get-Download $PIN.CudaUrl 'cuda_12.9.0_576.02_windows.exe' 'NVIDIA' $PIN.CudaBytes
        Write-Host '  installing the CUDA 12.9.0 toolkit (no display driver); this takes several minutes'
        Invoke-Elevated $f (@('-s') + $CUDA_PKGS + @('-n'))
    }
}
$stages['optix-8.0.0'] = @{
    Test = { Test-Path (Join-Path $PIN.OptixRoot 'include\optix.h') }
    Run = {
        Start-Process $PIN.OptixPage
        Request-User ("OptiX SDK 8.0.0 needs your NVIDIA developer sign-in. In the page just opened, download " +
            "'OptiX SDK 8.0.0' for Windows, run its installer with the default folder ($($PIN.OptixRoot)), then re-run this script.")
    }
}
$stages['vcpkg-gsl'] = @{
    Test = { Test-Path (Join-Path $GslRoot 'lib\gsl.lib') }
    Run = {
        if (-not (Test-Path (Join-Path $VcpkgDir '.git'))) { Invoke-Native 'git' @('clone', 'https://github.com/microsoft/vcpkg.git', $VcpkgDir) }
        Invoke-Native 'git' @('-C', $VcpkgDir, 'checkout', '--quiet', $PIN.VcpkgCommit)
        Invoke-Native (Join-Path $VcpkgDir 'bootstrap-vcpkg.bat') @('-disableMetrics')
        Invoke-Native (Join-Path $VcpkgDir 'vcpkg.exe') @('install', 'gsl:x64-windows-static-md')
    }
}
$stages['repos'] = @{
    Test = {
        $ok = $true
        foreach ($r in 'sim2real', 'payload_vision', 'tracking_tests') {
            $d = Join-Path $Studies $r
            if (-not (Test-Path (Join-Path $d '.git'))) { $ok = $false; continue }
            if ((& git -C $d config user.email) -ne $PIN.NoReply) { $ok = $false }
            if (-not ((& git -C $d remote) -contains 'dbvf')) { $ok = $false }
        }
        $ok -and (Test-Path (Join-Path $Iset '.git')) -and (Test-Path (Join-Path $Iset3d '.git'))
    }
    Run = {
        New-Item -ItemType Directory -Force $Studies | Out-Null
        $map = [ordered]@{ sim2real = 'sim2real'; payload_vision = 'payload-vision'; tracking_tests = 'tracking-tests' }
        foreach ($r in $map.Keys) {
            $d = Join-Path $Studies $r
            if (-not (Test-Path (Join-Path $d '.git'))) {
                Invoke-Native 'git' @('clone', "https://github.com/UCI-DBVF-ZotoPilot/$($map[$r]).git", $d)
            }
            $remotes = & git -C $d remote
            if (($remotes -notcontains 'dbvf') -and ($remotes -contains 'origin')) {
                Invoke-Native 'git' @('-C', $d, 'remote', 'rename', 'origin', 'dbvf')
            }
            Invoke-Native 'git' @('-C', $d, 'config', 'user.email', $PIN.NoReply)
        }
        foreach ($x in @(@($Iset, 'https://github.com/ISET/isetcam.git', $PIN.IsetcamCommit),
                         @($Iset3d, 'https://github.com/ISET/iset3d.git', $PIN.Iset3dCommit))) {
            if (-not (Test-Path (Join-Path $x[0] '.git'))) {
                Invoke-Native 'git' @('clone', $x[1], $x[0])
                Invoke-Native 'git' @('-C', $x[0], 'switch', '-c', 's2r', $x[2])
            }
        }
    }
}
$stages['pbrt-source'] = @{
    Test = { (Test-Path (Join-Path $PbrtDir '.git')) -and ((Get-GitTree $PbrtDir) -eq $PIN.PbrtTree) }
    Run = {
        if (-not (Test-Path (Join-Path $PbrtDir '.git'))) {
            # core.autocrlf=true is Git for Windows' default and what the reference used: the build .cmd needs CRLF.
            Invoke-Native 'git' @('clone', '-c', 'core.autocrlf=true', '--recursive', 'https://github.com/scienstanford/pbrt-v4.git', $PbrtDir)
            Invoke-Native 'git' @('-C', $PbrtDir, 'switch', '-c', 'sim2real', $PIN.PbrtBase)
            Invoke-Native 'git' @('-C', $PbrtDir, 'submodule', 'update', '--init', '--recursive')
            $patches = Get-ChildItem (Join-Path $Sim 'renderer\pbrt-win\patches') -Filter '*.patch' | Sort-Object Name |
                ForEach-Object { $_.FullName }
            Invoke-Native 'git' (@('-C', $PbrtDir, '-c', 'user.name=sim2real', '-c', "user.email=$($PIN.NoReply)", 'am') + $patches)
        }
        $t = Get-GitTree $PbrtDir
        if ($t -ne $PIN.PbrtTree) { Stop-Setup "pbrt source tree is $t, expected $($PIN.PbrtTree). Do not build; ask." }
        Write-Ok "pbrt source identical to the reference ($($PIN.PbrtTree.Substring(0,7)))"
    }
}
$stages['pbrt-build'] = @{
    Test = { Test-Path $PbrtExe }
    Run = {
        $vs = Find-VS
        if (-not $vs) { Stop-Setup 'Visual Studio with MSVC 14.44 not found' }
        if (-not (Test-Path (Join-Path $PIN.OptixRoot 'include\optix.h'))) { Request-User 'pbrt build waits for the OptiX SDK (see optix-8.0.0)' }
        if ((Get-GitTree $PbrtDir) -ne $PIN.PbrtTree) { Stop-Setup 'pbrt source is not the verified tree' }
        if (-not (Test-Path (Join-Path $GslRoot 'lib\gsl.lib'))) { Stop-Setup "GSL not found at $GslRoot (stage vcpkg-gsl)" }
        $env:S2R_VS = $vs; $env:S2R_GSL = $GslRoot; $env:S2R_CUDA = $PIN.CudaRoot; $env:S2R_OPTIX = $PIN.OptixRoot
        Push-Location $PbrtDir
        try {
            $blog = Join-Path $Work ("pbrt_build_{0}.txt" -f (Get-Date -Format yyyyMMdd_HHmmss))
            Write-Host "  building pbrt (about 3-10 min); output in $blog"
            & cmd.exe /c "sim2real\build_win_gpu_cu129_nir.cmd build_nir_k16 16 > `"$blog`" 2>&1"
            $rc = $LASTEXITCODE
            if ($rc -ne 0 -or -not (Test-Path $PbrtExe)) {
                Get-Content $blog -Tail 25 | ForEach-Object { Write-Host "  | $_" }
                Stop-Setup "pbrt build failed ($rc); full output in $blog"
            }
        } finally { Pop-Location }
    }
}
$stages['matlab'] = @{
    Test = { Test-Path $MatlabExe }
    Run = {
        $mpm = Get-Download $PIN.MpmUrl 'mpm.exe' 'MathWorks'
        Write-Host "  installing MATLAB $($PIN.MatlabRelease) + toolboxes (large download, can take 30+ min)"
        Invoke-Elevated $mpm (@('install', "--release=$($PIN.MatlabRelease)", "`"--destination=$($PIN.MatlabRoot)`"", '--products') + $PIN.MatlabProducts)
    }
}
$stages['matlab-startup'] = @{
    Test = {
        $f = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MATLAB\startup.m'
        (Test-Path $f) -and ((Get-Content $f -Raw) -match [regex]::Escape($Iset3d))
    }
    Run = {
        $dir = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MATLAB'
        $f = Join-Path $dir 'startup.m'
        New-Item -ItemType Directory -Force $dir | Out-Null
        $block = @"

% DBVF sim2real: ISETCam and ISET3d on the path (unmodified clones), skipping .git folders
for root = {'$Iset', '$Iset3d'}
    p = strsplit(genpath(root{1}), pathsep);
    p = p(~contains(p, [filesep '.git']) & ~cellfun(@isempty, p));
    addpath(strjoin(p, pathsep));
end
clear p root
"@
        if (Test-Path $f) { Copy-Item $f "$f.bak_$(Get-Date -Format yyyyMMdd_HHmmss)" }
        Add-Content -Path $f -Value $block -Encoding ASCII
        Write-Ok "startup.m at $f"
    }
}
$stages['python-venv'] = @{
    Test = {
        (Test-Path $Venv) -and ((& $Venv -c "import s2r.paths, payload_vision, cv2; print(cv2.__version__)" 2>$null) -eq '5.1.0')
    }
    Run = {
        if (-not (Test-Path $Venv)) { Invoke-Native 'py' @('-3.14', '-m', 'venv', (Join-Path $Sim '.venv')) }
        Invoke-Native $Venv @('-m', 'pip', 'install', '--upgrade', 'pip')
        Invoke-Native $Venv @('-m', 'pip', 'install', '-e', "$Sim[mesh]")
        Invoke-Native $Venv @('-m', 'pip', 'install', '-e', (Join-Path $Studies 'payload_vision'), $PIN.OpenCV, 'pytest')
    }
}
$stages['config'] = @{
    Test = {
        $f = Join-Path $Sim 'config\sim2real.local.json'
        (Test-Path $f) -and ((Get-Content $f -Raw) -match 'build_nir_k16')
    }
    Run = {
        $f = Join-Path $Sim 'config\sim2real.local.json'
        if (Test-Path $f) { Copy-Item $f "$f.bak_$(Get-Date -Format yyyyMMdd_HHmmss)" }
        $exe = $PbrtExe -replace '\\', '/'
        Set-Content -Path $f -Encoding ASCII -Value "{`n  `"pbrt`": [`n    {`"exe`": `"$exe`", `"bands`": 61}`n  ]`n}"
        Write-Ok "config points at $exe"
    }
}
$stages['field-scene'] = @{
    # The grass course (work\scenes\paint_base) that tests\renderer_check and the sweeps render into.
    # work\ is not versioned, so a fresh clone has none. s2r.scene.field is deterministic (regression
    # G5): with its defaults (seed 7, 2027-04-07 11:00) it must reproduce the frozen scene_meta.json.
    Test = {
        $mine = Join-Path $Sim 'work\scenes\paint_base\scene_meta.json'
        $ref = Join-Path $Sim 'tests\regression\data\field\scenes\paint_base\scene_meta.json'
        (Test-Path $mine) -and ((Get-FileHash $mine).Hash -eq (Get-FileHash $ref).Hash)
    }
    Run = {
        $d = Join-Path $Sim 'work\scenes\paint_base'
        if (Test-Path $d) { Stop-Setup "$d exists but differs from the reference scene; not overwriting it. Ask." }
        Invoke-Native $Venv @('-m', 's2r.scene.field', '--out', $d)
    }
}
$stages['verify'] = @{
    # Checks only, no rendering. MATLAB must be activated (sign in once in the MATLAB window) first.
    Test = { $false }
    Run = {
        Invoke-Native $Venv @('-m', 'pytest', '-q', (Join-Path $Studies 'payload_vision\tests'))
        $m = "cd('$Sim'); startup_sim2real; v = ver; disp(strjoin({v.Name}, ', '))"
        if (-not (Test-Path $MatlabExe)) { Request-User 'MATLAB is not installed yet (see the matlab stage)' }
        Write-Host '  MATLAB check. If it fails with a licence error: start MATLAB once, sign in and activate, then re-run.'
        $out = & $MatlabExe -batch $m
        $rc = $LASTEXITCODE
        $out | ForEach-Object { Write-Host $_ }
        if ($rc -ne 0) { Request-User 'activate MATLAB: start it once from the Start menu and sign in with your MathWorks account, then re-run' }
        $missing = @($out | Where-Object { $_ -match '^\s+\S+\s+MISSING' })
        if ($missing -match 'java') { Request-User 'MATLAB has no Java: in MATLAB, Home > Add-Ons > Get Add-Ons, install "MATLAB Support for OpenJDK" (MathWorks), restart MATLAB, then re-run' }
        if ($missing) { Stop-Setup "startup_sim2real reports missing: $(($missing | ForEach-Object { $_.Trim() }) -join '; ')" }
        Write-Host "`n  Next, in a Claude session: vet the event log, then run tests\renderer_check (it renders one frame on the GPU)." -ForegroundColor Cyan
    }
}

# ---- run ----------------------------------------------------------------------------------------
New-Item -ItemType Directory -Force $Work | Out-Null
$log = Join-Path $Work ("setup_log_{0}.txt" -f (Get-Date -Format yyyyMMdd_HHmmss))
Start-Transcript -Path $log | Out-Null
try {
    Write-Host "Root $Root | pbrt $PbrtDir | vcpkg $VcpkgDir | CheckOnly $CheckOnly"
    if (-not $CheckOnly -and (Test-Admin)) { Stop-Setup 'Run this in a normal PowerShell, not as administrator: the repos must belong to you. Installers ask for admin rights themselves.' }
    if ($Stage) {   # via powershell -File a list arrives as one 'a,b' string
        $Stage = @($Stage | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        $unknown = @($Stage | Where-Object { $_ -notin $stages.Keys })
        if ($unknown) { Stop-Setup "unknown stage(s): $($unknown -join ', '). Stages: $($stages.Keys -join ', ')" }
    }
    $todo = @(); $needs = @()
    foreach ($name in $stages.Keys) {
        if ($Stage -and $name -notin $Stage) { continue }
        Write-Step $name
        $done = $false
        try { $done = [bool](& $stages[$name].Test) } catch { Write-Host "  (check failed: $($_.Exception.Message))" }
        if ($done) { Write-Ok 'already done'; continue }
        if ($CheckOnly) { Write-Todo 'would install / configure'; $todo += $name; continue }
        try { & $stages[$name].Run }
        catch {
            if ($_.Exception.Message -like 'NEEDS YOU:*') {
                Write-Host "  $($_.Exception.Message)" -ForegroundColor Yellow; $needs += "${name}: $($_.Exception.Message.Substring(10))"; continue
            }
            throw
        }
        if ($name -ne 'verify') {
            Update-Path
            if (-not [bool](& $stages[$name].Test)) { Stop-Setup "$name ran but its check still fails" }
            Write-Ok 'done'
        }
    }
    if ($CheckOnly) { Write-Host "`nTo do: $(if ($todo) { $todo -join ', ' } else { 'nothing' })" }
    elseif ($needs) {
        Write-Host "`nNEEDS YOU (then run this script again):" -ForegroundColor Yellow
        $needs | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
        Write-Host "Log: $log"
    }
    else { Write-Host "`nAll stages done. Log: $log" -ForegroundColor Green }
} finally { Stop-Transcript | Out-Null }
