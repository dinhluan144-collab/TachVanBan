"""Tách 1 file PDF scan cả hồ sơ thành từng văn bản riêng. Chạy hoàn toàn trên máy.

- Văn bản mới bắt đầu ở trang có quốc hiệu / tiêu ngữ (hoặc "ĐẢNG CỘNG SẢN VIỆT NAM").
- Dấu đỏ và chữ ở khối ký chỉ dùng để kiểm tra chéo: chỗ nào đáng ngờ sẽ ghi
  "CẦN XEM LẠI" trong file _BAO_CAO.csv.
"""
import csv
import os
import re
import sys
import time
import unicodedata
from datetime import date
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

import pymupdf

GOC = Path(__file__).resolve().parent
sys.path.insert(0, str(GOC))
import cap_nhat  # noqa: E402
if __name__ == "__main__":
    DANG_DUNG = cap_nhat.bat_dau_dung()     # trước khi nạp các file còn lại của công cụ
from trang import anh_trang, do_nghieng, them_lop_chu, xoay_nghieng  # noqa: E402

TESSDATA = "tessdata"   # tương đối so với GOC: Tesseract không mở được đường dẫn có dấu
DPI = 300
VUNG_DAU_TRANG = 0.40   # chỉ tìm quốc hiệu trong 40% phía trên của trang
DO_GIONG = 0.80         # OCR được phép sai khoảng 20% ký tự
TI_LE_DAU_DO = 0.0015   # tỉ lệ điểm ảnh đỏ tối thiểu để coi là có con dấu

QUOC_HIEU = "CONGHOAXAHOICHUNGHIAVIETNAM"
TIEU_NGU = "DOCLAPTUDOHANHPHUC"
DANG = "DANGCONGSANVIETNAM"
CHUC_DANH = ["GIAM DOC", "CHU TICH", "THU TRUONG", "VIEN TRUONG", "KIEM SAT VIEN",
             "DIEU TRA VIEN", "THAM PHAN", "CHANH AN", "TRUONG PHONG", "THU KY",
             "DAI DIEN BEN", "NGUOI LAM DON", "NGUOI KHAI", "NGUOI VIET DON",
             "NGUOI LAP BIEN BAN"]
LOAI = ["QUYẾT ĐỊNH", "NGHỊ QUYẾT", "NGHỊ ĐỊNH", "THÔNG TƯ", "THÔNG BÁO", "TỜ TRÌNH",
        "BÁO CÁO", "KẾ HOẠCH", "BIÊN BẢN", "HỢP ĐỒNG", "PHỤ LỤC HỢP ĐỒNG", "GIẤY MỜI",
        "GIẤY CHỨNG NHẬN", "GIẤY ỦY QUYỀN", "GIẤY XÁC NHẬN", "GIẤY ĐỀ NGHỊ",
        "GIẤY PHÉP", "GIẤY KHAI SINH", "ĐƠN", "TỜ KHAI", "CÔNG VĂN", "CHỈ THỊ",
        "HƯỚNG DẪN", "SƠ YẾU LÝ LỊCH", "BẢN CAM KẾT", "VĂN BẢN", "PHIẾU",
        "CÁO TRẠNG", "BẢN ÁN", "LỆNH", "KẾT LUẬN ĐIỀU TRA", "YÊU CẦU", "KIẾN NGHỊ",
        "KHÁNG NGHỊ"]
TU_THUONG_GAP = set("CUA VA NGAY THANG NAM CAC THEO VIEC CHO DUOC TRONG SO KHONG "
                    "DIEU CONG VIET THUC HIEN CHINH QUY DINH TAI NGUOI VOI LA CO".split())


def bo_dau(s):
    s = s.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def co_cum(dong, cum, can_in_hoa):
    """Tìm gần đúng `cum` trong dòng, bỏ qua dấu và khoảng trắng."""
    chu = "".join(c for c in bo_dau(dong) if c.isascii() and c.isalpha())
    n, hoa = len(cum), chu.upper()
    for i in range(max(1, len(hoa) - n + 1)):
        doan = hoa[i:i + n]
        if len(doan) < n * 0.8:
            break
        sm = SequenceMatcher(None, cum, doan, autojunk=False)
        if sm.quick_ratio() >= DO_GIONG and sm.ratio() >= DO_GIONG:
            goc = chu[i:i + n]
            if not can_in_hoa or sum(c.isupper() for c in goc) >= 0.8 * len(goc):
                return True
    return False


def ocr(page, xoay=0):
    """Trả về ([(vị trí dọc 0..1, dòng chữ)] từ trên xuống, [(x0, y0, x1, y1, chữ)] tỉ lệ 0..1)."""
    m = pymupdf.Matrix(DPI / 72, DPI / 72).prerotate(xoay)
    # Phải là RGB: pdfocr_tobytes trả về rỗng với ảnh xám
    pix = page.get_pixmap(matrix=m, colorspace=pymupdf.csRGB, alpha=False)
    pix.set_dpi(DPI, DPI)
    data = pix.pdfocr_tobytes(compress=False, language="vie", tessdata=TESSDATA)
    with pymupdf.open("pdf", data) as d:
        cao, rong = d[0].rect.height, d[0].rect.width
        tu = d[0].get_text("words")
    hang = []
    for w in sorted(tu, key=lambda w: (w[1] + w[3]) / 2):
        giua, h = (w[1] + w[3]) / 2, w[3] - w[1]
        if hang and abs(giua - hang[-1][0]) < 0.5 * max(h, 6):
            hang[-1][1].append(w)
            hang[-1][0] = sum((x[1] + x[3]) / 2 for x in hang[-1][1]) / len(hang[-1][1])
        else:
            hang.append([giua, [w]])
    return [(y / cao, " ".join(x[4] for x in sorted(ws, key=lambda x: x[0])))
            for y, ws in hang], [(w[0] / rong, w[1] / cao, w[2] / rong, w[3] / cao, w[4]) for w in tu]


def ocr_dau_trang(page, xoay, nghieng):
    """Đọc riêng cột trái (số) và cột phải (ngày) ở đầu trang, sau khi chỉnh thẳng.
    Đọc cả trang thì hai cột lệch dòng dễ bị trộn làm một và ra số sai."""
    with pymupdf.open() as tam:
        tam.insert_pdf(page.parent, from_page=page.number, to_page=page.number)
        p = tam[0]
        xoay_nghieng(p, nghieng)
        p.set_rotation((p.rotation + xoay) % 360)
        w, h = p.rect.width, p.rect.height
        cot = []
        for x0, x1 in ((0.03, 0.46), (0.42, 0.98)):
            vung = pymupdf.Rect(x0 * w, 0.02 * h, x1 * w, 0.30 * h)
            pix = p.get_pixmap(dpi=400, clip=vung, colorspace=pymupdf.csRGB, alpha=False)
            data = pix.pdfocr_tobytes(compress=False, language="vie", tessdata=TESSDATA)
            with pymupdf.open("pdf", data) as d:
                dong = {}
                for t in d[0].get_text("words"):
                    dong.setdefault((t[5], t[6]), []).append(t[4])
            cot.append([" ".join(x) for x in dong.values()])
    return cot


def diem_doc(dong):
    return sum(t in TU_THUONG_GAP
               for _, s in dong for t in re.findall(r"[A-Z]+", bo_dau(s).upper()))


def do_mau(page):
    """(tỉ lệ điểm mực, tỉ lệ điểm đỏ)"""
    p = page.get_pixmap(dpi=50, colorspace=pymupdf.csRGB, alpha=False)
    b, n = p.samples, p.width * p.height
    muc = do = 0
    for i in range(0, len(b), 3):
        r, g, bl = b[i], b[i + 1], b[i + 2]
        if min(r, g, bl) < 170:
            muc += 1
        if r > 120 and r - g > 50 and r - bl > 40:
            do += 1
    return muc / n, do / n


def co_khoi_ky(dong):
    """Dòng "Nơi nhận", "Ký, ghi rõ họ tên", "KT.", hoặc chức danh IN HOA ở phần dưới trang."""
    for y, s in dong:
        t = bo_dau(s)
        if (re.match(r"\W*noi\s*nhan", t, re.I)
                or re.search(r"\bky\s*(ten|,|va)\s*(ghi|dong|ho)|\(\s*da\s*ky", t, re.I)
                or re.search(r"\b(KT|TM|TL|TUQ)\s*\.", t)):
            return True
        lien = t.replace(" ", "")
        if y > 0.35 and any(c.replace(" ", "") in lien for c in CHUC_DANH):
            return True
    return False


_SO_NGAY = r"([\dIl|\]!O]{1,2})"          # số 1 in nghiêng hay bị đọc thành I, l, ], |
NGAY = re.compile(r"ngay\s*" + _SO_NGAY + r"\W*thang\s*" + _SO_NGAY
                  + r"\W*nam\s*((?:19|20)\d\d)\W*$", re.I)
SO = re.compile(r"^\W{0,3}S[oO]\s*[:.;]?\s*(\d+)\s*[/-]?\s*((?:\d{4}\s*/\s*)?[A-Z][A-Za-z0-9]*"
                r"(?:\s*[-/.]\s*[A-Za-z0-9]+)*)")


def tim_so(dong):
    m = SO.match(bo_dau(dong).replace("–", "-"))
    return re.sub(r"\s", "", f"{m[1]}/{m[2]}") if m else ""


def tim_ngay(dong):
    """Ngày ở CUỐI dòng ("..., ngày 3 tháng 11 năm 2026"), để không lấy nhầm ngày trong câu văn.
    Trả về (ngày, có phải đoán chữ số không)."""
    m = NGAY.search(dong)
    if m:
        ng, th = (x.translate(str.maketrans("IiLl|]!Oo", "111111100")) for x in m.group(1, 2))
        try:
            return date(int(m[3]), int(th), int(ng)).isoformat(), (ng, th) != m.group(1, 2)
        except ValueError:
            pass
    return "", False


def tim_ten(dong):
    """(loại, số, ngày đầu trang, ngày ở khối ký cuối trang) để đặt tên file."""
    loai = so = ngay = ngay_ky = ""
    kinh_gui = ve_viec = False
    for y, s in dong:
        t = bo_dau(s).replace("–", "-")
        if y <= 0.4:
            ngay = ngay or tim_ngay(t)[0]
            so = so or tim_so(s)
        elif re.match(r"\W*[^,]{2,40},\s*ngay", t, re.I):
            ngay_ky = tim_ngay(t)[0] or ngay_ky
        if y > 0.6:
            continue
        ve_viec = ve_viec or bool(re.match(r"\W*V\s*/\s*v\b", t, re.I))
        kinh_gui = kinh_gui or bool(re.match(r"\W*Kinh\s*gui", t, re.I))
        chu = [c for c in s if c.isalpha()]
        if not loai and chu and sum(c.isupper() for c in chu) >= 0.8 * len(chu):
            k = " ".join(re.findall(r"[A-Z]+", t.upper()))
            for l in sorted(LOAI, key=len, reverse=True):
                l0 = bo_dau(l)
                # OCR hay dính chữ ("TỜTRÌNH") nên với tên nhiều chữ thì bỏ qua khoảng trắng
                if (k + " ").startswith(l0 + " ") or (
                        " " in l0 and k.replace(" ", "").startswith(l0.replace(" ", ""))):
                    loai = l
                    break
    if not loai and (ve_viec or (kinh_gui and so)):
        loai = "CÔNG VĂN"
    return loai, so, ngay, ngay_ky


def khoi_dong():
    """Chuẩn bị tiến trình con: về thư mục công cụ, ẩn cảnh báo vô hại của Tesseract."""
    os.chdir(GOC)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)


def xet_trang(viec):
    try:
        return _xet_trang(viec)
    except Exception as e:   # lỗi của MuPDF không gửi được giữa các tiến trình
        raise RuntimeError(f"trang {viec[1] + 1}: {e}") from None


def _xet_trang(viec):
    duong_dan, i, rong_anh = viec
    with pymupdf.open(duong_dan) as doc:
        page = doc[i]
        muc, do = do_mau(page)
        kq = dict(trang=i + 1, trong=muc < 0.0008, dau_do=do >= TI_LE_DAU_DO,
                  bat_dau="", ky=False, nguoc=False, loai="", so="", ngay="", ngay_ky="", chua_chac=[], kho_doc=False, nghieng=0.0, tu=[])
        if not kq["trong"]:
            kq["nghieng"] = do_nghieng(page)
        if rong_anh:
            kq["anh"] = anh_trang(page, rong_anh, rong_anh * 1.42, 0, kq["nghieng"])
        if kq["trong"]:
            return kq
        dong, kq["tu"] = ocr(page)
        if diem_doc(dong) < 4:            # có thể trang bị đặt ngược đầu
            dong2, tu2 = ocr(page, 180)
            if diem_doc(dong2) >= max(4, 2 * diem_doc(dong)):
                dong, kq["tu"], kq["nguoc"] = dong2, tu2, True
                if rong_anh:
                    kq["anh"] = anh_trang(page, rong_anh, rong_anh * 1.42, 180, kq["nghieng"])
        kq["kho_doc"] = diem_doc(dong) < 2
    dau = [s for y, s in dong if y <= VUNG_DAU_TRANG]
    if any(co_cum(s, QUOC_HIEU, True) for s in dau):
        kq["bat_dau"] = "Quốc hiệu"
    elif any(co_cum(s, TIEU_NGU, False) for s in dau):
        kq["bat_dau"] = "Tiêu ngữ Độc lập - Tự do - Hạnh phúc"
    elif any(co_cum(s, DANG, True) for y, s in dong if y <= 0.2):
        kq["bat_dau"] = "Đảng Cộng sản Việt Nam"
    kq["ky"] = co_khoi_ky(dong)
    kq["loai"], kq["so"], kq["ngay"], kq["ngay_ky"] = tim_ten(dong)
    if kq["bat_dau"]:
        with pymupdf.open(duong_dan) as doc:
            trai, phai = ocr_dau_trang(doc[i], 180 if kq["nguoc"] else 0, kq["nghieng"])
        so2 = next(filter(None, map(tim_so, trai)), "")
        phai = [bo_dau(x) for x in phai]          # dòng ngày có thể bị ngắt đôi trước chữ "năm"
        ngay2, doan = next((x for a, b in zip(phai, phai[1:] + [""])
                            for x in (tim_ngay(a), tim_ngay(a + " " + b)) if x[0]), ("", False))
        if so2 and kq["so"] not in ("", so2):
            kq["chua_chac"].append("số văn bản")
        if ngay2 and (doan or kq["ngay"] not in ("", ngay2)):
            kq["chua_chac"].append("ngày")
        kq["so"], kq["ngay"] = so2 or kq["so"], ngay2 or kq["ngay"]
    return kq


def chia_nhom(trang, cat):
    """cat: tập chỉ số (từ 0) các trang bắt đầu một văn bản."""
    nhom = []
    for i, t in enumerate(trang):
        if i in cat or not nhom:
            nhom.append([])
        nhom[-1].append(t)
    return nhom


def canh_bao(nhom):
    """[(số trang, nội dung)] những điểm đáng ngờ của một văn bản."""
    ghi = []
    if not nhom[0]["bat_dau"]:
        ghi.append((nhom[0]["trang"], "Trang đầu không thấy quốc hiệu"))
    for t in nhom[1:]:
        if t["bat_dau"]:
            ghi.append((t["trang"], f"Trang {t['trang']} có quốc hiệu nhưng không tách"))
    co_ky = [k for k, t in enumerate(nhom) if t["ky"] or t["dau_do"]]
    if not co_ky:
        ghi.append((nhom[-1]["trang"], "Không thấy dấu đỏ hoặc khối ký, có thể thiếu trang"))
    else:
        sau = [t["trang"] for t in nhom[co_ky[0] + 1:] if not t["trong"]]
        if sau:
            ghi.append((sau[0], f"Còn trang sau trang ký/đóng dấu (trang {', '.join(map(str, sau))}): "
                                "có thể là phụ lục hoặc văn bản khác không có quốc hiệu"))
    ghi += [(t["trang"], f"Trang {t['trang']} khó đọc") for t in nhom if t["kho_doc"]]
    return ghi


def mo_ta(nhom):
    return (nhom[0]["loai"] or "VĂN BẢN") + (f" số {nhom[0]['so']}" if nhom[0]["so"] else "")


def ten_sach(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "-", s).strip("-.")[:60]


def duong_dan_dai(p):
    """Cho phép ghi đường dẫn dài hơn 260 ký tự trên Windows."""
    s = str(p)
    if os.name != "nt" or s.startswith("\\\\"):
        return s
    return "\\\\?\\" + s


def ngay_van_ban(nhom):
    """Ngày ở đầu văn bản; đơn, biên bản... thường chỉ ghi ngày ở khối ký cuối."""
    return nhom[0]["ngay"] or next((t["ngay_ky"] for t in reversed(nhom) if t["ngay_ky"]), "")


def ten_mac_dinh(stt, nhom):
    """001_2026-11-03_Quyet-dinh_123-QD-VKS (không dấu; phần nào không đọc được thì bỏ)."""
    loai = bo_dau(nhom[0]["loai"] or "VĂN BẢN").capitalize()
    phan = [f"{stt:03d}", ngay_van_ban(nhom), loai, nhom[0]["so"]]
    return "_".join(ten_sach(p) for p in phan if p)


def con_thieu(nhom):
    """Những phần của tên file mà máy không đọc được."""
    return [ten for ten, co in (("ngày", ngay_van_ban(nhom)), ("loại", nhom[0]["loai"]),
                                ("số văn bản", nhom[0]["so"])) if not co]


def nhan_dien(pdf, rong_anh, bao):
    """Đọc mọi trang (song song). Trả về (doc, danh sách kết quả từng trang)."""
    doc = pymupdf.open(pdf)
    if doc.needs_pass:
        raise ValueError("File PDF có mật khẩu.")
    n = doc.page_count
    bao(0, n)
    trang = []
    with ProcessPoolExecutor(max(1, min(4, (os.cpu_count() or 2) - 1)),
                             initializer=khoi_dong) as pool:
        for t in pool.map(xet_trang, [(str(pdf), i, rong_anh) for i in range(n)]):
            trang.append(t)
            bao(len(trang), n)
    return doc, trang


def luu(doc, van_ban, trang_bo, thu_muc, goc, lop_chu=False):
    """Ghi từng văn bản thành 1 PDF kèm báo cáo. van_ban: [dict(nhom, ten, da_xem, goc, nghieng)]."""
    ra = Path(thu_muc) / f"{goc[:40].strip()}_DA_TACH_{time.strftime('%Y%m%d-%H%M%S')}"
    if lop_chu:
        ra = ra.with_name(ra.name + "_CO-LOP-CHU")
    os.mkdir(duong_dan_dai(ra))
    bao_cao, da_dung = [], set()
    for stt, v in enumerate(van_ban, 1):
        nhom = v["nhom"]
        ten = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", v["ten"]).strip(" .")[:120]
        ten = re.sub(r"\.pdf$", "", ten, flags=re.I) or f"{stt:03d}"
        dem, ten0 = 2, ten
        while ten.lower() in da_dung:
            ten, dem = f"{ten0} ({dem})", dem + 1
        da_dung.add(ten.lower())
        with pymupdf.open() as moi:
            for t in nhom:
                moi.insert_pdf(doc, from_page=t["trang"] - 1, to_page=t["trang"] - 1)
                if lop_chu:
                    them_lop_chu(moi[-1], t["tu"], 180 if t["nguoc"] else 0)
                xoay_nghieng(moi[-1], v["nghieng"].get(t["trang"], 0))
                g = v["goc"].get(t["trang"], 0)
                if g:
                    moi[-1].set_rotation((moi[-1].rotation + g) % 360)
            if lop_chu:
                moi.subset_fonts()
            du_lieu = moi.tobytes(garbage=3, deflate=True)
        with open(duong_dan_dai(ra / (ten + ".pdf")), "xb") as f:
            f.write(du_lieu)
        cb = "; ".join(x for _, x in canh_bao(nhom))
        bao_cao.append([stt, ten + ".pdf", nhom[0]["trang"], nhom[-1]["trang"], len(nhom),
                        nhom[0]["bat_dau"],
                        "OK" if not cb else "ĐÃ XEM" if v["da_xem"] else "CẦN XEM LẠI", cb])
    if trang_bo:
        bao_cao.append(["", "(trang đã bỏ khi duyệt)", "", "", len(trang_bo), "", "",
                        "Trang " + ", ".join(map(str, trang_bo))])
    with open(duong_dan_dai(ra / "_BAO_CAO.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["STT", "Tên file", "Từ trang", "Đến trang", "Số trang",
                    "Dấu hiệu bắt đầu", "Trạng thái", "Ghi chú"])
        w.writerows(bao_cao)
    return ra


def tach_khong_duyet(pdf):
    doc, trang = nhan_dien(pdf, 0, lambda a, b: None)
    cat = {i for i, t in enumerate(trang) if t["bat_dau"]} | {0}
    vb = [dict(nhom=g, ten=ten_mac_dinh(k, g), da_xem=False,
               goc={t["trang"]: 180 for t in g if t["nguoc"]},
               nghieng={t["trang"]: t["nghieng"] for t in g})
          for k, g in enumerate(chia_nhom(trang, cat), 1)]
    return luu(doc, vb, [], pdf.parent, pdf.stem)


def tach_co_duyet(pdf, tu_clickscan):
    import duyet
    rong_anh = int(104 * duyet.ti_le_man_hinh())

    def doc_file(bao):
        if tu_clickscan:
            cho_file(pdf)
        return nhan_dien(pdf, rong_anh, bao)

    kq = duyet.CuaSo(pdf.name, str(pdf.parent), doc_file, chia_nhom, canh_bao, mo_ta, ten_mac_dinh,
                     con_thieu,
                     lambda doc, vb, bo, thu_muc, lop_chu: luu(
                         doc, vb, bo, thu_muc, pdf.stem, lop_chu)).chay()
    if kq and kq[1]:
        os.startfile(kq[0])
    return kq and kq[0]


def gom_file(args):
    """Ghép lại đường dẫn có khoảng trắng nếu chương trình gọi không đặt trong ngoặc kép."""
    files, i = [], 0
    while i < len(args):
        for j in range(len(args), i, -1):
            p = " ".join(args[i:j])
            if os.path.isfile(p):
                break
        files.append(Path(p).resolve())
        i = j
    return files


def cho_file(f, giay=30):
    """Đợi ClickScan ghi xong file (mở được và dung lượng không đổi)."""
    cu, het = -1, time.time() + giay
    while time.time() < het:
        try:
            with open(f, "rb"):
                moi = f.stat().st_size
            if moi and moi == cu:
                return
            cu = moi
        except OSError:
            pass
        time.sleep(0.5)
    raise ValueError("không mở được file hoặc file chưa ghi xong")


def main():
    args = sys.argv[1:]
    files = gom_file([a for a in args if not a.startswith("--")])
    if "--khong-duyet" in args:                 # chế độ dòng lệnh, dùng khi tự kiểm tra
        for f in files:
            print(tach_khong_duyet(f))
        return 0
    from tkinter import Tk, filedialog, messagebox
    if not files:
        r = Tk()
        r.withdraw()
        files = [Path(f) for f in filedialog.askopenfilenames(
            parent=r, title="Chọn file hồ sơ đã scan", filetypes=[("PDF", "*.pdf")])]
        r.destroy()
    for f in files:
        try:
            if f.suffix.lower() != ".pdf":
                raise ValueError("Đây không phải file PDF. Hãy chọn định dạng PDF trong ClickScan.")
            tach_co_duyet(f, "--clickscan" in args)
        except Exception as e:
            r = Tk()
            r.withdraw()
            messagebox.showerror("Tách văn bản", f"{f.name}\n\n{e}", parent=r)
            r.destroy()
    cap_nhat.chay_ngam()
    return 0


if __name__ == "__main__":
    if sys.stdout:                              # pythonw.exe không có cửa sổ dòng lệnh
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
