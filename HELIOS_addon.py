bl_info = {
    "name": "HELIOS++ Add-On",
    "author": "William Albert",
    "version": (0, 1),
    "blender": (4, 4, 0),
    "location": "Layout > 3D Viewport > Sidebar > HELIOS++",
    "description": "Import and animate a trajectory from a file",
    "category": "Animation",
}

import xml.etree.ElementTree as ET
import os
import numpy as np
import bpy
import csv
import math, mathutils
from math import sin, cos, asin, atan2, sqrt
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Euler

#import matplotlib.pyplot as plt
#import mpl_toolkits.mplot3d.axes3d as Axes3D
from collections import deque
import scipy.integrate as integrate
import sys
import json
import csv


class ImportHeliosRootFolder(bpy.types.Operator, ImportHelper):
    """
    Select the root folder for HELIOS++ data.

    This operator allows you to choose the root directory containing
    HELIOS++ data files. The selected folder will be stored in the
    Blender scene and used as the base path for other import operations.
    """

    bl_idname = "import_scene.heliosroot"
    bl_label = "Select folder"

    filename_ext = ""
    filter_glob: StringProperty(default="", options={'HIDDEN'})

    directory: StringProperty(
        name="Root folder",
        description="Select the root folder for HELIOS++ data",
        subtype='DIR_PATH'
    )

    def execute(self, context):
        context.scene.helios_root = self.directory
        self.report({'INFO'}, f"HELIOS++ root set to: {self.directory}")
        return {'FINISHED'}


class ImportSceneOperator(bpy.types.Operator, ImportHelper):
    """
    Import a HELIOS++ scene from an XML file.

    This operator loads a HELIOS++ scene description XML file,
    imports referenced OBJ models, and applies scale, translation,
    and rotation as specified in the XML.
    """
    bl_idname = "import_scene.heliosxml"
    bl_label = "Import scene"

    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml", options={'HIDDEN'})

    def execute(self, context):
        helios_root = context.scene.helios_root

        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}
        try:
            tree = ET.parse(self.filepath)
            root = tree.getroot()

            for part in root.findall(".//part"):
                obj_path = None
                scale = 1.0
                offset = [0.0, 0.0, 0.0]
                rotation = [0.0, 0.0, 0.0]  # Euler angles in degrees

                for filter_elem in part.findall("filter"):
                    ftype = filter_elem.get("type")
                    if ftype == "objloader":
                        for param in filter_elem.findall("param"):
                            if param.get("key") == "filepath":
                                obj_path = param.get("value")
                    elif ftype == "scale":
                        for param in filter_elem.findall("param"):
                            if param.get("key") == "scale":
                                scale = float(param.get("value"))
                    elif ftype == "translate":
                        for param in filter_elem.findall("param"):
                            if param.get("key") == "offset":
                                offset = [float(x) for x in param.get("value").split(";")]
                    elif ftype == "rotate":
                        for param in filter_elem.findall("param"):
                            if param.get("type") == "rotation":
                                rot_elem = param.find("rot")
                                if rot_elem is not None:
                                    angle = float(rot_elem.get("angle_deg", 0))
                                    axis = rot_elem.get("axis", "z")
                                    # Only support single axis rotation for now
                                    if axis == "x":
                                        rotation[0] = angle
                                    elif axis == "y":
                                        rotation[1] = angle
                                    elif axis == "z":
                                        rotation[2] = angle

                if obj_path:
                    abs_obj_path = os.path.join(helios_root, obj_path) if not os.path.isabs(obj_path) else obj_path
                    if not os.path.exists(abs_obj_path):
                        self.report({'WARNING'}, f"OBJ file not found: {abs_obj_path}")
                        continue

                    # Import the OBJ file
                    if int(bpy.app.version_string[0]) > 3:
                        bpy.ops.wm.obj_import(filepath=abs_obj_path)
                    else:
                        bpy.ops.import_scene.obj(filepath=abs_obj_path)

                    imported_objs = [obj for obj in context.selected_objects]

                    for obj in imported_objs:
                        obj.scale = (scale, scale, scale)
                        obj.location = offset
                        # Convert rotation from degrees to radians
                        obj.rotation_euler = [math.radians(a) for a in rotation]

            self.report({'INFO'}, f"Scene imported from {self.filepath}")
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        

class ImportTrajectoryOperator(bpy.types.Operator, ImportHelper):
    """
    Import a HELIOS++ trajectory file and animate a platform.

    This operator loads a trajectory file (.trj), imports the
    corresponding platform model (car, drone, or airplane), and creates
    keyframed animation for its position and orientation in Blender.
    """
    bl_idname = "import_anim.trajectory"
    bl_label = "Import trajectory"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".trj"
    filter_glob: StringProperty(default="*.trj", options={'HIDDEN'})

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "trajectory_type", expand=True)


    def execute(self, context):
        trajectory_type = context.scene.helios_trajectory_type
        
        helios_root = context.scene.helios_root
        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}
        
        platforms_folder = os.path.join(helios_root, "python/pyhelios/data/platforms/")

        # Get the file path of the choosen platform
        match trajectory_type:
            case 'CAR':
                platform_path = os.path.join(platforms_folder, "car.obj")
            case 'DRONE':
                platform_path = os.path.join(platforms_folder, "quadcopter.obj")
            case 'AIRPLANE':
                platform_path = os.path.join(platforms_folder, "airplane.obj")

        # Deselect all objects before import
        bpy.ops.object.select_all(action='DESELECT')

        # If object already imported, delete it
        for obj in bpy.context.collection.objects:
            if obj.name in os.path.basename(platform_path):
                obj.select_set(True)
                bpy.ops.object.delete()
                break

        # Import the platform
        if int(bpy.app.version_string[0]) > 3:
            obj = bpy.ops.wm.obj_import(filepath=platform_path)
        else:
            obj = bpy.ops.import_scene.obj(filepath=platform_path)

        imported_objs = [obj for obj in context.selected_objects]
        if not imported_objs:
            self.report({'ERROR'}, "No object imported.")
            return {'CANCELLED'}
        obj = imported_objs[0]

        try:
            obj.rotation_mode = 'XYZ'
            with open(self.filepath, 'r') as file:
                reader = csv.reader(file)
                for row in reader:
                    if row and not row[0].startswith("#"):
                        time = float(row[0])
                        roll = math.radians(float(row[1]))
                        pitch = math.radians(float(row[2]))
                        yaw = math.radians(float(row[3]))
                        x = float(row[4])
                        y = float(row[5])
                        z = float(row[6])

                        frame = int(time * 24)  # 24 FPS
                        obj.location = (x, y, z)
                        obj.rotation_euler = Euler((roll, pitch, yaw), 'XYZ')

                        obj.keyframe_insert(data_path="location", frame=frame)
                        obj.keyframe_insert(data_path="rotation_euler", frame=frame)

            # Set all keyframe interpolation to linear
            if obj.animation_data:
                for fcurve in obj.animation_data.action.fcurves:
                    for kf in fcurve.keyframe_points:
                        kf.interpolation = 'LINEAR'

            # Set final Blender playback frame to the last animation frame
            context.scene.frame_end = frame

            self.report({'INFO'}, "Trajectory imported and animation created.")
            return {'FINISHED'}

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        


class CreateTrajectoryOperator(bpy.types.Operator):
    """
    Select a Bezier curve to use as a trajectory.
    """
    bl_idname = "object.create_trajectory"
    bl_label = "Create trajectory from Bezier curve"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        trajectory_type = context.scene.helios_trajectory_type
        
        helios_root = context.scene.helios_root
        if not helios_root:
            self.report({'ERROR'}, "Select a HELIOS++ root folder first...")
            return {'CANCELLED'}
        

        obj_traj = context.active_object
        if not obj_traj or obj_traj.type != 'CURVE':
            self.report({'ERROR'}, "Select a Bezier curve object.")
            return {'CANCELLED'}

        curve = obj_traj.data
        if not curve.splines or curve.splines[0].type != 'BEZIER':
            self.report({'ERROR'}, "The selected curve is not a Bezier curve.")
            return {'CANCELLED'}

        ########################
        # waypoints from the Bezier curve...
        curve = obj_traj.data

        waypoints = []

        for spline in curve.splines:
            if spline.type == 'BEZIER':
                for bp in spline.bezier_points:
                    waypoints.append(obj_traj.matrix_world @ bp.co)

        waypoints = np.array(waypoints)
        sys.stdout.write("\n")
        sys.stdout.write("Waypoints\n")
        sys.stdout.write(f"{waypoints}")
        sys.stdout.write("\n")

        # Get the file path of the choosen platform
        platforms_folder = os.path.join(helios_root, "python/pyhelios/data/platforms/")
        match trajectory_type:
            case 'CAR':
                platform_path = os.path.join(platforms_folder, "car.obj")
            case 'DRONE':
                platform_path = os.path.join(platforms_folder, "quadcopter.obj")
                # Generate trajectory through waypoints
                traj = trajGenerator(waypoints, max_vel=context.scene.helios_drone_max_velocity, gamma=context.scene.helios_drone_gamma)

                # Initialise simulation with given controller and trajectory
                Tmax = traj.TS[-1]
                des_state = traj.get_des_state
                
                sim = QuadSim(controller(), des_state, Tmax)

                # Compute optimized simulation
                sim.run()
                
            case 'AIRPLANE':
                platform_path = os.path.join(platforms_folder, "airplane.obj")

        # Deselect all objects before import
        bpy.ops.object.select_all(action='DESELECT')

        # If object already imported, delete it
        for obj in bpy.context.collection.objects:
            if obj.name in os.path.basename(platform_path):
                obj.select_set(True)
                bpy.ops.object.delete()
                break

        # Import the platform
        if int(bpy.app.version_string[0]) > 3:
            obj = bpy.ops.wm.obj_import(filepath=platform_path)
        else:
            obj = bpy.ops.import_scene.obj(filepath=platform_path)

        imported_objs = [obj for obj in context.selected_objects]
        if not imported_objs:
            self.report({'ERROR'}, "No object imported.")
            return {'CANCELLED'}
        obj = imported_objs[0]


        trajectory_file = os.path.join(helios_root,"UAV_trajectory_test.trj")
        write_trajectory(trajectory_file,
                         sim.states[:,0], # time (s)
                         sim.states[:,1], # roll (deg)
                         sim.states[:,2], # pitch (deg)
                         sim.states[:,3], # yaw (deg)
                         sim.states[:,4], # x
                         sim.states[:,5], # y
                         sim.states[:,6]) # z

        try:
            obj.rotation_mode = 'XYZ'
            with open(trajectory_file, 'r') as file:
                reader = csv.reader(file)
                for row in reader:
                    if row and not row[0].startswith("#"):
                        time = float(row[0])
                        roll = math.radians(float(row[1]))
                        pitch = math.radians(float(row[2]))
                        yaw = math.radians(float(row[3]))
                        x = float(row[4])
                        y = float(row[5])
                        z = float(row[6])

                        frame = int(time * 24)  # 24 FPS
                        obj.location = (x, y, z)
                        obj.rotation_euler = Euler((roll, pitch, yaw), 'XYZ')

                        obj.keyframe_insert(data_path="location", frame=frame)
                        obj.keyframe_insert(data_path="rotation_euler", frame=frame)

            # Set all keyframe interpolation to linear
            if obj.animation_data:
                for fcurve in obj.animation_data.action.fcurves:
                    for kf in fcurve.keyframe_points:
                        kf.interpolation = 'LINEAR'

            # Set final Blender playback frame to the last animation frame
            context.scene.frame_end = frame

            self.report({'INFO'}, "Trajectory imported and animation created.")
            return {'FINISHED'}

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        
        ###############

        # # Add a Follow Path constraint
        # follow_path = empty.constraints.new('FOLLOW_PATH')
        # follow_path.target = obj_traj
        # follow_path.use_fixed_location = True
        # follow_path.offset_factor = 0.0

        # # Animate the offset factor over the length of the curve
        # num_frames = 250  # Total frames for the animation
        # follow_path.keyframe_insert(data_path="offset_factor", frame=1)
        # follow_path.offset_factor = 1.0
        # follow_path.keyframe_insert(data_path="offset_factor", frame=num_frames)

        # # Set interpolation to linear
        # if empty.animation_data:
        #     for fcurve in empty.animation_data.action.fcurves:
        #         for kf in fcurve.keyframe_points:
        #             kf.interpolation = 'LINEAR'

        # context.scene.frame_end = num_frames

        # self.report({'INFO'}, "Trajectory created from Bezier curve.")
        # return {'FINISHED'}


class HELIOSPanel(bpy.types.Panel):
    """
    HELIOS++ Add-On UI Panel.

    This panel provides the user interface in the 3D Viewport Sidebar for
    selecting the HELIOS++ root folder, importing scenes, and importing
    and animating trajectories.
    """
    bl_label = "HELIOS++"
    bl_idname = "VIEW3D_PT_HELIOS"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "HELIOS++"

    def draw(self, context):
        layout = self.layout
        layout.label(text="HELIOS++ root folder")
        layout.operator(ImportHeliosRootFolder.bl_idname, text="Select folder")
        layout.separator()
        layout.label(text="Scene Import")
        layout.operator(ImportSceneOperator.bl_idname, text="From XML")
        layout.separator()
        layout.label(text="Trajectory Import")
        layout.prop(context.scene, "helios_trajectory_type", expand=True)

        # ONLY SHOW THESE IF DRONE IS SELECTED
        if context.scene.helios_trajectory_type == 'DRONE':
            box = layout.box()
            box.label(text="Drone Parameters")
            box.prop(context.scene, "helios_drone_max_velocity")
            box.prop(context.scene, "helios_drone_gamma")

        layout.operator(ImportTrajectoryOperator.bl_idname, text="Import Trajectory")
        layout.operator(CreateTrajectoryOperator.bl_idname, text="Create Trajectory")


def register():
    bpy.types.Scene.helios_root = StringProperty(
        name="HELIOS++ root rolder",
        description="Root folder",
        subtype='DIR_PATH',
        default=""
    )
    bpy.utils.register_class(ImportHeliosRootFolder)
    bpy.utils.register_class(ImportSceneOperator)

    bpy.types.Scene.helios_trajectory_type = bpy.props.EnumProperty(
        name="Trajectory Type",
        description="Type of platform to import with the trajectory",
        items=[
            ('CAR', "Car", "Trajectory is for a car"),
            ('DRONE', "Drone", "Trajectory is for a drone"),
            ('AIRPLANE', "Airplane", "Trajectory is for an airplane"),
        ],
        default='CAR'
    )

    # ONLY FOR DRONE
    bpy.types.Scene.helios_drone_max_velocity = bpy.props.FloatProperty(
        name="Max Velocity",
        description="Maximum drone velocity (m/s)",
        default=6,
        min=0.0
    )
    bpy.types.Scene.helios_drone_gamma = bpy.props.FloatProperty(
        name="Gamma",
        description="Gamma coefficient. Higher values result in faster but less smooth trajectories.",
        default=10000,
        min=0.0
    )

    bpy.utils.register_class(ImportTrajectoryOperator)
    bpy.utils.register_class(CreateTrajectoryOperator)
    bpy.utils.register_class(HELIOSPanel)

def unregister():
    del bpy.types.Scene.helios_root
    del bpy.types.Scene.helios_trajectory_type
    bpy.utils.unregister_class(ImportHeliosRootFolder)
    bpy.utils.unregister_class(ImportTrajectoryOperator)
    bpy.utils.unregister_class(CreateTrajectoryOperator)
    bpy.utils.unregister_class(ImportSceneOperator)
    bpy.utils.unregister_class(HELIOSPanel)


if __name__ == "__main__":
    register()




#####################
####### UTILS #######
#####################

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


#####################
##### QUADROTOR #####
#####################

#from src.platform.QuadrotorSimulation.TrajGen import trajGenerator

import numpy as np
from numpy import linalg as LA
from scipy import optimize
import numpy as np
from collections import namedtuple

class trajGenerator:
    def __init__(self,waypoints,max_vel,gamma):
        self.tu = trajutils()
        self.waypoints = np.array(waypoints)
        self.max_vel = max_vel
        self.gamma = gamma
        self.order = 10
        len,dim = self.waypoints.shape
        self.dim = dim
        self.len = len
        self.TS = np.zeros(self.len)
        self.optimize()
        self.yaw = 0
        self.heading = np.zeros(2)

    def get_cost(self,T):
        coeffs,cost = self.MinimizeSnap(T)
        cost = cost + self.gamma*np.sum(T)
        return cost

    def optimize(self):
        diff = self.waypoints[0:-1] - self.waypoints[1:]
        Tmin = LA.norm(diff,axis = -1)/self.max_vel
        T = optimize.minimize(self.get_cost,Tmin, method="COBYLA",constraints= ({'type': 'ineq', 'fun': lambda T: T-Tmin}))['x']

        self.TS[1:] = np.cumsum(T)
        self.coeffs, self.cost = self.MinimizeSnap(T)


    def MinimizeSnap(self,T):
        unkns = 4*(self.len - 2)

        Q = self.tu.Hessian(T)
        A,B = self.get_constraints(T)

        invA = LA.inv(A)

        if unkns != 0:
            R = invA.T@Q@invA

            Rfp = R[:-unkns,-unkns:]
            Rpp = R[-unkns:,-unkns:]

            B[-unkns:,] = -LA.inv(Rpp)@Rfp.T@B[:-unkns,]

        P = invA@B
        cost = np.trace(P.T@Q@P)

        return P, cost

    def get_constraints(self,T):
        n = self.len - 1
        o = self.order

        A = np.zeros((self.order*n, self.order*n))
        B = np.zeros((self.order*n, self.dim))

        B[:n,:] = self.waypoints[ :-1, : ]
        B[n:2*n,:] = self.waypoints[1: , : ]

        #waypoints contraints
        for i in range(n):
            A[i, o*i : o*(i+1)] = self.tu.polyder(0)
            A[i + n, o*i : o*(i+1)] = self.tu.polyder(T[i])

        #continuity contraints
        for i in range(n-1):
            A[2*n + 4*i: 2*n + 4*(i+1), o*i : o*(i+1)] = -self.tu.polyder(T[i],'all')
            A[2*n + 4*i: 2*n + 4*(i+1), o*(i+1) : o*(i+2)] = self.tu.polyder(0,'all')

        #start and end at rest
        A[6*n - 4 : 6*n, : o] = self.tu.polyder(0,'all')
        A[6*n : 6*n + 4, -o : ] = self.tu.polyder(T[-1],'all')

        #free variables
        for i in range(1,n):
            A[6*n + 4*i : 6*n + 4*(i+1), o*i : o*(i+1)] = self.tu.polyder(0,'all')

        return A,B

    def get_des_state(self,t):

        if t > self.TS[-1]: t = self.TS[-1] - 0.001

        i = np.where(t >= self.TS)[0][-1]

        t = t - self.TS[i]
        coeff = (self.coeffs.T)[:,self.order*i:self.order*(i+1)]

        pos  = coeff@self.tu.polyder(t)
        vel  = coeff@self.tu.polyder(t,1)
        accl = coeff@self.tu.polyder(t,2)
        jerk = coeff@self.tu.polyder(t,3)

        #set yaw in the direction of velocity
        yaw, yawdot = self.get_yaw(vel[:2])

        yaw -= np.pi / 2  # Align yaw=0 with positive Y axis for HELIOS++
        return self.tu.DesiredState(pos, vel, accl, jerk, yaw, yawdot)

    def get_yaw(self,vel):
        curr_heading = vel/LA.norm(vel)
        prev_heading = self.heading
        cosine = max(-1,min(np.dot(prev_heading, curr_heading),1))
        dyaw = np.arccos(cosine)
        norm_v = np.cross(prev_heading,curr_heading)
        self.yaw += np.sign(norm_v)*dyaw

        if self.yaw > np.pi: self.yaw -= 2*np.pi
        if self.yaw < -np.pi: self.yaw += 2*np.pi

        self.heading = curr_heading
        yawdot = max(-30,min(dyaw/0.005,30))
        return self.yaw,yawdot

    # def collision_optimize(self,Map):
    #     check = True
    #     while not check:
    #         self.optimize()
    #         check = self.check_collision(Map)
    #
    # def check_collision(self,Map):
    #     for t in np.linspace(0,self.TS[-1],1000):
    #         pos = self.get_des_state(t).pos
    #         if Map.idx.count((*pos,)) != 0:
    #             i = np.where(t >= self.TS)[0][-1]
    #             new_waypoint = (waypoints[i,:]+waypoints[i+1,:])/2
    #             np.insert(self.waypoints,i,new_waypoint)
    #             return True
    #     return False

class trajutils:
    def __init__(self):
        self.DesiredState = namedtuple('DesiredState', 'pos vel acc jerk yaw yawdot')

    def polyder(self, t, k = 0, order = 10):
        if k == 'all':
            terms = np.array([self.polyder(t,k,order) for k in range(1,5)])
        else:
            terms = np.zeros(order)
            coeffs = np.polyder([1]*order,k)[::-1]
            pows = t**np.arange(0,order-k,1)
            terms[k:] = coeffs*pows
        return terms

    def Hessian(self, T,order = 10,opt = 4):
        n = len(T)
        Q = np.zeros((order*n,order*n))
        for k in range(n):
            m = np.arange(0,opt,1)
            for i in range(order):
                for j in range(order):
                    if i >= opt and j >= opt:
                        pow = i+j-2*opt+1
                        Q[order*k+i,order*k+j] = 2*np.prod((i-m)*(j-m))*T[k]**pow/pow
        return Q

    def Circle_waypoints(self, n,Tmax = 2*np.pi):
        t = np.linspace(0,Tmax, n)
        x = 1+0.5*np.cos(t)
        y = 1+0.5*np.sin(t)
        z = 1+0*t
        return np.stack((x, y, z), axis=-1)

    def Helix_waypoints(self, n,Tmax = 2*np.pi):

        t = np.linspace(0, Tmax, n)
        x = 1+0.5*np.cos(t)
        y = 1+0.5*np.sin(t)
        z = t/Tmax*2

        return np.stack((x, y, z), axis=-1)


# from src.platform.QuadrotorSimulation.Quadrotor import QuadSim

class QuadSim:
    def __init__(self,controller,des_state,Tmax,
                 pos = None, attitude = [0,0,0],
                 animation_frequency = 24,
                 control_frequency = 200):

        self.t = 0
        self.Tmax = Tmax
        self.dt = 1/control_frequency
        self.animation_rate = 1/animation_frequency
        self.control_iterations = int(control_frequency / animation_frequency)

        self.des_state = des_state
        self.ctlr = controller
        if pos is None: pos = des_state(0).pos
        self.Quadrotor = Quadrotor(pos, attitude)
        self.states = []

        self.pos_history = deque(maxlen=100)

    def Step(self):
        des_state = self.des_state(self.t)

        state = self.Quadrotor.get_state()
        if(self.t >= self.Tmax):
            U, M = self.ctlr.run_hover(state, des_state,self.dt)
        else:
            U, M = self.ctlr.run(state, des_state)
        self.Quadrotor.update(self.dt, U, M)
        self.t += self.dt

    def control_loop(self):
        for _ in range(self.control_iterations):
            self.Step()
        return self.Quadrotor.world_frame()

    def run(self,save = False):
        # self.init_plot()
        while self.t < self.Tmax:
            frame = self.control_loop()
            self.update_plot(frame)
            #plt.pause(self.animation_rate)

        self.states = np.array(self.states)

    def init_plot_old(self,ax = None):
        if ax is None:
            fig = plt.figure()
            ax = Axes3D.Axes3D(fig)
            ax.set_xlim((0,2))
            ax.set_ylim((0,2))
            ax.set_zlim((0,2))
        ax.plot([], [], [], '-', c='red',zorder = 10)
        ax.plot([], [], [], '-', c='blue',zorder = 10)
        ax.plot([], [], [], '-', c='green', marker='o', markevery=2,zorder = 10)
        ax.plot([], [], [], '.', c='green', markersize=2,zorder = 10)
        self.lines = ax.get_lines()[-4:]


    def update_plot_old(self,frame):
        # position returns a 3x6 matrix where row is [x, y, z] column is m1 m2 m3 m4 origin h
        lines_data = [
            frame[:,[0,2]],  # motors 1 and 3
            frame[:,[1,3]],  # motors 2 and 4
            frame[:,[4,5]]   # origin and "h" point
            ]   

        for line, line_data in zip(self.lines[:3], lines_data):
            x, y, z = line_data
            line.set_data(x, y)
            line.set_3d_properties(z)

        self.pos_history.append(frame[:,4])
        history = np.array(self.pos_history)
        self.lines[-1].set_data(history[:,0], history[:,1])
        self.lines[-1].set_3d_properties(history[:,-1])

        t = len(self.states)*self.animation_rate
        state = self.Quadrotor.get_state()
        roll_deg = np.degrees(state.rot[0])
        pitch_deg = np.degrees(state.rot[1])
        yaw_deg = np.degrees(state.rot[2])
        x = state.pos[0]
        y = state.pos[1]
        z = state.pos[2]
        self.states.append(np.array([t, roll_deg, pitch_deg, yaw_deg, x, y, z]))


    def update_plot(self, frame):
        # Save physics state (unchanged)
        t = len(self.states) * self.animation_rate
        state = self.Quadrotor.get_state()

        roll_deg  = np.degrees(state.rot[0])
        pitch_deg = np.degrees(state.rot[1])
        yaw_deg   = np.degrees(state.rot[2])
        x,y,z     = state.pos

        self.states.append(np.array([t, roll_deg, pitch_deg, yaw_deg, x, y, z]))


class Quaternion:
    """Quaternions for 3D rotations"""
    def __init__(self, x):
        self.x = np.asarray(x, dtype=float)

    @classmethod
    def from_v_theta(cls, v, theta):
        """ Construct quaternion from unit vector v and rotation angle theta"""
        theta = np.asarray(theta)
        v = np.asarray(v)

        s = np.sin(0.5 * theta)
        c = np.cos(0.5 * theta)
        vnrm = np.sqrt(np.sum(v * v))

        q = np.concatenate([[c], s * v / vnrm])
        return cls(q)

    def get_array(self):
        return self.x

    def __eq__(self, other):
        return np.array_equal(self.x, other.x)

    def __ne__(self, other):
        return not (self==other)

    def __repr__(self):
       return "Quaternion:\n" + self.x.__repr__()

    def __mul__(self, other):
        # multiplication of two quaternions.
        prod = self.x[:, None] * other.x

        return self.__class__([(prod[0, 0] - prod[1, 1]
                                 - prod[2, 2] - prod[3, 3]),
                                (prod[0, 1] + prod[1, 0]
                                 + prod[2, 3] - prod[3, 2]),
                                (prod[0, 2] - prod[1, 3]
                                 + prod[2, 0] + prod[3, 1]),
                                (prod[0, 3] + prod[1, 2]
                                 - prod[2, 1] + prod[3, 0])])

    def as_v_theta(self):
        """Return the v, theta equivalent of the (normalized) quaternion"""
        # compute theta
        norm = np.sqrt((self.x ** 2).sum(0))
        assert(norm != 0)
        theta = 2 * np.arccos(self.x[0] / norm)

        # compute the unit vector
        v = np.array(self.x[1:], order='F', copy=True)
        length = np.sqrt(np.sum(v ** 2, 0))
        if length > 0.0:
            v /= length
        return v, theta

    def as_rotation_matrix(self):
        """Return the rotation matrix of the (normalized) quaternion
           https://en.wikipedia.org/wiki/Quaternions_and_spatial_rotation
           Improving computation speed https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4435132/
           """
        v, theta = self.as_v_theta()
        c = np.cos(theta)
        s = np.sin(theta)

        return np.array([[v[0] * v[0] * (1. - c) + c,
                          v[0] * v[1] * (1. - c) - v[2] * s,
                          v[0] * v[2] * (1. - c) + v[1] * s],
                         [v[1] * v[0] * (1. - c) + v[2] * s,
                          v[1] * v[1] * (1. - c) + c,
                          v[1] * v[2] * (1. - c) - v[0] * s],
                         [v[2] * v[0] * (1. - c) - v[1] * s,
                          v[2] * v[1] * (1. - c) + v[0] * s,
                          v[2] * v[2] * (1. - c) + c]])




def vee(S):
    return np.array([-S[1,2],S[0,2],-S[0,1]])

def RotToRPY(R):
    phi = asin(R[1,2])
    theta = atan2(-R[0,2]/cos(phi),R[2,2]/cos(phi))
    psi = atan2(-R[1,0]/cos(phi),R[1,1]/cos(phi))
    return phi, theta, psi

def RPYToRot(phi, theta, psi):
    """
    phi, theta, psi = roll, pitch , yaw
    """
    return np.array([[cos(psi)*cos(theta) - sin(phi)*sin(psi)*sin(theta), cos(theta)*sin(psi) + cos(psi)*sin(phi)*sin(theta), -cos(phi)*sin(theta)],
                     [-cos(phi)*sin(psi), cos(phi)*cos(psi), sin(phi)],
                     [cos(psi)*sin(theta) + cos(theta)*sin(phi)*sin(psi), sin(psi)*sin(theta) - cos(psi)*cos(theta)*sin(phi), cos(phi)*cos(theta)]])

def RotToQuat(R):
    """
    ROTTOQUAT Converts a Rotation matrix into a Quaternion
    from the following website, deals with the case when tr<0
    http://www.euclideanspace.com/maths/geometry/rotations/conversions/matrixToQuaternion/index.htm
    takes in W_R_B rotation matrix
    """

    tr = R[0,0] + R[1,1] + R[2,2]
    if tr > 0:
        S = sqrt(tr+1.0) * 2 # S=4*qw
        qw = 0.25 * S
        qx = (R[2,1] - R[1,2]) / S
        qy = (R[0,2] - R[2,0]) / S
        qz = (R[1,0] - R[0,1]) / S
    elif (R[0,1] > R[1,1]) and (R[0,0] > R[2,2]):
        S = sqrt(1.0 + R[0,0] - R[1,1] - R[2,2]) * 2 # S=4*qx
        qw = (R[2,1] - R[1,2]) / S
        qx = 0.25 * S
        qy = (R[0,1] + R[1,0]) / S
        qz = (R[0,2] + R[2,0]) / S
    elif R[1,1] > R[2,2]:
        S = sqrt(1.0 + R[1,1] - R[0,0] - R[2,2]) * 2 # S=4*qy
        qw = (R[0,2] - R[2,0]) / S
        qx = (R[0,1] + R[1,0]) / S
        qy = 0.25 * S
        qz = (R[1,2] + R[2,1]) / S
    else:
        S = sqrt(1.0 + R[2,2] - R[0,0] - R[1,1]) * 2 # S=4*qz
        qw = (R[1,0] - R[0,1]) / S
        qx = (R[0,2] + R[2,0]) / S
        qy = (R[1,2] + R[2,1]) / S
        qz = 0.25 * S

    q = np.sign(qw) * np.array([qw, qx, qy, qz])
    return q

def writeNpArrayToFile(data):
    with open('state.csv','a') as f:
        np.savetxt(f, data, newline=",", fmt='%.2f')
        f.write('\n')

def outputTraj(x,y,z):
    output = []
    output.append((x,y,z))
    with open('traj.out', 'w') as fp:
        fp.write('\n'.join('%s %s %s' % item for item in output))



class Params:
    def __init__(self):
        self.mass = 0.18 # kg
        self.g = 9.81 # m/s^2
        arm_length = 0.086 # meter
        height = 0.05

        self.I = np.array([(0.00025, 0, 2.55e-6),
                    (0, 0.000232, 0),
                    (2.55e-6, 0, 0.0003738)])

        self.invI = np.linalg.inv(self.I)

        self.minF = 0.0
        self.maxF = 2.0 * self.mass * self.g

        km = 1.5e-9
        kf = 6.11e-8
        r = km / kf

        L = arm_length
        H = height
        #  [ F  ]         [ F1 ]
        #  | M1 |  = A *  | F2 |
        #  | M2 |         | F3 |
        #  [ M3 ]         [ F4 ]
        self.A = np.array([[ 1,  1,  1,  1],
                            [ 0,  L,  0, -L],
                            [-L,  0,  L,  0],
                            [ r, -r,  r, -r]])

        self.invA = np.linalg.inv(self.A)

        self.body_frame = np.array([(L, 0, 0, 1),
                            (0, L, 0, 1),
                            (-L, 0, 0, 1),
                            (0, -L, 0, 1),
                            (0, 0, 0, 1),
                            (0, 0, H, 1)])

        B = np.array([[0, L,0, -L],
                    [-L, 0, L,0]])

params = Params()
State = namedtuple('State', 'pos vel rot omega')

class Quadrotor:
    """ Quadrotor class

    state  - 1 dimensional vector but used as 13 x 1. [x, y, z, xd, yd, zd, qw, qx, qy, qz, p, q, r]
             where [qw, qx, qy, qz] is quternion and [p, q, r] are angular velocity [roll_dot, pitch_dot, yaw_dot]
    F      - 1 x 1, thrust output from controller
    M      - 3 x 1, moments output from controller
    params - system parameters struct, arm_length, g, mass, etc.
    """

    def __init__(self, pos, attitude):
        """ pos = [x,y,z] attitude = [rool,pitch,yaw]
            """
        self.state = np.zeros(13)
        roll, pitch, yaw = attitude
        rot    = RPYToRot(roll, pitch, yaw)
        quat   = RotToQuat(rot)
        self.state[0] = pos[0]
        self.state[1] = pos[1]
        self.state[2] = pos[2]
        self.state[6] = quat[0]
        self.state[7] = quat[1]
        self.state[8] = quat[2]
        self.state[9] = quat[3]
        self.ode = integrate.ode(self.state_dot).set_integrator('vode',nsteps=500,method='bdf')

    def world_frame(self):
        """ position returns a 3x6 matrix
            where row is [x, y, z] column is m1 m2 m3 m4 origin h
            """
        origin = self.state[0:3]
        rot = self.Rotation().T
        wHb = np.r_[np.c_[rot,origin], np.array([[0, 0, 0, 1]])]
        quadBodyFrame = params.body_frame.T
        quadWorldFrame = wHb.dot(quadBodyFrame)
        world_frame = quadWorldFrame[0:3]
        return world_frame

    def Rotation(self):
        rot = Quaternion(self.state[6:10]).as_rotation_matrix()
        return rot

    def get_state(self):
        return State(self.state[0:3],
                     self.state[3:6],
                     RotToRPY(self.Rotation()),
                     self.state[10:13])


    def state_dot(self, t,state,par):
        F,M = par
        x, y, z, xdot, ydot, zdot, qw, qx, qy, qz, p, q, r = state
        quat = np.array([qw,qx,qy,qz])

        bRw = Quaternion(quat).as_rotation_matrix() # world to body rotation matrix
        wRb = bRw.T # orthogonal matrix inverse = transpose
        # acceleration - Newton's second law of motion
        accel = 1.0 / params.mass * (wRb.dot(np.array([[0, 0, F]]).T)
                    - np.array([[0, 0, params.mass * params.g]]).T)
        # angular velocity - using quternion
        # http://www.euclideanspace.com/physics/kinematics/angularvelocity/
        K_quat = 2.0; # this enforces the magnitude 1 constraint for the quaternion
        quaterror = 1.0 - (qw**2 + qx**2 + qy**2 + qz**2)
        qdot = (-1.0/2) * np.array([[0, -p, -q, -r],
                                    [p,  0, -r,  q],
                                    [q,  r,  0, -p],
                                    [r, -q,  p,  0]]).dot(quat) + K_quat * quaterror * quat;

        # angular acceleration - Euler's equation of motion
        # https://en.wikipedia.org/wiki/Euler%27s_equations_(rigid_body_dynamics)
        omega = np.array([p,q,r])
        pqrdot = params.invI.dot( M.flatten() - np.cross(omega, params.I.dot(omega)) )
        state_dot = np.zeros(13)
        state_dot[0]  = xdot
        state_dot[1]  = ydot
        state_dot[2]  = zdot
        state_dot[3]  = accel[0]
        state_dot[4]  = accel[1]
        state_dot[5]  = accel[2]
        state_dot[6]  = qdot[0]
        state_dot[7]  = qdot[1]
        state_dot[8]  = qdot[2]
        state_dot[9]  = qdot[3]
        state_dot[10] = pqrdot[0]
        state_dot[11] = pqrdot[1]
        state_dot[12] = pqrdot[2]

        return state_dot

    def update(self, dt, F, M):
        Mt = M[2]
        prop_thrusts = params.invA.dot(np.r_[np.array([[F]]),M])
        prop_thrusts_clamped = np.maximum(np.minimum(prop_thrusts, params.maxF/4), params.minF/4)
        # F = np.sum(prop_thrusts_clamped)
        M = params.A[1:].dot(prop_thrusts_clamped)
        M = np.r_[M[:2],[Mt]]
        # print(F)
        self.ode.set_initial_value(self.state,0).set_f_params([F,M])
        self.state = self.ode.integrate(self.ode.t + dt)


# import src.platform.QuadrotorSimulation.controller as controller

class controller:
    def __init__(self):
        self.kv = np.array([10,10,10]);
        self.kp = np.array([30,30,30]);

        self.kR = np.array([5,5,5])
        self.kW = np.array([0.05,0.05,0.1])

        # Constants
        self.m = params.mass
        self.g = params.g
        self.I = params.I

        self.eI = np.zeros(3)

    #Nonlinear Controller for trajectory tracking
    def run(self, state, des_state):
        yaw_des = des_state.yaw
        dyaw_des = des_state.yawdot

        #current Rotation from body frame to world
        bRw = RPYToRot(*state.rot).T
        #normal vector to body frame
        ZB = bRw[:,2]

        #position and velocity errors
        ep = des_state.pos - state.pos
        ev = des_state.vel - state.vel

        #command acceleration
        commd_acc = self.kp*ep + self.kv*ev + des_state.acc
        # Desired Thrust vector
        F_des = self.m*commd_acc + self.m*self.g*np.array([0,0,1])
        # Desired Thrust in ZB direction
        U = F_des@ZB

        #current acceleration
        curr_acc = U*ZB/self.m - self.g*np.array([0,0,1])
        #acceleration error
        ea = curr_acc - des_state.acc

        #command jerk
        commd_jerk = self.kp*ev + self.kv*ea + des_state.jerk
        # derivative of desired Thrust vector
        dF_des = self.m*commd_jerk
        # derivative of desired Thrust vector in ZB direction
        dU = dF_des@ZB

        #desired direction of normal vector
        ZB_des = F_des/np.linalg.norm(F_des)

        Xc = np.array([cos(yaw_des),sin(yaw_des),0])
        ZB_Xc = np.cross(ZB_des,Xc)

        YB_des = ZB_Xc/np.linalg.norm(ZB_Xc)
        XB_des = np.cross(YB_des,ZB_des)

        #desired Rotation matrix
        R_des = np.c_[XB_des.T,YB_des.T,ZB_des.T]

        #Rotation error
        eR = 0.5*vee(bRw.T@R_des - R_des.T@bRw)

        #projection of angular velocity on xB − yB plane
        hw = (self.m*commd_jerk - dU*ZB_des)/U
        #desired angular velocity
        omega_des = np.array([-hw@YB_des,
                            hw@XB_des,
                            dyaw_des*ZB_des[2]])

        #angular velocity error
        eW = omega_des - state.omega

        #moment
        M = np.array([self.kR*eR + self.kW*eW]).T

        return U, M

    #Controller for hover 
    def run_hover(self, state, des_state, dt):
        yaw_des = des_state.yaw

        #position and velocity errors
        ep = des_state.pos - state.pos
        ev = des_state.vel - state.vel
        self.eI += ep*dt

        #command acceleration
        commd_acc = self.kp*ep + self.kv*ev + self.kp*self.eI + des_state.acc

        #Desired Thrust in ZB direction
        U = self.m*commd_acc[2] + self.m*self.g

        #Rotation error
        phi_des = 1/self.g*(commd_acc[0]*sin(yaw_des) - commd_acc[1]*cos(yaw_des))
        theta_des = 1/self.g*(commd_acc[0]*cos(yaw_des) + commd_acc[1]*sin(yaw_des))
        eR = np.array([phi_des,theta_des,yaw_des]) - state.rot

        #desired angular velocity
        omega_des = np.array([0,0,0])
        #angular velocity error
        eW = omega_des - state.omega;

        #moment
        M = np.array([self.kR*eR + self.kW*eW]).T

        return U, M
