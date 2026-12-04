import bpy
import os
import sys
import time
from .operators import *
from .utils import *
from .setup_ui import draw_setup


def require_scene_properties(layout, scene, *property_names):
    missing = [name for name in property_names if not hasattr(scene, name)]
    if not missing:
        return True
    layout.label(text="heliosbuilder registration incomplete", icon='ERROR')
    layout.label(text="Disable and re-enable the extension")
    return False


def sync_active_platform_for_panel_draw(context):
    addon_module = sys.modules.get(__package__)
    sync = getattr(addon_module, "sync_active_platform_to_scene", None)
    if sync is None:
        return

    try:
        sync(context, force=True, redraw=False)
    except TypeError:
        sync(context, force=True)
    except Exception:
        pass


def active_platform_for_panel_draw(context):
    addon_module = sys.modules.get(__package__)
    active_platform = getattr(addon_module, "active_platform_object_for_ui_sync", None)
    if active_platform is None:
        return None

    try:
        return active_platform(context)
    except Exception:
        return None


def active_fov_preview_for_panel_draw(context):
    active_obj = getattr(context, "active_object", None)
    if active_obj is None:
        view_layer = getattr(context, "view_layer", None)
        if view_layer is not None:
            active_obj = getattr(view_layer.objects, "active", None)

    if active_obj is None or not is_scanner_fov_preview_object(active_obj):
        return None

    try:
        return active_obj if active_obj.select_get() else None
    except Exception:
        return None


def draw_scanner_mount_orientation(layout, context):
    layout.label(text="Mount orientation:")
    mount = find_scanner_mount(active_platform_for_panel_draw(context))
    if mount is not None:
        row = layout.row(align=True)
        for index, axis in enumerate("XYZ"):
            row.prop(mount, "helios_mount_rotation", index=index, text=axis)
    layout.operator(ResetScannerMountOperator.bl_idname, text="Reset orientation")


class HELIOSPanel(bpy.types.Panel):
    """
    heliosbuilder Add-On UI Panel.

    This panel provides the user interface in the 3D Viewport Sidebar for
    selecting the survey output directory, importing scenes, and importing
    and animating trajectories.
    """
    bl_label = "heliosbuilder"
    bl_idname = "VIEW3D_PT_HELIOS"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "heliosbuilder"

    def draw(self, context):
        layout = self.layout
        layout.scale_x = 1
        if HELIOS_IMPORT_ERROR:
            draw_setup(layout, HELIOS_IMPORT_ERROR)
            return
        scene = context.scene

        if not require_scene_properties(layout, scene, "helios_root"):
            return

        layout.label(text="Output directory")
        layout.prop(scene, "helios_root", text="")
        # layout.operator(ImportHeliosRootFolder.bl_idname, text="Select folder", icon='FILE_FOLDER')

class HELIOSRuntimePanel:
    @classmethod
    def poll(cls, _context):
        return not HELIOS_IMPORT_ERROR


class HELIOS_Scene_SubPanel(HELIOSRuntimePanel, bpy.types.Panel):
    bl_label = "Import scene and survey (optional)"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Scene"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        layout = self.layout
        col = layout.column()
        # col.scale_y = 1.5
        row = col.row(align=True)
        row.separator(factor=1.0)
        row.operator(ImportFromScript.bl_idname, text="Import from script", icon='FILE_SCRIPT')
        row.separator(factor=1.0)
        row.operator(ImportSceneOperator.bl_idname, text="Import scene only", icon='FILE_FOLDER')
        row.separator(factor=1.0)


class HELIOS_Scanner_SubPanel(HELIOSRuntimePanel, bpy.types.Panel):
    bl_label = "Scanner"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Scanner"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        sync_active_platform_for_panel_draw(context)
        layout = self.layout
        scene = context.scene

        if not require_scene_properties(
            layout,
            scene,
            "helios_root",
            "scannerStgs_name",
            "scannerStgs_rotation_start_angle",
            "scannerStgs_rotation_stop_angle",
            "scannerStgs_min_vertical_angle",
            "scannerStgs_max_vertical_angle",
            "scannerFov_preview_enabled",
            "scannerFov_preview_range",
        ):
            return

        has_active_platform = active_platform_for_panel_draw(context) is not None
        has_active_fov_preview = active_fov_preview_for_panel_draw(context) is not None

        col = layout.column(align=True)
        col.enabled = has_active_platform
        col.prop(scene, "scannerStgs_name", text="Profile")

        # scanner_info = get_scanner_profile_info(scene.helios_root, scene.scannerStgs_name)
        # if scanner_info is not None:
            #col.label(text=f"Type: {scanner_info['name']}")
            #col.label(text=f"Optics: {scanner_info['optics']}")

        has_fixed_cone = get_fixed_cone_half_angle(scene) is not None

        if not has_fixed_cone:
            col.separator()
            col.label(text="Horizontal orientation:")

            row = col.row(align=True)
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerStgs_rotation_start_angle", text="Start")
            left_side.prop(scene, "scannerStgs_rotation_stop_angle", text="Stop")
            row_split.label(text="   °")

            col.label(text="Vertical orientation:")

            row = col.row(align=True)
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerStgs_min_vertical_angle", text="Min")
            left_side.prop(scene, "scannerStgs_max_vertical_angle", text="Max")
            row_split.label(text="   °")

        elif scene.platform_mode == "TLS":
            col.label(text="Scan duration:")
            row = col.row(align=True)
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerStgs_max_duration", text="Time")
            row_split.label(text="   s")

        if has_fixed_cone:
            col.separator()
            draw_scanner_mount_orientation(col, context)

        # Just a button to execute the tripod positioning without file import
        row = layout.row(align=True)
        row.enabled = has_active_platform
        row.scale_y = 1.2
        row.separator(factor=1.0)
        row.operator(
            SetRotationAnglesFromSelectionOperator.bl_idname,
            text="Aim at selection" if has_fixed_cone else "Set angles from selection",
            icon='GRID',
        )
        row.separator(factor=1.0)

        fov_col = layout.column(align=True)
        fov_col.separator()
        fov_toggle_row = fov_col.row(align=True)
        fov_toggle_row.enabled = has_active_platform or has_active_fov_preview or scene.scannerFov_preview_enabled
        fov_toggle_row.prop(scene, "scannerFov_preview_enabled", text="Show approximate FOV preview")

        if scene.scannerFov_preview_enabled:
            row = fov_col.row(align=True)
            row.enabled = has_active_platform or has_active_fov_preview or scene.scannerFov_preview_enabled
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerFov_preview_range", text="Range")
            row_split.label(text="   m")

        # row = col.row(align=True)
        # row.operator(UpdateScannerFOVPreviewOperator.bl_idname, text="Update FOV preview", icon='HIDE_OFF')
        # row.operator(ClearScannerFOVPreviewOperator.bl_idname, text="", icon='TRASH')


class HELIOS_Platform_SubPanel(HELIOSRuntimePanel, bpy.types.Panel):
    bl_label = "Platform Configuration"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Platform"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        sync_active_platform_for_panel_draw(context)
        layout = self.layout
        point_count = trajectory_curve_pick_count(context)
        picking = point_count is not None
        layout.enabled = picking or context.active_object is None or context.active_object.type != 'CURVE'
        scene = context.scene
        if not require_scene_properties(
            layout,
            scene,
            "scannerStgs_name",
            "helios_platform_type",
            "platform_speed",
            "trajectory_curve",
            "tripod_x",
            "tripod_y",
            "tripod_z",
        ):
            return
        current_scannerStgs_name = scene.scannerStgs_name

        if current_scannerStgs_name == "":
            layout.label(text="")
            return

        platform_type_row = layout.row()
        platform_type_row.enabled = not picking and active_platform_for_panel_draw(context) is None
        platform_type_row.prop(scene, "helios_platform_type", text="Platform")

        if scene.helios_platform_type == "tripod":
            # add x,y,z entry fields for tripod position
            row = layout.row(align=True)
            row.prop(scene, "tripod_x", text="X")
            row.prop(scene, "tripod_y", text="Y")
            row.prop(scene, "tripod_z", text="Z")

            layout.operator(SetTripodPositionByClickOperator.bl_idname)

            # Just a button to execute the tripod positioning without file import
            row = layout.row(align=True)
            row.scale_y = 1.2
            row.separator(factor=1.0)
            op_text = row.operator(ImportPlatformOperator.bl_idname, text="Add tripod")
            row.separator(factor=1.0)
            op_text.source = "STATIC"
        else:# "LINEARPATH" in scene.helios_platform_type:
            col = layout.column(align=True)

            # To select speed for the platform movement along the trajectory
            row = col.row(align=True)
            row.enabled = not picking and scene.helios_platform_type not in {"vehicle_linearpath", "copter_linearpath"}
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "platform_speed", text="Speed")
            row_split.label(text="m/s")

            # To import the trajectory file and execute the animation
            row = col.row(align=True)
            row.enabled = not picking
            # Fixed-width label
            label_col = row.row(align=True)
            label_col.ui_units_x = 6.0
            label_col.alignment = 'LEFT'
            label_col.label(text="Input waypoints:")
            # Stretch to fill remaining space
            op_col = row.row(align=True)
            op_col.alignment = 'EXPAND'
            op_file = op_col.operator(
                ImportPlatformOperator.bl_idname,
                text="File",
                icon='FILE_FOLDER',
            )
            op_file.source = "WAYPOINTS_FILE"

            # To select a curve object in the scene and use it as the trajectory
            row = col.row(align=True)
            row.enabled = not picking
            # Fixed-width label
            label_col = row.row(align=True)
            label_col.ui_units_x = 6.0
            label_col.alignment = 'LEFT'
            label_col.label(text="Existing curve:")
            # Stretch to fill remaining space
            prop_col = row.row(align=True)
            prop_col.prop(scene, "trajectory_curve", text="")
            op_curve = row.operator(
                ImportPlatformOperator.bl_idname,
                text="Select",
                icon='CURVE_DATA',
            )
            op_curve.source = "CURVE"

            # To create a new curve for the trajectory
            row = col.row(align=True)
            # Fixed-width label
            label_col = row.row(align=True)
            label_col.ui_units_x = 6.0
            label_col.alignment = 'LEFT'
            label_col.label(text="New curve:")
            button = row.row(align=True)
            button.enabled = not picking or point_count >= 2
            op_new_curve = button.operator(
                ImportPlatformOperator.bl_idname,
                text="Finish" if picking else "Create",
                icon='CURVE_BEZCURVE',
            )
            op_new_curve.source = "FINISH_CURVE" if picking else "NEW_CURVE"
            if picking:
                col.label(text=f"{point_count} picked · Esc to cancel")
                col.label(text="Double-click to finish")

class HELIOS_Material_SubPanel(HELIOSRuntimePanel, bpy.types.Panel):
    bl_label = "Advanced Material Properties"
    bl_idname = "VIEW3D_PT_HELIOS_Material"
    bl_parent_id = "VIEW3D_PT_HELIOS"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}

    def draw_helios_material_properties(self, layout, owner):
        material_properties = (
            "helios_material_enabled", "helios_use_classification",
            "helios_classification", "helios_use_reflectance", "helios_reflectance",
            "helios_use_spectra", "helios_spectra", "helios_use_is_ground",
            "helios_is_ground",
        )
        if not all(hasattr(owner, name) for name in material_properties):
            layout.label(text="HELIOS++ registration incomplete", icon='ERROR')
            return
        layout.prop(owner, "helios_material_enabled", text="Enable HELIOS export values")

        col = layout.column(align=True)
        col.enabled = owner.helios_material_enabled

        row = col.row(align=True)
        row.prop(owner, "helios_use_classification", text="Classification")
        value = row.row(align=True)
        value.enabled = owner.helios_use_classification
        value.prop(owner, "helios_classification", text="")

        row = col.row(align=True)
        row.prop(owner, "helios_use_reflectance", text="Reflectance")
        value = row.row(align=True)
        value.enabled = owner.helios_use_reflectance
        value.prop(owner, "helios_reflectance", text="")

        row = col.row(align=True)
        row.prop(owner, "helios_use_spectra", text="Spectra")
        value = row.row(align=True)
        value.enabled = owner.helios_use_spectra
        value.prop(owner, "helios_spectra", text="")

        row = col.row(align=True)
        row.prop(owner, "helios_use_is_ground", text="Ground flag")
        value = row.row(align=True)
        value.enabled = owner.helios_use_is_ground
        value.prop(owner, "helios_is_ground", text="")

    def draw(self, context):
        layout = self.layout
        obj = context.object

        if obj is None or obj.type != 'MESH':
            layout.label(text="Select a mesh object.")
            return

        object_box = layout.box()
        object_box.label(text=f"Object: {obj.name}")
        object_box.label(text="Applies to every exported material of this object.")
        self.draw_helios_material_properties(object_box, obj)

        material = obj.active_material
        if material is None:
            layout.label(text="No active material on selected object.")
            return

        material_box = layout.box()
        material_box.label(text=f"Material: {material.name}")
        material_box.label(text="Used unless object-level values are enabled.")
        self.draw_helios_material_properties(material_box, material)

class HELIOS_Survey_SubPanel(HELIOSRuntimePanel, bpy.types.Panel):
    bl_label = "Output Configuration"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Survey"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        if not require_scene_properties(
            layout,
            scene,
            "helios_root",
            "helios_platform_type",
            "scannerStgs_name",
            "format_dropdown",
            "verbosity_dropdown",
            "helios_live_checkbox",
            "helios_live_max_points",
        ):
            return
        current_scannerStgs_name = scene.scannerStgs_name
            
        if scene.helios_root == "" or scene.helios_platform_type is None or current_scannerStgs_name == "":
            layout.label(text="")
            return
        
        split = layout.split(factor=0.25)
        split.label(text="Output format:")
        split.prop(scene, "format_dropdown", text="")

        split = layout.split(factor=0.25)
        split.label(text="Log verbosity:")
        split.prop(scene, "verbosity_dropdown", text="")

        split = layout.split(factor=0.25)
        split.label(text="Live preview:")
        preview_controls = split.row(align=True)
        preview_controls.prop(scene, "helios_live_checkbox", text="")
        clear_preview = preview_controls.row(align=True)
        clear_preview.enabled = get_direct_run_state().get("preview_points", 0) > 0
        clear_preview.operator(
            ClearHeliosLivePreviewOperator.bl_idname,
            text="",
            icon='TRASH',
        )
        if scene.helios_live_checkbox:
            max_nb_of_pts = layout.row(align=True)
            max_nb_of_pts.prop(scene, "helios_live_max_points", text="Max number of preview points")


class HELIOS_Scanner_Advanced_SubPanel(HELIOSRuntimePanel, bpy.types.Panel):
    bl_label = "Advanced Scanner Settings"
    bl_idname = "VIEW3D_PT_HELIOS_Scanner_Advanced"
    bl_parent_id = "VIEW3D_PT_HELIOS"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        sync_active_platform_for_panel_draw(context)
        layout = self.layout
        scene = context.scene

        if not require_scene_properties(
            layout,
            scene,
            "helios_root",
            "scannerStgs_name",
            "scannerStgs_advanced_enabled",
            "scannerStgs_spacing_mode",
            "scannerStgs_pulse_freq",
            "scannerStgs_pulse_freq_choice",
            "scannerStgs_head_rotation",
            "scannerStgs_scan_freq",
            "scannerStgs_horizontal_res",
            "scannerStgs_vertical_res",
            "scannerStgs_scan_angle",
            "scannerStgs_beam_divergence_angle",
        ):
            return

        layout.enabled = active_platform_for_panel_draw(context) is not None

        if scene.scannerStgs_name == "":
            layout.label(text="")
            return

        # disabled by default and only enable if the user clicks the checkbox
        layout.prop(scene, "scannerStgs_advanced_enabled", text="Use advanced scanner settings")

        col = layout.column(align=True)
        col.enabled = scene.scannerStgs_advanced_enabled

        if get_fixed_cone_half_angle(scene) is None:
            draw_scanner_mount_orientation(col, context)

        col.separator()
        col.label(text="Beam spacing:")
        constraints = get_scanner_constraints(scene.helios_root, scene.scannerStgs_name)
        supports_resolution = (
            scene.platform_mode == "TLS"
            and get_scanner_optics_type(scene) == "rotating"
        )
        if supports_resolution:
            col.prop(scene, "scannerStgs_spacing_mode", text="")

        if supports_resolution and scene.scannerStgs_spacing_mode == 'RESOLUTION':
            row = col.row(align=True)
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerStgs_horizontal_res", text="Horizontal resolution")
            row_split.label(text="   °")
            row = col.row(align=True)
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerStgs_vertical_res", text="Vertical resolution")
            row_split.label(text="   °")
        else:
            row = col.row(align=True)
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerStgs_head_rotation", text="Head rotation")
            row_split.label(text="°/s")
            row = col.row(align=True)
            row_split = row.split(factor=0.9, align=True)
            left_side = row_split.row(align=True)
            left_side.prop(scene, "scannerStgs_scan_freq", text="Scan frequency*")
            row_split.label(text="Hz")
            scan_frequency_range = format_scanner_constraint_range(
                constraints.get("scan_frequency_min", float("nan")),
                constraints.get("scan_frequency_max", float("nan")),
                "Hz",
            )
            if scan_frequency_range:
                col.label(text=scan_frequency_range)

        col.separator()
        col.label(text="Laser properties:")

        row = col.row(align=True)
        row_split = row.split(factor=0.9, align=True)
        left_side = row_split.row(align=True)
        if constraints.get("pulse_frequencies"):
            left_side.prop(scene, "scannerStgs_pulse_freq_choice", text="Pulse frequency")
            row_split.label(text="")
        else:
            left_side.prop(scene, "scannerStgs_pulse_freq", text="Pulse frequency")
            row_split.label(text="Hz")
            
        row = col.row(align=True)
        row_split = row.split(factor=0.9, align=True)
        left_side = row_split.row(align=True)
        left_side.prop(scene, "scannerStgs_scan_angle", text="Scan angle")
        row_split.label(text="   °")

        col.separator()
        row = col.row(align=True)
        row_split = row.split(factor=0.9, align=True)
        left_side = row_split.row(align=True)
        left_side.prop(scene, "scannerStgs_beam_divergence_angle", text="Beam Divergence")
        row_split.label(text="rad")

class HELIOS_ExportScript_SubPanel(HELIOSRuntimePanel, bpy.types.Panel):
    bl_label = "Export script"
    bl_idname = "VIEW3D_PT_HELIOS_ExportScript"
    bl_parent_id = "VIEW3D_PT_HELIOS"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'HIDE_HEADER'}

    def draw(self, context):
        layout = self.layout
        state = get_direct_run_state()
        elapsed_end = (
            time.monotonic()
            if state["running"]
            else state["finished_at"]
        )
        elapsed = max(0.0, elapsed_end - state["started_at"])
        if elapsed >= 3600.0:
            elapsed_text = f"{int(elapsed // 3600)} h {int(elapsed % 3600 // 60):02d} m {elapsed % 60:04.1f} s"
        elif elapsed >= 60.0:
            elapsed_text = f"{int(elapsed // 60)} m {elapsed % 60:04.1f} s"
        else:
            elapsed_text = f"{elapsed:.1f} s"

        layout.label(text="Survey")
        col = layout.column()
        col.scale_y = 1.5
        row = col.row(align=True)
        row.operator(CreateHeliosScriptOperator.bl_idname, text="Create", icon='FILE_SCRIPT')
        if state["running"]:
            stop_row = row.row(align=True)
            stop_row.enabled = not state["cancel_requested"]
            stop_row.operator(
                CancelHeliosDirectOperator.bl_idname,
                text="Stopping..." if state["cancel_requested"] else "Stop",
                icon='CANCEL',
            )
        else:
            row.operator(RunHeliosDirectOperator.bl_idname, text="Run", icon='PLAY')

        if state["running"]:
            status_row = layout.row(align=True)
            status_row.label(text=f"{state['status']}: {elapsed_text}", icon='TIME')
            progress = min(max(float(state.get("progress", 0.0)) / 100.0, 0.0), 1.0)
            layout.progress(
                factor=progress,
                type='BAR',
                text=f"{progress * 100:.0f}%",
            )
            if state.get("preview_points", 0):
                layout.label(
                    text=f"Preview: {state['preview_points']:,} points",
                    icon='POINTCLOUD_DATA',
                )
        elif state["status"] == "Created":
            layout.label(text="Survey script created", icon='CHECKMARK')
            if state["script_path"]:
                script_path = state["script_path"]
                open_folder = layout.operator(
                    OpenHeliosOutputFolderOperator.bl_idname,
                    text="Open containing folder",
                    icon='FILE_FOLDER',
                )
                open_folder.directory = os.path.dirname(script_path)
        elif state["status"] == "Completed":
            layout.label(text=f"Simulation completed in {elapsed_text}", icon='CHECKMARK')
            if state["result"]:
                result_path = state["result"]
                result_extension = os.path.splitext(result_path)[1].lower()
                output_folder = (
                    os.path.dirname(result_path)
                    if result_extension in {".las", ".laz", ".xyz"}
                    else result_path
                )
                open_folder = layout.operator(
                    OpenHeliosOutputFolderOperator.bl_idname,
                    text="Open containing folder",
                    icon='FILE_FOLDER',
                )
                open_folder.directory = output_folder
        elif state["status"] == "Failed":
            layout.label(text="Simulation failed; see console", icon='ERROR')
            error_lines = [line for line in state["error"].splitlines() if line.strip()]
            if error_lines:
                layout.label(text=error_lines[-1][:120])
        elif state["status"] == "Cancelled":
            layout.label(text="Simulation cancelled", icon='CANCEL')
