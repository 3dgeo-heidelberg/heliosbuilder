import bpy
from bpy.props import StringProperty, EnumProperty, IntProperty, FloatProperty, CollectionProperty, BoolProperty
from bpy.utils import register_class, unregister_class

from .operators import *
from .utils import *
from .ui import *

bl_info = {
    "name": "HELIOS++ for Blender",
    "author": "William Albert",
    "version": (0, 0, 1),
    "blender": (5, 0, 0),
    "location": "Layout > 3D Viewport > Sidebar > HELIOS++",
    "description": "The scene composition module for the HELIOS++ Extension Suite",
    "category": "Science",
}

def register():
    scene = bpy.types.Scene

    # Operator registration
    register_class(ImportHeliosRootFolder)
    register_class(ImportSceneOperator)
    register_class(ImportPlatformOperator)
    register_class(ScannerSettingsToPlatformOperator)
    register_class(SetRotationAnglesFromSelectionOperator)
    # Main panel registration
    register_class(HELIOSPanel)
    # Sub panel registration
    register_class(HELIOS_Scene_SubPanel)
    register_class(HELIOS_Scanner_SubPanel)
    register_class(HELIOS_Platform_SubPanel)
    register_class(HELIOS_Survey_SubPanel)
    register_class(HELIOS_ExportScript_SubPanel)
    register_class(CreateHeliosScriptOperator)
    register_class(RunHeliosScriptOperator)
    register_class(WaypointItem)

    scene.helios_root = StringProperty(
        name="HELIOS++ root folder",
        description="Root folder",
        subtype='DIR_PATH',
        default=""
    )
    
    scene.helios_platform_type = EnumProperty(
        name="Platform type",
        description="Type of platform to import",
        items=get_platform_items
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

    scene.waypoints = CollectionProperty(type=WaypointItem)
    scene.platform_mode = StringProperty(name="Platform Mode", default="TLS", description="Type of platform: TLS (tripod), MLS (mobile laser scanning), ULS (unmanned laser scanning), ALS (airborne laser scanning)")
    scene.platform_speed = FloatProperty(name="Speed", default=3, precision=3, description="Speed of the platform in meters per second.")
    
    scene.scannerStgs_name = EnumProperty(
        name="Predefined Scanners",
        description="Select a predefined scanner from the XML",
        update=ScannerSettingsToPlatformOperator.execute,
        items=get_scanner_items
    )
    scene.scannerStgs_head_rotation = FloatProperty(name="Head Rotation", default=0.1, update=ScannerSettingsToPlatformOperator.execute, description="Speed of scanner head rotation in degrees per second. Can be positive for counterclockwise rotation or negative for clockwise rotation. If this setting is a negative value, make sure that 'Rotation Start Angle' is larger than 'Rotation Stop Angle'.")
    scene.scannerStgs_rotation_start_angle = FloatProperty(name="Rotation Start Angle", default=0, update=ScannerSettingsToPlatformOperator.execute, description="Angles to start and stop scanner head rotation to define the horizontal FOV. The angle is counted *counter-clockwise from the positive y-Axis (= 0°). In contrast to a geodetic interpretation, we consider the y-Axis to be pointing North when working with georeferenced scene data, i.e., GeoTiff Inputs. Angles are assumed mathematically positive, i.e. going counter-clockwise, which is contrary to an azimuth value.")
    scene.scannerStgs_rotation_stop_angle = FloatProperty(name="Rotation Stop Angle", default=360, update=ScannerSettingsToPlatformOperator.execute, description="Angles to start and stop scanner head rotation to define the horizontal FOV. The angle is counted *counter-clockwise from the positive y-Axis (= 0°). In contrast to a geodetic interpretation, we consider the y-Axis to be pointing North when working with georeferenced scene data, i.e., GeoTiff Inputs. Angles are assumed mathematically positive, i.e. going counter-clockwise, which is contrary to an azimuth value.")
    scene.scannerStgs_pulse_freq = IntProperty(name="Pulse Frequency", default=300000, update=ScannerSettingsToPlatformOperator.execute, description="Pulse repetition frequency: number of laser pulses per second")
    scene.scannerStgs_scan_angle = FloatProperty(name="Scan Angle", default=90, update=ScannerSettingsToPlatformOperator.execute, description="(Vertical) half scan angle in degrees. A Scan Angle of 30 corresponds to ± 30° (60° swath)")
    scene.scannerStgs_min_vertical_angle = FloatProperty(name="Min Vertical Angle", default=-40, min=-90, max=90, update=ScannerSettingsToPlatformOperator.execute, description="Independent minimum and maximum vertical scan angle. Can be positive or negative. Scan Angle=30 would correspond to 'Min Vertical Angle'=-30 and 'Max Vertical Angle' = 30")
    scene.scannerStgs_max_vertical_angle = FloatProperty(name="Max Vertical Angle", default=60, min=-90, max=90, update=ScannerSettingsToPlatformOperator.execute, description="Independent minimum and maximum vertical scan angle. Can be positive or negative. Scan Angle=30 would correspond to 'Min Vertical Angle'=-30 and 'Max Vertical Angle' = 30")
    scene.scannerStgs_scan_freq = FloatProperty(name="Scan Frequency", default=200.0, update=ScannerSettingsToPlatformOperator.execute, description="Number of scan lines per second")
    scene.scannerStgs_beam_divergence_angle = FloatProperty(name="Beam Divergence Angle", default=0.0003, update=ScannerSettingsToPlatformOperator.execute, precision=5, description="the 1/e² beam divergence full-angle (default: 0.0003). If a technical sheet gives the beam divergence at the 1/e or at 50% peak intensity (full width half maximum/FWHM), it has to be converted")
    scene.scannerStgs_trajectory_time_interval = FloatProperty(name="Trajectory Time Interval", default=0.01, update=ScannerSettingsToPlatformOperator.execute, description="Time interval for the trajectory output file. If this is set to 0, no trajectory is written. For a measurement frequency of 100 Hz, enter 0.01")
    # From HELIOS++ wiki: If the verticalResolution_deg or horizontalResolution_deg cannot be achieved due to scanner constraints (e.g. due to the scanFreqMin_Hz/scanFreqMax_Hz or the headRotatePerSecMax_deg values defined above), an error message will be printed and execution will be stopped.
    scene.scannerStgs_vertical_res = FloatProperty(name="Vertical Resolution", default=0.0, update=ScannerSettingsToPlatformOperator.execute, precision=4, description="Targeted resolution in degrees within the scan plane. Setting this will overwrite the 'Scan Frequency' value")
    scene.scannerStgs_horizontal_res = FloatProperty(name="Horizontal Resolution", default=0.0, update=ScannerSettingsToPlatformOperator.execute, precision=4, description= "Targeted resolution in degrees in the direction of the head rotation (for static platforms). Setting this will overwrite the 'Head Rotation' value")

    scene.script_path = StringProperty(name="Script Path", default="", description="Path to save the generated HELIOS++ script")
    scene.env_manager = EnumProperty(
        name="Environment Manager",
        description="Specify the environment manager to run the HELIOS++ script or use the system Python environment",
        items=[
            ('conda', "Conda", "Use Conda to manage the environment"),
            ('mamba', "Mamba", "Use Mamba to manage the environment"),
            ('venv', "Venv", "Use Python's built-in venv to manage the environment"),
            ('system', "System", "Use the system Python environment")
        ],
        default='conda'
    )
    scene.env_name = StringProperty(name="Environment Name", default="", description="Name of the environment where HELIOS++ API is installed. Use 'System' option if you are pasting the full path to the Python executable")

def unregister():
    scene = bpy.types.Scene
    del scene.helios_root
    del scene.helios_platform_type
    del scene.verbosity_dropdown
    del scene.format_dropdown

    del scene.waypoints
    del scene.platform_mode
    del scene.platform_speed
    del scene.scannerStgs_name
    del scene.scannerStgs_head_rotation
    del scene.scannerStgs_rotation_start_angle
    del scene.scannerStgs_rotation_stop_angle
    del scene.scannerStgs_pulse_freq
    del scene.scannerStgs_scan_angle
    del scene.scannerStgs_min_vertical_angle
    del scene.scannerStgs_max_vertical_angle
    del scene.scannerStgs_scan_freq
    del scene.scannerStgs_beam_divergence_angle
    del scene.scannerStgs_trajectory_time_interval
    del scene.scannerStgs_vertical_res
    del scene.scannerStgs_horizontal_res

    del scene.script_path
    del scene.env_manager
    del scene.env_name

    unregister_class(ImportHeliosRootFolder)
    unregister_class(ImportSceneOperator)
    unregister_class(ImportPlatformOperator)
    unregister_class(SetRotationAnglesFromSelectionOperator)
    unregister_class(ScannerSettingsToPlatformOperator)
    unregister_class(CreateHeliosScriptOperator)
    unregister_class(RunHeliosScriptOperator)
    unregister_class(HELIOSPanel)
    unregister_class(HELIOS_Scene_SubPanel)
    unregister_class(HELIOS_Scanner_SubPanel)
    unregister_class(HELIOS_Platform_SubPanel)
    unregister_class(HELIOS_Survey_SubPanel)
    unregister_class(HELIOS_ExportScript_SubPanel)
    unregister_class(WaypointItem)

class WaypointItem(bpy.types.PropertyGroup):
    # This vector property stores the X, Y, Z
    co: bpy.props.FloatVectorProperty(name="Coordinates", size=3)
