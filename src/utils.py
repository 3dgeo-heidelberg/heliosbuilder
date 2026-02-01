import os
import bpy
import xml.etree.ElementTree as ET
import json
import csv
import numpy as np


def get_platform_items(self, context):
    """Callback to dynamically populate the scanner dropdown."""
    items = []
    root_path = context.scene.helios_root
    
    # Check if path exists
    if not root_path or not os.path.exists(root_path):
        return [('NONE', "Select Root First", "")]

    # Construct the path to the XML
    path_to_platforms = os.path.join(bpy.path.abspath(root_path), "python/helios/data/platforms.xml")
    
    if os.path.exists(path_to_platforms):
        try:
            tree = ET.parse(path_to_platforms)
            xml_root = tree.getroot()
            for platform in xml_root.findall("platform"):
                s_id = platform.get("id")
                if s_id:
                    if s_id == "tripod":
                        s_id_tripod = s_id
                        continue
                    # Format: (identifier, display name, description)
                    items.append((s_id.upper().replace(" ", "_"), s_id, ""))
            # sort items alphabetically
            items.sort(key=lambda x: x[1])
            # Ensure tripod is first
            items.insert(0, (s_id_tripod.upper().replace(" ", "_"), s_id_tripod, ""))
        except Exception as e:
            print(f"Error parsing XML: {e}")
            
    if not items:
        items = [('NONE', "No Platforms Found", "")]
    
    return items


def get_scanner_items(self, context):
    """Callback to dynamically populate the scanner dropdown."""
    root_path = context.scene.helios_root
    traj_type = context.scene.helios_trajectory_type
    
    # Check if path exists
    if not root_path or not traj_type:
        return [('NONE', "Select Root and Platform First", "")]

    paths_to_scanners = {"TLS/MLS":"python/helios/data/scanners_tls.xml",
                         "ALS":"python/helios/data/scanners_als.xml"}
    # Determine which XML to use based on platform type and make an header for the two types
    all_items = []
    for type_of_scanner in paths_to_scanners:
        items = []
        all_items.extend([("", type_of_scanner, "")])
        full_path = os.path.join(bpy.path.abspath(root_path), paths_to_scanners[type_of_scanner])
        if os.path.exists(full_path):
            try:
                tree = ET.parse(full_path)
                xml_root = tree.getroot()
                for scanner in xml_root.findall("scanner"):
                    s_id = scanner.get("id")
                    # Format: (identifier, display name, description)
                    items.append((s_id.upper().replace(" ", "_"), s_id, ""))
                items = sorted(items, key=lambda x: x[1])
                all_items.extend(items)
            except Exception as e:
                print(f"Error parsing XML: {e}")
            
    if not all_items:
        all_items = [('NONE', "No Scanners Found", "")]
    
    return all_items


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