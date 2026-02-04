import xml.etree.ElementTree as ET
import os
import bpy
import csv
import math
from datetime import datetime
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Euler
import numpy as np

from .properties import dict_scanners, dict_platforms


class ImportHeliosRootFolder(bpy.types.Operator, ImportHelper):
    """
    Select the root folder for HELIOS++ data.

    This operator allows you to choose the root directory containing
    HELIOS++ data files. The selected folder will be stored in the
    Blender scene and used as the base path for other import operations.
    """

    bl_idname = "import_scene.heliosroot"
    bl_label = "Select folder"

    filename_ext = ""
    filter_glob: StringProperty(default="", options={'HIDDEN'})

    directory: StringProperty(
        name="Root folder",
        description="Select the root folder for HELIOS++ data",
        subtype='DIR_PATH'
    )

    def execute(self, context):
        context.scene.helios_root = self.directory
        self.report({'INFO'}, f"HELIOS++ root set to: {self.directory}")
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
        helios_root = context.scene.helios_root

        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}
        try:
            tree = ET.parse(self.filepath)
            root = tree.getroot()

            for part in root.findall(".//part"):
                obj_path = None
                scale = 1.0
                offset = [0.0, 0.0, 0.0]
                rotation = [0.0, 0.0, 0.0]  # Euler angles in degrees

                for filter_elem in part.findall("filter"):
                    ftype = filter_elem.get("type")
                    if ftype == "objloader":
                        for param in filter_elem.findall("param"):
                            if param.get("key") == "filepath":
                                obj_path = param.get("value")
                    elif ftype == "scale":
                        for param in filter_elem.findall("param"):
                            if param.get("key") == "scale":
                                scale = float(param.get("value"))
                    elif ftype == "translate":
                        for param in filter_elem.findall("param"):
                            if param.get("key") == "offset":
                                offset = [float(x) for x in param.get("value").split(";")]
                    elif ftype == "rotate":
                        for param in filter_elem.findall("param"):
                            if param.get("type") == "rotation":
                                rot_elem = param.find("rot")
                                if rot_elem is not None:
                                    angle = float(rot_elem.get("angle_deg", 0))
                                    axis = rot_elem.get("axis", "z")
                                    # Only support single axis rotation for now
                                    if axis == "x":
                                        rotation[0] = angle
                                    elif axis == "y":
                                        rotation[1] = angle
                                    elif axis == "z":
                                        rotation[2] = angle

                if obj_path:
                    abs_obj_path = os.path.join(helios_root, obj_path) if not os.path.isabs(obj_path) else obj_path
                    if not os.path.exists(abs_obj_path):
                        self.report({'WARNING'}, f"OBJ file not found: {abs_obj_path}")
                        continue

                    # Import the OBJ file
                    if int(bpy.app.version_string[0]) > 3:
                        bpy.ops.wm.obj_import(filepath=abs_obj_path)
                    else:
                        bpy.ops.import_scene.obj(filepath=abs_obj_path)

                    imported_objs = [obj for obj in context.selected_objects]

                    for obj in imported_objs:
                        obj.scale = (scale, scale, scale)
                        obj.location = offset
                        # Convert rotation from degrees to radians
                        obj.rotation_euler = [math.radians(a) for a in rotation]

            self.report({'INFO'}, f"Scene imported from {self.filepath}")
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
            
class ImportPlatformOperator(bpy.types.Operator, ImportHelper):
    """
    Import a HELIOS++ trajectory file and animate a platform.

    This operator loads a trajectory file (.trj), imports the
    corresponding platform model (car, quadcopter, or aircraft), and creates
    keyframed animation for its positions and orientations in Blender.
    """

    bl_idname = "import_anim.trajectory"
    bl_label = "Import trajectory"
    bl_options = {'REGISTER', 'UNDO'}

    filter_glob: StringProperty(default="*.trj", options={'HIDDEN'})

    def invoke(self, context, event):
        if context.scene.helios_platform_type == 'TRIPOD':
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        platform_type = context.scene.helios_platform_type
        
        helios_root = context.scene.helios_root
        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}
        
        platforms_folder = os.path.join(helios_root, "platforms_obj/")

        # TODO Change this part with the actual names
        # Get the file path of the choosen platform
        match platform_type:
            case 'TRIPOD':
                platform_path = os.path.join(platforms_folder, "platform_tripod.obj")
            case _ if any(x in platform_type for x in ['CAR', 'VEHICLE', 'TRACTOR', 'SIMPLE']):
                platform_path = os.path.join(platforms_folder, "platform_car.obj")
            case _ if 'COPTER' in platform_type:
                platform_path = os.path.join(platforms_folder, "platform_quadcopter.obj")
            case 'SR22':
                platform_path = os.path.join(platforms_folder, "platform_aircraft.obj")

        # Deselect all objects before import
        bpy.ops.object.select_all(action='DESELECT')

        # If object already imported, delete it
        for obj in bpy.context.collection.objects:
            if obj.name in os.path.basename(platform_path):
                obj.select_set(True)
                bpy.ops.object.delete()
                break
        
        # Import the platform
        if context.scene.scannerStgs_name == "":
            self.report({'ERROR'}, "No scanner specified...")
            return {'CANCELLED'}
        if int(bpy.app.version_string[0]) > 3:
            obj = bpy.ops.wm.obj_import(filepath=platform_path, up_axis='Z')
        else:
            obj = bpy.ops.import_scene.obj(filepath=platform_path)

        imported_objs = [obj for obj in context.selected_objects]
        if not imported_objs:
            self.report({'ERROR'}, "No object imported.")
            return {'CANCELLED'}
        obj = imported_objs[0]

        if platform_type == 'TRIPOD':
            # For tripod, set position directly from user input
            obj.location.x = context.scene.tripod_x
            obj.location.y = context.scene.tripod_y
            obj.location.z = context.scene.tripod_z
            self.report({'INFO'}, f"Tripod positioned at ({obj.location.x:.2f}, {obj.location.y:.2f}, {obj.location.z:.2f}).")
            ScannerSettingsToPlatformOperator()
            return {'FINISHED'}

        try:
            obj.rotation_mode = 'XYZ'
            with open(self.filepath, 'r') as file:
                reader = csv.reader(file)
                for row in reader:
                    if row and not row[0].startswith("#"):
                        time = float(row[0])
                        roll = math.radians(float(row[1]))
                        pitch = math.radians(float(row[2]))
                        yaw = math.radians(float(row[3]))
                        x = float(row[4])
                        y = float(row[5])
                        z = float(row[6])

                        frame = int(time * 24)  # 24 FPS
                        obj.location = (x, y, z)
                        obj.rotation_euler = Euler((roll, pitch, yaw), 'XYZ')

                        obj.keyframe_insert(data_path="location", frame=frame)
                        obj.keyframe_insert(data_path="rotation_euler", frame=frame)

            # Set all keyframe interpolation to linear
            if obj.animation_data:
                for fcurve in obj.animation_data.action.fcurves:
                    for kf in fcurve.keyframe_points:
                        kf.interpolation = 'LINEAR'

            # Set final Blender playback frame to the last animation frame
            context.scene.frame_end = frame

            self.report({'INFO'}, "Trajectory imported and animation created.")
            return {'FINISHED'}

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

class ScannerSettingsToPlatformOperator(bpy.types.Operator):
    """
    Transfer scanner settings to the selected platform object.

    This operator updates the platform object's custom properties
    based on the current scanner settings in the Blender scene.
    """

    bl_idname = "wm.scanner_settings_to_platform"
    bl_label = "Transfer Scanner Settings to Platform"

    def execute(self, context):
        def show_message_box(message="", title="Attention", icon='INFO'):
            def draw(self, context):
                self.layout.label(text=message)
            bpy.context.window_manager.popup_menu(draw, title=title, icon=icon)

        scene = context.scene
        # Get all the selected platforms object
        selected_platform_objs = [obj for obj in context.selected_objects if obj.name.lower().startswith("platform_")]
        if not selected_platform_objs:
            show_message_box("Select a platform object to transfer the scanner settings to it.", title="Error", icon='ERROR')
            return {'CANCELLED'}

        try:
            for platform_obj in selected_platform_objs:
                # Update custom properties
                platform_obj["scannerStgs_head_rotation"] = scene.scannerStgs_head_rotation
                platform_obj["scannerStgs_rotation_start_angle"] = scene.scannerStgs_rotation_start_angle
                platform_obj["scannerStgs_rotation_stop_angle"] = scene.scannerStgs_rotation_stop_angle
                platform_obj["scannerStgs_pulse_freq"] = scene.scannerStgs_pulse_freq
                platform_obj["scannerStgs_scan_angle"] = scene.scannerStgs_scan_angle
                platform_obj["scannerStgs_min_vertical_angle"] = scene.scannerStgs_min_vertical_angle
                platform_obj["scannerStgs_max_vertical_angle"] = scene.scannerStgs_max_vertical_angle
                platform_obj["scannerStgs_scan_freq"] = scene.scannerStgs_scan_freq
                platform_obj["scannerStgs_vertical_res"] = scene.scannerStgs_vertical_res
                platform_obj["scannerStgs_horizontal_res"] = scene.scannerStgs_horizontal_res
                platform_obj["scannerStgs_beam_divergence_angle"] = scene.scannerStgs_beam_divergence_angle

                platform_obj["scannerStgs_name"] = dict_scanners[scene.scannerStgs_name.lower()]
                platform_obj["helios_platform_type"] = dict_platforms[scene.helios_platform_type.lower()]
                # helios_platform_type = platform_obj.name.replace("Platform_", "").split('.')[0]
                # platform_obj["helios_platform_type"] = dict_platforms[helios_platform_type.lower()]
                
            # show_message_box(f"Scanner settings transferred to the folling platforms: {join_selected_platform_objs}.", icon='CHECKMARK')
        except Exception as e:
            show_message_box(str(e), icon='ERROR')



class CreateHeliosScriptOperator(bpy.types.Operator):
    """
    Create a HELIOS++ Python script based on current settings.

    First select all the objects needed in the scene. They will be 
    automatically exported as a single OBJ file and linked to your
    survey file. This operator generates a HELIOS++ survey using
    the settings specified in the Blender UI. The script is saved
    to the HELIOS++ root folder.
    """

    bl_idname = "wm.create_helios_script"
    bl_label = "Create HELIOS++ script"

    def execute(self, context):
        layout = self.layout
        scene = context.scene
        helios_root = context.scene.helios_root

        # Check if path exists
        if not helios_root:
            self.report({'ERROR'}, "No HELIOS++ root folder specified...")
            return {'CANCELLED'}

        # Check if user selected objects for the scene
        selected_objs = context.view_layer.objects.active
        if not selected_objs:
            self.report({'ERROR'}, "No selected objects to export a scene...")
            return {'CANCELLED'}
        
        # Check if there is a platform in the scene
        platform_objects = [obj for obj in context.view_layer.objects if "platform_" in obj.name.lower()]
        if not platform_objects:
            self.report({'ERROR'}, "No platform found in the scene...")
            return {'CANCELLED'}
        
        # Export objects as a single OBJ
        folder = datetime.now().strftime("%Y%m%d_%H%M%S")
        export_dir = os.path.join(bpy.path.abspath(scene.helios_root), f"data/sceneparts/{folder}")
        os.makedirs(export_dir, exist_ok=True)
        scene_obj_path = os.path.join(f"{export_dir}/scene_exported.obj")

        # Create the HELIOS++ script
        now = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        script_path = os.path.join(helios_root, f"run_survey_{now}.py")

        # Change scanner and platform names to their respective module format
        scanners_to_import = []#dict_scanners[scene.scanner_dropdown.lower()]
        platforms_to_import = []#dict_platforms[scene.helios_platform_type.lower()]

        # Check wether if all platforms have the same scanner settings
        different_scannerStgs = False
        platform_objects = [obj for obj in context.view_layer.objects if "platform_" in obj.name.lower()]
        for platform_object in platform_objects:
            scanners_to_import.append(platform_object["scannerStgs_name"])
            platforms_to_import.append(platform_object["helios_platform_type"])

            if not all([
                platform_objects[0]["scannerStgs_head_rotation"] == platform_object["scannerStgs_head_rotation"],
                platform_objects[0]["scannerStgs_rotation_start_angle"] == platform_object["scannerStgs_rotation_start_angle"],
                platform_objects[0]["scannerStgs_rotation_stop_angle"] == platform_object["scannerStgs_rotation_stop_angle"],
                platform_objects[0]["scannerStgs_pulse_freq"] == platform_object["scannerStgs_pulse_freq"],
                platform_objects[0]["scannerStgs_scan_angle"] == platform_object["scannerStgs_scan_angle"],
                platform_objects[0]["scannerStgs_min_vertical_angle"] == platform_object["scannerStgs_min_vertical_angle"],
                platform_objects[0]["scannerStgs_max_vertical_angle"] == platform_object["scannerStgs_max_vertical_angle"],
                platform_objects[0]["scannerStgs_scan_freq"] == platform_object["scannerStgs_scan_freq"],
                platform_objects[0]["scannerStgs_beam_divergence_angle"] == platform_object["scannerStgs_beam_divergence_angle"],
                # platform_objects[0]["scannerStgs_trajectory_time_interval"] == platform_object["scannerStgs_trajectory_time_interval"],
                platform_objects[0]["scannerStgs_vertical_res"] == platform_object["scannerStgs_vertical_res"],
                platform_objects[0]["scannerStgs_horizontal_res"] == platform_object["scannerStgs_horizontal_res"],
            ]):
                different_scannerStgs = True
                self.report({'INFO'}, "Not all platforms have the same scanner settings. The script will use individual settings per platform.")
        
        # Get unique scanner and platform to import
        platforms_to_import = list(set(platforms_to_import))
        scanners_to_import = list(set(scanners_to_import))
        
        try:
            with open(script_path, 'w') as script_file:
                script_file.write("###############################################\n")
                script_file.write("#### Auto-generated HELIOS++ Survey Script ####\n")
                script_file.write("####    from the Blender HELIOS++ Add-On   ####\n")
                script_file.write("####          {}          ####\n".format(now))
                script_file.write("###############################################\n\n")

                # script_file.write("# General imports\n")
                # script_file.write("import sys, os\n")
                # script_file.write("import numpy as np\n\n")

                script_file.write("# Import HELIOS++ modules\n")
                script_file.write("import helios\n")
                script_file.write("from helios.settings import OutputFormat, LogVerbosity\n\n")

                script_file.write("# Add platform and scanner\n")
                if len(platforms_to_import) == 1:
                    script_file.write("from helios.platforms import {}\n".format(platforms_to_import[0]))
                    script_file.write("platform = {}()\n\n".format(platforms_to_import[0]))
                else:
                    self.report({'ERROR'}, "ABORT: Multiple different platform types not supported yet in the script.")
                    return {'CANCELLED'}
                    # join_platforms_to_import = ",\n    ".join(platforms_to_import)
                    # script_file.write("from helios.platforms import (\n")
                    # script_file.write("{}".format(join_platforms_to_import))
                    # script_file.write(")\n\n")

                if len(scanners_to_import) == 1:
                    script_file.write("from helios.scanner import {}\n".format(scanners_to_import[0]))
                    script_file.write("scanner = {}()\n".format(scanners_to_import[0]))
                else:
                    self.report({'ERROR'}, "ABORT: Multiple different scanner types not supported yet in the script.")
                    return {'CANCELLED'}
                    # join_scanners_to_import = ",\n    ".join(scanners_to_import)
                    # script_file.write("from helios.scanner import (\n")
                    # script_file.write("{}".format(join_scanners_to_import))
                    # script_file.write(")\n\n")

                script_file.write("# Import scene\n")
                script_file.write("scene_obj = helios.ScenePart.from_obj('{}')\n".format(scene_obj_path))
                script_file.write("scene = helios.StaticScene(scene_parts=[scene_obj])\n\n")

                # script_file.write("trajectory_settings = helios.platforms.TrajectorySettings(\n")
                # script_file.write("    time_interval={} \n".format(context.scene.trajectory_time_interval))
                # script_file.write(")\n\n")

                # 
                script_file.write("survey = helios.Survey(\n")
                script_file.write("    scanner=scanner,\n")
                script_file.write("    platform=platform,\n")
                script_file.write("    scene=scene\n")
                script_file.write(")\n\n")

                # For each object of type Platform_*, add a leg
                for enum, platform_object in enumerate(platform_objects):
                    if enum == 0 or different_scannerStgs:
                        script_file.write("scanner_settings = helios.ScannerSettings(\n")
                        script_file.write("    pulse_frequency={},\n".format(platform_object["scannerStgs_pulse_freq"]))
                        script_file.write("    scan_frequency={},\n".format(platform_object["scannerStgs_scan_freq"]))
                        script_file.write("    scan_angle={:.3f} * helios.units.deg,\n".format(platform_object["scannerStgs_scan_angle"]))
                        if platform_object["scannerStgs_min_vertical_angle"] != -1:
                            script_file.write("    min_vertical_angle={:.2f} * helios.units.deg,\n".format(platform_object["scannerStgs_min_vertical_angle"]))
                        if platform_object["scannerStgs_max_vertical_angle"] != -1:
                            script_file.write("    max_vertical_angle={:.2f} * helios.units.deg,\n".format(platform_object["scannerStgs_max_vertical_angle"]))
                        script_file.write("    head_rotation={:.3f},    # °/s\n".format(platform_object["scannerStgs_head_rotation"]))
                        script_file.write("    rotation_start_angle={:.2f} * helios.units.deg,\n".format(platform_object["scannerStgs_rotation_start_angle"]))
                        script_file.write("    rotation_stop_angle={:.2f} * helios.units.deg,\n".format(platform_object["scannerStgs_rotation_stop_angle"]))
                        script_file.write("    beam_divergence_angle={:.5f} * helios.units.rad\n".format(platform_object["scannerStgs_beam_divergence_angle"]))
                        script_file.write(")\n\n")

                    script_file.write("# Leg for platform '{}'\n".format(platform_object.name))
                    script_file.write("survey.add_leg(\n")
                    script_file.write("    scanner_settings=scanner_settings,\n")
                    script_file.write("    x={},\n".format(platform_object.location.x))
                    script_file.write("    y={},\n".format(platform_object.location.y))
                    script_file.write("    z={}\n".format(platform_object.location.z))
                    script_file.write(")\n\n")

                script_file.write("survey.run(\n")
                script_file.write("    verbosity=LogVerbosity.{},\n".format(scene.verbosity_dropdown))
                script_file.write("    format=OutputFormat.{}\n".format(scene.format_dropdown))
                script_file.write(")\n\n")

            self.report({'INFO'}, f"HELIOS++ script created at: {script_path}")

            if int(bpy.app.version_string[0]) > 3:
                bpy.ops.wm.obj_export(filepath=scene_obj_path, export_selected_objects=True, up_axis='Z')
            else:
                bpy.ops.export_scene.obj(filepath=scene_obj_path, use_selection=True, axis_up='Z')
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
