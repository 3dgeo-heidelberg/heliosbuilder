"""Set up HELIOS++ using Blender's bundled Python, then open Blender."""

import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import bpy


# Same HELIOS++ builds as the Conda setup scripts in this directory.
HELIOS_VERSION = "3.0.0a3.dev170+ge2f45bcb3"
WHEEL_BUILDS = {
    ("linux", "3.11"): ("manylinux_2_28_x86_64", "a56a61aaa5eb42f5b747"),
    ("linux", "3.13"): ("manylinux_2_28_x86_64", "240f729832bf42a4b539"),
    ("win32", "3.11"): ("win_amd64", "745243d6a008406e9c3c"),
    ("win32", "3.13"): ("win_amd64", "82590f46f99a478a8c32"),
}


def install_helios(env_dir, version, abi, wheel_platform, download_id):
    bundled = Path(sys.base_prefix)
    if sys.platform == "win32":
        candidates = (bundled / "bin" / "python.exe", bundled / "python.exe")
        python = next((path for path in candidates if path.is_file()), candidates[0])
        venv_python = env_dir / "Scripts" / "python.exe"
    else:
        python = bundled / "bin" / f"python{version}"
        venv_python = env_dir / "bin" / "python"

    if not python.is_file():
        raise FileNotFoundError(f"Blender's bundled Python was not found at {python}.")

    print(f"Installing HELIOS++ for Blender Python {version}. This only runs once.", flush=True)
    subprocess.run([str(python), "-I", "-m", "venv", str(env_dir)], check=True)

    filename = f"heliospp-{HELIOS_VERSION}-{abi}-{abi}-{wheel_platform}.whl"
    url = f"https://heibox.uni-heidelberg.de/f/{download_id}/?dl=1"
    with TemporaryDirectory(prefix="heliosbuilder-wheel-") as temp_dir:
        wheel = Path(temp_dir) / filename
        print("Downloading the HELIOS++ wheel from HeiBOX...", flush=True)
        with urlopen(url, timeout=60) as response, wheel.open("wb") as target:
            shutil.copyfileobj(response, target)
        subprocess.run(
            [str(venv_python), "-I", "-m", "pip", "install", str(wheel)],
            check=True,
        )


def main():
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    build = WHEEL_BUILDS.get((sys.platform, version))
    if build is None or platform.machine().lower() not in {"x86_64", "amd64"}:
        raise RuntimeError("The no-Conda launcher supports Blender 5.0–5.2 on Linux and Windows x64.")

    abi = f"cp{version.replace('.', '')}"
    if sys.platform == "win32":
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        packages = Path("Lib", "site-packages")
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        packages = Path("lib", f"python{version}", "site-packages")
    env_dir = cache / "heliosbuilder" / f"{HELIOS_VERSION}-{abi}"
    ready = env_dir / ".ready"
    site_packages = env_dir / packages

    if not (ready.is_file() and (site_packages / "helios" / "__init__.py").is_file()):
        install_helios(env_dir, version, abi, *build)
        ready.touch()

    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    env["PYTHONPATH"] = str(site_packages)
    subprocess.Popen([bpy.app.binary_path, "--python-use-system-env"], env=env)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"HeliosBuilder launcher failed: {error}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
