# HELIOS++ Builder

**HELIOS++ for Blender**

In a compact Blender add-on, create your own scene and run the survey diretly in Blender with a live preview. Also, generate survey scripts compatible with the [HELIOS++](https://github.com/3dgeo-heidelberg/helios) API.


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
   git clone https://github.com/wialb/HeliosBuilder.git
   cd HeliosBuilder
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

   Blender needs to be launched from the dedicated conda environment. Use the following shell script depending on your OS:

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

   * Drag & drop the addon into Blender (`HeliosBuilder.zip`)
   * The panel appears in the **3D Viewport Sidebar** under the name **HELIOS++**
   * Press `n` in the Blender 3D Viewport to toggle the sidebar


## 👥 UI Overview

The **HELIOS++** panel is available in the 3D Viewport sidebar. It is organized into a few main sections:

- **Scene Import**: import an existing HELIOS++ scene or use Blender mesh objects.
- **Platform Configuration**: add a stationary or moving scanning platform.
- **Scanner Configuration**: select a scanner profile and adjust its settings.
- **Advanced Material Properties**: optionally add HELIOS++ material information.
- **Output Configuration**: choose the output format and live-preview option.
- **Survey**: create a Python survey script or run the survey directly in Blender.

## ⌨ Usage

1. Create or import the scene you want to scan.
2. Choose the output directory in the **HELIOS++** panel.
3. Configure and add a platform. Add a trajectory when using a moving platform.
4. Select a scanner profile and adjust its settings if needed.
5. Select the scene mesh objects that should be included in the survey.
6. Choose one of the survey actions:
   - **Create** saves a standalone HELIOS++ Python script and its scene files.
   - **Run** starts the survey directly in Blender and writes the point cloud.
7. When the action finishes, click the displayed path to open its folder.

## 📜 License

This project is licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE) for the complete license text.

HELIOS++ is installed separately and retains its own dual license. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
