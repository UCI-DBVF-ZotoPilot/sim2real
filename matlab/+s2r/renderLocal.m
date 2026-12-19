function exrFile = renderLocal(thisR, opts)
% s2r.renderLocal - the render step of ISET3d's local render, for native Windows.
%
% ISET3d's local render (docker/@isetdocker/render.m, "Running locally") mounts the Windows
% workDir as C:\...:C:\... and passes Windows paths to pbrt inside the Linux container, so it
% fails on native Windows (its docs support Windows via MATLAB inside WSL2). This does the same
% step - pbrt on the written scene, output to <output folder>/renderings/<name>.exr.
%
% Two backends:
%   * native Windows pbrt.exe (default when present; PBRT_EXE overrides the path). Same source as
%     ISET's GPU image (ISET/scienstanford pbrt-v4 @ db02147) + upstream's MSVC device-miscompile
%     workaround (mmp/pbrt-v4 b3428aa), built for sm_120 with CUDA 12.9 + MSVC 14.44 by
%     the scripts in %USERPROFILE%\projects\pbrt-v4-cu129\sim2real\ (branch sim2real, patch series in
%     renderer/pbrt-win/). Device: PBRT_DEVICE=gpu|cpu;
%     default picks by samples per pixel. The GPU has fixed overhead per frame (CUDA/OptiX init,
%     managed-memory traffic on Windows; build_nir_s2r removes the film's share, see
%     docs/performance.md) but renders ~4.5x faster, so it wins above ~80 spp
%     (1280x800 payload scene, build_nir: 32 spp CPU 8 s / GPU 15.5 s; 256 spp CPU 69 s / GPU 27 s).
%   * Docker (PBRT_EXE=docker, or no exe): image/device from the ISETDocker prefs, /scene mount.
% Call piWrite(thisR) first; read the result with s2r.readRadianceEXR.
%
% GPU safety (every launch): s2r.render.lint on the written scene (allowlisted features only,
% memory/time budgets) -> gpu_preflight.ps1 for GPU runs (no other pbrt, nvidia-smi responsive,
% no driver errors since boot, free VRAM) -> pbrt with PBRT_MAX_SAMPLES -> peak VRAM logged.
% There is deliberately no timeout or kill: never terminate a GPU pbrt (see RESUME.md).
% Timing: one "[timing]" line per call (lint, host/GPU preflight, pbrt, sampler stop). With
% S2R_PBRT_PROFILE=1, pbrt also writes --stats and a verbose log to renderings/<name>_pbrt.log.
%
% World space (user 2026-12-18): native renders use pbrt's world rendering space
% (--render-coord-sys world) instead of its camera-world default. Geometry then does not depend on
% the camera, which sequence mode needs; per-frame renders use it too so that both paths give the
% same bits. The g-buffer depth (P.*) stays in camera coordinates.
%
% Sequence mode (opts.sequence = frames file, pbrt patch 0011 / PBRT_S2R_SEQUENCE): one pbrt process
% renders every frame of the frames file from this one written scene (camera LookAt and the frame's
% drone object differ per frame). The gates run once, as for a frame. pbrt runs in the background and
% opts.onFrame(k, exr) is called here, in frame order, as soon as frame k's EXR is complete, so the
% camera stages overlap the next frames' rendering. pbrt stops between frames when work/STOP_SWEEP or
% opts.stopFile exists; if onFrame errors, this creates a stop file of its own and waits for pbrt to
% exit (never killed) before rethrowing. Returns the frames-file path.
% opts.readAhead (2026-12-19): each finished frame's EXR is read on a background thread as soon as pbrt
% has closed it (s2r.frameAsync 'ahead'), usually while the previous frame is in the camera stage, and
% onFrame is called as opts.onFrame(k, exr, pre) with the bands for s2r.readMonoEXR (pre = [] when the
% read did not happen: onFrame then reads the file itself).

arguments
    thisR
    opts.sequence char = ''     % frames file: one pbrt process for the whole sequence (see above)
    opts.onFrame = []           % sequence: @(k, exrFile) per finished frame, in order
    opts.stopFile char = ''     % sequence: an extra stop file (beside work/STOP_SWEEP)
    opts.readAhead (1,1) logical = false   % sequence: read EXRs ahead; onFrame gets a third argument
    opts.onIdle = []            % sequence: @() called while this waits for pbrt's next frame (an error in it
                                % is treated as onFrame's: pbrt is stopped between frames, never killed)
end
persistent lintCache                                      % see S2R_LINT_CACHE below
tPhase = struct(); t0 = tic;
concurrent = false; gate = struct('exclusive', false);
sceneDir = thisR.get('output folder');
[~, base] = fileparts(thisR.get('output file'));
if ~isfolder(fullfile(sceneDir, 'renderings')), mkdir(fullfile(sceneDir, 'renderings')); end
exrFile = fullfile(sceneDir, 'renderings', [base '.exr']);

% pbrt.exe: PBRT_EXE, else the first config candidate that exists (sim2real.local.json lists the NIR
% build first: 395-1005 nm, 61 bands, as the B0332 has no IR-cut filter), else Docker.
cfg = s2r.config();
exe = getenv('PBRT_EXE'); bands = 31; if contains(exe, 'build_nir'), bands = 61; end
for c = cfg.pbrt(:)'
    if isempty(exe) && isfile(c.exe), exe = c.exe; bands = c.bands; end
end
if strcmpi(exe, 'docker') || ~isfile(exe), exe = ''; end
if ~isempty(opts.sequence) && ~hasSequenceMode(exe)
    % an exe without patch 0011 would render only the scene's own camera: skip pbrt and return no frames;
    % the caller then renders per frame
    fprintf('[render] %s has no sequence mode (patch 0011); rendering per frame\n', exe);
    exrFile = opts.sequence; return
end
if ~isempty(exe)
    dev = lower(getenv('PBRT_DEVICE'));
    if isempty(dev)
        % by total samples, not spp alone: a 2x supersampled keyframe (32 spp at 4x the pixels,
        % twinRender keySS) went to the CPU on 2026-12-11 and took 367 s instead of ~20 s
        res = thisR.get('film resolution');
        nSamp = thisR.get('rays per pixel') * prod(res);
        if thisR.get('rays per pixel') >= 80 || nSamp >= 2e7, dev = 'gpu'; else, dev = 'cpu'; end
    end
    here = fileparts(mfilename('fullpath'));
    python = cfg.python;
    % GPU-safety gates (sim2real/RESUME.md "GPU safety"). Every launch, CPU or GPU:
    %  1. lint the exact file pbrt will read: allowlisted features only, known crashers, spectral
    %     range, memory/time budgets (python/s2r/render/lint.py)
    %  2. cap pbrt's wavefront queues (PBRT_MAX_SAMPLES; our patch) so memory stays in budget
    % pbrt's own default (1M wavefront slots); the lint refuses scenes whose estimate exceeds the
    % budget, the card's VRAM - 3 GiB (user 2026-12-08), and then names the largest cap that fits,
    % which is used below. Env overrides.
    maxSamples = str2double(getenv('PBRT_MAX_SAMPLES')); if isnan(maxSamples), maxSamples = 1048576; end
    % samples of every pixel in flight per wavefront pass (pbrt speed-next P-017, env
    % PBRT_S2R_SAMPLES_IN_FLIGHT, inherited by pbrt): the queues hold K x the slots, so the lint
    % estimate, its cache key and the launch-gate kind all carry K. Unset / 1: unchanged.
    inFlight = str2double(getenv('PBRT_S2R_SAMPLES_IN_FLIGHT'));
    if isnan(inFlight) || inFlight < 1, inFlight = 1; end
    inFlight = round(inFlight);
    % Sequences (S2R_LINT_CACHE set by s2r.renderPayloadPoses, one value per job): frames differ only in the camera
    % LookAt, which changes neither the features nor the memory/time estimate the lint checks, so a
    % passed lint is reused while everything else (other scene files' names and sizes, the main file
    % without LookAt, exe, bands, queue cap) is unchanged. Host and GPU preflights still run per frame.
    % opt-in K-wavelength memory model (lint.py K_MODEL, env S2R_LINT_LAMBDA_PER_RAY): only for the build it
    % was calibrated on; applied to a 61-wavelength exe it would under-estimate memory (2026-12-15)
    kEnv = getenv('S2R_LINT_LAMBDA_PER_RAY');
    if ~isempty(kEnv) && ~strcmp(kEnv, '0') && ~contains(lower(exe), sprintf('_k%s', kEnv))
        error('s2r.renderLocal: S2R_LINT_LAMBDA_PER_RAY=%s but %s is not a _k%s build', kEnv, exe, kEnv);
    end
    % 16 wavelengths per ray is the default K build. Any other K build (8: pbrt 12-15% faster, 1.44x the
    % noise per band, same band sum) renders only when it is asked for by S2R_LINT_LAMBDA_PER_RAY, so a
    % changed PBRT_EXE or config entry alone never changes the spectral sampling silently.
    kExe = regexp(lower(exe), '_k(\d+)(?=[\\/_])', 'tokens');
    if ~isempty(kExe) && ~strcmp(kExe{end}{1}, '16') && ~strcmp(kEnv, kExe{end}{1})
        error('s2r.renderLocal: %s carries %s wavelengths per ray; set S2R_LINT_LAMBDA_PER_RAY=%s to ask for it', ...
            exe, kExe{end}{1}, kExe{end}{1});
    end
    if isempty(lintCache), lintCache = containers.Map(); end
    lintKey = '';
    lintScope = getenv('S2R_LINT_CACHE');                 % '1', or one value per job (s2r.renderPayloadPoses):
    if ~isempty(lintScope) && ~strcmp(lintScope, '0')     % a lint is reused only under the value it passed under
        lintKey = [lintCacheKey(sceneDir, base, exe, bands, maxSamples * inFlight) '|' lintScope];  % K changes the estimate
    end
    if ~isempty(lintKey) && isKey(lintCache, lintKey)
        hit = lintCache(lintKey);
        st = 0; maxSamples = hit.maxSamples;
        out = sprintf('(reused: scene unchanged except the camera) %s', hit.out);
    else
        [st, out] = system(sprintf('"%s" -m s2r.render.lint "%s" --bands %d --max-samples %d --samples-in-flight %d', python, ...
            fullfile(sceneDir, [base '.pbrt']), bands, maxSamples, inFlight));
        safe = sscanf(regexp(out, 'set PBRT_MAX_SAMPLES <= \d+', 'match', 'once'), 'set PBRT_MAX_SAMPLES <= %d');
        if st ~= 0 && ~isempty(safe) && isempty(getenv('PBRT_MAX_SAMPLES'))
            maxSamples = safe;                              % largest cap the lint accepts for this scene
            [st, out] = system(sprintf('"%s" -m s2r.render.lint "%s" --bands %d --max-samples %d --samples-in-flight %d', python, ...
                fullfile(sceneDir, [base '.pbrt']), bands, maxSamples, inFlight));
        end
        if st == 0 && ~isempty(lintKey)
            lintCache(lintKey) = struct('out', out, 'maxSamples', maxSamples);
        end
    end
    tPhase.lint = toc(t0); t0 = tic;
    fprintf('[lint] %s', out);
    if st ~= 0, error('s2r.renderLocal: GPU-safety lint failed, not rendering (see [lint] above)'); end
    estGiB = sscanf(regexp(out, 'est\. GPU memory [\d.]+', 'match', 'once'), 'est. GPU memory %f');
    % host RAM gate, CPU and GPU: physical RAM and commit charge must fit the job + 4 GiB
    % (2026-12-06: host RAM hit 99% with the disk paging; WDDM managed memory also needs host backing)
    need = 0; if ~isempty(estGiB), need = estGiB; end
    % pbrt sequence mode writes each frame on a host thread from one pinned (page-locked) copy of the
    % film (patch 0012): sizeof(GBufferFilm::Pixel) = 712 B per pixel in the 61-band build, ~0.75 GiB
    % at 1344x840. Pinned memory cannot be paged out, so it counts against host RAM like the job itself.
    if ~isempty(opts.sequence)
        need = need + prod(double(thisR.get('film resolution'))) * 712 / 2^30;
    end
    % Concurrent renders (S2R_MAX_PBRT > 1, set by run_sweep.ps1 -Workers; user 2026-12-17 lifted the
    % one-GPU-job rule and approved this gate): launch_gate.ps1 replaces the host + GPU preflights with
    % one check under a machine-wide mutex that counts every render in flight (a ledger entry per
    % render, written before pbrt starts, deleted after it exits): VRAM sum <= card - 3 GiB using each
    % render's MEASURED peak + 0.5 GiB (unmeasured kinds run alone once and get measured), host RAM and
    % commit likewise, driver health as gpu_preflight.ps1. It waits for room; it fails only on driver
    % trouble. Unset / 1: the serial gates below, unchanged.
    maxPbrt = str2double(getenv('S2R_MAX_PBRT'));
    concurrent = ~isnan(maxPbrt) && maxPbrt > 1;
    if concurrent
    % a sequence is its own reservation kind, its estimate rounded up to 0.25 GiB: the drone definitions
    % (one per frame) move the estimate a little with the frame count, not the measured peak (2026-12-18)
    gBase = base; gNeed = need;
    if ~isempty(opts.sequence), gBase = [base '_seq']; gNeed = ceil(need * 4) / 4; end
    gate = concurrentGate(here, sceneDir, gBase, exe, maxSamples, gNeed, maxPbrt, strcmp(dev, 'gpu'), inFlight);
    ledgerDone = onCleanup(@() deleteIfThere(gate.entry));      % after pbrt exits, or on any error
    mem = gate.mem;
    tPhase.gate = toc(t0); t0 = tic;
    devFlag = ''; if strcmp(dev, 'gpu'), devFlag = '--gpu '; end
    else    % serial gates, unchanged (left unindented to keep the diff readable)
    [~, hp] = system(sprintf('powershell -NoProfile -ExecutionPolicy Bypass -File "%s" -NeedGiB %.2f', ...
        fullfile(here, 'private', 'host_preflight.ps1'), need));
    hp = strtrim(hp); fprintf('[host] %s\n', hp);
    if ~startsWith(hp, 'OK'), error('s2r.renderLocal: host preflight failed: %s', hp); end
    tPhase.host = toc(t0); t0 = tic;
    if strcmp(dev, 'gpu')
        % 3. preflight: no other pbrt, nvidia-smi responsive, no driver errors since boot, free memory
        [~, pf] = system(sprintf('powershell -NoProfile -ExecutionPolicy Bypass -File "%s"', ...
            fullfile(here, 'private', 'gpu_preflight.ps1')));
        pf = strtrim(pf); fprintf('[preflight] %s\n', pf);
        if ~startsWith(pf, 'OK'), error('s2r.renderLocal: GPU preflight failed: %s', pf); end
        mem = sscanf(pf(4:end), '%f %f');                         % used, total MiB
        % overflow model (user 2026-12-07): the estimate x 1.25 plus what is already in use must fit
        if ~isempty(estGiB) && (mem(1) + 1.25 * estGiB * 1024) > mem(2)
            error('s2r.renderLocal: 1.25 x %.1f GiB estimated + %.1f GiB in use > %.1f GiB VRAM', ...
                estGiB, mem(1) / 1024, mem(2) / 1024);
        end
        devFlag = '--gpu ';
        tPhase.gpucheck = toc(t0);
    else
        devFlag = '';
    end
    end
    if ~isempty(getenv('S2R_PBRT_SEED'))                 % a second, independent render (noise floor)
        devFlag = sprintf('%s--seed %d ', devFlag, round(str2double(getenv('S2R_PBRT_SEED'))));
    end
    if strcmp(getenv('S2R_PBRT_PROFILE'), '1')
        devFlag = sprintf('%s--stats --log-file "%s" ', devFlag, fullfile(sceneDir, 'renderings', [base '_pbrt.log']));
    end
    % run from the scene folder: the scene includes geometry by relative path. NO timeout and no
    % kill path: terminating pbrt mid-GPU-render wedged the NVIDIA driver on 2026-12-06. Frames are
    % kept short by the lint's time budget so that waiting for one is always acceptable.
    devFlag = sprintf('%s--render-coord-sys world ', devFlag);   % world space (header)
    cmd = sprintf('cd /d "%s" && set PBRT_MAX_SAMPLES=%d&& "%s" %s--outfile "%s" "%s.pbrt"', ...
        sceneDir, maxSamples, exe, devFlag, exrFile, base);
    if ~isempty(opts.sequence)
        cmd = sprintf('"%s" %s"%s.pbrt"', exe, devFlag, base);  % outputs: the frames file
    end
else
    if ~isempty(opts.sequence), error('s2r.renderLocal: sequence mode needs the native pbrt.exe'); end
    image = getpref('ISETDocker', 'dockerImage');
    if strcmpi(getpref('ISETDocker', 'device'), 'gpu')
        gpu = sprintf('--gpus device=%s ', getpref('ISETDocker', 'deviceID'));
        pbrtDev = '--gpu ';
    else
        gpu = ''; pbrtDev = '';
    end
    cmd = sprintf(['docker run --rm --env NVIDIA_DRIVER_CAPABILITIES=compute,graphics,utility %s' ...
        '-v "%s:/scene" -w /scene %s pbrt %s--outfile /scene/renderings/%s.exr /scene/%s.pbrt'], ...
        gpu, sceneDir, image, pbrtDev, base, base);
end
fprintf('[render] %s\n', cmd);
% Peak GPU memory during GPU renders: one long-lived nvidia-smi sampler (a single NVML session,
% not repeated launches), stopped after pbrt exits. Logged to work/renders/vram_log.csv to recalibrate
% the lint's memory model against reality.
% Concurrent mode: only a render that runs alone to be measured (gate.exclusive) samples, with a
% sampler stopped by its own PID (the serial stop below would kill other workers' samplers).
sampling = ~isempty(exe) && strcmp(dev, 'gpu') && (~concurrent || gate.exclusive);
if sampling && concurrent
    vfile = [tempname '.csv'];
    [~, spid] = system(sprintf(['powershell -NoProfile -Command "(Start-Process nvidia-smi -ArgumentList ' ...
        '''--query-gpu=memory.used'',''--format=csv,noheader,nounits'',''-lms'',''500'' ' ...
        '-RedirectStandardOutput ''%s'' -WindowStyle Hidden -PassThru).Id"'], vfile));
    spid = str2double(strtrim(spid));
elseif sampling
    vfile = [tempname '.csv'];
    % stdout redirect, not -f: nvidia-smi's -f file is only flushed on a clean exit (tested 2026-12-06)
    system(sprintf('start "" /b cmd /c "nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 500 > "%s""', vfile));
end
hostOut = '';
if concurrent && isempty(gate.hostGiB)          % this kind's host memory is not measured yet (launch_gate.ps1)
    hostOut = [tempname '.txt'];
    system(sprintf(['start "" /b powershell -NoProfile -ExecutionPolicy Bypass -File "%s" -MatlabPid %d ' ...
        '-Scene "%s" -Out "%s"'], fullfile(here, 'private', 'host_peak.ps1'), feature('getpid'), gBase, hostOut));
    for j = 1:150, if isfile([hostOut '.ready']), break; end, pause(0.1); end
end
t = tic;
if isempty(opts.sequence)
    [status, out] = system(cmd);
else
    [status, out] = runSequence(cmd, sceneDir, base, maxSamples, opts);
    exrFile = opts.sequence;
end
el = toc(t); tPhase.pbrt = el; t0 = tic;
fprintf('[render] pbrt finished in %.1f s (status %d)\n', el, status);
w = regexp(out, '\[sim2real\][^\n]*', 'match', 'once'); if ~isempty(w), fprintf('[render] %s\n', w); end
if concurrent
    peakMiB = NaN; measured = struct();
    if sampling
        if ~isnan(spid), system(sprintf('powershell -NoProfile -Command "Stop-Process -Id %d -Force"', spid)); end
        pause(0.2);
        v = []; if isfile(vfile), v = readmatrix(vfile); delete(vfile); end
        if ~isempty(v)
            peakMiB = max(v);
            pbrtGiB = (peakMiB - mem(1)) / 1024;
            % this kind is now measured: later launches reserve its peak + 0.5 GiB and may run beside others
            if status == 0 && pbrtGiB > 0
                measured = struct('key', gate.key, 'pbrt_peak_gib', pbrtGiB, ...
                    'r_gib', pbrtGiB + 0.5, 'measured', datestr(now, 'yyyy-mm-dd HH:MM:SS'));
            end
            fprintf('[render] GPU memory: peak %.0f MiB in use, pbrt %.2f GiB (lint estimate %.2f GiB), measured alone\n', ...
                peakMiB, pbrtGiB, estGiB);
        end
    end
    if ~isempty(hostOut)
        for j = 1:20, if isfile(hostOut), break; end, pause(0.1); end
        hostPeak = NaN; if isfile(hostOut), hostPeak = str2double(fileread(hostOut)); end
        cellfun(@deleteIfThere, {hostOut, [hostOut '.ready']});
        whole = true;                               % a sequence stopped early may not have reached its peak
        if ~isempty(opts.sequence)
            n = regexp(out, '\[s2r-seq\] done (\d+)/(\d+) frames', 'tokens', 'once');
            whole = ~isempty(n) && strcmp(n{1}, n{2});
        end
        if status == 0 && whole && hostPeak > 0     % later launches of this kind reserve the peak + 1.5 GiB
            measured.host_peak_gib = hostPeak; measured.host_gib = hostPeak + 1.5;
            fprintf('[render] host memory: pbrt private bytes peak %.2f GiB (reserved %.2f GiB)\n', hostPeak, gNeed);
        else
            fprintf('[render] host memory: not measured; the lint estimate stays this kind''s reservation\n');
        end
    end
    if ~isempty(fieldnames(measured))               % added to what is already known about this kind
        known = readMeasured(gate.rfile);
        for k = fieldnames(measured)', known.(k{1}) = measured.(k{1}); end
        if isfield(known, 'r_gib'), s2r.writeJson(gate.rfile, known); end
    end
    % concurrent rows go to their own file (exe and key columns; the serial vram_log.csv keeps its format)
    logf = fullfile(s2r.paths().renders, 'vram_log_concurrent.csv');
    if ~isfolder(fileparts(logf)), mkdir(fileparts(logf)); end
    fid = fopen(logf, 'a');
    fprintf(fid, '%s,%s,%s,%d,%.3f,%.3f,%d,%.0f,%.0f,%.1f,%d\n', datestr(now, 'yyyy-mm-dd HH:MM:SS'), base, ...
        exe, maxSamples, estGiB, gate.r, gate.exclusive, peakMiB, mem(1), el, feature('getpid'));
    fclose(fid);
    tPhase.sampler = toc(t0);
elseif sampling
    % stop only the sampler we started (nvidia-smi holds no CUDA context; pbrt has already exited)
    system('powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name=''nvidia-smi.exe''\" | Where-Object { $_.CommandLine -match ''-lms 500'' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"');
    v = []; if isfile(vfile), v = readmatrix(vfile); delete(vfile); end
    if ~isempty(v)
        fprintf('[render] GPU memory: peak %.0f MiB in use (lint estimate %.2f GiB for pbrt)\n', max(v), estGiB);
        logf = fullfile(s2r.paths().renders, 'vram_log.csv');
        if ~isfolder(fileparts(logf)), mkdir(fileparts(logf)); end   % work/ is not versioned: a fresh clone has none
        newf = ~isfile(logf); fid = fopen(logf, 'a');
        if newf, fprintf(fid, 'time,scene,bands,max_samples,est_gib,peak_mib,baseline_mib,seconds\n'); end
        fprintf(fid, '%s,%s,%d,%d,%.3f,%.0f,%.0f,%.1f\n', datestr(now, 'yyyy-mm-dd HH:MM:SS'), base, bands, ...
            maxSamples, estGiB, max(v), mem(1), el);
        fclose(fid);
    end
    tPhase.sampler = toc(t0);
end
f = fieldnames(tPhase);
fprintf('[timing] %s\n', strjoin(cellfun(@(k) sprintf('%s %.1f s', k, tPhase.(k)), f, 'UniformOutput', false), ' | '));
if strcmp(getenv('S2R_PBRT_PROFILE'), '1'), fprintf('[timing] pbrt stats: %s\n', out); end
if status ~= 0, error('pbrt render failed:\n%s', out); end
end

function key = lintCacheKey(sceneDir, base, exe, bands, maxSamples)
% SHA-256 over: the main .pbrt without its LookAt line(s) and comment lines, the relative name and byte size of every
% other file under the scene folder (renderings/ excluded), the pbrt exe, bands and the queue cap.
main = fileread(fullfile(sceneDir, [base '.pbrt']));
main = regexprep(main, '(?m)^[ \t]*LookAt[^\r\n]*\r?\n?', '');
main = regexprep(main, '(?m)^[ \t]*#[^\r\n]*\r?\n?', '');  % comments (piWrite stamps the time)
files = dir(fullfile(sceneDir, '**', '*'));
files = files(~[files.isdir]);
rel = strrep(fullfile({files.folder}, {files.name}), sceneDir, '');
keep = ~startsWith(rel, [filesep 'renderings' filesep]) & ~strcmp(rel, [filesep base '.pbrt']);
sizes = arrayfun(@(f) sprintf('%d', f.bytes), files(keep), 'UniformOutput', false);
sig = strjoin(strcat(rel(keep)', ':', sizes(:)), '|');
md = java.security.MessageDigest.getInstance('SHA-256');
md.update(typecast(uint8(unicode2native(sprintf('%s|%s|%s|%d|%d', main, sig, exe, bands, maxSamples), ...
    'UTF-8')), 'int8'));
key = sprintf('%02x', typecast(md.digest(), 'uint8'));
end
function g = concurrentGate(here, sceneDir, base, exe, maxSamples, need, maxPbrt, gpu, inFlight)
% launch_gate.ps1 for one render: waits until it fits beside the renders in flight, then writes this
% render's ledger entry (deleted by the caller after pbrt exits). The reservation kind is the exe, the
% scene with the worker suffix removed (payload_grass_w2 -> payload_grass), the queue cap, the samples in
% flight (only when > 1, so existing kinds keep their key) and the lint estimate; its measured peak
% (work/gpu_ledger/measured/<hash>.json) is written the first time the kind
% runs alone.
ledger = fullfile(s2r.paths().work, 'gpu_ledger');
if ~isfolder(fullfile(ledger, 'measured')), mkdir(fullfile(ledger, 'measured')); end
kind = regexprep(base, '_w\d+(?=(_whiteref|_seq)?$)', '');
g.key = sprintf('%s|%s|%d|%.2f', exe, kind, maxSamples, need);
if inFlight > 1, g.key = sprintf('%s|k%d', g.key, inFlight); end   % K x the queues: its own measured peak
md = java.security.MessageDigest.getInstance('SHA-256');
md.update(typecast(uint8(unicode2native(g.key, 'UTF-8')), 'int8'));
h = sprintf('%02x', typecast(md.digest(), 'uint8'));
g.rfile = fullfile(ledger, 'measured', [h(1:16) '.json']);
[~, out] = system(sprintf(['powershell -NoProfile -ExecutionPolicy Bypass -File "%s" -Ledger "%s" -RFile "%s" ' ...
    '-Key "%s" -Scene "%s" -NeedGiB %.2f -MaxPbrt %d -MatlabPid %d -Gpu %d'], ...
    fullfile(here, 'private', 'launch_gate.ps1'), ledger, g.rfile, g.key, base, need, maxPbrt, ...
    feature('getpid'), gpu));
lines = strtrim(splitlines(strtrim(out)));
for k = 1:numel(lines), fprintf('[gate] %s\n', lines{k}); end
last = lines{end};
if ~startsWith(last, 'OK'), error('s2r.renderLocal: launch gate failed: %s', last); end
% OK <used_MiB> <total_MiB> <reserved_GiB> <exclusive 0/1> <entry file>
tok = regexp(last, '^OK (\S+) (\S+) (\S+) (\d) (.+)$', 'tokens', 'once');
g.mem = [str2double(tok{1}) str2double(tok{2})];
g.r = str2double(tok{3}); g.exclusive = tok{4} == '1'; g.entry = tok{5};
m = readMeasured(g.rfile); g.hostGiB = [];
if isfield(m, 'host_gib'), g.hostGiB = m.host_gib; end
end

function m = readMeasured(f)
% the measured peaks of one reservation kind; an empty struct when there are none
m = struct();
if isfile(f)
    try, m = jsondecode(fileread(f)); catch, end
end
end

function deleteIfThere(f)
if isfile(f), delete(f); end
end

function [status, out] = runSequence(pbrtCmd, sceneDir, base, maxSamples, opts)
% pbrt sequence mode in the background (a batch file, so its exit code is kept), the frames handed to
% opts.onFrame as their '[s2r-seq] frame k/n <exr>' lines appear in pbrt's log.
rd = fullfile(sceneDir, 'renderings');
logf = fullfile(rd, [base '_seq.log']); statf = fullfile(rd, [base '_seq.status']);
ownStop = fullfile(rd, [base '_seq.stop']);
cellfun(@deleteIfThere, {logf, statf, ownStop});
stops = s2r.paths().stopFile;
if ~isempty(opts.stopFile), stops = [stops ';' opts.stopFile]; end
stops = [stops ';' ownStop];
bat = fullfile(rd, [base '_seq.cmd']);
fid = fopen(bat, 'w');
fprintf(fid, '@echo off\r\ncd /d "%s"\r\nset PBRT_MAX_SAMPLES=%d\r\nset PBRT_S2R_SEQUENCE=%s\r\nset PBRT_S2R_STOP_FILE=%s\r\n', ...
    sceneDir, maxSamples, opts.sequence, stops);
fprintf(fid, '%s > "%s" 2>&1\r\necho %%ERRORLEVEL%% > "%s"\r\n', pbrtCmd, logf, statf);
fclose(fid);
fprintf('[render] sequence: %s (frames %s)\n', pbrtCmd, opts.sequence);
system(sprintf('start "" /b cmd /c "%s"', bat));
% on any exit from here before pbrt is done (error, Ctrl-C): stop it between frames and wait for it, so
% the caller's ledger entry outlives the render. Never kill it.
guard = onCleanup(@() stopAndWait(ownStop, statf));
nDone = 0; err = [];
ahead = [];                                     % readAhead: the background read of log line nDone + 1
useAhead = opts.readAhead && ~isempty(opts.onFrame);
if useAhead, ahead = s2r.frameAsync('ahead', logf, statf, 1); end
while true
    finished = isfile(statf);
    txt = ''; if isfile(logf), txt = fileread(logf); end
    tok = regexp(txt, '\[s2r-seq\] frame (\d+)/\d+ (\S+) object', 'tokens');
    for j = nDone + 1:numel(tok)
        k = str2double(tok{j}{1});
        nDone = j;
        if isempty(err) && ~isempty(opts.onFrame)
            try
                if useAhead
                    mine = ahead;                       % this line's read; start the next line's now
                    ahead = s2r.frameAsync('ahead', logf, statf, j + 1);
                    opts.onFrame(k, tok{j}{2}, s2r.frameAsync('take', mine, tok{j}{2}));
                else
                    opts.onFrame(k, tok{j}{2});
                end
            catch e
                err = e;                                % stop pbrt between frames, never kill it
                fid = fopen(ownStop, 'w'); fclose(fid);
                fprintf('[render] sequence: frame %d failed after pbrt (%s); stopping pbrt after its current frame\n', ...
                    k, e.message);
            end
        end
    end
    if finished, break; end
    if isempty(err) && ~isempty(opts.onIdle)
        try
            opts.onIdle();
        catch e
            err = e;                                    % as a failed onFrame
            fid = fopen(ownStop, 'w'); fclose(fid);
            fprintf('[render] sequence: a frame failed after pbrt (%s); stopping pbrt after its current frame\n', e.message);
        end
    end
    pause(0.02);                                % (0.2 s until 2026-12-19: up to 0.2 s lost per frame when MATLAB waits for pbrt)
end
if ~isempty(ahead), cancel(ahead); end          % (it ends by itself once the status file exists)
status = NaN;
for j = 1:50                                    % the status file may still be being written
    pause(0.2);
    status = str2double(strtrim(fileread(statf)));
    if ~isnan(status), break; end
end
out = fileread(logf);
w = regexp(out, '\[s2r-seq\] (done|stop)[^\n]*', 'match');
for j = 1:numel(w), fprintf('[render] %s\n', strtrim(w{j})); end
clear guard
deleteIfThere(ownStop);
if ~isempty(err), rethrow(err); end
end

function stopAndWait(stopf, statf)
if isfile(statf), return; end
fid = fopen(stopf, 'w'); if fid > 0, fclose(fid); end
fprintf('[render] sequence: waiting for pbrt to finish its current frame and stop\n');
while ~isfile(statf), pause(0.5); end
end

function ok = hasSequenceMode(exe)
% true when the exe was built with pbrt patch 0011 (it holds the PBRT_S2R_SEQUENCE variable name)
persistent cache
if isempty(cache), cache = containers.Map(); end
ok = false; if isempty(exe) || ~isfile(exe), return; end
d = dir(exe); key = sprintf('%s|%d|%f', exe, d.bytes, d.datenum);
if ~isKey(cache, key)
    fid = fopen(exe, 'r'); bytes = fread(fid, Inf, '*uint8')'; fclose(fid);
    cache(key) = ~isempty(strfind(bytes, uint8('PBRT_S2R_SEQUENCE'))); %#ok<STREMP>
end
ok = cache(key);
end
