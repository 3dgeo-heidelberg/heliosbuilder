"""First run HELIOS++ setup, without blocking Blender's UI."""

import subprocess

import bpy

from . import helios_runtime as runtime


_process = None
_status = ""
_installed_this_session = False


def setup_log():
    return runtime.runtime_paths()[0] / "setup.log"


def poll_setup():
    global _process, _status, _installed_this_session

    if _process is None:
        return None
    result = _process.poll()
    if result is None:
        return 0.5

    _process = None
    _installed_this_session = result == 0 and runtime.runtime_installed()
    _status = (
        "Setup complete. Restart Blender."
        if _installed_this_session
        else "Setup failed. See the setup log."
    )
    for window_manager in bpy.data.window_managers:
        for window in window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    return None


class HELIOS_OT_setup_dependencies(bpy.types.Operator):
    bl_idname = "helios.setup_dependencies"
    bl_label = "Set up heliosbuilder"
    bl_description = "Download and install HELIOS++ and its dependencies using Blender's Python"

    def execute(self, context):
        global _process, _status

        if _process is not None or _installed_this_session:
            return {'CANCELLED'}
        if not bpy.app.online_access:
            self.report({'WARNING'}, "Enable Allow Online Access in Blender Preferences first.\n" \
            "Edit > Preferences > Get Extensions > Allow Online Access")
            return {'CANCELLED'}

        try:
            log = setup_log()
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("w", encoding="utf-8") as output:
                _process = subprocess.Popen(
                    [str(runtime.bundled_python()), "-I", runtime.__file__, "--install-only"],
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except OSError as error:
            _status = ""
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        _status = "Installing HELIOS++... \nThis may take a few minutes."
        bpy.app.timers.register(poll_setup, first_interval=0.5, persistent=True)
        return {'FINISHED'}


def draw_setup(layout, import_error):
    if _status:
        for line in _status.splitlines():
            layout.label(text=line)
    elif runtime.runtime_installed():
        layout.label(text="HELIOS++ could not load", icon='ERROR')
        layout.label(text=import_error)

    if _process is not None or _installed_this_session:
        return
    if not bpy.app.online_access:
        layout.label(text="Enable Allow Online Access to download HELIOS++.", icon='INFO')
    else:
        layout.operator(HELIOS_OT_setup_dependencies.bl_idname, icon='IMPORT')
    if _status and setup_log().is_file():
        layout.operator("wm.path_open", text="Open setup log").filepath = str(setup_log())
