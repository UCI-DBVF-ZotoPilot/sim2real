"""Every threshold calibkit uses, in one place. Each has a measured or cited reason in
docs/thresholds.md; change nothing here without updating that table.

All pixel values are for the image the camera delivers. Values marked (scaled) are given for a
1280x800 image and scaled with the short image side for other resolutions.
"""

MIN_CORNERS = 6            # a view must fix its own 6-dof pose (2 equations per corner)
DUP_PX = 2.0               # same pose if the median corner shift is below this
OUTLIER_SIGMA = 5.0        # corner outlier: residual > 5 x its own view's robust noise
BAD_VIEW_FRACTION = 0.2    # > 20% outlier corners in one view = misdetected board, drop the view
COVER_FRACTION = 0.05      # every image point needs a saved corner within 5% of the short side (40 px @ 800)
TILT_DEG = 35.0            # a "tilt" view: board normal >= 35 deg from the optical axis
TILT_DIRECTIONS = ("left", "right", "top", "bottom")   # which board edge is nearer the camera
STILL_PX_PER_S = 30.0      # stillness: corners move slower than this (px per second)
STILL_WINDOW_S = 0.3       # ... over this long
BUDGET_PX = 0.5            # done when the 95% projection uncertainty is below this everywhere
K95 = 2.0                  # ~95% for a Gaussian (1.96 rounded)
SAVE_GAIN = 0.03           # uncertainty phase: save a frame only if it cuts the worst uncertainty >= 3%
SATURATION_WARN = 0.20     # warn (never reject) above 20% saturated board pixels: corner noise grows beyond it
DEFAULT_SIGMA_PX = 0.1     # corner noise assumed before the first fit (measured 0.06 per axis on the B0332)


def cover_px(size) -> float:
    return COVER_FRACTION * min(size)
