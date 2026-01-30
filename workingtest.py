import helios
from helios.settings import OutputFormat, LogVerbosity # these should not have to be imported extra?
import numpy as np

# load objs and create transformations
groundplane = helios.ScenePart.from_obj("/home/william/Documents/helios/data/sceneparts/basic/groundplane/groundplane.obj").scale(100)  # scale groundplane by 100
tree1 = helios.ScenePart.from_obj("/home/william/Documents/helios/data/sceneparts/toyblocks/cylinder.obj", up_axis="y")  # 3D models exported from Blender often have the Y-axis as "up-axis"
tree2 = helios.ScenePart.from_obj("/home/william/Documents/helios/data/sceneparts/arbaro/sassafras_low.obj", up_axis="y")
# Trees should both be scaled down by half and translated
tree1 = tree1.scale(0.5).translate([0.0, 15.0, 0.0])
tree2 = tree2.scale(0.5).translate([-10.0, 15.0, 0.0])
#create scene
scene = helios.StaticScene(scene_parts=[groundplane, tree1, tree2])

from helios.scanner import riegl_vz_400
from helios.platforms import tripod

scanner = riegl_vz_400()
platform = tripod()

scanner_settings1 = helios.ScannerSettings(pulse_frequency=100_000,  # Hz
                                           scan_frequency=120,  # Hz
                                           min_vertical_angle=-40 * helios.units.deg,  # °
                                           max_vertical_angle=60 * helios.units.deg,
                                           head_rotation="10 deg/s"
                                          )
# for rotating head and rotating mirror terrestrial laser scanners, we can also provide 
# the vertical and horizontal angular resolution instead of scan frequency and head rotation speed
scanner_settings2 = helios.ScannerSettings(pulse_frequency=100_000,  # Hz
                                           vertical_resolution=0.2,# * helios.units.deg,
                                           horizontal_resolution=0.2,# * helios.units.deg,
                                           min_vertical_angle=-40 * helios.units.deg,
                                           max_vertical_angle=60 * helios.units.deg
                                          )

# Full waveform settings
fullwave_settings = helios.FullWaveformSettings(
    bin_size=0.2 * helios.units.ns,
    beam_sample_quality=3  # default
)

survey = helios.Survey(scanner=scanner, platform=platform, scene=scene, full_waveform_settings=fullwave_settings)
# first scan position
survey.add_leg(scanner_settings=scanner_settings1,
               x=1.0,
               y=25.5,
               z=1.5,
               force_on_ground=True,  # this works because of the specification in the groundplane.mtl file
               rotation_start_angle=100 * helios.units.deg,
               rotation_stop_angle=225 * helios.units.deg
              )
# second scan position, here we use the other scan setting definition
survey.add_leg(scanner_settings=scanner_settings1,  # scanner_settings2 is not working..
               x=-4.0,
               y=-2.5,
               z=1.5,
               force_on_ground=True,
               rotation_start_angle=-45 * helios.units.deg,
               rotation_stop_angle=45 * helios.units.deg
              )
              
survey.run(verbosity=LogVerbosity.VERBOSE, format=OutputFormat.LAZ)