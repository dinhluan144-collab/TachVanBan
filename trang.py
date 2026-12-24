"""Chỉnh thẳng trang và thêm lớp chữ ẩn. Không nén lại ảnh scan."""
import math
import os
from pathlib import Path

import pymupdf

GOC_LON_NHAT = 6.0       # không tự chỉnh khi nghiêng quá mức này
GOC_NHO_NHAT = 0.3       # lệch ít hơn thì để nguyên


def do_nghieng(page):
    """Góc (độ, dương = ngược chiều kim đồng hồ) cần xoay để dòng chữ nằm ngang; 0 nếu không chắc."""
    p = page.get_pixmap(dpi=100, colorspace=pymupdf.csGRAY, alpha=False)
    w, h, b, buoc = p.width, p.height, p.samples, p.stride
    le_x, le_y = w // 20, h // 25
    # mép dưới của nét chữ: điểm tối có điểm sáng ngay bên dưới
    diem = [(x - w / 2, y) for y in range(le_y, h - le_y - 1) for x in range(le_x, w - le_x)
            if b[y * buoc + x] < 140 and b[(y + 1) * buoc + x] >= 140]
    if len(diem) < 400:
        return 0.0
    diem = diem[::max(1, len(diem) // 15000)]

    def diem_so(goc):
        t, hang = math.tan(math.radians(goc)), {}
        for x, y in diem:
            k = int(y - x * t + 0.5)
            hang[k] = hang.get(k, 0) + 1
        return sum(v * v for v in hang.values())

    tho = max((i * 0.5 for i in range(-14, 15)), key=diem_so)
    goc = round(max((tho + i * 0.1 for i in range(-5, 6)), key=diem_so), 1)
    if not GOC_NHO_NHAT <= abs(goc) <= GOC_LON_NHAT or diem_so(goc) < 1.1 * diem_so(0):
        return 0.0
    return goc


def xoay_nghieng(page, goc):
    """Xoay nội dung trang quanh tâm bằng ma trận trong PDF, ảnh gốc giữ nguyên từng byte."""
    if not goc:
        return
    r = page.mediabox
    cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
    c, s = math.cos(math.radians(goc)), math.sin(math.radians(goc))
    lenh = (f"q {c:.6f} {s:.6f} {-s:.6f} {c:.6f} "
            f"{cx - c * cx + s * cy:.4f} {cy - s * cx - c * cy:.4f} cm\n").encode()
    doc = page.parent
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, lenh + page.read_contents() + b"\nQ")
    page.set_contents(xref)


def them_lop_chu(page, tu, goc_doc):
    """tu: [(x0, y0, x1, y1, chữ)] theo tỉ lệ 0..1 trên trang như khi OCR (đã xoay thêm goc_doc độ)."""
    if not tu:
        return
    font = pymupdf.Font(fontfile=str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/times.ttf"))
    cu = page.rotation
    page.set_rotation(0)
    w, h = page.rect.width, page.rect.height
    quay = (cu + goc_doc) % 360
    dw, dh = (h, w) if quay % 180 else (w, h)
    bu_x, bu_y = (w - dw) / 2, (h - dh) / 2
    tw = pymupdf.TextWriter(page.rect)
    for x0, y0, x1, y1, chu in tu:
        cao, rong = (y1 - y0) * dh, (x1 - x0) * dw
        dai = font.text_length(chu, 1)
        co = max(3, min(cao * 0.85, rong / dai if dai else cao))
        tw.append((x0 * dw + bu_x, y1 * dh - cao * 0.2 + bu_y), chu + " ", font=font, fontsize=co)
    tam = pymupdf.Point(w / 2, h / 2)
    tw.write_text(page, render_mode=3, morph=(tam, pymupdf.Matrix(quay)) if quay else None)
    page.set_rotation(cu)


def anh_trang(page, w, h, goc=0, nghieng=0.0, z=None):
    """Ảnh PNG đúng như trang sẽ được lưu; vừa khung w x h, hoặc theo tỉ lệ z."""
    with pymupdf.open() as tam:
        tam.insert_pdf(page.parent, from_page=page.number, to_page=page.number)
        p = tam[0]
        xoay_nghieng(p, nghieng)
        p.set_rotation((p.rotation + goc) % 360)
        z = z or min(w / p.rect.width, h / p.rect.height)
        return p.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False).tobytes("png")
