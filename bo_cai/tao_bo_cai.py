"""Tạo lại CaiDat_TachVanBan.exe sau khi sửa mã nguồn. Chạy bằng TAO_BO_CAI.bat."""
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BO_CAI = Path(__file__).resolve().parent
GOC = BO_CAI.parent
RA = BO_CAI / "CaiDat_TachVanBan.exe"
CSC = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"

BO_MUC = {"__pycache__", ".git", "_moi", "ban_cu", "dang_chay"}
BO_FILE = {"KHAI_BAO_CLICKSCAN.txt", "ban_moi.json", ".gitignore"}

sys.stdout.reconfigure(encoding="utf-8")
with tempfile.TemporaryDirectory() as tam:
    goi = Path(tam) / "goi.zip"
    with zipfile.ZipFile(goi, "w", zipfile.ZIP_DEFLATED) as z:
        for f in GOC.rglob("*"):
            r = f.relative_to(GOC)
            if (f.is_file() and f != RA and f.suffix != ".log" and f.name not in BO_FILE
                    and not BO_MUC & set(r.parts)):
                z.write(f, r.as_posix())
    kq = subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/codepage:65001",
                         "/utf8output", f"/out:{RA}", f"/resource:{goi},goi.zip",
                         "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
                         "/r:System.Xml.Linq.dll", str(BO_CAI / "CaiDat.cs")], capture_output=True)
print(kq.stdout.decode("utf-8", "replace"))
if kq.returncode:
    sys.exit("KHÔNG TẠO ĐƯỢC BỘ CÀI")
print(f"Đã tạo {RA} ({RA.stat().st_size >> 20} MB)")
