using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class Launcher
{
    [STAThread]
    private static void Main()
    {
        using (var mutex = new Mutex(false, "Local\\MidseasonStudioDedicatedLauncher"))
        {
            bool owns;
            try { owns = mutex.WaitOne(0); }
            catch (AbandonedMutexException) { owns = true; }
            if (!owns)
            {
                MessageBox.Show("이미 실행 중입니다. 열린 미드시즌 스튜디오 창을 사용하세요.", "미드시즌 스튜디오");
                return;
            }
            try
            {
                var root = AppDomain.CurrentDomain.BaseDirectory;
                var python = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                    @".cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe");
                var script = Path.Combine(root, @"src\app.py");
                if (!File.Exists(python) || !File.Exists(script))
                {
                    MessageBox.Show("실행에 필요한 파일을 찾지 못했습니다. 프로그램 폴더의 사용법을 확인하세요.", "미드시즌 스튜디오");
                    return;
                }
                var info = new ProcessStartInfo(python, "\"" + script + "\"");
                info.WorkingDirectory = root;
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                info.RedirectStandardError = true;
                info.StandardErrorEncoding = Encoding.UTF8;
                var errors = new StringBuilder();
                using (var process = new Process())
                {
                    process.StartInfo = info;
                    process.ErrorDataReceived += (sender, args) => { if (args.Data != null) errors.AppendLine(args.Data); };
                    process.Start();
                    process.BeginErrorReadLine();
                    process.WaitForExit();
                    if (errors.Length > 0)
                    {
                        Directory.CreateDirectory(Path.Combine(root, "exports"));
                        File.WriteAllText(Path.Combine(root, @"exports\실행기록.log"), errors.ToString(), Encoding.UTF8);
                    }
                    if (process.ExitCode != 0)
                        MessageBox.Show("프로그램을 실행하지 못했습니다. exports 폴더의 실행기록.log에 내용을 남겼습니다.", "미드시즌 스튜디오");
                }
            }
            catch (Exception error)
            {
                MessageBox.Show("실행 중 문제가 생겼습니다.\n" + error.Message, "미드시즌 스튜디오");
            }
            finally { mutex.ReleaseMutex(); }
        }
    }
}
