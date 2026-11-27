"""Regression test: run in Blender with its HELIOS Python environment.

blender --background --factory-startup --python-use-system-env \
    --python-exit-code 1 --python tests/blender_fov_preview.py
"""

import sys
import bpy
import numpy as np
from pathlib import Path
from mathutils import Matrix, Vector
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import src
from src import utils, ui
from types import SimpleNamespace
assert bpy.app.background and not bpy.data.filepath, "Run with --background --factory-startup"
src.register()
scene=bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
scene.scannerStgs_name='riegl_vz_600i'
platforms=[]
for index in range(3):
    obj=bpy.data.objects.new('Platform_'+str(index),None)
    scene.collection.objects.link(obj)
    obj.location.x=index*20
    obj['platform_mode']='TLS'
    obj['helios_platform_type']='tripod'
    obj['scannerStgs_name']='riegl_vz_600i'
    platforms.append(obj)
def select(*objects, active=None):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active=active or (objects[-1] if objects else None)
    bpy.context.view_layer.update()
def owners():
    return [o.get(utils.SCANNER_FOV_PREVIEW_PLATFORM_PROP) for o in bpy.data.objects if utils.is_scanner_fov_preview_object(o)]
def current_preview():
    return next(o for o in scene.objects if utils.is_scanner_fov_preview_object(o))
def tick():
    src.sync_active_platform_to_scene_timer()
for platform in platforms:
    select(platform)
    assert bpy.ops.wm.scanner_settings_to_platform()=={'FINISHED'}
for mode in ('RESOLUTION','FREQUENCY'):
    platforms[2]['scannerStgs_spacing_mode']=mode
    src.sync_active_platform_to_scene(bpy.context,force=True)
    assert scene.scannerStgs_spacing_mode==mode
select(platforms[0])
scene.scannerFov_preview_enabled=True
assert owners()==[platforms[0].name],owners()
assert current_preview().parent == platforms[0]
assert utils.find_scanner_mount(platforms[1]) is None
print('TOGGLE_SELECTED_ONLY_OK',flush=True)
# Existing previews of other platforms must be removed as well.
stale_mesh=bpy.data.meshes.new('StalePreviewMesh')
stale=bpy.data.objects.new('StalePreview',stale_mesh)
scene.collection.objects.link(stale)
stale[utils.SCANNER_FOV_PREVIEW_PROP]=True
stale[utils.SCANNER_FOV_PREVIEW_PLATFORM_PROP]=platforms[1].name
utils.refresh_scanner_fov_previews(bpy.context)
assert owners()==[platforms[0].name]
assert bpy.data.meshes.get('StalePreviewMesh') is None
select(platforms[1])
tick()
assert owners()==[platforms[1].name],owners()
select(platforms[0],platforms[1],active=platforms[0])
tick()
assert owners()==[platforms[0].name],owners()
mount=utils.find_scanner_mount(platforms[0])
select(mount)
tick()
assert owners()==[platforms[0].name],owners()
preview=next(o for o in bpy.data.objects if utils.is_scanner_fov_preview_object(o))
before=np.array([v.co[:] for v in preview.data.vertices])
mount.rotation_euler.z+=0.3
bpy.context.view_layer.update()
tick()
after=np.array([v.co[:] for v in preview.data.vertices])
assert not np.allclose(before,after)
print('SELECTION_SWITCH_MULTISELECT_MOUNT_ROTATION_OK',flush=True)
select()
tick()
assert owners()==[platforms[0].name],owners()
assert scene.scannerFov_preview_enabled
for _ in range(3):
    tick()
assert owners()==[platforms[0].name],owners()
# Selecting scene geometry must not clear or retarget the preview.
unrelated=bpy.data.objects.new('Unrelated',bpy.data.meshes.new('UnrelatedMesh'))
scene.collection.objects.link(unrelated)
select(unrelated)
tick()
assert owners()==[platforms[0].name],owners()
props=[]
class Layout:
    enabled=True
    def prop(self, owner, name, **kwargs):
        props.append((name,self.enabled))
    def __getattr__(self,name):
        return lambda *args,**kwargs: Layout()
ui.HELIOS_Scanner_SubPanel.draw(SimpleNamespace(layout=Layout()),bpy.context)
assert ('scannerFov_preview_enabled',True) in props,props
assert ('scannerFov_preview_range',True) in props,props
scene.scannerFov_preview_range=12
preview=next(o for o in bpy.data.objects if utils.is_scanner_fov_preview_object(o))
origin,_=utils.get_platform_scanner_origin(platforms[0],scene)
bpy.context.view_layer.update()
assert abs(max((preview.matrix_world @ v.co - origin).length for v in preview.data.vertices)-12)<1e-4
scene.scannerFov_preview_enabled=False
assert owners()==[]
assert utils.refresh_scanner_fov_preview_if_mount_changed(bpy.context) is False
select(platforms[0])
scene.scannerFov_preview_enabled=True
assert owners()==[platforms[0].name]
print('DESELECT_EMPTY_SPACE_UNRELATED_OBJECT_RANGE_AND_TOGGLE_OK',flush=True)
select(platforms[2])
tick()
assert owners()==[platforms[2].name],owners()
preview = current_preview()
assert preview.parent == platforms[2]
mount = utils.find_scanner_mount(platforms[2])
other_mount = utils.find_scanner_mount(platforms[0])
select()
for visibility_property in ('hide_set', 'hide_viewport'):
    for hidden in (True, False):
        if visibility_property == 'hide_set':
            platforms[2].hide_set(hidden)
        else:
            platforms[2].hide_viewport = hidden
        bpy.context.view_layer.update()
        tick()
        bpy.context.view_layer.update()
        assert owners() == [platforms[2].name]
        assert current_preview() == preview
        assert preview.visible_get() == (not hidden)
        assert mount.visible_get() == (not hidden)
        assert other_mount.visible_get()
        assert scene.scannerFov_preview_enabled
platforms[2].hide_set(True)
tick()
scene.scannerFov_preview_enabled=False
platforms[2].hide_set(False)
tick()
assert owners()==[]
assert mount.visible_get()
platforms[2].hide_set(True)
tick()
assert not mount.visible_get()
platforms[2].hide_set(False)
tick()
assert mount.visible_get()
assert owners()==[]
print('PARENTED_PREVIEW_HIDES_AND_RETURNS_WITH_PLATFORM_OK',flush=True)
print('SCANNER_MOUNT_FOLLOWS_PLATFORM_WITH_PREVIEW_OFF_OK',flush=True)
# An animated platform must continue updating after clicking empty space.
select(platforms[1])
platforms[1]['helios_platform_type']='simple_linearpath'
scene.scannerStgs_name='riegl_vq_780i'
src.sync_active_platform_to_scene(bpy.context,force=True)
assert scene.platform_mode=='ALS'
scene.scannerFov_preview_enabled=True
platforms[1].location.x=20
platforms[1].keyframe_insert(data_path='location',frame=1)
platforms[1].location.x=30
platforms[1].keyframe_insert(data_path='location',frame=11)
scene.frame_set(1)
tick()
preview=next(o for o in bpy.data.objects if utils.is_scanner_fov_preview_object(o))
before=np.array([(preview.matrix_world @ v.co)[:] for v in preview.data.vertices])
select()
scene.frame_set(11)
tick()
bpy.context.view_layer.update()
after=np.array([(preview.matrix_world @ v.co)[:] for v in preview.data.vertices])
assert owners()==[platforms[1].name]
assert np.allclose(after-before,[10,0,0],atol=1e-5)
# Deleting the owning platform must clear the orphaned preview safely.
bpy.data.objects.remove(platforms[1],do_unlink=True)
tick()
assert owners()==[]
print('DESELECTED_ANIMATION_AND_OWNER_DELETION_OK',flush=True)

# HELIOS sweeps the Zenmuse's horizontal FOV along scanner-local Z.
for scanner_key, expected_xz in (
    ('dji_zenmuse_l2_repetitive', (3, 70)),
    ('dji_zenmuse_l2_non_repetitive', (75, 70)),
):
    vertices, _, _ = utils.build_scanner_fov_mesh_data(
        scene, Vector((0, 0, 0)), Matrix.Identity(3), Matrix.Identity(3), scanner_key,
    )
    x, y, z = np.asarray(vertices[1:]).T
    span_x = np.ptp(np.degrees(np.arctan2(x, y)))
    span_z = np.ptp(np.degrees(np.arctan2(z, y)))
    assert np.allclose((span_x, span_z), expected_xz, atol=1e-4)
    print(f'{scanner_key}: {span_x:.2f}° local X × {span_z:.2f}° local Z', flush=True)
