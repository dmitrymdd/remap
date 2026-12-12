# PyInstaller build of REMAP for Windows, one folder (not onefile).
# Build: .venv\Scripts\pyinstaller remap.spec --noconfirm
# Result: dist\REMAP\REMAP.exe (zip the dist\REMAP folder for a GitHub release)
import os
import sys
from importlib.metadata import distribution


def dist_license(name):
    """License file of an installed package (shipped next to its binaries in the build)."""
    return next(str(f.locate()) for f in distribution(name).files if f.name.upper().startswith("LICENSE"))


# license texts go to _internal\licenses\<component>\ (fonts: their OFL files stay in remap\assets\fonts)
datas = [("src/remap/templates/maps/*.json", "remap/templates/maps"), ("src/remap/assets", "remap/assets"),
         ("LICENSE", "licenses/REMAP"), (dist_license("mido"), "licenses/mido"),
         (os.path.join(sys.base_prefix, "LICENSE.txt"), "licenses/Python"),
         ("licenses/LGPL-3.0.txt", "licenses/PySide6")]  # Qt for Python: LGPL-3.0 (text from gnu.org)

a = Analysis(
    ["tools/launcher.py"],
    pathex=["src"],
    datas=datas,
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtSvg"],
    noarchive=False,
)

# Qt parts the app does not use: software OpenGL, networking, TLS, SVG, Qt translations; the TUIO touch plugin
# (it needs Qt6Network). Python's _ssl and _hashlib go with libssl / libcrypto: the app imports neither ssl nor
# hashlib, and hashlib would fall back to its built-in hashes anyway.
UNUSED = ("opengl32sw.dll", "Qt6Network", "QtNetwork", "Qt6Svg", "libcrypto", "libssl", "_ssl.pyd", "_hashlib.pyd",
          "plugins/tls", "plugins/networkinformation", "plugins/imageformats/qsvg", "plugins/iconengines",
          "plugins/generic/qtuiotouchplugin", "PySide6/translations")


def used(entry):
    name = entry[0].replace("\\", "/")
    return not any(part in name for part in UNUSED)


a.binaries = [b for b in a.binaries if used(b)]
a.datas = [d for d in a.datas if used(d)]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="REMAP", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="REMAP", upx=False)
