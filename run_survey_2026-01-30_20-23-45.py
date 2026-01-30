###############################################
#### Auto-generated HELIOS++ Survey Script ####
####    from the Blender HELIOS++ Add-On   ####
####          2026-01-30_20-23-45          ####
###############################################

import helios

scanner = helios.scanners.get_scanner_by_id('RIEGL_VZ400')
platform = helios.platforms.tripod()

scanner_settings = helios.ScannerSettings(
    pulse_frequency=300000,
    scan_frequency=200.0,
    scan_angle=0.34906598925590515 * helios.units.rad,
    head_rotation=0,
    rotation_start_angle=0 * helios.units.rad,
    rotation_stop_angle=0 * helios.units.rad
)

trajectory_settings = helios.platforms.TrajectorySettings(
    time_interval=0.009999999776482582 
)

survey = helios.Survey(scanner=scanner, platform=platform)
survey.add_leg(scanner_settings=scanner_settings, trajectory_settings=trajectory_settings)
survey.run(verbosity=helios.LogVerbosity.DEFAULT, format=helios.OutputFormat.LAZ)
