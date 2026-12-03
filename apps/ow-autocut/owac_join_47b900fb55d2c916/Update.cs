using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

internal static class Update {
    static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
    static readonly string[] Parts = { "join_window.py", "join_pipeline.py", "progress.py" };
    const string Body = "        body=ttk.Frame(self,padding=24); body.pack(fill='both',expand=True)";
    const string Guard = "        if not self.editor_tabs.may_close(): return";
    const string Tabs = "        self.editor_tabs = EditorTabs(self)";
    const string BodyWithTabs = "        body = self.editor_tabs.automatic";
    const string ImportPattern = @"(?m)^        from (owac_join_[0-9a-f]{16})\.join_window import EditorTabs(?=\r?$)";

    static byte[] Resource(string name) {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
        using (var buffer = new MemoryStream()) {
            stream.CopyTo(buffer);
            return buffer.ToArray();
        }
    }

    static string Digest(byte[] bytes) {
        using (var hash = SHA256.Create())
            return BitConverter.ToString(hash.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
    }

    static string AppDirectory(string folder) {
        if (String.IsNullOrWhiteSpace(folder) || !Directory.Exists(folder)) return null;
        foreach (var dir in new[]{folder, Path.Combine(folder,"app"), Path.Combine(folder,"ow_autocut")}) {
            if (new[]{"app.py","core.py","ai.py","pipeline.py","caption_review.py","user_terms.py"}
                .All(f => File.Exists(Path.Combine(dir, f)))) return Path.GetFullPath(dir);
        }
        return null;
    }

    static string FromShortcut() {
        var desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        foreach (var name in new[]{"OW AutoCut.lnk", "대회편집기.lnk", "OWAutoCut.lnk"}) {
            var file = Path.Combine(desktop, name);
            if (!File.Exists(file)) continue;
            try {
                dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
                dynamic link = shell.CreateShortcut(file);
                string arguments = link.Arguments;
                foreach (Match match in Regex.Matches(arguments ?? "", "\"([^\"]+\\.(?:vbs|py|exe))\"", RegexOptions.IgnoreCase)) {
                    string dir = AppDirectory(Path.GetDirectoryName(match.Groups[1].Value));
                    if (dir != null) return dir;
                }
                string target = link.TargetPath;
                string selected = AppDirectory(Path.GetDirectoryName(target)) ?? AppDirectory((string)link.WorkingDirectory);
                if (selected != null) return selected;
            } catch (System.Runtime.InteropServices.COMException) {}
        }
        return null;
    }

    static string FindApp() {
        string found = FromShortcut();
        if (found != null) return found;
        string local = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OWAutoCut");
        var choices = new List<string>{ Path.Combine(local,"Program") };
        string packs = Path.Combine(local,"Packages");
        if (Directory.Exists(packs))
            choices.AddRange(Directory.GetDirectories(packs).OrderByDescending(Directory.GetLastWriteTimeUtc));
        foreach (string path in choices) {
            found = AppDirectory(path);
            if (found != null) return found;
        }
        using (var picker = new FolderBrowserDialog()) {
            picker.Description = "기존 OW AutoCut 편집기의 설치 폴더를 선택하세요.";
            if (picker.ShowDialog() != DialogResult.OK) return null;
            var selected = AppDirectory(picker.SelectedPath);
            if (selected == null) throw new InvalidOperationException("선택한 폴더에서 OW AutoCut을 찾지 못했습니다.");
            return selected;
        }
    }

    static string ReplaceOnce(string text, string oldValue, string newValue) {
        int index = text.IndexOf(oldValue, StringComparison.Ordinal);
        if (index < 0 || index != text.LastIndexOf(oldValue, StringComparison.Ordinal))
            throw new InvalidOperationException("이 설치본의 편집 화면 구성을 확인할 수 없습니다. 현재 설치본을 보존했습니다.");
        return text.Substring(0, index) + newValue + text.Substring(index + oldValue.Length);
    }

    static string Patch(string text, string package) {
        string nl = text.Contains("\r\n") ? "\r\n" : "\n";
        if (!text.Contains("render_log = self.editor_tabs.begin_auto_render(output)")) {
            text = ReplaceOnce(text, "        self.render_active=True" + nl,
                "        self.render_active=True" + nl + "        render_log = self.editor_tabs.begin_auto_render(output)" + nl);
            text = ReplaceOnce(text, "result=render_review(output,self.stop,self.log)", "result=render_review(output,self.stop,render_log)");
            string done = "                elif kind=='render_done':";
            text = ReplaceOnce(text, done, "                elif kind=='render_progress':" + nl +
                "                    self.editor_tabs.auto_progress(*payload)" + nl + done + nl +
                "                    self.editor_tabs.end_auto_render(payload, True)");
            string failed = "                elif kind=='render_error':";
            text = ReplaceOnce(text, failed, failed + nl + "                    self.editor_tabs.end_auto_render(payload[0], False)");
        }
        string import = "        from " + package + ".join_window import EditorTabs";
        var prior = Regex.Matches(text, ImportPattern);
        if (prior.Count > 0) {
            if (prior.Count != 1 || !text.Contains(Tabs + nl + BodyWithTabs) || !text.Contains(Guard))
                throw new InvalidOperationException("이전 업데이트의 편집 화면 구성을 확인할 수 없습니다.");
            return ReplaceOnce(text, prior[0].Value, import);
        }
        var withTabs = ReplaceOnce(text, Body, import + nl + Tabs + nl + BodyWithTabs);
        string close = "    def close(self):" + nl + "        self.save_session()";
        return ReplaceOnce(withTabs, close, "    def close(self):" + nl + Guard + nl + "        self.save_session()");
    }

    static string PatchMedia(string text, string package) {
        string nl = text.Contains("\r\n") ? "\r\n" : "\n";
        string import = "    from " + package + ".progress import Progress, run_timed";
        var prior = Regex.Matches(text, @"(?m)^    from owac_join_[0-9a-f]{16}\.progress import Progress, run_timed(?=\r?$)");
        if (prior.Count == 1) return ReplaceOnce(text, prior[0].Value, import);
        string prepare = "    from core import write_ass" + nl;
        text = ReplaceOnce(text, prepare, prepare + import + nl +
            "    total_seconds = (plan[-1]['end'] + tail_padding_frames) / float(Fraction(meta['fps']))" + nl);
        const string run = "            run(args,stop,cwd=work)";
        text = ReplaceOnce(text, run + nl + "            parts.append(part)",
            "            run_timed(args,stop,work,log,'자막 렌더링',total_seconds,offset,length)" + nl + "            parts.append(part)");
        text = ReplaceOnce(text, run + nl + "            parts.append(pad)",
            "            run_timed(args,stop,work,log,'끝 구간 렌더링',total_seconds,total_seconds-pad_seconds,pad_seconds)" + nl + "            parts.append(pad)");
        text = ReplaceOnce(text, "        run([binary('ffmpeg'),'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',listing.name,",
            "        run_timed([binary('ffmpeg'),'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',listing.name,");
        string last = "str(pending.resolve())],stop,cwd=work)" + nl + "        actual=probe(pending,stop);";
        return ReplaceOnce(text, last, "str(pending.resolve())],stop,work,log,'최종 MP4 저장',total_seconds)" + nl +
            "        if hasattr(log,'progress'): log.progress(Progress('출력 길이 확인'))" + nl + "        actual=probe(pending,stop);");
    }

    static void InstallPackage(string dir, Dictionary<string,byte[]> files) {
        if (Directory.Exists(dir)) {
            foreach (var file in files)
                if (!File.Exists(Path.Combine(dir,file.Key)) ||
                    !File.ReadAllBytes(Path.Combine(dir,file.Key)).SequenceEqual(file.Value))
                    throw new IOException("기능 파일의 내용이 다릅니다. 기존 설치본은 그대로 두었습니다.");
            return;
        }
        string staging = dir + ".new-" + Guid.NewGuid().ToString("N");
        Directory.CreateDirectory(staging);
        try {
            foreach (var file in files) File.WriteAllBytes(Path.Combine(staging,file.Key),file.Value);
            Directory.Move(staging, dir);
        } finally {
            if (Directory.Exists(staging)) Directory.Delete(staging, true);
        }
    }

    static void Apply(string dir) {
        var files = Parts.ToDictionary(f => f, Resource);
        files.Add("__init__.py", new byte[0]);
        string version = String.Join(" ", Parts.Select(p => Digest(files[p])));
        string package = "owac_join_" + Digest(Utf8.GetBytes(version)).Substring(0,16);
        string app = Path.Combine(dir,"app.py"), media = Path.Combine(dir,"media.py");
        byte[] appBefore = File.ReadAllBytes(app), mediaBefore = File.ReadAllBytes(media);
        byte[] appAfter = Utf8.GetBytes(Patch(Utf8.GetString(appBefore), package));
        byte[] mediaAfter = Utf8.GetBytes(PatchMedia(Utf8.GetString(mediaBefore), package));
        InstallPackage(Path.Combine(dir,package),files);
        string mediaBackup = ReplaceFile(media, mediaBefore, mediaAfter);
        try {
            ReplaceFile(app, appBefore, appAfter);
        } catch {
            if (mediaBackup != null && File.ReadAllBytes(media).SequenceEqual(mediaAfter))
                File.Replace(mediaBackup, media, null);
            throw;
        }
    }

    static string ReplaceFile(string path, byte[] previous, byte[] next) {
        if (previous.SequenceEqual(next)) return null;
        string suffix = Guid.NewGuid().ToString("N");
        string pending = path + ".update-" + suffix;
        string backup = path + ".before-clip-join-" + suffix + ".bak";
        try {
            File.WriteAllBytes(pending,next);
            if (!File.ReadAllBytes(path).SequenceEqual(previous))
                throw new IOException("설치 중 편집기 파일이 바뀌었습니다. 업데이트를 다시 실행해 주세요.");
            File.Replace(pending, path, backup);
            return backup;
        } finally {
            if (File.Exists(pending)) File.Delete(pending);
        }
    }

    [STAThread]
    static int Main(string[] args) {
        bool quiet = args.Length == 2 && args[0] == "--apply";
        Application.EnableVisualStyles();
        try {
            if (args.Length != 0 && !quiet) throw new ArgumentException("지원하지 않는 인수입니다.");
            string folder = quiet ? AppDirectory(args[1]) : FindApp();
            if (folder == null) {
                if (quiet) throw new DirectoryNotFoundException("OW AutoCut 설치 폴더를 찾지 못했습니다.");
                return 0;
            }
            using (var mutex = new Mutex(false, @"Local\OWAutoCutClipJoinUpdate")) {
                try {
                    if (!mutex.WaitOne(30000)) throw new IOException("다른 업데이트가 진행 중입니다.");
                } catch (AbandonedMutexException) {}
                try { Apply(folder); } finally { mutex.ReleaseMutex(); }
            }
            if (!quiet) MessageBox.Show("작업 진행률 업데이트를 적용했습니다.\n\n진행 중인 출력이 끝나면 기존 OW AutoCut을 다시 열어 주세요.",
                "OW AutoCut 업데이트 완료", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 0;
        } catch (Exception exc) {
            if (quiet) Console.Error.WriteLine(exc.Message);
            else MessageBox.Show(exc.Message, "OW AutoCut 업데이트", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
