function writeJson(file, value)
% s2r.writeJson - write a struct (or any jsonencode-able value) to a JSON file.
fid = fopen(file, 'w');
fprintf(fid, '%s', jsonencode(value));
fclose(fid);
end
