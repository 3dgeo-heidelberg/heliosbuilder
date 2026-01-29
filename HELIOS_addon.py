bl_info = {
    "name": "HELIOS++ Add-On",
    "author": "William Albert",
    "version": (0, 1),
    "blender": (4, 4, 0),
    "location": "Layout > 3D Viewport > Sidebar > HELIOS++",
    "description": "Import and animate a scanner platform from a trajectory file",
    "category": "Animation",
}

import xml.etree.ElementTree as ET
import os
import bpy
import csv
import math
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
    corresponding platform model (car, drone, or airplane), and creates
    keyframed animation for its position and orientation in Blender.
    """
    bl_idname = "import_anim.trajectory"
    bl_label = "Import trajectory"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".trj"
    filter_glob: StringProperty(default="*.trj", options={'HIDDEN'})

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "trajectory_type", expand=True)


    def execute(self, context):
        trajectory_type = context.scene.helios_trajectory_type
        
        helios_root = context.scene.helios_root
        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}
        
        platforms_folder = os.path.join(helios_root, "python/pyhelios/data/platforms/")

        # Get the file path of the choosen platform
        match trajectory_type:
            case 'CAR':
                platform_path = os.path.join(platforms_folder, "car.obj")
            case 'DRONE':
                platform_path = os.path.join(platforms_folder, "quadcopter.obj")
            case 'AIRPLANE':
                platform_path = os.path.join(platforms_folder, "airplane.obj")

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
            obj = bpy.ops.wm.obj_import(filepath=platform_path)
        else:
            obj = bpy.ops.import_scene.obj(filepath=platform_path)

        imported_objs = [obj for obj in context.selected_objects]
        if not imported_objs:
            self.report({'ERROR'}, "No object imported.")
            return {'CANCELLED'}
        obj = imported_objs[0]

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

    def draw(self, context):
        layout = self.layout
        layout.label(text="HELIOS++ root folder")
        layout.operator(ImportHeliosRootFolder.bl_idname, text="Select folder")
        layout.separator()
        layout.label(text="Scene import")
        layout.operator(ImportSceneOperator.bl_idname, text="From XML")
        layout.separator()
        layout.label(text="Trajectory")
        layout.prop(context.scene, "helios_trajectory_type", expand=True)

        layout.operator(ImportTrajectoryOperator.bl_idname, text="Import trajectory")


def register():
    bpy.types.Scene.helios_root = StringProperty(
        name="HELIOS++ root rolder",
        description="Root folder",
        subtype='DIR_PATH',
        default=""
    )
    bpy.utils.register_class(ImportHeliosRootFolder)
    bpy.utils.register_class(ImportSceneOperator)

    bpy.types.Scene.helios_trajectory_type = bpy.props.EnumProperty(
        name="Trajectory type",
        description="Type of platform to import with the trajectory",
        items=[
            ('CAR', "Car", "Trajectory is for a car"),
            ('DRONE', "Drone", "Trajectory is for a drone"),
            ('AIRPLANE', "Airplane", "Trajectory is for an airplane"),
        ],
        default='CAR'
    )

    bpy.utils.register_class(ImportTrajectoryOperator)
    bpy.types.Scene.checkbox_save = bpy.props.BoolProperty(
        name="Checkbox",
        default=False
    )
    bpy.utils.register_class(HELIOSPanel)

def unregister():
    del bpy.types.Scene.helios_root
    del bpy.types.Scene.helios_trajectory_type
    del bpy.types.Scene.checkbox_save
    bpy.utils.unregister_class(ImportHeliosRootFolder)
    bpy.utils.unregister_class(ImportTrajectoryOperator)
    bpy.utils.unregister_class(ImportSceneOperator)
    bpy.utils.unregister_class(HELIOSPanel)


if __name__ == "__main__":
    register()