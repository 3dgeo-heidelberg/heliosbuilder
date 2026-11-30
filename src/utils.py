import os
import math
import bpy
import xml.etree.ElementTree as ET
import json
import csv
import numpy as np
import re
import shutil
import subprocess
from importlib import resources
from mathutils import Matrix, Vector

try:
    from helios.platforms import PLATFORM_REGISTRY
    from helios.scanner import SCANNER_REGISTRY
    from helios.scanner import ScannerSettings, scanner_from_name
    from helios.scene import Material as HeliosMaterial
    from helios.settings import LogVerbosity, OutputFormat
    from helios.validation import validate_xml_file
except ImportError as exc:
    PLATFORM_REGISTRY = {}
    SCANNER_REGISTRY = {}
    HELIOS_IMPORT_ERROR = str(exc)
    ScannerSettings = None
    scanner_from_name = None
    HeliosMaterial = None
    LogVerbosity = None
    OutputFormat = None
    validate_xml_file = None
else:
    HELIOS_IMPORT_ERROR = ""


ADDON_MODULE_NAME = __package__ or __name__.rpartition(".")[0] or __name__

SCENE_PART_LOADERS = {"objloader", "geotiffloader", "xyzloader", "detailedvoxels"}
NON_OBJ_SCENE_PART_LOADERS = SCENE_PART_LOADERS - {"objloader"}
MAX_TERRAIN_PREVIEW_DIMENSION = 256
MAX_VOXEL_PREVIEW_CELLS = 30000
SCENE_PREVIEW_RECENTER_THRESHOLD = 10000.0
SCANNER_FOV_PREVIEW_PROP = "helios_scanner_fov_preview"
SCANNER_FOV_PREVIEW_PLATFORM_PROP = "helios_scanner_fov_platform"
SCANNER_FOV_PREVIEW_MATERIAL = "HELIOS Scanner FOV Preview"
SCANNER_MOUNT_PROP = "helios_scanner_mount"
SCANNER_MOUNT_NAME_PROP = "helios_scanner_mount_name"
HELIOS_MTL_KEYS = (
    "helios_reflectance",
    "helios_classification",
    "helios_spectra",
    "helios_isGround",
)
HELIOS_OBJECT_SETTINGS_KEY = "__all__"
_ENUM_ITEM_CACHE = {}
_SCANNER_FOV_MOUNT_SIGNATURE = None
SUPPORTED_PLATFORM_KEYS = ("tripod", "simple_linearpath")
FIXED_FOV_HALF_ANGLES = {
    "livox_mid40": (19.2, 19.2),
    "livox_mid70": (35.2, 35.2),
    "livox_mid70_als": (35.2, 35.2),
    "livox_mid100": (49.2, 19.2),
    # The ALS profile rotates the three Mid-100 channels around local X.
    "livox_mid100_als": (19.2, 49.2),
    # DJI's nominal FOV as half-angles along HELIOS-local X and Z.
    # The L2's horizontal sweep is along local Z in the HELIOS beam model.
    # https://enterprise.dji.com/zenmuse-l2/faq
    "dji_zenmuse_l2_repetitive": (1.5, 35.0),
    "dji_zenmuse_l2_non_repetitive": (37.5, 35.0),
}

_BBOX_QUERY_SCRIPT = """
import json
import sys
from helios.scene import ScenePart


def as_bool(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


payload = json.loads(sys.argv[1])
loader_type = payload["loader_type"]
asset_path = payload["asset_path"]
params = payload["params"]

if loader_type == "geotiffloader":
    scene_part = ScenePart.from_tiff(asset_path)
elif loader_type == "xyzloader":
    scene_part = ScenePart.from_xyz(
        asset_path,
        voxel_size=float(params.get("voxelSize", 1.0)),
        separator=params.get("separator") or None,
        estimate_normals=as_bool(params.get("estimateNormals", False)),
        snap_neighbor_normal=as_bool(params.get("snapNeighborNormal", False)),
    )
elif loader_type == "detailedvoxels":
    intersection_argument = params.get("intersectionArgument")
    scene_part = ScenePart.from_vox(
        asset_path,
        intersection_mode=params.get("intersectionMode", "transmittive"),
        intersection_argument=float(intersection_argument) if intersection_argument else None,
        random_shift=as_bool(params.get("randomShift", False)),
        ladlut_path=params.get("ladlut") or None,
    )
else:
    raise ValueError(f"Unsupported loader type: {loader_type}")

lower, upper = scene_part.bbox.bounds
print(json.dumps({"bounds": [list(lower), list(upper)]}))
"""

_GEOTIFF_PREVIEW_SCRIPT = """
import json
import math
import sys
from PIL import Image
import numpy as np


payload = json.loads(sys.argv[1])
asset_path = payload["asset_path"]
max_dimension = max(2, int(payload["max_dimension"]))

image = Image.open(asset_path)
array = np.asarray(image, dtype=np.float64)
if array.ndim > 2:
    array = array[..., 0]

height, width = array.shape
step = max(1, int(math.ceil(max(width, height) / max_dimension)))
row_indices = list(range(0, height, step))
column_indices = list(range(0, width, step))

if row_indices[-1] != height - 1:
    row_indices.append(height - 1)
if column_indices[-1] != width - 1:
    column_indices.append(width - 1)

tags = getattr(image, "tag_v2", None) or {}
scale_tag = tags.get(33550)
tiepoint_tag = tags.get(33922)
nodata_tag = tags.get(42113)

nodata_value = None
if nodata_tag is not None:
    try:
        nodata_value = float(nodata_tag)
    except (TypeError, ValueError):
        nodata_value = None

if scale_tag and len(scale_tag) >= 2 and tiepoint_tag and len(tiepoint_tag) >= 6:
    pixel_scale_x = float(scale_tag[0])
    pixel_scale_y = float(scale_tag[1])
    raster_x, raster_y, _, world_x, world_y, _ = [float(value) for value in tiepoint_tag[:6]]
else:
    pixel_scale_x = 1.0
    pixel_scale_y = 1.0
    raster_x = 0.0
    raster_y = 0.0
    world_x = 0.0
    world_y = 0.0


def world_coordinates(row_index, column_index):
    x = world_x + (column_index - raster_x) * pixel_scale_x
    y = world_y - (row_index - raster_y) * pixel_scale_y
    return x, y


vertices = []
vertex_indices = {}

for sampled_row_index, row in enumerate(row_indices):
    for sampled_column_index, column in enumerate(column_indices):
        elevation = float(array[row, column])
        if not np.isfinite(elevation):
            continue
        if nodata_value is not None and np.isclose(elevation, nodata_value):
            continue

        x, y = world_coordinates(row, column)
        vertex_indices[(sampled_row_index, sampled_column_index)] = len(vertices)
        vertices.append([x, y, elevation])

faces = []
for row in range(len(row_indices) - 1):
    for column in range(len(column_indices) - 1):
        quad = [
            vertex_indices.get((row, column)),
            vertex_indices.get((row, column + 1)),
            vertex_indices.get((row + 1, column + 1)),
            vertex_indices.get((row + 1, column)),
        ]
        if any(index is None for index in quad):
            continue
        faces.append(quad)

print(json.dumps({"vertices": vertices, "faces": faces, "sample_step": step}, separators=(",", ":")))
"""


def get_addon_preferences(context):
    """Return this add-on's persisted preferences, if Blender exposes them."""
    addon = context.preferences.addons.get(ADDON_MODULE_NAME)
    if addon is None:
        return None
    return addon.preferences


def get_persisted_helios_root(context):
    """Return the stored survey output directory from add-on preferences."""
    preferences = get_addon_preferences(context)
    if preferences is None:
        return ""
    return preferences.helios_root


def set_persisted_helios_root(context, root_path):
    """Store the survey output directory in add-on preferences."""
    preferences = get_addon_preferences(context)
    if preferences is not None:
        preferences.helios_root = root_path


def format_helios_float(value):
    """Format a numeric HELIOS material value without unnecessary noise."""
    return f"{float(value):.10g}"


def get_helios_material_settings(owner):
    """Collect enabled HELIOS material settings from a Blender data block."""
    if owner is None or not getattr(owner, "helios_material_enabled", False):
        return {}

    settings = {}
    if getattr(owner, "helios_use_reflectance", False):
        settings["helios_reflectance"] = format_helios_float(owner.helios_reflectance)
    if getattr(owner, "helios_use_classification", False):
        settings["helios_classification"] = str(int(owner.helios_classification))
    if getattr(owner, "helios_use_spectra", False) and owner.helios_spectra:
        settings["helios_spectra"] = owner.helios_spectra
    if getattr(owner, "helios_use_is_ground", False):
        settings["helios_isGround"] = str(bool(owner.helios_is_ground)).lower()

    return settings


def get_output_format_items(self, context):
    if OutputFormat is None:
        return [('NONE', "HELIOS unavailable", HELIOS_IMPORT_ERROR)]
    return [(item.name, item.name, f"HELIOS output format: {item.value}") for item in OutputFormat]


def get_log_verbosity_items(self, context):
    if LogVerbosity is None:
        return [('NONE', "HELIOS unavailable", HELIOS_IMPORT_ERROR)]
    return [(item.name, item.name.replace("_", " ").title(), item.__doc__ or "") for item in LogVerbosity]


def get_helios_model_default(model_class, field_name, fallback):
    """Read a HELIOS model default while keeping Blender-safe finite values."""
    if model_class is None:
        return fallback
    try:
        value = getattr(model_class(), field_name)
        value = float(value) if isinstance(fallback, float) else int(value)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return fallback
    if isinstance(value, float) and not math.isfinite(value):
        return fallback
    return value


def get_scanner_setting_default(field_name, fallback):
    return get_helios_model_default(ScannerSettings, field_name, fallback)


def get_material_default(field_name, fallback):
    return get_helios_model_default(HeliosMaterial, field_name, fallback)


def get_spectra_items(self, context):
    items = []
    try:
        spectra_dir = resources.files("helios").joinpath("data/spectra")
        for entry in spectra_dir.iterdir():
            if entry.name.lower().endswith(".txt"):
                items.append((entry.name, entry.name.removesuffix(".txt").replace("_", " ").title(), entry.name))
    except (ModuleNotFoundError, FileNotFoundError, TypeError):
        pass
    return sorted(items, key=lambda item: item[1].casefold()) or [('NONE', "No spectra found", "")]


def has_helios_material_settings(owner):
    """Return whether a Blender data block has settings to write to HELIOS."""
    return bool(get_helios_material_settings(owner))


def get_material_name_aliases(material):
    """Return Blender/OBJ exporter material-name variants used for matching."""
    if material is None:
        return set()

    names = {
        material.name,
        bpy.path.clean_name(material.name),
        material.name.replace(" ", "_"),
    }
    return {name for name in names if name}


def collect_helios_material_settings_for_object(obj):
    """Build an exported-material-name map for one Blender object."""
    settings_by_material_name = {}
    object_settings = get_helios_material_settings(obj)
    if object_settings:
        settings_by_material_name[HELIOS_OBJECT_SETTINGS_KEY] = object_settings

    for slot in obj.material_slots:
        material_settings = get_helios_material_settings(slot.material)
        if not material_settings:
            continue

        for material_name in get_material_name_aliases(slot.material):
            settings_by_material_name[material_name] = material_settings

    return settings_by_material_name


def ensure_export_material_for_helios_object_settings(obj):
    """Create a temporary material when object-level settings need one."""
    if obj.type != 'MESH' or obj.data is None:
        return None
    if not has_helios_material_settings(obj):
        return None
    if obj.data.materials:
        return None

    material_name = f"HELIOS_{bpy.path.clean_name(obj.name)}" or "HELIOS_Material"
    material = bpy.data.materials.new(material_name)
    material.diffuse_color = (0.8, 0.8, 0.8, 1.0)
    polygon_material_indices = [polygon.material_index for polygon in obj.data.polygons]
    obj.data.materials.append(material)

    for polygon in obj.data.polygons:
        polygon.material_index = 0

    return {
        "material": material,
        "polygon_material_indices": polygon_material_indices,
    }


def restore_temporary_export_material(obj, temporary_material):
    """Undo ensure_export_material_for_helios_object_settings()."""
    if temporary_material is None:
        return

    polygon_material_indices = temporary_material["polygon_material_indices"]
    for polygon, material_index in zip(obj.data.polygons, polygon_material_indices):
        polygon.material_index = material_index

    material = temporary_material["material"]
    material_index = obj.data.materials.find(material.name)
    if material_index != -1:
        obj.data.materials.pop(index=material_index)
    if material.users == 0:
        bpy.data.materials.remove(material)


def get_obj_material_library_paths(obj_path):
    """Return material-library paths referenced by an exported OBJ file."""
    material_library_paths = []
    obj_dir = os.path.dirname(obj_path)

    if not os.path.exists(obj_path):
        return material_library_paths

    with open(obj_path, "r", encoding="utf-8", errors="ignore") as obj_file:
        for line in obj_file:
            stripped_line = line.strip()
            if not stripped_line.startswith("mtllib "):
                continue

            material_library = stripped_line[len("mtllib "):].strip()
            if material_library:
                material_library_paths.append(os.path.join(obj_dir, material_library))

    return material_library_paths


def get_settings_for_mtl_material(material_name, settings_by_material_name):
    """Resolve HELIOS settings for one exported MTL material block."""
    settings = {}
    settings.update(settings_by_material_name.get(material_name, {}))
    settings.update(settings_by_material_name.get(HELIOS_OBJECT_SETTINGS_KEY, {}))
    return settings


def import_helios_material_settings(obj_path, imported_objects, mtl_cache, material_cache=None):
    """Restore HELIOS MTL values on imported materials, without inspecting geometry."""
    settings_by_name = {}
    definitions_by_name = {}
    if material_cache is None:
        material_cache = {}
    for mtl_path in get_obj_material_library_paths(obj_path):
        mtl_path = os.path.abspath(mtl_path)
        if mtl_path not in mtl_cache:
            materials = {}
            definitions = {}
            settings = None
            definition = None
            try:
                with open(mtl_path, encoding="utf-8", errors="ignore") as mtl_file:
                    for line in mtl_file:
                        fields = line.partition("#")[0].strip().split(maxsplit=1)
                        if len(fields) != 2:
                            continue
                        key, value = fields
                        if key == "newmtl":
                            settings = materials.setdefault(value, {})
                            definition = definitions.setdefault(value, [])
                        elif settings is not None:
                            definition.append((key, value))
                            if key.startswith("map_") or key in {"bump", "disp", "decal", "refl", "norm"}:
                                definition.append(("texture_directory", os.path.dirname(mtl_path)))
                            if key in HELIOS_MTL_KEYS:
                                settings[key] = value
            except OSError as exc:
                print(f"Could not read HELIOS material settings from {mtl_path}: {exc}")
            mtl_cache[mtl_path] = (materials, definitions)
        materials, definitions = mtl_cache[mtl_path]
        settings_by_name.update(materials)
        definitions_by_name.update(definitions)

    fields = {
        "helios_reflectance": ("helios_reflectance", "helios_use_reflectance", float),
        "helios_classification": ("helios_classification", "helios_use_classification", int),
        "helios_spectra": ("helios_spectra", "helios_use_spectra", str),
        "helios_isGround": ("helios_is_ground", "helios_use_is_ground", lambda value: {"true": True, "false": False, "1": True, "0": False}[value.lower()]),
    }
    slots = [
        slot
        for obj in imported_objects
        for slot in obj.material_slots
        if slot.material is not None
    ]
    materials = set()
    for slot in slots:
        material = slot.material
        name = material.name
        if name not in definitions_by_name:
            name = re.sub(r"\.\d{3,}$", "", name)
        if name in definitions_by_name:
            # Separate OBJ exports can repeat the same material in different MTL files.
            key = (name, tuple(definitions_by_name[name]))
            shared = material_cache.setdefault(key, material)
            if shared != material:
                slot.material = shared
                if material.users == 0:
                    bpy.data.materials.remove(material)
                material = shared
        materials.add(material)
    for material in materials:
        settings = settings_by_name.get(material.name)
        if settings is None:
            # Blender appends .001, .002, etc. when a material name already exists.
            settings = settings_by_name.get(re.sub(r"\.\d{3,}$", "", material.name), {})
        for key, value in settings.items():
            attribute, toggle, convert = fields[key]
            try:
                setattr(material, attribute, convert(value))
            except (ValueError, TypeError, KeyError) as exc:
                print(f"Skipping {key} on material {material.name}: {exc}")
                continue
            setattr(material, toggle, True)
            material.helios_material_enabled = True


def patch_mtl_file_with_helios_material_settings(mtl_path, settings_by_material_name):
    """Write HELIOS-specific material settings into one exported MTL file."""
    if not os.path.exists(mtl_path) or not settings_by_material_name:
        return False

    with open(mtl_path, "r", encoding="utf-8", errors="ignore") as mtl_file:
        lines = mtl_file.read().splitlines()

    patched_lines = []
    current_material_name = None
    changed = False

    def append_helios_settings():
        nonlocal changed
        if current_material_name is None:
            return

        settings = get_settings_for_mtl_material(
            current_material_name,
            settings_by_material_name,
        )
        if not settings:
            return

        for key in HELIOS_MTL_KEYS:
            if key in settings:
                patched_lines.append(f"{key} {settings[key]}")
                changed = True

    for line in lines:
        stripped_line = line.strip()
        line_key = stripped_line.split(maxsplit=1)[0] if stripped_line else ""

        if line_key == "newmtl":
            append_helios_settings()
            patched_lines.append(line)
            current_material_name = stripped_line.split(maxsplit=1)[1] if " " in stripped_line else ""
            continue

        if current_material_name is not None and line_key in HELIOS_MTL_KEYS:
            changed = True
            continue

        patched_lines.append(line)

    append_helios_settings()

    if changed:
        with open(mtl_path, "w", encoding="utf-8", newline="\n") as mtl_file:
            mtl_file.write("\n".join(patched_lines) + "\n")

    return changed


def patch_obj_materials_with_helios_settings(obj_path, obj):
    """Patch all MTL libraries referenced by an exported OBJ for HELIOS."""
    settings_by_material_name = collect_helios_material_settings_for_object(obj)
    if not settings_by_material_name:
        return []

    patched_material_libraries = []
    for mtl_path in get_obj_material_library_paths(obj_path):
        if patch_mtl_file_with_helios_material_settings(mtl_path, settings_by_material_name):
            patched_material_libraries.append(mtl_path)

    return patched_material_libraries


def get_platform_items(self, context):
    """Populate supported platforms from the registry bundled with HELIOS."""
    items = []
    for platform_key in SUPPORTED_PLATFORM_KEYS: # We only support simple platforms for now
        if platform_key not in PLATFORM_REGISTRY:
            continue
        platform = get_platform_definition("", platform_key)
        display_name = platform.get("name") if platform is not None else platform_key
        platform_type = platform.get("type") if platform is not None else ""
        description = f"HELIOS platform type: {platform_type}" if platform_type else ""
        items.append((platform_key, display_name or platform_key, description))

    if not items:
        items = [('NONE', "HELIOS unavailable", HELIOS_IMPORT_ERROR)]
    
    return items


def get_scanner_items(self, context):
    """Populate scanners from the registry bundled with HELIOS."""
    items = []
    for scanner, scanner_definition in SCANNER_REGISTRY.items():
        scanner_xml_path, scanner_id = scanner_definition
        scanner_element = get_scanner_definition("", scanner)
        display_name = (
            scanner_element.get("name")
            if scanner_element is not None
            else scanner_id
        )
        family = get_scanner_family(scanner)
        label = f"{display_name or scanner} ({family})"
        items.append((scanner, label, f"HELIOS scanner id: {scanner_id}"))

    if not items:
        return [('NONE', "HELIOS unavailable", HELIOS_IMPORT_ERROR)]

    return sorted(items, key=lambda item: item[1].casefold())


def get_scanner_definition_path(root_path, scanner_key):
    """Return the bundled XML resource path and id for a scanner key."""
    if scanner_key not in SCANNER_REGISTRY:
        return None, None

    scanner_xml_path, scanner_id = SCANNER_REGISTRY[scanner_key]
    try:
        resource_path = resources.files("helios").joinpath(scanner_xml_path)
    except (ModuleNotFoundError, TypeError):
        return None, None
    return os.fspath(resource_path), scanner_id


def get_scanner_definition(root_path, scanner_key):
    """Load the scanner XML element for the selected predefined scanner."""
    scanner_path, scanner_id = get_scanner_definition_path(root_path, scanner_key)
    if not scanner_path or not os.path.exists(scanner_path):
        return None

    try:
        xml_root = ET.parse(scanner_path).getroot()
    except Exception as e:
        print(f"Error parsing scanner XML: {e}")
        return None

    for scanner in xml_root.findall(".//scanner"):
        if scanner.get("id") == scanner_id:
            return scanner

    return None


def normalize_helios_xml_id(xml_id):
    """Return the add-on enum form used for HELIOS XML identifiers."""
    return str(xml_id or "").strip().lower().replace("-", "_")


def get_platform_definition(root_path, platform_key):
    """Load a predefined platform from HELIOS's bundled XML resource."""
    if not platform_key or platform_key not in PLATFORM_REGISTRY:
        return None

    platform_xml_path, platform_id = PLATFORM_REGISTRY[platform_key]
    try:
        platform_path = os.fspath(resources.files("helios").joinpath(platform_xml_path))
    except (ModuleNotFoundError, TypeError):
        return None
    if not os.path.exists(platform_path):
        return None

    try:
        xml_root = ET.parse(platform_path).getroot()
    except Exception as e:
        print(f"Error parsing platform XML: {e}")
        return None

    for platform in xml_root.findall(".//platform"):
        xml_platform_id = platform.get("id")
        if xml_platform_id == platform_id:
            return platform

    return None


def get_platform_mode(platform_key):
    """Infer the add-on survey mode from a bundled HELIOS platform definition."""
    platform = get_platform_definition("", platform_key)
    platform_type = (platform.get("type") if platform is not None else "").lower()
    platform_key = (platform_key or "").lower()

    if platform_type == "static":
        return "TLS"
    if platform_type == "multicopter" or "copter" in platform_key:
        return "ULS"
    if platform_key == "sr22":
        return "ALS"
    return "MLS"


def get_scanner_family(scanner_key):
    """Return the survey family declared by the HELIOS scanner profile."""
    scanner_definition = SCANNER_REGISTRY.get(scanner_key)
    if scanner_definition is None:
        return "TLS/MLS"

    scanner_xml_path, _scanner_id = scanner_definition
    return "ALS" if "scanners_als" in scanner_xml_path else "TLS/MLS"


def get_platform_scanner_mode(platform_key, scanner_key):
    """Resolve TLS, MLS, or ALS from the platform and scanner profiles."""
    if get_platform_mode(platform_key) == "TLS":
        return "TLS"
    return "ALS" if get_scanner_family(scanner_key) == "ALS" else "MLS"


def parse_xml_float(value, default=0.0):
    """Parse a numeric XML attribute, falling back when it is absent."""
    if value is None:
        return default

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def xml_rotation_axis_vector(axis):
    axis = (axis or "").strip().lower()
    if axis == "x":
        return Vector((1.0, 0.0, 0.0))
    if axis == "y":
        return Vector((0.0, 1.0, 0.0))
    if axis == "z":
        return Vector((0.0, 0.0, 1.0))
    return None


def xml_rotation_matrix(rotation_group):
    """Compose HELIOS XML <rot> children into a mathutils rotation matrix."""
    matrix = Matrix.Identity(3)
    if rotation_group is None:
        return matrix

    global_rotation = rotation_group.get("rotations") != "local"
    for rotation in rotation_group.findall("rot"):
        axis = xml_rotation_axis_vector(rotation.get("axis"))
        if axis is None:
            continue

        angle_rad = math.radians(parse_xml_float(rotation.get("angle_deg")))
        if angle_rad == 0.0:
            continue

        rotation_matrix = Matrix.Rotation(angle_rad, 3, axis)
        if global_rotation:
            matrix = rotation_matrix @ matrix
        else:
            matrix = matrix @ rotation_matrix

    return matrix


def get_platform_scanner_mount_offset(scene, platform_obj):
    """Return the scannerMount translation from the platform XML."""
    platform_key = platform_obj.get("helios_platform_type")
    if not platform_key and scene is not None:
        platform_key = getattr(scene, "helios_platform_type", "")
    if not platform_key and platform_obj.name.lower().startswith("platform_tripod"):
        platform_key = "tripod"

    root_path = getattr(scene, "helios_root", "") if scene is not None else ""
    platform = get_platform_definition(root_path, platform_key)
    scanner_mount = platform.find("scannerMount") if platform is not None else None
    if scanner_mount is None:
        return Vector((0.0, 0.0, 0.0))

    return Vector((
        parse_xml_float(scanner_mount.get("x")),
        parse_xml_float(scanner_mount.get("y")),
        parse_xml_float(scanner_mount.get("z")),
    ))


def get_platform_scanner_mount_rotation(scene, platform_obj):
    """Return the scannerMount attitude from the platform XML."""
    platform_key = platform_obj.get("helios_platform_type")
    if not platform_key and scene is not None:
        platform_key = getattr(scene, "helios_platform_type", "")
    if not platform_key and platform_obj.name.lower().startswith("platform_tripod"):
        platform_key = "tripod"

    root_path = getattr(scene, "helios_root", "") if scene is not None else ""
    platform = get_platform_definition(root_path, platform_key)
    scanner_mount = platform.find("scannerMount") if platform is not None else None
    return xml_rotation_matrix(scanner_mount)


def get_scanner_beam_origin_offset(scene, scanner_key=None):
    """Return the scanner beamOrigin translation from the scanner XML."""
    if scene is None:
        return Vector((0.0, 0.0, 0.0))

    scanner = get_scanner_definition(
        scene.helios_root,
        scanner_key or scene.scannerStgs_name,
    )
    beam_origin = scanner.find("beamOrigin") if scanner is not None else None
    if beam_origin is None:
        return Vector((0.0, 0.0, 0.0))
    return Vector((
        parse_xml_float(beam_origin.get("x")),
        parse_xml_float(beam_origin.get("y")),
        parse_xml_float(beam_origin.get("z")),
    ))


def get_scanner_beam_origin_rotation(scene, scanner_key=None):
    """Return the root scanner beamOrigin attitude from the scanner XML."""
    if scene is None:
        return Matrix.Identity(3)

    scanner = get_scanner_definition(
        scene.helios_root,
        scanner_key or scene.scannerStgs_name,
    )
    beam_origin = scanner.find("beamOrigin") if scanner is not None else None
    return xml_rotation_matrix(beam_origin)


def is_scanner_mount_object(obj):
    return bool(obj and obj.get(SCANNER_MOUNT_PROP))


def sync_scanner_mount_visibility(context):
    """Mirror each platform's viewport visibility onto its scanner mount."""
    view_layer = context.view_layer
    for mount in view_layer.objects:
        if not is_scanner_mount_object(mount) or mount.parent is None:
            continue
        # The Outliner eye only hides the platform, so its mount must follow explicitly.
        hidden = not mount.parent.visible_get(view_layer=view_layer)
        if mount.hide_get(view_layer=view_layer) != hidden:
            mount.hide_set(hidden, view_layer=view_layer)


def platform_object_from_object(obj):
    """Resolve a platform root from the platform itself or one of its children."""
    current = obj
    while current is not None:
        if (
            current.name.lower().startswith("platform_")
            and not is_scanner_fov_preview_object(current)
        ):
            return current
        current = current.parent
    return None


def find_scanner_mount(platform_obj):
    if platform_obj is None:
        return None

    stored_name = platform_obj.get(SCANNER_MOUNT_NAME_PROP)
    stored_mount = bpy.data.objects.get(stored_name) if stored_name else None
    if stored_mount is not None and stored_mount.parent == platform_obj:
        return stored_mount

    for child in platform_obj.children:
        if is_scanner_mount_object(child):
            platform_obj[SCANNER_MOUNT_NAME_PROP] = child.name
            return child
    return None


def scanner_mount_preset_rotation(scene, platform_obj, scan_type):
    """Point the selected scanner forward, cross-track, or down."""
    if scan_type == "ALS":
        target = (
            Matrix.Rotation(math.radians(90.0), 3, Vector((0.0, 0.0, 1.0)))
            @ Matrix.Rotation(math.radians(-90.0), 3, Vector((1.0, 0.0, 0.0)))
        )
    elif scan_type == "MLS":
        target = Matrix.Rotation(
            math.radians(90.0),
            3,
            Vector((0.0, 0.0, 1.0)),
        )
    else:
        target = Matrix.Identity(3)

    scanner_key = platform_obj.get(
        "scannerStgs_name",
        getattr(scene, "scannerStgs_name", ""),
    )
    beam_origin = get_scanner_beam_origin_rotation(scene, scanner_key)
    return target @ beam_origin.inverted_safe()


def reset_scanner_mount(scene, platform_obj, mount_obj=None):
    mount_obj = mount_obj or find_scanner_mount(platform_obj)
    if mount_obj is None:
        return None

    scan_type = platform_obj.get("platform_mode", getattr(scene, "platform_mode", "TLS"))
    mount_obj.location = get_platform_scanner_mount_offset(scene, platform_obj)
    mount_obj.rotation_mode = 'XYZ'
    mount_obj.rotation_euler = scanner_mount_preset_rotation(
        scene,
        platform_obj,
        scan_type,
    ).to_euler('XYZ')
    mount_obj.scale = (1.0, 1.0, 1.0)
    return mount_obj


def ensure_scanner_mount(context, platform_obj, reset=False):
    """Create the editable scanner mount used by preview and HELIOS export."""
    mount_obj = find_scanner_mount(platform_obj)
    created = mount_obj is None
    if created:
        mount_obj = bpy.data.objects.new("Scanner Mount", None)
        collection = (
            platform_obj.users_collection[0]
            if platform_obj.users_collection
            else context.scene.collection
        )
        collection.objects.link(mount_obj)
        mount_obj.parent = platform_obj
        mount_obj.matrix_parent_inverse = Matrix.Identity(4)
        mount_obj.empty_display_type = 'ARROWS'
        mount_obj.empty_display_size = 0.75
        mount_obj.show_in_front = True
        mount_obj.lock_scale = (True, True, True)
        mount_obj[SCANNER_MOUNT_PROP] = True
        platform_obj[SCANNER_MOUNT_NAME_PROP] = mount_obj.name

    if created or reset:
        reset_scanner_mount(context.scene, platform_obj, mount_obj)
    return mount_obj


def get_scanner_mount_pose(scene, platform_obj):
    """Return HELIOS scannerMount position and global XYZ rotations."""
    mount_obj = find_scanner_mount(platform_obj)
    if mount_obj is None:
        position = get_platform_scanner_mount_offset(scene, platform_obj)
        rotation = get_platform_scanner_mount_rotation(scene, platform_obj)
    else:
        position, quaternion, _scale = mount_obj.matrix_local.decompose()
        rotation = quaternion.to_matrix()

    euler = rotation.to_euler('XYZ')
    return (
        tuple(float(value) for value in position),
        tuple(math.degrees(float(value)) for value in euler),
    )


def apply_scanner_mount_pose(mount_obj, position, rotation_degrees):
    mount_obj.location = tuple(float(value) for value in position)
    mount_obj.rotation_mode = 'XYZ'
    mount_obj.rotation_euler = tuple(
        math.radians(float(value)) for value in rotation_degrees
    )
    mount_obj.scale = (1.0, 1.0, 1.0)


def parse_scanner_number_list(value):
    """Parse comma, semicolon, or whitespace separated numeric XML values."""
    if not value:
        return []

    numbers = []
    for item in re.split(r"[,;\s]+", value.strip()):
        if not item:
            continue
        try:
            numbers.append(float(item))
        except ValueError:
            continue
    return numbers


def get_scanner_constraints(root_path, scanner_key):
    """Return scanner-specific choices and limits from bundled HELIOS XML."""
    scanner = get_scanner_definition(root_path, scanner_key)
    if scanner is None:
        return {}
    return {
        "pulse_frequencies": parse_scanner_number_list(scanner.get("pulseFreqs_Hz")),
        "scan_frequency_min": parse_xml_float(scanner.get("scanFreqMin_Hz"), float("nan")),
        "scan_frequency_max": parse_xml_float(scanner.get("scanFreqMax_Hz"), float("nan")),
        "scan_angle_max": parse_xml_float(
            scanner.get("scanAngleEffectiveMax_deg") or scanner.get("scanAngleMax_deg"),
            float("nan"),
        ),
        "head_rotation_max": parse_xml_float(scanner.get("headRotatePerSecMax_deg"), float("nan")),
    }


_SETTING_SCANNER_VERTICAL_ANGLES = False


def scanner_vertical_angles_are_being_set():
    return _SETTING_SCANNER_VERTICAL_ANGLES


def set_scene_scanner_vertical_angles(scene, minimum, maximum):
    """Set both vertical limits without reacting to an intermediate pair."""
    global _SETTING_SCANNER_VERTICAL_ANGLES

    previous = _SETTING_SCANNER_VERTICAL_ANGLES
    _SETTING_SCANNER_VERTICAL_ANGLES = True
    try:
        scene.scannerStgs_min_vertical_angle = float(minimum)
        scene.scannerStgs_max_vertical_angle = float(maximum)
    finally:
        _SETTING_SCANNER_VERTICAL_ANGLES = previous


def limit_scanner_vertical_angles(
    root_path,
    scanner_key,
    minimum,
    maximum,
    anchor=None,
):
    """Limit a vertical interval to the selected scanner effective span."""
    original_minimum = float(minimum)
    original_maximum = float(maximum)
    minimum = min(max(original_minimum, -90.0), 90.0)
    maximum = min(max(original_maximum, -90.0), 90.0)

    if minimum > maximum:
        if anchor == "maximum":
            minimum = maximum
        else:
            maximum = minimum

    scanner = get_scanner_definition(root_path, scanner_key)
    half_span = (
        float("nan")
        if len(get_scanner_channel_vertical_angles(scanner)) >= 2
        else get_scanner_constraints(root_path, scanner_key).get(
            "scan_angle_max",
            float("nan"),
        )
    )
    if math.isfinite(half_span) and half_span > 0.0:
        maximum_span = 2.0 * half_span
        if maximum - minimum > maximum_span:
            if anchor == "maximum":
                minimum = maximum - maximum_span
            elif anchor == "minimum":
                maximum = minimum + maximum_span
            else:
                center = (minimum + maximum) * 0.5
                minimum = center - half_span
                maximum = center + half_span
                if minimum < -90.0:
                    maximum += -90.0 - minimum
                    minimum = -90.0
                elif maximum > 90.0:
                    minimum -= maximum - 90.0
                    maximum = 90.0

    changed = not (
        math.isclose(minimum, original_minimum, abs_tol=1e-9)
        and math.isclose(maximum, original_maximum, abs_tol=1e-9)
    )
    return minimum, maximum, changed


def get_scanner_pulse_frequency_items(self, context):
    scene = getattr(context, "scene", None) or getattr(bpy.context, "scene", None)
    if scene is None:
        return [('0', "0 Hz", "No active Blender scene")]
    frequencies = get_scanner_constraints(
        getattr(scene, "helios_root", ""),
        getattr(scene, "scannerStgs_name", ""),
    ).get("pulse_frequencies", [])
    cache_key = getattr(scene, "scannerStgs_name", "") or "__current__"
    if not frequencies:
        current = int(getattr(scene, "scannerStgs_pulse_freq", 0))
        items = [(str(current), f"{current:g} Hz", "Current pulse frequency")]
    else:
        items = [
            (str(int(value)), f"{value:g} Hz", "Supported by the selected HELIOS scanner")
            for value in frequencies
        ]
    _ENUM_ITEM_CACHE[cache_key] = items
    return items


def format_scanner_constraint_range(minimum, maximum, unit):
    if not (math.isfinite(minimum) and math.isfinite(maximum)):
        return ""
    return f"      *Supported: {minimum:g}-{maximum:g} {unit}"


def validate_scene_xml(xml_path):
    """Validate a HELIOS scene XML with the schema bundled in the wheel."""
    if validate_xml_file is None:
        raise RuntimeError(f"HELIOS XML validation unavailable: {HELIOS_IMPORT_ERROR}")
    validate_xml_file(xml_path, "xsd/scene.xsd")


def get_scanner_profile_info(root_path, scanner_key):
    """Return display metadata for the selected scanner profile."""
    scanner_path, scanner_id = get_scanner_definition_path(root_path, scanner_key)
    if scanner_id is None:
        return None

    scanner = get_scanner_definition(root_path, scanner_key)
    family = get_scanner_family(scanner_key)
    name = scanner.get("name") if scanner is not None else scanner_id
    optics = scanner.get("optics") if scanner is not None else None

    return {
        "id": scanner_id,
        "name": name or scanner_id,
        "family": family,
        "optics": optics or "unknown",
    }


def get_scanner_optics_type(scene, scanner_key=None):
    """Return the selected scanner optics type from XML."""
    scanner = get_scanner_definition(scene.helios_root, scanner_key or scene.scannerStgs_name)
    optics = scanner.get("optics") if scanner is not None else None
    return (optics or "").strip().lower()


def optics_uses_fixed_cone(optics_type):
    optics_type = str(optics_type or "").strip().lower()
    return "conic" in optics_type or "risley" in optics_type


def get_fixed_cone_half_angle(scene, scanner_key=None):
    """Return the largest preview half-angle for a fixed FOV scanner."""
    scanner_key = scanner_key or scene.scannerStgs_name
    effective_half_angles = FIXED_FOV_HALF_ANGLES.get(scanner_key)
    if effective_half_angles is not None:
        return max(effective_half_angles)

    scanner = get_scanner_definition(scene.helios_root, scanner_key)
    optics = get_scanner_optics_type(scene, scanner_key)
    if not optics:
        return None

    if "conic" in optics:
        for key in ("scanAngleMax_deg", "maxScanAngle_deg"):
            if scanner.get(key):
                return float(scanner.get(key))

    if "risley" in optics:
        angles = [
            abs(float(scanner.get(key)))
            for key in ("angle1_deg", "angle2_deg", "angle3_deg")
            if scanner.get(key)
        ]
        if angles:
            return max(angles)

    return None


def get_fixed_cone_half_angles(scene, scanner_key=None):
    """Return half-angles along scanner-local X and Z for a fixed FOV preview."""
    scanner_key = scanner_key or scene.scannerStgs_name
    effective_half_angles = FIXED_FOV_HALF_ANGLES.get(scanner_key)
    if effective_half_angles is not None:
        return effective_half_angles

    half_angle = get_fixed_cone_half_angle(scene, scanner_key)
    if half_angle is None:
        return None
    return half_angle, half_angle


def platform_mode_for_fov_preview(scene, platform_obj=None):
    platform_mode = platform_obj.get("platform_mode") if platform_obj is not None else ""
    if platform_mode:
        return str(platform_mode).upper()

    platform_key = platform_obj.get("helios_platform_type") if platform_obj is not None else ""
    platform_key = (platform_key or getattr(scene, "helios_platform_type", "") or "").lower()
    if platform_key:
        return get_platform_mode(platform_key)

    return str(getattr(scene, "platform_mode", "") or "").upper()


def platform_uses_conic_fov_preview(scene, platform_obj=None):
    return platform_mode_for_fov_preview(scene, platform_obj) in {"ALS", "ULS"}


def scanner_uses_fan_fov_preview(scene, platform_obj=None, scanner_key=None):
    scanner_key = scanner_key or scene.scannerStgs_name
    return (
        platform_mode_for_fov_preview(scene, platform_obj) in {"ALS", "ULS"}
        and get_scanner_optics_type(scene, scanner_key) in {"rotating", "oscillating"}
        and not scanner_has_fixed_vertical_channels(scene.helios_root, scanner_key)
    )


def get_scanner_xml_scan_half_angle(scene, scanner_key=None):
    scanner = get_scanner_definition(scene.helios_root, scanner_key or scene.scannerStgs_name)
    if scanner is None:
        return None

    for key in ("scanAngleEffectiveMax_deg", "scanAngleMax_deg", "maxScanAngle_deg"):
        if scanner.get(key):
            return parse_xml_float(scanner.get(key))

    return None


def get_scene_cone_half_angle(scene, scanner_key=None):
    scan_angle = abs(float(getattr(scene, "scannerStgs_scan_angle", 0.0) or 0.0))
    if scan_angle > 0.0:
        return scan_angle

    vertical_angles = [
        abs(float(getattr(scene, "scannerStgs_min_vertical_angle", 0.0) or 0.0)),
        abs(float(getattr(scene, "scannerStgs_max_vertical_angle", 0.0) or 0.0)),
    ]
    vertical_angle = max(vertical_angles)
    if vertical_angle > 0.0:
        return vertical_angle

    return get_scanner_xml_scan_half_angle(scene, scanner_key)


def get_conic_fov_half_angle(scene, platform_obj=None, scanner_key=None):
    fixed_cone_half_angle = get_fixed_cone_half_angle(scene, scanner_key)
    if fixed_cone_half_angle is not None:
        return fixed_cone_half_angle

    if scanner_uses_fan_fov_preview(scene, platform_obj, scanner_key):
        return None

    if platform_uses_conic_fov_preview(scene, platform_obj):
        return get_scene_cone_half_angle(scene, scanner_key)

    return None


def get_scanner_channel_vertical_angles(scanner):
    """Return channel elevation angles encoded in scanner beamOrigin rotations."""
    if scanner is None:
        return []

    vertical_angles = []
    for channel in scanner.findall(".//channels/channel"):
        beam_origin = channel.find("beamOrigin")
        if beam_origin is None:
            continue

        for rotation in beam_origin.findall("rot"):
            axis = (rotation.get("axis") or "").strip().lower()
            angle = rotation.get("angle_deg")
            if axis == "x" and angle is not None:
                vertical_angles.append(parse_xml_float(angle))

    return sorted(set(vertical_angles))


def scanner_has_fixed_vertical_channels(root_path, scanner_key):
    """Return whether vertical angles come from fixed scanner channels."""
    scanner = get_scanner_definition(root_path, scanner_key)
    return len(get_scanner_channel_vertical_angles(scanner)) >= 2


def scanner_uses_full_horizontal_fov(scanner, vertical_angles=None):
    """Return whether the scanner XML describes a 360-degree spinning LiDAR."""
    if scanner is None:
        return False

    vertical_angles = vertical_angles or get_scanner_channel_vertical_angles(scanner)
    if len(vertical_angles) < 2:
        return False

    return (
        (scanner.get("optics") or "").strip().lower() == "rotating"
        and parse_xml_float(scanner.get("headRotatePerSecMax_deg")) >= 360.0
        and parse_xml_float(scanner.get("scanFreqMin_Hz")) == 0.0
        and parse_xml_float(scanner.get("scanFreqMax_Hz")) == 0.0
    )


def get_scanner_xml_fov_overrides(scene, scanner_key=None):
    """Return FOV preview values that are better represented in scanner XML."""
    scanner = get_scanner_definition(
        scene.helios_root,
        scanner_key or scene.scannerStgs_name,
    )
    if scanner is None:
        return {}

    overrides = {}
    vertical_angles = get_scanner_channel_vertical_angles(scanner)
    if len(vertical_angles) >= 2:
        overrides["vertical_angles"] = vertical_angles
        overrides["min_vertical_angle"] = min(vertical_angles)
        overrides["max_vertical_angle"] = max(vertical_angles)

    if scanner_uses_full_horizontal_fov(scanner, vertical_angles):
        overrides["rotation_start_angle"] = 0.0
        overrides["rotation_stop_angle"] = 360.0

    return overrides


def _helios_number(owner, attribute, default=0.0):
    """Read a finite numeric value from a HELIOS Python binding object."""
    try:
        value = float(getattr(owner, attribute))
    except (AttributeError, TypeError, ValueError, OverflowError, RuntimeError):
        return default
    return value if math.isfinite(value) else default


def _scanner_channel_vertical_angles(scanner):
    """Read multichannel emitter elevations from an installed HELIOS scanner."""
    angles = []
    device_count = max(int(_helios_number(scanner, "num_devices", 0)), 0)
    for device_index in range(device_count):
        try:
            attitude = scanner.get_head_relative_emitter_attitude(device_index)
            axis = attitude.axis
            axis_x = float(axis[0])
            angle = math.degrees(float(attitude.angle))
        except (AttributeError, IndexError, TypeError, ValueError, RuntimeError):
            continue

        if math.isfinite(axis_x) and math.isfinite(angle):
            angles.append(math.copysign(angle, axis_x))

    return sorted(set(angles))


def get_installed_scanner_defaults(scanner_key):
    """Return Blender-ready defaults loaded through the installed HELIOS API."""
    if scanner_from_name is None:
        return None

    try:
        scanner_model = scanner_from_name(scanner_key)
        scanner = scanner_model._cpp_object
        scanner_head = scanner.scanner_head
        beam_deflector = scanner.beam_deflector
        current_settings = scanner.retrieve_current_settings()
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
        return None

    pulse_frequency = int(_helios_number(scanner, "pulse_freq_hz", 0))
    if pulse_frequency <= 0:
        try:
            pulse_frequency = int(next(iter(scanner.supported_pulse_freqs_hz)))
        except (AttributeError, StopIteration, TypeError, ValueError):
            pulse_frequency = 0

    head_rotation = _helios_number(scanner_head, "rotate_per_sec_max")
    if head_rotation <= 0.0:
        head_rotation = _helios_number(scanner_head, "rotate_per_sec")

    scan_frequency = _helios_number(beam_deflector, "scan_freq_max")
    if scan_frequency <= 0.0:
        scan_frequency = _helios_number(beam_deflector, "scan_freq")

    scan_angle = _helios_number(beam_deflector, "scan_angle_effective_max")
    if scan_angle <= 0.0:
        scan_angle = _helios_number(beam_deflector, "scan_angle_max")
    if scan_angle <= 0.0:
        scan_angle = _helios_number(beam_deflector, "scan_angle")

    head_rotation = math.degrees(head_rotation)
    scan_angle = math.degrees(scan_angle)
    vertical_angles = _scanner_channel_vertical_angles(scanner)
    if len(vertical_angles) >= 2:
        min_vertical_angle = min(vertical_angles)
        max_vertical_angle = max(vertical_angles)
    else:
        min_vertical_angle = -scan_angle
        max_vertical_angle = scan_angle

    optics_type = str(getattr(beam_deflector, "optics_type", "")).upper()
    rotation_start_angle = math.degrees(
        _helios_number(current_settings, "rotation_start_angle")
    )
    rotation_stop_angle = math.degrees(
        _helios_number(current_settings, "rotation_stop_angle")
    )

    if optics_type in {"CONIC", "RISLEY"}:
        rotation_stop_angle = rotation_start_angle
        min_vertical_angle = 0.0
        max_vertical_angle = 0.0
    elif head_rotation > 0.0:
        rotation_start_angle = 0.0
        rotation_stop_angle = 360.0

    return {
        "scannerStgs_pulse_freq": pulse_frequency,
        "scannerStgs_beam_divergence_angle": _helios_number(scanner, "beam_divergence"),
        "scannerStgs_head_rotation": head_rotation,
        "scannerStgs_scan_freq": scan_frequency,
        "scannerStgs_scan_angle": scan_angle,
        "scannerStgs_min_vertical_angle": min_vertical_angle,
        "scannerStgs_max_vertical_angle": max_vertical_angle,
        "scannerStgs_rotation_start_angle": rotation_start_angle,
        "scannerStgs_rotation_stop_angle": rotation_stop_angle,
        "scannerStgs_vertical_res": math.degrees(
            _helios_number(current_settings, "vertical_resolution")
        ),
        "scannerStgs_horizontal_res": math.degrees(
            _helios_number(current_settings, "horizontal_resolution")
        ),
    }


def apply_scanner_profile_to_scene(scene, scanner_key):
    """Populate scanner fields from HELIOS while preserving survey settings."""
    scanner_defaults = get_installed_scanner_defaults(scanner_key)
    if scanner_defaults is None:
        return False

    for property_name, value in scanner_defaults.items():
        setattr(scene, property_name, value)

    return True


def clear_scanner_fov_previews():
    """Remove all generated scanner FOV preview objects."""
    global _SCANNER_FOV_MOUNT_SIGNATURE

    removed = 0
    for obj in list(bpy.data.objects):
        if obj.get(SCANNER_FOV_PREVIEW_PROP):
            mesh = obj.data if obj.type == 'MESH' else None
            bpy.data.objects.remove(obj, do_unlink=True)
            if mesh is not None and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
            removed += 1

    _SCANNER_FOV_MOUNT_SIGNATURE = None
    return removed


def get_scanner_fov_preview_material():
    """Return a reusable transparent material for scanner FOV previews."""
    material = bpy.data.materials.get(SCANNER_FOV_PREVIEW_MATERIAL)
    if material is None:
        material = bpy.data.materials.new(SCANNER_FOV_PREVIEW_MATERIAL)

    material.diffuse_color = (0.1, 0.55, 1.0, 0.22)
    material.use_nodes = True
    material.blend_method = 'BLEND'
    material.show_transparent_back = True

    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        if "Base Color" in bsdf.inputs:
            bsdf.inputs["Base Color"].default_value = (0.1, 0.55, 1.0, 0.22)
        if "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = 0.22

    return material


def get_platform_scanner_preview_transform(platform_obj, scene=None, scanner_key=None):
    """Return scanner preview origin and attitude in Blender world coordinates."""
    mount_obj = find_scanner_mount(platform_obj)
    if mount_obj is not None:
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            mount_matrix = mount_obj.evaluated_get(depsgraph).matrix_world.copy()
        except Exception:
            mount_matrix = mount_obj.matrix_world.copy()
    else:
        platform_matrix = platform_obj.matrix_world.copy()
        scanner_mount_offset = get_platform_scanner_mount_offset(scene, platform_obj)
        scanner_mount_rotation = get_platform_scanner_mount_rotation(scene, platform_obj)
        mount_matrix = (
            platform_matrix
            @ Matrix.Translation(scanner_mount_offset)
            @ scanner_mount_rotation.to_4x4()
        )

    orientation = mount_matrix.to_3x3().normalized()
    origin = mount_matrix.translation
    beam_origin_offset = get_scanner_beam_origin_offset(scene, scanner_key)
    scanner_beam_origin_rotation = get_scanner_beam_origin_rotation(scene, scanner_key)
    origin += orientation @ beam_origin_offset

    return origin, orientation, scanner_beam_origin_rotation


def aim_scanner_mount(context, platform_obj, target_direction):
    """Rotate the scanner mount so its intrinsic beam points at a world direction."""
    mount_obj = ensure_scanner_mount(context, platform_obj)
    direction = Vector(target_direction)
    if direction.length_squared < 1e-12:
        raise ValueError("The target direction is too short.")

    _origin, orientation, beam_origin = get_platform_scanner_preview_transform(
        platform_obj,
        context.scene,
        platform_obj.get("scannerStgs_name", context.scene.scannerStgs_name),
    )
    beam_direction = (
        orientation @ beam_origin @ Vector((0.0, 1.0, 0.0))
    ).normalized()
    delta = beam_direction.rotation_difference(direction.normalized()).to_matrix()
    world_rotation = delta @ orientation
    parent_rotation = platform_obj.matrix_world.to_3x3().normalized()
    local_rotation = parent_rotation.inverted_safe() @ world_rotation

    mount_obj.rotation_mode = 'XYZ'
    mount_obj.rotation_euler = local_rotation.to_euler('XYZ')
    mount_obj.scale = (1.0, 1.0, 1.0)
    context.view_layer.update()
    return mount_obj


def get_platform_scanner_origin(platform_obj, scene=None):
    """Return the approximate scanner origin for a platform preview object."""
    origin, _orientation, _beam_origin_rotation = get_platform_scanner_preview_transform(
        platform_obj,
        scene,
    )
    yaw = _orientation.to_euler('XYZ').z * 180.0 / math.pi
    return origin, yaw


def scanner_direction_from_angles(
    horizontal_deg,
    vertical_deg,
    distance,
    orientation_matrix=None,
    beam_origin_matrix=None,
):
    """Convert HELIOS horizontal and vertical angle conventions to a vector."""
    horizontal_rad = math.radians(horizontal_deg)
    vertical_rad = math.radians(vertical_deg)

    head_rotation = Matrix.Rotation(horizontal_rad, 3, Vector((0.0, 0.0, 1.0)))
    vertical_rotation = Matrix.Rotation(vertical_rad, 3, Vector((1.0, 0.0, 0.0)))
    if beam_origin_matrix is None:
        beam_origin_matrix = Matrix.Identity(3)
    if orientation_matrix is None:
        orientation_matrix = Matrix.Identity(3)

    direction = (
        orientation_matrix
        @ head_rotation
        @ beam_origin_matrix
        @ vertical_rotation
        @ Vector((0.0, distance, 0.0))
    )
    return direction


def build_fixed_cone_scanner_fov_mesh_data(
    scene,
    origin,
    orientation_matrix,
    beam_origin_matrix,
    half_angle,
    scanner_key=None,
    use_scanner_center_angles=True,
):
    """Create a fixed conical FOV preview."""
    distance = max(0.1, scene.scannerFov_preview_range)
    if isinstance(half_angle, (tuple, list)):
        horizontal_half_angle, vertical_half_angle = half_angle
    else:
        horizontal_half_angle = vertical_half_angle = half_angle
    horizontal_half_angle = min(89.0, max(0.1, horizontal_half_angle))
    vertical_half_angle = min(89.0, max(0.1, vertical_half_angle))
    if use_scanner_center_angles:
        axis = scanner_direction_from_angles(
            scene.scannerStgs_rotation_start_angle,
            scene.scannerStgs_min_vertical_angle,
            1.0,
            orientation_matrix,
            beam_origin_matrix,
        ).normalized()
    else:
        axis = (
            orientation_matrix
            @ beam_origin_matrix
            @ Vector((0.0, 1.0, 0.0))
        ).normalized()

    scanner_rotation = orientation_matrix @ beam_origin_matrix
    tangent = scanner_rotation @ Vector((1.0, 0.0, 0.0))
    tangent -= tangent.dot(axis) * axis
    if tangent.length_squared < 1e-12:
        tangent = axis.cross(Vector((0.0, 0.0, 1.0)))
    tangent.normalize()
    bitangent = tangent.cross(axis).normalized()
    horizontal_tangent = math.tan(math.radians(horizontal_half_angle))
    vertical_tangent = math.tan(math.radians(vertical_half_angle))
    segment_count = 72
    vertices = [tuple(origin)]
    edges = []
    faces = []

    for index in range(segment_count):
        angle = 2.0 * math.pi * index / segment_count
        direction = (
            axis
            + horizontal_tangent * math.cos(angle) * tangent
            + vertical_tangent * math.sin(angle) * bitangent
        ).normalized()
        rim_point = origin + distance * direction
        vertices.append(tuple(rim_point))

    for index in range(segment_count):
        rim_a = index + 1
        rim_b = ((index + 1) % segment_count) + 1
        edges.extend([(0, rim_a), (rim_a, rim_b)])
        faces.append((0, rim_a, rim_b))

    faces.append(tuple(range(1, segment_count + 1)))

    return vertices, edges, faces


def build_scanner_fov_mesh_data(
    scene,
    origin,
    orientation_matrix,
    beam_origin_matrix,
    scanner_key=None,
    platform_obj=None,
):
    """Create vertices, edges, and faces for the current scanner FOV preview."""
    if scanner_uses_fan_fov_preview(scene, platform_obj, scanner_key):
        distance = max(0.1, scene.scannerFov_preview_range)
        minimum = scene.scannerStgs_min_vertical_angle
        maximum = scene.scannerStgs_max_vertical_angle
        segment_count = max(1, min(72, int(abs(maximum - minimum) / 5.0) + 1))
        vertices = [tuple(origin)]
        for index in range(segment_count + 1):
            angle = minimum + (maximum - minimum) * index / segment_count
            vertices.append(tuple(origin + scanner_direction_from_angles(
                scene.scannerStgs_rotation_start_angle,
                angle,
                distance,
                orientation_matrix,
                beam_origin_matrix,
            )))
        edges = [(0, 1), (0, len(vertices) - 1)]
        edges.extend((index, index + 1) for index in range(1, len(vertices) - 1))
        faces = [(0, index, index + 1) for index in range(1, len(vertices) - 1)]
        return vertices, edges, faces

    fixed_cone_half_angles = get_fixed_cone_half_angles(scene, scanner_key)
    conic_fov_half_angle = (
        fixed_cone_half_angles
        if fixed_cone_half_angles is not None
        else get_conic_fov_half_angle(scene, platform_obj, scanner_key)
    )
    if conic_fov_half_angle is not None:
        return build_fixed_cone_scanner_fov_mesh_data(
            scene,
            origin,
            orientation_matrix,
            beam_origin_matrix,
            conic_fov_half_angle,
            scanner_key,
            use_scanner_center_angles=fixed_cone_half_angles is None,
        )

    distance = max(0.1, scene.scannerFov_preview_range)
    fov_overrides = get_scanner_xml_fov_overrides(scene, scanner_key)
    rotation_start_angle = fov_overrides.get(
        "rotation_start_angle",
        scene.scannerStgs_rotation_start_angle,
    )
    rotation_stop_angle = fov_overrides.get(
        "rotation_stop_angle",
        scene.scannerStgs_rotation_stop_angle,
    )
    start_angle = rotation_start_angle
    stop_angle = rotation_stop_angle
    span = stop_angle - start_angle

    if span <= 0:
        span += 360.0
    span = min(span, 360.0)

    is_full_rotation = span >= 359.9
    segment_count = max(2, min(72, int(span / 10.0) + 2))
    if is_full_rotation:
        angles = [
            start_angle + (360.0 * index / segment_count)
            for index in range(segment_count + 1)
        ]
    else:
        angles = [
            start_angle + (span * index / (segment_count - 1))
            for index in range(segment_count)
        ]

    vertical_angles = fov_overrides.get("vertical_angles")
    if not vertical_angles:
        vertical_angles = [
            scene.scannerStgs_min_vertical_angle,
            scene.scannerStgs_max_vertical_angle,
        ]
    vertices = [tuple(origin)]
    edges = []
    faces = []

    for angle in angles:
        for vertical_angle in vertical_angles:
            point = origin + scanner_direction_from_angles(
                angle,
                vertical_angle,
                distance,
                orientation_matrix,
                beam_origin_matrix,
            )
            vertices.append(tuple(point))

    for index in range(len(angles) - 1):
        ring_a = 1 + index * len(vertical_angles)
        ring_b = ring_a + len(vertical_angles)
        for vertical_index in range(len(vertical_angles)):
            edges.append((ring_a + vertical_index, ring_b + vertical_index))
        for vertical_index in range(len(vertical_angles) - 1):
            lower_a = ring_a + vertical_index
            upper_a = lower_a + 1
            lower_b = ring_b + vertical_index
            upper_b = lower_b + 1
            faces.append((lower_a, lower_b, upper_b, upper_a))

    for index in range(len(angles)):
        ring_start = 1 + index * len(vertical_angles)
        for vertical_index in range(len(vertical_angles) - 1):
            edges.append((
                ring_start + vertical_index,
                ring_start + vertical_index + 1,
            ))

    if not is_full_rotation:
        first_ring = 1
        last_ring = len(vertices) - len(vertical_angles)
        for vertical_index in range(len(vertical_angles) - 1):
            faces.append((
                0,
                first_ring + vertical_index,
                first_ring + vertical_index + 1,
            ))
            faces.append((
                0,
                last_ring + vertical_index + 1,
                last_ring + vertical_index,
            ))
        edges.extend([
            (0, first_ring),
            (0, first_ring + len(vertical_angles) - 1),
            (0, last_ring),
            (0, last_ring + len(vertical_angles) - 1),
        ])

    return vertices, edges, faces


def scanner_fov_preview_platform(context):
    """Use the selected platform, retaining the preview's owner on deselection."""
    from . import active_platform_object_for_ui_sync

    platform_obj = active_platform_object_for_ui_sync(context)
    if platform_obj is not None:
        return platform_obj
    for preview in context.scene.objects:
        if is_scanner_fov_preview_object(preview):
            owner_name = (preview.parent.name if preview.parent is not None
                          else preview.get(SCANNER_FOV_PREVIEW_PLATFORM_PROP, ""))
            platform_obj = context.scene.objects.get(owner_name)
            if platform_obj is not None:
                return platform_obj
    return None


def refresh_scanner_fov_previews(context):
    """Rebuild only the chosen platform's FOV, even after deselection."""
    global _SCANNER_FOV_MOUNT_SIGNATURE

    scene = context.scene

    if not getattr(scene, "scannerFov_preview_enabled", False):
        clear_scanner_fov_previews()
        return 0

    previews = [
        obj for obj in scene.objects
        if is_scanner_fov_preview_object(obj)
    ]
    platform_obj = scanner_fov_preview_platform(context)
    view_layer = context.view_layer
    visible = False

    if platform_obj is not None:
        ensure_scanner_mount(context, platform_obj)
        scanner_key = platform_obj.get("scannerStgs_name", scene.scannerStgs_name)
        origin, orientation_matrix, beam_origin_matrix = get_platform_scanner_preview_transform(
            platform_obj,
            scene,
            scanner_key,
        )
        vertices, edges, faces = build_scanner_fov_mesh_data(
            scene,
            origin,
            orientation_matrix,
            beam_origin_matrix,
            scanner_key,
            platform_obj,
        )
        preview = next((obj for obj in previews if obj.parent == platform_obj or (
            obj.parent is None and obj.get(SCANNER_FOV_PREVIEW_PLATFORM_PROP) == platform_obj.name
        )), None)
        if preview is None:
            mesh = bpy.data.meshes.new(f"scanner_fov_{platform_obj.name}_preview_mesh")
            preview = bpy.data.objects.new(f"Scanner_FOV_{platform_obj.name}", mesh)
            mesh.materials.append(get_scanner_fov_preview_material())
            preview[SCANNER_FOV_PREVIEW_PROP] = True
            scene.collection.objects.link(preview)
        else:
            previews.remove(preview)
            mesh = preview.data
            mesh.clear_geometry()

        preview.parent = platform_obj
        preview[SCANNER_FOV_PREVIEW_PLATFORM_PROP] = platform_obj.name
        mesh.from_pydata(vertices, edges, faces)
        mesh.transform(platform_obj.matrix_world.inverted_safe())
        mesh.update()

        preview.show_wire = True
        preview.show_in_front = True
        preview.hide_render = True
        preview.hide_select = True
        visible = platform_obj.visible_get(view_layer=view_layer)
        if preview.name in view_layer.objects:
            # Hiding an object with the Outliner eye does not hide its children.
            preview.hide_set(not visible, view_layer=view_layer)
            preview.select_set(False, view_layer=view_layer)

    for preview in previews:
        mesh = preview.data
        bpy.data.objects.remove(preview, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)

    _SCANNER_FOV_MOUNT_SIGNATURE = scanner_fov_mount_signature(context)
    return int(visible)


def scanner_fov_mount_signature(context):
    platform_obj = scanner_fov_preview_platform(context)
    if platform_obj is None:
        return ()

    mount_obj = find_scanner_mount(platform_obj)
    matrix = mount_obj.matrix_world if mount_obj is not None else platform_obj.matrix_world
    matrix_values = tuple(
        round(float(value), 7)
        for row in matrix
        for value in row
    )
    return (platform_obj.name, platform_obj.visible_get(view_layer=context.view_layer), matrix_values)


def refresh_scanner_fov_preview_if_mount_changed(context):
    if not getattr(context.scene, "scannerFov_preview_enabled", False):
        return False
    if scanner_fov_mount_signature(context) == _SCANNER_FOV_MOUNT_SIGNATURE:
        return False
    refresh_scanner_fov_previews(context)
    return True


def is_scanner_fov_preview_object(obj):
    """Return whether an object was generated as scanner FOV preview."""
    return bool(obj.get(SCANNER_FOV_PREVIEW_PROP))


def parse_scene_part(part):
    """Parse the loader and transform filters for one HELIOS scene part."""
    scene_part = {
        "loader_type": None,
        "loader_params": {},
        "scale": 1.0,
        "offset": [0.0, 0.0, 0.0],
        "rotation": [None, None, None],
        "up_axis": "Z",
        "forward_axis": "Y",
    }

    for filter_elem in part.findall("filter"):
        filter_type = (filter_elem.get("type") or "").lower()
        params = {
            param.get("key"): param.get("value", "")
            for param in filter_elem.findall("param")
            if param.get("key")
        }

        if filter_type in SCENE_PART_LOADERS and scene_part["loader_type"] is None:
            scene_part["loader_type"] = filter_type
            scene_part["loader_params"] = params
            scene_part["up_axis"] = params.get("up", "Z").upper()
            scene_part["forward_axis"] = params.get("forward", "Y").upper()
            continue

        if filter_type == "scale" and "scale" in params:
            scene_part["scale"] = float(params["scale"])
            continue

        if filter_type == "translate" and "offset" in params:
            scene_part["offset"] = [float(value) for value in params["offset"].split(";")]
            continue

        if filter_type == "rotate":
            for param in filter_elem.findall("param"):
                if param.get("type") != "rotation":
                    continue

                rot_elem = param.find("rot")
                if rot_elem is None:
                    continue

                angle = float(rot_elem.get("angle_deg", 0))
                axis = (rot_elem.get("axis", "z") or "z").lower()
                if axis == "x":
                    scene_part["rotation"][0] = angle
                elif axis == "y":
                    scene_part["rotation"][1] = angle
                elif axis == "z":
                    scene_part["rotation"][2] = angle

    return scene_part


def resolve_scene_part_path(root_path, asset_path):
    """Resolve a scene-part asset path against its scene XML directory."""
    if not asset_path:
        return None

    if os.path.isabs(asset_path):
        return os.path.normpath(asset_path)

    return os.path.normpath(os.path.join(bpy.path.abspath(root_path), asset_path))


def apply_scene_part_transform(objects, scale, offset, rotation):
    """Apply the XML transform filters to imported Blender objects."""
    for obj in objects:
        obj.scale = (scale, scale, scale)
        obj.location = offset
        if rotation != [None, None, None]:
            current_rotation = [
                obj.rotation_euler.x,
                obj.rotation_euler.y,
                obj.rotation_euler.z,
            ]
            for index, angle in enumerate(rotation):
                if angle is not None:
                    current_rotation[index] += np.radians(angle)
            obj.rotation_euler = current_rotation


def get_objects_world_bounds(objects):
    """Return the combined world-space bounds of a list of objects."""
    min_corner = [float("inf")] * 3
    max_corner = [float("-inf")] * 3

    for obj in objects:
        if hasattr(obj, "bound_box") and obj.bound_box:
            corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        else:
            corners = [obj.matrix_world.translation]

        for corner in corners:
            min_corner[0] = min(min_corner[0], corner.x)
            min_corner[1] = min(min_corner[1], corner.y)
            min_corner[2] = min(min_corner[2], corner.z)
            max_corner[0] = max(max_corner[0], corner.x)
            max_corner[1] = max(max_corner[1], corner.y)
            max_corner[2] = max(max_corner[2], corner.z)

    if min_corner[0] == float("inf"):
        return None

    return tuple(min_corner), tuple(max_corner)


def get_scene_preview_origin_offset(objects):
    """Return an offset that recenters the imported preview scene near the origin."""
    bounds = get_objects_world_bounds(objects)
    if bounds is None:
        return None

    lower, upper = bounds
    centroid = tuple((lower[index] + upper[index]) / 2.0 for index in range(3))
    return tuple(-value for value in centroid)


def should_recenter_scene_preview(offset):
    """Return whether a preview is far enough from the origin to justify recentering."""
    if offset is None:
        return False
    return any(abs(value) > SCENE_PREVIEW_RECENTER_THRESHOLD for value in offset)


def translate_objects(objects, offset):
    """Translate already-imported objects by a shared offset."""
    if offset is None:
        return

    for obj in objects:
        obj.location = tuple(obj.location[index] + offset[index] for index in range(3))


def mark_scene_part_preview_object(obj, loader_type, source_path, preview_kind):
    """Attach common metadata to generated scene-preview objects."""
    obj.hide_render = True
    obj["helios_loader_type"] = loader_type
    obj["helios_source_path"] = source_path
    obj["helios_preview_kind"] = preview_kind
    obj["helios_preview_object"] = True

    if preview_kind == "bbox":
        obj["helios_placeholder"] = True


def link_scene_part_object(context, obj):
    """Link a generated object into the active collection and select it."""
    context.collection.objects.link(obj)
    context.view_layer.objects.active = obj
    obj.select_set(True)


def create_bbox_placeholder(context, name, bounds, loader_type, source_path):
    """Create a lightweight wireframe bounding box for a non-OBJ scene part."""
    lower, upper = bounds
    min_x, min_y, min_z = lower
    max_x, max_y, max_z = upper

    vertices = [
        (min_x, min_y, min_z),
        (max_x, min_y, min_z),
        (max_x, max_y, min_z),
        (min_x, max_y, min_z),
        (min_x, min_y, max_z),
        (max_x, min_y, max_z),
        (max_x, max_y, max_z),
        (min_x, max_y, max_z),
    ]
    edges = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]

    mesh = bpy.data.meshes.new(f"{name}_bbox")
    mesh.from_pydata(vertices, edges, [])
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    obj.display_type = 'WIRE'
    mark_scene_part_preview_object(obj, loader_type, source_path, "bbox")
    link_scene_part_object(context, obj)
    return [obj]


def create_preview_mesh_object(
    context,
    name,
    vertices,
    faces,
    loader_type,
    source_path,
    *,
    preview_kind,
    smooth_shading=False,
):
    """Create a linked mesh object for a generated scene preview."""
    mesh = bpy.data.meshes.new(f"{name}_preview")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    mesh.validate(verbose=False)

    if smooth_shading:
        for polygon in mesh.polygons:
            polygon.use_smooth = True

    obj = bpy.data.objects.new(name, mesh)
    mark_scene_part_preview_object(obj, loader_type, source_path, preview_kind)
    link_scene_part_object(context, obj)
    return [obj]


def build_scene_part_preview_name(loader_type, source_path, index):
    """Create a readable object name for imported scene previews."""
    source_name = os.path.splitext(os.path.basename(source_path or ""))[0]
    if not source_name:
        source_name = f"part_{index}"
    return f"HELIOS_{loader_type}_{source_name}"


def get_scene_part_subprocess_env(scene):
    """Build the subprocess environment used for HELIOS scene-part queries."""
    subprocess_env = os.environ.copy()
    helios_python_root = os.path.join(bpy.path.abspath(scene.helios_root), "python")
    if os.path.isdir(helios_python_root):
        python_path = subprocess_env.get("PYTHONPATH")
        subprocess_env["PYTHONPATH"] = (
            helios_python_root if not python_path else helios_python_root + os.pathsep + python_path
        )
    return subprocess_env


def run_scene_part_python_query(scene, command, script, payload):
    """Run a Python helper script in a candidate interpreter."""
    return subprocess.run(
        command + ["-c", script, json.dumps(payload)],
        capture_output=True,
        text=True,
        cwd=bpy.path.abspath(scene.helios_root) or None,
        env=get_scene_part_subprocess_env(scene),
    )


def calculate_preview_merge_factor(item_count, target_count):
    """Return the cubic merge factor required to stay near the target item count."""
    if item_count <= target_count:
        return 1
    return max(1, int(math.ceil((item_count / target_count) ** (1.0 / 3.0))))


def coarsen_voxel_cells(cells, target_count):
    """Reduce voxel count by merging cells until the preview stays manageable."""
    merge_factor = calculate_preview_merge_factor(len(cells), target_count)
    if merge_factor == 1:
        return cells, merge_factor

    while True:
        merged_cells = {(i // merge_factor, j // merge_factor, k // merge_factor) for i, j, k in cells}
        if len(merged_cells) <= target_count:
            return merged_cells, merge_factor
        merge_factor += 1


def build_voxel_mesh_data(cells, origin, cell_size):
    """Build a cube mesh for a set of voxel cells."""
    vertices = []
    faces = []
    cube_vertex_offsets = [
        (0.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
        (1.0, 1.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
        (1.0, 0.0, 1.0),
        (1.0, 1.0, 1.0),
        (0.0, 1.0, 1.0),
    ]
    cube_faces = [
        (0, 1, 2, 3),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]

    for i, j, k in sorted(cells):
        base_x = origin[0] + i * cell_size
        base_y = origin[1] + j * cell_size
        base_z = origin[2] + k * cell_size
        base_index = len(vertices)

        vertices.extend(
            [
                (
                    base_x + dx * cell_size,
                    base_y + dy * cell_size,
                    base_z + dz * cell_size,
                )
                for dx, dy, dz in cube_vertex_offsets
            ]
        )
        faces.extend(
            [(base_index + a, base_index + b, base_index + c, base_index + d) for a, b, c, d in cube_faces]
        )

    return vertices, faces


def extract_last_json_object(stdout):
    """Return the last JSON object printed to stdout, if any."""
    output_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    for line in reversed(output_lines):
        if line.startswith("{"):
            return json.loads(line)
    return None


def get_python_executable_from_env_dir(env_dir):
    """Return the Python executable inside an environment directory."""
    python_name = "python.exe" if os.name == "nt" else "python"
    candidates = [
        os.path.join(env_dir, python_name),
        os.path.join(env_dir, "Scripts", python_name),
        os.path.join(env_dir, "bin", python_name),
    ]

    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate

    return None


def infer_conda_root(path):
    """Infer the conda installation root from an executable or directory path."""
    current = os.path.normpath(path)
    if os.path.isfile(current):
        current = os.path.dirname(current)

    tail = os.path.basename(current).lower()
    parent_tail = os.path.basename(os.path.dirname(current)).lower()

    if tail in {"scripts", "condabin", "bin"}:
        if tail == "bin" and parent_tail == "library":
            return os.path.dirname(os.path.dirname(current))
        return os.path.dirname(current)

    return current


def get_conda_roots():
    """Return likely conda installation roots on the current machine."""
    home_dir = os.path.expanduser("~")
    roots = []
    seen = set()
    candidates = [
        os.environ.get("CONDA_PREFIX"),
        os.environ.get("CONDA_EXE"),
        os.environ.get("MAMBA_ROOT_PREFIX"),
        os.environ.get("MAMBA_EXE"),
        os.path.join(home_dir, "miniconda3"),
        os.path.join(home_dir, "anaconda3"),
        os.path.join(home_dir, "mambaforge"),
        os.path.join(home_dir, "miniforge3"),
        os.path.join("C:\\", "ProgramData", "miniconda3"),
        os.path.join("C:\\", "ProgramData", "anaconda3"),
    ]

    for candidate in candidates:
        if not candidate:
            continue

        root = infer_conda_root(candidate)
        if not os.path.isdir(root):
            continue

        normalized = os.path.normcase(os.path.normpath(root))
        if normalized in seen:
            continue

        seen.add(normalized)
        roots.append(root)

    return roots


def get_conda_executable_candidates(manager):
    """Return concrete conda or mamba executables instead of relying on PATH."""
    executable_name = "conda.exe" if manager == "conda" else "mamba.exe"
    script_name = "conda.bat" if manager == "conda" else "mamba.bat"
    candidates = []
    seen = set()

    explicit = os.environ.get("CONDA_EXE" if manager == "conda" else "MAMBA_EXE")
    if explicit:
        candidates.append(explicit)

    discovered = shutil.which(manager)
    if discovered:
        candidates.append(discovered)

    for root in get_conda_roots():
        candidates.extend(
            [
                os.path.join(root, "Scripts", executable_name),
                os.path.join(root, "condabin", script_name),
                os.path.join(root, "Library", "bin", script_name),
            ]
        )

    resolved_candidates = []
    for candidate in candidates:
        if not candidate or not os.path.isfile(candidate):
            continue

        normalized = os.path.normcase(os.path.normpath(candidate))
        if normalized in seen:
            continue

        seen.add(normalized)
        resolved_candidates.append(candidate)

    return resolved_candidates


def get_conda_env_python(env_name):
    """Return the Python executable for a named conda environment if it exists."""
    if not env_name:
        return None

    if os.path.isdir(env_name):
        return get_python_executable_from_env_dir(env_name)

    for root in get_conda_roots():
        if env_name.lower() == "base":
            python_exe = get_python_executable_from_env_dir(root)
        else:
            python_exe = get_python_executable_from_env_dir(os.path.join(root, "envs", env_name))

        if python_exe:
            return python_exe

    return None


def get_optional_scene_string(scene, attribute_name):
    """Return a stripped scene string property when it exists."""
    value = getattr(scene, attribute_name, "")
    if not isinstance(value, str):
        return ""
    return value.strip().strip("\"'")


def get_python_command_candidates(scene):
    """Return Python commands that may provide access to the HELIOS package.

    The add-on no longer exposes environment settings in the UI, so this
    resolver prefers automatic discovery and only consults optional scene
    properties when they still exist in an older file/session.
    """
    env_name = get_optional_scene_string(scene, "env_name")
    env_manager = get_optional_scene_string(scene, "env_manager").lower()
    target_env_name = env_name or "helios-dev"
    candidates = []
    seen = set()

    def add_candidate(command):
        normalized = tuple(
            os.path.normcase(os.path.normpath(part)) if index == 0 and os.path.isabs(part) else part
            for index, part in enumerate(command)
        )
        if normalized in seen:
            return
        seen.add(normalized)
        candidates.append(command)

    if env_name and os.path.isfile(env_name):
        add_candidate([env_name])
    elif env_name and os.path.isdir(env_name):
        python_exe = get_python_executable_from_env_dir(env_name)
        if python_exe:
            add_candidate([python_exe])
    elif env_manager == "venv" and env_name:
        venv_dir = os.path.join(scene.helios_root, env_name)
        python_exe = get_python_executable_from_env_dir(venv_dir)
        if python_exe:
            add_candidate([python_exe])

    conda_python = get_conda_env_python(target_env_name)
    if conda_python:
        add_candidate([conda_python])

    managers_to_try = [env_manager] if env_manager in {"conda", "mamba"} else ["conda", "mamba"]
    for manager in managers_to_try:
        for executable in get_conda_executable_candidates(manager):
            add_candidate([executable, "run", "-n", target_env_name, "python"])

    add_candidate(["python"])
    return candidates


def query_scene_part_bbox_with_helios(scene, loader_type, source_path, loader_params):
    """Ask a HELIOS-enabled Python interpreter for the scene-part bounding box."""
    payload = {
        "loader_type": loader_type,
        "asset_path": source_path,
        "params": loader_params,
    }
    errors = []

    for command in get_python_command_candidates(scene):
        try:
            result = run_scene_part_python_query(scene, command, _BBOX_QUERY_SCRIPT, payload)
        except OSError as exc:
            errors.append(f"{' '.join(command)}: {exc}")
            continue

        if result.returncode != 0:
            stderr = result.stderr.strip().splitlines()
            errors.append(stderr[-1] if stderr else f"{' '.join(command)} failed")
            continue

        data = extract_last_json_object(result.stdout)
        if data is not None:
            lower, upper = data["bounds"]
            return (tuple(lower), tuple(upper)), errors

        errors.append(f"{' '.join(command)} returned no JSON bounding box")

    return None, errors


def query_geotiff_preview_mesh(scene, source_path):
    """Create a sampled terrain mesh preview for a GeoTIFF scene part."""
    payload = {
        "asset_path": source_path,
        "max_dimension": MAX_TERRAIN_PREVIEW_DIMENSION,
    }
    errors = []

    for command in get_python_command_candidates(scene):
        try:
            result = run_scene_part_python_query(scene, command, _GEOTIFF_PREVIEW_SCRIPT, payload)
        except OSError as exc:
            errors.append(f"{' '.join(command)}: {exc}")
            continue

        if result.returncode != 0:
            stderr = result.stderr.strip().splitlines()
            errors.append(stderr[-1] if stderr else f"{' '.join(command)} failed")
            continue

        data = extract_last_json_object(result.stdout)
        if data is not None and data.get("vertices") and data.get("faces"):
            return data, errors

        errors.append(f"{' '.join(command)} returned no GeoTIFF preview data")

    return None, errors


def query_scene_part_preview_from_xyz(source_path, loader_params):
    """Build a voxelized mesh preview from an XYZ point cloud."""
    separator = loader_params.get("separator")
    voxel_size = float(loader_params.get("voxelSize", 0.0) or 0.0)
    if voxel_size <= 0:
        return None, ["XYZ preview requires a positive voxelSize"]

    occupied_cells = set()

    with open(source_path, "r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped or stripped.startswith("//"):
                continue

            parts = stripped.split(separator) if separator else stripped.split()
            parts = [value for value in parts if value]
            if len(parts) < 3:
                continue

            try:
                x, y, z = (float(parts[0]), float(parts[1]), float(parts[2]))
            except ValueError:
                continue

            occupied_cells.add(
                (
                    int(math.floor(x / voxel_size)),
                    int(math.floor(y / voxel_size)),
                    int(math.floor(z / voxel_size)),
                )
            )

    if not occupied_cells:
        return None, ["XYZ preview found no voxel cells"]

    occupied_cells, merge_factor = coarsen_voxel_cells(occupied_cells, MAX_VOXEL_PREVIEW_CELLS)
    cell_size = voxel_size * merge_factor
    vertices, faces = build_voxel_mesh_data(occupied_cells, (0.0, 0.0, 0.0), cell_size)
    return {
        "vertices": vertices,
        "faces": faces,
        "preview_kind": "xyz_voxels",
        "merge_factor": merge_factor,
    }, []


def query_scene_part_preview_from_vox(source_path):
    """Build a voxel mesh preview from a HELIOS VOX file."""
    min_corner = None
    voxel_size = None
    occupied_cells = set()

    with open(source_path, "r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("#min_corner:"):
                min_corner = tuple(float(value) for value in stripped.split(":", 1)[1].split())
                continue
            if stripped.startswith("#res:"):
                voxel_size = float(stripped.split(":", 1)[1].strip().split()[0])
                continue
            if stripped[0] == "#" or not stripped[0].isdigit():
                continue

            parts = stripped.split()
            if len(parts) < 3:
                continue
            occupied_cells.add((int(parts[0]), int(parts[1]), int(parts[2])))

    if min_corner is None or voxel_size is None:
        return None, ["VOX preview is missing min_corner or res metadata"]
    if not occupied_cells:
        return None, ["VOX preview found no voxel cells"]

    occupied_cells, merge_factor = coarsen_voxel_cells(occupied_cells, MAX_VOXEL_PREVIEW_CELLS)
    cell_size = voxel_size * merge_factor
    vertices, faces = build_voxel_mesh_data(occupied_cells, min_corner, cell_size)
    return {
        "vertices": vertices,
        "faces": faces,
        "preview_kind": "voxels",
        "merge_factor": merge_factor,
    }, []


def create_scene_part_preview(context, scene, name, loader_type, source_path, loader_params):
    """Create the best available visible preview for a non-OBJ scene part."""
    errors = []

    try:
        if loader_type == "geotiffloader":
            preview_data, errors = query_geotiff_preview_mesh(scene, source_path)
            if preview_data is not None:
                return (
                    create_preview_mesh_object(
                        context,
                        name,
                        preview_data["vertices"],
                        preview_data["faces"],
                        loader_type,
                        source_path,
                        preview_kind="terrain_mesh",
                        smooth_shading=True,
                    ),
                    "mesh",
                    errors,
                )
        elif loader_type == "xyzloader":
            preview_data, errors = query_scene_part_preview_from_xyz(source_path, loader_params)
            if preview_data is not None:
                return (
                    create_preview_mesh_object(
                        context,
                        name,
                        preview_data["vertices"],
                        preview_data["faces"],
                        loader_type,
                        source_path,
                        preview_kind=preview_data["preview_kind"],
                    ),
                    "mesh",
                    errors,
                )
        elif loader_type == "detailedvoxels":
            preview_data, errors = query_scene_part_preview_from_vox(source_path)
            if preview_data is not None:
                return (
                    create_preview_mesh_object(
                        context,
                        name,
                        preview_data["vertices"],
                        preview_data["faces"],
                        loader_type,
                        source_path,
                        preview_kind=preview_data["preview_kind"],
                    ),
                    "mesh",
                    errors,
                )
    except Exception as exc:
        errors.append(str(exc))

    bounds, bbox_errors = resolve_scene_part_bbox(scene, loader_type, source_path, loader_params)
    errors.extend(bbox_errors)
    if bounds is None:
        return None, None, errors

    return (
        create_bbox_placeholder(context, name, bounds, loader_type, source_path),
        "bbox",
        errors,
    )


def query_scene_part_bbox_from_xyz(source_path, loader_params):
    """Estimate an XYZ loader bounding box directly from the point cloud file."""
    separator = loader_params.get("separator")
    voxel_size = float(loader_params.get("voxelSize", 0.0) or 0.0)
    min_corner = [float("inf")] * 3
    max_corner = [float("-inf")] * 3

    with open(source_path, "r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue

            parts = stripped.split(separator) if separator else stripped.split()
            parts = [value for value in parts if value]
            if len(parts) < 3:
                continue

            try:
                xyz = [float(parts[0]), float(parts[1]), float(parts[2])]
            except ValueError:
                continue

            for index, value in enumerate(xyz):
                min_corner[index] = min(min_corner[index], value)
                max_corner[index] = max(max_corner[index], value)

    if min_corner[0] == float("inf"):
        return None

    half_voxel = voxel_size / 2.0
    lower = tuple(value - half_voxel for value in min_corner)
    upper = tuple(value + half_voxel for value in max_corner)
    return lower, upper


def query_scene_part_bbox_from_vox(source_path):
    """Estimate a VOX loader bounding box from the file header."""
    with open(source_path, "r", encoding="utf-8") as handle:
        header = "".join(handle.readline() for _ in range(8))

    min_match = re.search(r"#min_corner:\s*([^\n#]+)", header)
    max_match = re.search(r"#max_corner:\s*([^\n#]+)", header)
    res_match = re.search(r"#res:\s*([^\s#]+)", header)
    if not (min_match and max_match and res_match):
        return None

    min_corner = tuple(float(value) for value in min_match.group(1).split())
    max_corner = tuple(float(value) for value in max_match.group(1).split())
    voxel_size = float(res_match.group(1))
    half_voxel = voxel_size / 2.0

    lower = tuple(value + half_voxel for value in min_corner)
    upper = tuple(value - half_voxel for value in max_corner)
    return lower, upper


def resolve_scene_part_bbox(scene, loader_type, source_path, loader_params):
    """Resolve the best-effort bounding box for a non-OBJ scene part."""
    bounds, errors = query_scene_part_bbox_with_helios(
        scene,
        loader_type,
        source_path,
        loader_params,
    )
    if bounds is not None:
        return bounds, errors

    if loader_type == "xyzloader":
        local_bounds = query_scene_part_bbox_from_xyz(source_path, loader_params)
        if local_bounds is not None:
            return local_bounds, errors

    if loader_type == "detailedvoxels":
        local_bounds = query_scene_part_bbox_from_vox(source_path)
        if local_bounds is not None:
            return local_bounds, errors

    return None, errors


def iter_action_fcurves(action):
    """Yield animation curves from legacy and Blender 5 layered actions."""
    if action is None:
        return

    legacy_fcurves = getattr(action, "fcurves", None)
    if legacy_fcurves is not None:
        yield from legacy_fcurves
        return

    for layer in getattr(action, "layers", ()):
        for strip in getattr(layer, "strips", ()):
            for channelbag in getattr(strip, "channelbags", ()):
                yield from channelbag.fcurves


def get_object_animation_frame_range(obj):
    """Return the frame range covered by an object's animation curves."""
    action = getattr(getattr(obj, "animation_data", None), "action", None)
    if action is None:
        return None

    frames = []
    for fcurve in iter_action_fcurves(action):
        if fcurve.data_path not in {
            "location",
            "rotation_euler",
            "rotation_quaternion",
        }:
            continue
        frames.extend(keyframe.co.x for keyframe in fcurve.keyframe_points)

    if frames:
        return min(frames), max(frames)

    action_frame_range = getattr(action, "frame_range", None)
    if action_frame_range is not None and len(action_frame_range) >= 2:
        start_frame = float(action_frame_range[0])
        end_frame = float(action_frame_range[1])
        if math.isfinite(start_frame) and math.isfinite(end_frame):
            return start_frame, end_frame

    return None


def sample_platform_animation_trajectory(scene, platform_obj, frame_range=None):
    """Sample a platform object's evaluated animation once per Blender frame."""
    fps_base = scene.render.fps_base or 1.0
    fps = scene.render.fps / fps_base
    if fps <= 0:
        fps = 24.0

    frame_range = frame_range or get_object_animation_frame_range(platform_obj)
    if frame_range is None:
        frame_range = (float(scene.frame_start), float(scene.frame_end))

    start_frame = int(math.floor(frame_range[0]))
    end_frame = int(math.ceil(frame_range[1]))
    sample_frames = list(range(start_frame, end_frame + 1))

    trajectory_dtype = np.dtype([
        ("t", "f8"),
        ("roll", "f8"),
        ("pitch", "f8"),
        ("yaw", "f8"),
        ("x", "f8"),
        ("y", "f8"),
        ("z", "f8"),
    ])
    trajectory_data = np.zeros(len(sample_frames), dtype=trajectory_dtype)

    original_frame = scene.frame_current
    original_subframe = getattr(scene, "frame_subframe", 0.0)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    previous_rotation = None

    try:
        for index, frame in enumerate(sample_frames):
            time_seconds = (frame - start_frame) / fps
            scene.frame_set(frame)
            bpy.context.view_layer.update()

            evaluated_obj = platform_obj.evaluated_get(depsgraph)
            matrix_world = evaluated_obj.matrix_world.copy()
            location = matrix_world.to_translation()
            rotation = (
                matrix_world.to_euler('XYZ', previous_rotation)
                if previous_rotation is not None
                else matrix_world.to_euler('XYZ')
            )
            previous_rotation = rotation.copy()
            
            trajectory_data[index]["t"] = time_seconds
            trajectory_data[index]["roll"] = math.degrees(rotation.x)
            trajectory_data[index]["pitch"] = math.degrees(rotation.y)
            trajectory_data[index]["yaw"] = math.degrees(rotation.z)*-1
            trajectory_data[index]["x"] = location.x
            trajectory_data[index]["y"] = location.y
            trajectory_data[index]["z"] = location.z
    finally:
        scene.frame_set(original_frame, subframe=original_subframe)
        bpy.context.view_layer.update()

    return trajectory_data


def export_platform_animation_trajectory(
    scene,
    platform_obj,
    trajectory_file,
    frame_range=None,
):
    """Write a frame-by-frame platform animation trajectory in HELIOS .trj format."""
    os.makedirs(os.path.dirname(trajectory_file), exist_ok=True)
    trajectory_data = sample_platform_animation_trajectory(
        scene,
        platform_obj,
        frame_range=frame_range,
    )
    write_trajectory(trajectory_file, trajectory_data)
    return len(trajectory_data)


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
