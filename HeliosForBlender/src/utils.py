import os
import bpy
import xml.etree.ElementTree as ET
import json
import csv
import numpy as np


############ From HELIOS++ API scanner.py file
#
# Predefined scanners
#

SCANNER_REGISTRY: dict[str, tuple[str, str]] = {
    # ALS Scanners
    "leica_als50": ("data/scanners_als.xml", "leica_als50"),
    "leica_als50_ii": ("data/scanners_als.xml", "leica_als50-ii"),
    "optech_2033": ("data/scanners_als.xml", "optech_2033"),
    "optech_3100": ("data/scanners_als.xml", "optech_3100"),
    "optech_galaxy": ("data/scanners_als.xml", "optech_galaxy"),
    "riegl_lms_q560": ("data/scanners_als.xml", "riegl_lms-q560"),
    "riegl_lms_q780": ("data/scanners_als.xml", "riegl_lms-q780"),
    "riegl_vq_780i": ("data/scanners_als.xml", "riegl_vq_780i"),
    "riegl_vux_1uav": ("data/scanners_als.xml", "riegl_vux-1uav"),
    "riegl_vux_1uav22": ("data/scanners_als.xml", "riegl_vux-1uav22"),
    "riegl_vux_1ha22": ("data/scanners_als.xml", "riegl_vux-1ha22"),
    "riegl_vq_880g": ("data/scanners_als.xml", "riegl_vq-880g"),
    "riegl_vq_1560i": ("data/scanners_als.xml", "riegl_vq-1560i"),
    "livox_mid70": ("data/scanners_als.xml", "livox_mid-70"),
    "livox_mid100": ("data/scanners_als.xml", "livox-mid-100"),
    "livox_mid100a": ("data/scanners_als.xml", "livox-mid-100a"),
    "livox_mid100b": ("data/scanners_als.xml", "livox-mid-100b"),
    "livox_mid100c": ("data/scanners_als.xml", "livox-mid-100c"),
    "livox_mid100c": ("data/scanners_als.xml", "livox-mid-100c"),
    "dji_zenmuse_l2_repetitive": ("data/scanners_als.xml", "dji-zenmuse-l2-repetitive"),
    "dji_zenmuse_l2_non_repetitive": (
        "data/scanners_als.xml",
        "dji-zenmuse-l2-non-repetitive",
    ),
    # TLS Scanners
    "riegl_vz_400": ("data/scanners_tls.xml", "riegl_vz400"),
    "riegl_vz_1000": ("data/scanners_tls.xml", "riegl_vz1000"),
    "riegl_vz_2000i": ("data/scanners_tls.xml", "riegl_vz2000i"),
    "riegl_vz_600i": ("data/scanners_tls.xml", "riegl_vz600i"),
    "riegl_vq_450": ("data/scanners_tls.xml", "riegl_vq-450"),
    "livox_mid40": ("data/scanners_tls.xml", "livox_mid-40"),
    "livox_mid70_tls": ("data/scanners_tls.xml", "livox_mid-70"),
    "vlp16": ("data/scanners_tls.xml", "vlp16"),
    "velodyne_hdl_64e": ("data/scanners_tls.xml", "velodyne_hdl-64e"),
    "tractor_scanner": ("data/scanners_tls.xml", "tractorscanner"),
    "pano_scanner": ("data/scanners_tls.xml", "panoscanner"),
}
############

def get_platform_items(self, context):
    """Callback to dynamically populate the scanner dropdown."""
    items = []
    root_path = context.scene.helios_root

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
                    elif "linearpath" not in s_id.lower():
                        continue
                    # Format: (identifier, display name, description)
                    items.append((s_id.lower().replace("-", "_"), s_id, ""))
            # sort items alphabetically
            items.sort(key=lambda x: x[1])
            # Ensure tripod is first
            items.insert(0, (s_id_tripod, s_id_tripod, ""))
        except Exception as e:
            print(f"Error parsing XML: {e}")
            
    if not items:
        items = [('NONE', "No Platforms Found", "")]
    
    return items


def get_scanner_items(self, context):
    """Callback to dynamically populate the scanner dropdown."""
    root_path = context.scene.helios_root
    
    # Check if path exists
    if not root_path:
        return [('NONE', "Select root first", "")]

    # Determine which XML to use based on platform type and make an header for the two types
    all_items = []
    als_items = []
    tls_items = []
    for enum, scanner in enumerate(SCANNER_REGISTRY):
        print(list(SCANNER_REGISTRY.values())[enum][0])
        if "als" in list(SCANNER_REGISTRY.values())[enum][0]:
            if als_items == []:
                als_items.extend([("", "ALS Scanners", "")])
            else:
                # Format: (identifier, display name, description)
                als_items.append((scanner, scanner, ""))

        elif "tls" in list(SCANNER_REGISTRY.values())[enum][0]:
            if tls_items == []:
                tls_items.extend([("", "TLS/MLS Scanners", "")])
            else:
                # Format: (identifier, display name, description)
                tls_items.append((scanner, scanner, ""))
                
    all_items.extend(als_items)
    all_items.extend(tls_items)
    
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