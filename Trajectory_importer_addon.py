bl_info = {
    "name": "Trajectory Importer",
    "author": "William Albert",
    "version": (0, 1),
    "blender": (4, 4, 0),
    "location": "View3D > Sidebar > HELIOS++",
    "description": "Import and animate a trajectory from a file",
    "category": "Animation",
}

import numpy as np
import bpy
import csv
import math
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Euler


class ImportTrajectoryOperator(bpy.types.Operator, ImportHelper):
    bl_idname = "import_anim.trajectory"
    bl_label = "Import Trajectory"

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

                        # roll_prev = roll
                        # pitch_prev = pitch
                        # yaw_prev = yaw
                        # x_prev = x
                        # y_prev = y
                        # z_prev = z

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


class TrajectoryPanel(bpy.types.Panel):
    bl_label = "Trajectory"
    bl_idname = "VIEW3D_PT_trajectory"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "HELIOS++"

    def draw(self, context):
        layout = self.layout
        layout.operator(ImportTrajectoryOperator.bl_idname, text="Import Trajectory")


def register():
    bpy.utils.register_class(ImportTrajectoryOperator)
    bpy.utils.register_class(TrajectoryPanel)


def unregister():
    bpy.utils.unregister_class(ImportTrajectoryOperator)
    bpy.utils.unregister_class(TrajectoryPanel)


if __name__ == "__main__":
    register()