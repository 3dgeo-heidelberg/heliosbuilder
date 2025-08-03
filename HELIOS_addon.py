bl_info = {
    "name": "Trajectory Importer",
    "author": "William Albert",
    "version": (0, 1),
    "blender": (4, 4, 0),
    "location": "Layout > 3D Viewport > Sidebar > HELIOS++",
    "description": "Import and animate a trajectory from a file",
    "category": "Animation",
}

import xml.etree.ElementTree as ET
import os
import numpy as np
import bpy
import csv
import math
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Euler



class ImportHeliosRootFolder(bpy.types.Operator, ImportHelper):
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
    bl_idname = "import_anim.trajectory"
    bl_label = "Import trajectory"

    filename_ext = ".trj"
    filter_glob: StringProperty(default="*.trj;*.txt;*.csv", options={'HIDDEN'})

    def execute(self, context):
        obj = context.active_object
        if not obj:
            self.report({'ERROR'}, "Select an object to animate")
            return {'CANCELLED'}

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

            self.report({'INFO'}, "Trajectory imported and animation created.")
            return {'FINISHED'}

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}


class HELIOSPanel(bpy.types.Panel):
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
        layout.label(text="Scene Import")
        layout.operator(ImportSceneOperator.bl_idname, text="Import Scene")
        layout.separator()
        layout.label(text="Trajectory Import")
        layout.operator(ImportTrajectoryOperator.bl_idname, text="Import Trajectory")

    

def register():
    bpy.types.Scene.helios_root = StringProperty(
        name="HELIOS++ root rolder",
        description="Root folder",
        subtype='DIR_PATH',
        default=""
    )
    bpy.utils.register_class(ImportHeliosRootFolder)
    bpy.utils.register_class(ImportTrajectoryOperator)
    bpy.utils.register_class(ImportSceneOperator)
    bpy.utils.register_class(HELIOSPanel)

def unregister():
    del bpy.types.Scene.helios_root
    bpy.utils.unregister_class(ImportHeliosRootFolder)
    bpy.utils.unregister_class(ImportTrajectoryOperator)
    bpy.utils.unregister_class(ImportSceneOperator)
    bpy.utils.unregister_class(HELIOSPanel)


if __name__ == "__main__":
    register()