import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation as R

def generate_trajectory(waypoints, speed=50, dt=0.1, noise_level=0.5):
    waypoints = np.array(waypoints)
    distances = np.cumsum([0] + [np.linalg.norm(waypoints[i+1] - waypoints[i]) for i in range(len(waypoints)-1)])
    total_dist = distances[-1]
    times = distances / speed

    # Interpolate x, y, z as function of time
    cs_x = CubicSpline(times, waypoints[:,0])
    cs_y = CubicSpline(times, waypoints[:,1])
    cs_z = CubicSpline(times, waypoints[:,2])

    t_array = np.arange(0, times[-1], dt)
    x = cs_x(t_array)
    y = cs_y(t_array)
    z = cs_z(t_array)

    # Derivatives for orientation
    dx = cs_x(t_array, 1)
    dy = cs_y(t_array, 1)
    dz = cs_z(t_array, 1)
    dz *= -np.ones(shape=dz.shape)

    yaw = np.arctan2(dy, dx)
    horizontal_speed = np.hypot(dx, dy)
    pitch = np.arctan2(dz, horizontal_speed)

    # Roll: simulate roll during turning (change in yaw)
    dyaw_dt = np.gradient(yaw, dt)
    roll = np.clip(dyaw_dt * 2, -np.pi/6, np.pi/6)  # simple roll model
    yaw -= np.pi/2

    # Add realistic noise
    roll += np.random.normal(0, noise_level * 0.01, size=roll.shape)
    pitch += np.random.normal(0, noise_level * 0.01, size=pitch.shape)
    yaw += np.random.normal(0, noise_level * 0.005, size=yaw.shape)
    
    trajectory = np.vstack([t_array, np.rad2deg(roll), np.rad2deg(pitch), np.rad2deg(yaw), x, y, z]).T

    return trajectory
