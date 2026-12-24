"""Cửa sổ nhận diện và duyệt chỗ cắt, bố cục theo cửa sổ xem trước của PaperStream ClickScan."""
import ctypes
import queue
import threading
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox

from cap_nhat import phien_ban
from trang import anh_trang

DAI, CONG_CU, NEN_ANH, NEN_TRANG = "#eef4fb", "#e6e6e6", "#f2f2f2", "#999999"
CHON, VIEN_CHON, XANH, XANH_DAM = "#cedef2", "#84b0e0", "#0a5cc0", "#084a9b"
CHU, MO, VIEN, CAM, NEN_CAM = "#1a1a1a", "#666666", "#adadad", "#b45309", "#fff4e0"

HUONG_DAN = """Mỗi nhóm trang bên trái là một file sẽ được lưu.

•  Bấm vào ảnh nhỏ để xem trang.
•  "Tách từ trang này": trang đang xem bắt đầu một văn bản mới.
•  "Gộp lên trên": nhập văn bản đang xem vào văn bản trước.
•  Nhóm có dấu ⚠ là chỗ máy nghi ngờ, lý do ghi ở cột bên phải.
•  Trang bị lệch được tự chỉnh thẳng. Bấm chữ "Nghiêng" để bật/tắt,
    hai mũi tên bên cạnh để chỉnh từng chút.
•  Có thể sửa tên file, xoay hoặc bỏ trang trước khi lưu.
•  "Thêm lớp chữ": chỉ bật khi cần tìm kiếm chữ trong PDF. Không bật cho
    file đưa vào THAHS, vì AI có thể đọc theo chỗ máy nhận chữ sai.

Phím tắt: ← → chuyển trang, Delete bỏ trang, Ctrl+Z hoàn tác.

File scan gốc luôn được giữ nguyên."""


def ti_le_man_hinh():
    """Bật hiển thị nét trên màn hình phóng to, trả về tỉ lệ (1.0 = 100%)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96
    except (AttributeError, OSError):
        return 1.0


class CuaSo:
    """nhan_dien(bao) -> (doc, trang), chạy ở luồng riêng, gọi bao(xong, tổng).
    luu(văn bản, trang bỏ, thư mục) -> thư mục kết quả."""

    def __init__(self, ten, thu_muc, nhan_dien, chia_nhom, canh_bao, mo_ta, ten_mac_dinh, con_thieu, luu):
        self.nhan_dien, self.chia_nhom, self.canh_bao = nhan_dien, chia_nhom, canh_bao
        self.mo_ta, self.ten_mac_dinh, self.ham_luu = mo_ta, ten_mac_dinh, luu
        self.con_thieu = con_thieu
        self.ket_qua = self.loi = None
        self.k = k = ti_le_man_hinh()
        self.r = r = tk.Tk()
        r.title(f"Tách văn bản - {ten}")
        r.configure(bg="white")
        w = min(int(1240 * k), int(r.winfo_screenwidth() * 0.9))
        h = min(int(780 * k), int(r.winfo_screenheight() * 0.84))
        r.geometry(f"{w}x{h}+{(r.winfo_screenwidth() - w) // 2}+{int(r.winfo_screenheight() * 0.04)}")
        r.minsize(min(w, int(900 * k)), min(h, int(520 * k)))
        F = lambda c, **a: tkfont.Font(root=r, family="Segoe UI", size=c, **a)
        self.f, self.fd, self.fl = F(9), F(9, weight="bold"), F(12)
        self.fi = tkfont.Font(root=r, family="Segoe MDL2 Assets", size=12)
        self.fin = tkfont.Font(root=r, family="Segoe MDL2 Assets", size=9)
        self.thu_muc = tk.StringVar(r, thu_muc)
        self.mo_sau = tk.BooleanVar(r, True)
        self.lop_chu = tk.BooleanVar(r, False)      # luôn tắt khi mở, tránh lẫn vào file cho THAHS

        dai = tk.Frame(r, bg=DAI, height=int(44 * k))
        dai.pack(fill="x")
        dai.pack_propagate(False)
        self.tieu_de = tk.Label(dai, text="Đang nhận diện...", font=self.fl, bg=DAI, fg=CHU)
        self.tieu_de.pack(side="left", padx=int(14 * k))
        hoi = tk.Label(dai, text="\ue897", font=self.fi, bg=DAI, fg=CHU, cursor="hand2")
        hoi.pack(side="right", padx=int(14 * k))
        hoi.bind("<Button-1>", lambda e: messagebox.showinfo(
            "Hướng dẫn", HUONG_DAN + "\n\nPhiên bản {}: {}".format(*phien_ban()), parent=r))

        self.than = tk.Frame(r, bg=DAI)
        self.than.pack(fill="both", expand=True)
        r.protocol("WM_DELETE_WINDOW", self.dong)
        r.attributes("-topmost", True)
        r.after(400, lambda: r.attributes("-topmost", False))
        r.focus_force()
        self.man_hinh_cho()

    def chay(self):
        self.r.mainloop()
        return self.ket_qua

    def nut(self, cha, chu, lenh, **a):
        """Nút phẳng viền mảnh. Viền là khung bọc ngoài vì tk.Button không vẽ viền màu trên Windows."""
        khung = tk.Frame(cha, bg=a.pop("vien", VIEN), padx=1, pady=1)
        b = tk.Button(khung, text=chu, command=lenh, font=self.f, relief="flat", bd=0,
                      bg=a.pop("bg", "#f0f0f0"), fg=a.pop("fg", CHU), activebackground=CHON,
                      padx=int(8 * self.k), pady=int(3 * self.k), cursor="hand2", **a)
        b.pack(fill="both", expand=True)
        b.pack, b.grid, b.place, b.khung = khung.pack, khung.grid, khung.place, khung
        return b

    # ================= màn hình chờ
    def man_hinh_cho(self):
        k = self.k
        self.dang_cho = True
        self.vong = tk.Canvas(self.than, width=int(120 * k), height=int(120 * k), bg=DAI,
                              highlightthickness=0)
        self.vong.place(relx=0.5, rely=0.42, anchor="center")
        self.nut(self.than, "Hủy", self.dong, width=14).place(
            relx=1, rely=1, x=-int(20 * k), y=-int(20 * k), anchor="se")
        self.nhip = 0
        self.hang_doi = q = queue.Queue()

        def lam():
            try:
                q.put(("xong", self.nhan_dien(lambda a, b: q.put(("tien_do", (a, b))))))
            except Exception as e:
                q.put(("loi", str(e)))
        threading.Thread(target=lam, daemon=True).start()
        self.quay()

    def quay(self):
        import math
        k, c = self.k, self.vong
        while True:
            try:
                loai, gt = self.hang_doi.get_nowait()
            except queue.Empty:
                break
            if loai == "tien_do":
                self.tieu_de.configure(text=f"Đang nhận diện...  :  {gt[0]}/{gt[1]} trang")
            elif loai == "loi":
                self.loi = gt
                messagebox.showerror("Tách văn bản", f"Không đọc được hồ sơ.\n\n{gt}\n\n"
                                     "File scan gốc vẫn còn nguyên.", parent=self.r)
                self.r.destroy()
                return
            else:
                self.dang_cho = False
                self.man_hinh_duyet(*gt)
                return
        c.delete("all")
        self.nhip += 1
        for i in range(12):
            g = math.radians(30 * i)
            b = (1.5 + 5 * ((i - self.nhip) % 12) / 11) * k
            x, y = 60 * k + 44 * k * math.cos(g), 60 * k + 44 * k * math.sin(g)
            c.create_oval(x - b, y - b, x + b, y + b, fill=XANH, outline="")
        self.r.after(90, self.quay)

    # ================= màn hình duyệt
    def man_hinh_duyet(self, doc, trang):
        self.doc, self.trang = doc, trang
        self.de_xuat = {i for i, t in enumerate(trang) if t["bat_dau"]} | {0}
        self.cat, self.bo, self.xoay = set(self.de_xuat), set(), {}
        self.thang = {i: t["nghieng"] for i, t in enumerate(trang) if t["nghieng"]}
        self.ten, self.da_xem, self.lich_su = {}, set(), []
        self.i, self.kieu, self.z = 0, "trang", 1.0
        k = self.k
        for w in self.than.winfo_children():
            w.destroy()
        self.tieu_de.configure(text="Duyệt văn bản trước khi lưu")
        self.than.configure(bg="white")

        # --- cột phải
        phai = tk.Frame(self.than, bg="white", width=int(270 * k), padx=int(14 * k), pady=int(12 * k))
        phai.pack(side="right", fill="y")
        phai.pack_propagate(False)
        L = lambda chu, **a: tk.Label(phai, text=chu, font=a.pop("font", self.f), bg="white",
                                      fg=a.pop("fg", CHU), anchor="w", justify="left", **a)
        self.l_vb = L("", font=self.fd)
        self.l_vb.pack(fill="x")
        self.l_trang = L("", fg=MO)
        self.l_trang.pack(fill="x", pady=(0, int(12 * k)))
        L("Tên file (.pdf) :").pack(fill="x")
        self.v_ten = tk.StringVar(self.r)
        self.o_ten = tk.Entry(phai, textvariable=self.v_ten, font=self.f, relief="solid", bd=1)
        self.o_ten.pack(fill="x", ipady=int(3 * k), pady=(int(3 * k), 0))
        self.l_thieu = L("", fg=CAM, wraplength=int(240 * k))
        self.l_thieu.pack(fill="x", pady=(int(2 * k), int(8 * k)))
        self.o_ten.bind("<KeyRelease>", self.sua_ten)
        L("Thư mục lưu :").pack(fill="x")
        tk.Entry(phai, textvariable=self.thu_muc, font=self.f, relief="solid", bd=1,
                 state="readonly", readonlybackground="white").pack(
            fill="x", ipady=int(3 * k), pady=(int(3 * k), int(5 * k)))
        self.nut(phai, "Chọn...", self.chon_thu_muc, width=11).pack(anchor="e")
        tk.Checkbutton(phai, text="Mở thư mục sau khi lưu", variable=self.mo_sau, font=self.f,
                       bg="white", activebackground="white", anchor="w").pack(
            fill="x", pady=(int(4 * k), 0))
        tk.Checkbutton(phai, text="Thêm lớp chữ để tìm kiếm", variable=self.lop_chu, font=self.f,
                       bg="white", activebackground="white", anchor="w").pack(fill="x")
        L("Không bật cho file đưa vào THAHS", fg=MO).pack(
            fill="x", padx=(int(20 * k), 0), pady=(0, int(12 * k)))
        self.hop = tk.Frame(phai, bg=NEN_CAM, highlightthickness=1, highlightbackground=CAM,
                            padx=int(9 * k), pady=int(8 * k))
        self.l_cb = tk.Label(self.hop, font=self.f, bg=NEN_CAM, fg=CAM, justify="left", anchor="w",
                             wraplength=int(218 * k))
        self.l_cb.pack(fill="x")
        self.b_cb = self.nut(self.hop, "", self.doi_da_xem, bg="white", vien=CAM, fg=CAM)
        self.b_cb.pack(anchor="e", pady=(int(7 * k), 0))
        duoi = tk.Frame(phai, bg="white")
        duoi.pack(side="bottom", fill="x")
        self.b_tiep = self.nut(duoi, "", self.toi_cho_can_xem, bg="white", vien=CAM, fg=CAM)
        self.b_tiep.pack(fill="x", pady=(0, int(8 * k)))
        self.b_luu = tk.Button(duoi, font=self.fl, bg=XANH, fg="white", activebackground=XANH_DAM,
                               activeforeground="white", relief="flat", bd=0, cursor="hand2",
                               pady=int(6 * k), command=self.luu)
        self.b_luu.pack(fill="x")
        hai = tk.Frame(duoi, bg="white")
        hai.pack(fill="x", pady=(int(8 * k), 0))
        hai.columnconfigure((0, 1), weight=1, uniform="a")
        self.nut(hai, "Làm lại từ đầu", self.dat_lai).grid(row=0, column=0, sticky="ew", padx=(0, int(6 * k)))
        self.nut(hai, "Hủy", self.dong).grid(row=0, column=1, sticky="ew")

        # --- thanh công cụ
        tc = tk.Frame(self.than, bg=CONG_CU, padx=int(6 * k), pady=int(3 * k))
        tc.pack(fill="x")

        def bt(chu, lenh, goi_y, ben="left", font=None):
            b = tk.Button(tc, text=chu, font=font or self.fi, command=lenh, relief="flat", bd=0,
                          bg=CONG_CU, fg=CHU, activebackground=CHON, padx=int(6 * k),
                          pady=int(3 * k), cursor="hand2", disabledforeground="#a6a6a6")
            b.pack(side=ben)
            self.goi_y(b, goi_y)
            return b
        self.b_cat = bt("", self.doi_cat_hien_tai, "Bắt đầu văn bản mới từ trang đang xem, "
                        "hoặc gộp vào văn bản trên", font=self.fd)
        self.b_cat.configure(fg=XANH, width=19)
        self.b_bo = bt("\ue74d", self.doi_bo, "Bỏ / lấy lại trang này (Delete)")
        bt("\ue7ad", lambda: self.xoay_trang(90), "Xoay phải 90 độ")
        bt("\ue76b", lambda: self.chinh_nghieng(0.2), "Nghiêng sang trái 0,2 độ", font=self.fin)
        self.b_ng = bt("Nghiêng 0°", self.bat_tat_thang, "Độ chỉnh thẳng đang dùng. Bấm để bật/tắt", font=self.f)
        self.b_ng.configure(width=13)
        bt("\ue76c", lambda: self.chinh_nghieng(-0.2), "Nghiêng sang phải 0,2 độ", font=self.fin)
        self.b_ht = bt("\ue7a7", self.hoan_tac, "Hoàn tác (Ctrl+Z)")
        for chu, kieu, goi_y in (("\ue9a6", "trang", "Vừa cả trang"), ("\ue8a3", "+", "Phóng to"),
                                 ("\ue71f", "-", "Thu nhỏ")):
            bt(chu, lambda q=kieu: self.doi_kieu(q), goi_y, "right")
        giua = tk.Frame(tc, bg=CONG_CU)
        giua.pack()
        for chu, d in (("\ue76b", -1), (None, 0), ("\ue76c", 1)):
            if d:
                tk.Button(giua, text=chu, font=self.fi, relief="flat", bd=0, bg=CONG_CU, cursor="hand2",
                          activebackground=CHON, pady=int(3 * k), padx=int(8 * k),
                          command=lambda d=d: self.sang(d)).pack(side="left")
            else:
                self.l_so = tk.Label(giua, font=self.f, bg=CONG_CU, fg=CHU, width=9)
                self.l_so.pack(side="left")

        # --- ảnh nhỏ | trang lớn
        chia = tk.PanedWindow(self.than, orient="horizontal", sashwidth=int(5 * k), bd=0, bg=CONG_CU)
        chia.pack(fill="both", expand=True)
        trai = tk.Frame(chia, bg=NEN_ANH)
        self.c = c = tk.Canvas(trai, bg=NEN_ANH, highlightthickness=0, yscrollincrement=int(20 * k))
        cuon = tk.Scrollbar(trai, command=c.yview)
        c.configure(yscrollcommand=cuon.set)
        cuon.pack(side="right", fill="y")
        c.pack(side="left", fill="both", expand=True)
        self.anh = [tk.PhotoImage(master=self.r, data=t["anh"]) for t in trang]
        self.kich_anh = max(max(a.width() for a in self.anh), 1), max(a.height() for a in self.anh)
        self.o_w, self.o_h = self.kich_anh[0] + int(26 * k), self.kich_anh[1] + int(44 * k)
        chia.add(trai, width=2 * self.o_w + int(36 * k), minsize=self.o_w + int(36 * k), stretch="never")
        self.p = p = tk.Canvas(chia, bg=NEN_TRANG, highlightthickness=0)
        chia.add(p, stretch="always")

        self.rong_cu = 0
        c.bind("<Configure>", self.doi_co)
        c.bind("<MouseWheel>", lambda e: c.yview_scroll(int(-e.delta / 40), "units"))
        p.bind("<Configure>", lambda e: self.ve_trang())
        p.bind("<MouseWheel>", self.lan_trang)
        p.bind("<ButtonPress-1>", lambda e: (p.focus_set(), p.scan_mark(e.x, e.y)))
        p.bind("<B1-Motion>", lambda e: self.kieu != "trang" and p.scan_dragto(e.x, e.y, gain=1))
        for phim, lenh in (("<Left>", lambda: self.sang(-1)), ("<Right>", lambda: self.sang(1)),
                           ("<Delete>", self.doi_bo), ("<Control-z>", self.hoan_tac)):
            self.r.bind(phim, lambda e, q=lenh: None if e.widget is self.o_ten else q())
        p.focus_set()
        self.cap_nhat()

    def goi_y(self, w, chu):
        def vao(e):
            w.meo = t = tk.Toplevel(self.r)
            t.overrideredirect(True)
            t.geometry(f"+{w.winfo_rootx()}+{w.winfo_rooty() + w.winfo_height() + 4}")
            tk.Label(t, text=chu, font=self.f, bg="white", fg=CHU, relief="solid", bd=1, padx=6,
                     pady=2).pack()

        def ra(e):
            if getattr(w, "meo", None):
                w.meo.destroy()
                w.meo = None
        w.bind("<Enter>", vao)
        w.bind("<Leave>", ra)
        w.bind("<Button-1>", ra, add="+")

    # ---- dữ liệu
    def van_ban(self):
        """[(chỉ số trang bắt đầu, [trang còn giữ])]"""
        ds = []
        for g in self.chia_nhom(self.trang, self.cat):
            giu = [t for t in g if t["trang"] - 1 not in self.bo]
            if giu:
                ds.append((g[0]["trang"] - 1, giu))
        return ds

    @staticmethod
    def khoa(g):
        return g[0]["trang"], g[-1]["trang"]

    def dau_cua(self, i):
        return max(x for x in self.cat if x <= i)

    def can_xem(self):
        return [(d, g) for d, g in self.van_ban()
                if self.canh_bao(g) and self.khoa(g) not in self.da_xem]

    def ten_file(self, stt, d, g):
        return self.ten.get(d) or self.ten_mac_dinh(stt, g)

    def ghi_nho(self):
        self.lich_su.append((set(self.cat), set(self.bo), dict(self.xoay), set(self.da_xem),
                             dict(self.ten), self.i, dict(self.thang)))

    # ---- thao tác
    def doi_cat(self, i):
        if i:
            self.ghi_nho()
            self.cat ^= {i}
            self.ten.pop(i, None)
            self.i = i
            self.cap_nhat()

    def doi_cat_hien_tai(self):
        d = self.dau_cua(self.i)
        self.doi_cat(self.i if self.i != d else d)

    def doi_bo(self):
        if self.i not in self.bo and len(self.bo) + 1 == len(self.trang):
            return
        self.ghi_nho()
        self.bo ^= {self.i}
        self.cap_nhat()

    def xoay_trang(self, goc):
        self.ghi_nho()
        self.xoay[self.i] = (self.xoay.get(self.i, 0) + goc) % 360
        self.lam_anh(self.i)
        self.cap_nhat()

    def dat_nghieng(self, goc):
        self.ghi_nho()
        self.thang[self.i] = round(max(-15.0, min(15.0, goc)), 1)
        self.lam_anh(self.i)
        self.cap_nhat()

    def chinh_nghieng(self, d):
        self.dat_nghieng(self.thang.get(self.i, 0.0) + d)

    def bat_tat_thang(self):
        may = self.trang[self.i]["nghieng"]
        if self.thang.get(self.i, 0.0) or may:
            self.dat_nghieng(0.0 if self.thang.get(self.i, 0.0) else may)

    def goc(self, i):
        return (180 if self.trang[i]["nguoc"] else 0) + self.xoay.get(i, 0)

    def lam_anh(self, i):
        self.anh[i] = tk.PhotoImage(master=self.r, data=anh_trang(
            self.doc[i], *self.kich_anh, self.goc(i), self.thang.get(i, 0.0)))

    def hoan_tac(self):
        if self.lich_su:
            cu, cu_t = self.xoay, self.thang
            (self.cat, self.bo, self.xoay, self.da_xem, self.ten, self.i,
             self.thang) = self.lich_su.pop()
            for i in set(cu) | set(self.xoay) | set(cu_t) | set(self.thang):
                if (cu.get(i, 0), cu_t.get(i, 0)) != (self.xoay.get(i, 0), self.thang.get(i, 0)):
                    self.lam_anh(i)
            self.cap_nhat()

    def dat_lai(self):
        if self.lich_su and messagebox.askyesno(
                "Làm lại từ đầu", "Bỏ mọi thay đổi và về lại đề xuất của máy?", parent=self.r):
            self.lich_su = self.lich_su[:1]
            self.hoan_tac()

    def doi_da_xem(self):
        g = dict(self.van_ban()).get(self.dau_cua(self.i))
        if g:
            self.ghi_nho()
            self.da_xem ^= {self.khoa(g)}
            self.cap_nhat()

    def sua_ten(self, e=None):
        d = self.dau_cua(self.i)
        moi = self.v_ten.get().strip()
        for stt, (x, g) in enumerate(self.van_ban(), 1):
            if x == d:
                if moi and moi != self.ten_mac_dinh(stt, g):
                    self.ten[d] = moi
                else:
                    self.ten.pop(d, None)
                self.bao_thieu(d, g)

    def bao_thieu(self, d, g):
        thieu = [] if d in self.ten else self.con_thieu(g)
        ngo = [] if d in self.ten else g[0]["chua_chac"]
        self.l_thieu.configure(text="\n".join(
            nhan + ", ".join(x) for nhan, x in (("Chưa đọc được: ", thieu),
                                                ("Đọc chưa chắc, cần đối chiếu: ", ngo)) if x))

    def chon_thu_muc(self):
        d = filedialog.askdirectory(parent=self.r, initialdir=self.thu_muc.get(), mustexist=True)
        if d:
            self.thu_muc.set(d.replace("/", "\\"))

    def toi_cho_can_xem(self):
        ds = [self.canh_bao(g)[0][0] - 1 for _, g in self.can_xem()]
        if ds:
            self.chon(next((i for i in ds if i > self.i), ds[0]))

    def chon(self, i):
        self.i = i
        self.cap_nhat()

    def sang(self, d):
        if 0 <= self.i + d < len(self.trang):
            self.chon(self.i + d)

    def dong(self):
        if self.dang_cho or messagebox.askyesno(
                "Hủy", "Chưa lưu file nào. File scan gốc vẫn còn nguyên.\n\nĐóng mà không lưu?",
                parent=self.r):
            self.r.destroy()

    def luu(self):
        m = len(self.can_xem())
        if m and not messagebox.askyesno(
                "Còn chỗ cần xem", f"Còn {m} văn bản được đánh dấu cần xem.\n\nVẫn lưu?",
                parent=self.r):
            return
        vb = [dict(nhom=g, ten=self.ten_file(stt, d, g), da_xem=self.khoa(g) in self.da_xem,
                   goc={t["trang"]: self.goc(t["trang"] - 1) for t in g},
                   nghieng={t["trang"]: self.thang.get(t["trang"] - 1, 0.0) for t in g})
              for stt, (d, g) in enumerate(self.van_ban(), 1)]
        self.r.configure(cursor="watch")
        self.r.update_idletasks()
        try:
            ra = self.ham_luu(self.doc, vb, sorted(i + 1 for i in self.bo), self.thu_muc.get(),
                              self.lop_chu.get())
        except Exception as e:
            self.r.configure(cursor="")
            messagebox.showerror("Không lưu được", f"{e}\n\nHãy chọn thư mục khác rồi lưu lại. "
                                 "Các chỗ bạn đã sửa vẫn còn.", parent=self.r)
            return
        self.ket_qua = ra, self.mo_sau.get()
        self.r.destroy()

    # ---- vẽ
    def cap_nhat(self):
        self.ve_anh_nho()
        self.ve_trang()
        ds = self.van_ban()
        d = self.dau_cua(self.i)
        n = len(ds)
        self.l_so.configure(text=f"{self.i + 1}/{len(self.trang)}")
        self.b_cat.configure(state="normal" if self.i else "disabled",
                             text="Trang đầu hồ sơ" if not self.i else
                             "↑ Gộp lên trên" if self.i == d else "✂ Tách từ trang này")
        ng = self.thang.get(self.i, 0.0)
        self.b_ng.configure(text="Nghiêng " + (f"{ng:+.1f}°".replace(".", ",") if ng else "0°"), fg=XANH if ng else CHU)
        self.b_bo.configure(fg=XANH if self.i in self.bo else CHU)
        self.b_ht.configure(state="normal" if self.lich_su else "disabled")
        self.hop.pack_forget()
        o = next(((s, g) for s, (x, g) in enumerate(ds, 1) if x == d), None)
        if o:
            stt, g = o
            cb = self.canh_bao(g)
            self.l_vb.configure(text=f"Văn bản {stt}/{n}")
            a, b = self.khoa(g)
            self.l_trang.configure(text=f"{len(g)} trang" + (f" (trang {a})" if a == b else f" (trang {a} - {b})"))
            self.o_ten.configure(state="normal")
            self.v_ten.set(self.ten_file(stt, d, g))
            self.bao_thieu(d, g)
            if cb:
                xem = self.khoa(g) in self.da_xem
                mau, nen = (MO, "#f7f7f7") if xem else (CAM, NEN_CAM)
                self.hop.configure(bg=nen, highlightbackground=mau)
                self.l_cb.configure(bg=nen, fg=mau, text=("Đã xem: " if xem else "⚠ Cần xem: ")
                                    + "\n".join(x for _, x in cb))
                self.b_cb.configure(text="Đánh dấu lại" if xem else "Đúng rồi, bỏ qua",
                                    fg=mau)
                self.b_cb.khung.configure(bg=mau)
                self.hop.pack(fill="x")
        else:
            self.l_vb.configure(text="Văn bản này đã bỏ hết trang")
            self.l_trang.configure(text="")
            self.v_ten.set("")
            self.l_thieu.configure(text="")
            self.o_ten.configure(state="disabled")
        m = len(self.can_xem())
        self.b_tiep.configure(text=f"Chỗ cần xem tiếp theo ({m})" if m else "Không còn chỗ cần xem",
                              state="normal" if m else "disabled")
        self.b_tiep.khung.configure(bg=CAM if m else "#dddddd")
        self.b_luu.configure(text=f"Lưu {n} file")

    def doi_co(self, e):
        if e.width != self.rong_cu:
            self.rong_cu = e.width
            self.ve_anh_nho()

    def cat_chu(self, chu, rong):
        if self.fd.measure(chu) <= rong:
            return chu
        while chu and self.fd.measure(chu + "…") > rong:
            chu = chu[:-1]
        return chu + "…"

    def ve_anh_nho(self):
        c, k = self.c, self.k
        if not self.rong_cu:
            return
        tren = c.canvasy(0)
        c.delete("all")
        c.configure(cursor="")
        le = int(8 * k)
        rong, cot = self.rong_cu, max(1, (self.rong_cu - 2 * le) // self.o_w)
        nghi = {d for d, _ in self.can_xem()}
        y, o_chon = le, (0, 0)
        stt = 0
        for g in self.chia_nhom(self.trang, self.cat):
            d = g[0]["trang"] - 1
            giu = [t for t in g if t["trang"] - 1 not in self.bo]
            stt += bool(giu)
            cao = int(26 * k)
            mau = CAM if d in nghi else XANH
            c.create_rectangle(le, y, rong - le, y + cao, fill=NEN_CAM if d in nghi else DAI, outline="")
            c.create_rectangle(le, y, le + int(3 * k), y + cao, fill=mau, outline="")
            chu = f"{stt}. {self.mo_ta(giu)}" if giu else "(đã bỏ)"
            cho = rong - 2 * le - int((44 if d else 16) * k)
            c.create_text(le + int(10 * k), y + cao / 2, anchor="w", font=self.fd, fill=mau if d in nghi else CHU,
                          text=self.cat_chu(("⚠ " if d in nghi else "") + chu, cho))
            if d:
                self.bieu_tuong(rong - le - int(16 * k), y + cao / 2, "\ue74a", lambda i=d: self.doi_cat(i),
                                f"gop{d}")
            y += cao + int(6 * k)
            for j, t in enumerate(g):
                i = t["trang"] - 1
                x, yy = le + (j % cot) * self.o_w, y + (j // cot) * self.o_h
                a = self.anh[i]
                xa, ya = x + (self.o_w - a.width()) // 2, yy + int(8 * k)
                if i == self.i:
                    c.create_rectangle(x + 2, yy, x + self.o_w - 2, yy + self.o_h - int(4 * k), fill=CHON,
                                       outline=VIEN_CHON)
                    o_chon = yy - int(40 * k), yy + self.o_h
                c.create_rectangle(xa + 2, ya + 2, xa + a.width() + 3, ya + a.height() + 3, fill="#bdbdbd",
                                   outline="")
                m = c.create_image(xa, ya, image=a, anchor="nw", tags=(f"anh{i}",))
                c.tag_bind(m, "<Button-1>", lambda e, i=i: (self.p.focus_set(), self.chon(i)))
                c.tag_bind(m, "<Enter>", lambda e: c.configure(cursor="hand2"))
                c.tag_bind(m, "<Leave>", lambda e: c.configure(cursor=""))
                if i in self.bo:
                    for q in ((0, 0, 1, 1), (1, 0, 0, 1)):
                        c.create_line(xa + q[0] * a.width(), ya + q[1] * a.height(), xa + q[2] * a.width(),
                                      ya + q[3] * a.height(), fill="#d92d20", width=int(2 * k), state="disabled")
                yc = yy + self.o_h - int(18 * k)
                c.create_text(x + self.o_w / 2, yc, font=self.f, fill=CHU,
                              text=f"{i + 1}" + (" bỏ" if i in self.bo else " trống" if t["trong"] else ""))
                if j:
                    self.bieu_tuong(x + self.o_w - int(20 * k), yc, "\ue8c6", lambda i=i: self.doi_cat(i),
                                    f"tach{i}")
            y += ((len(g) - 1) // cot + 1) * self.o_h + int(8 * k)
        c.configure(scrollregion=(0, 0, rong, max(y, c.winfo_height())))
        h = c.winfo_height()
        if o_chon[1] > tren + h or o_chon[0] < tren:      # cuộn để thấy trang đang chọn
            tren = max(0, o_chon[0])
        c.yview_moveto(tren / max(y, h, 1))

    def bieu_tuong(self, x, y, chu, lenh, nhan):
        c, d = self.c, int(9 * self.k)
        o = c.create_rectangle(x - d, y - d, x + d, y + d, fill="white", outline="#9dbde3", tags=(nhan,))
        t = c.create_text(x, y, text=chu, font=self.fin, fill=XANH, tags=(nhan,))
        for i in (o, t):
            c.tag_bind(i, "<Button-1>", lambda e: lenh())
            c.tag_bind(i, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(i, "<Leave>", lambda e: c.configure(cursor=""))

    def doi_kieu(self, q):
        if q == "trang":
            self.kieu = q
        else:
            self.kieu = "tu_do"
            self.z = min(5.0, max(0.2, self.z * (1.25 if q == "+" else 0.8)))
        self.ve_trang()

    def lan_trang(self, e):
        if self.kieu == "trang":
            self.sang(-1 if e.delta > 0 else 1)
        else:
            self.p.yview_scroll(int(-e.delta / 120), "units")

    def ve_trang(self):
        p = self.p
        w, h = p.winfo_width(), p.winfo_height()
        if w < 60 or h < 60:
            return
        trang, goc = self.doc[self.i], self.goc(self.i)
        if self.kieu == "trang":
            r = trang.rect
            a, b = (r.height, r.width) if goc % 180 else (r.width, r.height)
            self.z = min((w - 12) / a, (h - 12) / b)
        self.anh_to = tk.PhotoImage(master=p, data=anh_trang(
            trang, 0, 0, goc, self.thang.get(self.i, 0.0), self.z))
        p.delete("all")
        rw, rh = max(w, self.anh_to.width() + 12), max(h, self.anh_to.height() + 12)
        p.configure(scrollregion=(0, 0, rw, rh), yscrollincrement=int(60 * self.k))
        p.create_image(rw // 2, rh // 2, image=self.anh_to)
        if self.i in self.bo:
            p.create_text(w // 2, h // 2, text="Trang này sẽ không được lưu", font=self.fl, fill="#d92d20")
        p.xview_moveto((rw - w) / 2 / rw)
        p.yview_moveto(0)
