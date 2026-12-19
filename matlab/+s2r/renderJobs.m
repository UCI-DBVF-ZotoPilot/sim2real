function results = renderJobs(jobs, opts)
% s2r.renderJobs - several s2r.renderPayloadPoses jobs, one after another, in ONE MATLAB session.
%
%   s2r.renderJobs({{'a.csv', 'C:\...\renders\a', 'Rings', '...', 'Sun', [57.3 176.7 103569]}, ...
%                   {'b.csv', 'C:\...\renders\b', 'Rings', '...', 'Sun', [41.2 120.1 81200]}})
%   s2r.renderJobs('C:\...\jobs.txt', 'LogDir', 'C:\...\_logs')
%
% jobs: a cell array with one argument list per job (exactly what s2r.renderPayloadPoses takes), or a text
% file with one such list per line, written as MATLAB writes a cell array ({'a.csv', 'C:\out', ...};
% empty lines and lines starting with % are skipped). The numbers in a line are read by MATLAB itself, as
% they are in a `matlab -batch "s2r.renderPayloadPoses(...)"` command.
%
% Why (2026-12-19): a sweep starts MATLAB once per job, and each start costs 7 to 8 s before the job's
% first line plus about 2 s of first-use work inside it (ISETCam's start, the first readtable, code that
% is compiled on first use). Here that is paid once per sweep.
%
% Same output as one MATLAB per job, file for file. What a job's numbers take from the session is put
% back to a new session's state before each job:
%   - the random stream (the camera stage's noise draws): rng('default'), which is the state MATLAB starts
%     with; startup_sim2real and ISETCam's start draw nothing from it (checked 2026-12-19, and compared at
%     every call of this function: a "[jobs] NOTE" line says so when the stream is in another state);
%   - ISETCam's session: s2r.renderPayloadPoses starts a new one itself, as it always has.
% What stays from job to job changes no number: tables that are the same on every call (the empty scene,
% the sensor model before a frame's settings, calibration files, which are read again when their file
% changes), and the note that a pbrt.exe has sequence mode.
% What does NOT stay, so that each job is checked as a job in a new session is:
%   - the GPU-safety lint: every job's scene is linted again (s2r.renderPayloadPoses gives each call its
%     own S2R_LINT_CACHE value, and s2r.renderLocal reuses a passed lint only under the same value);
%   - the host and GPU preflights (never reused in any case);
%   - the running checks' rhythm: the auto-exposure replay and the band sums are checked on each job's
%     first frame and every 16th after it, as in a session of its own.
% A running check that found a difference (s2r.aeExposure, s2r.readMonoEXR) keeps its safe path for the
% rest of the session, as before: later jobs then run that path too. Same numbers, a little slower.
%
% Stopping and failing, as the sweep scripts expect:
%   - work/STOP_SWEEP: nothing is started after it appears (s2r.renderPayloadPoses stops between frames);
%   - the first job that errors ends the run: its error is printed, no later job starts, and this
%     function errors, so `matlab -batch` exits with a failure as it does for a single job. A sweep
%     script that waits for memory after a host-gate refusal and tries again starts a new MATLAB for the
%     jobs that are left, as today.
%
% opts.Names: a name per job for the log lines (default: the job's output folder name).
% opts.LogDir: also write each job's output to <LogDir>/<name>_<yyyymmdd_HHMMSS>.log (the whole run still
%   goes to the command window / standard output).
% opts.MinFreeCommitGiB: before each job wait until Windows reports at least this much free commit
%   (Win32_OperatingSystem FreeVirtualMemory, the number run_sweep.ps1 waits for; 0 = do not wait),
%   asking once a minute for opts.MaxWaitMin minutes at most, then start anyway (the host gate decides).
% results: one struct per job: name, status, seconds. Status: 'done'; 'failed'; 'stopped' (STOP_SWEEP was
% there when the job returned: frames may be missing, and the job is done only if every frame has its
% 3_mjpeg.png); 'not started'.

arguments
    jobs
    opts.Names cell = {}
    opts.LogDir char = ''
    opts.MinFreeCommitGiB (1,1) double {mustBeNonnegative} = 0
    opts.MaxWaitMin (1,1) double {mustBeNonnegative} = 120
end
if ischar(jobs) || isstring(jobs), jobs = readJobs(char(jobs)); end
n = numel(jobs);
for k = 1:n
    if ~iscell(jobs{k}) || numel(jobs{k}) < 2 || ~ischar(jobs{k}{1}) || ~ischar(jobs{k}{2})
        error('s2r:renderJobs', 'job %d is not an argument list for s2r.renderPayloadPoses ({trajectoryCsv, outDir, ...})', k);
    end
end
names = opts.Names;
if isempty(names)
    names = cell(1, n);
    for k = 1:n, [~, names{k}] = fileparts(jobs{k}{2}); end
elseif numel(names) ~= n
    error('s2r:renderJobs', '%d names for %d jobs', numel(names), n);
end
if ~isempty(opts.LogDir) && ~isfolder(opts.LogDir), mkdir(opts.LogDir); end
stopFile = s2r.paths().stopFile;
results = struct('name', names(:)', 'status', 'not started', 'seconds', NaN);
fprintf('[jobs] %d job(s) in this MATLAB session (process %d)\n', n, feature('getpid'));
% Every job below starts from rng('default'). That equals a job in a MATLAB of its own only while this
% session's stream is still in MATLAB's start state here (header): checked, not assumed.
atEntry = rng; rng('default'); startState = isequal(rng, atEntry); rng(atEntry);
if ~startState
    fprintf(['[jobs] NOTE: the random stream is not in MATLAB''s start state (something drew from it or seeded it before this ', ...
        'call: a start-up script, or earlier work in this session). Each job here starts from rng(''default''); a job in a ', ...
        'MATLAB of its own starts from the state its start-up leaves. If start-up is what moved the stream, the two get ', ...
        'different draws of the same noise model: please report this line. After earlier work in this session (an ', ...
        'earlier s2r.renderJobs call, say) the line is expected and changes nothing.\n']);
end
failure = [];
tAll = tic;
for k = 1:n
    waitForMemory(opts.MinFreeCommitGiB, opts.MaxWaitMin, stopFile, names{k});
    if isfile(stopFile)
        fprintf('[jobs] STOP_SWEEP present: stopping before %s\n', names{k});
        break
    end
    logging = false;
    if ~isempty(opts.LogDir)
        diary(fullfile(opts.LogDir, sprintf('%s_%s.log', names{k}, char(datetime('now', 'Format', 'yyyyMMdd_HHmmss')))));
        logging = true;
    end
    fprintf('\n[jobs] %d/%d %s: start\n', k, n, names{k});
    % a new session's state for everything a job's numbers or checks take from the session (header)
    rng('default');
    s2r.aeExposure('newjob');
    s2r.frameAsync('newjob');
    t0 = tic;
    try
        s2r.renderPayloadPoses(jobs{k}{:});
        results(k).status = 'done';
        % s2r.renderPayloadPoses returns without an error when STOP_SWEEP stops it between frames
        if isfile(stopFile), results(k).status = 'stopped'; end
    catch e
        failure = e;
        results(k).status = 'failed';
        fprintf('%s\n', getReport(e, 'extended', 'hyperlinks', 'off'));
    end
    results(k).seconds = toc(t0);
    mem = NaN; try, u = memory; mem = u.MemUsedMATLAB / 2^30; catch, end
    fprintf('[jobs] %d/%d %s: %s after %.1f s (MATLAB holds %.2f GiB)\n', k, n, names{k}, ...
        upper(results(k).status), results(k).seconds, mem);
    if logging, diary off; end
    if ~isempty(failure), break; end
end
fprintf('[jobs] %d done, %d failed, %d stopped by STOP_SWEEP (frames may be missing), %d not started; %.1f s in all\n', ...
    nnz(strcmp({results.status}, 'done')), nnz(strcmp({results.status}, 'failed')), ...
    nnz(strcmp({results.status}, 'stopped')), nnz(strcmp({results.status}, 'not started')), toc(tAll));
if ~isempty(failure)
    error('s2r:renderJobs', 'job %s failed (%s); no later job was started', ...
        results(find(strcmp({results.status}, 'failed'), 1)).name, failure.message);
end
end

function jobs = readJobs(file)
% one argument list per line, as MATLAB writes a cell array
lines = strtrim(splitlines(string(fileread(file))));
lines = lines(strlength(lines) > 0 & ~startsWith(lines, "%"));
jobs = cell(1, numel(lines));
for k = 1:numel(lines)
    if ~startsWith(lines(k), "{") || ~endsWith(lines(k), "}")
        error('s2r:renderJobs', '%s, job line %d is not a cell array ({...})', file, k);
    end
    jobs{k} = eval(lines(k));
end
end

function waitForMemory(needGiB, maxMin, stopFile, name)
if needGiB <= 0, return; end
for m = 0:maxMin
    [st, o] = system('powershell -NoProfile -Command "(Get-CimInstance Win32_OperatingSystem).FreeVirtualMemory / 1MB"');
    free = str2double(strtrim(o));
    if st ~= 0 || isnan(free) || free >= needGiB || m == maxMin || isfile(stopFile), return; end
    if mod(m, 5) == 0
        fprintf('[jobs] %s: waiting for memory (%.1f GiB free commit, need %.1f)\n', name, free, needGiB);
    end
    pause(60);
end
end
