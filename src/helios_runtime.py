"""Install and locate the HELIOS++ runtime for Blender's bundled Python."""

import os
from pathlib import Path
import platform
import shutil
import site
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

# Published HELIOS++ wheels by platform and Blender Python version.
HELIOS_VERSION = "3.0.0a3.dev170+ge2f45bcb3"
WHEEL_BUILDS = {
    ("linux", "3.11"): ("manylinux_2_28_x86_64", "a56a61aaa5eb42f5b747"),
    ("linux", "3.13"): ("manylinux_2_28_x86_64", "240f729832bf42a4b539"),
    ("win32", "3.11"): ("win_amd64", "745243d6a008406e9c3c"),
    ("win32", "3.13"): ("win_amd64", "82590f46f99a478a8c32"),
}


def python_version():
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def bundled_python():
    bundled = Path(sys.base_prefix)
    if sys.platform == "win32":
        candidates = (bundled / "bin" / "python.exe", bundled / "python.exe")
        python = next((path for path in candidates if path.is_file()), candidates[0])
    else:
        python = bundled / "bin" / f"python{python_version()}"
    if not python.is_file():
        raise FileNotFoundError(f"Blender's bundled Python was not found at {python}.")
    return python


def runtime_paths():
    version = python_version()
    abi = f"cp{version.replace('.', '')}"
    if sys.platform == "win32":
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        packages = Path("Lib", "site-packages")
        python = Path("Scripts", "python.exe")
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        packages = Path("lib", f"python{version}", "site-packages")
        python = Path("bin", "python")
    env_dir = cache / "heliosbuilder" / f"{HELIOS_VERSION}-{abi}"
    return env_dir, env_dir / packages, env_dir / python


def runtime_installed():
    env_dir, packages, _python = runtime_paths()
    return (env_dir / ".ready").is_file() and (packages / "helios" / "__init__.py").is_file()


def activate_runtime():
    if runtime_installed():
        site.addsitedir(str(runtime_paths()[1]))


def install_helios(*, repair=False):
    version = python_version()
    build = WHEEL_BUILDS.get((sys.platform, version))
    if build is None or platform.machine().lower() not in {"x86_64", "amd64"}:
        raise RuntimeError("HELIOS++ setup supports Blender 5.0–5.2 on Linux and Windows x64.")

    env_dir, _packages, venv_python = runtime_paths()
    python = bundled_python()
    abi = f"cp{version.replace('.', '')}"
    wheel_platform, download_id = build
    ready = env_dir / ".ready"
    reinstall = repair and ready.is_file()
    ready.unlink(missing_ok=True)

    print(f"Installing HELIOS++ for Blender Python {version}. This only runs once.", flush=True)
    subprocess.run([str(python), "-I", "-m", "venv", str(env_dir)], check=True)

    filename = f"heliospp-{HELIOS_VERSION}-{abi}-{abi}-{wheel_platform}.whl"
    url = f"https://heibox.uni-heidelberg.de/f/{download_id}/?dl=1"
    with TemporaryDirectory(prefix="heliosbuilder-wheel-") as temp_dir:
        wheel = Path(temp_dir) / filename
        print("Downloading the HELIOS++ wheel from HeiBOX...", flush=True)
        with urlopen(url, timeout=60) as response, wheel.open("wb") as target:
            shutil.copyfileobj(response, target)
        command = [str(venv_python), "-I", "-m", "pip", "install"]
        if reinstall:
            command.append("--force-reinstall")
        subprocess.run([*command, str(wheel)], check=True)
        # This wheel creates its default "output" directory at import time.
        subprocess.run(
            [str(venv_python), "-I", "-c", "import helios, _helios, laspy, lazrs"],
            cwd=temp_dir,
            check=True,
        )
    ready.touch()


def main():
    if sys.argv[-1:] == ["--install-only"]:
        install_helios(repair=True)
        return

    import bpy

    if not runtime_installed():
        install_helios()

    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    env["PYTHONPATH"] = str(runtime_paths()[1])
    subprocess.Popen([bpy.app.binary_path, "--python-use-system-env"], env=env)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"HELIOS++ setup failed: {error}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
