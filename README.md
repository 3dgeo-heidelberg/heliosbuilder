
# 🔌 HELIOS++ Extension Suite

**HELIOS++ for Blender**

In a compact Blender add-on, create your own scene and generate survey scripts compatible with the [HELIOS++](https://github.com/3dgeo-heidelberg/helios) API.

## 💻 Installation of HeliosForBlender
1. Clone the repository
```bash
git clone https://github.com/wialb/HeliosExtensionSuite.git
cd HeliosExtensionSuite
```
2. Build the self-contained Blender Extension with Blender 4.2 or newer
```bash
blender --command extension build --source-dir src --output-dir dist
```
3. Install and enable the extension:
    - In Blender, Edit → Preferences → Get Extensions → top-right menu → Install from Disk...
    - Select the extension `.zip` created in `dist/`
4. The panel will appear in the 3D Viewport Sidebar under the name "HELIOS++"      
    - Press `n` in the Blender 3D Viewport to toggle the sidebar.

HELIOS++ and its Python dependencies must be installed in a Python environment compatible with Blender. Launch Blender with `--python-use-system-env` and expose that environment through `PYTHONPATH`.

## 🗂️ Compatibility & Requirements

**OS:** ![Linux](https://img.shields.io/badge/Linux_x86--64-FCC624?logo=linux&logoColor=black)

**Blender versions:**
![Blender 4.2+](https://img.shields.io/badge/Blender-4.2%2B-orange?logo=blender&logoColor=white)
![Blender 5.0](https://img.shields.io/badge/Blender-5.0-orange?logo=blender&logoColor=white)

![HELIOS++ API](https://img.shields.io/badge/HELIOS++_API-3.0_alpha-red)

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
    - `Run` to create the script and execute it in a background Blender process using HELIOS from the active Python environment. Progress and cancellation remain available in the panel; results are written to the selected output directory and the run log is saved beside the generated script.

Direct background execution currently supports LAS, LAZ and XYZ output. Disable the HELIOS++ live viewer before running directly; NPY, LASPY and the live viewer remain available through a created standalone script.

## 📜 License
- TODO
