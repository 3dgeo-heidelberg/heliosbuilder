import bpy
import math
from bpy.app.handlers import persistent
from bpy.props import StringProperty, EnumProperty, IntProperty, FloatProperty, CollectionProperty, BoolProperty, PointerProperty
from bpy.utils import register_class, unregister_class

from .helios_runtime import activate_runtime
from .setup_ui import HELIOS_OT_setup_dependencies

activate_runtime()

from .operators import *
from .utils import *
from .ui import *

_syncing_platform_to_scene = False
_last_platform_sync_signature = None


def platform_sync_suppressed():
    return _syncing_platform_to_scene


def get_mount_rotation(self):
    return tuple(self.rotation_euler)


def set_mount_rotation(self, value):
    self.rotation_mode = 'XYZ'
    self.rotation_euler = value


def update_mount_rotation(self, context):
    context.view_layer.update()
    if context.scene.scannerFov_preview_enabled:
        refresh_scanner_fov_previews(context)
    tag_view3d_ui_redraw(context)



def update_helios_root(self, context):
    set_persisted_helios_root(context, self.helios_root)


def apply_helios_root_to_scenes(root_path):
    if not hasattr(bpy.types.Scene, "helios_root"):
        return False

    try:
        scenes = bpy.data.scenes
    except AttributeError:
        return False

    for blender_scene in scenes:
        if blender_scene.helios_root != root_path:
            blender_scene.helios_root = root_path

    return True


def sync_persisted_helios_root_to_scenes(context=None):
    if context is None:
        context = bpy.context

    return apply_helios_root_to_scenes(get_persisted_helios_root(context))


def update_persisted_helios_root(self, context):
    apply_helios_root_to_scenes(self.helios_root)
    update_scanner_info(context.scene)


def update_scanner_info(scene):
    if not hasattr(bpy.types.Scene, "scanner_info_type"):
        return

    scanner_info = get_scanner_profile_info(scene.helios_root, scene.scannerStgs_name)
    if scanner_info is None:
        scene.scanner_info_type = ""
        scene.scanner_info_family = ""
        scene.scanner_info_optics_type = ""
        return

    scene.scanner_info_type = scanner_info["name"]
    scene.scanner_info_family = scanner_info["family"]
    scene.scanner_info_optics_type = scanner_info["optics"]



def clamp_scanner_scan_frequency(scene):
    constraints = get_scanner_constraints(
        getattr(scene, "helios_root", ""),
        getattr(scene, "scannerStgs_name", ""),
    )
    minimum = constraints.get("scan_frequency_min", float("nan"))
    maximum = constraints.get("scan_frequency_max", float("nan"))
    if not (math.isfinite(minimum) and math.isfinite(maximum)):
        return False
    if minimum > maximum:
        return False

    value = float(scene.scannerStgs_scan_freq)
    bounded_value = min(max(value, minimum), maximum)
    if bounded_value == value:
        return False

    scene.scannerStgs_scan_freq = bounded_value
    return True
def update_scanner_profile(self, context):
    global _syncing_platform_to_scene

    scene = context.scene
    if platform_sync_suppressed():
        update_scanner_info(scene)
        return

    update_scanner_info(scene)
    _syncing_platform_to_scene = True
    try:
        apply_scanner_profile_to_scene(scene, scene.scannerStgs_name)
        clamp_scanner_scan_frequency(scene)
    finally:
        _syncing_platform_to_scene = False

    safe_set_enum_property(
        scene,
        "scannerStgs_pulse_freq_choice",
        str(int(scene.scannerStgs_pulse_freq)),
    )
    platform_obj = active_platform_object_for_ui_sync(context)
    platform_type = (
        platform_type_from_platform_object(platform_obj)
        if platform_obj is not None
        else scene.helios_platform_type
    )
    scene.platform_mode = get_platform_scanner_mode(
        platform_type,
        scene.scannerStgs_name,
    )
    ScannerSettingsToPlatformOperator.execute(self, context)


def update_scanner_settings(self, context):
    scene = context.scene
    if platform_sync_suppressed():
        return

    if clamp_scanner_scan_frequency(scene):
        return

    if get_conic_fov_half_angle(scene) is not None:
        if scene.scannerStgs_rotation_stop_angle != scene.scannerStgs_rotation_start_angle:
            scene.scannerStgs_rotation_stop_angle = scene.scannerStgs_rotation_start_angle
        if scene.scannerStgs_max_vertical_angle != scene.scannerStgs_min_vertical_angle:
            scene.scannerStgs_max_vertical_angle = scene.scannerStgs_min_vertical_angle

    ScannerSettingsToPlatformOperator.execute(self, context)


def update_scanner_min_vertical_angle(self, context):
    if platform_sync_suppressed() or scanner_vertical_angles_are_being_set():
        return

    scene = context.scene
    minimum, maximum, _changed = limit_scanner_vertical_angles(
        scene.helios_root,
        scene.scannerStgs_name,
        scene.scannerStgs_min_vertical_angle,
        scene.scannerStgs_max_vertical_angle,
        anchor="maximum",
    )
    set_scene_scanner_vertical_angles(scene, minimum, maximum)
    update_scanner_settings(self, context)


def update_scanner_max_vertical_angle(self, context):
    if platform_sync_suppressed() or scanner_vertical_angles_are_being_set():
        return

    scene = context.scene
    minimum, maximum, _changed = limit_scanner_vertical_angles(
        scene.helios_root,
        scene.scannerStgs_name,
        scene.scannerStgs_min_vertical_angle,
        scene.scannerStgs_max_vertical_angle,
        anchor="minimum",
    )
    set_scene_scanner_vertical_angles(scene, minimum, maximum)
    update_scanner_settings(self, context)


def update_scanner_pulse_frequency_choice(self, context):
    try:
        pulse_frequency = int(context.scene.scannerStgs_pulse_freq_choice)
    except (AttributeError, TypeError, ValueError):
        return
    if context.scene.scannerStgs_pulse_freq != pulse_frequency:
        context.scene.scannerStgs_pulse_freq = pulse_frequency


def update_platform_type(self, context):
    global _syncing_platform_to_scene

    scene = context.scene
    if platform_sync_suppressed():
        return

    platform_obj = active_platform_object_for_ui_sync(context)
    locked_platform_type = platform_type_from_platform_object(platform_obj)
    if platform_obj is not None:
        platform_mode = platform_obj.get("platform_mode") or get_platform_mode(locked_platform_type)
        if platform_mode and scene.platform_mode != platform_mode:
            scene.platform_mode = platform_mode

        if locked_platform_type and scene.helios_platform_type != locked_platform_type:
            _syncing_platform_to_scene = True
            try:
                safe_set_enum_property(scene, "helios_platform_type", locked_platform_type)
            finally:
                _syncing_platform_to_scene = False
            tag_view3d_ui_redraw(context)

        return

    platform_type = scene.helios_platform_type
    scene.platform_mode = get_platform_scanner_mode(
        platform_type,
        scene.scannerStgs_name,
    )


def update_platform_speed(self, context):
    scene = context.scene
    if platform_sync_suppressed():
        return

    platform_obj = active_platform_object_for_ui_sync(context)
    if platform_obj is None:
        return

    platform_mode = platform_obj.get("platform_mode", scene.platform_mode)
    if platform_mode == "TLS" or platform_obj.name.lower().startswith("platform_tripod"):
        return

    platform_obj["platform_speed"] = scene.platform_speed
    queue_platform_curve_trajectory_update(platform_obj)


def trajectory_curve_poll(self, obj):
    return obj is not None and obj.type == 'CURVE'


def update_tripod_position(self, context):
    scene = context.scene
    if platform_sync_suppressed():
        return

    platform_obj = active_platform_object_for_ui_sync(context)
    if platform_obj is None:
        return

    platform_mode = platform_obj.get("platform_mode")
    is_tripod = platform_mode == "TLS" or platform_obj.name.lower().startswith("platform_tripod")
    if not is_tripod:
        return

    platform_obj.location = (scene.tripod_x, scene.tripod_y, scene.tripod_z)
    if getattr(scene, "scannerFov_preview_enabled", False):
        refresh_scanner_fov_previews(context)


def update_scanner_fov_preview(self, context):
    if context.scene.scannerFov_preview_enabled:
        refresh_scanner_fov_previews(context)
    else:
        clear_scanner_fov_previews()


def should_refresh_scanner_fov_preview_for_scene(scene):
    """Return whether the frame-change handler should rebuild the FOV preview."""
    return bool(
        scene
        and getattr(scene, "scannerFov_preview_enabled", False)
        and getattr(scene, "platform_mode", "").upper() in {"MLS", "ULS", "ALS"}
    )


@persistent
def refresh_scanner_fov_preview_on_frame_change(scene, *_args):
    if not should_refresh_scanner_fov_preview_for_scene(scene):
        return

    refresh_scanner_fov_previews(bpy.context)


@persistent
def restore_helios_root_after_load(_dummy):
    sync_persisted_helios_root_to_scenes()


def is_platform_object_for_ui_sync(obj):
    return bool(
        obj
        and obj.name.lower().startswith("platform_")
        and not is_scanner_fov_preview_object(obj)
    )


def object_is_selected_for_ui_sync(obj):
    if obj is None:
        return False

    try:
        return bool(obj.select_get())
    except Exception:
        return False


def active_platform_object_for_ui_sync(context):
    active_obj = getattr(context, "active_object", None)
    active_platform = platform_object_from_object(active_obj)
    if (
        active_platform is not None
        and object_is_selected_for_ui_sync(active_obj)
    ):
        return active_platform

    view_layer = getattr(context, "view_layer", None)
    if view_layer is not None:
        active_obj = getattr(view_layer.objects, "active", None)
        active_platform = platform_object_from_object(active_obj)
        if (
            active_platform is not None
            and object_is_selected_for_ui_sync(active_obj)
        ):
            return active_platform

    for obj in getattr(context, "selected_objects", []):
        platform_obj = platform_object_from_object(obj)
        if platform_obj is not None:
            return platform_obj

    return None


def platform_type_from_platform_object(platform_obj):
    if platform_obj is None:
        return None

    platform_type = platform_obj.get("helios_platform_type")
    if platform_type == "simple_linearpath":
        mode = platform_obj.get("platform_mode") or get_platform_scanner_mode(
            platform_type, platform_obj.get("scannerStgs_name"),
        )
        return linearpath_platform_choice(platform_type, mode)
    if platform_type:
        return platform_type

    platform_mode = platform_obj.get("platform_mode")
    if platform_mode == "TLS" or platform_obj.name.lower().startswith("platform_tripod"):
        return "tripod"

    return None


def normalized_platform_sync_value(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (int, bool, str)) or value is None:
        return value
    if hasattr(value, "to_list"):
        return tuple(normalized_platform_sync_value(item) for item in value.to_list())
    if isinstance(value, (list, tuple)):
        return tuple(normalized_platform_sync_value(item) for item in value)
    return repr(value)


def platform_ui_sync_signature(platform_obj):
    prop_keys = (
        "platform_mode",
        "helios_platform_type",
        "platform_speed",
        "scannerStgs_name",
        "scannerStgs_advanced_enabled",
        *BASIC_SCANNER_SETTING_KEYS,
        *ADVANCED_SCANNER_SETTING_KEYS,
    )
    prop_values = tuple(
        normalized_platform_sync_value(platform_obj.get(key))
        for key in prop_keys
    )
    return (
        platform_obj.name,
        object_is_selected_for_ui_sync(platform_obj),
        tuple(round(value, 6) for value in platform_obj.location),
        prop_values,
    )


def set_scene_prop_if_present(scene, platform_obj, key):
    if key not in platform_obj or not hasattr(scene, key):
        return

    value = platform_obj[key]
    if key == "scannerStgs_advanced_enabled":
        value = bool(value)
    elif key == "scannerStgs_pulse_freq":
        value = int(value)
    elif key == "scannerStgs_spacing_mode" or key.startswith("scanner_info_"):
        value = str(value)
    else:
        value = float(value)

    if getattr(scene, key) != value:
        setattr(scene, key, value)
    if key == "scannerStgs_pulse_freq":
        safe_set_enum_property(scene, "scannerStgs_pulse_freq_choice", str(value))


def tag_view3d_ui_redraw(context):
    screen = getattr(context, "screen", None)
    if screen is None:
        return

    for area in screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


def sync_scene_from_platform_object(context, platform_obj, force=False, redraw=True):
    global _syncing_platform_to_scene
    global _last_platform_sync_signature

    if platform_obj is None or platform_sync_suppressed():
        return

    scene = context.scene
    signature = platform_ui_sync_signature(platform_obj)
    if not force and signature == _last_platform_sync_signature:
        return

    _syncing_platform_to_scene = True
    try:
        platform_mode = platform_obj.get("platform_mode")
        if not platform_mode and platform_obj.name.lower().startswith("platform_tripod"):
            platform_mode = "TLS"
        platform_type = platform_type_from_platform_object(platform_obj)
        scanner_name = platform_obj.get("scannerStgs_name") or scene.scannerStgs_name
        if platform_type:
            platform_mode = get_platform_scanner_mode(platform_type, scanner_name)
            if platform_obj.get("platform_mode") != platform_mode:
                platform_obj["platform_mode"] = platform_mode
        if platform_mode and scene.platform_mode != platform_mode:
            scene.platform_mode = platform_mode
        if platform_type and scene.helios_platform_type != platform_type:
            safe_set_enum_property(scene, "helios_platform_type", platform_type)

        if platform_mode == "TLS" or platform_obj.name.lower().startswith("platform_tripod"):
            scene.tripod_x = platform_obj.location.x
            scene.tripod_y = platform_obj.location.y
            scene.tripod_z = platform_obj.location.z
        elif "platform_speed" in platform_obj:
            scene.platform_speed = float(platform_obj["platform_speed"])

        if platform_obj.get("scannerStgs_name"):
            if scene.scannerStgs_name != scanner_name:
                if safe_set_enum_property(scene, "scannerStgs_name", scanner_name):
                    update_scanner_info(scene)
            else:
                update_scanner_info(scene)

        for key in (
            "scannerStgs_advanced_enabled",
            *BASIC_SCANNER_SETTING_KEYS,
            *ADVANCED_SCANNER_SETTING_KEYS,
        ):
            set_scene_prop_if_present(scene, platform_obj, key)

        if "scannerStgs_spacing_mode" not in platform_obj:
            scene.scannerStgs_spacing_mode = (
                'RESOLUTION'
                if scene.scannerStgs_horizontal_res > 0.0 and scene.scannerStgs_vertical_res > 0.0
                else 'FREQUENCY'
            )

        if clamp_scanner_scan_frequency(scene):
            platform_obj["scannerStgs_scan_freq"] = scene.scannerStgs_scan_freq

        if "waypoints" in platform_obj and platform_mode != "TLS":
            scene.waypoints.clear()
            for waypoint in platform_obj["waypoints"]:
                item = scene.waypoints.add()
                item.co = [float(waypoint[0]), float(waypoint[1]), float(waypoint[2])]

        _last_platform_sync_signature = signature
        if redraw:
            tag_view3d_ui_redraw(context)
    finally:
        _syncing_platform_to_scene = False


def sync_active_platform_to_scene(context=None, force=False, redraw=True):
    global _last_platform_sync_signature

    if context is None:
        context = bpy.context
    if getattr(context, "scene", None) is None:
        return

    platform_obj = active_platform_object_for_ui_sync(context)
    if platform_obj is None:
        _last_platform_sync_signature = None
        return

    sync_scene_from_platform_object(context, platform_obj, force=force, redraw=redraw)


@persistent
def sync_active_platform_to_scene_on_depsgraph(_scene, depsgraph=None):
    try:
        if depsgraph is not None:
            queue_curve_trajectory_updates(_scene, depsgraph)
        sync_active_platform_to_scene(bpy.context)
    except Exception:
        pass


def sync_active_platform_to_scene_timer():
    try:
        sync_scanner_mount_visibility(bpy.context)
        update_curve_trajectories(bpy.context)
        sync_active_platform_to_scene(bpy.context)
        refresh_scanner_fov_preview_if_mount_changed(bpy.context)
    except Exception:
        pass
    return 0.2


class HELIOSAddonPreferences(bpy.types.AddonPreferences):
    bl_idname = ADDON_MODULE_NAME

    helios_root: StringProperty(
        name="Output directory",
        description="Directory for generated survey files and simulation results",
        subtype='DIR_PATH',
        default="//output",
        update=update_persisted_helios_root,
    )

    def draw(self, context):
        self.layout.prop(self, "helios_root")


def addon_classes():
    return (
        WaypointItem,
        HELIOSAddonPreferences,
        HELIOS_OT_setup_dependencies,
        ImportHeliosRootFolder,
        OpenHeliosOutputFolderOperator,
        ClearHeliosLivePreviewOperator,
        ImportSceneOperator,
        ImportFromScript,
        ImportPlatformOperator,
        SetTripodPositionByClickOperator,
        ScannerSettingsToPlatformOperator,
        SetRotationAnglesFromSelectionOperator,
        ResetScannerMountOperator,
        UpdateScannerFOVPreviewOperator,
        ClearScannerFOVPreviewOperator,
        CreateHeliosScriptOperator,
        RunHeliosDirectOperator,
        CancelHeliosDirectOperator,
        HELIOSPanel,
        HELIOS_Scene_SubPanel,
        HELIOS_Platform_SubPanel,
        HELIOS_Scanner_SubPanel,
        HELIOS_Survey_SubPanel,
        HELIOS_ExportScript_SubPanel,
        HELIOS_Scanner_Advanced_SubPanel,
        HELIOS_Material_SubPanel,
    )


def unregister_existing_class(cls):
    try:
        unregister_class(cls)
    except RuntimeError:
        pass

    existing_cls = getattr(bpy.types, cls.__name__, None)
    if existing_cls is None:
        return

    try:
        unregister_class(existing_cls)
    except RuntimeError:
        pass


def register():
    scene = bpy.types.Scene
    persisted_helios_root = get_persisted_helios_root(bpy.context) or "//output"
    platform_items = get_platform_items(None, bpy.context)
    scanner_items = get_scanner_items(None, bpy.context)
    spectra_items = get_spectra_items(None, bpy.context)
    verbosity_items = get_log_verbosity_items(None, None)
    output_format_items = get_output_format_items(None, None)
    verbosity_identifiers = {item[0] for item in verbosity_items}
    output_format_identifiers = {item[0] for item in output_format_items}

    for cls in addon_classes():
        unregister_existing_class(cls)
        try:
            register_class(cls)
        except ValueError as e:
            if "already registered" not in str(e):
                raise
            unregister_existing_class(cls)
            register_class(cls)

    bpy.types.Object.helios_mount_rotation = bpy.props.FloatVectorProperty(
        name="Mount rotation", size=3, subtype='EULER',
        get=get_mount_rotation, set=set_mount_rotation,
        update=update_mount_rotation,
    )

    scene.helios_root = StringProperty(
        name="Output directory",
        description="Directory for generated survey files and simulation results",
        subtype='DIR_PATH',
        default=persisted_helios_root,
        update=update_helios_root,
    )

    if restore_helios_root_after_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(restore_helios_root_after_load)

    if refresh_scanner_fov_preview_on_frame_change not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(refresh_scanner_fov_preview_on_frame_change)

    sync_persisted_helios_root_to_scenes()
    
    scene.verbosity_dropdown = EnumProperty(
        name="Log Verbosity",
        description="Select the log verbosity level",
        items=verbosity_items,
        default='DEFAULT' if 'DEFAULT' in verbosity_identifiers else verbosity_items[0][0],
    )
    scene.format_dropdown = EnumProperty(
        name="Output Format",
        description="Select the output format",
        items=output_format_items,
        default='LAZ' if 'LAZ' in output_format_identifiers else output_format_items[0][0],
    )
    scene.helios_live_checkbox = BoolProperty(name="Helios++ Live", default=False, description="Show a live point preview during runs; generated scripts use the HELIOS++ live viewer. This might slow down the survey execution.")
    scene.helios_live_max_points = IntProperty(
        name="Maximum preview points",
        description="Maximum number of points displayed by the live and completed previews",
        default=500_000,
        min=1
    )

    scene.waypoints = CollectionProperty(type=WaypointItem)
    scene.trajectory_curve = PointerProperty(
        name="Trajectory Curve",
        description="Curve used to create the platform trajectory",
        type=bpy.types.Object,
        poll=trajectory_curve_poll,
    )
    scene.platform_mode = StringProperty(name="Platform Mode", default="TLS", description="Type of platform: TLS (tripod), MLS (mobile laser scanning), ULS (unmanned laser scanning), ALS (airborne laser scanning)")
    scene.platform_speed = FloatProperty(name="Speed", default=3, precision=3, update=update_platform_speed, description="Speed of the platform in meters per second.")
    scene.tripod_x = FloatProperty(name="Tripod X", default=0.0, update=update_tripod_position)
    scene.tripod_y = FloatProperty(name="Tripod Y", default=0.0, update=update_tripod_position)
    scene.tripod_z = FloatProperty(name="Tripod Z", default=0.0, update=update_tripod_position)

    scene.helios_platform_type = EnumProperty(
        name="Platform type",
        description="Type of platform to import",
        update=update_platform_type,
        items=platform_items,
        default=platform_items[0][0],
    )

    scene.scanner_info_type = StringProperty(name="Scanner Type", default="")
    scene.scanner_info_family = StringProperty(name="Scanner Family", default="")
    scene.scanner_info_optics_type = StringProperty(name="Scanner Optics", default="")
    scene.scannerStgs_advanced_enabled = BoolProperty(name="Use Advanced Scanner Settings", default=False, update=update_scanner_settings, description="Enable editing and exporting advanced scanner settings.")
    scene.scannerStgs_spacing_mode = EnumProperty(
        name="Beam spacing",
        items=(
            ('FREQUENCY', "Head rotation & Scan frequency", "Use head rotation and scan frequency"),
            ('RESOLUTION', "Horizontal and Vertical resolution", "Use horizontal and vertical resolution"),
        ),
        default='FREQUENCY',
        update=update_scanner_settings,
    )
    scene.scannerStgs_head_rotation = FloatProperty(name="Head Rotation", default=get_scanner_setting_default("head_rotation", 0.1), update=update_scanner_settings, description="Speed of scanner head rotation in degrees per second. Can be positive for counterclockwise rotation or negative for clockwise rotation. If this setting is a negative value, make sure that 'Rotation Start Angle' is larger than 'Rotation Stop Angle'.")
    scene.scannerStgs_rotation_start_angle = FloatProperty(name="Rotation Start Angle", default=get_scanner_setting_default("rotation_start_angle", 0.0), update=update_scanner_settings, description="Angles to start and stop scanner head rotation to define the horizontal FOV. The angle is counted *counter-clockwise from the positive y-Axis (= 0°). In contrast to a geodetic interpretation, we consider the y-Axis to be pointing North when working with georeferenced scene data, i.e., GeoTiff Inputs. Angles are assumed mathematically positive, i.e. going counter-clockwise, which is contrary to an azimuth value.")
    scene.scannerStgs_rotation_stop_angle = FloatProperty(name="Rotation Stop Angle", default=360.0, update=update_scanner_settings, description="Angles to start and stop scanner head rotation to define the horizontal FOV. The angle is counted *counter-clockwise from the positive y-Axis (= 0°). In contrast to a geodetic interpretation, we consider the y-Axis to be pointing North when working with georeferenced scene data, i.e., GeoTiff Inputs. Angles are assumed mathematically positive, i.e. going counter-clockwise, which is contrary to an azimuth value.")
    scene.scannerStgs_max_duration = FloatProperty(name="Max scan duration", default=0.00, min=0.00, update=update_scanner_settings, description="Maximum duration of each scan in seconds. A value of 0 disables the duration limit.")
    scene.scannerStgs_pulse_freq = IntProperty(name="Pulse Frequency", default=get_scanner_setting_default("pulse_frequency", 300000), update=update_scanner_settings, description="Pulse repetition frequency: number of laser pulses per second")
    scene.scannerStgs_scan_angle = FloatProperty(name="Half Scan Angle", default=get_scanner_setting_default("scan_angle", 0.0), update=update_scanner_settings, description="(Vertical) half scan angle in degrees. A Scan Angle of 30 corresponds to ± 30° (60° swath)")
    scene.scannerStgs_min_vertical_angle = FloatProperty(name="Min Vertical Angle", default=-40, min=-90, max=90, update=update_scanner_min_vertical_angle, description="Independent minimum and maximum vertical scan angle. Can be positive or negative. Scan Angle=30 would correspond to 'Min Vertical Angle'=-30 and 'Max Vertical Angle' = 30")
    scene.scannerStgs_max_vertical_angle = FloatProperty(name="Max Vertical Angle", default=60, min=-90, max=90, update=update_scanner_max_vertical_angle, description="Independent minimum and maximum vertical scan angle. Can be positive or negative. Scan Angle=30 would correspond to 'Min Vertical Angle'=-30 and 'Max Vertical Angle' = 30")
    scene.scannerStgs_scan_freq = FloatProperty(name="Scan Frequency", default=get_scanner_setting_default("scan_frequency", 200.0), update=update_scanner_settings, description="Number of scan lines per second")
    scene.scannerStgs_beam_divergence_angle = FloatProperty(name="Beam Divergence Angle", default=get_scanner_setting_default("beam_divergence_angle", 0.003), update=update_scanner_settings, precision=5, description="The 1/e² beam divergence full-angle from HELIOS ScannerSettings.")
    scene.scannerStgs_trajectory_time_interval = FloatProperty(name="Trajectory Time Interval", default=get_scanner_setting_default("trajectory_time_interval", 0.01), update=update_scanner_settings, description="Time interval for the trajectory output file. If this is set to 0, no trajectory is written. For a measurement frequency of 100 Hz, enter 0.01")
    # From HELIOS++ wiki: If the verticalResolution_deg or horizontalResolution_deg cannot be achieved due to scanner constraints (e.g. due to the scanFreqMin_Hz/scanFreqMax_Hz or the headRotatePerSecMax_deg values defined above), an error message will be printed and execution will be stopped.
    scene.scannerStgs_vertical_res = FloatProperty(name="Vertical Resolution", default=get_scanner_setting_default("vertical_resolution", 0.0), update=update_scanner_settings, precision=4, description="Targeted resolution in degrees within the scan plane.")
    scene.scannerStgs_horizontal_res = FloatProperty(name="Horizontal Resolution", default=get_scanner_setting_default("horizontal_resolution", 0.0), update=update_scanner_settings, precision=4, description= "Targeted resolution in degrees in the direction of the head rotation (for static platforms).")
    scene.scannerFov_preview_enabled = BoolProperty(name="Show FOV Preview", default=False, update=update_scanner_fov_preview, description="Preview the selected platform's scanner field of view, retaining it when selection is cleared.")
    scene.scannerFov_preview_range = FloatProperty(name="FOV Preview Range", default=5.0, min=0.1, update=update_scanner_fov_preview, description="Distance in meters used to draw the scanner field-of-view preview.")

    scene.scannerStgs_name = EnumProperty(
        name="Predefined Scanners",
        description="Select a predefined scanner from the XML",
        update=update_scanner_profile,
        items=scanner_items,
        default=scanner_items[0][0],
    )
    scene.scannerStgs_pulse_freq_choice = EnumProperty(
        name="Pulse Frequency",
        description="Pulse frequencies supported by the selected HELIOS scanner",
        items=get_scanner_pulse_frequency_items,
        update=update_scanner_pulse_frequency_choice,
    )

    scene.script_path = StringProperty(name="Script Path", default="", description="Path to save the generated HELIOS++ script")

    bpy.types.Object.helios_material_enabled = BoolProperty(
        name="Apply HELIOS material settings",
        description="Write HELIOS material settings to all exported materials of this object",
        default=False,
    )
    bpy.types.Object.helios_use_classification = BoolProperty(
        name="Use classification",
        description="Write a helios_classification value during export",
        default=False,
    )
    bpy.types.Object.helios_classification = IntProperty(
        name="Classification",
        description="HELIOS/LAS classification value written to exported materials",
        default=get_material_default("classification", 0),
        min=0,
        max=255,
    )
    bpy.types.Object.helios_use_reflectance = BoolProperty(
        name="Use reflectance",
        description="Write a helios_reflectance value during export",
        default=False,
    )
    bpy.types.Object.helios_reflectance = FloatProperty(
        name="Reflectance",
        description="HELIOS reflectance value written to exported materials",
        default=get_material_default("reflectance", 0.0),
        min=0.0,
        max=100.0,
        precision=3,
    )
    bpy.types.Object.helios_use_spectra = BoolProperty(name="Use spectra", default=False)
    bpy.types.Object.helios_spectra = EnumProperty(name="Spectra", items=spectra_items)
    bpy.types.Object.helios_use_is_ground = BoolProperty(name="Use ground flag", default=False)
    bpy.types.Object.helios_is_ground = BoolProperty(name="Ground", default=bool(get_material_default("is_ground", False)))

    bpy.types.Material.helios_material_enabled = BoolProperty(
        name="Use HELIOS material settings",
        description="Write HELIOS material settings for this material during export",
        default=False,
    )
    bpy.types.Material.helios_use_classification = BoolProperty(
        name="Use classification",
        description="Write a helios_classification value during export",
        default=False,
    )
    bpy.types.Material.helios_classification = IntProperty(
        name="Classification",
        description="HELIOS/LAS classification value written to this exported material",
        default=get_material_default("classification", 0),
        min=0,
        max=255,
    )
    bpy.types.Material.helios_use_reflectance = BoolProperty(
        name="Use reflectance",
        description="Write a helios_reflectance value during export",
        default=False,
    )
    bpy.types.Material.helios_reflectance = FloatProperty(
        name="Reflectance",
        description="HELIOS reflectance value written to this exported material",
        default=get_material_default("reflectance", 0.0),
        min=0.0,
        max=100.0,
        precision=3,
    )
    bpy.types.Material.helios_use_spectra = BoolProperty(name="Use spectra", default=False)
    bpy.types.Material.helios_spectra = EnumProperty(name="Spectra", items=spectra_items)
    bpy.types.Material.helios_use_is_ground = BoolProperty(name="Use ground flag", default=False)
    bpy.types.Material.helios_is_ground = BoolProperty(name="Ground", default=bool(get_material_default("is_ground", False)))

    if sync_active_platform_to_scene_on_depsgraph not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(sync_active_platform_to_scene_on_depsgraph)

    try:
        timer_registered = bpy.app.timers.is_registered(sync_active_platform_to_scene_timer)
    except Exception:
        timer_registered = False
    if not timer_registered:
        bpy.app.timers.register(sync_active_platform_to_scene_timer, persistent=True)

def unregister():
    global _last_platform_sync_signature

    scene = bpy.types.Scene

    if restore_helios_root_after_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(restore_helios_root_after_load)

    if refresh_scanner_fov_preview_on_frame_change in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(refresh_scanner_fov_preview_on_frame_change)

    if sync_active_platform_to_scene_on_depsgraph in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(sync_active_platform_to_scene_on_depsgraph)

    try:
        shutdown_direct_run_process()
        if bpy.app.timers.is_registered(sync_active_platform_to_scene_timer):
            bpy.app.timers.unregister(sync_active_platform_to_scene_timer)
        if bpy.app.timers.is_registered(direct_run_redraw_timer):
            bpy.app.timers.unregister(direct_run_redraw_timer)
    except Exception:
        pass
    _last_platform_sync_signature = None

    scene_properties = (
        "helios_root", "helios_platform_type", "verbosity_dropdown",
        "format_dropdown", "helios_live_checkbox", "helios_live_max_points",
        "waypoints", "trajectory_curve", "platform_mode",
        "platform_speed", "tripod_x", "tripod_y", "tripod_z", "scannerStgs_name",
        "scanner_info_type", "scanner_info_family", "scanner_info_optics_type",
        "scannerStgs_advanced_enabled", "scannerStgs_spacing_mode", "scannerStgs_head_rotation",
        "scannerStgs_rotation_start_angle", "scannerStgs_rotation_stop_angle",
        "scannerStgs_max_duration", "scannerStgs_pulse_freq",
        "scannerStgs_pulse_freq_choice", "scannerStgs_scan_angle",
        "scannerStgs_min_vertical_angle", "scannerStgs_max_vertical_angle",
        "scannerStgs_scan_freq", "scannerStgs_beam_divergence_angle",
        "scannerStgs_trajectory_time_interval", "scannerStgs_vertical_res",
        "scannerStgs_horizontal_res", "scannerFov_preview_enabled",
        "scannerFov_preview_range", "script_path",
    )
    material_properties = (
        "helios_material_enabled", "helios_use_classification",
        "helios_classification", "helios_use_reflectance", "helios_reflectance",
        "helios_use_spectra", "helios_spectra", "helios_use_is_ground",
        "helios_is_ground",
    )
    for owner, property_names in (
        (scene, scene_properties),
        (bpy.types.Object, (*material_properties, "helios_mount_rotation")),
        (bpy.types.Material, material_properties),
    ):
        for property_name in property_names:
            if hasattr(owner, property_name):
                delattr(owner, property_name)

    for cls in reversed(addon_classes()):
        try:
            unregister_class(cls)
        except RuntimeError:
            pass

class WaypointItem(bpy.types.PropertyGroup):
    # This vector property stores the X, Y, Z
    co: bpy.props.FloatVectorProperty(name="Coordinates", size=3)
