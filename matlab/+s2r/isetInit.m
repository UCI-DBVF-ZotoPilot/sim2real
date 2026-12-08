function isetInit()
% s2r.isetInit - ISETCam's ieInit for use inside functions.
%
% ieInit is a script that ends in clearvars, which would wipe a calling function's arguments. This
% does the rest of it: close figures, clear globals, start a fresh ISET session.

close all
clear global
ieInitSession;
end
