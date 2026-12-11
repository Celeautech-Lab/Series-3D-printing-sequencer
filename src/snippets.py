"""Building blocks for the transition G-code.

Values that depend on the machine, the filament or the plate are left as
``<SET_…>`` placeholders: the application warns while one remains, and a
firmware rejects the line, so a snippet can never run with a made-up value.
"""

from __future__ import annotations

SNIPPETS: list[tuple[str, str, str]] = [
    # (title, description, G-code)
    ("Lift the nozzle",
     "Relative Z move away from the part, then back to absolute coordinates.",
     "; lift the nozzle\nG91\nG1 Z<SET_LIFT_MM> F600\nG90"),
    ("Reset the extruder position",
     "Needed with absolute extrusion (M82) so the next part starts from E0.",
     "; reset extruder\nG92 E0"),
    ("Park the head",
     "Move the head away from the plate before ejection (absolute coordinates).",
     "; park the head\nG90\nG1 X<SET_PARK_X> Y<SET_PARK_Y> F6000"),
    ("Wait for the bed to cool (Klipper)",
     "Many materials release from the plate once it has cooled. Turns the bed off, "
     "waits, then reheats it for the next part.",
     "; cool the bed for release\nM140 S0\n"
     "TEMPERATURE_WAIT SENSOR=heater_bed MAXIMUM=<SET_RELEASE_TEMP>\n"
     "M190 S<SET_BED_TEMP>"),
    ("Pause for a fixed time",
     "Dwell; P is in milliseconds.",
     "; dwell\nG4 P<SET_MS>"),
    ("Advance the belt (Klipper manual_stepper)",
     "Needs a [manual_stepper] section; the name, distance and speed are yours.",
     "; eject on the belt\nMANUAL_STEPPER STEPPER=<SET_STEPPER_NAME> "
     "MOVE=<SET_DISTANCE_MM> SPEED=<SET_SPEED>"),
    ("Show progress",
     "Display message; the firmware must support M117 (Klipper: [display_status]).",
     "M117 Done {PART_INDEX}/{PART_COUNT}"),
    ("Remember the last finished part (Klipper)",
     "Needs a [save_variables] section. After a stop, the value tells where to "
     "resume (Start at part = value + 1).",
     "SAVE_VARIABLE VARIABLE=last_part VALUE={PART_INDEX}"),
]
