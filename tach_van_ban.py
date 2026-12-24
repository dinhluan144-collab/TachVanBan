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
DAI_TIEU_DE = 110       # số ký tự tối đa của phần tiêu đề trong tên file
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
        "KHÁNG NGHỊ", "TRÍCH LỤC", "DANH SÁCH", "LÝ LỊCH", "GIẤY", "BẢN NHẬN XÉT", "BẢN TỰ KHAI",
        "BẢN KIỂM ĐIỂM", "BẢN KẾT LUẬN"]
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
SO = re.compile(r"^\W{0,3}(Ban\s*an|Quyet\s*dinh|Cao\s*trang)?\s*S[oO]\s*[:.;]?\s*(\d+)\s*[/-]?\s*"
                r"((?:\d{4}\s*/\s*)?[A-Z][A-Za-z0-9]*(?:\s*[-/.]\s*[A-Za-z0-9]+)*)(.*)", re.I)
NGAY_SO = re.compile(r"^\W*ngay\W*(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*((?:19|20)\d\d)\W*$", re.I)
HET_TIEU_DE = re.compile(
    r"\W*(Can cu|Theo |Xet |Kinh gui|Hom nay|Hoi |Vao |Toi |Chung toi|Thuc hien |Dieu \d|Ngay |Ho (va )?ten|"
    r"So\W|Doi voi:|Nhan danh|\d+\s*[.)]|[IVX]+\s*\.|Chanh an|Vien truong|Vien kiem sat|Toa an|Tham phan|Hoi dong|"
    r"Chu tich|Uy ban|Thu truong|Giam doc|Co quan|Truong |Pho |Cong hoa|Doc lap)", re.I)

# --- Tách các chữ bị OCR viết dính ("vềviệc" -> "về việc")
_VAN = ("a ă â e ê i o ô ơ u ư y ai ao au ay âu ây eo êu ia iê iêu iu oa oă oai oao oay oe oeo oi ôi ơi ua uâ "
        "uây uê ui uô uôi uơ uy uya uyê uyu ưa ưi ươ ươi ươu ưu yê yêu").split()
_TIENG = re.compile(r"(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnprstvx])?"
                    r"(?:" + "|".join(sorted(_VAN, key=len, reverse=True)) + r")(?:ch|ng|nh|[cmnpt])?")
_DAU_THANH = "\u0300\u0301\u0303\u0309\u0323"


def _mot_tieng(t):
    d = unicodedata.normalize("NFD", t)
    khong_thanh = unicodedata.normalize("NFC", "".join(c for c in d if c not in _DAU_THANH))
    return sum(c in _DAU_THANH for c in d) <= 1 and bool(_TIENG.fullmatch(khong_thanh))


def tach_dinh(tu):
    """Chỉ tách khi cả từ chia hết được thành các tiếng Việt hợp lệ."""
    t = unicodedata.normalize("NFC", tu)
    m = re.fullmatch(r"(\W*)(\w+)(\W*)", t)
    if not m or not any(ord(c) > 127 for c in t) or _mot_tieng(m[2].lower()):
        return tu
    chu, thap = m[2], m[2].lower()
    tot = {0: (0, [])}
    for k in range(1, len(chu) + 1):
        for i in range(max(0, k - 7), k):
            if i in tot and _mot_tieng(thap[i:k]):
                # OCR chỉ hay dính sau chữ có dấu, nên ưu tiên ngắt ở đó
                gia = tot[i][0] + 2 + (k < len(chu) and ord(chu[k - 1]) < 128)
                if k not in tot or gia < tot[k][0]:
                    tot[k] = (gia, tot[i][1] + [chu[i:k]])
    return m[1] + " ".join(tot[len(chu)][1]) + m[3] if len(chu) in tot else tu


def sach_dong(s):
    return " ".join(tach_dinh(t) for t in s.split())


def _hoa(s):
    chu = [c for c in s if c.isalpha()]
    return bool(chu) and sum(c.isupper() for c in chu) >= 0.8 * len(chu)


def noi_tieu_de(cac_dong):
    """["QUYẾT ĐỊNH", "Thi hành án phạt tù"] -> "Quyết định thi hành án phạt tù"."""
    ra = []
    for s in cac_dong:
        s = re.sub(r"^[\W_]+|[\W_]+$", "", sach_dong(s))
        if s:
            ra.append(s.lower() if _hoa(s) else s[0].lower() + s[1:])
    t = " ".join(ra)
    return t[:1].upper() + t[1:]


def tim_so(dong, ca_dong=False):
    """(số, có phải dòng "Bản án số" không). ca_dong: sau số không được còn chữ (tránh câu văn)."""
    m = SO.match(bo_dau(dong).replace("–", "-"))
    if not m or ((ca_dong or m[1]) and not re.fullmatch(r"\W*\w{0,3}\W*|\W*ngay[\W\d]*", m[4], re.I)):
        return "", False
    return re.sub(r"\s", "", f"{m[2]}/{m[3]}"), bool(m[1]) and m[1].lower().startswith("ban")


def tim_ngay(dong):
    """Ngày ở CUỐI dòng ("..., ngày 3 tháng 11 năm 2026"), để không lấy nhầm ngày trong câu văn.
    Trả về (ngày, có phải đoán chữ số không)."""
    m = NGAY.search(dong) or NGAY_SO.match(dong)
    if m:
        ng, th = (x.translate(str.maketrans("IiLl|]!Oo", "111111100")) for x in m.group(1, 2))
        try:
            return date(int(m[3]), int(th), int(ng)).isoformat(), (ng, th) != m.group(1, 2)
        except ValueError:
            pass
    return "", False


def tim_loai(s):
    if not _hoa(s):
        return ""
    k = " ".join(re.findall(r"[A-Z]+", bo_dau(s).upper()))
    for l in sorted(LOAI, key=len, reverse=True):
        l0 = bo_dau(l)
        # OCR hay dính chữ ("TỜTRÌNH") nên với tên nhiều chữ thì bỏ qua khoảng trắng
        if (k + " ").startswith(l0 + " ") or (
                " " in l0 and k.replace(" ", "").startswith(l0.replace(" ", ""))):
            return l
    return ""


def doc_tieu_de(dong, tu, k):
    """Dòng loại văn bản (thứ k) và các dòng trích yếu canh giữa ngay bên dưới."""
    def bien(y):
        x = [w for w in tu if abs((w[1] + w[3]) / 2 - y) < 0.006]
        return (min(w[0] for w in x), max(w[2] for w in x)) if x else (0, 1)
    rong = sorted(b - a for a, b in (bien(y) for y, _ in dong))
    rong = rong[int(len(rong) * 0.8)]                   # bề rộng của dòng nội dung bình thường
    ra, (y0, dau) = [dong[k][1]], dong[k]
    giua = sum(bien(y0)) / 2
    for y, s in dong[k + 1:k + 6]:
        if not any(c.isalpha() for c in s):
            continue                                    # nét gạch dưới tiêu đề
        a, b = bien(y)
        if (y - y0 > 0.036 or HET_TIEU_DE.match(bo_dau(sach_dong(s)))
                or abs((a + b) / 2 - giua) > 0.05 or b - a > 0.95 * rong):
            break
        ra.append(s)
        y0 = y
    return noi_tieu_de(ra)


def tim_ten(dong, tu):
    """(loại, tiêu đề, số, ngày đầu trang, ngày ở khối ký cuối trang) để đặt tên file."""
    loai = tieu_de = so = ngay = ngay_ky = ""
    kinh_gui = ve_viec = False
    for k, (y, s) in enumerate(dong):
        t = bo_dau(s).replace("–", "-")
        if y <= 0.4:
            ngay = ngay or tim_ngay(t)[0]
            so = so or (y <= 0.25 and tim_so(s)[0]) or ""
        elif re.match(r"\W*[^,]{2,40},\s*ngay", t, re.I):
            ngay_ky = tim_ngay(t)[0] or ngay_ky
        if y > 0.6:
            continue
        ve_viec = ve_viec or bool(re.match(r"\W*V\s*/\s*v\b", t, re.I))
        kinh_gui = kinh_gui or bool(re.match(r"\W*Kinh\s*gui", t, re.I))
        if not loai:
            loai = tim_loai(s)
            if loai:
                tieu_de = doc_tieu_de(dong, tu, k)
    if not loai and (ve_viec or (kinh_gui and so)):
        loai, tieu_de = "CÔNG VĂN", "Công văn"
    return loai, tieu_de, so, ngay, ngay_ky


def trich_yeu_cong_van(trai):
    """Các dòng "V/v ..." ở cột trái, tới trước "Kính gửi"."""
    for k, s in enumerate(trai):
        m = re.match(r"\W*V\s*/\s*v\W*(.*)", s, re.I)
        if m:
            ra = [m[1]]
            for x in trai[k + 1:k + 5]:
                if HET_TIEU_DE.match(bo_dau(sach_dong(x))):
                    break
                ra.append(x)
            return " về việc " + noi_tieu_de(ra).lower() if m[1] else ""
    return ""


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
                  bat_dau="", ky=False, nguoc=False, loai="", tieu_de="", so="", ngay="", ngay_ky="", chua_chac=[], kho_doc=False, nghieng=0.0, tu=[])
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
    kq["loai"], kq["tieu_de"], kq["so"], kq["ngay"], kq["ngay_ky"] = tim_ten(dong, kq["tu"])
    if kq["bat_dau"]:
        with pymupdf.open(duong_dan) as doc:
            trai, phai = ocr_dau_trang(doc[i], 180 if kq["nguoc"] else 0, kq["nghieng"])
        so2, ban_an = next((x for x in (tim_so(d, True) for d in trai) if x[0]), ("", False))
        if ban_an:                                # mẫu của Tòa chỉ ghi "Bản án số: ..." ở góc trái
            kq["loai"], kq["tieu_de"] = "BẢN ÁN", "Bản án"
        elif kq["loai"] == "CÔNG VĂN":
            kq["tieu_de"] = "Công văn" + trich_yeu_cong_van(trai)
        # Tòa ghi ngày bản án ngay dưới số, ở cột trái
        phai = [bo_dau(x) for x in (trai + phai if ban_an else phai)]          # dòng ngày có thể bị ngắt đôi trước chữ "năm"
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
    return (nhom[0]["tieu_de"] or "Văn bản") + (f" số {nhom[0]['so']}" if nhom[0]["so"] else "")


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
    """001_Quyet_dinh_thi_hanh_an_phat_tu_so_12-2026-QD-CA_ngay_03-11-2026 (phần nào không đọc được thì bỏ)."""
    ten = re.sub(r"[^A-Za-z0-9]+", "_", bo_dau(nhom[0]["tieu_de"] or "Văn bản")).strip("_")
    if len(ten) > DAI_TIEU_DE:                  # đường dẫn quá dài thì nhiều phần mềm không mở được
        ten = ten[:DAI_TIEU_DE + 1].rsplit("_", 1)[0]
    phan = [f"{stt:03d}", ten]
    if nhom[0]["so"]:
        phan.append("so_" + re.sub(r"[^A-Za-z0-9]+", "-", nhom[0]["so"]).strip("-"))
    ngay = ngay_van_ban(nhom)
    if ngay:
        phan.append("ngay_" + "-".join(reversed(ngay.split("-"))))
    return "_".join(phan)


def con_thieu(nhom):
    """Những phần của tên file mà máy không đọc được."""
    t = nhom[0]
    cut = t["loai"] in ("QUYẾT ĐỊNH", "THÔNG BÁO") and len(t["tieu_de"]) <= len(t["loai"])
    return [ten for ten, co in (("tiêu đề", t["tieu_de"]), ("nội dung tiêu đề", not cut),
                                ("số văn bản", t["so"]), ("ngày", ngay_van_ban(nhom))) if not co]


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
