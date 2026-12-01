import os
import re
import shutil
from pathlib import Path

VERSION = re.compile(r"(?m)^Blender (\d+)\.(\d+)(?:\.(\d+))?[^\r\n]*")


def find_blender():
    on_path = shutil.which("blender")
    if on_path:
        return str(Path(on_path).resolve())
    if os.name == "nt":
        for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if key not in os.environ:
                continue
            vendor = Path(os.environ[key]) / "Blender Foundation"
            choices = sorted(vendor.glob("Blender */blender.exe"), reverse=True)
            if choices:
                return str(choices[0].resolve())
    return ""


def version_from_output(output):
    match = VERSION.search(output)
    if not match:
        raise ValueError("The application did not report a Blender version.")
    if (int(match[1]), int(match[2])) < (4, 5):
        raise ValueError(f"{match[0]} is too old. Use Blender 4.5 LTS or newer.")
    return match[0]
