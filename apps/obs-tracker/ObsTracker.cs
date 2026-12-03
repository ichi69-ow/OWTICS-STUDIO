using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Drawing;
using System.Diagnostics;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class TrackerMain {
 [STAThread] static void Main(string[] args) {
  string folder=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),"ShortsObsTracker","bridge");
  Directory.CreateDirectory(folder);
  if(args.Contains("--self-test")){ TrackerTests.Run();return; }
  Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);Application.Run(new TrackerForm(folder));
 }
}
internal sealed class ObsState {
 public bool Connected;public string Code="offline";public string Text="OBS 연결 대기";
 public static ObsState Read(string folder,DateTime utcNow){
  var result=new ObsState();string path=Path.Combine(folder,"heartbeat.txt");
  try {string[] parts=File.ReadAllText(path).Trim().Split(' ');long seconds;if(parts.Length!=2||!Int64.TryParse(parts[0],out seconds))return result;
   DateTime at=new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc).AddSeconds(seconds);double age=(utcNow-at).TotalSeconds;
   if(age< -5||age>10)return result;
   var names=new Dictionary<string,string>{{"idle","OBS 연결 · 대기 중"},{"live","방송 중"},{"rec","녹화 중"},{"both","방송 · 녹화 중"},{"paused","녹화 일시정지"}};
   if(!names.ContainsKey(parts[1]))return result;result.Connected=true;result.Code=parts[1];result.Text=names[result.Code];
  }catch(IOException){}catch(UnauthorizedAccessException){}return result;
 }
}
internal sealed class TrackerForm:Form {
 readonly string folder; readonly Label state=new Label(),detail=new Label(),file=new Label();readonly ListBox events=new ListBox();readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
 string lastEvent="",lastPath=""; readonly Color fg=Color.FromArgb(229,239,234), bg=Color.FromArgb(20,28,27);
 public TrackerForm(string path){
  folder=path;Text="OBS 트래커 Lite";Size=new Size(500,560);MinimumSize=new Size(450,500);StartPosition=FormStartPosition.CenterScreen;BackColor=bg;ForeColor=fg;Font=new Font("Malgun Gothic",10);AutoScaleMode=AutoScaleMode.Dpi;
  var layout=new TableLayoutPanel {Dock=DockStyle.Fill,Padding=new Padding(20),ColumnCount=1,RowCount=10};Controls.Add(layout);
  layout.RowStyles.Add(new RowStyle(SizeType.Absolute,44));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,42));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,40));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,32));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,65));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,42));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,30));layout.RowStyles.Add(new RowStyle(SizeType.Percent,100));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,42));layout.RowStyles.Add(new RowStyle(SizeType.Absolute,30));
  layout.Controls.Add(new Label {Text="OBS 트래커 Lite",Font=new Font(Font.FontFamily,19,FontStyle.Bold),Dock=DockStyle.Fill},0,0);
  state.Font=new Font(Font.FontFamily,15,FontStyle.Bold);state.Dock=DockStyle.Fill;layout.Controls.Add(state,0,1);detail.Dock=DockStyle.Fill;detail.ForeColor=Color.Silver;layout.Controls.Add(detail,0,2);
  layout.Controls.Add(new Label {Text="마지막 녹화 파일",Dock=DockStyle.Fill},0,3);file.Dock=DockStyle.Fill;file.AutoEllipsis=true;layout.Controls.Add(file,0,4);
  var buttons=new FlowLayoutPanel {Dock=DockStyle.Fill};buttons.Controls.Add(Button("녹화 폴더 열기",OpenRecordingFolder));buttons.Controls.Add(Button("OBS 연결 방법",ShowHelp));layout.Controls.Add(buttons,0,5);
  layout.Controls.Add(new Label {Text="최근 방송 · 녹화 기록",Dock=DockStyle.Fill},0,6);events.Dock=DockStyle.Fill;events.BackColor=Color.FromArgb(31,43,39);events.ForeColor=fg;events.BorderStyle=BorderStyle.None;layout.Controls.Add(events,0,7);
  var bottom=new FlowLayoutPanel {Dock=DockStyle.Fill};bottom.Controls.Add(Button("기록 폴더 열기",()=>Open(folder)));bottom.Controls.Add(Button("항상 위",()=>{TopMost=!TopMost;}));layout.Controls.Add(bottom,0,8);
  layout.Controls.Add(new Label {Text="이 PC에서만 추적 · 분석/업로드/브라우저 실행 없음",ForeColor=Color.Silver,Dock=DockStyle.Fill,Font=new Font(Font.FontFamily,8)},0,9);
  timer.Interval=2000;timer.Tick+=(s,e)=>RefreshState();RefreshState();timer.Start();FormClosed+=(s,e)=>timer.Dispose();
 }
 Button Button(string text,Action action){var b=new Button{Text=text,AutoSize=true,FlatStyle=FlatStyle.Flat,BackColor=Color.FromArgb(45,65,55),ForeColor=fg};b.Click+=(s,e)=>action();return b;}
 void RefreshState(){
  var status=ObsState.Read(folder,DateTime.UtcNow);state.Text=status.Text;state.ForeColor=status.Connected?Color.FromArgb(182,242,205):Color.FromArgb(244,203,126);detail.Text=status.Connected?"2초 간격으로 상태 확인 중":"OBS 실행 후 추적 스크립트를 불러오세요.";
  try{var p=Path.Combine(folder,"last_recording.txt");if(File.Exists(p))lastPath=File.ReadAllText(p,Encoding.UTF8).Trim();file.Text=String.IsNullOrWhiteSpace(lastPath)?"아직 기록된 녹화 파일이 없습니다.":lastPath;
   var log=Path.Combine(folder,"events.jsonl");if(File.Exists(log)){var tail=ReadTail(log);if(tail!=lastEvent){lastEvent=tail;events.Items.Clear();var json=new JavaScriptSerializer();foreach(var line in tail.Split('\n').Reverse().Take(50)){try{var item=json.Deserialize<Dictionary<string,object>>(line);var utc=new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc).AddSeconds(Convert.ToDouble(item["time"]));events.Items.Add(utc.ToLocalTime().ToString("MM-dd HH:mm:ss")+" · "+Convert.ToString(item["event"]));}catch{}}}}}
  catch(IOException){}catch(UnauthorizedAccessException){}
 }
 static string ReadTail(string path){using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite)){long start=Math.Max(0,f.Length-32768);f.Position=start;using(var reader=new StreamReader(f,Encoding.UTF8)){var text=reader.ReadToEnd();if(start>0){int nl=text.IndexOf('\n');if(nl>=0)text=text.Substring(nl+1);}return text;}}}
 void ShowHelp(){string script=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"obs_tracker_lite.lua");MessageBox.Show(this,"1. OBS에서 도구 → 스크립트를 엽니다.\n2. + 버튼으로 다음 파일을 추가합니다.\n\n"+script+"\n\n연결 후 방송·녹화 상태만 추적합니다. 기존 Short Studio 자동 녹화 스크립트와 별도로 사용할 수 있습니다.","OBS 연결 방법",MessageBoxButtons.OK,MessageBoxIcon.Information);}
 void OpenRecordingFolder(){if(!String.IsNullOrEmpty(lastPath)&&Directory.Exists(Path.GetDirectoryName(lastPath)))Open(Path.GetDirectoryName(lastPath));else MessageBox.Show(this,"녹화가 끝나면 OBS가 파일 위치를 알려줍니다.","녹화 폴더");}
 static void Open(string path){Process.Start(new ProcessStartInfo(path){UseShellExecute=true});}
}
internal static class TrackerTests {
 public static void Run(){string temp=Path.Combine(Path.GetTempPath(),"ObsTrackerTest_"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(temp);try{DateTime now=DateTime.UtcNow;long seconds=(long)(now-new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc)).TotalSeconds;foreach(string code in new[]{"idle","live","rec","both","paused"}){File.WriteAllText(Path.Combine(temp,"heartbeat.txt"),seconds+" "+code);if(!ObsState.Read(temp,now).Connected)throw new Exception("state "+code);}File.WriteAllText(Path.Combine(temp,"heartbeat.txt"),(seconds-20)+" rec");if(ObsState.Read(temp,now).Connected)throw new Exception("stale heartbeat");File.WriteAllText(Path.Combine(temp,"heartbeat.txt"),"broken");if(ObsState.Read(temp,now).Connected)throw new Exception("malformed heartbeat");File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"selftest-result.txt"),"PASS: idle/live/rec/both/paused, stale and malformed heartbeats",Encoding.UTF8);}finally{if(Path.GetFullPath(temp).StartsWith(Path.GetFullPath(Path.GetTempPath()),StringComparison.OrdinalIgnoreCase))Directory.Delete(temp,true);}}
}
