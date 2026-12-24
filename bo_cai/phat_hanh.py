"""Phát hành bản mới cho các máy: chạy thử, ký, tạo lại bộ cài, đẩy lên GitHub. Chạy bằng PHAT_HANH.bat."""
import base64
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
KHOA = GOC.parent / "KHOA_PHAT_HANH_TachVanBan" / "khoa.json"
sys.path.insert(0, str(GOC))
import cap_nhat as cn  # noqa: E402


def tao(goc, phien_ban, ghi_chu, khoa):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted([*goc.glob("*.py"), *goc.glob("*.bat"), goc / "phien_ban.txt"]):
            z.write(f, f.name)
    d = dict(phien_ban=phien_ban, ghi_chu=ghi_chu, goi=base64.b64encode(b.getvalue()).decode())
    dai = (khoa["n"].bit_length() + 7) // 8
    d["chu_ky"] = f"{pow(int.from_bytes(cn.khoi_pkcs1(cn.noi_dung_ky(d), dai), 'big'), khoa['d'], khoa['n']):x}"
    return d


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    khoa = json.loads(KHOA.read_text())
    if khoa["n"] != cn.KHOA_N:
        sys.exit("Khóa phát hành không khớp với khóa trong cap_nhat.py")
    ghi_chu = input("Bản này có gì mới? ").strip()
    if not ghi_chu:
        sys.exit("Chưa ghi nội dung mới, dừng lại.")
    print("Đang chạy thử...")
    if subprocess.run([sys.executable, str(GOC / "cai_dat.py"), "--thu"]).returncode:
        sys.exit("CHẠY THỬ KHÔNG ĐẠT, chưa phát hành.")
    so = cn.phien_ban()[0] + 1
    (GOC / "phien_ban.txt").write_text(f"{so}\n{ghi_chu}", encoding="utf-8")
    d = tao(GOC, so, ghi_chu, khoa)
    assert cn.dung_chu_ky(d)
    (GOC / "ban_moi.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    subprocess.run([sys.executable, str(GOC / "bo_cai" / "tao_bo_cai.py")], check=True)
    for lenh in (["add", "-A"], ["commit", "-m", f"Bản {so}: {ghi_chu}"], ["push"]):
        if subprocess.run(["git", "-C", str(GOC), *lenh]).returncode:
            sys.exit(f"\nBản {so} đã tạo nhưng CHƯA lên GitHub (lỗi ở bước git {lenh[0]}).")
    print(f"\nĐÃ PHÁT HÀNH BẢN {so}. Các máy sẽ tự cập nhật sau lần dùng công cụ kế tiếp.")


if __name__ == "__main__":
    main()
