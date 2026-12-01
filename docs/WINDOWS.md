# Windows build

Run the build on Windows with Python and Blender installed. PyInstaller builds a folder for the host platform.

```powershell
.\scripts\setup-windows.ps1
.\scripts\build-windows.ps1
```

The intended result is `packaging\dist\ArTs\ArTs.exe`. Keep the entire `ArTs` folder together. Double-click `ArTs.exe` to start. Blender stays installed separately. Use **Settings → Test installation** if automatic detection misses it.

The build script makes a multisize ICO from the original SVG and includes both the artwork and the background Blender worker in the package. After building, launch the executable from Explorer. Create a project whose path contains a space, render the sample, then check PNG transparency and preview playback. Repeat with an authorized skinned FBX and Blender 5.1. Verify that a cancelled conversion resumes and that Godot loads the exported resource.

The Windows scripts and PyInstaller recipe are provided. This Linux session verified SVG-to-ICO conversion and the source application. Windows compilation and Explorer tests are pending.
