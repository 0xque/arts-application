from pathlib import Path

packaging = Path(SPECPATH).resolve()
root = packaging.parent
source = root / "src"
application = source / "arts"
assets = [
    (str(application / "resources" / "arts.svg"), "arts/resources"),
    (str(application / "blender" / "worker.py"), "arts/blender"),
]
analysis = Analysis(
    [str(root / "scripts" / "launch.py")],
    pathex=[str(source)],
    datas=assets,
    hiddenimports=["PySide6.QtSvg"],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets"],
)
archive = PYZ(analysis.pure)
program = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="ArTs",
    strip=False,
    upx=False,
    console=False,
    icon=str(packaging / "work" / "arts.ico"),
)
distribution = COLLECT(
    program,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="ArTs",
)
