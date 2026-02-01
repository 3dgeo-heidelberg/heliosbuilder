import xml.etree.ElementTree as ET
import os
import bpy
from bpy.props import StringProperty, EnumProperty, IntProperty, FloatProperty
from bpy.utils import register_class, unregister_class

from .operators import *
from .utils import *
from .ui import *

bl_info = {
    "name": "HELIOS++ Add-On",
    "author": "William Albert",
    "version": (0, 1),
    "blender": (4, 4, 0),
    "location": "Layout > 3D Viewport > Sidebar > HELIOS++",
    "description": "Import and animate a scanner platform from a trajectory file",
    "category": "Animation",
}

def register():
    scene = bpy.types.Scene
    scene.helios_root = StringProperty(
        name="HELIOS++ root folder",
        description="Root folder",
        subtype='DIR_PATH',
        default=""
    )

    scene.helios_trajectory_type = EnumProperty(
        name="Trajectory type",
        description="Type of platform to import",
        items=get_platform_items
    )
    
    scene.scanner_dropdown = EnumProperty(
        name="Predefined Scanners",
        description="Select a predefined scanner from the XML",
        items=get_scanner_items
    )

    scene.verbosity_dropdown = EnumProperty(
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
    scene.format_dropdown = EnumProperty(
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

    # Operator registration
    register_class(ImportHeliosRootFolder)
    register_class(ImportSceneOperator)
    register_class(ImportTrajectoryOperator)
    # Main panel registration
    register_class(HELIOSPanel)
    # Sub panel registration
    register_class(HELIOS_Scene_SubPanel)
    register_class(HELIOS_Platform_SubPanel)
    register_class(HELIOS_Scanner_SubPanel)
    register_class(HELIOS_Survey_SubPanel)
    register_class(CreateHeliosScriptOperator)

    scene.head_rotation = IntProperty(name="Head Rotation", default=0)
    scene.rotation_start_angle = IntProperty(name="Rotation Start Angle", default=0)
    scene.rotation_stop_angle = IntProperty(name="Rotation Stop Angle", default=0)
    scene.pulse_freq = IntProperty(name="Pulse Frequency", default=300000)
    scene.scan_angle = FloatProperty(name="Scan Angle", default=0.349066)
    scene.min_vertical_angle = FloatProperty(name="Min Vertical Angle", default=-1, min=-1, description="Set to -1 for NaN")
    scene.max_vertical_angle = FloatProperty(name="Max Vertical Angle", default=-1, min=-1, description="Set to -1 for NaN")
    scene.scan_freq = FloatProperty(name="Scan Frequency", default=200.0)
    scene.beam_divergence_angle = FloatProperty(name="Beam Divergence Angle", default=0.003)
    scene.trajectory_time_interval = FloatProperty(name="Trajectory Time Interval", default=0.01)
    scene.vertical_res = FloatProperty(name="Vertical Resolution", default=0.0)
    scene.horizontal_res = FloatProperty(name="Horizontal Resolution", default=0.0)

def unregister():
    del bpy.types.Scene.helios_root
    del bpy.types.Scene.helios_trajectory_type
    del bpy.types.Scene.scanner_dropdown
    del bpy.types.Scene.verbosity_dropdown
    del bpy.types.Scene.format_dropdown
    unregister_class(ImportHeliosRootFolder)
    unregister_class(ImportTrajectoryOperator)
    unregister_class(ImportSceneOperator)
    unregister_class(HELIOSPanel)
    unregister_class(HELIOS_Scene_SubPanel)
    unregister_class(HELIOS_Platform_SubPanel)
    unregister_class(HELIOS_Scanner_SubPanel)
    unregister_class(HELIOS_Survey_SubPanel)
    unregister_class(CreateHeliosScriptOperator)