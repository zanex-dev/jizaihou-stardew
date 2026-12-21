param([Parameter(Mandatory)] [string]$Game)
$ErrorActionPreference = 'Stop'
# 只读检查本机布局入口与编译结果，不加载游戏或其它模组。
Add-Type -Path (Join-Path $Game 'smapi-internal\Mono.Cecil.dll')
$gameModule = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $Game 'Stardew Valley.dll'))
$viewModule = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $PSScriptRoot 'HostView.dll'))
try {
    $allowed = @('StardewModdingAPI','SMAPI.Toolkit.CoreInterfaces','Stardew Valley','StardewValley.GameData',
        'MonoGame.Framework','xTile','0Harmony','netstandard','mscorlib')
    foreach ($reference in $viewModule.AssemblyReferences) {
        if ($reference.Name -notlike 'System.*' -and $reference.Name -notin $allowed) {
            throw "Unexpected HostView assembly reference: $($reference.Name)"
        }
    }
    $manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'manifest.json') -Encoding UTF8 -Raw | ConvertFrom-Json
    if ($manifest.Dependencies.Count -ne 1 -or $manifest.Dependencies[0].UniqueID -ne 'ZanexDev.StardewBridge' -or
        $manifest.Dependencies[0].IsRequired -ne $false) { throw 'Expected only the optional local seat API' }
    $api = $viewModule.GetType('StardewTrio.HostView.ISeatApi')
    if (!$api.IsPublic -or !$api.IsInterface) { throw 'SMAPI requires a public, top-level interface' }
    $crew = $viewModule.GetType('StardewTrio.HostView.ICrewApi')
    $status = $viewModule.GetType('StardewTrio.HostView.ICrewStatusApi')
    if (!$status.IsPublic -or !$status.IsInterface -or $status.Methods.Count -ne 1 -or
        $status.Methods[0].FullName -ne 'System.String[] StardewTrio.HostView.ICrewStatusApi::GetAssistantStatus(System.Int32,System.Int64,System.Boolean)') {
        throw 'Expected optional live crew status API'
    }
    if (!$crew.IsPublic -or !$crew.IsInterface -or $api.Methods.Count -ne 1 -or
        $crew.Methods.Count -ne 2) { throw 'Crew notes require a separate optional SMAPI interface' }
    $resize = $gameModule.GetType('StardewValley.Game1').Methods | Where-Object Name -eq 'SetWindowSize'
    $reads = @($resize.Body.Instructions | Where-Object { $_.Operand -like '*List*<Microsoft.Xna.Framework.Vector4>::get_Item*' })
    if ($reads.Count -ne 1) { throw 'Unexpected native screen layout' }
    $entry = $viewModule.GetType('StardewTrio.HostView.ModEntry')
    $methods = @($entry.Methods) + @($entry.NestedTypes | ForEach-Object { $_.Methods })
    $calls = $methods | ForEach-Object { $_.Body.Instructions | ForEach-Object { $_.ToString() } }
    foreach ($name in 'add_GameLaunched','::GetApi<','::GetAssistantId(', 'add_RenderedHud','add_ButtonPressed',
                     '::GetAssistantActivity(', '::GetAssistantStatus(', '::GetCrewNote(', '::Suppress(', '::OnWindowSizeChange(', '::WriteConfig<') {
        if (!($calls | Select-String -SimpleMatch $name)) { throw "Missing HostView hook: $name" }
    }
} finally {
    $gameModule.Dispose()
    $viewModule.Dispose()
}

# 在内存中运行真实入口、鼠标/键盘事件和 Harmony 回调。窗口和渲染用替身。
$fixture = @'
namespace HarmonyLib {
    public class Harmony(string id) { public string Id=id; public void Patch(object method, HarmonyMethod transpiler=null,
        HarmonyMethod prefix=null, HarmonyMethod postfix=null) {} }
    public class HarmonyMethod { public HarmonyMethod(Type t,string name) {} }
    public static class AccessTools {
        public static object Method(Type t,string name)=>name;
        public static object PropertyGetter(Type t,string name)=>name;
    }
    public class CodeInstruction {
        public CodeInstruction(OpCode op){}
        public static CodeInstruction Call(Type t,string name)=>new(OpCodes.Call);
        public bool Calls(object method)=>true;
    }
}
namespace Microsoft.Xna.Framework {
    public record struct Rectangle(int X,int Y,int Width,int Height){
        public void Inflate(int x,int y){}
        public bool Contains(Vector2 p)=>p.X>=X && p.Y>=Y && p.X<X+Width && p.Y<Y+Height;
    }
    public record struct Vector4(float X,float Y,float Z,float W);
    public record struct Vector2(float X,float Y){ public Vector2 ToPoint()=>this; }
    public record struct Color(int R,int G,int B){public static Color White=>new(255,255,255);}
}
namespace Microsoft.Xna.Framework.Graphics {
    public class SpriteBatch {
        public string Text;
        public List<(string Text,Vector2 At)> Lines=new();
        public void Draw(object texture,Rectangle rect,Color ink){}
        public void DrawString(object font,string text,Vector2 pos,Color ink){Text=text; Lines.Add((text,pos));}
    }
}
namespace StardewValley.Audio { public static class SoundsHelper { public static bool ShouldPlayLocal()=>true; } }
namespace StardewValley.Menus {
    public static class IClickableMenu {
        public static Rectangle Button;
        public static List<Rectangle> Boxes=new();
        public static void drawTextureBox(SpriteBatch b,object t,Rectangle src,int x,int y,int w,int h,Color c,float s,bool sh)
            { Button=new(x,y,w,h); Boxes.Add(Button); }
    }
    public class Toolbar {public int yPositionOnScreen=12,height=88;}
}
namespace StardewValley {
    public static class LocalizedContentManager {
        public enum LanguageCode { zh, en, fr }
        public static LanguageCode CurrentLanguageCode=LanguageCode.zh;
    }
    public class Options {
        public const float maxZoom=2,minZoom=0.75f,maxUIZoom=2,minUIZoom=0.75f;
        public float localCoopBaseZoomLevel=1,baseZoomLevel=1,singlePlayerBaseZoomLevel=1;
        public float baseUIScale=1,localCoopDesiredUIScale=1,singlePlayerDesiredUIScale=1,zoomLevel=1,uiScale=1;
    }
    public static class Utility { public static Vector2 ModifyCoordinatesForUIScale(Vector2 v)=>new(v.X/2,v.Y/2); }
    public class GameRunner {
        public static GameRunner instance=new();
        public List<Game1> gameInstances=new(),gameInstancesToRemove=new();
        public bool Pending;
        public bool WasWindowSizeChanged()=>Pending;
        public void OnWindowSizeChange(object s,EventArgs a)=>Pending=true;
    }
    public class Farmer {
        public long UniqueMultiplayerID;
        public string Name;
        public bool IsLocalPlayer=true;
    }
    public class Game1 {
        public static class Date { public static int TotalDays=40; }
        public int instanceIndex, instanceId;
        public Farmer Actor;
        public bool Ready=true, Online=true;
        public static object serverHost=new();
        public static Farmer player=>game1?.Actor;
        public static Farmer MasterPlayer=>GameRunner.instance.gameInstances[0].Actor;
        public static Farmer GetPlayer(long id,bool online)=>GameRunner.instance.gameInstances.Find(
            screen=>screen.Actor?.UniqueMultiplayerID==id && (!online || screen.Online))?.Actor;
        public float zoomModifier=0.5f;
        public Rectangle localMultiplayerWindow;
        public static class defaultDeviceViewport { public static Rectangle Bounds=new(0,0,1920,1080); }
        public class FakeFont {public Vector2 MeasureString(string s)=>new(s.Sum(c=>c>=128?19:10),24);}
        public static FakeFont smallFont=new();
        public static Game1 game1;
        public static Options options=new();
        public Options instanceOptions=new();
        public class Surface {public int Width=1920,Height=1080; public bool IsContentLost;}
        public Surface screen=new();
        public static Surface uiViewport=new();
        public static object activeClickableMenu,currentMinigame,mouseCursors,staminaRect;
        public static bool IsChatting,IsHudDrawn=true;
        public static bool IsFading()=>false;
        public static List<object> onScreenMenus=new();
        public void SetWindowSize(){}
        public void DrawSplitScreenWindow(){}
    }
}
namespace StardewModdingAPI {
    public enum SButton { F2,F3,F8,J,X,ControllerX,MouseLeft,LeftControl,RightControl }
    public enum LogLevel { Warn,Info }
    public class IMonitor {
        public void Log(string text,LogLevel level){}
        public void LogOnce(string text,LogLevel level){}
    }
    public static class Context {
        public static int ScreenId=>Game1.game1.instanceId;
        public static bool IsMainPlayer=>ScreenId==0 && LocalHost;
        public static bool IsWorldReady=>Game1.game1.Ready;
        public static bool IsSplitScreen=>GameRunner.instance.gameInstances.Count>1;
        public static bool IsPlayerFree=true, LocalHost=true;
    }
    public class SeatApi : StardewTrio.HostView.ISeatApi {
        public Dictionary<int,long> Bound=new();
        public bool Failed;
        public long? GetAssistantId(int screen) {
            if(Failed) throw new InvalidOperationException("unavailable");
            return Bound.TryGetValue(screen,out var farmer) ? farmer : null;
        }
    }
    public class CrewApi : StardewTrio.HostView.ICrewApi {
        public int Reads,Failures;
        public List<(int screen,long id)> Observed=new();
        public bool Fail;
        public string Note;
        public string GetAssistantActivity(int screen,long farmerId,bool chinese) {
            if (Fail) { Failures++; throw new InvalidOperationException("temporary"); }
            Reads++;
            Observed.Add((screen,farmerId));
            return screen==11 ? null : chinese ? "农场 · 正在浇水" : "Farm - Watering";
        }
        public string GetCrewNote(bool chinese) => Note;
    }
    public class JournalApi : StardewTrio.HostView.ICrewJournalApi {
        public int Reads;
        public string[] Entries=Array.Empty<string>();
        public string[] GetFarmJournal(){ Reads++; return Entries; }
    }
    public class StatusApi : StardewTrio.HostView.ICrewStatusApi {
        public int Reads;
        public string[] First={"p2","water","浇水","浇水 · 农场"};
        public string[] GetAssistantStatus(int screen,long farmerId,bool chinese) {
            Reads++;
            if (screen==7 && farmerId==202) return chinese ? First : new[]{"p2","water","Water","Watering at the farm"};
            if (screen==2 && farmerId==-9007199254740993) return new[]{"p3","help","赶来","正赶往求助点"};
            return screen==11 && farmerId==404 ? new[]{"p4","fish","钓鱼","钓鱼 · 海滩"} : null;
        }
    }
    public abstract class Mod {
        public IMonitor Monitor=new();
        public IModHelper Helper=new();
        public Mod ModManifest=>this;
        public string UniqueID=>"test";
        public abstract void Entry(IModHelper helper);
    }
    public class IModHelper {
        public IModHelper Events=>this;
        public IModHelper Display=>this;
        public IModHelper Input=>this;
        public IModHelper GameLoop=>this;
        public IModHelper ConsoleCommands=>this;
        public IModHelper ModRegistry=>this;
        public SeatApi Api=new();
        public CrewApi Crew=new();
        public StatusApi Live;
        public JournalApi Journal;
        public uint Ticks;
        public bool RejectExtension;
        public bool Launched;
        public T GetApi<T>(string id) where T:class {
            if (!Launched || id!="ZanexDev.StardewBridge") throw new Exception("early or incorrect API lookup");
            if (typeof(T)==typeof(StardewTrio.HostView.ICrewApi)){
                if (RejectExtension) throw new InvalidOperationException("old bridge");
                return Crew as T;
            }
            if (typeof(T)==typeof(StardewTrio.HostView.ICrewStatusApi)) return Live as T;
            if (typeof(T)==typeof(StardewTrio.HostView.ICrewJournalApi)) return Journal as T;
            return Api as T;
        }
        public void Launch(){Launched=true; GameLaunched(null,this);}
        public Action<object,IModHelper> GameLaunched,UpdateTicked,ReturnedToTitle,RenderedHud,ButtonPressed;
        public Action<string,string[]> Command;
        public void Add(string name,string desc,Action<string,string[]> action)=>Command=action;
        public SpriteBatch SpriteBatch=new();
        public bool Ctrl, Suppressed;
        public SButton Button;
        public bool IsSuppressed()=>Suppressed;
        public bool IsDown(SButton b)=>Ctrl;
        public void Suppress(SButton b)=>Suppressed=true;
        public IModHelper Cursor=>this;
        public Vector2 ScreenPixels;
        public IModHelper GetCursorPosition()=>this;
        public int Writes;
        public bool ShowBar=true, Immersive;
        public T ReadConfig<T>() where T:new(){
            var value = new T();
            if(value is StardewTrio.HostView.ModEntry.ViewConfig view) {
                view.ShowCrewBar=ShowBar;
                view.Immersive=Immersive;
            }
            return value;
        }
        public void WriteConfig<T>(T value) {
            if(value is StardewTrio.HostView.ModEntry.ViewConfig view){
                Immersive=view.Immersive;
                ShowBar=view.ShowCrewBar;
            }
            Writes++;
        }
        public void Press(SButton b,bool ctrl=false){Button=b; Ctrl=ctrl; Suppressed=false; ButtonPressed(null,this);}
    }
}
'@
$tests = @'
namespace StardewTrio.HostView {
    public static class Cases {
        static int checks;
        static void Check(bool truth,string name) { if(!truth) throw new Exception(name); checks++; }
        static object Call(string method,params object[] args) =>
            typeof(ModEntry).GetMethod(method,System.Reflection.BindingFlags.NonPublic|
                System.Reflection.BindingFlags.Static).Invoke(null,args);
        public static int Run() {
            var mod=new ModEntry();
            var h=mod.Helper;
            var runner=GameRunner.instance;
            var screens=runner.gameInstances;
            int count=0;
            long[] ids={101,202,-9007199254740993,404};
            int[] screenIds={0,7,2,11};
            void Prepare(int n) {
                count=n;
                screens.Clear();
                h.Api.Bound.Clear();
                for(int i=0;i<n;i++) {
                    screens.Add(new() {instanceIndex=i,instanceId=screenIds[i],Actor=new() {UniqueMultiplayerID=ids[i],Name="Farmer"+i}});
                    if(i>0) h.Api.Bound[screenIds[i]]=ids[i];
                }
                Game1.game1=screens[0];
                runner.Pending=true;
            }
            mod.Entry(h);
            Call("AdjustLayout",new List<CodeInstruction>{new(OpCodes.Call)});
            void Frame() {
                h.Ticks++;
                foreach (var g in screens) {
                    Game1.game1=g;
                    h.UpdateTicked(null,h);
                }
                if(runner.Pending) {
                    foreach (var g in screens) {
                        Game1.game1=g;
                        g.zoomModifier=0.5f;
                        var region=(Vector4)Call("HostRegion",new Vector4(0,0,0.5f,0.5f),g);
                        var area=Game1.defaultDeviceViewport.Bounds;
                        g.localMultiplayerWindow=new(0,0,(int)(region.Z*area.Width),(int)(region.W*area.Height));
                    }
                    runner.Pending=false;
                }
                Game1.game1=screens[0];
                h.SpriteBatch.Text=null;
                h.SpriteBatch.Lines.Clear();
                IClickableMenu.Boxes.Clear();
                h.RenderedHud(null,h);
            }
            void Verify(bool single) {
                Check(screens.Count==count,"screen count changed");
                var area=Game1.defaultDeviceViewport.Bounds;
                for(int i=0;i<screens.Count;i++) {
                    var g=screens[i];
                    Game1.game1=screens[^1]; // 原版合成时当前实例可能停留在最后一屏。
                    int divisor=single && i==0 ? 1:2;
                    Check(g.localMultiplayerWindow.Width==area.Width/divisor &&
                        g.localMultiplayerWindow.Height==area.Height/divisor,"screen size");
                    Check(g.zoomModifier==(single?1f:0.5f),"native zoom");
                    Check((bool)Call("ShowHost",g)==(!single||i==0),"blit filter");
                    Game1.game1=g;
                    object[] sound={true}; Call("UseHostListener",sound);
                    Check((bool)sound[0]==(!single||i==0),"sound listener");
                    object[] silent={false}; Call("UseHostListener",silent);
                    Check(!(bool)silent[0],"forced sound");
                }
                Game1.game1=screens[0];
            }
            Prepare(2); Frame(); Verify(false);
            Check(h.SpriteBatch.Text==null,"no API before launch");
            h.Launch();
            for(int n=2;n<=4;n++) {
                Prepare(n);
                Frame(); Verify(true);
                Check(h.SpriteBatch.Text=="显示分屏","default action");
                var r=IClickableMenu.Button;
                h.ScreenPixels=new((r.X+5)*2,(r.Y+5)*2);
                h.Press(SButton.MouseLeft); Check(h.Suppressed && runner.Pending,"click consumed");
                Frame(); Verify(false);
                Check(h.SpriteBatch.Text=="只看房主","opposite action");
                h.Press(SButton.F2); Check(!h.Suppressed && !runner.Pending,"bare key");
                h.Press(SButton.F2,true); Check(h.Suppressed,"control shortcut");
                Frame(); Verify(true);
            }
            Check(h.Writes==6,"preference saved once per switch");
            bool Has(string value)=>h.SpriteBatch.Lines.Any(x=>x.Text==value);
            void Frames(int n){for(int j=0;j<n;j++) Frame();}
            void Contained(){
                var box=IClickableMenu.Boxes[1];
                var btn=IClickableMenu.Boxes[0];
                Check(box.X>=0 && box.X+box.Width<=Game1.uiViewport.Width-340 &&
                    box.Y>=btn.Y+btn.Height && box.Y+box.Height<=Game1.uiViewport.Height-96,"crew clears chrome");
                Check(h.SpriteBatch.Lines.Where(x=>x.At.Y>=box.Y).All(x=>x.At.X>=box.X &&
                    x.At.X+Game1.smallFont.MeasureString(x.Text).X<=box.X+box.Width &&
                    x.At.Y+24<=box.Y+box.Height),"crew text clipped to card");
            }
            h.ScreenPixels=new(0,0);
            Frame();
            Check(h.Crew.Reads==0,"hidden panel makes no status queries");
            var toggle=IClickableMenu.Button;
            h.ScreenPixels=new((toggle.X+5)*2,(toggle.Y+5)*2);
            Frame();
            Check(!Has("队友近况"),"brief mouse pass");
            h.Crew.Note="两人在森林会合。";
            Frames(22);
            Check(Has("队友近况") && Has("Farmer1") && Has("Farmer2") && !Has("Farmer3") &&
                Has("农场 · 正在浇水") && Has(h.Crew.Note),"hover shows named helpers with valid data");
            Check(h.Crew.Observed.Contains((7,202L)) && h.Crew.Observed.Contains((2,ids[2])) &&
                h.Crew.Observed.Contains((11,404L)) && !h.Crew.Observed.Any(x=>x.screen==0),"screen identity pairing");
            Contained();
            int reads=h.Crew.Reads;
            Frames(5);
            Check(h.Crew.Reads-reads<=3,"no frame by frame status polling");
            var card=IClickableMenu.Boxes[1];
            h.ScreenPixels=new((card.X+20)*2,(card.Y+20)*2);
            h.Press(SButton.MouseLeft); Check(!h.Suppressed && !runner.Pending,"card passes mouse clicks through");
            Frame(); Check(!Has("队友近况"),"leave hover");
            h.Press(SButton.F3); Check(!h.Suppressed,"bare F3 untouched");
            h.Press(SButton.F3,true);
            Check(h.Suppressed && !runner.Pending && h.Writes==6,"pin session only");
            Frame(); Check(Has("队友近况"),"pin away from button");
            Game1.IsChatting=true; Frame(); h.Press(SButton.F3,true);
            Check(!h.Suppressed && h.SpriteBatch.Lines.Count==0,"pinned card yields to chat");
            Game1.IsChatting=false; Game1.currentMinigame=new(); Frame();
            Check(h.SpriteBatch.Lines.Count==0,"minigame");
            Game1.currentMinigame=null;
            Game1.IsHudDrawn=false; h.Press(SButton.F3,true); Frame();
            Check(!h.Suppressed && h.SpriteBatch.Lines.Count==0,"pin leaves hidden HUD alone");
            Game1.IsHudDrawn=true;
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.fr;
            h.Crew.Note="The farmhands have reached the edge of the forest and are going home.";
            screens[1].Actor.Name=new string('W',128);
            Frame();
            Check(Has("Farmhands") && Has("Split screen") && Has("Farm - Watering") &&
                !Has(screens[1].Actor.Name) && h.SpriteBatch.Lines.Any(l=>l.Text.StartsWith("WW")) &&
                h.SpriteBatch.Lines.Any(l=>l.Text.EndsWith("going home.")),"English fallback, wrapping and clipping");
            Contained();
            Game1.uiViewport.Width=640; Game1.uiViewport.Height=360; Frame();
            Check(!Has("Farmhands"),"small viewport collapses card");
            Game1.uiViewport.Width=1920; Game1.uiViewport.Height=1080; Frame();
            var toolbar = new Toolbar { yPositionOnScreen=12, height=100 };
            Game1.onScreenMenus.Add(toolbar); Frame(); Contained();
            Check(IClickableMenu.Boxes[0].Y>112,"crew below upper toolbar"); Game1.onScreenMenus.Clear();
            Game1.onScreenMenus.Add(new Toolbar{yPositionOnScreen=112,height=208}); Frame(); Contained();
            Check(IClickableMenu.Boxes[0].Y is >=112 and <=128,"toolbar y is the layout baseline");
            Game1.onScreenMenus.Clear();
            Game1.uiViewport.Width=960; Game1.uiViewport.Height=540;
            Game1.onScreenMenus.Add(new Toolbar{yPositionOnScreen=400}); Frame();
            Check(Has("Split screen") && !Has("Farmhands"),"no overlap with lower toolbar");
            Game1.onScreenMenus.Clear();
            Game1.uiViewport.Width=1920; Game1.uiViewport.Height=1080;
            h.Api.Bound.Remove(7); Frame(); Verify(false);
            Check(h.SpriteBatch.Lines.Count==0,"pin clears immediately after revocation");
            h.Api.Bound[7]=202; Frame(); Verify(true);
            h.Crew.Fail=true; Frames(18);
            Check(Has("Split screen") && !Has("Farmhands"),"unavailable activity does not break view");
            Check(h.Crew.Failures<=2,"limit retries for failed status API");
            h.Crew.Fail=false; Frames(18);
            Check(Has("Farmhands"),"activity recovery");
            h.Press(SButton.F3,true); Frame(); Check(!Has("Farmhands"),"unpin");
            h.Press(SButton.F3,true); Frame(); Check(Has("Farmhands"),"pin again");
            h.ReturnedToTitle(null,h); Frame(); Verify(true);
            Check(Has("Split screen") && !Has("Farmhands") && h.Writes==6,"title resets temporary preference");
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.zh;
            Game1.IsHudDrawn=false; h.Press(SButton.MouseLeft);
            Check(!h.Suppressed && !runner.Pending,"hidden HUD cannot swallow clicks"); Game1.IsHudDrawn=true;
            h.ScreenPixels=new(0,0); h.Press(SButton.MouseLeft); Check(!h.Suppressed,"outside click");
            Game1.onScreenMenus.Add(new Toolbar()); Frame();
            Check(IClickableMenu.Button.Y>=110,"toolbar clearance");
            Game1.IsChatting=true; Frame(); h.Press(SButton.F2,true);
            Check(h.SpriteBatch.Text==null && !h.Suppressed,"chat safety"); Game1.IsChatting=false;
            Game1.activeClickableMenu=new(); Frame(); Check(h.SpriteBatch.Text==null,"menus");
            Game1.activeClickableMenu=null;
            Game1.game1=screens[1]; h.Press(SButton.F2,true);
            Check(!h.Suppressed,"no farmhand toggles"); Game1.game1=screens[0];
            // 真实分辨率变化前，不能按旧的全屏尺寸裁掉其他屏。
            Game1.defaultDeviceViewport.Bounds=new(0,0,2560,1440);
            Check((bool)Call("ShowHost",screens[2]),"stale buffer at resize");
            runner.Pending=true; Frame(); Verify(true);
            screens[0].screen.IsContentLost=true;
            Check((bool)Call("ShowHost",screens[1]),"lost host buffer");
            screens[0].screen.IsContentLost=false;
            // 显示期间撤权，立即停止过滤。原生重排不得覆盖真人。
            h.Api.Bound.Remove(7);
            Check((bool)Call("ShowHost",screens[1]),"withdraw between update and blit");
            Frame(); Verify(false);
            Check(h.SpriteBatch.Text==null,"unconfirmed middle screen remains visible");
            h.Press(SButton.F2,true); Check(!h.Suppressed,"unknown seat keeps input");
            h.Api.Bound[7]=202; Frame(); Verify(true);
            h.Api.Bound[11]=202; Frame(); Verify(false);
            h.Api.Bound[11]=101; Frame(); Verify(false);
            h.Api.Bound[11]=0; Frame(); Verify(false);
            h.Api.Bound[11]=404; Frame(); Verify(true);
            screens[3].instanceId=2; Frame(); Verify(false);
            screens[3].instanceId=11; Frame(); Verify(true);
            screens[1].Actor.UniqueMultiplayerID=303; Frame(); Verify(false);
            screens[1].instanceId=15; screens[1].Actor.UniqueMultiplayerID=202;
            Frame(); Verify(false);
            h.Api.Bound.Remove(7); h.Api.Bound[15]=202; Frame(); Verify(true);
            (screens[1],screens[2])=(screens[2],screens[1]);
            screens[1].instanceIndex=1; screens[2].instanceIndex=2;
            runner.Pending=true; Frame(); Verify(true);
            screens[1].Online=false; Game1.game1=screens[^1];
            Check((bool)Call("ShowHost",screens[1]),"peer left while compositor still on a different screen");
            Frame(); Verify(false);
            screens[1].Online=true; Frame(); Verify(true);
            runner.gameInstancesToRemove.Add(screens[1]); Frame(); Verify(false);
            runner.gameInstancesToRemove.Clear(); Frame(); Verify(true);
            screens[2].Ready=false; Frame(); Verify(false);
            screens[2].Ready=true; Frame(); Verify(true);
            screens[1].Actor.IsLocalPlayer=false; Frame(); Verify(false);
            screens[1].Actor.IsLocalPlayer=true; Frame(); Verify(true);
            Context.LocalHost=false; Frame(); Verify(false);
            Context.LocalHost=true; Frame(); Verify(true);
            h.Api.Failed=true; Frame(); Verify(false);
            h.Api.Failed=false; Frame(); Verify(true);
            Check(h.Writes==6,"safety fallback must not change the host preference");
            h.Command("hostview",new[]{"split"}); Frame(); Verify(false);
            h.Command("hostview",new[]{"host"}); Frame(); Verify(true);
            h.Command("hostview",new[]{"toggle"}); Frame(); Verify(false);
            h.ReturnedToTitle(null,h); runner.Pending=true; Frame(); Verify(false);
            h.Command("hostview",new[]{"host"}); Frame(); Verify(true);
            h.ReturnedToTitle(null,h);
            Check((bool)Call("ShowHost",screens[1]),"title restores rendering");
            var missing=new ModEntry(); h=missing.Helper; h.Api=null; missing.Entry(h); h.Launch();
            runner.Pending=true; Frame(); Verify(false);
            Check(h.SpriteBatch.Text==null,"missing bridge leaves native layout");
            var old=new ModEntry(); h=old.Helper; h.RejectExtension=true; old.Entry(h); h.Launch();
            Prepare(2); Frame(); Verify(true);
            h.Press(SButton.F3,true); Check(!h.Suppressed && h.Writes==0,"old bridge ignores pin");
            h.Press(SButton.F8,true); Check(!h.Suppressed && h.Writes==0,"old bridge keeps split control");
            h.Press(SButton.F2,true); Frame(); Verify(false);
            Check(Has("只看房主"),"old seat API retains split control");
            var modern=new ModEntry(); h=modern.Helper; h.Live=new(); modern.Entry(h); h.Launch();
            Prepare(4); Frame(); Verify(true);
            Check(Has("队友") && Has("显示分屏") && Has("浇水") && Has("赶来") && Has("钓鱼") &&
                !Has("队友近况") && h.Crew.Reads==0 && h.Live.Reads==3,"status bar opens collapsed with verified seats");
            var split=IClickableMenu.Boxes[0];
            var strip=IClickableMenu.Boxes[1];
            Check(strip.X>=646 && strip.Y==split.Y && strip.X+strip.Width<split.X,"separate crew hit box");
            Frames(9); Check(h.Live.Reads==3,"cache between polls");
            h.ScreenPixels=new((strip.X+5)*2,(strip.Y+5)*2);
            h.Press(SButton.MouseLeft); Check(h.Suppressed && !runner.Pending && h.Writes==0,"crew click consumed independently");
            Frame();
            Check(Has("队友近况") && Has("P2") && Has("P3") && Has("P4") && Has("Farmer2") && Has("正赶往求助点"),
                "crew details use seat keys, not screen ids");
            h.Press(SButton.MouseLeft); Frame(); Check(!Has("队友近况"),"click again collapses");
            h.ScreenPixels=default;
            h.Live.First=new[]{"p2","empty","缺水","我的水壶空了，还有地没浇完。"};
            Frames(15);
            Check(Has("缺水") && Has("队友近况") && h.SpriteBatch.Lines.Any(p=>p.Text.Contains("我的水壶空了")),
                "new problem briefly opens the card");
            h.Press(SButton.F3,true); Frames(20);
            Check(!Has("队友近况") && Has("缺水"),"dismissal survives a new poll of the same problem");
            h.Live.First=new[]{"p2","wait","等你","我在门外等你。"};
            Frames(15); Check(Has("等你") && Has("队友近况"),"new warning can open after dismissal");
            Frames(250); Check(Has("等你") && !Has("队友近况"),"same warning times out once");
            h.Live.First=null;
            Frames(15); Check(!Has("等你") && Has("钓鱼"),"cleared signal cannot linger");
            h.Live.First=new[]{"p2","water","浇水","浇水 · 农场"};
            Frames(15);
            h.Press(SButton.F3,true); Frame();
            screens[1].Actor.UniqueMultiplayerID=303; h.Api.Bound[7]=303;
            Frame(); Check(!Has("浇水") && !Has("P2") && Has("P4"),"no stale identity after rebinding");
            screens[1].Actor.UniqueMultiplayerID=202; h.Api.Bound[7]=202;
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.en;
            Frame(); Check(Has("Water") && Has("Watering at the farm"),"language refresh");
            foreach(var viewport in new[]{(1920,1080),(1440,810),(1280,720),(1200,700),(1160,650),(960,540),(800,600),(640,360)}) {
                Game1.uiViewport.Width=viewport.Item1; Game1.uiViewport.Height=viewport.Item2;
                Frame();
                var boxes=IClickableMenu.Boxes;
                Check(boxes.Count>=2 && boxes[1].Height==boxes[0].Height && boxes.All(b=>b.X>=0 && b.Y>=0 && b.X+b.Width<=viewport.Item1-340 &&
                    b.Y+b.Height<=viewport.Item2-96 && (b.X>=646 || b.Y>=190)),"compact bounds "+viewport);
                Check(h.SpriteBatch.Lines.All(t=>boxes.Any(b=>b.X<=t.At.X && b.Y<=t.At.Y &&
                    t.At.X+Game1.smallFont.MeasureString(t.Text).X<=b.X+b.Width && t.At.Y+24<=b.Y+b.Height)),
                    "compact text bounds "+viewport);
                Check(boxes[0].X>=boxes[1].X+boxes[1].Width || boxes[0].Y+boxes[0].Height<=boxes[1].Y,"distinct buttons "+viewport);
            }
            Game1.uiViewport.Width=1920; Game1.uiViewport.Height=1080;
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.zh; Frame();
            h.ScreenPixels=new((strip.X+5)*2,(strip.Y+5)*2); Game1.activeClickableMenu=new(); Frame();
            h.Press(SButton.MouseLeft); Check(!h.Suppressed && h.SpriteBatch.Lines.Count==0,"menu suppresses bar and hit area");
            Game1.activeClickableMenu=null; h.ScreenPixels=default; Frame();
            h.Press(SButton.F3,true); h.Press(SButton.F2,true); Frame(); Verify(false);
            Check(!Has("队友") && Has("只看房主"),"native split keeps bar out of the way");
            h.ReturnedToTitle(null,h);
            var diary=new ModEntry(); h=diary.Helper; h.Live=new(); h.Journal=new();
            diary.Entry(h); h.Launch(); Prepare(4); Frame();
            void Click(string text) {
                var pos=h.SpriteBatch.Lines.First(t=>t.Text==text).At;
                h.ScreenPixels=new((pos.X+2)*2,(pos.Y+2)*2);
                h.Press(SButton.MouseLeft); Check(h.Suppressed,"consumed "+text);
                h.ScreenPixels=default; Frame();
            }
            h.Press(SButton.J); Check(!h.Suppressed && h.Journal.Reads==0,"bare J untouched");
            h.Press(SButton.F3,true); Frame();
            Check(Has("日记 Ctrl+J") && h.Journal.Reads==0,"crew card advertises diary without file read");
            Click("日记 Ctrl+J");
            Check(Has("农场日记") && Has("还没有共同回忆。"),"first opening has a helpful empty state");
            Click("近况"); Check(Has("队友近况"),"return from diary to live crew");
            h.Journal.Entries=new[]{"9 Town p2 p3","8 gate p4 -","7 greet p2 -","6 water p3 -",
                "1 bad p2 -","1 relay p2 p2","0 path p9 -","0 water p2 p3","third-party text"};
            h.Press(SButton.J,true); Frames(32);
            Check(h.Suppressed && h.Journal.Reads==2 && Has("农场日记") && Has("第 10 天") &&
                Has("Farmer1 和 Farmer2") && Has("1 / 2") && !Has("队友近况"),"bound names with one read per opening");
            Click("更早"); Check(Has("第 7 天") && Has("2 / 2") && !Has("第 1 天"),"older page ignores invalid events");
            Click("更近"); Check(Has("第 10 天"),"return to newest");
            h.Press(SButton.F3,true); Frame(); Check(!Has("农场日记") && !Has("队友近况"),"dismiss diary");
            var original=h.Journal.Entries;
            h.Journal.Entries=new[]{"40 picked p2 - 12","39 rainfish p4 - 38","4 welcome p3 p2 0","0 cast p2 -"};
            h.Press(SButton.J,true); Frame();
            Check(Has("第 41 天") && Has("第 13 天咱俩浇的那垄，今天一起收了。") &&
                Has("第 39 天一起钓过，今天又在雨里钓了一竿。") && Has("Farmer2 迎接 Farmer1") &&
                Has("上回见面是第 1 天。今天又挥手打了招呼。"),"later entries show original dates and who welcomed whom");
            Click("更早"); Check(Has("第 1 天") && Has("陪你钓了一竿，回家啦。"),"first cast stays a four-field entry");
            h.Press(SButton.F3,true); Frame();
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.en;
            Frame(); h.Press(SButton.J,true); Frame();
            Check(Has("Day 41") && Has("We picked what we watered on day 13!") &&
                Has("We fished on day 39 and again in the rain.") && Has("Farmer2 greeted Farmer1") &&
                Has("A welcome wave! Last together on day 1."),"English dates and returning friend");
            Click("Older"); Check(Has("Home after a cast with you."),"English cast");
            h.Press(SButton.F3,true); Frame();
            h.Journal.Entries=new[]{"40 cast p2 - 0","1 gate p2 - 0","3 welcome p2 p3 0","4 welcome p2 p2 0",
                "4 welcome p2 p9 0","4 welcome p2 - 0","4 picked p2 p3 0","5 rainfish p3 -",
                "8 picked p2 - 8","8 picked p2 - 9","29 rainfish p4 - 0","41 picked p2 - 13",
                "3 picked p2 - 01","3 rainfish p2 - -1","4 welcome p2 p3 0 extra","4 other p2 - 0"};
            h.Press(SButton.J,true); Frame(); Check(Has("No memories yet."),"discard invalid links even from another bridge");
            h.Press(SButton.F3,true); Frame();
            h.Journal.Entries=original;
            foreach(var viewport in new[]{(1440,810),(1200,700),(960,540),(800,600),(640,360)}) {
                Game1.uiViewport.Width=viewport.Item1; Game1.uiViewport.Height=viewport.Item2;
                Frame(); h.Press(SButton.J,true); Frame();
                if(viewport.Item1==640){Check(!h.Suppressed && !Has("Farm journal"),"no invisible shortcut"); continue;}
                Check(Has("Farm journal") && Has("Day 10"),"English journal "+viewport);
                var box=IClickableMenu.Boxes[2];
                Check(box.Y+box.Height<=viewport.Item2-96 && h.SpriteBatch.Lines.Where(t=>t.At.Y>=box.Y)
                    .All(t=>box.X<=t.At.X && t.At.X+Game1.smallFont.MeasureString(t.Text).X<=box.X+box.Width &&
                        t.At.Y+24<=box.Y+box.Height),"journal bounded "+viewport);
                h.Press(SButton.F3,true); Frame();
            }
            Game1.uiViewport.Width=1920; Game1.uiViewport.Height=1080;
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.zh; Frame();
            h.Press(SButton.J,true); Frame(); Check(Has("第 10 天"),"reopen diary");
            screens[1].Actor.UniqueMultiplayerID=303; h.Api.Bound[7]=303;
            Frame(); Check(!Has("第 10 天") && !Has("农场日记"),"rebind invalidates cached pages");
            h.Journal.Entries=null;
            h.Press(SButton.J,true); Frame(); Check(Has("队友近况"),"unavailable journal leaves live rows");
            Game1.IsChatting=true; Frame(); h.Press(SButton.J,true);
            Check(!h.Suppressed && h.Writes==0,"chat owns input");
            Game1.IsChatting=false; h.ReturnedToTitle(null,h);
            var immersive=new ModEntry(); h=immersive.Helper; h.Live=new(); h.Journal=new();
            immersive.Entry(h); h.Launch(); Prepare(4); Frame();
            h.Press(SButton.F8); Check(!h.Suppressed && !h.Immersive,"plain F8 is available");
            h.Press(SButton.F3,true); Frame();
            Check(Has("沉浸 Ctrl+F8") && Has("日记 Ctrl+J"),"immersive switch alongside journal");
            Click("沉浸 Ctrl+F8");
            Check(h.Immersive && h.Writes==1 && h.ShowBar && !runner.Pending &&
                IClickableMenu.Boxes.Count==0 && h.SpriteBatch.Lines.Count==0,"immersive closes both bars only");
            foreach(var b in new[]{split,strip}){
                h.ScreenPixels=new((b.X+5)*2,(b.Y+5)*2);
                Frames(21); h.Press(SButton.MouseLeft);
                Check(!h.Suppressed && !runner.Pending && !h.SpriteBatch.Lines.Any(),"no ghost hover or click");
            }
            h.ScreenPixels=default;
            Check(h.Journal.Reads==0,"quiet view never polls journal");
            h.Journal.Entries=new[]{"10 water p2 -","8 greet p3 -","7 gate p4 -","6 follow p2 -"};
            h.Press(SButton.J,true); Frame();
            Check(h.Suppressed && IClickableMenu.Boxes.Count==1 && Has("农场日记") && Has("第 11 天"),"journal without bars");
            Click("更早"); Check(Has("第 7 天"),"turn pages without bars");
            Click("近况"); Check(Has("退出沉浸 Ctrl+F8") && Has("队友近况") && !Has("显示分屏"),"back while immersive");
            Click("日记 Ctrl+J"); h.Press(SButton.F3,true); Frame();
            Check(!h.SpriteBatch.Lines.Any(),"Ctrl+F3 closes journal in immersive view");
            h.Live.First=new[]{"p2","wait","等你","我在门外等你。"}; Frames(15);
            Check(IClickableMenu.Boxes.Count==1 && h.SpriteBatch.Lines.Any(p=>p.Text.Contains("Farmer1") &&
                p.Text.Contains("门外")) && !Has("队友近况"),"only the waiting line breaks the quiet");
            Frames(245); Check(!h.SpriteBatch.Lines.Any(),"same alert expires once");
            h.Live.First=new[]{"p2","empty","缺水","我的水壶空了，还有地没浇完。"}; Frames(15);
            Check(h.SpriteBatch.Lines.Any(p=>p.Text.Contains("水壶空了")),"new request visible with hidden bars");
            h.Press(SButton.F3,true); Frame();
            Check(Has("队友近况") && Has("缺水"),"open full details while notification is visible");
            h.Press(SButton.X); Check(!h.Suppressed,"the mouse X does not bind keyboard X");
            h.Press(SButton.ControllerX); Check(!h.Suppressed,"the mouse X does not bind controller X");
            Click("X"); Check(!h.SpriteBatch.Lines.Any(),"mouse close without a crew bar");
            Game1.IsChatting=true; h.Press(SButton.F8,true); Check(!h.Suppressed && h.Immersive,"chat owns F8");
            Game1.IsChatting=false; Game1.IsHudDrawn=false; h.Press(SButton.F8,true);
            Check(!h.Suppressed && h.Writes==1,"hidden HUD owns F8"); Game1.IsHudDrawn=true;
            Game1.game1=screens[1]; h.Press(SButton.F8,true);
            Check(!h.Suppressed && h.Writes==1,"secondary screen cannot change immersive mode");
            Game1.game1=screens[0]; h.Press(SButton.F2,true); Frame(); Verify(false);
            h.Press(SButton.F8,true);
            Check(Has("只看房主") && !h.Suppressed && h.Immersive,"native split restores ordinary controls");
            h.Live.First=new[]{"p2","water","浇水","浇水 · 农场"};
            h.Press(SButton.F2,true); Frame(); Verify(true);
            Check(!h.SpriteBatch.Lines.Any() && h.Writes==3,"split roundtrip remembers immersion");
            h.Press(SButton.F8,true); Frame();
            Check(h.Suppressed && !h.Immersive && h.Writes==4 && Has("显示分屏") && Has("队友"),"restore with shortcut");
            h.Press(SButton.F8,true);
            h.ScreenPixels=new((split.X+6)*2,(split.Y+6)*2); h.Press(SButton.MouseLeft);
            Check(!h.Suppressed && !runner.Pending,"old split area invalidated before the next frame");
            h.ScreenPixels=default; h.ReturnedToTitle(null,h);
            var loaded=new ModEntry(); h=loaded.Helper; h.Live=new(); h.Journal=new(); h.Immersive=true;
            loaded.Entry(h); h.Launch(); Prepare(4); Frame();
            Check(!h.SpriteBatch.Lines.Any() && h.Writes==0,"stored choice applies on load");
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.en;
            h.Press(SButton.F3,true); Frame();
            Check(Has("Show bars Ctrl+F8") && Has("Journal Ctrl+J"),"English immersive controls");
            h.Journal.Entries=new[]{"10 water p2 -","8 picked p3 - 3","7 rainfish p4 - 6"};
            h.Press(SButton.J,true); Frame();
            Check(Has("You took one end. I took the other."),"sharing a row in English");
            h.Press(SButton.F3,true); Frame();
            foreach (var language in new[]{LocalizedContentManager.LanguageCode.zh,LocalizedContentManager.LanguageCode.en})
            {
                LocalizedContentManager.CurrentLanguageCode=language;
                Game1.uiViewport.Width=716; Game1.uiViewport.Height=810;
                Frame(); h.Press(SButton.J,true); Frame();
                var page=IClickableMenu.Boxes.Single();
                Check(h.SpriteBatch.Lines.All(t=>t.At.X>=page.X && t.At.X+Game1.smallFont.MeasureString(t.Text).X<=page.X+page.Width &&
                    t.At.Y+24<=page.Y+page.Height && !t.Text.EndsWith("...")),"short entries keep full text in "+language);
                Check(Has("Picked from day 4's row.") || Has("第 4 天同浇，今天同收。"),"short harvest retains day and action");
                h.Press(SButton.F3,true); Frame();
            }
            Game1.uiViewport.Width=1920; Game1.uiViewport.Height=1080;
            h.Press(SButton.F3,true); Frame();
            Click("Show bars Ctrl+F8"); Check(Has("Split screen") && Has("Crew"),"restoring bars by mouse");
            LocalizedContentManager.CurrentLanguageCode=LocalizedContentManager.LanguageCode.zh;
            h.ReturnedToTitle(null,h);
            var quiet=new ModEntry(); h=quiet.Helper; h.Live=new(); h.ShowBar=false;
            quiet.Entry(h); h.Launch(); Prepare(2); Frame();
            Check(!Has("队友") && Has("显示分屏") && h.Live.Reads==0 && h.Crew.Reads==0,
                "hidden bar makes no live calls");
            h.Press(SButton.F3,true); Frame();
            Check(Has("队友近况") && Has("农场 · 正在浇水") && !Has("队友") && h.Live.Reads==0,
                "hidden bar keeps the shortcut");
            h.Press(SButton.F8,true); Frame(); h.Press(SButton.F8,true); Frame();
            Check(!h.ShowBar && !h.Immersive && !Has("队友") && Has("显示分屏"),"restores existing hidden bar preference");
            h.ReturnedToTitle(null,h);
            var restored=new ModEntry(); h=restored.Helper; restored.Entry(h); h.Launch();
            Prepare(2); Frame(); Verify(true);
            Call("AdjustLayout",new List<CodeInstruction>()); runner.Pending=true; Frame();
            Verify(false); Check(h.SpriteBatch.Text==null,"unsupported layout fallback");
            return checks;
        }
    }
}
'@
$source = foreach ($file in 'ModEntry.cs','CrewHud.cs','CrewIcons.cs','CrewJournal.cs') {
    $parts = [IO.File]::ReadAllText((Join-Path $PSScriptRoot $file)) -split 'namespace StardewTrio\.HostView;',2
    if ($file -eq 'ModEntry.cs') { $parts[0] }
    "namespace StardewTrio.HostView { " + $parts[1] + "`n}"
}
Add-Type -TypeDefinition (($source -join "`n") + "`n" + $fixture + "`n" + $tests)
$count = [StardewTrio.HostView.Cases]::Run()
Write-Output "HostView passed $count offline layout, split sound, HUD, command and identity checks."
