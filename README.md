
# 🔌 HELIOS++ Extension Suite

**HELIOS++ for Blender**

In a compact Blender add-on, create your own scene and generate survey scripts compatible with the [HELIOS++](https://github.com/3dgeo-heidelberg/helios) API.

## 💻 Installation

Requires Linux x86-64, Blender 5, and conda.

1. Clone the repository:
```bash
git clone https://github.com/wialb/HeliosBuilder.git
cd HeliosBuilder
```

2. Set up the conda environment and HELIOS++ automatically:
```bash
./setup.sh
```

<details>
<summary>... Or manually</summary>

Use only the commands matching Blender's Python version.

**Blender 5.0 / Python 3.11**

```bash
conda env create -f src/wheels/environment_311.yaml
conda activate blender-helios
python -m pip install src/wheels/helios-3.0.0a3.dev80+ge93d784d1-cp311-cp311-manylinux_2_28_x86_64.whl
```

**Blender 5.1/5.2 / Python 3.13**

```bash
conda env create -f src/wheels/environment_313.yaml
conda activate blender-helios
python -m pip install src/wheels/helios-3.0.0a3.dev80+ge93d784d1-cp313-cp313-manylinux_2_28_x86_64.whl
```

</details>


3. Launch Blender:
```bash
./launch_blender.sh
```

    - Drag & drop the addon in Blender (`HeliosBuilder.zip`)
    

The panel appears in the 3D Viewport Sidebar under the name "HELIOS++".
    - Press `n` in the Blender 3D Viewport to toggle the sidebar.

## 🗂️ Compatibility & Requirements

**OS:** ![Linux](https://img.shields.io/badge/Linux-FCC624?logo=linux&logoColor=black) ![Windows](https://img.shields.io/badge/Windows-blue?logo=windows&logoColor=white)

**Blender versions:**
![Blender 5](https://img.shields.io/badge/Blender-5.0--5.2-orange?logo=blender&logoColor=white)

## 👥 UI Overview
- `HELIOS++` main panel: configurable output directory and access to subpanels.
- `Scene Import`: XML-based scene importer.
- `Platform Configuration`: pick platform type, add tripod (manual positioning) or import waypoints for MLS, ALS and ULS.
- `Scanner Configuration`: adjust head rotation, scan angles, pulse frequency, resolutions and beam divergence.
- `Export script`: create a standalone HELIOS++ Python survey script or run the survey directly with HELIOS from Blender's Python environment.

## ⌨ Usage
1. The output directory defaults to `//output`, meaning an `output` folder beside the saved `.blend` file. Change it in the HELIOS++ panel when needed.
2. Manually import and position your scene objects. If you already have an XML scene file ready, in "Scene Import" use `Import HELIOS++ from XML` to import sceneparts referenced by the XML file.
3. In "Platform Configuration" choose a platform type. For Tripods, specifiy a position, for moving platforms, specify waypoints.
<!--use `Import trajectory` to load a `.trj` file and create an animated platform object.-->
4. In "Scanner Configuration", choose a scanner and configure the parameters.
5. Click "Confirm" to add the platform and scanner to the survey
    - To change the parameters of a scanner, select its platform in the scene modify the scanner settings.
6. In the survey section, choose:
    - `Create` to save a standalone HELIOS++ API script in the selected output directory.
    - `Run` to execute a static TLS survey directly in Blender and write the point cloud.

Direct execution supports LAS, LAZ and XYZ output. NPY, LASPY and the live viewer remain available through a created standalone script.

## 📜 License
- TODO
