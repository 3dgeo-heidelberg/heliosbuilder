# Installation
**Check for your exact Blender version**

```bash
 blender --background --python-expr "import sys; print(sys.version)"
```
> [!IMPORTANT]
> The add-on runs on Blender 5

**From the repository root, setup the environment for HELIOS++**

> [!IMPORTANT]
> For Blender 5.0 use `environment_311.yaml` (Python 3.11)

```bash
conda env create -f src/wheels/environment_311.yaml
conda activate blender-helios
```

```bash
# Install HELIOS++
pip install src/wheels/helios-3.0.0a3.dev80+ge93d784d1-cp311-cp311-manylinux_2_28_x86_64.whl
```

> [!IMPORTANT]
> For Blender 5.1 and 5.2 use `environment_313.yaml` (Python 3.13)

```bash
conda env create -f src/wheels/environment_313.yaml
conda activate blender-helios
```

```bash
# Install HELIOS++
pip install src/wheels/helios-3.0.0a3.dev80+ge93d784d1-cp313-cp313-manylinux_2_28_x86_64.whl
```

**Build the extention**

```bash
mkdir addon
blender --command extension build --source-dir src --output-dir addon
```

**Launch blender**

```bash
VENV_SITE="$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')" PYTHONPATH="$VENV_SITE" blender --python-use-system-env
```

**Optional: test if Blender can use HELIOS++.**
**In Blender, open a script and run the following:**
```python
import sys
import helios
print(sys.version)
print(helios.__file__)
```