function g = payloadGeometry()
% s2r.payloadGeometry - payload dimensions in metres, from assets/payload/geometry.json.
%
%   g = s2r.payloadGeometry();
%   g.top_z_m          highest point (funnel rim): focus distance = camera height - top_z_m
%   g.ring_z_m         plane of the painted rings (funnel cone at r ~ 9 cm)
%   g.lift_on_grass_m  payload height above the soil when resting on the sward
g = jsondecode(fileread(s2r.paths().payloadGeometry));
end
