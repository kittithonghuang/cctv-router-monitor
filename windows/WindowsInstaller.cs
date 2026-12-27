using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace CctvMonitorSetup
{
    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            if (args.Length > 0 && args[0] == "--self-test")
            {
                using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("CCTV-Monitor-Windows.zip"))
                {
                    if (s == null) { Console.WriteLine("MISSING_RESOURCE"); return 2; }
                    using (var z = new ZipArchive(s, ZipArchiveMode.Read))
                    {
                        Console.WriteLine("EMBEDDED_ZIP_ENTRIES=" + z.Entries.Count);
                    }
                }
                return 0;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
            return 0;
        }
    }

    internal sealed class SetupForm : Form
    {
        private readonly TextBox txtDir;
        private readonly Button btnBrowse;
        private readonly CheckBox chkDesktop;
        private readonly CheckBox chkAi;
        private readonly CheckBox chkLaunch;
        private readonly ProgressBar bar;
        private readonly TextBox txtLog;
        private readonly Button btnInstall;
        private readonly Button btnClose;
        private bool running;

        public SetupForm()
        {
            Text = "ติดตั้งโปรแกรม CCTV & Router Monitor v1.0.0 (Windows)";
            Size = new Size(640, 520);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(248, 250, 252);
            Font = new Font("Segoe UI", 10.5f);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            var pnlTop = new Panel { Dock = DockStyle.Top, Height = 82, BackColor = Color.FromArgb(15, 23, 42) };
            pnlTop.Controls.Add(new Label
            {
                Text = "CCTV & Router Monitor v1.0.0",
                ForeColor = Color.White,
                Font = new Font("Segoe UI", 15f, FontStyle.Bold),
                Location = new Point(20, 14),
                AutoSize = true
            });
            pnlTop.Controls.Add(new Label
            {
                Text = "ตัวติดตั้งอัตโนมัติ (ไฟล์เดียว) — AI ตรวจจับคน + บันทึกวิดีโอ + Telegram + ดูผ่านมือถือ",
                ForeColor = Color.FromArgb(148, 163, 184),
                Font = new Font("Segoe UI", 9.5f),
                Location = new Point(22, 48),
                AutoSize = true
            });
            Controls.Add(pnlTop);

            Controls.Add(new Label
            {
                Text = "โฟลเดอร์สำหรับติดตั้งโปรแกรม:",
                Location = new Point(22, 98),
                AutoSize = true,
                Font = new Font("Segoe UI", 10.5f, FontStyle.Bold),
                ForeColor = Color.FromArgb(15, 23, 42)
            });

            string defaultDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "CCTV-Monitor"
            );
            txtDir = new TextBox { Text = defaultDir, Location = new Point(22, 124), Size = new Size(462, 28) };
            btnBrowse = new Button
            {
                Text = "เลือกโฟลเดอร์...",
                Location = new Point(494, 122),
                Size = new Size(116, 30),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.White
            };
            btnBrowse.Click += (s, e) =>
            {
                using (var dlg = new FolderBrowserDialog { Description = "เลือกโฟลเดอร์สำหรับติดตั้ง CCTV & Router Monitor", SelectedPath = txtDir.Text })
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        string p = dlg.SelectedPath;
                        if (!p.EndsWith("CCTV-Monitor", StringComparison.OrdinalIgnoreCase))
                            p = Path.Combine(p, "CCTV-Monitor");
                        txtDir.Text = p;
                    }
                }
            };
            Controls.Add(txtDir);
            Controls.Add(btnBrowse);

            chkDesktop = new CheckBox
            {
                Text = "สร้างไอคอนเปิดโปรแกรมบนหน้าจอ Desktop (CCTV Router Monitor)",
                Checked = true,
                Location = new Point(24, 162),
                Size = new Size(580, 26)
            };
            chkAi = new CheckBox
            {
                Text = "ติดตั้งไลบรารี AI (Python .venv + YOLO11n + OpenCV) อัตโนมัติ",
                Checked = true,
                Location = new Point(24, 190),
                Size = new Size(580, 26)
            };
            chkLaunch = new CheckBox
            {
                Text = "เปิดโปรแกรม CCTV & Router Monitor ทันทีเมื่อติดตั้งเสร็จ",
                Checked = true,
                Location = new Point(24, 218),
                Size = new Size(580, 26)
            };
            Controls.Add(chkDesktop);
            Controls.Add(chkAi);
            Controls.Add(chkLaunch);

            bar = new ProgressBar { Location = new Point(22, 254), Size = new Size(588, 20), Minimum = 0, Maximum = 100 };
            Controls.Add(bar);

            txtLog = new TextBox
            {
                Location = new Point(22, 284),
                Size = new Size(588, 134),
                Multiline = true,
                ReadOnly = true,
                ScrollBars = ScrollBars.Vertical,
                BackColor = Color.FromArgb(15, 23, 42),
                ForeColor = Color.FromArgb(167, 243, 208),
                Font = new Font("Consolas", 9.5f)
            };
            txtLog.Text = "พร้อมติดตั้ง — กดปุ่ม \"เริ่มติดตั้งอัตโนมัติ\" ด้านล่างได้เลยค่ะ\r\n";
            Controls.Add(txtLog);

            btnInstall = new Button
            {
                Text = "เริ่มติดตั้งอัตโนมัติ",
                Location = new Point(22, 430),
                Size = new Size(446, 40),
                BackColor = Color.FromArgb(22, 163, 74),
                ForeColor = Color.White,
                FlatStyle = FlatStyle.Flat,
                Font = new Font("Segoe UI", 11f, FontStyle.Bold)
            };
            btnInstall.FlatAppearance.BorderSize = 0;
            btnInstall.Click += async (s, e) => await RunInstallAsync();

            btnClose = new Button
            {
                Text = "ปิด",
                Location = new Point(480, 430),
                Size = new Size(130, 40),
                BackColor = Color.FromArgb(226, 232, 240),
                ForeColor = Color.FromArgb(15, 23, 42),
                FlatStyle = FlatStyle.Flat,
                Font = new Font("Segoe UI", 10.5f, FontStyle.Bold)
            };
            btnClose.FlatAppearance.BorderSize = 0;
            btnClose.Click += (s, e) => Close();

            Controls.Add(btnInstall);
            Controls.Add(btnClose);
        }

        private void Log(string msg)
        {
            if (IsDisposed) return;
            if (InvokeRequired) { BeginInvoke(new Action<string>(Log), msg); return; }
            txtLog.AppendText("[" + DateTime.Now.ToString("HH:mm:ss") + "] " + msg + "\r\n");
        }

        private void SetProgress(int pct)
        {
            if (IsDisposed) return;
            if (InvokeRequired) { BeginInvoke(new Action<int>(SetProgress), pct); return; }
            bar.Value = Math.Max(0, Math.Min(100, pct));
        }

        private async Task RunInstallAsync()
        {
            if (running) return;
            string targetDir = txtDir.Text.Trim();
            if (string.IsNullOrEmpty(targetDir))
            {
                MessageBox.Show(this, "กรุณาระบุโฟลเดอร์ปลายทางก่อนค่ะ", "แจ้งเตือน", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            running = true;
            btnInstall.Enabled = false;
            btnBrowse.Enabled = false;
            txtDir.Enabled = false;
            chkDesktop.Enabled = false;
            chkAi.Enabled = false;
            chkLaunch.Enabled = false;
            SetProgress(5);

            bool ok = await Task.Run(() => DoInstall(targetDir, chkDesktop.Checked, chkAi.Checked));

            running = false;
            btnInstall.Enabled = true;
            btnBrowse.Enabled = true;
            txtDir.Enabled = true;
            chkDesktop.Enabled = true;
            chkAi.Enabled = true;
            chkLaunch.Enabled = true;

            if (ok)
            {
                SetProgress(100);
                btnInstall.Text = "ติดตั้งเสร็จสมบูรณ์!";
                MessageBox.Show(
                    this,
                    "ติดตั้ง CCTV & Router Monitor เรียบร้อยแล้วค่ะ!\nโฟลเดอร์โปรแกรม: " + targetDir,
                    "ติดตั้งสำเร็จ",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information
                );
                if (chkLaunch.Checked)
                {
                    string exePath = Path.Combine(targetDir, "CctvMonitor.exe");
                    if (File.Exists(exePath))
                    {
                        try { Process.Start(new ProcessStartInfo(exePath) { WorkingDirectory = targetDir, UseShellExecute = true }); } catch { }
                    }
                }
                Close();
            }
        }

        private bool DoInstall(string targetDir, bool makeDesktop, bool setupAi)
        {
            try
            {
                Log("กำลังเตรียมโฟลเดอร์: " + targetDir);
                Directory.CreateDirectory(targetDir);

                using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("CCTV-Monitor-Windows.zip"))
                {
                    if (stream == null)
                    {
                        Log("ผิดพลาด: ไม่พบข้อมูลชุดติดตั้งภายในไฟล์ .exe");
                        return false;
                    }
                    using (var archive = new ZipArchive(stream, ZipArchiveMode.Read))
                    {
                        int total = archive.Entries.Count;
                        int idx = 0;
                        foreach (var entry in archive.Entries)
                        {
                            idx++;
                            string rel = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                            string prefix = "CCTV-Monitor" + Path.DirectorySeparatorChar;
                            if (rel.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                                rel = rel.Substring(prefix.Length);
                            if (string.IsNullOrEmpty(rel) || rel.EndsWith(Path.DirectorySeparatorChar.ToString()))
                                continue;

                            string dest = Path.Combine(targetDir, rel);
                            Directory.CreateDirectory(Path.GetDirectoryName(dest));

                            if (rel.Equals("config.json", StringComparison.OrdinalIgnoreCase) && File.Exists(dest))
                            {
                                Log("พบไฟล์ config.json เดิม — เก็บการตั้งค่าเดิมไว้ให้แล้ว");
                                continue;
                            }

                            entry.ExtractToFile(dest, true);
                            SetProgress(10 + (int)(25.0 * idx / Math.Max(1, total)));
                        }
                    }
                }
                Log("แตกไฟล์ชุดโปรแกรมครบทั้งหมดแล้ว");

                if (makeDesktop)
                {
                    Log("กำลังสร้างไอคอนเปิดโปรแกรมบนหน้าจอ Desktop...");
                    CreateDesktopShortcut(targetDir);
                    Log("สร้างไอคอน CCTV Router Monitor บน Desktop เรียบร้อย");
                }
                SetProgress(42);

                if (setupAi)
                {
                    string py = FindPython();
                    if (py == null)
                    {
                        Log("ยังไม่พบ Python ในเครื่อง — กำลังพยายามติดตั้ง Python 3.12 ผ่าน winget...");
                        int wg = RunProc("winget.exe", "install --id Python.Python.3.12 -e --silent --accept-source-agreements --accept-package-agreements", targetDir);
                        if (wg == 0) py = FindPython();
                    }

                    if (py == null)
                    {
                        Log("คำเตือน: ไม่พบ Python 3 ในเครื่อง (กรุณาติดตั้ง Python 3.12 จาก python.org แล้วรันตัวติดตั้งซ้ำอีกครั้งเพื่อเปิดใช้ AI)");
                    }
                    else
                    {
                        Log("พบ Python: " + py);
                        string venvDir = Path.Combine(targetDir, ".venv");
                        string venvPy = Path.Combine(venvDir, "Scripts", "python.exe");
                        if (!File.Exists(venvPy))
                        {
                            Log("กำลังสร้างสภาพแวดล้อมเสมือน (.venv)...");
                            RunProc(py, "-m venv \"" + venvDir + "\"", targetDir);
                        }
                        SetProgress(55);

                        if (File.Exists(venvPy))
                        {
                            Log("กำลังติดตั้ง PyTorch CPU และไลบรารี AI (อาจใช้เวลา 1-3 นาทีตามความเร็วเน็ต)...");
                            RunProc(venvPy, "-m pip install --upgrade pip --quiet", targetDir);
                            SetProgress(65);
                            RunProc(venvPy, "-m pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision", targetDir);
                            SetProgress(82);
                            string req = Path.Combine(targetDir, "requirements.txt");
                            if (File.Exists(req))
                                RunProc(venvPy, "-m pip install -r \"" + req + "\"", targetDir);
                            Log("ติดตั้งไลบรารี AI (YOLO11n + OpenCV + Telegram + QR) เสร็จสมบูรณ์!");
                        }
                    }
                }

                SetProgress(98);
                Log("ติดตั้งทุกขั้นตอนเสร็จเรียบร้อยแล้ว!");
                return true;
            }
            catch (Exception ex)
            {
                Log("เกิดข้อผิดพลาด: " + ex.Message);
                return false;
            }
        }

        private string FindPython()
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string[] candidates = new[]
            {
                Path.Combine(local, "Programs", "Python", "Python312", "python.exe"),
                Path.Combine(local, "Programs", "Python", "Python311", "python.exe"),
                Path.Combine(local, "Programs", "Python", "Python310", "python.exe"),
                @"C:\Python312\python.exe",
                @"C:\Python311\python.exe"
            };
            foreach (var c in candidates)
                if (File.Exists(c)) return c;

            foreach (var cmd in new[] { "python.exe", "py.exe" })
            {
                try
                {
                    var psi = new ProcessStartInfo(cmd, cmd == "py.exe" ? "-3 --version" : "--version")
                    {
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        RedirectStandardOutput = true,
                        RedirectStandardError = true
                    };
                    using (var p = Process.Start(psi))
                    {
                        string outTxt = p.StandardOutput.ReadToEnd() + p.StandardError.ReadToEnd();
                        p.WaitForExit(4000);
                        if (p.ExitCode == 0 && outTxt.IndexOf("Python 3.", StringComparison.OrdinalIgnoreCase) >= 0)
                            return cmd;
                    }
                }
                catch { }
            }
            return null;
        }

        private int RunProc(string exe, string args, string workDir)
        {
            try
            {
                if (exe.Equals("py.exe", StringComparison.OrdinalIgnoreCase))
                    args = "-3 " + args;
                var psi = new ProcessStartInfo(exe, args)
                {
                    WorkingDirectory = workDir,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8,
                    StandardErrorEncoding = Encoding.UTF8
                };
                using (var p = Process.Start(psi))
                {
                    p.OutputDataReceived += (s, e) => { if (!string.IsNullOrWhiteSpace(e.Data)) Log(e.Data); };
                    p.ErrorDataReceived += (s, e) => { if (!string.IsNullOrWhiteSpace(e.Data) && !e.Data.StartsWith("WARNING:")) Log(e.Data); };
                    p.BeginOutputReadLine();
                    p.BeginErrorReadLine();
                    p.WaitForExit();
                    return p.ExitCode;
                }
            }
            catch (Exception ex)
            {
                Log("ข้ามคำสั่ง " + exe + ": " + ex.Message);
                return -1;
            }
        }

        private void CreateDesktopShortcut(string targetDir)
        {
            string exe = Path.Combine(targetDir, "CctvMonitor.exe").Replace("'", "''");
            string ico = Path.Combine(targetDir, "app.ico").Replace("'", "''");
            string wd = targetDir.Replace("'", "''");
            string ps =
                "$d = [Environment]::GetFolderPath('Desktop'); " +
                "$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'CCTV Router Monitor.lnk')); " +
                "$s.TargetPath = '" + exe + "'; " +
                "$s.WorkingDirectory = '" + wd + "'; " +
                "$s.IconLocation = '" + ico + ",0'; " +
                "$s.Description = 'CCTV & Router Monitor'; " +
                "$s.Save()";
            RunProc("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command \"" + ps + "\"", targetDir);
        }
    }
}
