# Installation

> [!IMPORTANT]
> The add-on runs on Blender 5

**First check your Blender version**
```bash
 blender --background --python-expr "import sys; print(sys.version)"
```

**Automatic setup from the repository root**
```bash
./setup.sh
```

**Manual setup**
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

**Launch Blender**
```bash
./launch_blender.sh
```

**Optional: test if Blender can use HELIOS++.**
**In Blender, open a script and run the following:**
```python
import sys
import helios
print(sys.version)
print(helios.__file__)
```



**Optional: build the extension from source**
```bash
mkdir -p addon
blender --command extension build --source-dir src --output-filepath addon/HeliosBuilder.zip
```