# BOOX timeline v1

All times are SECONDS (numbers). Start inclusive, end exclusive. Paths absolute. Adapters treat the input as read only. All exceptions bubble to caller. All exports return dict with path (str) and warnings (list of str), JSON types only. Modules must be safe to import with missing optional dependencies.

Project keys: id, name, width (even int), height (even int), fps (int), revision (int), tracks (list).
Track keys: id, name, kind ("video"|"audio"|"text"), clips (list sorted by start). Video tracks bottom to top, then text on top. No overlap on a single track.
Clip always has id (str), start and duration (seconds). Video and audio have path (absolute), source_start (default 0), speed (default 1), volume (default 1). Source duration = duration * speed. Video can contain static images (image: true). Audio may have fade_in and fade_out seconds. Text has text (str). Any other keys are optional.

* transform (dict, video/text) x,y in Jianying normalized units (0 center, x positive right, y positive up, 1 means half canvas, text default y=-0.72, other defaults 0), scale_x and scale_y (default 1), rotation degrees clockwise, alpha (default 1), flip_horizontal, flip_vertical booleans.
* style (dict, text) font (optional name), size (in Jianying units, default 6), color (#RRGGBB default white), bold, italic, underline, align (left/center/right, default center), stroke_color (#RRGGBB), stroke_width (0-100, default 0), background_color (#RRGGBB, optional), background_alpha (0-1), letter_spacing, line_spacing.
* keyframes (list) each {property: str, time: seconds relative to clip, value: float}, linear, zero or more. Video property names position_x, position_y, rotation, scale_x, scale_y, uniform_scale, alpha, saturation, contrast, brightness, volume. Audio only volume.
* effects (list) each {kind: str, name: str, params: dict}. Kinds: transition (duration in seconds, attached to earlier clip), animation (params: duration, phase="in"|"out"|"group"|"loop"; video or text), filter (intensity 0..100), mask (center_x,center_y,size,rotation,feather,invert,rect_width,round_corner), background (name=blur or color, params: blur 0..1,color #RRGGBBAA), video_effect and audio_effect (params: values list of floats 0..100 or nulls, optional category). No requirement for extra effect types. Defaults optional values may not be present.

Local validation and packaging run from BOOX root via .venv/Scripts/python.exe -m pytest -q. No reliance on cwd in adapters.
