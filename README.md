
<h1 align="center"><img src="img/HeliosBuilder_logo.png" width=250></h1>


In a compact Blender add-on, create your own scene and run the survey directly in Blender with a live preview. Also, generate survey scripts compatible with the [HELIOS++](https://github.com/3dgeo-heidelberg/helios) API.



## 🗂️ Compatibility & Requirements

**OS:** 
![Linux](https://img.shields.io/badge/Linux-FCC624?logo=linux&logoColor=black) 
![Windows](https://img.shields.io/badge/Windows-blue?logo=windows&logoColor=white)

**Blender versions:**
![Blender 5](https://img.shields.io/badge/Blender-5.0--5.2-orange?logo=blender&logoColor=white)

![Conda](https://img.shields.io/badge/Conda-required-44A833?logo=anaconda&logoColor=white)


## 💻 Installation

1. Clone the repository

   ```bash
   git clone https://github.com/3dgeo-heidelberg/heliosbuilder.git
   cd heliosbuilder
   ```

2. Set up the conda environment

   The setup scripts download the matching HELIOS++ wheel from HeiBOX and install it automatically. An internet connection and `curl` are required.

   <details>
   <summary><strong>Linux</strong></summary>

      Use the commands matching your Blender version:

      * **Blender 5.0**

      ```bash
      src/wheels/environment_blender_5p0.sh
      ```

      * **Blender 5.1 or 5.2**

      ```bash
      src/wheels/environment_blender_5p1_5p2.sh
      ```

   </details>

   <details>
   <summary><strong>Windows</strong></summary>

      Use the commands matching your Blender version:

      * **Blender 5.0**

      ```bash
      src\wheels\environment_blender_5p0.bat
      ```

      * **Blender 5.1 or 5.2**

      ```bash
      src\wheels\environment_blender_5p1_5p2.bat
      ```
   </details>


3. Launch Blender

   Launch Blender through the provided script each time you use heliosbuilder to ensure access to HELIOS++ and its dependencies. Choose the launcher matching your operating system:

   <details>
   <summary><strong>Linux</strong></summary>

   ```bash
   ./launch_blender_linux.sh
   ```
   </details>

   <details>
   <summary><strong>Windows</strong></summary>

   ```bash
   launch_blender_windows.bat
   ```

   </details>


   
   > **Note**
   > 
   > If Blender is not detected automatically, provide the path to the Blender executable manually.
   >
   > <details>
   > <summary><strong>Linux</strong></summary>
   >
   > ```bash
   > ./launch_blender_linux.sh /path/to/blender-5.X/blender
   > ```
   >
   > </details>
   >
   > <details>
   > <summary><strong>Windows</strong></summary>
   >
   > ```bash
   > launch_blender_windows.bat "D:\path\to\Blender\blender.exe"
   > ```
   >
   > </details>


4. Install the add-on

   * Download the last release of the addon (`heliosbuilder.zip`)
   * Drag & drop the addon `.zip` file into Blender
   * The panel appears in the **3D Viewport Sidebar** under the name **HELIOS++**
   * Press `n` in the Blender 3D Viewport to toggle the sidebar


## 👥 UI Overview

The **HELIOS++** panel is available in the 3D Viewport sidebar. It is organized into a few main sections:

- **Scene and Survey Import**: optionally import a HELIOS++ scene or an exported survey script.
- **Platform Configuration**: add a stationary platform or create a moving platform’s trajectory from waypoints or a Blender curve.
- **Scanner**: choose a scanner profile, adjust scan coverage, and show an approximate field-of-view preview.
- **Advanced Scanner Settings**: optionally adjust scanner orientation, beam spacing, and laser properties.
- **Advanced Material Properties**: optionally configure classification, reflectance, spectra, etc.
- **Output Configuration**: choose the output format and live preview option.
- **Survey**: run the simulation directly in Blender or create a standalone Python script.

## ⌨ Usage

1. Create or import the desired scene.
2. Choose the output directory at the top of the **HELIOS++** panel.
3. Configure and add a platform. Add a trajectory when using a moving platform.
4. Select the platform, then choose a scanner profile and adjust its settings if needed.
5. Select the scene mesh objects that should be included in the survey.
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
