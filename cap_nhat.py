"""Tự cập nhật: chạy ngầm sau mỗi lần dùng công cụ.

Tải 1 file nhỏ từ GitHub, kiểm tra chữ ký, chạy thử bản mới ở thư mục riêng, đạt mới thay.
Chỉ tải phần mềm về, không gửi hồ sơ hay thông tin nào đi. Nhật ký: cap_nhat.log
"""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

GOC = Path(__file__).resolve().parent
DIA_CHI = "https://raw.githubusercontent.com/dinhluan144-collab/TachVanBan/main/ban_moi.json"   # để trống thì không tự cập nhật
KHOA_N = 0xb6948ce2668c8fed9b3560386153ef0512374aaaf80c0af3adf9d8c7e092bae3830de232e26c7c364a5a3afe610b345a2be6ba12b5e7726996cb5e3592d7e9e0d2af6a3d6ab7e9fea8629548a48bce34f47998a26822bffe726da3f20a8aa54bdd262281bff3efa9089e42fad7266a9e88e30a78aff76a6e4306d6c605f761eb6fe7154135b405609d88abd7b8bc90635fba131500f5da39aa35c4b99b120b2d6750a22d22b1aecafecf037c39502b40555d6520eeb472f2d4a7540283e85f463750a27b8d3fbc4da232d01c764a952c32cafdc4a0597bba26ef1ce53570e08ce0eb04384c57ddecad1a7fabae247f0c89c48e79c2bdee34aa128c46f2eba5bba8489b304a4dac249f2316a489489e2596adf8f62dcd4f254df6e529625256e4e8dfeaacf76ae048a3bd8cc0021b7d3e19a0537ae4f399b00dc63490ff2a4f955029f30c06d5822fff5f94892d1a34ff46ab977a44aa7f9be7fcce2f63a0a90c6127af2835a5c18cb1ae9c0bfd40cb011149f4a92970363a41999b6eb78f8ff9          # khóa công khai; khóa bí mật chỉ nằm ở máy phát hành
KHOA_E = 65537
GIU = GOC / "dang_chay"
KHONG_CUA_SO = 0x08000000


def phien_ban():
    """(số phiên bản, ghi chú) của bản đang cài."""
    try:
        so, _, ghi_chu = (GOC / "phien_ban.txt").read_text(encoding="utf-8").partition("\n")
        return int(so), ghi_chu.strip()
    except (OSError, ValueError):
        return 0, ""


# --- Khóa: file đang được một tiến trình mở thì Windows không cho xóa, tiến trình chết thì xóa được.
def giu_cho(ten):
    GIU.mkdir(exist_ok=True)
    return open(GIU / ten, "w")


def con_giu(mau):
    con = False
    for f in GIU.glob(mau):
        try:
            f.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            con = True
    return con


def bat_dau_dung():
    """Công cụ gọi khi mở: báo đang chạy, và đợi nếu đúng lúc đang thay file."""
    try:
        f = giu_cho(f"cong_cu_{os.getpid()}")
    except OSError:
        return None
    het = time.time() + 20
    while con_giu("thay_file") and time.time() < het:
        time.sleep(0.2)
    return f


def chay_ngam():
    """Công cụ gọi khi xong việc: kiểm tra bản mới ở tiến trình riêng."""
    if DIA_CHI and not (GOC / ".git").exists():     # máy phát hành (có .git) không tự ghi đè mã nguồn
        subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), str(GOC / "cap_nhat.py")],
                         creationflags=KHONG_CUA_SO, close_fds=True)


def noi_dung_ky(d):
    return json.dumps([d["phien_ban"], d["ghi_chu"], d["goi"]], ensure_ascii=False).encode()


def khoi_pkcs1(du_lieu, dai):
    t = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(du_lieu).digest()
    return b"\0\1" + b"\xff" * (dai - len(t) - 3) + b"\0" + t


def dung_chu_ky(d):
    dai = (KHOA_N.bit_length() + 7) // 8
    ck = int(d["chu_ky"], 16)
    return 0 < ck < KHOA_N and pow(ck, KHOA_E, KHOA_N).to_bytes(dai, "big") == khoi_pkcs1(noi_dung_ky(d), dai)


def tai():
    with urllib.request.urlopen(DIA_CHI, timeout=20) as r:
        return json.loads(r.read(5_000_000))


def giai_nen(d, moi):
    shutil.rmtree(moi, ignore_errors=True)
    moi.mkdir()
    ten = []
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(d["goi"]))) as z:
        for t in z.namelist():
            if not re.fullmatch(r"\w+\.(py|bat|txt)", t):
                raise ValueError(f"tên file lạ trong gói: {t}")
            (moi / t).write_bytes(z.read(t))
            ten.append(t)
    return ten


def chay_thu(moi):
    (moi / "tessdata").mkdir()
    for f in (GOC / "tessdata").iterdir():
        shutil.copy2(f, moi / "tessdata")
    r = subprocess.run([str(Path(sys.executable).with_name("python.exe")), str(moi / "cai_dat.py"), "--thu"],
                       capture_output=True, creationflags=KHONG_CUA_SO, timeout=300)
    if r.returncode:
        raise ValueError("bản mới chạy thử không đạt: " + r.stdout.decode("utf-8", "replace")[-800:])


def thay(moi, ten):
    """Thay file khi không có cửa sổ nào của công cụ đang mở; lỗi giữa chừng thì trả lại bản cũ."""
    het = time.time() + 2 * 3600
    while True:
        khoa = giu_cho("thay_file")
        if not con_giu("cong_cu_*"):
            break
        khoa.close()
        con_giu("thay_file")
        if time.time() > het:
            raise ValueError("công cụ đang được dùng, để lần sau")
        time.sleep(3)
    cu = GOC / "ban_cu"
    shutil.rmtree(cu, ignore_errors=True)
    cu.mkdir()
    ten = sorted(ten, key=lambda t: t == "phien_ban.txt")       # số phiên bản đổi sau cùng
    co_san = [t for t in ten if (GOC / t).exists()]
    try:
        for t in co_san:
            shutil.copy2(GOC / t, cu / t)
        for t in ten:
            os.replace(moi / t, GOC / t)
    except OSError:
        for t in co_san:
            if (cu / t).exists():
                shutil.copy2(cu / t, GOC / t)
        raise
    finally:
        khoa.close()
        con_giu("thay_file")


def main():
    if con_giu("cap_nhat"):
        return
    khoa = giu_cho("cap_nhat")
    con_giu("cong_cu_*")                    # dọn dấu của những lần chạy đã xong
    moi = GOC / "_moi"
    try:
        d = tai()
        dang = phien_ban()[0]
        if not dung_chu_ky(d):
            raise ValueError("chữ ký không đúng, bỏ qua bản này")
        if d["phien_ban"] <= dang:
            return
        ten = giai_nen(d, moi)
        chay_thu(moi)
        thay(moi, ten)
        ghi(f"đã cập nhật từ bản {dang} lên bản {d['phien_ban']}")
    except Exception as e:                  # mất mạng, hết quyền ghi...: giữ bản cũ, lần sau thử lại
        ghi(f"chưa cập nhật được: {e}")
    finally:
        shutil.rmtree(moi, ignore_errors=True)
        khoa.close()
        con_giu("cap_nhat")


def ghi(s):
    f = GOC / "cap_nhat.log"
    cu = f.read_text(encoding="utf-8").splitlines()[-200:] if f.exists() else []
    f.write_text("\n".join(cu + [time.strftime("%Y-%m-%d %H:%M ") + s]) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
