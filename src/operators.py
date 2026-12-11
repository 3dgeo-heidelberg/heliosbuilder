import xml.etree.ElementTree as ET
import os
import ast
import json
import bpy
import csv
import gpu
import math
import numpy as np
import queue
import subprocess
import sys
import threading
import time
import traceback
from mathutils import Vector, Euler
from datetime import datetime
from decimal import Decimal
from tempfile import TemporaryDirectory
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
from gpu_extras.batch import batch_for_shader

from . import utils as helios_utils
from . import in_memory as helios_memory


ADVANCED_SCANNER_SETTING_KEYS = (
    "scannerStgs_spacing_mode",
    "scannerStgs_head_rotation",
    "scannerStgs_pulse_freq",
    "scannerStgs_scan_angle",
    "scannerStgs_scan_freq",
    "scannerStgs_vertical_res",
    "scannerStgs_horizontal_res",
)

BASIC_SCANNER_SETTING_KEYS = (
    "scannerStgs_rotation_start_angle",
    "scannerStgs_rotation_stop_angle",
    "scannerStgs_max_duration",
    "scannerStgs_min_vertical_angle",
    "scannerStgs_max_vertical_angle",
    "scanner_info_type",
    "scanner_info_family",
    "scanner_info_optics_type",
)

HELIOS_SCRIPT_METADATA_BEGIN = "# HELIOS_BUILDER_METADATA_BEGIN"
HELIOS_SCRIPT_METADATA_END = "# HELIOS_BUILDER_METADATA_END"

_PENDING_CURVE_TRAJECTORIES = set()
_updating_curve_trajectories = False
_trajectory_curve_picker = None

_DIRECT_RUN_LOCK = threading.Lock()
_DIRECT_RUN_THREAD = None
_DIRECT_RUN_CANCEL_EVENT = threading.Event()
_DIRECT_RUN_PREVIEW_QUEUE = queue.Queue()
_DIRECT_RUN_PREVIEW_POINTS = np.empty((0, 3), dtype=np.float32)
_DIRECT_RUN_PREVIEW_TIMES = np.empty((0,), dtype=np.float64)
_DIRECT_RUN_PREVIEW_COLORS = np.empty((0, 4), dtype=np.float32)
_DIRECT_RUN_PREVIEW_BATCH = None
_DIRECT_RUN_PREVIEW_SHADER = None
_DIRECT_RUN_PREVIEW_HANDLE = None
_DIRECT_RUN_PREVIEW_ENABLED = False
_DIRECT_RUN_PREVIEW_POINT_LIMIT = 0
_DIRECT_RUN_PREVIEW_ANIMATION = None
_DIRECT_RUN_STATE = {
    "running": False,
    "status": "Idle",
    "error": "",
    "result": "",
    "script_path": "",
    "log_path": "",
    "started_at": 0.0,
    "finished_at": 0.0,
    "cancel_requested": False,
    "preview_points": 0,
    "progress": 0.0,
}


def absolute_blender_path(path, fallback=""):
    """Resolve Blender-relative and ordinary relative paths absolutely."""
    return os.path.abspath(bpy.path.abspath(path or fallback))


def external_app_environment():
    """Return an environment without Blender's active Python installation."""
    environment = os.environ.copy()
    for key in tuple(environment):
        if key.startswith("PYTHON") or key in {
            "LD_LIBRARY_PATH",
            "QT_PLUGIN_PATH",
            "QML2_IMPORT_PATH",
            "VIRTUAL_ENV",
            "VIRTUAL_ENV_PROMPT",
        }:
            environment.pop(key, None)
    return environment


def get_direct_run_state():
    with _DIRECT_RUN_LOCK:
        return dict(_DIRECT_RUN_STATE)


def update_direct_run_state(**changes):
    with _DIRECT_RUN_LOCK:
        _DIRECT_RUN_STATE.update(changes)


def direct_run_preview_colors(times):
    """Map measurement time from blue through cyan and yellow to red."""
    colors = np.ones((len(times), 4), dtype=np.float32)
    if len(times) == 0:
        return colors

    finite = np.isfinite(times)
    if not np.any(finite):
        colors[:, :3] = (1.0, 0.25, 0.05)
        return colors

    time_min = np.min(times[finite])
    time_span = np.max(times[finite]) - time_min
    normalized = np.zeros(len(times), dtype=np.float64)
    if time_span > 0.0:
        normalized[finite] = (times[finite] - time_min) / time_span

    phase = normalized * 3.0
    colors[:, 0] = np.clip(phase - 1.0, 0.0, 1.0)
    colors[:, 1] = np.clip(np.minimum(phase, 3.0 - phase), 0.0, 1.0)
    colors[:, 2] = np.clip(2.0 - phase, 0.0, 1.0)
    return colors


def draw_direct_run_preview():
    global _DIRECT_RUN_PREVIEW_BATCH
    global _DIRECT_RUN_PREVIEW_SHADER

    if len(_DIRECT_RUN_PREVIEW_POINTS) == 0:
        return
    if _DIRECT_RUN_PREVIEW_SHADER is None:
        _DIRECT_RUN_PREVIEW_SHADER = gpu.shader.from_builtin('POINT_FLAT_COLOR')
    if _DIRECT_RUN_PREVIEW_BATCH is None:
        _DIRECT_RUN_PREVIEW_BATCH = batch_for_shader(
            _DIRECT_RUN_PREVIEW_SHADER,
            'POINTS',
            {
                "pos": _DIRECT_RUN_PREVIEW_POINTS,
                "color": _DIRECT_RUN_PREVIEW_COLORS,
            },
        )
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('LESS_EQUAL')
        _DIRECT_RUN_PREVIEW_SHADER.bind()
        _DIRECT_RUN_PREVIEW_SHADER.uniform_float("size", 5.0)
        _DIRECT_RUN_PREVIEW_BATCH.draw(_DIRECT_RUN_PREVIEW_SHADER)
    finally:
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


def clear_direct_run_preview(remove_handler=False):
    global _DIRECT_RUN_PREVIEW_POINTS
    global _DIRECT_RUN_PREVIEW_TIMES
    global _DIRECT_RUN_PREVIEW_COLORS
    global _DIRECT_RUN_PREVIEW_BATCH
    global _DIRECT_RUN_PREVIEW_SHADER
    global _DIRECT_RUN_PREVIEW_HANDLE
    global _DIRECT_RUN_PREVIEW_ENABLED
    global _DIRECT_RUN_PREVIEW_ANIMATION

    _DIRECT_RUN_PREVIEW_ENABLED = False
    _DIRECT_RUN_PREVIEW_ANIMATION = None

    while True:
        try:
            _DIRECT_RUN_PREVIEW_QUEUE.get_nowait()
        except queue.Empty:
            break

    _DIRECT_RUN_PREVIEW_POINTS = np.empty((0, 3), dtype=np.float32)
    _DIRECT_RUN_PREVIEW_TIMES = np.empty((0,), dtype=np.float64)
    _DIRECT_RUN_PREVIEW_COLORS = np.empty((0, 4), dtype=np.float32)
    _DIRECT_RUN_PREVIEW_BATCH = None
    _DIRECT_RUN_PREVIEW_SHADER = None
    update_direct_run_state(preview_points=0)

    if remove_handler and _DIRECT_RUN_PREVIEW_HANDLE is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(
                _DIRECT_RUN_PREVIEW_HANDLE,
                'WINDOW',
            )
        except Exception:
            pass
        _DIRECT_RUN_PREVIEW_HANDLE = None


def start_direct_run_preview(max_points, animation=None):
    global _DIRECT_RUN_PREVIEW_HANDLE
    global _DIRECT_RUN_PREVIEW_ENABLED
    global _DIRECT_RUN_PREVIEW_POINT_LIMIT
    global _DIRECT_RUN_PREVIEW_ANIMATION

    clear_direct_run_preview(remove_handler=True)
    _DIRECT_RUN_PREVIEW_POINT_LIMIT = max(1, int(max_points))
    _DIRECT_RUN_PREVIEW_ANIMATION = animation
    _DIRECT_RUN_PREVIEW_HANDLE = bpy.types.SpaceView3D.draw_handler_add(
        draw_direct_run_preview,
        (),
        'WINDOW',
        'POST_VIEW',
    )
    _DIRECT_RUN_PREVIEW_ENABLED = True


def enqueue_direct_run_preview(
    points,
    times,
    replace=False,
    progress_time=None,
):
    if not _DIRECT_RUN_PREVIEW_ENABLED:
        return
    if points is None:
        if progress_time is None:
            return
        points = np.empty((0, 3), dtype=np.float32)
        times = np.empty((0,), dtype=np.float64)
    elif len(points) == 0 and not replace and progress_time is None:
        return

    _DIRECT_RUN_PREVIEW_QUEUE.put_nowait(
        (
            np.ascontiguousarray(points, dtype=np.float32),
            np.ascontiguousarray(times, dtype=np.float64),
            bool(replace),
            None if progress_time is None else float(progress_time),
        )
    )


def update_direct_run_preview_frame(progress_time):
    if progress_time is None or _DIRECT_RUN_PREVIEW_ANIMATION is None:
        return
    if not math.isfinite(progress_time):
        return

    start_frame, end_frame, fps = _DIRECT_RUN_PREVIEW_ANIMATION
    frame = min(
        max(start_frame + max(progress_time, 0.0) * fps, start_frame),
        end_frame,
    )
    whole_frame = math.floor(frame)
    bpy.context.scene.frame_set(whole_frame, subframe=frame - whole_frame)


def drain_direct_run_preview():
    global _DIRECT_RUN_PREVIEW_POINTS
    global _DIRECT_RUN_PREVIEW_TIMES
    global _DIRECT_RUN_PREVIEW_COLORS
    global _DIRECT_RUN_PREVIEW_BATCH

    point_chunks = []
    time_chunks = []
    replace_preview = False
    latest_progress_time = None
    while True:
        try:
            points, times, replace, progress_time = (
                _DIRECT_RUN_PREVIEW_QUEUE.get_nowait()
            )
            if progress_time is not None:
                latest_progress_time = progress_time
            if replace:
                point_chunks.clear()
                time_chunks.clear()
                replace_preview = True
            if len(points) > 0 or replace:
                point_chunks.append(points)
                time_chunks.append(times)
        except queue.Empty:
            break

    update_direct_run_preview_frame(latest_progress_time)
    if not point_chunks:
        return

    point_limit = _DIRECT_RUN_PREVIEW_POINT_LIMIT
    incoming_points = np.concatenate(point_chunks, axis=0)
    incoming_times = np.concatenate(time_chunks, axis=0)
    if replace_preview:
        _DIRECT_RUN_PREVIEW_POINTS = incoming_points[:point_limit]
        _DIRECT_RUN_PREVIEW_TIMES = incoming_times[:point_limit]
    else:
        _DIRECT_RUN_PREVIEW_POINTS = np.concatenate(
            (_DIRECT_RUN_PREVIEW_POINTS, incoming_points),
            axis=0,
        )
        _DIRECT_RUN_PREVIEW_TIMES = np.concatenate(
            (_DIRECT_RUN_PREVIEW_TIMES, incoming_times),
            axis=0,
        )
        if len(_DIRECT_RUN_PREVIEW_POINTS) > point_limit:
            _DIRECT_RUN_PREVIEW_POINTS = _DIRECT_RUN_PREVIEW_POINTS[-point_limit:]
            _DIRECT_RUN_PREVIEW_TIMES = _DIRECT_RUN_PREVIEW_TIMES[-point_limit:]

    _DIRECT_RUN_PREVIEW_COLORS = direct_run_preview_colors(
        _DIRECT_RUN_PREVIEW_TIMES
    )
    _DIRECT_RUN_PREVIEW_BATCH = None
    update_direct_run_state(preview_points=len(_DIRECT_RUN_PREVIEW_POINTS))


def direct_run_redraw_timer():
    global _DIRECT_RUN_THREAD

    if _DIRECT_RUN_THREAD is not None and not _DIRECT_RUN_THREAD.is_alive():
        _DIRECT_RUN_THREAD = None

    drain_direct_run_preview()

    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    except Exception:
        pass
    return (
        1/24
        if get_direct_run_state()["running"]
        or _DIRECT_RUN_THREAD is not None
        or not _DIRECT_RUN_PREVIEW_QUEUE.empty()
        else None
    )


def shutdown_direct_run_process():
    """Clear a finished in-process run during add-on shutdown."""
    global _DIRECT_RUN_THREAD

    clear_direct_run_preview(remove_handler=True)
    if _DIRECT_RUN_THREAD is not None and _DIRECT_RUN_THREAD.is_alive():
        return
    _DIRECT_RUN_THREAD = None
    update_direct_run_state(running=False, status="Idle")


def scanner_advanced_settings_enabled(platform_object):
    return bool(platform_object.get("scannerStgs_advanced_enabled", True))


def scanner_spacing_resolutions(platform_object, scene):
    """Return only the resolutions selected for supported TLS scanners."""
    scanner_key = platform_object.get("scannerStgs_name", scene.scannerStgs_name)
    if (
        platform_object.get("platform_mode", "TLS") != "TLS"
        or helios_utils.get_scanner_optics_type(scene, scanner_key) != "rotating"
    ):
        return 0.0, 0.0
    horizontal = float(platform_object.get(
        "scannerStgs_horizontal_res", scene.scannerStgs_horizontal_res,
    ))
    vertical = float(platform_object.get(
        "scannerStgs_vertical_res", scene.scannerStgs_vertical_res,
    ))
    legacy_mode = "RESOLUTION" if horizontal > 0.0 and vertical > 0.0 else "FREQUENCY"
    if platform_object.get("scannerStgs_spacing_mode", legacy_mode) != "RESOLUTION":
        return 0.0, 0.0
    if not (
        math.isfinite(horizontal) and math.isfinite(vertical)
        and horizontal > 0.0 and vertical > 0.0
    ):
        raise ValueError("H-Res and V-Res must both be greater than zero.")
    return horizontal, vertical


def write_scanner_head_rotation(script_file, head_rotation, comment="deg/s"):
    comment_suffix = f"    # {comment}" if comment else ""
    script_file.write(
        "    head_rotation={:.3f} * helios.units.deg / helios.units.s,{}\n".format(
            float(head_rotation),
            comment_suffix,
        )
    )


def scanner_max_duration(platform_object, scene):
    if "scannerStgs_max_duration" in platform_object:
        configured_duration = platform_object.get("scannerStgs_max_duration", 0.0)
    else:
        configured_duration = scene.scannerStgs_max_duration
    return max(float(configured_duration or 0.0), 0.0)


def scanner_rotation_interval(platform_object, full_revolution_if_equal=False):
    rotation_start = float(platform_object["scannerStgs_rotation_start_angle"])
    rotation_stop = float(platform_object["scannerStgs_rotation_stop_angle"])

    if full_revolution_if_equal and math.isclose(
        rotation_stop,
        rotation_start,
        abs_tol=1e-9,
    ):
        configured_rotation = float(
            platform_object.get("scannerStgs_head_rotation", 0.0) or 0.0
        )
        rotation_stop = rotation_start + (
            -360.0 if configured_rotation < 0.0 else 360.0
        )

    return rotation_start, rotation_stop


def scanner_head_rotation_for_duration(
    platform_object,
    max_duration,
    full_revolution_if_equal=True,
):
    rotation_start, rotation_stop = scanner_rotation_interval(
        platform_object,
        full_revolution_if_equal=full_revolution_if_equal,
    )

    return (rotation_stop - rotation_start) / max_duration


def scanner_settings_match(reference_platform, platform_object):
    basic_settings_match = all(
        reference_platform[key] == platform_object[key]
        for key in BASIC_SCANNER_SETTING_KEYS
    )
    if not basic_settings_match:
        return False

    reference_advanced_enabled = scanner_advanced_settings_enabled(reference_platform)
    platform_advanced_enabled = scanner_advanced_settings_enabled(platform_object)
    if reference_advanced_enabled != platform_advanced_enabled:
        return False

    if not reference_advanced_enabled:
        return True

    return all(
        reference_platform.get(key) == platform_object.get(key)
        for key in ADVANCED_SCANNER_SETTING_KEYS
    )


def ast_call_name(node):
    """Return a dotted function name for a call node."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent_name = ast_call_name(node.value)
        return f"{parent_name}.{node.attr}" if parent_name else node.attr
    return ""


def ast_string_value(node):
    """Return a string literal value from an AST node."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    try:
        value = ast.literal_eval(node)
    except (TypeError, ValueError, SyntaxError):
        return None
    return value if isinstance(value, str) else None


def ast_numeric_value(node):
    """Return the numeric part of a small HELIOS script expression."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = ast_numeric_value(node.operand)
        if value is None:
            return None
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Div)):
        left_value = ast_numeric_value(node.left)
        right_value = ast_numeric_value(node.right)
        if isinstance(node.op, ast.Mult):
            if left_value is not None and right_value is None:
                return left_value
            if right_value is not None and left_value is None:
                return right_value
            if left_value is not None and right_value is not None:
                return left_value * right_value
        else:
            if left_value is not None and right_value is None:
                return left_value
            if left_value is not None and right_value not in (None, 0):
                return left_value / right_value
    try:
        value = ast.literal_eval(node)
    except (TypeError, ValueError, SyntaxError):
        return None
    return float(value) if isinstance(value, (int, float)) else None


def ast_bool_value(node):
    """Return a boolean literal value from an AST node."""
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in {"True", "False"}:
        return node.id == "True"
    try:
        value = ast.literal_eval(node)
    except (TypeError, ValueError, SyntaxError):
        return None
    return value if isinstance(value, bool) else None


def ast_attribute_leaf(node):
    """Return the final attribute/name of an AST expression."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def ast_waypoint_list(node):
    """Return a list of x/y/z waypoint triples from a literal expression."""
    try:
        value = ast.literal_eval(node)
    except (TypeError, ValueError, SyntaxError):
        return []

    if not isinstance(value, (list, tuple)):
        return []

    waypoints = []
    for point in value:
        if not isinstance(point, (list, tuple)) or len(point) < 3:
            return []

        coords = []
        for coord in point[:3]:
            if not isinstance(coord, (int, float)):
                return []
            coords.append(float(coord))
        waypoints.append(coords)

    return waypoints


def parse_commented_helios_metadata(script_text):
    """Read the add-on metadata block appended to generated HELIOS scripts."""
    metadata_lines = []
    in_metadata_block = False

    for raw_line in script_text.splitlines():
        stripped_line = raw_line.lstrip()
        if stripped_line == HELIOS_SCRIPT_METADATA_BEGIN:
            in_metadata_block = True
            continue
        if stripped_line == HELIOS_SCRIPT_METADATA_END:
            break
        if not in_metadata_block:
            continue
        if not stripped_line.startswith("#"):
            continue

        metadata_line = stripped_line[1:]
        if metadata_line.startswith(" "):
            metadata_line = metadata_line[1:]
        metadata_lines.append(metadata_line)

    if not metadata_lines:
        return {}

    metadata_text = "\n".join(metadata_lines).strip()
    if not metadata_text:
        return {}

    try:
        metadata = json.loads(metadata_text)
    except json.JSONDecodeError:
        try:
            metadata = ast.literal_eval(metadata_text)
        except (TypeError, ValueError, SyntaxError):
            return {}

    return metadata if isinstance(metadata, dict) else {}


def apply_script_metadata(data, metadata):
    """Overlay explicit HELIOS-for-Blender metadata onto parsed script values."""
    if not metadata:
        return

    data["metadata"] = metadata
    if metadata.get("helios_root"):
        data["helios_root"] = metadata["helios_root"]

    platform_metadata = metadata.get("platform", {})
    if isinstance(platform_metadata, dict):
        if platform_metadata.get("mode"):
            data["platform_mode"] = platform_metadata["mode"]
        if platform_metadata.get("type"):
            data["platform_name"] = platform_metadata["type"]
        if platform_metadata.get("speed") is not None and platform_metadata.get("mode") != "TLS":
            data["platform_speed"] = platform_metadata["speed"]
        if isinstance(platform_metadata.get("scanner_mount"), dict):
            data["scanner_mount"] = platform_metadata["scanner_mount"]

    scanner_metadata = metadata.get("scanner", {})
    if isinstance(scanner_metadata, dict):
        if scanner_metadata.get("profile"):
            data["scanner_name"] = scanner_metadata["profile"]
        if scanner_metadata.get("advanced_enabled") is not None:
            data["scanner_advanced_enabled"] = bool(scanner_metadata["advanced_enabled"])
        if scanner_metadata.get("trajectory_time_interval") is not None:
            data["scanner_trajectory_time_interval"] = scanner_metadata["trajectory_time_interval"]
        if scanner_metadata.get("fov_preview_enabled") is not None:
            data["scanner_fov_preview_enabled"] = bool(scanner_metadata["fov_preview_enabled"])

    output_metadata = metadata.get("output", {})
    if isinstance(output_metadata, dict):
        if output_metadata.get("format"):
            data["format"] = output_metadata["format"]
        if output_metadata.get("verbosity"):
            data["verbosity"] = output_metadata["verbosity"]
        if output_metadata.get("live") is not None:
            data["live"] = bool(output_metadata["live"])


def build_helios_script_metadata(scene, platform_objects):
    """Build add-on-only metadata for round-tripping generated scripts."""
    platforms = []
    for platform_object in platform_objects:
        platforms.append({
            "name": platform_object.name,
            "mode": platform_object.get("platform_mode", scene.platform_mode),
            "type": platform_object.get("helios_platform_type", scene.helios_platform_type),
            "scanner_profile": platform_object.get("scannerStgs_name", scene.scannerStgs_name),
            "scanner_advanced_enabled": bool(
                platform_object.get(
                    "scannerStgs_advanced_enabled",
                    scene.scannerStgs_advanced_enabled,
                )
            ),
        })

    primary_platform = platforms[0] if platforms else {}
    primary_platform_type = primary_platform.get("type", scene.helios_platform_type)
    primary_platform_mode = primary_platform.get("mode", scene.platform_mode)
    primary_scanner_profile = primary_platform.get("scanner_profile", scene.scannerStgs_name)
    primary_scanner_advanced_enabled = primary_platform.get(
        "scanner_advanced_enabled",
        bool(scene.scannerStgs_advanced_enabled),
    )

    platform_metadata = {
        "type": primary_platform_type,
        "mode": primary_platform_mode,
    }
    if primary_platform_mode != "TLS":
        platform_metadata["speed"] = float(scene.platform_speed)
    if platform_objects:
        mount_position, mount_rotation = helios_utils.get_scanner_mount_pose(
            scene,
            platform_objects[0],
        )
        platform_metadata["scanner_mount"] = {
            "position": list(mount_position),
            "rotation_degrees": list(mount_rotation),
        }

    return {
        "version": 1,
        "helios_root": absolute_blender_path(scene.helios_root, "//output"),
        "platform": platform_metadata,
        "scanner": {
            "profile": primary_scanner_profile,
            "advanced_enabled": bool(primary_scanner_advanced_enabled),
            "trajectory_time_interval": float(scene.scannerStgs_trajectory_time_interval),
            "fov_preview_enabled": bool(scene.scannerFov_preview_enabled),
        },
        "output": {
            "format": scene.format_dropdown,
            "verbosity": scene.verbosity_dropdown,
            "live": bool(scene.helios_live_checkbox),
        },
        "platforms": platforms,
    }


def write_commented_helios_metadata(script_file, metadata):
    """Append a commented JSON metadata block to a HELIOS script."""
    script_file.write("\n")
    script_file.write(f"{HELIOS_SCRIPT_METADATA_BEGIN}\n")
    for line in json.dumps(metadata, indent=4, sort_keys=True).splitlines():
        script_file.write(f"# {line}\n")
    script_file.write(f"{HELIOS_SCRIPT_METADATA_END}\n")


def write_numpy_survey_output(script_file):
    """Export the measurements and trajectory returned by an NPY survey."""
    script_file.write('''# Export raw measurements and the simulated trajectory beside this script.
from pathlib import Path
import csv
import laspy
import numpy as np

script_path = Path(__file__).resolve()
if len(pc) == 0:
    raise RuntimeError("Survey returned no points; no point-cloud export was written")
header = laspy.LasHeader(point_format=3, version="1.2")
header.generating_software = f"HELIOS++{helios.__version__}"[:32]
header.offsets = np.min(pc["position"], axis=0)
header.scales = np.array([0.001, 0.001, 0.001])
# Keep the simulator's full values, avoiding collisions with standard LAS fields.
extra_fields = {
    name: f"{name}_raw" if name in {
        "intensity", "return_number", "number_of_returns", "classification"
    } else name
    for name in pc.dtype.names if name not in {"gps_time", "point_source_id"}
}
header.add_extra_dims([
    laspy.ExtraBytesParams(name=destination, type=pc.dtype.fields[source][0])
    for source, destination in extra_fields.items()
])
las = laspy.LasData(header)
las.x = pc["position"][:, 0]
las.y = pc["position"][:, 1]
las.z = pc["position"][:, 2]
for source, destination in extra_fields.items():
    las[destination] = pc[source]
las.point_source_id = pc["point_source_id"]
las.gps_time = pc["gps_time"]
las.write(script_path.with_suffix(".laz"))

with script_path.with_name(f"{script_path.stem}_traj.csv").open("w", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["gps_time", "x", "y", "z", "roll", "pitch", "yaw"])
    writer.writerows(zip(
        traj["gps_time"], traj["position"][:, 0], traj["position"][:, 1],
        traj["position"][:, 2], traj["roll"], traj["pitch"], traj["yaw"],
    ))

''')


def parse_helios_script(script_path):
    """Extract scene and survey settings from an auto-generated HELIOS script."""
    with open(script_path, "r", encoding="utf-8") as script_file:
        script_text = script_file.read()
        tree = ast.parse(script_text, filename=script_path)

    metadata = parse_commented_helios_metadata(script_text)

    data = {
        "metadata": metadata,
        "helios_root": None,
        "scene_part_paths": [],
        "scanner_name": None,
        "scanner_advanced_enabled": None,
        "scanner_trajectory_time_interval": None,
        "scanner_fov_preview_enabled": None,
        "platform_name": None,
        "platform_mode": None,
        "scanner_settings": {},
        "trajectory_path": None,
        "waypoints": [],
        "platform_speed": None,
        "static_leg": {},
        "verbosity": None,
        "format": None,
        "live": False,
    }

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "waypoints" for target in node.targets):
            continue

        waypoints = ast_waypoint_list(node.value)
        if waypoints:
            data["waypoints"] = waypoints

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        call_name = ast_call_name(node.func)
        if call_name.endswith("scanner_from_name") and node.args:
            data["scanner_name"] = ast_string_value(node.args[0])
        elif call_name.endswith("platform_from_name") and node.args:
            data["platform_name"] = ast_string_value(node.args[0])
        elif call_name.endswith("ScenePart.from_obj") and node.args:
            path = ast_string_value(node.args[0])
            if path:
                data["scene_part_paths"].append(path)
        elif call_name.endswith("ScannerSettings"):
            for keyword in node.keywords:
                if keyword.arg:
                    value = ast_numeric_value(keyword.value)
                    if value is not None:
                        data["scanner_settings"][keyword.arg] = value
        elif call_name.endswith("load_traj_csv"):
            for keyword in node.keywords:
                if keyword.arg == "csv":
                    data["trajectory_path"] = ast_string_value(keyword.value)
        elif call_name.endswith("DynamicPlatformSettings"):
            for keyword in node.keywords:
                if keyword.arg == "speed_m_s":
                    value = ast_numeric_value(keyword.value)
                    if value is not None:
                        data["platform_speed"] = value
        elif call_name.endswith("add_leg"):
            for keyword in node.keywords:
                if keyword.arg in {"x", "y", "z", "max_duration"}:
                    value = ast_numeric_value(keyword.value)
                    if value is not None:
                        data["static_leg"][keyword.arg] = value
        elif call_name.endswith("run"):
            for keyword in node.keywords:
                if keyword.arg == "verbosity":
                    data["verbosity"] = ast_attribute_leaf(keyword.value) or ast_string_value(keyword.value)
                elif keyword.arg == "format":
                    data["format"] = ast_attribute_leaf(keyword.value) or ast_string_value(keyword.value)
                elif keyword.arg == "live":
                    live = ast_bool_value(keyword.value)
                    if live is not None:
                        data["live"] = live

    for node in ast.walk(tree):
        if not isinstance(node, ast.Subscript):
            continue
        if ast_call_name(node.value) != "PLATFORM_REGISTRY":
            continue
        platform_name = ast_string_value(node.slice)
        if platform_name:
            data["platform_name"] = platform_name

    apply_script_metadata(data, metadata)
    return data


def infer_helios_root(script_path, scene_part_paths):
    """Infer the legacy survey workspace from a script or exported scene paths."""
    script_dir = os.path.dirname(os.path.abspath(script_path))
    if os.path.basename(script_dir) == "survey":
        return os.path.dirname(script_dir)

    for scene_path in scene_part_paths:
        normalized_path = os.path.abspath(scene_path)
        marker = os.path.join("data", "sceneparts")
        if marker in normalized_path:
            return normalized_path.split(marker)[0].rstrip(os.sep)

    return ""


def safe_set_enum_property(owner, property_name, value):
    """Set an enum property, ignoring unavailable values."""
    if not value:
        return False
    try:
        setattr(owner, property_name, value)
    except (AttributeError, TypeError, ValueError):
        return False
    return True


def apply_script_scanner_settings_to_scene(scene, script_data):
    """Apply parsed scanner and survey settings to the Blender scene."""
    scanner_name = script_data.get("scanner_name")
    if safe_set_enum_property(scene, "scannerStgs_name", scanner_name):
        scanner_info = helios_utils.get_scanner_profile_info(scene.helios_root, scanner_name)
        if scanner_info is not None:
            scene.scanner_info_type = scanner_info["name"]
            scene.scanner_info_family = scanner_info["family"]
            scene.scanner_info_optics_type = scanner_info["optics"]

    setting_map = {
        "pulse_frequency": ("scannerStgs_pulse_freq", int),
        "scan_angle": ("scannerStgs_scan_angle", float),
        "scan_frequency": ("scannerStgs_scan_freq", float),
        "head_rotation": ("scannerStgs_head_rotation", float),
        "vertical_resolution": ("scannerStgs_vertical_res", float),
        "horizontal_resolution": ("scannerStgs_horizontal_res", float),
        "rotation_start_angle": ("scannerStgs_rotation_start_angle", float),
        "rotation_stop_angle": ("scannerStgs_rotation_stop_angle", float),
        "min_vertical_angle": ("scannerStgs_min_vertical_angle", float),
        "max_vertical_angle": ("scannerStgs_max_vertical_angle", float),
    }
    scanner_settings = script_data.get("scanner_settings", {})
    scene.scannerStgs_spacing_mode = (
        'RESOLUTION'
        if scanner_settings.get("horizontal_resolution", 0.0) > 0.0
        and scanner_settings.get("vertical_resolution", 0.0) > 0.0
        else 'FREQUENCY'
    )
    for script_key, (scene_key, caster) in setting_map.items():
        if script_key in scanner_settings:
            setattr(scene, scene_key, caster(scanner_settings[script_key]))

    advanced_keys = {
        "pulse_frequency",
        "scan_angle",
        "scan_frequency",
        "head_rotation",
        "vertical_resolution",
        "horizontal_resolution",
    }
    scene.scannerStgs_advanced_enabled = any(
        key in scanner_settings
        for key in advanced_keys
    )
    if script_data.get("scanner_advanced_enabled") is not None:
        scene.scannerStgs_advanced_enabled = bool(script_data["scanner_advanced_enabled"])
    if script_data.get("scanner_trajectory_time_interval") is not None:
        scene.scannerStgs_trajectory_time_interval = float(script_data["scanner_trajectory_time_interval"])

    static_leg = script_data.get("static_leg", {})
    if "max_duration" in static_leg:
        scene.scannerStgs_max_duration = float(static_leg["max_duration"])


class ImportHeliosRootFolder(bpy.types.Operator, ImportHelper):
    """
    Select the directory for survey output.

    This operator allows you to choose the root directory containing
    HELIOS++ data files. The selected folder will be stored in the
    Blender scene and used as the base path for other import operations.
    """

    bl_idname = "import_scene.heliosroot"
    bl_label = "Select folder"

    filename_ext = ""
    filter_glob: StringProperty(default="", options={'HIDDEN'})

    directory: StringProperty(
        name="Output directory",
        description="Select the directory for generated surveys and results",
        subtype='DIR_PATH'
    )

    def execute(self, context):
        context.scene.helios_root = self.directory
        helios_utils.set_persisted_helios_root(context, self.directory)
        self.report({'INFO'}, f"Output directory set to: {self.directory}")
        return {'FINISHED'}


class OpenHeliosOutputFolderOperator(bpy.types.Operator):
    """Open the survey result folder."""

    bl_idname = "wm.open_helios_output_folder"
    bl_label = "Open Output Folder"
    bl_options = {'INTERNAL'}

    directory: StringProperty(subtype='DIR_PATH')

    def execute(self, context):
        directory = absolute_blender_path(self.directory)
        if not os.path.isdir(directory):
            self.report({'ERROR'}, f"Output folder not found: {directory}")
            return {'CANCELLED'}

        if sys.platform == "darwin":
            command = ["open", directory]
        elif os.name == "nt":
            command = ["explorer.exe", directory]
        else:
            command = ["xdg-open", directory]

        try:
            subprocess.Popen(
                command,
                env=external_app_environment(),
                start_new_session=True,
            )
        except OSError as exc:
            self.report({'ERROR'}, f"Could not open output folder: {exc}")
            return {'CANCELLED'}
        return {'FINISHED'}


class ClearHeliosLivePreviewOperator(bpy.types.Operator):
    """Remove the direct-run point preview from Blender's viewport."""

    bl_idname = "wm.clear_helios_live_preview"
    bl_label = "Clear Live Preview"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return get_direct_run_state().get("preview_points", 0) > 0

    def execute(self, context):
        clear_direct_run_preview(remove_handler=True)
        try:
            for window in context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == 'VIEW_3D':
                        area.tag_redraw()
        except Exception:
            pass
        self.report({'INFO'}, "Live point preview cleared.")
        return {'FINISHED'}


class ImportSceneOperator(bpy.types.Operator, ImportHelper):
    """
    Import a HELIOS++ scene from an existing XML file.

    This operator loads a HELIOS++ scene description XML file,
    imports referenced OBJ models, and applies scale, translation,
    and rotation as specified in the XML.
    """
    bl_idname = "import_scene.heliosxml"
    bl_label = "Import scene"

    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml", options={'HIDDEN'})

    def execute(self, context):
        scene = context.scene
        window = context.window
        try:
            if window is not None:
                window.cursor_modal_set('WAIT')
            helios_utils.validate_scene_xml(self.filepath)
            tree = ET.parse(self.filepath)
            root = tree.getroot()
            imported_part_count = 0
            mesh_preview_count = 0
            bbox_preview_count = 0
            imported_scene_objects = []
            scene_origin_offset = None
            warnings = []
            mtl_cache = {}
            material_cache = {}

            for index, part in enumerate(root.findall(".//part"), start=1):
                part_spec = helios_utils.parse_scene_part(part)
                loader_type = part_spec["loader_type"]
                if loader_type is None:
                    continue

                source_path = helios_utils.resolve_scene_part_path(
                    os.path.dirname(self.filepath),
                    part_spec["loader_params"].get("filepath"),
                )
                if not source_path:
                    warnings.append(f"Part {index}: missing filepath for {loader_type}")
                    continue
                if not os.path.exists(source_path):
                    warnings.append(f"Part {index}: source file not found: {source_path}")
                    continue

                bpy.ops.object.select_all(action='DESELECT')

                if loader_type == "objloader":
                    bpy.ops.wm.obj_import(
                        filepath=source_path,
                        up_axis=part_spec["up_axis"],
                        forward_axis=part_spec["forward_axis"],
                    )
                    imported_objects = list(context.selected_objects)
                    helios_utils.import_helios_material_settings(
                        source_path, imported_objects, mtl_cache, material_cache,
                    )
                elif loader_type in helios_utils.NON_OBJ_SCENE_PART_LOADERS:
                    preview_name = helios_utils.build_scene_part_preview_name(
                        loader_type,
                        source_path,
                        index,
                    )
                    imported_objects, preview_mode, preview_errors = helios_utils.create_scene_part_preview(
                        context,
                        scene,
                        preview_name,
                        loader_type,
                        source_path,
                        part_spec["loader_params"],
                    )
                    if imported_objects is None:
                        warnings.append(
                            f"Part {index}: could not create preview for {loader_type} "
                            f"({'; '.join(preview_errors)})"
                        )
                        continue

                    if preview_mode == "mesh":
                        mesh_preview_count += 1
                    elif preview_mode == "bbox":
                        bbox_preview_count += 1
                else:
                    warnings.append(f"Part {index}: unsupported loader type {loader_type}")
                    continue

                helios_utils.apply_scene_part_transform(
                    imported_objects,
                    part_spec["scale"],
                    part_spec["offset"],
                    part_spec["rotation"],
                )

                if scene_origin_offset is None:
                    candidate_origin_offset = helios_utils.get_scene_preview_origin_offset(imported_objects)
                    if helios_utils.should_recenter_scene_preview(candidate_origin_offset):
                        scene_origin_offset = candidate_origin_offset
                        helios_utils.translate_objects(
                            imported_scene_objects + imported_objects,
                            scene_origin_offset,
                        )
                else:
                    helios_utils.translate_objects(imported_objects, scene_origin_offset)

                imported_scene_objects.extend(imported_objects)
                imported_part_count += 1

            if imported_part_count == 0:
                warning_message = warnings[0] if warnings else "No supported scene parts found."
                self.report({'ERROR'}, warning_message)
                return {'CANCELLED'}

            if warnings:
                print("\n".join(f"HELIOS scene import warning: {warning}" for warning in warnings))
                self.report(
                    {'WARNING'},
                    f"Imported {imported_part_count} scene parts "
                    f"({mesh_preview_count} mesh previews, {bbox_preview_count} bbox fallbacks). "
                    f"Skipped {len(warnings)} parts; see console for details."
                )
            else:
                self.report(
                    {'INFO'},
                    f"Scene imported from {self.filepath} "
                    f"({imported_part_count} parts, {mesh_preview_count} mesh previews, "
                    f"{bbox_preview_count} bbox fallbacks)"
                )
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        finally:
            if window is not None:
                window.cursor_modal_restore()


class PlatformImportHelpers:
    def get_platform_placeholder_height(self, context, default_height=1.5):
        scene = getattr(context, "scene", None)
        platform = helios_utils.get_platform_definition(
            getattr(scene, "helios_root", ""),
            getattr(scene, "helios_platform_type", ""),
        )
        scanner_mount = platform.find("scannerMount") if platform is not None else None
        mount_height = (
            helios_utils.parse_xml_float(scanner_mount.get("z"))
            if scanner_mount is not None
            else 0.0
        )
        return max(default_height, mount_height)

    def create_platform_placeholder(self, context, name, mode, location=(0, 0, 0), height=1.5, radius=2.4):
        height = self.get_platform_placeholder_height(context, height)
        bpy.ops.object.select_all(action='DESELECT')
        if mode == "TLS":
            bpy.ops.mesh.primitive_cone_add(vertices=1, radius1=0.4, radius2=0.0, depth=height, location=location)
        else:
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=24,
                ring_count=12,
                radius=1.0,
                location=location,
                scale=(radius * 0.75, radius, height / 2),
            )
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        platform_obj = context.active_object
        platform_obj.name = name
        platform_obj.rotation_mode = 'XYZ'
        for vertex in platform_obj.data.vertices:
            vertex.co.z += height / 2
        if mode != "TLS":
            for polygon in platform_obj.data.polygons:
                polygon.use_smooth = True
        platform_obj["helios_platform_placeholder"] = True
        platform_obj["helios_platform_preview_height"] = height
        context.scene.platform_mode = mode
        return platform_obj

    def import_tripod_platform(self, context, scene, location, warnings):
        """Import the HELIOS tripod OBJ for TLS surveys."""
        tripod_path = os.path.join(
            bpy.path.abspath(scene.helios_root),
            "platforms_obj",
            "platform_tripod.obj",
        )
        if not os.path.exists(tripod_path):
            return self.create_platform_placeholder(
                context,
                "Platform_Tripod",
                "TLS",
                location,
            )

        bpy.ops.object.select_all(action='DESELECT')
        bpy.ops.wm.obj_import(
            filepath=tripod_path,
            up_axis='Z',
            forward_axis='Y',
        )
        imported_objects = list(context.selected_objects)
        if not imported_objects:
            warnings.append(f"Tripod OBJ imported no objects: {tripod_path}")
            return self.create_platform_placeholder(
                context,
                "Platform_Tripod",
                "TLS",
                location,
            )

        platform_obj = context.active_object or imported_objects[0]
        platform_obj.name = "Platform_Tripod"
        platform_obj.rotation_mode = 'XYZ'
        platform_obj.location = location
        for obj in imported_objects:
            if obj != platform_obj:
                obj.location = location
        return platform_obj

    def curve_trajectory_waypoints(self, context, curve_obj):
        """Evaluate one Blender curve spline into ordered world-space points."""
        if curve_obj is None or curve_obj.type != 'CURVE':
            raise ValueError("Select a curve object for the trajectory.")
        if curve_obj.mode == 'EDIT':
            curve_obj.update_from_editmode()
        if len(curve_obj.data.splines) != 1:
            raise ValueError("The trajectory curve must contain exactly one spline. The selected object is either empty or contains multiple disconnected splines.")

        temporary_curve = curve_obj.data.copy()
        temporary_object = curve_obj.copy()
        evaluated_object = None
        temporary_object.data = temporary_curve
        temporary_object.animation_data_clear()
        temporary_object.parent = None
        temporary_object.constraints.clear()
        temporary_object.modifiers.clear()
        temporary_object.matrix_world = curve_obj.matrix_world.copy()
        temporary_curve.bevel_depth = 0.0
        temporary_curve.extrude = 0.0
        temporary_curve.bevel_object = None
        temporary_curve.taper_object = None
        context.scene.collection.objects.link(temporary_object)

        try:
            depsgraph = context.evaluated_depsgraph_get()
            depsgraph.update()
            evaluated_object = temporary_object.evaluated_get(depsgraph)
            mesh = evaluated_object.to_mesh()
            vertex_count = len(mesh.vertices)
            if vertex_count < 2 or not mesh.edges:
                raise ValueError("The trajectory curve must contain at least two points.")

            adjacency = [set() for _ in range(vertex_count)]
            for edge in mesh.edges:
                start, stop = edge.vertices
                adjacency[start].add(stop)
                adjacency[stop].add(start)

            if any(len(neighbors) not in {1, 2} for neighbors in adjacency):
                raise ValueError("The trajectory curve could not be reduced to one path.")

            endpoints = [
                index for index, neighbors in enumerate(adjacency)
                if len(neighbors) == 1
            ]
            if len(endpoints) not in {0, 2}:
                raise ValueError("The trajectory curve must be a single open or cyclic path.")

            cyclic = not endpoints
            start = min(endpoints) if endpoints else 0
            ordered_indices = [start]
            visited = {start}
            previous = None
            current = start

            while len(visited) < vertex_count:
                candidates = sorted(
                    neighbor for neighbor in adjacency[current]
                    if neighbor != previous and neighbor not in visited
                )
                if cyclic and previous is None and len(candidates) == 2:
                    candidates = candidates[:1]
                elif len(candidates) != 1:
                    raise ValueError("The trajectory curve contains disconnected geometry.")
                next_index = candidates[0]
                ordered_indices.append(next_index)
                visited.add(next_index)
                previous, current = current, next_index

            if cyclic:
                if start not in adjacency[current]:
                    raise ValueError("The cyclic trajectory curve is not connected.")
                ordered_indices.append(start)

            world_matrix = curve_obj.matrix_world
            waypoints = []
            for index in ordered_indices:
                point = world_matrix @ mesh.vertices[index].co
                if not waypoints or (point - Vector(waypoints[-1])).length > 1e-8:
                    waypoints.append(tuple(point))

            if len(waypoints) < 2:
                raise ValueError("The trajectory curve must contain two distinct points.")
            return waypoints
        finally:
            if evaluated_object is not None:
                evaluated_object.to_mesh_clear()
            bpy.data.objects.remove(temporary_object, do_unlink=True)
            bpy.data.curves.remove(temporary_curve)

    def animate_platform_waypoints(self, scene, platform_obj, waypoints, speed):
        """Animate a platform through world-space points at a constant speed."""
        if speed <= 0.0:
            raise ValueError("Platform speed must be greater than zero.")

        scene.waypoints.clear()
        for waypoint in waypoints:
            item = scene.waypoints.add()
            item.co = waypoint

        fps = scene.render.fps / (scene.render.fps_base or 1.0)
        if fps <= 0.0:
            raise ValueError("Scene frame rate must be greater than zero.")

        old_action = getattr(platform_obj.animation_data, "action", None)
        platform_obj.animation_data_clear()
        if old_action is not None and old_action.users == 0:
            bpy.data.actions.remove(old_action)
        platform_obj.rotation_mode = 'XYZ'
        current_frame = 1.0
        last_frame = 1
        previous_rotation = None

        for index, waypoint in enumerate(waypoints):
            if index < len(waypoints) - 1:
                direction = Vector(waypoints[index + 1]) - Vector(waypoint)
            else:
                direction = Vector(waypoint) - Vector(waypoints[index - 1])

            distance = direction.length
            if distance > 0.0:
                yaw = math.atan2(direction.y, direction.x) - math.pi / 2
                pitch = -math.asin(direction.z / distance)
                rotation = Euler((0.0, pitch, yaw), 'XYZ')
                if previous_rotation is not None:
                    rotation.make_compatible(previous_rotation)
                platform_obj.rotation_euler = rotation
                previous_rotation = rotation.copy()

            if index > 0:
                segment_length = (
                    Vector(waypoint) - Vector(waypoints[index - 1])
                ).length
                current_frame += max((segment_length / speed) * fps, 1.0)

            target_frame = int(round(current_frame))
            platform_obj.location = waypoint
            platform_obj.keyframe_insert(data_path="location", frame=target_frame)
            platform_obj.keyframe_insert(data_path="rotation_euler", frame=target_frame)
            last_frame = max(last_frame, target_frame)

        action = getattr(getattr(platform_obj, "animation_data", None), "action", None)
        for fcurve in helios_utils.iter_action_fcurves(action):
            for keyframe in fcurve.keyframe_points:
                keyframe.interpolation = 'LINEAR'

        scene.frame_end = last_frame
        return len(waypoints)


def platform_trajectory_curve(platform):
    curve = platform.get("trajectory_curve")
    return bpy.data.objects.get(curve) if isinstance(curve, str) else curve


def queue_platform_curve_trajectory_update(platform):
    if platform_trajectory_curve(platform) is not None:
        _PENDING_CURVE_TRAJECTORIES.add(platform.name)


def queue_curve_trajectory_updates(scene, depsgraph):
    if _updating_curve_trajectories:
        return
    updated = {update.id.original for update in depsgraph.updates}
    for platform in scene.objects:
        curve = platform_trajectory_curve(platform)
        if curve is not None and (curve in updated or curve.data in updated):
            _PENDING_CURVE_TRAJECTORIES.add(platform.name)


def update_curve_trajectories(context):
    global _updating_curve_trajectories
    pending = _PENDING_CURVE_TRAJECTORIES.copy()
    _PENDING_CURVE_TRAJECTORIES.clear()
    if not pending:
        return
    scene = context.scene
    frame, subframe = scene.frame_current, scene.frame_subframe
    helpers = PlatformImportHelpers()
    _updating_curve_trajectories = True
    try:
        for name in pending:
            platform = scene.objects.get(name)
            if platform is None:
                continue
            curve = platform_trajectory_curve(platform)
            if curve is None:
                continue
            try:
                waypoints = helpers.curve_trajectory_waypoints(context, curve)
                helpers.animate_platform_waypoints(
                    scene, platform, waypoints,
                    platform.get("platform_speed", scene.platform_speed),
                )
                platform["trajectory_curve"] = curve
                platform["waypoints"] = [list(point) for point in waypoints]
            except ValueError as exc:
                print(f"Could not update trajectory for {name}: {exc}")
    finally:
        scene.frame_set(frame, subframe=subframe)
        _updating_curve_trajectories = False


class ImportFromScript(PlatformImportHelpers, bpy.types.Operator, ImportHelper):
    """Import scene objects and survey settings from a HELIOS Python script."""

    bl_idname = "import_scene.heliosscript"
    bl_label = "Import from script"

    filename_ext = ".py"
    filter_glob: StringProperty(default="*.py", options={'HIDDEN'})

    def import_scene_part_objects(self, context, scene_part_paths):
        imported_count = 0
        warnings = []
        mtl_cache = {}
        material_cache = {}

        for scene_part_path in scene_part_paths:
            object_name = os.path.splitext(os.path.basename(scene_part_path))[0].lower()
            if object_name.startswith("platform_"):
                continue

            if not os.path.exists(scene_part_path):
                warnings.append(f"Scene part not found: {scene_part_path}")
                continue

            bpy.ops.object.select_all(action='DESELECT')
            try:
                bpy.ops.wm.obj_import(
                    filepath=scene_part_path,
                    up_axis='Z',
                    forward_axis='Y',
                )
                helios_utils.import_helios_material_settings(
                    scene_part_path, context.selected_objects, mtl_cache, material_cache,
                )
                imported_count += len(context.selected_objects)
            except Exception as exc:
                warnings.append(f"Could not import {scene_part_path}: {exc}")

        return imported_count, warnings

    def set_animation_interpolation_linear(self, obj):
        try:
            action = getattr(getattr(obj, "animation_data", None), "action", None)
            for fcurve in helios_utils.iter_action_fcurves(action):
                for keyframe in fcurve.keyframe_points:
                    keyframe.interpolation = 'LINEAR'
        except Exception:
            pass

    def import_trajectory_animation(self, scene, platform_obj, trajectory_path):
        if not trajectory_path or not os.path.exists(trajectory_path):
            return 0

        scene.waypoints.clear()
        fps_base = scene.render.fps_base or 1.0
        fps = scene.render.fps / fps_base
        if fps <= 0:
            fps = 24.0

        current_frame = 1
        last_frame = current_frame
        imported_rows = 0
        with open(trajectory_path, "r", newline="") as trajectory_file:
            reader = csv.reader(trajectory_file)
            for row in reader:
                if not row or row[0].strip().startswith("#"):
                    continue
                try:
                    t = float(row[0])
                    roll, pitch, yaw = map(math.radians, map(float, row[1:4]))
                    x, y, z = map(float, row[4:7])
                except (TypeError, ValueError):
                    continue

                item = scene.waypoints.add()
                item.co = [x, y, z]

                target_frame = current_frame + (t * fps)
                platform_obj.location = (x, y, z)
                platform_obj.rotation_euler = (roll, pitch, yaw)
                platform_obj.keyframe_insert(data_path="location", frame=int(target_frame))
                platform_obj.keyframe_insert(data_path="rotation_euler", frame=int(target_frame))
                last_frame = max(last_frame, int(target_frame))
                imported_rows += 1

        self.set_animation_interpolation_linear(platform_obj)
        scene.frame_end = max(scene.frame_end, last_frame)
        return imported_rows

    def import_waypoint_animation(self, scene, platform_obj, waypoints, speed):
        if not waypoints:
            return 0

        scene.waypoints.clear()
        for waypoint in waypoints:
            item = scene.waypoints.add()
            item.co = waypoint

        fps_base = scene.render.fps_base or 1.0
        fps = scene.render.fps / fps_base
        if fps <= 0:
            fps = 24.0

        speed = speed or scene.platform_speed or 3.0
        if speed <= 0:
            speed = 3.0
        scene.platform_speed = speed

        platform_obj.location = waypoints[0]
        current_frame = 1.0

        if len(waypoints) == 1:
            platform_obj.rotation_euler = (0.0, 0.0, 0.0)
            platform_obj.keyframe_insert(data_path="location", frame=int(current_frame))
            platform_obj.keyframe_insert(data_path="rotation_euler", frame=int(current_frame))
            scene.frame_end = max(scene.frame_end, int(current_frame))
            return 1

        first_dx = waypoints[1][0] - waypoints[0][0]
        first_dy = waypoints[1][1] - waypoints[0][1]
        first_dz = waypoints[1][2] - waypoints[0][2]
        first_dist = math.sqrt(first_dx**2 + first_dy**2 + first_dz**2)
        if first_dist > 0:
            yaw = math.atan2(first_dy, first_dx) - math.pi / 2
            pitch = -math.asin(first_dz / first_dist)
            platform_obj.rotation_euler = (0.0, pitch, yaw)

        platform_obj.keyframe_insert(data_path="location", frame=int(current_frame))
        platform_obj.keyframe_insert(data_path="rotation_euler", frame=int(current_frame))
        last_frame = int(current_frame)

        for start, stop in zip(waypoints, waypoints[1:]):
            dx = stop[0] - start[0]
            dy = stop[1] - start[1]
            dz = stop[2] - start[2]
            dist = math.sqrt(dx**2 + dy**2 + dz**2)
            if dist == 0:
                continue

            segment_frames = max((dist / speed) * fps, 1.0)
            current_frame += segment_frames
            target_frame = int(round(current_frame))

            yaw = math.atan2(dy, dx) - math.pi / 2
            pitch = -math.asin(dz / dist)
            platform_obj.location = stop
            platform_obj.rotation_euler = (0.0, pitch, yaw)
            platform_obj.keyframe_insert(data_path="location", frame=target_frame)
            platform_obj.keyframe_insert(data_path="rotation_euler", frame=target_frame)
            last_frame = max(last_frame, target_frame)

        self.set_animation_interpolation_linear(platform_obj)
        scene.frame_end = max(scene.frame_end, last_frame)
        return len(waypoints)

    def import_output_config(self, scene, script_data):
        """Apply OutputFormat, LogVerbosity, and live mode from survey.run()."""
        if script_data.get("format"):
            safe_set_enum_property(scene, "format_dropdown", script_data["format"])
        if script_data.get("verbosity"):
            safe_set_enum_property(scene, "verbosity_dropdown", script_data["verbosity"])
        scene.helios_live_checkbox = bool(script_data.get("live", False))

    def import_fov_config(self, context, scene, script_data):
        """Apply saved FOV-preview visibility after the platform exists."""
        fov_preview_enabled = script_data.get("scanner_fov_preview_enabled")
        if fov_preview_enabled is None:
            return

        scene.scannerFov_preview_enabled = bool(fov_preview_enabled)
        if scene.scannerFov_preview_enabled:
            helios_utils.refresh_scanner_fov_previews(context)
        else:
            helios_utils.clear_scanner_fov_previews()

    def execute(self, context):
        scene = context.scene
        window = context.window

        try:
            if window is not None:
                window.cursor_modal_set('WAIT')

            script_data = parse_helios_script(self.filepath)
            metadata_root = script_data.get("helios_root")
            helios_root = metadata_root or infer_helios_root(
                self.filepath,
                script_data["scene_part_paths"],
            )
            if helios_root:
                scene.helios_root = helios_root
                helios_utils.set_persisted_helios_root(context, helios_root)

            scene.script_path = self.filepath
            platform_name = script_data.get("platform_name")
            platform_mode = script_data.get("platform_mode") or helios_utils.get_platform_scanner_mode(
                platform_name, script_data.get("scanner_name") or scene.scannerStgs_name,
            )
            platform_name = helios_utils.linearpath_platform_choice(platform_name, platform_mode)
            scene.platform_mode = platform_mode
            if platform_mode != "TLS" and script_data.get("platform_speed") is not None:
                scene.platform_speed = float(script_data["platform_speed"])
            safe_set_enum_property(scene, "helios_platform_type", platform_name)
            apply_script_scanner_settings_to_scene(scene, script_data)
            platform_mode = helios_utils.get_platform_scanner_mode(
                platform_name,
                scene.scannerStgs_name,
            )
            scene.platform_mode = platform_mode
            self.import_output_config(scene, script_data)

            imported_count, warnings = self.import_scene_part_objects(
                context,
                script_data["scene_part_paths"],
            )

            static_leg = script_data.get("static_leg", {})
            if platform_mode == "TLS":
                location = (
                    static_leg.get("x", 0.0),
                    static_leg.get("y", 0.0),
                    static_leg.get("z", 0.0),
                )
                scene.tripod_x, scene.tripod_y, scene.tripod_z = location
                platform_obj = self.import_tripod_platform(
                    context,
                    scene,
                    location,
                    warnings,
                )
                trajectory_rows = 0
            else:
                scene.waypoints.clear()
                platform_obj = self.create_platform_placeholder(
                    context,
                    "Platform_Object",
                    platform_mode,
                    (0.0, 0.0, 0.0),
                )
                trajectory_path = script_data.get("trajectory_path")
                if trajectory_path and os.path.exists(trajectory_path):
                    trajectory_rows = self.import_trajectory_animation(
                        scene,
                        platform_obj,
                        trajectory_path,
                    )
                    platform_obj["trj_file_file"] = trajectory_path
                else:
                    if trajectory_path:
                        warnings.append(f"Trajectory file not found: {trajectory_path}")
                    trajectory_rows = 0

                waypoint_count = 0
                if trajectory_rows == 0:
                    waypoint_count = self.import_waypoint_animation(
                        scene,
                        platform_obj,
                        script_data.get("waypoints", []),
                        script_data.get("platform_speed"),
                    )

            platform_obj["platform_mode"] = scene.platform_mode
            platform_obj["helios_platform_type"] = scene.helios_platform_type
            scanner_mount = helios_utils.ensure_scanner_mount(
                context,
                platform_obj,
                reset=True,
            )
            scanner_mount_data = script_data.get("scanner_mount") or {}
            if (
                scanner_mount_data.get("position") is not None
                and scanner_mount_data.get("rotation_degrees") is not None
            ):
                helios_utils.apply_scanner_mount_pose(
                    scanner_mount,
                    scanner_mount_data["position"],
                    scanner_mount_data["rotation_degrees"],
                )
            bpy.ops.object.select_all(action='DESELECT')
            platform_obj.select_set(True)
            context.view_layer.objects.active = platform_obj
            ScannerSettingsToPlatformOperator.execute(self, context)
            self.import_fov_config(context, scene, script_data)

            if warnings:
                print("\n".join(f"HELIOS script import warning: {warning}" for warning in warnings))

            message = (
                f"Imported {imported_count} scene object(s) and "
                f"{platform_mode} survey settings from {os.path.basename(self.filepath)}"
            )
            if trajectory_rows:
                message += f" ({trajectory_rows} trajectory rows)"
            elif platform_mode != "TLS" and waypoint_count:
                message += f" ({waypoint_count} waypoints)"
            if warnings:
                self.report({'WARNING'}, f"{message}. {len(warnings)} warning(s); see console.")
            else:
                self.report({'INFO'}, message)

            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        finally:
            if window is not None:
                window.cursor_modal_restore()
            
def viewport_region_at_click(area, event):
    """Find the clicked viewport region, preferring controls over the scene behind them."""
    region = None
    for candidate in area.regions:
        if not (candidate.x <= event.mouse_x < candidate.x + candidate.width
                and candidate.y <= event.mouse_y < candidate.y + candidate.height):
            continue
        if candidate.type in {'UI', 'TOOLS', 'HEADER', 'TOOL_HEADER'}:
            return candidate
        if candidate.type == 'WINDOW':
            region = candidate
    return region


def pick_scene_position(context, event):
    """Return a world-space hit in the current viewport region, excluding platform helpers."""
    region, view = context.region, context.region_data
    if view is None:
        return None
    coords = event.mouse_x - region.x, event.mouse_y - region.y
    origin = region_2d_to_origin_3d(region, view, coords)
    direction = region_2d_to_vector_3d(region, view, coords)
    hit, location, _, _, obj, _ = context.scene.ray_cast(
        context.evaluated_depsgraph_get(), origin, direction,
    )
    if (
        hit
        and obj.visible_get(view_layer=context.view_layer, viewport=context.space_data)
        and not helios_utils.platform_object_from_object(obj)
        and not helios_utils.is_scanner_mount_object(obj)
        and not helios_utils.is_scanner_fov_preview_object(obj)
    ):
        return location
    return None


def trajectory_curve_pick_count(context):
    picker = _trajectory_curve_picker
    if picker is not None and (context.window, context.scene) == picker._pick_context:
        return len(picker._picked_points)
    return None


class ImportPlatformOperator(PlatformImportHelpers, bpy.types.Operator, ImportHelper):
    """
    Specify waypoints to create a linear trajectory and animate a platform.

    This operator creates a simple linear trajectory, imports the
    corresponding platform model (car, quadcopter, or aircraft), and creates
    keyframed animation for its positions and orientations in Blender.
    """

    bl_idname = "import_anim.heliosplatform"
    bl_label = "Import platform"
    bl_options = {'REGISTER', 'UNDO'}

    filter_glob: StringProperty(default="*.txt;*.csv;*.trj", options={'HIDDEN'})
    source: StringProperty(options={'HIDDEN'})
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")

    def invoke(self, context, event):
        if self.source in {"STATIC", "CURVE", "FINISH_CURVE"}:
            return self.execute(context)
        elif self.source == "NEW_CURVE":
            return self.start_curve_pick(context)
        elif self.source == "WAYPOINTS_FILE":
            context.window_manager.fileselect_add(self)
            return {'RUNNING_MODAL'}
        
        return {'CANCELLED'}

    def start_curve_pick(self, context):
        global _trajectory_curve_picker
        from . import active_platform_object_for_ui_sync

        if (context.area is None or context.area.type != 'VIEW_3D'
                or context.mode != 'OBJECT' or context.scene.helios_platform_type == "tripod"):
            return {'CANCELLED'}
        if _trajectory_curve_picker is not None:
            self.report({'WARNING'}, "Finish or cancel the current trajectory first.")
            return {'CANCELLED'}

        platform = active_platform_object_for_ui_sync(context)
        self._platform_name = platform.name if platform is not None else ""
        self._pick_context = context.window, context.scene
        self._picked_points = []
        self._preview_curve = None
        self._last_pick_click = None
        _trajectory_curve_picker = self
        context.window.cursor_modal_set('CROSSHAIR')
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        global _trajectory_curve_picker
        if _trajectory_curve_picker is self:
            _trajectory_curve_picker = None
            if self._preview_curve is not None:
                try:
                    data = self._preview_curve.data
                    bpy.data.objects.remove(self._preview_curve, do_unlink=True)
                    bpy.data.curves.remove(data)
                except ReferenceError:
                    pass
                self._preview_curve = None
            if context.window is not None:
                context.window.cursor_modal_restore()
            if context.area is not None:
                context.area.tag_redraw()

    def add_curve_point(self, context, point):
        if self._preview_curve is None:
            data = bpy.data.curves.new("Trajectory", 'CURVE')
            data.dimensions = '3D'
            spline = data.splines.new('BEZIER')
            curve = bpy.data.objects.new("Trajectory", data)
            curve.show_in_front = True
            curve.hide_select = True
            context.collection.objects.link(curve)
            self._preview_curve = curve
        else:
            spline = self._preview_curve.data.splines[0]
            spline.bezier_points.add(1)

        control = spline.bezier_points[-1]
        control.co = point
        control.handle_left_type = 'AUTO'
        control.handle_right_type = 'AUTO'
        self._picked_points.append(point)

    def modal(self, context, event):
        if _trajectory_curve_picker is not self:
            return {'CANCELLED', 'PASS_THROUGH'}
        if (event.type == 'ESC' or context.area is None or context.area.type != 'VIEW_3D'
                or (context.window, context.scene) != self._pick_context):
            self.cancel(context)
            return {'CANCELLED'}
        if event.type != 'LEFTMOUSE' or event.value != 'PRESS':
            return {'PASS_THROUGH'}

        region = viewport_region_at_click(context.area, event)
        previous_click = self._last_pick_click
        self._last_pick_click = None
        if region is None or region.type != 'WINDOW':
            return {'PASS_THROUGH'}

        now = time.monotonic()
        if previous_click is not None:
            previous_time, x, y = previous_click
            inputs = context.preferences.inputs
            # Blender sends both clicks as presses to modal operators.
            if (
                now - previous_time < inputs.mouse_double_click_time / 1000
                and max(abs(event.mouse_x - x), abs(event.mouse_y - y)) <= inputs.drag_threshold_mouse
            ):
                if len(self._picked_points) >= 2:
                    with context.temp_override(region=region):
                        if 'FINISHED' in self.finish_curve_pick(context):
                            return {'FINISHED'}
                return {'RUNNING_MODAL'}

        with context.temp_override(region=region):
            point = pick_scene_position(context, event)
        if point is not None:
            self._last_pick_click = now, event.mouse_x, event.mouse_y
            if not self._picked_points or (point - self._picked_points[-1]).length > 1e-8:
                self.add_curve_point(context, point)
                context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def finish_curve_pick(self, context):
        picker = _trajectory_curve_picker
        if (trajectory_curve_pick_count(context) or 0) < 2:
            self.report({'WARNING'}, "Pick at least two distinct points first.")
            return {'CANCELLED'}
        scene = context.scene
        if scene.platform_speed <= 0.0:
            self.report({'ERROR'}, "Platform speed must be greater than zero.")
            return {'CANCELLED'}

        curve = picker._preview_curve
        platform = scene.objects.get(picker._platform_name)
        if platform is not None:
            try:
                points = self.curve_trajectory_waypoints(context, curve)
            except ValueError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}

        previous_curve = scene.trajectory_curve
        scene.trajectory_curve = curve

        if platform is not None:
            self.animate_platform_waypoints(scene, platform, points, scene.platform_speed)
            platform["trajectory_curve"] = curve
            platform["trj_file_file"] = ""
            platform["waypoints"] = [list(point) for point in points]
            scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
        elif 'FINISHED' not in bpy.ops.import_anim.heliosplatform('EXEC_DEFAULT', source="CURVE"):
            scene.trajectory_curve = previous_curve
            return {'CANCELLED'}

        curve.hide_select = False
        curve.show_in_front = False
        picker._preview_curve = None
        picker.cancel(context)
        return {'FINISHED'}

    def execute(self, context):
        if self.source == "FINISH_CURVE":
            return self.finish_curve_pick(context)

        scene = context.scene
        platform_type = scene.helios_platform_type
        curve_obj = None
        curve_waypoints = None

        scene.platform_mode = helios_utils.get_platform_scanner_mode(
            platform_type,
            scene.scannerStgs_name,
        )

        if self.source == "CURVE":
            curve_obj = scene.trajectory_curve
            try:
                curve_waypoints = self.curve_trajectory_waypoints(context, curve_obj)
                if scene.platform_speed <= 0.0:
                    raise ValueError("Platform speed must be greater than zero.")
            except Exception as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
        
        up_axis = 'Z'
        forward_axis = 'Y'
        platform_obj = None

        # Deselect all objects before import
        bpy.ops.object.select_all(action='DESELECT')

        # Get the file path of the choosen platform
        match platform_type:
            case 'tripod':
                warnings = []
                platform_obj = self.import_tripod_platform(
                    context,
                    scene,
                    (scene.tripod_x, scene.tripod_y, scene.tripod_z),
                    warnings,
                )
                if warnings:
                    self.report({'WARNING'}, "; ".join(warnings))
            case _ if any(x in platform_type for x in ['car', 'vehicle', 'tractor', 'simple']):
                platform_obj = self.create_platform_placeholder(
                    context,
                    "Platform_Object",
                    scene.platform_mode,
                    (0.0, 0.0, 0.0),
                )
                # depth = 1.5
                # bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=2.4, depth=depth, location=(0, 0, 0))
                # bpy.context.active_object.name = "Platform_Object"
                # platform_path = None
                # platform_path = os.path.join(platforms_folder, "platform_car.obj")
                # scene.platform_mode = "MLS"
            case _ if 'copter' in platform_type:
                platform_obj = self.create_platform_placeholder(
                    context,
                    "Platform_Object",
                    "ULS",
                    (0.0, 0.0, 0.0),
                    height=0.5,
                    radius=0.25,
                )
                # depth = 1.5
                # bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=2.4, depth=depth, location=(0, 0, 0))
                # bpy.context.active_object.name = "Platform_Object"
                # platform_path = None
                # platform_path = os.path.join(platforms_folder, "platform_quadcopter.obj")
                # scene.platform_mode = "ULS"
            case 'sr22':
                platform_obj = self.create_platform_placeholder(
                    context,
                    "Platform_Object",
                    "ALS",
                    (0.0, 0.0, 0.0),
                )
                # depth = 1.5
                # bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=2.4, depth=depth, location=(0, 0, 0))
                # bpy.context.active_object.name = "Platform_Object"
                # platform_path = None
                # platform_path = os.path.join(platforms_folder, "platform_aircraft.obj")
                # scene.platform_mode = "ALS"
        
        # Blender 5 ships the modern OBJ importer.
        # bpy.ops.wm.obj_import(filepath=platform_path, up_axis=up_axis, forward_axis=forward_axis)
        
        imported_objs = [platform_obj] if platform_obj is not None else [obj for obj in context.selected_objects]
        if not imported_objs:
            self.report({'ERROR'}, "No object imported.")
            return {'CANCELLED'}
        obj = imported_objs[0]
        obj["platform_mode"] = scene.platform_mode
        obj["helios_platform_type"] = scene.helios_platform_type
        helios_utils.ensure_scanner_mount(context, obj, reset=True)

        if scene.platform_mode == 'TLS':
            # For tripod, set position directly from user input
            obj.location.x = scene.tripod_x
            obj.location.y = scene.tripod_y
            obj.location.z = scene.tripod_z
            self.report({'INFO'}, f"Tripod positioned at ({obj.location.x:.2f}, {obj.location.y:.2f}, {obj.location.z:.2f}).")
            ScannerSettingsToPlatformOperator.execute(self, context)
            return {'FINISHED'}

        elif scene.platform_mode in ['MLS', 'ULS', 'ALS']:
            if curve_waypoints is not None:
                obj["trj_file_file"] = ""
                obj["trajectory_curve"] = curve_obj
                waypoint_count = self.animate_platform_waypoints(
                    scene,
                    obj,
                    curve_waypoints,
                    scene.platform_speed,
                )
                ScannerSettingsToPlatformOperator.execute(self, context)
                self.report(
                    {'INFO'},
                    f"Trajectory created from curve with {waypoint_count} points.",
                )
                return {'FINISHED'}

            scene.waypoints.clear()         # Clear existing waypoints
            obj.rotation_mode = 'XYZ'
            current_frame = 1               # Start at frame 1
            speed = scene.platform_speed    # m/s
            fps = scene.render.fps          # Frames per second
            last_frame = 1
            obj["trj_file_file"] = self.filepath
            with open(self.filepath, 'r') as file:
                reader = csv.reader(file)
                if self.filepath.lower().endswith('.trj'):
                    # example of .trj file format (time in seconds, position in meters, angles in degrees):
                    # #TIME_COLUMN: 0
                    # #HEADER: "t", "roll", "pitch", "yaw", "x", "y", "z"
                    # 0.000000,0.000000,0.000000,0.000000,0.000000,0.000000,0.000000
                    # 0.041667,0.000000,0.000000,0.000000,0.000000,0.000000,0.000000
                    # 0.083333,0.000000,0.000000,0.000000,0.099010,0.000000,-0.008662
                    # 0.125000,0.000000,0.000000,0.000000,0.198020,0.000000,-0.017324
                    # 0.166667,0.000000,0.000000,0.000000,0.297030,0.000000,-0.025987
                    # 0.208333,0.000000,0.000000,0.000000,0.396040,0.000000,-0.034649
                    # ...
                    
                    for enum, row in enumerate(reader):
                        if row[0].startswith("#"):
                            continue
                        t = float(row[0])
                        x, y, z = map(float, row[4:7])
                        
                        item = scene.waypoints.add()
                        item.co = [x, y, z]

                        roll, pitch, yaw = map(math.radians, map(float, row[1:4]))
                        target_frame = current_frame + (t * fps)
                        obj.location = (x, y, z)
                        obj.rotation_euler = (roll, pitch, yaw)
                        obj.keyframe_insert(data_path="location", frame=int(target_frame))
                        obj.keyframe_insert(data_path="rotation_euler", frame=int(target_frame))
                        last_frame = int(target_frame)
                else:   # .txt or .csv file

                    for enum, row in enumerate(reader):
                        item = scene.waypoints.add()
                        item.co = [float(row[0]), float(row[1]), float(row[2])]

                        if enum == 0:
                            # Initialize starting point
                            x0, y0, z0 = map(float, row[:3])
                        x1, y1, z1 = map(float, row[:3])

                        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
                        dist = math.sqrt(dx**2 + dy**2 + dz**2)

                        if dist > 0:
                            # Total frames for this specific segment
                            segment_frames = (dist / speed) * fps
                            
                            # Orientation (calculated once per segment to look forward)
                            yaw = math.atan2(dy, dx)# - math.pi / 2
                            pitch = -math.asin(dz / dist)
                            
                            # Loop to create intermediate keyframes
                            sub_steps = max(int(segment_frames), 1)  # Ensure at least one step
                            for i in range(1, sub_steps + 1):
                                # t is a value from 0.0 to 1.0 (the "percentage" of the path)
                                t = i / sub_steps
                                
                                # Interpolated position: Start + (Total_Difference * percentage)
                                interp_x = x0 + (dx * t)
                                interp_y = y0 + (dy * t)
                                interp_z = z0 + (dz * t)
                                
                                # Calculate the specific frame for this sub-step
                                target_frame = current_frame + (segment_frames * t)
                                
                                obj.location = (interp_x, interp_y, interp_z)
                                obj.rotation_euler = (0.0, pitch, yaw)

                                obj.keyframe_insert(data_path="location", frame=int(target_frame))
                                obj.keyframe_insert(data_path="rotation_euler", frame=int(target_frame))

                            # Advance the master frame counter
                            current_frame += segment_frames

                        # Update starting point for next segment
                        x0, y0, z0 = x1, y1, z1
                        last_frame = int(current_frame)
            
            # Set all keyframe interpolations to linear
            try:
                if obj.animation_data and obj.animation_data.action:
                    for fcurve in helios_utils.iter_action_fcurves(
                        obj.animation_data.action
                    ):
                        for kf in fcurve.keyframe_points:
                            kf.interpolation = 'LINEAR'
            except Exception as e:
                print("Could not set interpolation to linear")
                print("Continuing, but animation might not be perfectly smooth between waypoints.")

            # Set final Blender playback frame to the last animation frame
            scene.frame_end = last_frame

            ScannerSettingsToPlatformOperator.execute(self, context)
            self.report({'INFO'}, "Trajectory imported and animation created.")
            return {'FINISHED'}

class SetRotationAnglesFromSelectionOperator(bpy.types.Operator):
    """
    Set scanner rotation start and stop angles based on selected objects.
    Correctly handles objects crossing the 0-degree angle.
    """

    bl_idname = "wm.set_rotation_angles_from_selection"
    bl_label = "Set Rotation Angles from Selection"
    resolution: bpy.props.FloatProperty(default=0.05)

    def execute(self, context):
        scene = context.scene
        
        # 1. Validation
        platform_obj = helios_utils.platform_object_from_object(
            getattr(context.view_layer.objects, "active", None)
        )
        if platform_obj is None:
            for selected_obj in context.selected_objects:
                platform_obj = helios_utils.platform_object_from_object(selected_obj)
                if platform_obj is not None:
                    break
        if platform_obj is None:
            self.report({'ERROR'}, "Select a platform object.")
            return {'CANCELLED'}

        origin, scanner_orientation, _beam_origin = (
            helios_utils.get_platform_scanner_preview_transform(
                platform_obj,
                scene,
                platform_obj.get("scannerStgs_name", scene.scannerStgs_name),
            )
        )
        targets = [
            obj for obj in context.selected_objects
            if obj != platform_obj
            and obj.type == 'MESH'
            and not helios_utils.is_scanner_fov_preview_object(obj)
        ]
        
        if not targets:
            self.report({'ERROR'}, "No target objects selected.")
            return {'CANCELLED'}

        all_coords = []
        all_edge_midpoints = []
        fixed_cone_half_angle = helios_utils.get_fixed_cone_half_angle(scene)

        # 2. Extract all world-space vertices and edge midpoints.
        for obj in targets:
            mesh = obj.data
            # Get local coordinates
            verts = np.zeros(len(mesh.vertices) * 3, dtype=np.float32)
            mesh.vertices.foreach_get('co', verts)
            verts = verts.reshape((-1, 3))
            
            # Convert to world space
            matrix = np.array(obj.matrix_world)
            # Add w-component for matrix math: 4D homogeneous coordinates (x, y, z, w)
            homog_verts = np.c_[verts, np.ones(verts.shape[0])]
            world_verts = homog_verts @ matrix.T
            world_coords = world_verts[:, :3]
            all_coords.append(world_coords)

            # A sparse wall may have its most extreme vertical angle halfway
            # along its top or bottom edge rather than at a corner vertex.
            if fixed_cone_half_angle is None and len(mesh.edges) > 0:
                edge_vertices = np.empty(len(mesh.edges) * 2, dtype=np.int32)
                mesh.edges.foreach_get('vertices', edge_vertices)
                edge_vertices = edge_vertices.reshape((-1, 2))
                all_edge_midpoints.append(
                    (world_coords[edge_vertices[:, 0]] + world_coords[edge_vertices[:, 1]])
                    * 0.5
                )

        # Flatten into one large (N, 3) array
        coords = np.vstack(all_coords)
        edge_midpoints = (
            np.vstack(all_edge_midpoints)
            if all_edge_midpoints
            else np.empty((0, 3), dtype=coords.dtype)
        )

        # 3. Translate w.r.t. platform origin
        coords -= origin
        edge_midpoints -= origin

        if fixed_cone_half_angle is not None:
            target_center = (np.min(coords, axis=0) + np.max(coords, axis=0)) / 2.0
            try:
                helios_utils.aim_scanner_mount(context, platform_obj, target_center)
            except ValueError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}

            scene.scannerStgs_rotation_start_angle = 0.0
            scene.scannerStgs_rotation_stop_angle = 0.0
            scene.scannerStgs_min_vertical_angle = 0.0
            scene.scannerStgs_max_vertical_angle = 0.0
            ScannerSettingsToPlatformOperator.execute(self, context)
            if scene.scannerFov_preview_enabled:
                helios_utils.refresh_scanner_fov_previews(context)
            self.report({'INFO'}, "Scanner mount aimed at selection.")
            return {'FINISHED'}

        world_to_scanner = scanner_orientation.inverted_safe()
        coords = coords @ np.asarray(world_to_scanner).T
        edge_midpoints = edge_midpoints @ np.asarray(world_to_scanner).T

        # 4. Convert mount-relative vectors to HELIOS scanner angles.
        # Horizontal angles are counter-clockwise with 0 at +Y.
        h_angles = np.degrees(np.arctan2(-coords[:, 0], coords[:, 1])) % 360
        dist_2d = np.linalg.norm(coords[:, :2], axis=1)
        v_angles = np.degrees(np.arctan2(coords[:, 2], dist_2d))
        final_v_min = np.min(v_angles)
        final_v_max = np.max(v_angles)
        if len(edge_midpoints) > 0:
            midpoint_dist_2d = np.linalg.norm(edge_midpoints[:, :2], axis=1)
            midpoint_v_angles = np.degrees(
                np.arctan2(edge_midpoints[:, 2], midpoint_dist_2d)
            )
            final_v_min = min(final_v_min, np.min(midpoint_v_angles))
            final_v_max = max(final_v_max, np.max(midpoint_v_angles))

        # 5. calculate horizontal range
        h_angles.sort()
        gaps = np.diff(h_angles)
        wrap_gap = (360 - h_angles[-1]) + h_angles[0]
        
        # Find widest empty space
        max_gap_idx = np.argmax(gaps)
        max_gap = gaps[max_gap_idx]
        if max(max_gap, wrap_gap) < 20: # Threshold for 360 scan
            final_h_start, final_h_stop = 0.0, 360.0
        elif wrap_gap > max_gap:
            final_h_start = h_angles[0]-5                            # Add small buffer of 5 deg
            final_h_stop = h_angles[-1]+5                            # Add small buffer of 5 deg
        else:
            final_h_start = h_angles[max_gap_idx + 1] - 360 -5       # Add small buffer of 5 deg
            final_h_stop = h_angles[max_gap_idx]+5                   # Add small buffer of 5 deg
        final_v_min -= 5                                             # Add small buffer of 5 deg
        final_v_max += 5                                             # Add small buffer of 5 deg

        scanner_key = platform_obj.get(
            "scannerStgs_name",
            scene.scannerStgs_name,
        )
        final_v_min, final_v_max, vertical_limited = (
            helios_utils.limit_scanner_vertical_angles(
                scene.helios_root,
                scanner_key,
                final_v_min,
                final_v_max,
            )
        )

        # Apply
        scene.scannerStgs_rotation_start_angle = final_h_start
        scene.scannerStgs_rotation_stop_angle = final_h_stop
        helios_utils.set_scene_scanner_vertical_angles(
            scene,
            final_v_min,
            final_v_max,
        )
        ScannerSettingsToPlatformOperator.execute(self, context)

        level = {"WARNING"} if vertical_limited else {"INFO"}
        message = f"Rotation angles set: Start={final_h_start:.2f}°, Stop={final_h_stop:.2f}°"
        if vertical_limited:
            message += (
                f"; vertical range limited to "
                f"{final_v_min:.2f}°-{final_v_max:.2f}°"
            )
        self.report(level, message)
        return {'FINISHED'}

class ScannerSettingsToPlatformOperator(bpy.types.Operator):
    """
    Transfer scanner settings to the selected platform object.

    This operator updates the platform object's custom properties
    based on the current scanner settings in the Blender scene.
    """

    bl_idname = "wm.scanner_settings_to_platform"
    bl_label = "Transfer Scanner Settings to Platform"

    def execute(self, context):
        scene = context.scene
        # Get all the selected platforms object
        selected_platform_objs = [
            obj for obj in context.selected_objects
            if obj.name.lower().startswith("platform_")
            and not helios_utils.is_scanner_fov_preview_object(obj)
        ]
        active_obj = getattr(context.view_layer.objects, "active", None)
        active_platform = helios_utils.platform_object_from_object(active_obj)
        if active_platform is not None:
            target_platform_objs = [active_platform]
        else:
            target_platform_objs = selected_platform_objs

        if not target_platform_objs:
            if getattr(scene, "scannerFov_preview_enabled", False):
                helios_utils.refresh_scanner_fov_previews(context)
            return {'FINISHED'}
        
        for obj in target_platform_objs:
            previous_scanner = obj.get("scannerStgs_name")
            # Update custom properties
            try:
                obj["waypoints"] = [list([item.co[0], item.co[1], item.co[2]]) for item in scene.waypoints]
            except Exception as e:
                pass
            obj["scannerStgs_advanced_enabled"] = scene.scannerStgs_advanced_enabled
            obj["scannerStgs_spacing_mode"] = scene.scannerStgs_spacing_mode
            obj["scannerStgs_head_rotation"] = scene.scannerStgs_head_rotation
            obj["scannerStgs_rotation_start_angle"] = scene.scannerStgs_rotation_start_angle
            obj["scannerStgs_rotation_stop_angle"] = scene.scannerStgs_rotation_stop_angle
            obj["scannerStgs_max_duration"] = scene.scannerStgs_max_duration
            obj["scannerStgs_pulse_freq"] = scene.scannerStgs_pulse_freq
            obj["scannerStgs_scan_angle"] = scene.scannerStgs_scan_angle
            obj["scannerStgs_min_vertical_angle"] = scene.scannerStgs_min_vertical_angle
            obj["scannerStgs_max_vertical_angle"] = scene.scannerStgs_max_vertical_angle
            obj["scannerStgs_scan_freq"] = scene.scannerStgs_scan_freq
            obj["scannerStgs_vertical_res"] = scene.scannerStgs_vertical_res
            obj["scannerStgs_horizontal_res"] = scene.scannerStgs_horizontal_res

            #obj["scannerStgs_name"] = dict_scanners[scene.scannerStgs_name.lower()]
            obj["scannerStgs_name"] = scene.scannerStgs_name
            obj["scanner_info_type"] = scene.scanner_info_type
            obj["scanner_info_family"] = scene.scanner_info_family
            obj["scanner_info_optics_type"] = scene.scanner_info_optics_type
            platform_type = obj.get("helios_platform_type")
            if not platform_type and obj.name.lower().startswith("platform_tripod"):
                platform_type = "tripod"
            if not platform_type:
                platform_type = scene.helios_platform_type
            platform_type = helios_utils.linearpath_platform_choice(platform_type, obj.get("platform_mode"))
            platform_mode = helios_utils.get_platform_scanner_mode(
                platform_type,
                scene.scannerStgs_name,
            )
            obj["helios_platform_type"] = platform_type
            obj["platform_mode"] = platform_mode
            if platform_mode != "TLS":
                obj["platform_speed"] = scene.platform_speed
            if previous_scanner != scene.scannerStgs_name:
                helios_utils.ensure_scanner_mount(context, obj, reset=True)

        if getattr(scene, "scannerFov_preview_enabled", False):
            helios_utils.refresh_scanner_fov_previews(context)

        return {'FINISHED'}


class ResetScannerMountOperator(bpy.types.Operator):
    """Reset the scanner mount to the selected scan-type preset."""

    bl_idname = "wm.reset_scanner_mount"
    bl_label = "Reset Mount Orientation"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        platform_obj = helios_utils.platform_object_from_object(
            getattr(context.view_layer.objects, "active", None)
        )
        if platform_obj is None:
            self.report({'ERROR'}, "Select a platform first.")
            return {'CANCELLED'}

        helios_utils.ensure_scanner_mount(context, platform_obj, reset=True)
        if context.scene.scannerFov_preview_enabled:
            helios_utils.refresh_scanner_fov_previews(context)
        return {'FINISHED'}


class UpdateScannerFOVPreviewOperator(bpy.types.Operator):
    """Create or refresh the scanner field-of-view preview."""

    bl_idname = "wm.update_scanner_fov_preview"
    bl_label = "Update Scanner FOV Preview"

    def execute(self, context):
        scene = context.scene
        if scene.scannerFov_preview_enabled:
            preview_count = helios_utils.refresh_scanner_fov_previews(context)
        else:
            scene.scannerFov_preview_enabled = True
            preview_count = len([
                obj for obj in scene.objects
                if helios_utils.is_scanner_fov_preview_object(obj)
            ])

        if preview_count == 0:
            self.report({'WARNING'}, "No visible platform found for the scanner FOV preview.")
        else:
            self.report({'INFO'}, f"Scanner FOV preview updated for {preview_count} platform(s).")
        return {'FINISHED'}


class SetTripodPositionByClickOperator(bpy.types.Operator):
    bl_idname = "wm.set_tripod_position_by_click"
    bl_label = "Set position by clicking"
    bl_description = "Click in the scene to move the selected tripod or add a new one"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return (
            context.area is not None
            and context.area.type == 'VIEW_3D'
            and context.mode == 'OBJECT'
            and getattr(context.scene, "helios_platform_type", None) == "tripod"
        )

    def invoke(self, context, _event):
        context.window.cursor_modal_set('CROSSHAIR')
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        if context.window is not None:
            context.window.cursor_modal_restore()

    def modal(self, context, event):
        area = context.area
        if event.type == 'ESC' or area is None or area.type != 'VIEW_3D':
            self.cancel(context)
            return {'CANCELLED'}
        if event.type != 'LEFTMOUSE' or event.value != 'PRESS':
            return {'PASS_THROUGH'}

        region = viewport_region_at_click(area, event)
        if region is None:
            return {'PASS_THROUGH'}
        if region.type != 'WINDOW':
            self.cancel(context)
            return {'CANCELLED'}

        with context.temp_override(region=region):
            location = pick_scene_position(context, event)
            if location is None:
                context.window_manager.popup_menu(
                    lambda menu, _: menu.layout.label(
                        text="Click an object from the scene to place the tripod. ESC to cancel.", icon='INFO',
                    ),
                )
                return {'RUNNING_MODAL'}

            from . import active_platform_object_for_ui_sync, platform_type_from_platform_object

            platform = active_platform_object_for_ui_sync(context)
            scene = context.scene
            scene.tripod_x, scene.tripod_y, scene.tripod_z = location
            self.cancel(context)
            if platform_type_from_platform_object(platform) == "tripod":
                return {'FINISHED'}
            return bpy.ops.import_anim.heliosplatform('EXEC_DEFAULT', source="STATIC")


class ClearScannerFOVPreviewOperator(bpy.types.Operator):
    """Remove generated scanner field-of-view previews."""

    bl_idname = "wm.clear_scanner_fov_preview"
    bl_label = "Clear Scanner FOV Preview"

    def execute(self, context):
        scene = context.scene
        removed = len([
            obj for obj in scene.objects
            if helios_utils.is_scanner_fov_preview_object(obj)
        ])
        if scene.scannerFov_preview_enabled:
            scene.scannerFov_preview_enabled = False
        else:
            removed = helios_utils.clear_scanner_fov_previews()

        self.report({'INFO'}, f"Removed {removed} scanner FOV preview object(s).")
        return {'FINISHED'}


def survey_scene_meshes(context):
    """Use selected scene meshes, or all visible ones if none are selected."""
    def is_scene_mesh(obj):
        return (
            obj.type == 'MESH'
            and "platform_" not in obj.name.lower()
            and not obj.get("helios_placeholder")
            and not helios_utils.is_scanner_mount_object(obj)
            and not helios_utils.is_scanner_fov_preview_object(obj)
        )

    selected = [obj for obj in context.selected_objects if is_scene_mesh(obj)]
    return selected or [
        obj for obj in context.view_layer.objects
        if is_scene_mesh(obj) and obj.visible_get()
    ]


def sample_scene_motions(context, objects):
    """Sample rigid world-space motion over the scene's Start/End frames."""
    scene = context.scene
    original_frame, original_subframe = scene.frame_current, scene.frame_subframe
    objects = tuple(objects)
    previous = []
    initial_geometry = {}
    motions = {obj.name: [] for obj in objects}
    moving = set()
    try:
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            depsgraph = context.evaluated_depsgraph_get()
            current = []
            for obj in objects:
                evaluated = obj.evaluated_get(depsgraph)
                matrix = evaluated.matrix_world.copy()
                current.append((matrix, *matrix.decompose()))

            matrices = np.asarray([sample[0] for sample in current])
            scales = np.asarray([sample[3] for sample in current])
            if previous:
                same_scale = np.isclose(scales, old_scales, rtol=0, atol=1e-6).all(axis=1)
                same_elements = np.isclose(old_matrices, matrices, rtol=0, atol=1e-8)
                same_linear = same_elements[:, :3, :3].all(axis=(1, 2))
                same_transform = same_elements.all(axis=(1, 2))
                deltas, expected = [], []
                # Keep mathutils' quaternion and matrix arithmetic for the rigid motion.
                for (_, _, rotation, _), (old_matrix, _, old_rotation, _) in zip(current, previous):
                    delta = rotation @ old_rotation.inverted()
                    if delta.w < 0:
                        delta.negate()
                    deltas.append(delta)
                    expected.append(delta.to_matrix() @ old_matrix.to_3x3())
                rigid = np.isclose(np.asarray(expected), matrices[:, :3, :3], rtol=0, atol=1e-6).all(axis=(1, 2))

            for index, (obj, (matrix, location, _, _)) in enumerate(zip(objects, current)):
                check_geometry = not previous or obj.modifiers or obj.data.shape_keys
                if check_geometry:
                    mesh = snapshot_blender_mesh(obj, depsgraph)
                    # Remove the object transform to detect changing geometry.
                    inverse = np.asarray(matrix.inverted_safe())
                    vertices = mesh.vertices @ inverse[:3, :3].T + inverse[:3, 3]
                if not previous:
                    initial_geometry[obj.name] = (vertices, mesh.triangles)
                else:
                    base_vertices, base_triangles = initial_geometry[obj.name]
                    if (
                        not same_scale[index]
                        or (check_geometry and (
                            vertices.shape != base_vertices.shape
                            or not np.array_equal(mesh.triangles, base_triangles)
                            or not np.allclose(vertices, base_vertices, rtol=0, atol=1e-6)
                        ))
                    ):
                        raise ValueError(f"{obj.name}: animated scale or mesh deformation is not supported.")
                    delta = deltas[index]
                    axis = Vector((delta.x, delta.y, delta.z))
                    angle = 2.0 * math.atan2(axis.length, delta.w)
                    axis = axis.normalized() if axis.length > 1e-12 else Vector((0, 0, 1))
                    if same_linear[index]:
                        angle = 0.0
                    old_location = previous[index][1]
                    translation = location - old_location
                    if not rigid[index]:
                        raise ValueError(f"{obj.name}: changing shear is not supported.")
                    if not same_transform[index]:
                        moving.add(obj.name)
                    motions[obj.name].append((tuple(axis), math.degrees(angle), tuple(old_location), tuple(translation)))
            previous, old_matrices, old_scales = current, matrices, scales
    finally:
        scene.frame_set(original_frame, subframe=original_subframe)
    return {name: motions[name] for name in moving}


def export_scene_objects(context, objects, directory, motions=None):
    """Export initial geometry and, when animated, its HELIOS motion XML."""
    scene = context.scene
    original_frame, original_subframe = scene.frame_current, scene.frame_subframe
    selected = list(context.selected_objects)
    active = context.view_layer.objects.active
    root = ET.Element("document")
    fps = scene.render.fps / (scene.render.fps_base or 1.0)
    xml_scene = ET.SubElement(root, "scene", id="helios_builder_scene", dynTimeStep=str(1.0 / fps))
    try:
        if motions:
            scene.frame_set(scene.frame_start)
        for index, obj in enumerate(objects):
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj
            path = os.path.join(directory, f"{bpy.path.clean_name(obj.name)}.obj")
            temporary_material = helios_utils.ensure_export_material_for_helios_object_settings(obj)
            try:
                bpy.ops.wm.obj_export(
                    filepath=path, export_selected_objects=True, apply_modifiers=True,
                    export_materials=True, export_triangulated_mesh=True,
                    up_axis='Z', forward_axis='Y',
                )
                helios_utils.patch_obj_materials_with_helios_settings(path, obj)
            finally:
                helios_utils.restore_temporary_export_material(obj, temporary_material)
            part = ET.SubElement(xml_scene, "part", id=str(index + 1))
            loader = ET.SubElement(part, "filter", type="objloader")
            ET.SubElement(loader, "param", type="string", key="filepath", value=path)
            sequence_steps = (motions or {}).get(obj.name, [])
            if sequence_steps:
                # HELIOS applies its first update at t=0: retain the initial pose.
                sequence_steps = [((0, 0, 1), 0.0, (0, 0, 0), (0, 0, 0))] + sequence_steps
            for step, (axis, angle, center, translation) in enumerate(sequence_steps):
                motion_id = f"object_{index}_frame_{step}"
                attributes = {"id": motion_id, "loop": "1"}
                if step + 1 < len(sequence_steps):
                    attributes["next"] = f"object_{index}_frame_{step + 1}"
                sequence = ET.SubElement(part, "dmotion", attributes)
                vector_text = lambda values: ";".join(
                    format(Decimal(f"{value:.12g}"), "f") for value in values
                )
                if abs(angle) > 1e-8:
                    ET.SubElement(sequence, "motion", type="rotation", axis=vector_text(axis),
                                  angle=f"{angle:.12g}", center=vector_text(center), autoCRS="1")
                ET.SubElement(sequence, "motion", type="translation", vec=vector_text(translation))
        if motions:
            path = os.path.join(directory, "scene.xml")
            tree = ET.ElementTree(root)
            ET.indent(tree, space="    ")
            tree.write(path, encoding="utf-8", xml_declaration=True)
            return path
    finally:
        scene.frame_set(original_frame, subframe=original_subframe)
        bpy.ops.object.select_all(action='DESELECT')
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = active


def configure_dynamic_leg(leg, scene):
    """Give scene and platform motion the same simulation duration."""
    fps = scene.render.fps / (scene.render.fps_base or 1.0)
    duration = (scene.frame_end - scene.frame_start) / fps
    if duration <= 0:
        raise ValueError("Dynamic surveys require End frame greater than Start frame.")
    leg.max_duration = duration
    if (
        leg.platform_mode == "TLS"
        and leg.optics_type != "risley"
        and leg.horizontal_resolution == 0.0
    ):
        leg.head_rotation = (leg.rotation_stop_angle - leg.rotation_start_angle) / duration


class CreateHeliosScriptOperator(bpy.types.Operator):
    """
    Create a HELIOS++ Python script based on current settings.

    First select all the objects needed in the scene. They will be 
    automatically exported as a single OBJ file and linked to your
    survey file. This operator generates a HELIOS++ survey using
    the settings specified in the Blender UI. The script is saved
    to the selected output directory.
    """

    bl_idname = "wm.create_helios_script"
    bl_label = "Create HELIOS++ script"

    @classmethod
    def poll(cls, context):
        if get_direct_run_state()["running"]:
            cls.poll_message_set("A HELIOS++ simulation is already running")
            return False
        return True

    def execute(self, context):
        scene = context.scene
        helios_root = absolute_blender_path(context.scene.helios_root, "//output")

        if helios_utils.HELIOS_IMPORT_ERROR:
            self.report(
                {'ERROR'},
                f"HELIOS runtime unavailable: {helios_utils.HELIOS_IMPORT_ERROR}",
            )
            return {'CANCELLED'}

        selected_objs = survey_scene_meshes(context)
        if not selected_objs:
            self.report(
                {'ERROR'},
                "No visible scene meshes found.",
            )
            return {'CANCELLED'}
        
        # Check if there is a platform in the scene
        platform_objects = [
            obj for obj in context.view_layer.objects
            if "platform_" in obj.name.lower()
            and obj.visible_get()
            and not helios_utils.is_scanner_fov_preview_object(obj)
        ]
        if not platform_objects:
            self.report({'ERROR'}, "No visible platform found in the scene.")
            return {'CANCELLED'}

        # Change scanner and platform names to their respective module format
        try:
            motions = sample_scene_motions(context, selected_objs)
            if motions and len(platform_objects) != 1:
                raise ValueError("Dynamic surveys currently require one visible platform.")
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}

        scanners_to_import = []
        platforms_to_import = []

        # Check wether if all platforms have the same scanner settings
        different_scannerStgs = False
        for platform_object in platform_objects:
            scanners_to_import.append(platform_object["scannerStgs_name"])
            platforms_to_import.append(platform_object["helios_platform_type"])

            if not scanner_settings_match(platform_objects[0], platform_object):
                different_scannerStgs = True
                self.report({'INFO'}, "Not all platforms have the same scanner settings. The script will use individual settings per platform.")
        
        # Get unique scanner and platform to import
        types_of_platforms_to_import = list(set(platforms_to_import))
        types_of_scanners_to_import = list(set(scanners_to_import))
        if len(types_of_platforms_to_import) != 1:
            self.report({'ERROR'}, "ABORT: Multiple different platform types not supported. Toggle visibility of platforms until only one type is visible.")
            return {'CANCELLED'}
        if len(types_of_scanners_to_import) != 1:
            self.report({'ERROR'}, "ABORT: Multiple different scanner types not supported.")
            return {'CANCELLED'}

        try:
            scanner_mount = snapshot_scanner_mount(context, platform_objects)
            validation_legs = [
                snapshot_survey_leg(platform_object, scene)
                for platform_object in platform_objects
            ]
            if motions:
                configure_dynamic_leg(validation_legs[0], scene)
            helios_memory.validate_survey_configuration(
                types_of_scanners_to_import[0],
                helios_utils.platform_registry_key(types_of_platforms_to_import[0]),
                validation_legs,
                scanner_mount=scanner_mount,
            )
        except Exception as exc:
            self.report({'ERROR'}, f"HELIOS validation failed: {exc}")
            return {'CANCELLED'}

        # Keep the generated script, scene parts, trajectories, and results together.
        now = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        survey_dir = os.path.join(helios_root, f"helios_survey_{now}")
        os.makedirs(survey_dir, exist_ok=True)
        export_dir = survey_dir
        scene.script_path = os.path.join(survey_dir, f"helios_survey_{now}.py")
        platform_path = os.path.join(survey_dir, "platform.xml")
        try:
            helios_memory.write_platform_xml(platform_path, scanner_mount)
            scene_xml = export_scene_objects(context, selected_objs, export_dir, motions)
        except Exception as exc:
            self.report({'ERROR'}, f"Could not export scanner mount: {exc}")
            return {'CANCELLED'}

        trajectory_paths_by_platform = {}
        trajectory_sample_counts = {}
        try:
            for platform_object in platform_objects:
                if platform_object.get("platform_mode") == "TLS": 
                    continue

                trajectory_path = os.path.join(
                    survey_dir,
                    f"trajectory_{bpy.path.clean_name(platform_object.name)}_{now}.trj",
                )
                sample_count = helios_utils.export_platform_animation_trajectory(
                    scene,
                    platform_object,
                    trajectory_path,
                    frame_range=(scene.frame_start, scene.frame_end) if motions else None,
                )
                trajectory_paths_by_platform[platform_object.name] = trajectory_path
                trajectory_sample_counts[platform_object.name] = sample_count
                platform_object["trj_file_file"] = trajectory_path
        except Exception as e:
            self.report({'ERROR'}, f"Could not export platform trajectory: {e}")
            return {'CANCELLED'}
        
        try:
            with open(scene.script_path, 'w', encoding='utf-8') as script_file:
                script_file.write("#################################################\n")
                script_file.write("####        HELIOS++ script generated        ####\n")
                script_file.write("####             by heliosbuilder            ####\n")
                script_file.write("####           {}           ####\n".format(now))
                script_file.write("#################################################\n\n")

                script_file.write("# Import HELIOS++ modules\n")
                script_file.write("import helios\n")
                script_file.write("from helios.settings import OutputFormat, LogVerbosity\n\n")
                script_file.write("from helios.scanner import scanner_from_name\n")

                script_file.write("# Add platform and scanner\n")
                script_file.write("scanner = scanner_from_name(\"{}\")\n".format(types_of_scanners_to_import[0]))
                script_file.write("platform_file = {!r}\n".format(platform_path))
                script_file.write("platform_id = \"helios_builder_platform\"\n")
                script_file.write("platform = helios.Platform.from_xml(\n")
                script_file.write("    platform_file=platform_file,\n")
                script_file.write("    platform_id=platform_id,\n")
                script_file.write(")\n\n")
                
                script_file.write("# Import scene\n")
                if motions:
                    script_file.write("scene = helios.DynamicScene.from_xml({!r})\n\n".format(scene_xml))
                else:
                    script_file.write("scene = helios.StaticScene(scene_parts=[\n")
                    for selected_obj in selected_objs:
                        obj_name = bpy.path.clean_name(selected_obj.name)
                        file_path = os.path.join(export_dir, f"{obj_name}.obj")
                        script_file.write("    helios.ScenePart.from_obj({!r}),\n".format(file_path))
                    script_file.write("    ]\n")
                    script_file.write(")\n\n")

                create_survey_after_platform_setup = any(
                    platform_object.get("platform_mode") != "TLS"
                    for platform_object in platform_objects
                )
                if not create_survey_after_platform_setup:
                    script_file.write("survey = helios.Survey(\n")
                    script_file.write("    scanner=scanner,\n")
                    script_file.write("    platform=platform,\n")
                    script_file.write("    scene=scene\n")
                    script_file.write(")\n\n")

                # For each object of type Platform_*, add a leg
                with_traj = False
                for enum, platform_object in enumerate(platform_objects):
                    if enum == 0 or different_scannerStgs:
                        advanced_settings_enabled = scanner_advanced_settings_enabled(platform_object)
                        platform_mode = platform_object.get("platform_mode", "TLS")
                        optics_type = platform_object.get("scanner_info_optics_type", "")
                        fixed_cone = helios_utils.optics_uses_fixed_cone(optics_type)
                        scanner_key = platform_object.get(
                            "scannerStgs_name",
                            scene.scannerStgs_name,
                        )
                        fixed_vertical_channels = (
                            helios_utils.scanner_has_fixed_vertical_channels(
                                scene.helios_root,
                                scanner_key,
                            )
                        )
                        head_rotation = None
                        head_rotation_comment = "deg/s"
                        horizontal_resolution = 0.0
                        vertical_resolution = 0.0
                        if advanced_settings_enabled:
                            horizontal_resolution, vertical_resolution = (
                                scanner_spacing_resolutions(platform_object, scene)
                            )
                        script_file.write("scanner_settings = helios.ScannerSettings(\n")
                        if advanced_settings_enabled:
                            script_file.write("    pulse_frequency={},\n".format(platform_object["scannerStgs_pulse_freq"]))
                            script_file.write("    scan_angle={:.3f} * helios.units.deg,\n".format(platform_object["scannerStgs_scan_angle"]))

                            if vertical_resolution != 0:
                                script_file.write("    vertical_resolution={:.5f} * helios.units.deg,\n".format(vertical_resolution))
                            else:
                                script_file.write("    scan_frequency={},\n".format(platform_object["scannerStgs_scan_freq"]))

                            if horizontal_resolution != 0:
                                script_file.write("    horizontal_resolution={:.5f} * helios.units.deg,\n".format(horizontal_resolution))
                            else:
                                head_rotation = platform_object["scannerStgs_head_rotation"]
                        elif platform_mode == "TLS" and optics_type != "risley":
                            scan_duration = scanner_max_duration(platform_object, scene)
                            if scan_duration > 0.0:
                                head_rotation = scanner_head_rotation_for_duration(
                                    platform_object,
                                    scan_duration,
                                    full_revolution_if_equal=(optics_type == "rotating"),
                                )
                                head_rotation_comment = (
                                    "deg/s, derived from FOV and scannerStgs_max_duration"
                                )

                        if head_rotation is None and horizontal_resolution == 0.0:
                            head_rotation = platform_object.get(
                                "scannerStgs_head_rotation",
                                scene.scannerStgs_head_rotation,
                            )
                        if motions and platform_mode == "TLS" and horizontal_resolution == 0.0:
                            head_rotation = validation_legs[enum].head_rotation
                        if head_rotation is not None:
                            write_scanner_head_rotation(
                                script_file,
                                head_rotation,
                                head_rotation_comment,
                            )

                        rotation_start, rotation_stop = scanner_rotation_interval(
                            platform_object,
                            full_revolution_if_equal=(
                                not advanced_settings_enabled
                                and platform_mode == "TLS"
                                and optics_type == "rotating"
                            ),
                        )
                        if fixed_cone:
                            rotation_start = 0.0
                            rotation_stop = 0.0
                        script_file.write("    rotation_start_angle={:.2f} * helios.units.deg,\n".format(rotation_start))
                        script_file.write("    rotation_stop_angle={:.2f} * helios.units.deg,\n".format(rotation_stop))
                        if not fixed_vertical_channels:
                            min_vertical_angle = platform_object["scannerStgs_min_vertical_angle"]
                            max_vertical_angle = platform_object["scannerStgs_max_vertical_angle"]
                            if fixed_cone:
                                min_vertical_angle = 0.0
                                max_vertical_angle = 0.0
                            script_file.write("    min_vertical_angle={:.2f} * helios.units.deg,\n".format(min_vertical_angle))
                            script_file.write("    max_vertical_angle={:.2f} * helios.units.deg,\n".format(max_vertical_angle))
                            
                        script_file.write(")\n\n")

                    if platform_object["platform_mode"] == "TLS":
                        script_file.write("# Leg for platform '{}'\n".format(platform_object.name))
                        script_file.write("survey.add_leg(\n")
                        script_file.write("    scanner_settings=scanner_settings,\n")
                        script_file.write("    x={},\n".format(platform_object.location.x))
                        script_file.write("    y={},\n".format(platform_object.location.y))
                        script_file.write("    z={}".format(platform_object.location.z))
                        max_duration = scanner_max_duration(platform_object, scene)
                        if motions:
                            max_duration = validation_legs[enum].max_duration
                        if "scannerStgs_max_duration" not in platform_object:
                            platform_object["scannerStgs_max_duration"] = max_duration
                        if max_duration > 0.0:
                            script_file.write(",\n    max_duration={:.12g} * helios.units.s".format(max_duration))
                        script_file.write("\n)\n\n")
                    else:
                        with_traj = True
                        trajectory_path = trajectory_paths_by_platform.get(platform_object.name)
                        script_file.write("from helios.platforms import load_traj_csv\n")
                        script_file.write("trajectory = load_traj_csv(\n")
                        script_file.write("        csv={!r},\n".format(trajectory_path))
                        script_file.write("        tIndex=0,\n")
                        script_file.write("        xIndex=4,\n")
                        script_file.write("        yIndex=5,\n")
                        script_file.write("        zIndex=6,\n")
                        script_file.write("        rollIndex=1,\n")
                        script_file.write("        pitchIndex=2,\n")
                        script_file.write("        yawIndex=3,\n")
                        script_file.write("    )\n")

                        script_file.write("platform = helios.Platform.load_interpolate_platform(\n")
                        script_file.write("    trajectory=trajectory,\n")
                        script_file.write("    platform_file=platform_file,\n")
                        script_file.write("    platform_id=platform_id\n")
                        script_file.write(")\n\n")

                if create_survey_after_platform_setup:
                    script_file.write("survey = helios.Survey(\n")
                    script_file.write("    scanner=scanner,\n")
                    script_file.write("    platform=platform,\n")
                    script_file.write("    scene=scene\n")
                    script_file.write(")\n\n")

                if with_traj:
                    script_file.write("trajectory_settings = helios.TrajectorySettings(start_time=trajectory[\"t\"][0], end_time=trajectory[\"t\"][-1])\n")
                    script_file.write("survey.add_leg(\n")
                    script_file.write("    scanner_settings=scanner_settings,\n")
                    script_file.write("    trajectory_settings=trajectory_settings\n")
                    script_file.write(")\n")

                output_dir = survey_dir
                if scene.format_dropdown == 'NPY':
                    script_file.write("pc, traj = survey.run(\n")
                else:
                    script_file.write("result = survey.run(\n")
                script_file.write("    verbosity=LogVerbosity.{},\n".format(scene.verbosity_dropdown))
                script_file.write("    format=OutputFormat.{},\n".format(scene.format_dropdown))
                script_file.write("    output_dir={!r},\n".format(output_dir))
                script_file.write("    live={}\n".format(scene.helios_live_checkbox and not motions))
                script_file.write(")\n\n")
                if scene.format_dropdown == 'NPY':
                    write_numpy_survey_output(script_file)
                write_commented_helios_metadata(
                    script_file,
                    build_helios_script_metadata(scene, platform_objects),
                )

            if trajectory_sample_counts:
                sample_summary = ", ".join(
                    f"{name}: {count}"
                    for name, count in trajectory_sample_counts.items()
                )
                print(f"Exported HELIOS trajectory samples ({sample_summary})")

            self.report({'INFO'}, f"HELIOS++ script created at: {scene.script_path}")

            update_direct_run_state(
                running=False,
                status="Created",
                error="",
                result="",
                script_path=scene.script_path,
            )
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}


def _material_color_components(material, attribute, fallback):
    values = getattr(material, attribute, fallback) if material is not None else fallback
    values = tuple(float(value) for value in values)
    return (values[0], values[1], values[2], 0.0)


def _snapshot_mesh_materials(obj, evaluated_obj, mesh, loop_triangles):
    object_settings = helios_utils.get_helios_material_settings(obj)
    material_indices = {}
    for triangle_index, loop_triangle in enumerate(loop_triangles):
        material_index = mesh.polygons[loop_triangle.polygon_index].material_index
        material_indices.setdefault(material_index, []).append(triangle_index)

    snapshots = []
    for material_index, triangle_indices in material_indices.items():
        material = None
        if material_index < len(evaluated_obj.material_slots):
            material = evaluated_obj.material_slots[material_index].material

        settings = {}
        if material is not None:
            settings.update(helios_utils.get_helios_material_settings(material))
        settings.update(object_settings)

        if material is None and not settings:
            continue

        material_name = (
            material.name
            if material is not None
            else f"HELIOS_{bpy.path.clean_name(obj.name)}"
        )
        snapshots.append(
            helios_memory.MaterialSnapshot(
                name=material_name,
                triangle_indices=np.asarray(triangle_indices, dtype=np.int64),
                diffuse_components=_material_color_components(
                    material,
                    "diffuse_color",
                    (0.8, 0.8, 0.8, 1.0),
                ),
                specular_components=_material_color_components(
                    material,
                    "specular_color",
                    (0.0, 0.0, 0.0),
                ),
                settings=settings,
            )
        )
    return snapshots


def snapshot_blender_mesh(obj, depsgraph):
    evaluated_obj = obj.evaluated_get(depsgraph)
    mesh = evaluated_obj.to_mesh(
        preserve_all_data_layers=True,
        depsgraph=depsgraph,
    )
    if mesh is None:
        raise ValueError(f"Could not evaluate mesh '{obj.name}'.")

    try:
        mesh.calc_loop_triangles()
        loop_triangles = list(mesh.loop_triangles)
        if not loop_triangles:
            raise ValueError(f"Mesh '{obj.name}' has no triangles.")

        local_vertices = np.empty((len(mesh.vertices), 3), dtype=np.float64)
        mesh.vertices.foreach_get("co", local_vertices.ravel())
        world_matrix = np.asarray(evaluated_obj.matrix_world, dtype=np.float64)
        world_vertices = (
            local_vertices @ world_matrix[:3, :3].T
            + world_matrix[:3, 3]
        )
        triangles = np.asarray(
            [tuple(loop_triangle.vertices) for loop_triangle in loop_triangles],
            dtype=np.int32,
        )
        materials = _snapshot_mesh_materials(
            obj,
            evaluated_obj,
            mesh,
            loop_triangles,
        )
        return helios_memory.MeshSnapshot(
            name=obj.name,
            vertices=np.ascontiguousarray(world_vertices),
            triangles=np.ascontiguousarray(triangles),
            materials=materials,
        )
    finally:
        evaluated_obj.to_mesh_clear()


def _platform_setting(platform_object, scene, key, fallback=0.0):
    return platform_object.get(key, getattr(scene, key, fallback))


def snapshot_scanner_mount(context, platform_objects):
    snapshots = []
    for platform_object in platform_objects:
        helios_utils.ensure_scanner_mount(context, platform_object)
        position, rotation_degrees = helios_utils.get_scanner_mount_pose(
            context.scene,
            platform_object,
        )
        platform_definition = helios_utils.get_platform_definition(
            context.scene.helios_root,
            platform_object.get(
                "helios_platform_type",
                context.scene.helios_platform_type,
            ),
        )
        platform_type = (
            platform_definition.get("type")
            if platform_definition is not None
            else "static"
        )
        snapshots.append(
            helios_memory.ScannerMountSnapshot(
                position=position,
                rotation_degrees=rotation_degrees,
                platform_type=platform_type,
            )
        )

    reference = snapshots[0]
    for snapshot in snapshots[1:]:
        if (
            snapshot.platform_type != reference.platform_type
            or not np.allclose(snapshot.position, reference.position, atol=1e-6)
            or not np.allclose(
                snapshot.rotation_degrees,
                reference.rotation_degrees,
                atol=1e-6,
            )
        ):
            raise ValueError(
                "All visible scan positions must use the same scanner mount."
            )
    return reference


def snapshot_survey_leg(platform_object, scene):
    scanner_key = platform_object.get(
        "scannerStgs_name",
        scene.scannerStgs_name,
    )
    optics_type = str(
        _platform_setting(platform_object, scene, "scanner_info_optics_type", "")
    ).lower()
    advanced_enabled = scanner_advanced_settings_enabled(platform_object)
    horizontal_resolution, vertical_resolution = (
        scanner_spacing_resolutions(platform_object, scene)
        if advanced_enabled else (0.0, 0.0)
    )
    fixed_cone = helios_utils.optics_uses_fixed_cone(optics_type)
    fixed_vertical_channels = helios_utils.scanner_has_fixed_vertical_channels(
        scene.helios_root,
        scanner_key,
    )
    max_duration = scanner_max_duration(platform_object, scene)
    rotation_start, rotation_stop = scanner_rotation_interval(
        platform_object,
        full_revolution_if_equal=(
            not advanced_enabled
            and platform_object.get("platform_mode", "TLS") == "TLS"
            and optics_type == "rotating"
        ),
    )
    if fixed_cone:
        rotation_start = 0.0
        rotation_stop = 0.0
    head_rotation = float(
        _platform_setting(platform_object, scene, "scannerStgs_head_rotation")
    )
    if (
        not advanced_enabled
        and optics_type != "risley"
        and max_duration > 0.0
    ):
        head_rotation = (rotation_stop - rotation_start) / max_duration

    if fixed_vertical_channels:
        min_vertical_angle = max_vertical_angle = float("nan")
    elif fixed_cone:
        min_vertical_angle = max_vertical_angle = 0.0
    else:
        min_vertical_angle = float(_platform_setting(
            platform_object,
            scene,
            "scannerStgs_min_vertical_angle",
        ))
        max_vertical_angle = float(_platform_setting(
            platform_object,
            scene,
            "scannerStgs_max_vertical_angle",
        ))

    position = platform_object.matrix_world.translation
    return helios_memory.LegSnapshot(
        name=platform_object.name,
        position=(float(position.x), float(position.y), float(position.z)),
        platform_mode=platform_object.get("platform_mode", "TLS"),
        optics_type=optics_type,
        advanced_enabled=advanced_enabled,
        max_duration=max_duration,
        head_rotation=head_rotation,
        rotation_start_angle=rotation_start,
        rotation_stop_angle=rotation_stop,
        pulse_frequency=int(
            _platform_setting(platform_object, scene, "scannerStgs_pulse_freq", 0)
        ),
        scan_angle=float(
            _platform_setting(platform_object, scene, "scannerStgs_scan_angle")
        ),
        min_vertical_angle=min_vertical_angle,
        max_vertical_angle=max_vertical_angle,
        scan_frequency=float(
            _platform_setting(platform_object, scene, "scannerStgs_scan_freq")
        ),
        vertical_resolution=vertical_resolution,
        horizontal_resolution=horizontal_resolution,
    )


def run_helios_memory_worker(snapshot, preview_callback=None, cancel_event=None, scene_files=None):
    try:
        result = helios_memory.run_survey(
            snapshot,
            preview_callback=preview_callback,
            cancel_event=cancel_event,
            progress_callback=lambda progress: update_direct_run_state(
                progress=float(progress),
            ),
        )
    except helios_memory.SurveyCancelled:
        update_direct_run_state(
            running=False,
            status="Cancelled",
            error="",
            result="",
            finished_at=time.monotonic(),
        )
        return
    except Exception:
        error = traceback.format_exc()
        print(error)
        update_direct_run_state(
            running=False,
            status="Failed",
            error=error,
            finished_at=time.monotonic(),
        )
        return
    finally:
        if scene_files is not None:
            scene_files.cleanup()
    if len(result.point_clouds) == 1:
        result_path = str(result.point_clouds[0])
    else:
        result_path = str(result.output_dir)
    update_direct_run_state(
        running=False,
        status="Completed",
        error="",
        result=result_path,
        finished_at=time.monotonic(),
    )


class RunHeliosDirectOperator(bpy.types.Operator):
    """Run a static HELIOS survey from in-memory Blender geometry."""

    bl_idname = "wm.run_helios_direct"
    bl_label = "Run HELIOS++"
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        if get_direct_run_state()["running"]:
            cls.poll_message_set("A HELIOS++ simulation is already running")
            return False
        return True

    def modal(self, context, event):
        if event.type != 'TIMER':
            return {'PASS_THROUGH'}
        state = get_direct_run_state()
        if state["running"]:
            return {'PASS_THROUGH'}

        context.window_manager.event_timer_remove(self._report_timer)
        if state["status"] == "Completed":
            self.report({'INFO'}, "Simulation finished.")
        elif state["status"] == "Cancelled":
            self.report({'INFO'}, "Simulation cancelled.")
        elif state["status"] == "Failed":
            self.report({'ERROR'}, "Simulation failed; see console.")
        return {'FINISHED'}

    def execute(self, context):
        global _DIRECT_RUN_THREAD

        if helios_utils.HELIOS_IMPORT_ERROR:
            self.report(
                {'ERROR'},
                f"HELIOS runtime unavailable: {helios_utils.HELIOS_IMPORT_ERROR}",
            )
            return {'CANCELLED'}

        if context.scene.format_dropdown in {'NPY', 'LASPY'}:
            self.report(
                {'ERROR'},
                "Select LAS, LAZ, or XYZ to write a point cloud.",
            )
            return {'CANCELLED'}

        scene_objects = survey_scene_meshes(context)
        if not scene_objects:
            self.report(
                {'ERROR'},
                "No visible scene meshes found.",
            )
            return {'CANCELLED'}

        platform_objects = [
            obj for obj in context.view_layer.objects
            if "platform_" in obj.name.lower()
            and obj.visible_get()
            and not helios_utils.is_scanner_fov_preview_object(obj)
        ]
        if not platform_objects:
            self.report({'ERROR'}, "No visible platform found in the scene.")
            return {'CANCELLED'}

        platform_modes = {
            platform_object.get("platform_mode", "TLS")
            for platform_object in platform_objects
        }
        if len(platform_modes) != 1:
            self.report(
                {'ERROR'},
                "All visible platforms must use the same survey mode.",
            )
            return {'CANCELLED'}

        platform_mode = next(iter(platform_modes))
        try:
            motions = sample_scene_motions(context, scene_objects)
            if motions and len(platform_objects) != 1:
                raise ValueError("Dynamic surveys currently require one visible platform.")
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        trajectory = None
        animation_frame_range = None
        if platform_mode in {"MLS", "ALS"}:
            if len(platform_objects) != 1:
                self.report(
                    {'ERROR'},
                    "Run supports exactly one visible MLS or ALS platform.",
                )
                return {'CANCELLED'}
            platform_object = platform_objects[0]
            animation_frame_range = (
                helios_utils.get_object_animation_frame_range(platform_object)
            )
            if animation_frame_range is None:
                self.report(
                    {'ERROR'},
                    "The MLS or ALS platform must have an animated trajectory.",
                )
                return {'CANCELLED'}
            try:
                trajectory = helios_utils.sample_platform_animation_trajectory(
                    context.scene,
                    platform_object,
                    frame_range=(context.scene.frame_start, context.scene.frame_end) if motions else None,
                )
                if motions:
                    animation_frame_range = (context.scene.frame_start, context.scene.frame_end)
            except Exception as exc:
                self.report({'ERROR'}, f"Could not sample platform trajectory: {exc}")
                return {'CANCELLED'}
        elif platform_mode != "TLS":
            self.report(
                {'ERROR'},
                "Run currently supports TLS, MLS, and ALS platforms.",
            )
            return {'CANCELLED'}

        scanner_names = {
            platform_object.get("scannerStgs_name", context.scene.scannerStgs_name)
            for platform_object in platform_objects
        }
        platform_names = {
            platform_object.get(
                "helios_platform_type",
                context.scene.helios_platform_type,
            )
            for platform_object in platform_objects
        }
        if len(scanner_names) != 1 or len(platform_names) != 1:
            self.report(
                {'ERROR'},
                "All visible scan positions must use one scanner and platform type.",
            )
            return {'CANCELLED'}

        try:
            scanner_mount = snapshot_scanner_mount(context, platform_objects)
            legs = [
                snapshot_survey_leg(platform_object, context.scene)
                for platform_object in platform_objects
            ]
            if motions:
                configure_dynamic_leg(legs[0], context.scene)
            helios_memory.validate_survey_configuration(
                next(iter(scanner_names)),
                helios_utils.platform_registry_key(next(iter(platform_names))),
                legs,
                scanner_mount=scanner_mount,
                trajectory=trajectory,
            )
        except Exception as exc:
            self.report({'ERROR'}, f"HELIOS validation failed: {exc}")
            return {'CANCELLED'}

        scene_files = None
        scene_xml = None
        try:
            if motions:
                scene_files = TemporaryDirectory(prefix="helios_builder_dynamic_")
                scene_xml = export_scene_objects(context, scene_objects, scene_files.name, motions)
                meshes = []
            else:
                depsgraph = context.evaluated_depsgraph_get()
                meshes = [
                    snapshot_blender_mesh(obj, depsgraph)
                    for obj in scene_objects
                ]
        except Exception as exc:
            if scene_files is not None:
                scene_files.cleanup()
            self.report({'ERROR'}, f"Could not prepare in-memory survey: {exc}")
            return {'CANCELLED'}

        output_dir = absolute_blender_path(context.scene.helios_root, "//output")
        os.makedirs(output_dir, exist_ok=True)
        max_preview_points = max(1, int(context.scene.helios_live_max_points))
        snapshot = helios_memory.SurveySnapshot(
            scanner_name=next(iter(scanner_names)),
            platform_name=helios_utils.platform_registry_key(next(iter(platform_names))),
            meshes=meshes,
            legs=legs,
            output_dir=output_dir,
            output_format=context.scene.format_dropdown,
            verbosity=context.scene.verbosity_dropdown,
            scanner_mount=scanner_mount,
            trajectory=trajectory,
            max_preview_points=max_preview_points,
            scene_xml=scene_xml,
        )
        preview_callback = None
        if context.scene.helios_live_checkbox:
            preview_animation = None
            if motions:
                fps = context.scene.render.fps / (context.scene.render.fps_base or 1.0)
                preview_animation = (context.scene.frame_start, context.scene.frame_end, fps)
            elif animation_frame_range is not None:
                fps_base = context.scene.render.fps_base or 1.0
                fps = context.scene.render.fps / fps_base
                preview_animation = (
                    math.floor(animation_frame_range[0]),
                    math.ceil(animation_frame_range[1]),
                    fps if fps > 0.0 else 24.0,
                )
            start_direct_run_preview(max_preview_points, preview_animation)
            preview_callback = enqueue_direct_run_preview
        else:
            clear_direct_run_preview(remove_handler=True)

        update_direct_run_state(
            running=True,
            status="Running",
            error="",
            result="",
            script_path="",
            log_path="",
            started_at=time.monotonic(),
            finished_at=0.0,
            cancel_requested=False,
            preview_points=0,
            progress=0.0,
        )
        _DIRECT_RUN_CANCEL_EVENT.clear()
        _DIRECT_RUN_THREAD = threading.Thread(
            target=run_helios_memory_worker,
            args=(snapshot, preview_callback, _DIRECT_RUN_CANCEL_EVENT, scene_files),
            name="HELIOSInMemoryRun",
            daemon=True,
        )
        _DIRECT_RUN_THREAD.start()

        if not bpy.app.timers.is_registered(direct_run_redraw_timer):
            bpy.app.timers.register(direct_run_redraw_timer, first_interval=0.1)

        self._report_timer = context.window_manager.event_timer_add(
            0.25, window=context.window,
        )
        context.window_manager.modal_handler_add(self)
        self.report({'INFO'}, "Simulation started.")
        return {'RUNNING_MODAL'}


class CancelHeliosDirectOperator(bpy.types.Operator):
    """Stop the running survey and discard its partial output."""

    bl_idname = "wm.cancel_helios_direct"
    bl_label = "Cancel HELIOS++"
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        state = get_direct_run_state()
        return state["running"] and not state["cancel_requested"]

    def execute(self, context):
        _DIRECT_RUN_CANCEL_EVENT.set()
        update_direct_run_state(status="Stopping", cancel_requested=True)
        clear_direct_run_preview(remove_handler=True)
        self.report({'INFO'}, "Stopping simulation...")
        return {'FINISHED'}
