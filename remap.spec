# PyInstaller build of REMAP for Windows, one folder (not onefile).
# Build: .venv\Scripts\pyinstaller remap.spec --noconfirm
# Result: dist\REMAP\REMAP.exe (zip the dist\REMAP folder for a GitHub release)
datas = [("src/remap/templates/maps/*.json", "remap/templates/maps"), ("src/remap/assets", "remap/assets")]

a = Analysis(
    ["tools/launcher.py"],
    pathex=["src"],
    datas=datas,
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtSvg"],
    noarchive=False,
)

# Qt parts the app does not use: software OpenGL, networking, TLS, SVG, Qt translations.
UNUSED = ("opengl32sw.dll", "Qt6Network", "QtNetwork", "Qt6Svg", "libcrypto", "libssl",
          "plugins/tls", "plugins/networkinformation", "plugins/imageformats/qsvg", "plugins/iconengines",
          "PySide6/translations")


def used(entry):
    name = entry[0].replace("\\", "/")
    return not any(part in name for part in UNUSED)


a.binaries = [b for b in a.binaries if used(b)]
a.datas = [d for d in a.datas if used(d)]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="REMAP", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="REMAP", upx=False)
