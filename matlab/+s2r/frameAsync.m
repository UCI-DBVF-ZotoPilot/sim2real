function varargout = frameAsync(cmd, varargin)
% s2r.frameAsync - the parts of a sequence frame that run beside MATLAB's main thread
% (s2r.renderPayloadPoses, s2r.renderLocal 'sequence'). None of them computes anything the frame's
% numbers depend on: they read a finished EXR, write the frame's two PNGs, and run the MJPEG stage in one
% long-lived Python process instead of one process per frame. Same files, same pixels; the camera stage
% itself (blur, exposure, noise draws) stays on the main thread, in frame order. One exception, checked
% while it is used: the EXR's band loop may run on the reading thread (s2r.readMonoEXR).
%
%   s2r.frameAsync('mjpeg', dnPng, futs, exr)  MJPEG stage for 2_sensor_dn.png. futs: the futures of the
%                                            frame's image files (T.preview of s2r.twinRender
%                                            'previewAsync': the preview PNG and the DN PNG; [] = none).
%                                            exr (optional): the frame's sequence EXR, deleted when the
%                                            request is sent, so never before the frame's image files
%                                            are on disk (the order before the background writes). If
%                                            another program still has it open (a virus scanner reading
%                                            the new file), it is tried again at every later call and
%                                            for 3 s at 'flush' / 'finish'; one that is still there is
%                                            named in a '[frame]' line.
%                                            Returns at once. The request goes to the Python process
%                                            only when those futures have finished without error (at a
%                                            later 'mjpeg', 'drain', 'flush' or 'finish'; their error is
%                                            raised there), and requests go in frame order, so 3_mjpeg.png,
%                                            the file that marks a frame as done, can never exist before
%                                            the frame's other files are complete. A failed encode is a
%                                            warning (as s2r.mjpegStage), reported by a later 'drain'.
%   s2r.frameAsync('drain')                  send what is ready, collect the answers that have arrived
%                                            (never blocks)
%   s2r.frameAsync('reader', k)              k = s2r.readMonoEXR('consts', radianceScale): the 'ahead'
%                                            reads from now on also run the band loop ([] = bands only)
%   s2r.frameAsync('flush')                  wait for every answer (120 s at most, then the one-process path)
%   s2r.frameAsync('finish')                 the same, then end the Python process
%   s2r.frameAsync('stop')                   error exits (onCleanup): cancel read-aheads, short wait, end
%   s2r.frameAsync('newjob')                 s2r.renderJobs, before each job: the state of a new session
%   fut = s2r.frameAsync('ahead', logf, statf, j)
%                                            background read of the EXR that the j-th '[s2r-seq] frame'
%                                            line of pbrt's sequence log will name (the line is printed
%                                            after the file is closed); ends with [] when pbrt ends first
%   pre = s2r.frameAsync('take', fut, exr)   that read's result for s2r.readMonoEXR, or [] (not this
%                                            file, failed, cancelled): the caller then reads it itself
%
% If the Python process cannot start, dies or answers out of order, the frames waiting for it are redone
% with s2r.mjpegStage (one process each, as before) and the rest of the session uses that path.
persistent Q
if isempty(Q)
    Q = struct('proc', [], 'in', [], 'out', [], 'pending', {{}}, 'noServer', false, 'ahead', {{}}, ...
        'waiting', {{}}, 'reader', [], 'exrs', {{}});
end
switch cmd
    case 'mjpeg'
        [dnPng, futs] = varargin{1:2};
        exr = ''; if numel(varargin) >= 3, exr = varargin{3}; end
        Q.waiting{end + 1} = struct('png', dnPng, 'futs', {futs}, 't0', tic, 'exr', exr);
        Q = drain(Q);
        Q = promote(Q);
    case 'drain'
        Q = drain(Q);
        Q = promote(Q);
        Q = removeExr(Q, '');
    case 'reader'
        Q.reader = varargin{1};
    case 'flush'
        Q = finish(Q, 120, true, false);
    case 'finish'
        Q = finish(Q, 120, true, true);
        Q.reader = [];
    case 'stop'
        for k = 1:numel(Q.ahead)
            try, cancel(Q.ahead{k}); catch, end
        end
        Q.ahead = {};
        Q.waiting = {};                                   % their frames are not marked done: redone on a rerun
                                                          % (their EXRs stay, as after any frame that failed)
        Q = removeExr(Q, ''); Q.exrs = {};
        Q.reader = [];
        try
            Q = finish(Q, 15, false, true);
        catch e
            fprintf('[frame] closing the MJPEG process: %s\n', e.message);
            Q = closeServer(Q);
        end
    case 'ahead'
        [logf, statf, j] = varargin{:};
        k = Q.reader; keep = true;
        if ~isempty(k)
            st = s2r.readMonoEXR('stats');
            every = str2double(getenv('S2R_BAND_CHECK')); if isnan(every), every = 16; end
            if st.threadOff, k = []; else, keep = every > 0 && mod(j - 1, every) == 0; end
        end
        fut = parfeval(backgroundPool, @aheadRead, 1, logf, statf, j, 3600, k, keep);
        live = cellfun(@(f) ~strcmp(f.State, 'finished'), Q.ahead);
        Q.ahead = [Q.ahead(live), {fut}];
        varargout{1} = fut;
    case 'take'
        [fut, exr] = varargin{:};
        pre = [];
        if ~isempty(fut)
            if wait(fut, 'finished', 300) && isempty(fut.Error)
                pre = fetchOutputs(fut);
                if ~isstruct(pre) || ~strcmp(pre.file, exr), pre = []; end
            else
                cancel(fut);
            end
        end
        varargout{1} = pre;
    case 'newjob'                                         % s2r.renderJobs, before each job
        % as a new MATLAB session would be: nothing left from an earlier job, and the MJPEG server is
        % tried again if an earlier job had lost it
        if ~isempty(Q.proc) || ~isempty(Q.waiting) || ~isempty(Q.pending)
            error('s2r:frameAsync', 'newjob: the last job has not ended (call ''finish'' or ''stop'' first)');
        end
        for k = 1:numel(Q.ahead)                          % (ended with their pbrt; cancelled if not)
            try, cancel(Q.ahead{k}); catch, end
        end
        Q.ahead = {}; Q.noServer = false; Q.reader = []; Q.exrs = {};
    case 'state'                                          % for tests
        varargout{1} = struct('server', ~isempty(Q.proc), 'pending', numel(Q.pending), 'noServer', Q.noServer, ...
            'waiting', numel(Q.waiting));
    otherwise
        error('s2r:frameAsync', 'unknown command %s', cmd);
end
end

function Q = startServer(Q)
% python -m s2r.camera.mjpeg_server with the interpreter of s2r.mjpegStage; 'ready' within 30 s
try
    pb = java.lang.ProcessBuilder({s2r.config().python, '-m', 's2r.camera.mjpeg_server'});
    pb.redirectErrorStream(true);
    proc = pb.start();
    in = java.io.BufferedWriter(java.io.OutputStreamWriter(proc.getOutputStream(), 'UTF-8'));
    out = java.io.BufferedReader(java.io.InputStreamReader(proc.getInputStream(), 'UTF-8'));
    t0 = tic; first = ''; said = {};
    while toc(t0) < 30
        if out.ready()
            first = char(out.readLine()); said{end + 1} = first; %#ok<AGROW>
            if strcmp(first, 'ready'), break; end
        elseif ~proc.isAlive()
            break
        else
            pause(0.005);
        end
    end
    if ~strcmp(first, 'ready')
        proc.destroyForcibly();
        error('no ''ready'' from the process (%s)', strjoin(said, ' | '));
    end
    Q.proc = proc; Q.in = in; Q.out = out;
catch e
    Q.noServer = true; Q.proc = []; Q.in = []; Q.out = [];
    warning('s2r:frameAsync', 'MJPEG server did not start (%s): one Python process per frame instead', e.message);
end
end

function Q = promote(Q)
% send the MJPEG requests whose image files are written, in frame order; stop at the first that is not
while ~isempty(Q.waiting)
    w = Q.waiting{1};
    for k = 1:numel(w.futs)
        if ~any(strcmp(w.futs(k).State, {'finished', 'failed'}))
            if toc(w.t0) > 120
                error('s2r:frameAsync', 'an image file beside %s was not written within 120 s', w.png);
            end
            return
        end
    end
    for k = 1:numel(w.futs)
        if ~isempty(w.futs(k).Error)
            error('s2r:frameAsync', 'an image file beside %s was not written: %s', w.png, w.futs(k).Error.message);
        end
    end
    Q.waiting(1) = [];
    Q = send(Q, w.png);
    Q = removeExr(Q, w.exr);                              % sequence EXRs: one per frame, ~110 MB each
end
end

function Q = removeExr(Q, exr)
% delete this EXR and those that could not be deleted before; what is still open elsewhere stays listed
if ~isempty(exr), Q.exrs{end + 1} = exr; end
if isempty(Q.exrs), return; end
ws = warning('off', 'MATLAB:DELETE:Permission');
left = {};
for k = 1:numel(Q.exrs)
    if isfile(Q.exrs{k})
        delete(Q.exrs{k});
        if isfile(Q.exrs{k}), left{end + 1} = Q.exrs{k}; end %#ok<AGROW>
    end
end
warning(ws);
Q.exrs = left;
end

function Q = send(Q, dnPng)
if isempty(Q.proc) && ~Q.noServer, Q = startServer(Q); end
if ~isempty(Q.proc)
    try
        Q.in.write([dnPng newline]); Q.in.flush();
        Q.pending{end + 1} = dnPng;
        return
    catch e
        Q = serverLost(Q, e.message);
    end
end
s2r.mjpegStage(dnPng);
end

function Q = drain(Q)
if isempty(Q.proc), return; end
try
    while Q.out.ready()
        line = char(Q.out.readLine());
        if isempty(Q.pending) || ~(startsWith(line, 'ok ') || startsWith(line, 'fail '))
            fprintf('[mjpeg] %s\n', line);                % not an answer (a Python warning, say)
            continue
        end
        want = Q.pending{1};
        if strcmp(line, ['ok ' want])
            Q.pending(1) = [];
        elseif startsWith(line, ['fail ' want ' :: '])
            Q.pending(1) = [];
            warning('s2r:mjpeg', 'mjpeg stage failed: %s', line);   % as s2r.mjpegStage: the sweep keeps going
        else
            Q = serverLost(Q, sprintf('answer "%s" while waiting for %s', line, want));
            return
        end
    end
    if ~isempty(Q.pending) && ~Q.proc.isAlive() && ~Q.out.ready()
        Q = serverLost(Q, 'the process ended');
    end
catch e
    Q = serverLost(Q, e.message);
end
end

function Q = finish(Q, maxWait, redo, close)
t0 = tic;
while ~isempty(Q.waiting)                                 % image files still being written: send as they finish
    Q = drain(Q);
    Q = promote(Q);                                       % (raises a failed or 120 s late write)
    if ~isempty(Q.waiting), pause(0.002); end
end
tx = tic;
Q = removeExr(Q, '');
while ~isempty(Q.exrs) && toc(tx) < 3
    pause(0.05);
    Q = removeExr(Q, '');
end
if ~isempty(Q.exrs)
    fprintf('[frame] %d sequence EXR(s) still open in another program, not deleted: %s\n', numel(Q.exrs), strjoin(Q.exrs, ' '));
    Q.exrs = {};
end
while ~isempty(Q.proc) && ~isempty(Q.pending)
    Q = drain(Q);
    if isempty(Q.proc) || isempty(Q.pending), break; end
    if toc(t0) > maxWait
        if redo
            Q = serverLost(Q, sprintf('no answer in %d s', maxWait));
        else
            fprintf('[frame] %d MJPEG request(s) unanswered after %d s; those frames are not marked done\n', numel(Q.pending), maxWait);
            Q.pending = {};
        end
        break
    end
    pause(0.005);
end
if close, Q = closeServer(Q); end
end

function Q = serverLost(Q, why)
% redo what was waiting with one process per frame, and stay on that path
todo = Q.pending; Q.pending = {};
Q = closeServer(Q); Q.noServer = true;
warning('s2r:frameAsync', 'MJPEG server lost (%s): redoing %d frame(s) and continuing with one Python process per frame', ...
    why, numel(todo));
for k = 1:numel(todo), s2r.mjpegStage(todo{k}); end
end

function Q = closeServer(Q)
if ~isempty(Q.proc)
    try, Q.in.write(['quit' newline]); Q.in.flush(); catch, end
    try, Q.in.close(); catch, end                         % end of input also ends it
    try
        if ~Q.proc.waitFor(10, java.util.concurrent.TimeUnit.SECONDS)
            Q.proc.destroyForcibly();                     % our own helper process; never pbrt
        end
    catch
    end
end
Q.proc = []; Q.in = []; Q.out = []; Q.pending = {};
end

function pre = aheadRead(logf, statf, j, maxWait, k, keep)
% (background thread) wait for the j-th finished-frame line of pbrt's sequence log, then read that EXR's
% radiance bands and, with k (s2r.readMonoEXR 'consts'), run its band loop; keep: return the bands too,
% for the main thread's check (else one band's plane, chosen by j). Ends empty when pbrt has ended
% without that line.
pre = [];
t0 = tic;
while toc(t0) < maxWait
    ended = isfile(statf);
    tok = {};
    if isfile(logf)
        tok = regexp(fileread(logf), '\[s2r-seq\] frame (\d+)/\d+ (\S+) object', 'tokens');
    end
    if numel(tok) >= j
        if isempty(k)
            pre = s2r.readMonoEXR('read', tok{j}{2});
        else
            pre = s2r.readMonoEXR('read', tok{j}{2}, k, keep, j);
        end
        return
    end
    if ended, return; end
    pause(0.02);
end
end
