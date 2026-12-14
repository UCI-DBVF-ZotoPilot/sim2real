function keyacc(listCsv, renderRoot, outRoot, opts)
% keyacc - warp accuracy test over many poses: for every row of listCsv (name, ...) render the
% triplet trajectory <dir of listCsv>/<name>.csv with s2r.renderPayloadPoses ('KeyEvery', 2,
% 'RefRuns', 2: two keyframes, the warped middle pose, two full renders of it), then keycmp it.
% Results: <outRoot>/<name>/metrics.json + dn_*/; score with keyacc.py. Rerunnable: finished
% renders are skipped. Stops between poses on work/STOP_SWEEP (via renderPayloadPoses).
arguments
    listCsv char
    renderRoot char
    outRoot char
    opts.Rings char = '0.055:0.075,0.095:0.125,0.130:0.148@k7'
    opts.Floor char = '0.010:0.025'
end
L = readtable(listCsv, 'TextType', 'char');
trajDir = fileparts(listCsv);
for i = 1:height(L)
    if isfile(s2r.paths().stopFile), fprintf('[keyacc] STOP_SWEEP: stopping before %s\n', L.name{i}); return; end
    name = L.name{i};
    rDir = fullfile(renderRoot, name);
    fprintf('\n[keyacc] %d/%d %s\n', i, height(L), name);
    s2r.renderPayloadPoses(fullfile(trajDir, [name '.csv']), rDir, 'Rings', opts.Rings, 'Floor', opts.Floor, ...
        'KeyEvery', 2, 'RefRuns', 2);
    if isfile(s2r.paths().stopFile), return; end         % renderPayloadPoses stopped part-way
    o = fullfile(outRoot, name);
    if ~isfolder(o), mkdir(o); end
    keycmp(rDir, o, fullfile(o, 'metrics.json'));
end
end
