import numpy as np
import pandas as pd
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation as R
import matplotlib.pyplot as plt


def compute_yaw(dx, dy):
    return np.degrees(np.arctan2(dx, dy))# % 360  # yaw: 0° = North, 90° = West

def compute_pitch(dz, dist):
    return np.degrees(np.arctan2(dz, dist))

def interpolate_two_pts(p1, p2, step_dist):
    length = np.linalg.norm(p1 - p2)
    steps = max(2, int(length / step_dist))

    pts_x = []
    pts_y = []
    pts_z = []
    pts_x = np.linspace(p1[0], p2[0], steps)
    pts_y = np.linspace(p1[1], p2[1], steps)
    pts_z = np.linspace(p1[2], p2[2], steps)
    return np.c_[pts_x, pts_y, pts_z]

def interpolate_path(waypoints, step_dist):
    trajectory = []
    for i in range(len(waypoints)):
        p1, p2 = waypoints[i][0], waypoints[i][1]
        segment = interpolate_two_pts(p1, p2, step_dist)
        trajectory.append(segment)
    return np.array(trajectory)

def add_vibrations(traj, vibration_amplitude):
    noisy_traj = traj.copy()
    noisy_traj += np.random.normal(scale=vibration_amplitude, size=traj.shape)
    return noisy_traj


def apply_flight_irregularities(path, time_array, dynamics):
    import numpy as np
    disturbed_path = np.copy(path)
    t = time_array

    # Extract parameters
    amp_low = dynamics["amp_low_freq"]     # meters
    amp_mid = dynamics["amp_mid_freq"]     # meters
    amp_high = dynamics["amp_high_freq"]   # meters
    amp_noise = dynamics["amp_noise"]      # meters

    # Low-frequency gust-like turbulence
    for axis in range(3):
        disturbed_path[:, axis] += (
            amp_low * np.sin(2 * np.pi * 0.2 * t + np.random.uniform(0, 2*np.pi)) +
            0.5 * amp_low * np.sin(2 * np.pi * 0.35 * t + np.random.uniform(0, 2*np.pi))
        )

    # Mid-frequency oscillations (phugoid-like)
    for axis in range(3):
        disturbed_path[:, axis] += (
            amp_mid * np.sin(2 * np.pi * 0.8 * t + np.random.uniform(0, 2*np.pi)) *
            np.exp(-0.1 * t)  # Damped
        )

    # High-frequency vibrations
    for axis in range(3):
        disturbed_path[:, axis] += (
            amp_high * np.sin(2 * np.pi * 15 * t + np.random.uniform(0, 2*np.pi)) +
            0.5 * amp_high * np.random.randn(len(t))
        )

    # Add Gaussian noise
    noise = np.random.normal(scale=amp_noise, size=disturbed_path.shape)
    disturbed_path += noise

    return disturbed_path


def generate_trajectory(config):
    fps = 24 # frame per second
    cfg_trajectory = config["trajectory"]
    step_dist = cfg_trajectory["speed"] / fps
    waypoints = np.array(cfg_trajectory["waypoints"])
    paths = interpolate_path(waypoints, step_dist)

    from scipy.signal import savgol_filter
    total_path = []
    total_time = []
    for path in paths:
        time = np.arange(len(path)) / fps
        path = apply_flight_irregularities(path, time, config["dynamics"])
        path = savgol_filter(path, window_length=11, polyorder=3, axis=0, mode='interp')
        total_path.extend(path)
        total_time.extend(time)

    data = []
    for i in range(0, len(total_path)):
        p0, p1 = total_path[i-1], total_path[i]
        dx, dy, dz = p1 - p0
        dist = np.linalg.norm([dx, dy])
        yaw = compute_yaw(dx, dy)
        pitch = compute_pitch(dz, dist)
        roll = 10 * np.sin(np.radians(yaw))
        data.append([i/fps, roll, pitch, yaw, *p1])
    
    #data = np.array(data)
    #data[:,4:] = apply_flight_irregularities(data[:,4:], data[:,0], config["dynamics"])



    return np.array(data)


