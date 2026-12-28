# PyInstaller: pyinstaller --noconfirm trxconsole.spec
# Wynik: dist/TRX Console by SP3WRO/TRX Console by SP3WRO.exe
import glob, os, re, sys

NAME = "TRX Console by SP3WRO"
here = SPECPATH
version = re.search(r'^VERSION = "([\d.]+)"', open(os.path.join(here, "trx", "core.py"), encoding="utf8").read(), re.M)[1]

# libopus: z podanej ścieżki (OPUS_DLL, budowa na GitHubie) albo z zainstalowanego pakietu PyOgg
opus = [os.environ["OPUS_DLL"]] if os.environ.get("OPUS_DLL") else \
    [f for p in sys.path for f in glob.glob(os.path.join(p, "pyogg", "opus.dll"))][:1]
binaries = [(f, ".") for f in opus]

info = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    v = tuple(int(x) for x in version.split(".")) + (0,)
    info = VSVersionInfo(ffi=FixedFileInfo(filevers=v, prodvers=v), kids=[
        StringFileInfo([StringTable("040904B0", [StringStruct(k, x) for k, x in {
            "CompanyName": "SP3WRO", "FileDescription": NAME, "FileVersion": version, "InternalName": "trxconsole",
            "LegalCopyright": "Copyright (c) 2026 SP3WRO, MIT License", "OriginalFilename": NAME + ".exe",
            "ProductName": "TRX Console", "ProductVersion": version}.items()])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])])])

a = Analysis(["trx_console.py"], pathex=[here], binaries=binaries,
             datas=[("web", "web"), ("trx/defs", "trx/defs")],
             hiddenimports=["trx." + os.path.basename(f)[:-3] for f in glob.glob(os.path.join(here, "trx", "*.py")) if not f.endswith("__init__.py")],
             excludes=["tkinter", "PIL", "matplotlib", "scipy", "pyogg"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=NAME, console=False, icon="trx.ico", version=info, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)
