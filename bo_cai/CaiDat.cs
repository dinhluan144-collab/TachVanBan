// Bộ cài 1 file: giải nén công cụ, tự kiểm tra, rồi tự khai báo đích đến trong PaperStream ClickScan.
// Tham số khi thử nghiệm: /thu <thư mục đích> <settings.xml>  (không hiện cửa sổ, không đụng ClickScan đang chạy)
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using System.Xml.Linq;
using Microsoft.Win32;

[assembly: AssemblyTitle("Bộ cài công cụ tách văn bản")]
[assembly: AssemblyVersion("1.0.0.0")]

static class CaiDat
{
    const string DICH = @"C:\Phần mềm của cơ quan\TachVanBan";
    const string TEN = "Tach van ban";
    const string TIEN_TRINH = "PFU.PaperStream.SimpleScan";

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length == 3 && args[0] == "/thu")
        {
            try
            {
                CaiTep(args[1]);
                File.WriteAllText(args[2] + ".log", KhaiBao(args[2], args[1], true));
                return 0;
            }
            catch (Exception e) { File.WriteAllText(args[2] + ".log", "LOI: " + e.Message); return 1; }
        }
        Application.EnableVisualStyles();
        Application.Run(new CuaSo());
        return 0;
    }

    public static void CaiTep(string dich)
    {
        if (!Environment.Is64BitOperatingSystem)
            throw new Exception("Công cụ cần Windows 64-bit.");
        string goc = Path.GetFullPath(dich).TrimEnd('\\') + "\\";
        Directory.CreateDirectory(goc);
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("goi.zip"))
        using (ZipArchive z = new ZipArchive(s, ZipArchiveMode.Read))
            foreach (ZipArchiveEntry e in z.Entries)
            {
                string f = Path.GetFullPath(goc + e.FullName);
                if (!f.StartsWith(goc, StringComparison.OrdinalIgnoreCase)) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(f));
                e.ExtractToFile(f, true);
            }
        ProcessStartInfo p = new ProcessStartInfo(goc + @"python\python.exe",
            "\"" + goc + "cai_dat.py\" \"" + goc.TrimEnd('\\') + "\"");
        p.UseShellExecute = false; p.CreateNoWindow = true;
        p.RedirectStandardOutput = true;
        p.StandardOutputEncoding = System.Text.Encoding.UTF8;
        p.EnvironmentVariables["TACH_KHONG_MO"] = "1";
        using (Process q = Process.Start(p))
        {
            string ra = q.StandardOutput.ReadToEnd();
            q.WaitForExit();
            if (q.ExitCode != 0) throw new Exception("Đã chép file nhưng tự kiểm tra không đạt.\n" + ra);
        }
    }

    public static string FileCaiDat()
    {
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                            @"SimpleScan\settings.xml");
    }

    static string Chu(XElement cha, string ten)
    {
        XElement e = cha.Element(ten);
        return e == null ? "" : e.Value;
    }

    /// Thêm (hoặc cập nhật) đích đến gọi công cụ. Có sao lưu file cũ.
    public static string KhaiBao(string file, string dich, bool ganNutScan)
    {
        XDocument x = XDocument.Load(file);
        if (Chu(x.Root, "IsLockedPassword") == "true")
            throw new Exception("Phần đích đến của ClickScan đang được khóa bằng mật khẩu quản trị, "
                                + "nên bộ cài không tự sửa.");
        XElement hien = x.Root.Element("ShowProfiles"), an = x.Root.Element("HideProfiles");
        if (hien == null || !hien.Elements("Profile").Any())
            throw new Exception("Không đọc được danh sách đích đến của ClickScan (có thể khác phiên bản).");
        var tatCa = hien.Elements("Profile").Concat(an == null ? new XElement[0] : an.Elements("Profile")).ToList();

        XElement p = tatCa.FirstOrDefault(e => Chu(e, "ApplicationParameter").Contains("tach_van_ban.py"));
        bool moi = p == null;
        if (moi)
        {
            XElement mau = tatCa.FirstOrDefault(e => Chu(e, "Type") == "ScanToApplication") ?? tatCa[0];
            p = new XElement(mau);
            uint hang = 0;
            foreach (XElement e in tatCa) { uint r; if (uint.TryParse(Chu(e, "Row"), out r) && r >= hang) hang = r + 1; }
            Dat(p, "Name", TEN);
            Dat(p, "Row", hang.ToString());
            Dat(p, "AssignedScanButtonVisibility", "Hidden");
        }
        Dat(p, "Type", "ScanToApplication");
        Dat(p, "ApplicationPath", Path.Combine(dich, @"python\pythonw.exe"));
        Dat(p, "IsShowQC", "false");   // công cụ có màn hình duyệt riêng, không xem trước hai lần
        Dat(p, "ApplicationParameter", "\"" + Path.Combine(dich, "tach_van_ban.py") + "\" --clickscan \"%f\"");
        if (moi) hien.Add(p);
        if (ganNutScan)
        {
            foreach (XElement e in tatCa) Dat(e, "AssignedScanButtonVisibility", "Hidden");
            Dat(p, "AssignedScanButtonVisibility", "Visible");
        }
        string luu = file + ".truoc-khi-cai-" + DateTime.Now.ToString("yyyyMMdd-HHmmss");
        File.Copy(file, luu, true);
        string tam = file + ".tam";
        x.Save(tam);
        File.Copy(tam, file, true);
        File.Delete(tam);

        string canhBao = "";
        XElement fp = x.Root.Element("FileParam");
        if (fp != null && (Chu(fp, "FileFormat") != "PDF" || Chu(fp, "IsSplitPDF") == "true"))
            canhBao = "\n\nLƯU Ý: trong ClickScan hãy chọn định dạng PDF và tắt chia PDF theo số trang.";
        return "Đã khai báo đích đến \"" + Chu(p, "Name") + "\" trong ClickScan." + canhBao;
    }

    static void Dat(XElement cha, string ten, string giaTri)
    {
        XElement e = cha.Element(ten);
        if (e == null) throw new Exception("File cài đặt ClickScan thiếu mục " + ten + " (có thể khác phiên bản).");
        e.Value = giaTri;
    }

    static string TimClickScan()
    {
        using (RegistryKey hk = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry32))
        using (RegistryKey k = hk.OpenSubKey(@"Software\PFU\PaperStream SimpleScan"))
        {
            string d = k == null ? null : k.GetValue("InstallLocation") as string;
            if (d == null) return null;
            string f = Path.Combine(d, TIEN_TRINH + ".exe");
            return File.Exists(f) ? f : null;
        }
    }

    static Process[] DangChay(string ten)
    {
        int phien = Process.GetCurrentProcess().SessionId;
        return Process.GetProcessesByName(ten).Where(q => q.SessionId == phien).ToArray();
    }

    /// Trả về thông báo kết quả cho người dùng.
    public static string ChayDayDu(bool ganNutScan, Action<string> bao)
    {
        bao("Đang chép công cụ và tự kiểm tra (khoảng 20 giây)...");
        CaiTep(DICH);
        string tay = "\n\nHãy khai báo bằng tay theo file:\n" + DICH + @"\KHAI_BAO_CLICKSCAN.txt";
        string exe = TimClickScan();
        if (exe == null)
            return "Đã cài công cụ, nhưng không tìm thấy PaperStream ClickScan trên máy này." + tay;
        if (!File.Exists(FileCaiDat()))
            return "Đã cài công cụ, nhưng ClickScan chưa được mở lần nào.\n\nHãy mở ClickScan một lần rồi chạy lại bộ cài này.";
        bao("Đang khai báo trong ClickScan...");
        bool dangMo = DangChay(TIEN_TRINH).Length > 0;
        foreach (string t in new[] { TIEN_TRINH, TIEN_TRINH + ".ScanProc" })
            foreach (Process q in DangChay(t)) { q.Kill(); q.WaitForExit(5000); }
        try { return "CÀI ĐẶT THÀNH CÔNG.\n\n" + KhaiBao(FileCaiDat(), DICH, ganNutScan)
                     + "\n\nTừ giờ chỉ cần bỏ cả xấp vào máy và bấm scan."; }
        catch (Exception e) { return "Đã cài công cụ, nhưng chưa khai báo được trong ClickScan:\n" + e.Message + tay; }
        finally { if (dangMo) Process.Start(exe); }
    }
}

class CuaSo : Form
{
    readonly Label chu = new Label();
    readonly CheckBox gan = new CheckBox();
    readonly Button nut = new Button();

    public CuaSo()
    {
        Text = "Cài đặt công cụ tách văn bản";
        Font = new Font("Segoe UI", 10);
        AutoScaleMode = AutoScaleMode.Font;
        ClientSize = new Size(520, 250);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        chu.SetBounds(20, 18, 480, 120);
        chu.Text = "Công cụ tự tách hồ sơ scan thành từng văn bản riêng.\n\n"
                 + "Nếu PaperStream ClickScan đang mở, bộ cài sẽ đóng rồi mở lại. "
                 + "Hãy chắc chắn không có lần scan nào đang dở.";
        gan.SetBounds(20, 145, 480, 30);
        gan.Checked = true;
        gan.Text = "Dùng công cụ này cho mọi lần bấm scan";
        nut.SetBounds(380, 195, 120, 36);
        nut.Text = "Cài đặt";
        nut.Click += delegate { Chay(); };
        AcceptButton = nut;
        Controls.AddRange(new Control[] { chu, gan, nut });
    }

    void Chay()
    {
        if (nut.Text == "Đóng") { Close(); return; }
        nut.Enabled = gan.Enabled = ControlBox = false;
        bool g = gan.Checked;
        Thread t = new Thread(delegate()
        {
            string kq;
            try { kq = CaiDat.ChayDayDu(g, delegate(string s) { Invoke((Action)delegate { chu.Text = s; }); }); }
            catch (UnauthorizedAccessException e) { kq = "Không có quyền ghi:\n" + e.Message + "\n\nHãy nhờ người quản trị máy cấp quyền ghi vào thư mục này."; }
            catch (IOException e) { kq = "Không ghi được file:\n" + e.Message + "\n\nNếu công cụ đang tách hồ sơ, hãy đợi xong rồi cài lại."; }
            catch (Exception e) { kq = "Cài đặt không thành công:\n" + e.Message; }
            Invoke((Action)delegate
            {
                chu.Height = 170; gan.Visible = false; chu.Text = kq;
                nut.Text = "Đóng"; nut.Enabled = ControlBox = true;
            });
        });
        t.IsBackground = true;
        t.Start();
    }
}
