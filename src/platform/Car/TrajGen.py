import numpy as np
import math
import open3d as o3d
# https://github.com/builtrobotics/rsplan
from rsplan.planner import path

def compute_yaws(points2D):
    yaws = []
    yaw = 0
    for i in range(len(points2D) - 1):
        dx = points2D[i+1][0] - points2D[i][0]
        dy = points2D[i+1][1] - points2D[i][1]
        yaw += math.atan2(dy, dx)# - np.pi/2
        yaws.append(yaw)
    yaws.append(yaws[-1])
    return yaws

def get_height(scene, x, y, z_above=100.0):
    # Construct a single ray starting above (x,y), pointing straight down
    origin = np.array([x, y, z_above], dtype=np.float32)
    direction = np.array([0.0, 0.0, -1.0], dtype=np.float32)
    rays = np.concatenate([origin, direction])[None, :]  # shape (1,6)
    rays = o3d.core.Tensor(rays, dtype=o3d.core.Dtype.Float32)
    ans = scene.cast_rays(rays)
    t = ans['t_hit'].numpy()[0]
    if np.isfinite(t):
        return z_above + t * direction[2]
    else:
        return None  # no hit

def generate_trajectory(waypoints, mesh_path=None):
    mesh = o3d.io.read_triangle_mesh(mesh_path)
    tmesh = o3d.t.geometry.TriangleMesh.from_legacy(mesh)

    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(tmesh)

    poses3D = []
    for x, y in waypoints:
        z = get_height(scene, x, y, z_above=50.0)  # high enough above mesh
        if z is None:
            raise ValueError(f"No mesh intersection at {x}, {y}")
        poses3D.append((x, y, z))

    yaws = compute_yaws(waypoints)
    posesSE2 = [(x, y, yaw) for (x, y, _), yaw in zip(poses3D, yaws)]

    trajectory = []
    curr_time = 0
    for start, goal in zip(posesSE2, posesSE2[1:]):
        plan = path(start, goal, turn_radius=2.0, runway_length=0.0, step_size=0.1, length_tolerance=1.0)
        for wp in plan.waypoints():
            z = get_height(scene, wp.x, wp.y, z_above=50.0)
            trajectory.append([curr_time, 0, 0, np.rad2deg(wp.yaw-np.pi/2), wp.x, wp.y, z])
            curr_time += 1/24

    return np.array(trajectory)