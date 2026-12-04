
<h1 align="center"><img src="img/HeliosBuilder_logo.png" width=250></h1>


In a compact Blender add-on, create your own scene and run the survey directly in Blender with a live preview. Also, generate survey scripts compatible with the [HELIOS++](https://github.com/3dgeo-heidelberg/helios) API.

## 🗂️ Compatibility & Requirements

**OS:** 
![Linux](https://img.shields.io/badge/Linux-FCC624?logo=linux&logoColor=black) 
![Windows](https://img.shields.io/badge/Windows-blue?logo=windows&logoColor=white)

**Blender versions:**
![Blender 5](https://img.shields.io/badge/Blender-5.0--5.3-orange?logo=blender&logoColor=white)

## 💻 Installation (Windows and Linux)

1. Download the add-on file from the [last release](https://github.com/3dgeo-heidelberg/heliosbuilder/releases) (`heliosbuilder.zip`)
2. Launch Blender 5.0-5.3 normally
3. Drag and drop the add-on in Blender and click "OK"
4. Press `n` in the 3D Viewport, open the **heliosbuilder** tab, and click **Set up heliosbuilder**
5. Once setup finishes, restart Blender

The setup downloads HELIOS++ once and requires **Allow Online Access** in Blender. If you encounter this issue, Edit > Preferences... > Get Extensions > Allow Online Access.


## 👥 UI Overview

The **heliosbuilder** panel is available in the 3D Viewport sidebar. It is organized into a few main sections:

- **Scene and Survey Import**: optionally import a HELIOS++ scene or an exported survey script.
- **Platform Configuration**: add a stationary platform or create a moving platform’s trajectory from waypoints or a Blender curve.
- **Scanner**: choose a scanner profile, adjust scan coverage, and show an approximate field-of-view preview.
- **Advanced Scanner Settings**: optionally adjust scanner orientation, beam spacing, and laser properties.
- **Advanced Material Properties**: optionally configure classification, reflectance, spectra, etc.
- **Output Configuration**: choose the output format and live preview option.
- **Survey**: run the simulation directly in Blender or create a standalone Python script.

## ⌨ Usage

1. Create or import the desired scene.
2. Choose the output directory at the top of the **heliosbuilder** panel.
3. Configure and add a platform. Add a trajectory when using a moving platform.
4. Select the platform, then choose a scanner profile and adjust its settings if needed.
5. Select specific scene meshes, or leave them unselected to use all visible scene meshes.
6. Optionally enable **Live Preview** before running.
7. Choose one of the survey actions:
   - **Create** saves a standalone HELIOS++ Python script and its scene files.
   - **Run** starts the survey directly in Blender and writes the point cloud in your output folder. Use **Stop** to cancel the ongoing simulation and delete the partial survey results.
8. Click **Open containing folder** to access the exported survey or completed point cloud.

Selected meshes with animated translation or rotation are exported automatically as a dynamic HELIOS++ scene. Set Blender's **Start/End frames** to the survey interval and use one visible platform. For TLS, scanner head rotation is adjusted to cover the chosen horizontal range over that interval. Animated scale and mesh deformation are not supported. Blender's point preview remains available; exported dynamic scripts disable HELIOS++'s built-in live viewer.

## 📜 License

This project is licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE) for the complete license text.

HELIOS++ is installed separately and retains its own dual license. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

#

> [Homepage](https://www.geog.uni-heidelberg.de/en/3dgeo) &nbsp;&middot;&nbsp; E-Mail [albert@uni-heidelberg.de](albert@uni-heidelberg.de)
