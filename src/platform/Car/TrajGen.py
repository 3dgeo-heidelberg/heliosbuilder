import numpy as np
import math
import trimesh
# https://github.com/builtrobotics/rsplan
from ..rsplan.rsplan.planner import path


def compute_yaws(points2D):
    yaws = [0]
    for i in range(1, len(points2D)):
        dx = points2D[i][0] - points2D[i-1][0]
        dy = points2D[i][1] - points2D[i-1][1]
        yaws.append(math.atan2(dy, dx))
    return yaws


def build_height_intersector(mesh_path):
    """
    Returns an object with .intersects_location(ray_origins=..., ray_directions=..., multiple_hits=...)
    """
    if mesh_path is None:
        return None

    mesh = trimesh.load(mesh_path, force="mesh", process=False)

    # Ensure triangles if needed
    if mesh.faces.shape[1] != 3:
        mesh = mesh.triangulate()

    # Prefer Embree-accelerated intersector if available, else fallback to trimesh's default
    try:
        from trimesh.ray.ray_pyembree import RayMeshIntersector
        return RayMeshIntersector(mesh)
    except Exception:
        return mesh.ray  # slower fallback


def get_height(intersector, x, y, default_z=0.0):
    if intersector is None:
        return default_z

    # Keep behavior consistent with your current code:
    # start far below and shoot +Z
    origins = np.array([[x, y, -10000.0]], dtype=np.float64)
    directions = np.array([[0.0, 0.0, 1.0]], dtype=np.float64)

    locations, index_ray, index_tri = intersector.intersects_location(
        ray_origins=origins,
        ray_directions=directions,
        multiple_hits=False,   # first hit only
    )

    if len(locations) > 0:
        return float(locations[0, 2])
    return default_z


def generate_trajectory(config):
    dt = [("t", "f8"), ("x", "f8"), ("y", "f8"), ("z", "f8"), ("roll", "f8"), ("pitch", "f8"), ("yaw", "f8")]

    fps = config["fps"]
    cfg_trajectory = config["trajectory"]
    waypoints = np.array(cfg_trajectory["waypoints"])
    ground_mesh_path = cfg_trajectory["ground_mesh_path"]

    intersector = build_height_intersector(ground_mesh_path)

    poses3D = []
    z = 0.0
    for x, y in waypoints:
        z = get_height(intersector, x, y, z)
        poses3D.append((x, y, z))

    yaws = compute_yaws(waypoints)
    posesSE2 = [(x, y, yaw) for (x, y, _), yaw in zip(poses3D, yaws)]

    trajectory = []
    curr_time = 0.0
    z = 0.0
    for start, goal in zip(posesSE2, posesSE2[1:]):
        plan = path(start, goal, turn_radius=2.0, runway_length=0.0, step_size=0.1, length_tolerance=1.0)
        for wp in plan.waypoints():
            z = get_height(intersector, wp.x, wp.y, z)
            trajectory.append([curr_time, wp.x, wp.y, z, 0, 0, np.rad2deg(wp.yaw - np.pi/2)])
            curr_time += 1 / fps
    
    # give columns [time, x, y, z, roll, pitch, yaw] to trajectory
    trajectory = np.array([tuple(r) for r in trajectory], dtype=dt)

    return trajectory
