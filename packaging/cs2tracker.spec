# PyInstaller-Spec für den CS2-Tracker (Ordner-Variante: startet schneller und löst seltener Virenscanner aus
# als eine einzelne Exe). Bauen:  build.bat / ./build.sh   oder   pyinstaller packaging/cs2tracker.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent

datas = [(str(ROOT / "dashboard_template.html"), ".")]
binaries = []
# demoparser2 holt diese Pakete erst zur Laufzeit (Rust: pyarrow-Array -> polars.from_arrow -> to_pandas),
# PyInstaller sieht die Importe deshalb nicht. Die Hooks der Pakete sammeln den Rest ein.
hiddenimports = ["pandas", "pyarrow", "polars"]
for pkg in ("demoparser2",):   # Rust-Erweiterung: alles einsammeln, was das Paket mitbringt
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "cs2tracker.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "tests", "jinja2", "scipy", "sqlalchemy",
              "pyarrow.flight", "pyarrow.parquet", "pyarrow.dataset", "pyarrow.substrait", "pyarrow.gandiva",
              "pyarrow.orc", "pyarrow.acero"],
    noarchive=False,
)

# pyarrow bringt Netzwerk- und Speicherformate mit, die der Tracker nie nutzt. Die Kern-Bibliotheken (libarrow,
# compute, acero, dataset, parquet, substrait) hängen aneinander und bleiben; weg kommen nur Teile, die nichts
# anderes lädt: Flight, S3, ORC, Gandiva, die Python-Module dafür und die C++-Header.
# --selftest prüft danach den Weg Arrow -> polars -> pandas, den demoparser2 nimmt.
import re
DROP_FILE = re.compile(r"^(lib)?arrow_(flight|s3)|^(lib)?arrow_python_(flight|parquet_encryption)|^(lib)?gandiva"
                       r"|^_(flight|s3fs|gcsfs|azurefs|hdfs|orc|dataset|parquet|substrait|acero)"
                       r"|\.(pyx|pxd|pxi|h|hpp|cc|lib)$", re.I)
DROP_DIR = re.compile(r"pyarrow[/\\](include|includes|src|tests)[/\\]", re.I)


def keep(entry) -> bool:
    name = entry[0].replace("\\", "/")
    return not (name.startswith("pyarrow/") and DROP_FILE.search(name.rsplit("/", 1)[-1])) and not DROP_DIR.search(entry[0])


a.binaries = [x for x in a.binaries if keep(x)]
a.datas = [x for x in a.datas if keep(x)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CS2-Tracker",
    console=True,          # Konsolenfenster zeigt Fortschritt und den Live-Server
    upx=False,             # UPX-gepackte Dateien lösen oft Fehlalarme aus
)
coll = COLLECT(exe, a.binaries, a.datas, name="CS2-Tracker", upx=False)
