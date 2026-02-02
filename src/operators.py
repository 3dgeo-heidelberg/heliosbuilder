import xml.etree.ElementTree as ET
import os
import bpy
import csv
import math
from datetime import datetime
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Euler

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
    Import a HELIOS++ scene from an XML file.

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
            case 'CAR':
                platform_path = os.path.join(platforms_folder, "platform_car.obj")
            case 'QUADCOPTER':
                platform_path = os.path.join(platforms_folder, "platform_quadcopter.obj")
            case 'AIRCRAFT':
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
            x = context.scene.tripod_x
            y = context.scene.tripod_y
            z = context.scene.tripod_z
            obj.location = (x, y, z)
            self.report({'INFO'}, f"Tripod positioned at ({x:.2f}, {y:.2f}, {z:.2f}).")
            ScannerSettingsToPlatformOperator.execute(self, context)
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

class ConfirmPlatformPosOperator(bpy.types.Operator):
    """
    Confirm and set the position of a tripod platform in the scene.
    This operator updates the tripod position properties in the scene
    based on the currently selected object's location.
    """

    bl_idname = "wm.confirm_platform_position"
    bl_label = "Confirm Tripod Position"

    def execute(self, context):
        platform_type = context.scene.helios_platform_type
        
        if platform_type != 'TRIPOD':
            self.report({'ERROR'}, "Platform type is not TRIPOD.")
            return {'CANCELLED'}
        
        # Get the selected platform object
        selected_obj = context.view_layer.objects.active
        if selected_obj is None:
            self.report({'ERROR'}, "Select a tripod platform first.")
            return {'CANCELLED'}
        
        if "Platform_Tripod" not in selected_obj.name:
            self.report({'ERROR'}, "The selected platform is not a tripod.")
            return {'CANCELLED'}
        
        # Update position
        context.scene.tripod_x = selected_obj.location.x
        context.scene.tripod_y = selected_obj.location.y
        context.scene.tripod_z = selected_obj.location.z
        
        self.report({'INFO'}, f"Tripod position confirmed to ({context.scene.tripod_x:.2f}, {context.scene.tripod_y:.2f}, {context.scene.tripod_z:.2f}).")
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
        # Get the selected platform object
        platform_obj = context.view_layer.objects.active
        print(platform_obj)
        
        if not platform_obj or "Platform_" not in platform_obj.name:
            def draw_error(self, context):
                self.layout.label(text="No platform currently selected.")
            # Trigger the popup
            context.window_manager.popup_menu(draw_error, title="HELIOS++ Extension Suite", icon='ERROR')
            return
            # self.report({'ERROR'}, f"No platform currently selected.")
            # return {'CANCELLED'}
        
        try:
            # Update custom properties
            platform_obj["head_rotation"] = scene.head_rotation
            platform_obj["rotation_start_angle"] = scene.rotation_start_angle
            platform_obj["rotation_stop_angle"] = scene.rotation_stop_angle
            platform_obj["pulse_frequency"] = scene.pulse_freq
            platform_obj["scan_angle"] = scene.scan_angle
            platform_obj["min_vertical_angle"] = scene.min_vertical_angle
            platform_obj["max_vertical_angle"] = scene.max_vertical_angle
            platform_obj["scan_frequency"] = scene.scan_freq
            platform_obj["vertical_resolution"] = scene.vertical_res
            platform_obj["horizontal_resolution"] = scene.horizontal_res

            platform_obj["scanner"] = dict_scanners[scene.scanner_dropdown.lower()]
            helios_platform_type = platform_obj.name.replace("Platform_", "").split('.')[0]
            platform_obj["helios_platform_type"] = dict_platforms[helios_platform_type.lower()]
            
            self.report({'INFO'}, f"Scanner settings transferred to '{platform_obj.name}'.")
        except Exception as e:
            pass#self.report({'ERROR'}, str(e))

class CreateHeliosScriptOperator(bpy.types.Operator):
    """
    Create a HELIOS++ Python script based on current settings.

    This operator generates a Python script that configures and runs
    a HELIOS++ survey using the settings specified in the Blender UI.
    The script is saved to the HELIOS++ root folder.
    """

    bl_idname = "wm.create_helios_script"
    bl_label = "Create HELIOS++ script"

    def execute(self, context):
        layout = self.layout
        scene = context.scene
        helios_root = context.scene.helios_root

        # Check if path exists
        if not helios_root or not os.path.exists(helios_root):
            return [('NONE', "Select Root First", "")]

        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}

        # Check if user selected objects
        selected_objs = context.view_layer.objects.active
        if not selected_objs:
            self.report({'ERROR'}, "First select the objects of the scene to export...")
            return {'CANCELLED'}
        
        # Export objects as a single OBJ
        folder = datetime.now().strftime("%Y%m%d_%H%M%S")
        export_dir = os.path.join(bpy.path.abspath(scene.helios_root), f"data/sceneparts/{folder}")
        os.makedirs(export_dir, exist_ok=True)
        scene_obj_path = os.path.join(f"{export_dir}/scene_exported.obj")

        if int(bpy.app.version_string[0]) > 3:
            bpy.ops.wm.obj_export(filepath=scene_obj_path, export_selected_objects=True, up_axis='Z')
        else:
            bpy.ops.export_scene.obj(filepath=scene_obj_path, use_selection=True, axis_up='Z')


        now = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        script_path = os.path.join(helios_root, f"run_survey_{now}.py")

        # Translate scene.scanner_dropdown.lower() to the scanners module format
        scanner_to_import = dict_scanners[scene.scanner_dropdown.lower()]
        platform_to_import = dict_platforms[scene.helios_platform_type.lower()]
        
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
                script_file.write("from helios.scanner import {}\n".format(scanner_to_import))
                script_file.write("from helios.platforms import {}\n\n".format(platform_to_import))

                script_file.write("scanner = {}()\n".format(scanner_to_import))
                script_file.write("platform = {}()\n\n".format(platform_to_import))

                script_file.write("scanner_settings = helios.ScannerSettings(\n")
                script_file.write("    pulse_frequency={},\n".format(scene.pulse_freq))
                script_file.write("    scan_frequency={},\n".format(scene.scan_freq))
                script_file.write("    scan_angle={} * helios.units.deg,\n".format(scene.scan_angle))
                if scene.min_vertical_angle != -1:
                    script_file.write("    min_vertical_angle={} * helios.units.deg,\n".format(scene.min_vertical_angle))
                if scene.max_vertical_angle != -1:
                    script_file.write("    max_vertical_angle={} * helios.units.deg,\n".format(scene.max_vertical_angle))
                script_file.write("    head_rotation={},    # °/s\n".format(scene.head_rotation))
                script_file.write("    rotation_start_angle={} * helios.units.deg,\n".format(scene.rotation_start_angle))
                script_file.write("    rotation_stop_angle={} * helios.units.deg\n".format(scene.rotation_stop_angle))
                script_file.write(")\n\n")

                script_file.write("# Import scene\n")
                script_file.write("scene_obj = helios.ScenePart.from_obj('{}')\n".format(scene_obj_path))
                script_file.write("scene = helios.StaticScene(scene_parts=[scene_obj])\n\n")

                # script_file.write("trajectory_settings = helios.platforms.TrajectorySettings(\n")
                # script_file.write("    time_interval={} \n".format(context.scene.trajectory_time_interval))
                # script_file.write(")\n\n")

                script_file.write("survey = helios.Survey(\n")
                script_file.write("    scanner=scanner,\n")
                script_file.write("    platform=platform,\n")
                script_file.write("    scene=scene\n")
                script_file.write(")\n\n")

                script_file.write("survey.add_leg(\n")
                script_file.write("    scanner_settings=scanner_settings,\n")
                script_file.write("    x={},\n".format(scene.tripod_x))
                script_file.write("    y={},\n".format(scene.tripod_y))
                script_file.write("    z={}\n".format(scene.tripod_z))
                script_file.write(")\n\n")

                script_file.write("survey.run(\n")
                script_file.write("    verbosity=LogVerbosity.{},\n".format(scene.verbosity_dropdown))
                script_file.write("    format=OutputFormat.{}\n".format(scene.format_dropdown))
                script_file.write(")\n\n")

            self.report({'INFO'}, f"HELIOS++ script created at: {script_path}")
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
