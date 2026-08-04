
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

The extension bundles HELIOS++ and its Python dependencies. The current wheel set supports Linux x86-64 with Blender's CPython 3.11 or 3.13 runtime. No runtime `pip` installation is performed.

## 🗂️ Compatibility & Requirements

**OS:** ![Linux](https://img.shields.io/badge/Linux_x86--64-FCC624?logo=linux&logoColor=black)

**Blender versions:**
![Blender 4.2+](https://img.shields.io/badge/Blender-4.2%2B-orange?logo=blender&logoColor=white)
![Blender 5.0](https://img.shields.io/badge/Blender-5.0-orange?logo=blender&logoColor=white)

![HELIOS++ API](https://img.shields.io/badge/HELIOS++_API-3.0_alpha-red)

## 👥 UI Overview
- `HELIOS++` main panel: workspace entry, root folder selector and access to subpanels.
- `Scene Import`: XML-based scene importer.
- `Platform Configuration`: pick platform type, add tripod (manual positioning) or import waypoints for MLS, ALS and ULS.
- `Scanner Configuration`: adjust head rotation, scan angles, pulse frequency, resolutions and beam divergence.
- `Export script`: export a HELIOS++ Python survey script based on selected objects and settings.

## ⌨ Usage
❗ Make sure you copied the platform OBJ assets to your HELIOS++ root folder.❗
1. In the HELIOS++ panel set the HELIOS++ root folder (this should point to your HELIOS++ installation/data root).
2. Manually import and position your scene objects. If you already have an XML scene file ready, in "Scene Import" use `Import HELIOS++ from XML` to import sceneparts referenced by the XML file.
3. In "Platform Configuration" choose a platform type. For Tripods, specifiy a position, for moving platforms, specify waypoints.
<!--use `Import trajectory` to load a `.trj` file and create an animated platform object.-->
4. In "Scanner Configuration", choose a scanner and configure the parameters.
5. Click "Confirm" to add the platform and scanner to the survey
    - To change the parameters of a scanner, select its platform in the scene modify the scanner settings.
6. Generate a HELIOS++ API script via "Create HELIOS++ Script". The script will be saved in your HELIOS++ root folder.

## 📜 License
- TODO
