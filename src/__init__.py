import xml.etree.ElementTree as ET
import os
import bpy
from bpy.props import StringProperty

from .operators import *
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

    scene.scanner_dropdown = bpy.props.EnumProperty(
        name="Predefined Scanners",
        description="Select a predefined scanner from the XML",
        items=get_scanner_items
    )

    scene.verbosity_dropdown = bpy.props.EnumProperty(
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
    scene.format_dropdown = bpy.props.EnumProperty(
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
