import json
import csv
import numpy as np

def write_trajectory(trajectory_file, time, roll, pitch, yaw, x, y, z):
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