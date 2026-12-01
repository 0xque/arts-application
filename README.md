# ArTs Application

ArTs means Animated Renders to Sprites. It is a local PySide6 desktop app for turning animated FBX files into transparent PNG sequences, spritesheets, and Godot 4 `SpriteFrames`. It runs Blender in the background and keeps the source assets separate from the project.

## Run from source

You need Python 3.10 or newer, PySide6, Pillow, and Blender 4.5 LTS or newer. The desktop and conversion tests ran on Linux with Blender 5.2.3 LTS. Blender 5.1 on Windows is the target setup.

On Windows, run these from the project folder in PowerShell.

```powershell
.\scripts\setup-windows.ps1
.\scripts\launch-windows.ps1
```

If you have the wheels for your Python version and platform, pass `-Wheelhouse C:\path\to\wheels` to the setup script for an offline installation. The script installs packages into `config/.venv`. Once the packages and Blender are installed, conversion works offline.

On Linux with PySide6 and Pillow already available, run `python3 scripts/launch.py`. You can pass an existing `.arts` file as the first argument on either platform.

## Convert your first animation

1. Open ArTs. Check the Blender indicator in the bottom bar. If it asks for an executable, open **Settings**, browse to Blender, and select **Test installation**.
2. Select **New project** on the Dashboard and save an `.arts` file. ArTs saves edits as you apply them.
3. In Mixamo, choose **FBX Binary**, **With Skin**, **60 FPS**, and **None** for keyframe reduction. If you prefer the character to stay in one place and Mixamo offers **In Place** for the animation, select it before downloading.
4. Import the FBX. You can select several files at once or drop files and folders onto the window. To try the workflow without an FBX, select **Load sample animation**. Blender renders the original courier model bundled with ArTs.
5. In **Animations**, select a clip and check the detected source range and estimated output count. Use **Settings** on that page to adjust the source rate, target rate, loop, or frame range.
6. Select **Full preview** for timing and **Guides** to see the origin and ground baseline. **Quick preview** shows up to 12 representative frames.
7. Select **Convert animation**. ArTs shows progress in **Render Queue** and opens the resulting sequence in the preview panel. Find the files under **Exports**. By default, ArTs creates a folder named after the project with ` output` appended.

The defaults are 256 × 256 PNGs, EEVEE, 16 samples, 60 source FPS, and 30 output FPS. For an imported FBX, ArTs uses its reported rate as the initial source rate when it can. To use a CPU render engine, open **Settings → Custom settings** and select **Cycles CPU**.

## Keep animations aligned

Create and choose a profile on **Characters** before importing a batch. To move an existing animation to another profile, open **Animations → Manage animation → Assign character**.

A profile shares its camera across all its clips. Its most recent conversion supplies the profile preview image. Use the profile’s render or export settings to override the project defaults. **Camera** lets you choose a view, scale, and offsets. The default camera looks from the left and mirrors the rendered image to match the included courier’s right-facing direction. If your asset uses another forward axis, change the profile’s orientation or mirror setting and render a preview.

Select **Calibrate profile** after importing all the character’s animations. ArTs checks their evaluated bounds and sets a shared orthographic scale around the existing camera center. Use **Guides** to compare camera ground height and sprite origin across clips. If the camera clips an animation, adjust the shared framing and preview it again.

In **Sprite Editor**, edit the character’s settings or override them for one animation. The black and color silhouette modes preserve the PNG’s alpha channel. You can also add an outline or padding, pixelate, or scale the output by a whole number using nearest-neighbor sampling. **Use character settings** reverts the selected animation to the profile’s current settings.

To apply the same override to several animations, select **Batch overrides…**. Check the animations, choose **Edit selected…**, and set the sprite values. Select **Apply** to save the override for each checked animation.

## Handle root motion

Use **Preserve** to keep the motion in the frames. Use **Remove horizontal** to remove travel on Blender’s X/Y plane while keeping vertical travel. **Remove XYZ** removes translation on all three axes.

ArTs automatically trusts a uniquely named top-level `root` or `root_motion` bone. When it cannot identify one, specify the designated bone in **Animations → Settings**. Many Mixamo files expose hips as the top bone. Choose hips only when they represent the travel you intend to subtract. Metadata reports the original displacement where ArTs can identify a root.

## Configure export layout

Choose automatic or fixed columns, sheet gap, row-first or column-first ordering, and a maximum texture dimension in **Exports → Export settings**. **Plan current sheet** estimates the layout before rendering. **View spritesheet** opens a completed sheet. Frame files retain chronological order regardless of sheet layout.

## Export into Godot 4

In **Exports**, choose **Godot project** and select the folder containing `project.godot`. Convert an animation to create a new versioned folder under `res://arts_exports/`. Wait for Godot to import the PNGs, then assign the generated `.tres` resource to an `AnimatedSprite2D` node’s **Sprite Frames** property. Select the animation in the Inspector.

For a shared resource, select **Build Godot SpriteFrames…** and choose one character. ArTs lists the latest completed conversion for each eligible animation. Check the animations to include, set their FPS and loop flags, and use **Move up** and **Move down** to set the order in the resource. Select **Export SpriteFrames**. ArTs copies the checked animations' PNGs into the Godot project. The dialog shows the resource path and can open its folder.

To draw a pure black silhouette in Godot, set **CanvasItem → Visibility → Self Modulate** on the sprite to RGBA `(0, 0, 0, 1)`. The PNG alpha remains available.

## Cancellation and troubleshooting

- Pending jobs reopen with the project. Select **Start queue** to check the inputs and run them. If ArTs marks a job **Blocked**, open **Job details** to see which input or setting needs attention.
- **Cancel current** stops the active Blender process or requests cancellation during export. Select **Retry / resume** on a cancelled or interrupted row to reuse any validated cached PNGs.
- ArTs first writes final exports to a staging directory and exposes them as a completed conversion only after the files are ready. Cancellation during final publication can complete the already-written export.
- Move or rename an FBX with **Manage animation → Relocate FBX**, then inspect it again. A missing source remains referenced in the project for relocation.
- If EEVEE cannot start on your machine, use **Cycles CPU**. Select the failed queue row and choose **Job details** to see Blender’s output.
- If the sprite sheet exceeds the texture limit, change the grid, padding, or frame dimensions under **Exports** and **Settings**.
- Most fields autosave after **Apply**. The last completed project save remains readable if a later atomic write is interrupted. Use **Project options → Save project as** to make a separate copy.

Windows build steps, file formats, and what remains are documented separately. [Windows packaging](docs/WINDOWS.md), [architecture and formats](docs/ARCHITECTURE.md), [verification](docs/TESTING.md), [roadmap](docs/ROADMAP.md)
