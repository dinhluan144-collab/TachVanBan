"""Tự kiểm tra công cụ sau khi cài và tạo file hướng dẫn khai báo tay (được bộ cài .exe gọi)."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NGUON = Path(__file__).resolve().parent
DICH = Path("C:/Phần mềm của cơ quan/TachVanBan")

HUONG_DAN = """KHAI BÁO TRONG PAPERSTREAM CLICKSCAN (làm 1 lần trên mỗi máy)

1. Mở cửa sổ quản lý đích đến (Managing Destinations), chọn thêm mới.
2. Destination name:  Tach van ban
3. Destination:       Application
4. Application path (dán nguyên dòng dưới):

{python}

5. Parameters (xóa %f có sẵn, dán nguyên dòng dưới):

"{script}" --clickscan "%f"

6. Bấm OK. Ở mục "Assigned to scan operation" chọn: Tach van ban

7. Khi sửa đích đến này, bỏ chọn "Show preview edit screen" để không phải xem trước hai lần.

Định dạng file: PDF, không bật chia PDF theo số trang.
Không đổi tên hoặc di chuyển thư mục {dich}
"""


def tu_kiem_tra(thu_muc):
    """Tạo PDF ảnh gồm 2 văn bản, chạy công cụ đã cài và đếm số file tách ra."""
    import tkinter
    import pymupdf
    sys.path.insert(0, str(thu_muc))
    import duyet  # noqa: F401  (nạp được mã màn hình duyệt)
    tkinter.Tk().destroy()          # màn hình duyệt mở được
    font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "times.ttf"
    with tempfile.TemporaryDirectory() as tam, pymupdf.open() as anh:
        for co_tieu_de in (True, False, True):
            with pymupdf.open() as chu:
                p = chu.new_page()
                p.insert_font("F", fontfile=str(font))
                if co_tieu_de:
                    p.insert_text((130, 70), "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", fontsize=15, fontname="F")
                    p.insert_text((200, 95), "Độc lập - Tự do - Hạnh phúc", fontsize=14, fontname="F")
                for i in range(8):
                    p.insert_text((70, 200 + 25 * i),
                                  "Căn cứ quy định của pháp luật và theo đề nghị trong năm", fontsize=13, fontname="F")
                pix = p.get_pixmap(dpi=200)
            t = anh.new_page()
            t.insert_image(t.rect, pixmap=pix)
        mau = Path(tam) / "kiem tra.pdf"
        anh.save(mau)
        py = thu_muc / "python" / "python.exe"
        r = subprocess.run([str(py if py.exists() else sys.executable),
                            str(thu_muc / "tach_van_ban.py"), "--khong-duyet", str(mau)],
                           env={**os.environ, "TACH_KHONG_MO": "1"}, capture_output=True)
        so_trang = []
        for x in sorted(Path(tam).glob("*_DA_TACH_*/*.pdf")):
            with pymupdf.open(x) as d:
                so_trang.append(d.page_count)
        dung = r.returncode == 0 and so_trang == [2, 1]
        return dung, (r.stdout + r.stderr).decode("utf-8", "replace")


def main():
    if sys.argv[1:] == ["--thu"]:               # chỉ chạy thử tại chỗ (cập nhật, phát hành)
        dung, nhat_ky = tu_kiem_tra(NGUON)
        print("Chạy thử đạt." if dung else nhat_ky)
        return 0 if dung else 1
    # Có thể chỉ định thư mục khác: python cai_dat.py "D:\\Thư mục"
    dich = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DICH
    if os.path.normcase(NGUON) != os.path.normcase(dich):
        print(f"Đang chép vào {dich} ...")
        shutil.copytree(NGUON, dich, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "KHAI_BAO_CLICKSCAN.txt"))
    print("Đang kiểm tra công cụ (khoảng 10 giây) ...")
    dung, nhat_ky = tu_kiem_tra(dich)
    if not dung:
        print("KIỂM TRA THẤT BẠI. Chi tiết:\n" + nhat_ky)
        return 1
    hd = dich / "KHAI_BAO_CLICKSCAN.txt"
    hd.write_text(HUONG_DAN.format(python=dich / "python" / "pythonw.exe",
                                   script=dich / "tach_van_ban.py", dich=dich),
                  encoding="utf-8-sig")
    print("CÀI ĐẶT THÀNH CÔNG. Còn 1 bước khai báo trong ClickScan, xem file vừa mở:")
    print(hd)
    if os.environ.get("TACH_KHONG_MO") != "1":
        os.startfile(hd)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except PermissionError as e:
        print(f"\nKhông có quyền ghi: {e.filename}\n"
              "Hãy nhờ người quản trị cấp quyền ghi vào thư mục này.")
        sys.exit(1)
