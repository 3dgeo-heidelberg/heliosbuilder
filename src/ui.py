import bpy
from .operators import *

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
        
        split = layout.split(factor=0.35)
        split.label(text="Platform type:")
        split.prop(scene, "helios_platform_type", text="")

        if scene.helios_platform_type == "TRIPOD":
            # add x,y,z entry fields for tripod position
            row = layout.row(align=True)
            row.prop(scene, "tripod_x", text="X")
            row.prop(scene, "tripod_y", text="Y")
            row.prop(scene, "tripod_z", text="Z")

            # Just a button to execute the tripod positioning without file import
            split = layout.split()
            split.operator(ConfirmPlatformPosOperator.bl_idname, text="Confirm position")
            split.operator(ImportPlatformOperator.bl_idname, text="Add tripod")
        else:
            layout.operator(ImportPlatformOperator.bl_idname, text="Import trajectory")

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
        
        split = layout.split(factor=0.35)
        split.label(text="Output Format:")
        split.prop(scene, "format_dropdown", text="")

        split = layout.split(factor=0.35)
        split.label(text="Log Verbosity:")
        split.prop(scene, "verbosity_dropdown", text="")
