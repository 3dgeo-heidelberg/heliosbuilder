# General imports
import sys, os
import numpy as np
import matplotlib.pyplot as plt

# Import HELIOS++
import helios
from helios.settings import OutputFormat, LogVerbosity
helios_path = "/home/william/Documents/helios"

# Add source directories to path
sys.path.append("src/platform/rsplan")
sys.path.append("src/platform")

import rasterio as rio
from scipy.interpolate import CubicSpline, make_interp_spline

from src import utils

from src.platform.Car.TrajGen import generate_trajectory as car_gen_traj

# load config files
config_car = utils.read_json("test/configs/car.json")

# load objs and create transformations
groundplane = helios.ScenePart.from_obj(config_car["trajectory"]["ground_mesh_path"])
cyl_path = os.path.join(helios_path, "data/sceneparts/toyblocks/cylinder.obj")
cylinder = helios.ScenePart.from_obj(cyl_path).translate([15.0, 0.0, 0.0])

# create scene
scene = helios.StaticScene(scene_parts=[groundplane, cylinder])

# generate trajectory
trajectory_data = car_gen_traj(config_car)
trajectory_file = "test/trajectories/car.trj"
utils.write_trajectory(trajectory_file, trajectory_data)

from helios.scanner import riegl_vux_1ha22
from helios.platforms import vmq_1ha_car
from helios.platforms import Platform

scanner = riegl_vux_1ha22()
platform = Platform()
platform.load_interpolate_platform(
    trajectory = trajectory_data,
    platform_file = "data/platforms.xml",
    platform_id = "vmq-1ha-car-0")

scanner_settings = helios.ScannerSettings(
    pulse_frequency          = config_car["scanner_settings"]["pulse_frequency_hz"],
    scan_frequency           = config_car["scanner_settings"]["scan_frequency_hz"],
    scan_angle               = config_car["scanner_settings"]["scan_angle_deg"] * helios.units.deg
)

# Full waveform settings
fullwave_settings = helios.FullWaveformSettings(
    bin_size=0.2 * helios.units.ns,
    beam_sample_quality=3  # default
)

trajectory_settings = helios.platforms.TrajectorySettings(start_time=0, end_time=55.2)

survey = helios.Survey(
    scanner=scanner,
    platform=platform,
    scene=scene
    )

survey.add_leg(
    scanner_settings=scanner_settings,
    trajectory_settings = trajectory_settings
    )

survey.run(verbosity=LogVerbosity.VERBOSE, format=OutputFormat.LAZ)