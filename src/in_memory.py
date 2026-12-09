from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import xml.etree.ElementTree as ET

import numpy as np

LIVE_PREVIEW_PERIOD_SECONDS = 1/24
LIVE_PREVIEW_VOXEL_SIZE = 0.10


class SurveyCancelled(RuntimeError):
    """Raised after a cancelled survey has stopped and its output is removed."""


def _remove_cancelled_result(base_output_dir, result_dir):
    base_output_dir = Path(base_output_dir).resolve()
    result_dir = Path(result_dir).resolve()
    if result_dir.parent != base_output_dir:
        raise RuntimeError(
            f"Refusing to remove unexpected survey directory: {result_dir}"
        )
    if result_dir.exists():
        shutil.rmtree(result_dir)


@dataclass
class MaterialSnapshot:
    name: str
    triangle_indices: np.ndarray
    diffuse_components: tuple
    specular_components: tuple
    settings: dict = field(default_factory=dict)


@dataclass
class MeshSnapshot:
    name: str
    vertices: np.ndarray
    triangles: np.ndarray
    materials: list = field(default_factory=list)


@dataclass
class LegSnapshot:
    name: str
    position: tuple
    platform_mode: str
    optics_type: str
    advanced_enabled: bool
    max_duration: float
    head_rotation: float
    rotation_start_angle: float
    rotation_stop_angle: float
    pulse_frequency: int
    scan_angle: float
    min_vertical_angle: float
    max_vertical_angle: float
    scan_frequency: float
    vertical_resolution: float
    horizontal_resolution: float
    beam_divergence_angle: float


@dataclass
class ScannerMountSnapshot:
    position: tuple
    rotation_degrees: tuple
    platform_type: str


@dataclass
class SurveySnapshot:
    scanner_name: str
    platform_name: str
    meshes: list
    legs: list
    output_dir: str
    output_format: str
    verbosity: str
    max_preview_points: int
    scanner_mount: ScannerMountSnapshot | None = None
    trajectory: np.ndarray | None = None
    scene_xml: str | None = None


@dataclass
class RunResult:
    output_dir: Path
    point_clouds: tuple


def _scene_part_from_buffers(mesh_snapshot):
    try:
        import _helios
        from helios.scene import ScenePart
    except ImportError as exc:
        raise RuntimeError(f"HELIOS runtime unavailable: {exc}") from exc

    buffer_bridge = getattr(_helios, "read_open3d_mesh_scene_part", None)
    if buffer_bridge is None:
        raise RuntimeError(
            "This HELIOS build does not expose the in-memory triangle-mesh bridge."
        )

    vertices = np.ascontiguousarray(mesh_snapshot.vertices, dtype=np.float64)
    triangles = np.ascontiguousarray(mesh_snapshot.triangles, dtype=np.int32)
    cpp_part = buffer_bridge(
        vertices,
        triangles,
        None,
        None,
        None,
        None,
        "z",
    )
    return ScenePart._from_cpp(cpp_part)


def _helios_material(material_snapshot):
    from helios.scene import Material

    settings = material_snapshot.settings
    parameters = {
        "name": material_snapshot.name,
        "diffuse_components": np.asarray(
            material_snapshot.diffuse_components,
            dtype=np.float64,
        ),
        "specular_components": np.asarray(
            material_snapshot.specular_components,
            dtype=np.float64,
        ),
    }
    if "helios_reflectance" in settings:
        parameters["reflectance"] = float(settings["helios_reflectance"])
    if "helios_classification" in settings:
        parameters["classification"] = int(settings["helios_classification"])
    spectra = settings.get("helios_spectra", "")
    if spectra and spectra.upper() != "NONE":
        parameters["spectra"] = spectra
    if "helios_isGround" in settings:
        parameters["is_ground"] = str(settings["helios_isGround"]).lower() == "true"
    return Material(**parameters)


def _build_scene(mesh_snapshots):
    import helios
    import _helios

    scene_parts = []
    for mesh_snapshot in mesh_snapshots:
        scene_part = _scene_part_from_buffers(mesh_snapshot)
        triangle_count = len(mesh_snapshot.triangles)
        for material_snapshot in mesh_snapshot.materials:
            material = _helios_material(material_snapshot)
            indices = np.asarray(
                material_snapshot.triangle_indices,
                dtype=np.int64,
            ).tolist()
            if len(indices) == triangle_count:
                scene_part.update_material(material)
            elif indices:
                # The Python indices helper repeatedly copies the full primitive list.
                _helios.apply_material_to_primitives_indices(
                    scene_part._cpp_object, material._cpp_object, indices,
                )
        scene_parts.append(scene_part)

    return helios.StaticScene(scene_parts=scene_parts)


def _build_scanner_settings(leg):
    import helios

    parameters = {
        "trajectory_time_interval": 0.01 * helios.units.s,
    }
    if leg.advanced_enabled:
        parameters["pulse_frequency"] = leg.pulse_frequency * helios.units.Hz
        parameters["scan_angle"] = leg.scan_angle * helios.units.deg
        if leg.vertical_resolution != 0.0:
            parameters["vertical_resolution"] = (
                leg.vertical_resolution * helios.units.deg
            )
        else:
            parameters["scan_frequency"] = leg.scan_frequency * helios.units.Hz

        if leg.horizontal_resolution != 0.0:
            parameters["horizontal_resolution"] = (
                leg.horizontal_resolution * helios.units.deg
            )
        else:
            parameters["head_rotation"] = (
                leg.head_rotation * helios.units.deg / helios.units.s
            )
    elif leg.optics_type != "risley":
        parameters["head_rotation"] = (
            leg.head_rotation * helios.units.deg / helios.units.s
        )

    parameters.update(
        rotation_start_angle=leg.rotation_start_angle * helios.units.deg,
        rotation_stop_angle=leg.rotation_stop_angle * helios.units.deg,
        min_vertical_angle=leg.min_vertical_angle * helios.units.deg,
        max_vertical_angle=leg.max_vertical_angle * helios.units.deg,
    )
    if leg.advanced_enabled:
        parameters["beam_divergence_angle"] = (
            leg.beam_divergence_angle * helios.units.rad
        )

    return helios.ScannerSettings(**parameters)


def write_platform_xml(path, scanner_mount, platform_id="helios_builder_platform"):
    """Write a minimal HELIOS platform containing the Blender scanner mount."""
    root = ET.Element("document")
    platform = ET.SubElement(
        root,
        "platform",
        {
            "id": platform_id,
            "name": "HELIOS Builder Platform",
            "type": scanner_mount.platform_type,
        },
    )
    position = scanner_mount.position
    mount = ET.SubElement(
        platform,
        "scannerMount",
        {
            "x": f"{position[0]:.12g}",
            "y": f"{position[1]:.12g}",
            "z": f"{position[2]:.12g}",
            "rotations": "global",
        },
    )
    for axis, angle in zip("xyz", scanner_mount.rotation_degrees):
        ET.SubElement(
            mount,
            "rot",
            {"axis": axis, "angle_deg": f"{angle:.12g}"},
        )

    tree = ET.ElementTree(root)
    ET.indent(tree, space="    ")
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return Path(path)


def _trajectory_time_bounds(trajectory):
    if trajectory is None:
        return None
    if len(trajectory) < 2:
        raise ValueError("A moving platform trajectory requires at least two samples.")

    times = np.asarray(trajectory["t"], dtype=np.float64)
    if not np.all(np.isfinite(times)):
        raise ValueError("The platform trajectory contains invalid times.")
    if np.any(np.diff(times) <= 0.0):
        raise ValueError("Platform trajectory times must be strictly increasing.")
    return float(times[0]), float(times[-1])


def _load_platform(platform_name, scanner_mount, trajectory=None):
    import helios

    if scanner_mount is None:
        if trajectory is not None:
            raise ValueError(
                "An interpolated platform requires a scanner mount definition."
            )
        return helios.platform_from_name(platform_name)

    with TemporaryDirectory(prefix="helios_builder_platform_") as temp_dir:
        platform_path = Path(temp_dir) / "platform.xml"
        write_platform_xml(platform_path, scanner_mount)
        if trajectory is not None:
            return helios.Platform.load_interpolate_platform(
                trajectory=trajectory,
                platform_file=platform_path,
                platform_id="helios_builder_platform",
                is_roll_pitch_yaw_in_radians=False,
            )
        return helios.Platform.from_xml(
            platform_file=platform_path,
            platform_id="helios_builder_platform",
        )


def _build_survey(
    scanner_name,
    platform_name,
    legs,
    scene=None,
    scanner_mount=None,
    trajectory=None,
):
    import helios

    if scene is None:
        scene = helios.StaticScene()

    trajectory_time_bounds = _trajectory_time_bounds(trajectory)
    survey = helios.Survey(
        scanner=helios.scanner_from_name(scanner_name),
        platform=_load_platform(platform_name, scanner_mount, trajectory),
        scene=scene,
    )

    if trajectory_time_bounds is not None:
        if len(legs) != 1:
            raise ValueError("An interpolated survey requires exactly one moving platform.")
        survey.add_leg(
            scanner_settings=_build_scanner_settings(legs[0]),
            trajectory_settings=helios.TrajectorySettings(
                start_time=trajectory_time_bounds[0],
                end_time=trajectory_time_bounds[1],
            ),
        )
        return survey

    for leg in legs:
        leg_parameters = {
            "scanner_settings": _build_scanner_settings(leg),
            "x": leg.position[0],
            "y": leg.position[1],
            "z": leg.position[2],
        }
        if leg.max_duration > 0.0:
            leg_parameters["max_duration"] = leg.max_duration * helios.units.s
        survey.add_leg(**leg_parameters)

    return survey


def validate_survey_configuration(
    scanner_name,
    platform_name,
    legs,
    scanner_mount=None,
    trajectory=None,
):
    """Run HELIOS's preflight checks without finalizing or running a scene."""
    from helios.utils import check_integrate_survey_and_legs

    survey = _build_survey(
        scanner_name,
        platform_name,
        legs,
        scanner_mount=scanner_mount,
        trajectory=trajectory,
    )
    check_integrate_survey_and_legs(survey)

    # HELIOS currently checks this only when SurveyPlayback starts.
    for source_leg, survey_leg in zip(legs, survey.legs):
        settings = survey_leg.scanner_settings
        if (
            source_leg.platform_mode == "TLS"
            and float(settings.max_duration) <= 0.0
            and abs(float(settings.head_rotation)) <= 1e-12
        ):
            raise RuntimeError(
                f"{source_leg.name}: No platform movement, scanner head rotation "
                "or maximum duration set. Simulation would run indefinitely."
            )


def run_survey(
    snapshot,
    preview_callback=None,
    cancel_event=None,
    progress_callback=None,
):
    import helios

    if snapshot.output_format not in {"LAS", "LAZ", "XYZ"}:
        raise ValueError("In-memory runs require LAS, LAZ, or XYZ point-cloud output.")

    scene = (
        helios.DynamicScene.from_xml(snapshot.scene_xml)
        if snapshot.scene_xml is not None
        else _build_scene(snapshot.meshes)
    )
    survey = _build_survey(
        snapshot.scanner_name,
        snapshot.platform_name,
        snapshot.legs,
        scene=scene,
        scanner_mount=snapshot.scanner_mount,
        trajectory=snapshot.trajectory,
    )

    callbacks = []
    cancelled_output_path = None
    if (
        cancel_event is not None
        or preview_callback is not None
        or progress_callback is not None
    ):
        from helios.callbacks import (
            HookEndOfLegPolicy,
            HookPayload,
            HookPoint,
            SurveyHook,
        )

    if cancel_event is not None or progress_callback is not None:
        def status_hook(context, measurements, trajectories):
            nonlocal cancelled_output_path
            if progress_callback is not None:
                progress_callback(getattr(context, "survey_progress", 0.0))
            if cancel_event is not None and cancel_event.is_set():
                cancelled_output_path = getattr(context, "output_path", "")
                raise SurveyCancelled("HELIOS++ survey cancelled.")

        callbacks.append(
            SurveyHook(
                point=HookPoint.SIM_TIME_PERIODIC,
                callback=status_hook,
                barrier=False,
                payload=HookPayload.METADATA_ONLY,
                period=LIVE_PREVIEW_PERIOD_SECONDS,
            )
        )

    if preview_callback is not None:

        max_preview_points = max(1, int(snapshot.max_preview_points))
        seen_voxels = set()
        final_points = np.empty((0, 3), dtype=np.float32)
        final_times = np.empty((0,), dtype=np.float64)
        measurement_count = 0
        random_generator = np.random.default_rng(0)

        def preview_hook(context, measurements, trajectories):
            nonlocal final_points, final_times, measurement_count

            preview_callback(
                None,
                None,
                progress_time=getattr(context, "sim_time_s", None),
            )
            if measurements is None or len(measurements) == 0:
                return

            positions = np.asarray(measurements["position"], dtype=np.float64)
            times = np.asarray(measurements["gps_time"], dtype=np.float64)

            fill_count = min(
                max_preview_points - len(final_points),
                len(positions),
            )
            if fill_count > 0:
                final_points = np.concatenate((
                    final_points,
                    np.asarray(positions[:fill_count], dtype=np.float32),
                ))
                final_times = np.concatenate((
                    final_times,
                    np.asarray(times[:fill_count], dtype=np.float64),
                ))

            remaining_count = len(positions) - fill_count
            if remaining_count > 0:
                seen_before_remaining = measurement_count + fill_count
                population_sizes = np.arange(
                    seen_before_remaining + 1,
                    seen_before_remaining + remaining_count + 1,
                    dtype=np.float64,
                )
                slots = (
                    random_generator.random(remaining_count) * population_sizes
                ).astype(np.int64)
                candidates = np.flatnonzero(slots < max_preview_points)
                if len(candidates) > 0:
                    reverse_candidates = candidates[::-1]
                    _, unique_indices = np.unique(
                        slots[reverse_candidates],
                        return_index=True,
                    )
                    candidates = reverse_candidates[unique_indices]
                    reservoir_slots = slots[candidates]
                    source_indices = fill_count + candidates
                    final_points[reservoir_slots] = positions[source_indices]
                    final_times[reservoir_slots] = times[source_indices]

            measurement_count += len(positions)
            if len(seen_voxels) >= max_preview_points:
                seen_voxels.clear()

            voxel_indices = np.floor(
                positions / LIVE_PREVIEW_VOXEL_SIZE
            ).astype(np.int64)
            first_indices = np.unique(
                voxel_indices,
                axis=0,
                return_index=True,
            )[1]

            selected = []
            for index in first_indices:
                voxel = tuple(voxel_indices[index])
                if voxel in seen_voxels:
                    continue
                seen_voxels.add(voxel)
                selected.append(index)
                if len(seen_voxels) >= max_preview_points:
                    break

            if selected:
                preview_callback(
                    np.ascontiguousarray(positions[selected], dtype=np.float32),
                    np.ascontiguousarray(times[selected], dtype=np.float64),
                )

        callbacks.append(
            SurveyHook(
                point=HookPoint.SIM_TIME_PERIODIC,
                callback=preview_hook,
                barrier=False,
                payload=HookPayload.SINCE_LAST,
                end_of_leg_policy=HookEndOfLegPolicy.FLUSH,
                sim_time=0.0,
                period=LIVE_PREVIEW_PERIOD_SECONDS,
            )
        )

    output_dir = Path(snapshot.output_dir)
    try:
        result_dir = Path(
            survey.run(
                output_settings=helios.OutputSettings(
                    format=helios.OutputFormat[snapshot.output_format],
                    output_dir=output_dir,
                ),
                verbosity=helios.LogVerbosity[snapshot.verbosity],
                progressbar=helios.ProgressBarStrategy.NONE,
                log_file=False,
                write_waveform=False,
                write_pulse=False,
                callbacks=tuple(callbacks),
                live=False,
            )
        )
    except SurveyCancelled:
        if cancelled_output_path:
            _remove_cancelled_result(
                output_dir,
                Path(cancelled_output_path).parent,
            )
        raise

    if cancel_event is not None and cancel_event.is_set():
        _remove_cancelled_result(output_dir, result_dir)
        raise SurveyCancelled("HELIOS++ survey cancelled.")
    if progress_callback is not None:
        progress_callback(100.0)

    suffix = f".{snapshot.output_format.lower()}"
    point_clouds = tuple(
        sorted(path for path in result_dir.iterdir() if path.suffix.lower() == suffix)
    )
    if preview_callback is not None:
        final_progress_time = (
            float(snapshot.trajectory["t"][-1])
            if snapshot.trajectory is not None and len(snapshot.trajectory) > 0
            else None
        )
        preview_callback(
            final_points,
            final_times,
            replace=True,
            progress_time=final_progress_time,
        )
    return RunResult(output_dir=result_dir, point_clouds=point_clouds)
