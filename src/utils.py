import json
import csv
import numpy as np

def write_trajectory(trajectory_file, trajectory_data):
    """
    Writes trajectory data to a .trj file in the specified format.
    Args:
        trajectory_file (str): Path to the output .trj file.
        trajectory_data (np.ndarray): Nx7 array with columns [time, roll, pitch, yaw, x, y, z].
    """
    time  = trajectory_data['t'] # (s)
    roll  = trajectory_data['roll'] # (deg)
    pitch = trajectory_data['pitch'] # (deg)
    yaw   = trajectory_data['yaw'] # (deg)
    x     = trajectory_data['x'] # (m)
    y     = trajectory_data['y'] # (m)
    z     = trajectory_data['z'] # (m)

    header = "#TIME_COLUMN: 0\n#HEADER: \"t\", \"roll\", \"pitch\", \"yaw\", \"x\", \"y\", \"z\"\n"
    traj = np.c_[time, roll, pitch, yaw, x, y, z]

    with open(trajectory_file, 'w', newline='') as f:
        f.write(header)  # write metadata header
        writer = csv.writer(f)
        for row in traj:
            writer.writerow([f"{v:.6f}" for v in row])


def read_json(config_file):
    with open(config_file, 'r') as file:
        data = json.load(file)
    
    return data