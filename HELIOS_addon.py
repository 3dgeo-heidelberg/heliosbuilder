bl_info = {
    "name": "HELIOS++ Add-On",
    "author": "William Albert",
    "version": (0, 1),
    "blender": (4, 4, 0),
    "location": "Layout > 3D Viewport > Sidebar > HELIOS++",
    "description": "Import and animate a scanner platform from a trajectory file",
    "category": "Animation",
}

dict_scanners = {
    "leica_als50": "leica_als50",
    "leica_als50-ii": "leica_als50_ii",
    "optech_2033": "optech_2033",
    "optech_3100": "optech_3100",
    "optech_galaxy": "optech_galaxy",
    "riegl_lms-q560": "riegl_lms_q560",
    "riegl_lms-q780": "riegl_lms_q780",
    "riegl_vq_780i": "riegl_vq_780i",
    "riegl_vux-1uav": "riegl_vux_1uav",
    "riegl_vux-1uav22": "riegl_vux_1uav22",
    "riegl_vux-1ha22": "riegl_vux_1ha22",
    "riegl_vq-880g": "riegl_vq_880g",
    "riegl_vq-1560i": "riegl_vq_1560i",
    "livox_mid-70": "livox_mid70",
    "livox-mid-100": "livox_mid100",
    "livox-mid-100a": "livox_mid100a",
    "livox-mid-100b": "livox_mid100b",
    "livox-mid-100c": "livox_mid100c",
    "riegl_vz400":"riegl_vz_400",
    "riegl_vz1000":"riegl_vz_1000",
    "riegl_vq450":"riegl_vq_450",
    "livox_mid70_tls":"livox_mid70_tls",
    "vlp16":"vlp16",
    "velodyne_hdl-64e":"velodyne_hdl_64e",
    "tractorscanner":"tractor_scanner",
    "panoscanner":"pano_scanner",
}

dict_platforms = {
    "sr22":"sr22",
    "quadcopter":"quadcopter",
    "copter_linearpath":"copter_linearpath",
    "tractor":"tractor",
    "tractor_leftside":"tractor_leftside",
    "vehicle_linearpath":"vehicle_linearpath",
    "vmx-450-car-left":"vmx_450_car_left",
    "vmx-450-car-right":"vmx_450_car_right",
    "vmq-1ha-car-0":"vmq_1ha_car",
    "simple_linearpath": "simple_linearpath",
    "tripod": "tripod"
}








import xml.etree.ElementTree as ET
import os
import bpy
import csv
import math
from datetime import datetime
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Euler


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
        
class ImportTrajectoryOperator(bpy.types.Operator, ImportHelper):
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
        if context.scene.helios_trajectory_type == 'TRIPOD':
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "trajectory_type", expand=True)

    def execute(self, context):
        trajectory_type = context.scene.helios_trajectory_type
        
        helios_root = context.scene.helios_root
        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}
        
        platforms_folder = os.path.join(helios_root, "platforms_obj/")

        # Get the file path of the choosen platform
        match trajectory_type:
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

        if trajectory_type == 'TRIPOD':
            # For tripod, set position directly from user input
            x = context.scene.tripod_x
            y = context.scene.tripod_y
            z = context.scene.tripod_z
            obj.location = (x, y, z)
            self.report({'INFO'}, f"Tripod positioned at ({x}, {y}, {z}).")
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

class HELIOS_Scene_SubPanel(bpy.types.Panel):
    bl_label = "Scene Import"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Scene"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        layout = self.layout
        layout.operator(ImportSceneOperator.bl_idname, text="Import HELIOS++ Scene from XML")

    # def execute(self, context):
    #     layout = self.layout
    #     scene = context.scene
    #     # Select all objects in the scene except cameras, lights, and the HELIOS platform
    #     for obj in context.scene.objects:
    #         if obj.type in {'CAMERA', 'LIGHT', 'SUN'}:
    #             obj.select_set(False)
    #             continue
    #         patterns = ["platform_tripod", "platform_car", "platform_quadcopter", "platform_aircraft"]
    #         if any(p in obj.name for p in patterns):
    #             obj.select_set(False)
    #             continue
    #         obj.select_set(True)
        

    #     # Export objects as a single OBJ
    #     folder = datetime.now().strftime("%Y%m%d_%H%M%S")
    #     export_dir = os.path.join(bpy.path.abspath(scene.helios_root), f"data/sceneparts/{folder}")
    #     os.makedirs(export_dir, exist_ok=True)
    #     scene_obj_path = os.path.join(f"{export_dir}/scene_exported.obj")
    #     layout.operator(scene_obj_path, text="Export Selected as OBJ").use_selection = True


class HELIOS_Platform_SubPanel(bpy.types.Panel):
    bl_label = "Platform Configuration"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Platform"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        layout.prop(scene, "helios_trajectory_type", expand=True)

        if scene.helios_trajectory_type == "TRIPOD":
            # add x,y,z entry fields for tripod position
            row = layout.row(align=True)
            row.prop(scene, "tripod_x", text="X")
            row.prop(scene, "tripod_y", text="Y")
            row.prop(scene, "tripod_z", text="Z")
            # Just a button to execute the tripod positioning without file import
            layout.operator(ImportTrajectoryOperator.bl_idname, text="Set tripod position")
        else:
            layout.operator(ImportTrajectoryOperator.bl_idname, text="Import trajectory")

class HELIOS_Scanner_SubPanel(bpy.types.Panel):
    bl_label = "Scanner Configuration"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Scanner"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        layout.prop(scene, "scanner_dropdown", text="Scanners")

        # Use a column for a vertical list
        col = layout.column(align=True)
        
        # Rotation Settings Group
        col.label(text="Rotation & Angles:")
        col.prop(scene, "head_rotation", text="Head Rotation (°/s)")
        row = col.row(align=True)
        row.prop(scene, "rotation_start_angle", text="Start (°)")
        row.prop(scene, "rotation_stop_angle", text="Stop (°)")
        
        col.separator()
        
        # Laser Settings Group
        col.label(text="Laser Properties:")
        col.prop(scene, "pulse_freq", text="Pulse Freq (Hz)")
        col.prop(scene, "scan_angle", text="Scan Angle (°)")
        col.prop(scene, "min_vertical_angle", text="Min Vertical Angle (°)")
        col.prop(scene, "max_vertical_angle", text="Max Vertical Angle (°)")
        
        # Frequency and Resolution
        col.separator()
        col.prop(scene, "scan_freq", text="Scan Freq (Hz)")
        
        row = col.row(align=True)
        row.prop(scene, "vertical_res", text="V-Res (°)")
        row.prop(scene, "horizontal_res", text="H-Res (°)")

class HELIOS_Survey_SubPanel(bpy.types.Panel):
    bl_label = "Survey Configuration"  # This text appears next to the arrow
    bl_idname = "VIEW3D_PT_HELIOS_Survey"
    bl_parent_id = "VIEW3D_PT_HELIOS"    # This creates the arrow link
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_options = {'DEFAULT_CLOSED'}     # The arrow starts closed

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        layout.prop(scene, "format_dropdown", text="Output Format")
        layout.prop(scene, "verbosity_dropdown", text="Log Verbosity")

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
        


        # Select all objects in the scene except cameras, lights, and the HELIOS platform
        for obj in context.scene.objects:
            if obj.type in {'CAMERA', 'LIGHT', 'SUN'}:
                obj.select_set(False)
                continue
            # TODO: Must make be instead ["platform_tripod", "platform_car", "platform_quadcopter", "platform_aircraft"]
            patterns = ["Tripod", "Car", "Quadcopter", "Aircraft"]
            if any(p in obj.name for p in patterns):
                obj.select_set(False)
                continue
            obj.select_set(True)
        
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
        platform_to_import = dict_platforms[scene.helios_trajectory_type.lower()]
        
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
        
class HELIOSPanel(bpy.types.Panel):
    """
    HELIOS++ Add-On UI Panel.

    This panel provides the user interface in the 3D Viewport Sidebar for
    selecting the HELIOS++ root folder, importing scenes, and importing
    and animating trajectories.
    """
    bl_label = "HELIOS++"
    bl_idname = "VIEW3D_PT_HELIOS"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "HELIOS++"
    bpy.types.Scene.tripod_x = bpy.props.FloatProperty(name="Tripod X", default=0.0)
    bpy.types.Scene.tripod_y = bpy.props.FloatProperty(name="Tripod Y", default=0.0)
    bpy.types.Scene.tripod_z = bpy.props.FloatProperty(name="Tripod Z", default=0.0)

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        layout.label(text="HELIOS++ root folder")
        layout.operator(ImportHeliosRootFolder.bl_idname, text="Select folder", icon='FILE_FOLDER')
        
        layout.label(text="Scene import")
        layout.operator(ImportSceneOperator.bl_idname, text="From XML", icon='FILE_FOLDER')
        
        layout.operator(CreateHeliosScriptOperator.bl_idname, text="Create HELIOS++ Script", icon='FILE_SCRIPT')
        

def register():
    scene = bpy.types.Scene
    scene.helios_root = StringProperty(
        name="HELIOS++ root folder",
        description="Root folder",
        subtype='DIR_PATH',
        default=""
    )
    bpy.utils.register_class(ImportHeliosRootFolder)
    bpy.utils.register_class(ImportSceneOperator)

    scene.helios_trajectory_type = bpy.props.EnumProperty(
        name="Trajectory type",
        description="Type of platform to import",
        items=[
            ('TRIPOD', "Tripod", "Position for a tripod"),
            ('CAR', "Car", "Trajectory is for a car"),
            ('QUADCOPTER', "Quadcopter", "Trajectory is for a quadcopter"),
            ('AIRCRAFT', "Aircraft", "Trajectory is for an aircraft"),
        ],
        default='TRIPOD'
    )

    bpy.utils.register_class(ImportTrajectoryOperator)

    bpy.types.Scene.scanner_dropdown = bpy.props.EnumProperty(
        name="Predefined Scanners",
        description="Select a predefined scanner from the XML",
        items=get_scanner_items
    )

    bpy.types.Scene.verbosity_dropdown = bpy.props.EnumProperty(
        name="Log Verbosity",
        description="Select the log verbosity level",
        items=[
            ('SILENT', "Silent", "Nothing will be reported"),
            ('QUIET', "Quiet", "Only errors will be reported"),
            ('TIME', "Time", "Time and errors will be reported"),
            ('DEFAULT', "Default", "Errors, information and warnings will be reported"),
            ('VERBOSE', "Verbose", "Everything will be reported")
        ],
        default='DEFAULT'
    )
    bpy.types.Scene.format_dropdown = bpy.props.EnumProperty(
        name="Output Format",
        description="Select the output format",
        items=[
            ('LAS', "LAS", "LAS format"),
            ('LAZ', "LAZ", "LAZ format"),
            ('XYZ', "XYZ", "XYZ format"),
            ('NPY', "NPY", "NumPy format"),
            ('LASPY', "LASPy", "LASPy format")
        ],
        default='LAZ'
    )

    # Main panel registration
    bpy.utils.register_class(HELIOSPanel)
    # Sub panel registration
    bpy.utils.register_class(HELIOS_Scene_SubPanel)
    bpy.utils.register_class(HELIOS_Platform_SubPanel)
    bpy.utils.register_class(HELIOS_Scanner_SubPanel)
    bpy.utils.register_class(HELIOS_Survey_SubPanel)
    bpy.utils.register_class(CreateHeliosScriptOperator)

    scene.head_rotation = bpy.props.IntProperty(name="Head Rotation", default=0)
    scene.rotation_start_angle = bpy.props.IntProperty(name="Rotation Start Angle", default=0)
    scene.rotation_stop_angle = bpy.props.IntProperty(name="Rotation Stop Angle", default=0)
    scene.pulse_freq = bpy.props.IntProperty(name="Pulse Frequency", default=300000)
    scene.scan_angle = bpy.props.FloatProperty(name="Scan Angle", default=0.349066)
    scene.min_vertical_angle = bpy.props.FloatProperty(name="Min Vertical Angle", default=-1, min=-1, description="Set to -1 for NaN")
    scene.max_vertical_angle = bpy.props.FloatProperty(name="Max Vertical Angle", default=-1, min=-1, description="Set to -1 for NaN")
    scene.scan_freq = bpy.props.FloatProperty(name="Scan Frequency", default=200.0)
    scene.beam_divergence_angle = bpy.props.FloatProperty(name="Beam Divergence Angle", default=0.003)
    scene.trajectory_time_interval = bpy.props.FloatProperty(name="Trajectory Time Interval", default=0.01)
    scene.vertical_res = bpy.props.FloatProperty(name="Vertical Resolution", default=0.0)
    scene.horizontal_res = bpy.props.FloatProperty(name="Horizontal Resolution", default=0.0)


def unregister():
    del bpy.types.Scene.helios_root
    del bpy.types.Scene.helios_trajectory_type
    del bpy.types.Scene.scanner_dropdown
    del bpy.types.Scene.verbosity_dropdown
    del bpy.types.Scene.format_dropdown
    bpy.utils.unregister_class(ImportHeliosRootFolder)
    bpy.utils.unregister_class(ImportTrajectoryOperator)
    bpy.utils.unregister_class(ImportSceneOperator)
    bpy.utils.unregister_class(HELIOSPanel)
    bpy.utils.unregister_class(HELIOS_Scene_SubPanel)
    bpy.utils.unregister_class(HELIOS_Platform_SubPanel)
    bpy.utils.unregister_class(HELIOS_Scanner_SubPanel)
    bpy.utils.unregister_class(HELIOS_Survey_SubPanel)
    bpy.utils.unregister_class(CreateHeliosScriptOperator)


def get_scanner_items(self, context):
    """Callback to dynamically populate the scanner dropdown."""
    items = []
    root_path = context.scene.helios_root
    traj_type = context.scene.helios_trajectory_type
    
    # Check if path exists
    if not root_path or not os.path.exists(root_path):
        return [('NONE', "Select Root First", "")]

    # Construct the path to the XML
    if traj_type == 'TRIPOD' or traj_type == 'CAR':
        path_to_scanners = os.path.join(bpy.path.abspath(root_path), "python/helios/data/scanners_tls.xml")
    elif traj_type == 'QUADCOPTER' or traj_type == 'AIRCRAFT':
        path_to_scanners = os.path.join(bpy.path.abspath(root_path), "python/helios/data/scanners_als.xml")
    
    if os.path.exists(path_to_scanners):
        try:
            tree = ET.parse(path_to_scanners)
            xml_root = tree.getroot()
            for scanner in xml_root.findall("scanner"):
                s_id = scanner.get("id")
                if s_id:
                    # Format: (identifier, display name, description)
                    items.append((s_id.upper().replace(" ", "_"), s_id, ""))
        except Exception as e:
            print(f"Error parsing XML: {e}")
            
    if not items:
        items = [('NONE', "No Scanners Found", "")]
        
    return items


if __name__ == "__main__":
    register()