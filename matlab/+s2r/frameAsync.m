function varargout = frameAsync(cmd, varargin)
% s2r.frameAsync - the parts of a sequence frame that run beside MATLAB's main thread
% (s2r.renderPayloadPoses, s2r.renderLocal 'sequence'). None of them computes anything the frame's
% numbers depend on: they read a finished EXR, write a preview PNG, and run the MJPEG stage in one
% long-lived Python process instead of one process per frame. Same files, same bytes; the camera stage
% itself (sums, blur, exposure, noise draws) stays on the main thread, in frame order.
%
%   s2r.frameAsync('mjpeg', dnPng, preview)  MJPEG stage for a written 2_sensor_dn.png. Waits first for the
%                                            frame's preview future (T.preview of s2r.twinRender
%                                            'previewAsync'; [] = none) and raises its error, so
%                                            3_mjpeg.png, the file that marks a frame as done, can never
%                                            exist before the frame's other files are complete. Then
%                                            sends the request and returns; a failed encode is a warning
%                                            (as s2r.mjpegStage), reported by a later 'drain'.
%   s2r.frameAsync('drain')                  collect the answers that have arrived (never blocks)
%   s2r.frameAsync('flush')                  wait for every answer (120 s at most, then the one-process path)
%   s2r.frameAsync('finish')                 the same, then end the Python process
%   s2r.frameAsync('stop')                   error exits (onCleanup): cancel read-aheads, short wait, end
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
    Q = struct('proc', [], 'in', [], 'out', [], 'pending', {{}}, 'noServer', false, 'ahead', {{}});
end
switch cmd
    case 'mjpeg'
        [dnPng, preview] = varargin{:};
        if ~isempty(preview)
            if ~wait(preview, 'finished', 120)
                cancel(preview);
                error('s2r:frameAsync', 'the preview image beside %s was not written within 120 s', dnPng);
            end
            if ~isempty(preview.Error)
                error('s2r:frameAsync', 'the preview image beside %s was not written: %s', dnPng, preview.Error.message);
            end
        end
        Q = drain(Q);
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
    case 'drain'
        Q = drain(Q);
    case 'flush'
        Q = finish(Q, 120, true, false);
    case 'finish'
        Q = finish(Q, 120, true, true);
    case 'stop'
        for k = 1:numel(Q.ahead)
            try, cancel(Q.ahead{k}); catch, end
        end
        Q.ahead = {};
        try
            Q = finish(Q, 15, false, true);
        catch e
            fprintf('[frame] closing the MJPEG process: %s\n', e.message);
            Q = closeServer(Q);
        end
    case 'ahead'
        [logf, statf, j] = varargin{:};
        fut = parfeval(backgroundPool, @aheadRead, 1, logf, statf, j, 3600);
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
    case 'state'                                          % for tests
        varargout{1} = struct('server', ~isempty(Q.proc), 'pending', numel(Q.pending), 'noServer', Q.noServer);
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

function pre = aheadRead(logf, statf, j, maxWait)
% (background thread) wait for the j-th finished-frame line of pbrt's sequence log, then read that EXR's
% radiance bands. No arithmetic here. Ends empty when pbrt has ended without that line.
pre = [];
t0 = tic;
while toc(t0) < maxWait
    ended = isfile(statf);
    tok = {};
    if isfile(logf)
        tok = regexp(fileread(logf), '\[s2r-seq\] frame (\d+)/\d+ (\S+) object', 'tokens');
    end
    if numel(tok) >= j
        pre = s2r.readMonoEXR('read', tok{j}{2});
        return
    end
    if ended, return; end
    pause(0.02);
end
end
