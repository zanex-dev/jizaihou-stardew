param([Parameter(Mandatory)] [string]$Game)
$ErrorActionPreference = 'Stop'
# 只读检查本机布局入口与编译结果，不加载游戏或其它模组。
Add-Type -Path (Join-Path $Game 'smapi-internal\Mono.Cecil.dll')
$gameModule = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $Game 'Stardew Valley.dll'))
$viewModule = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $PSScriptRoot 'HostView.dll'))
try {
    $resize = $gameModule.GetType('StardewValley.Game1').Methods | Where-Object Name -eq 'SetWindowSize'
    $reads = @($resize.Body.Instructions | Where-Object { $_.Operand -like '*List*<Microsoft.Xna.Framework.Vector4>::get_Item*' })
    if ($reads.Count -ne 1) { throw 'Unexpected native screen layout' }
    $entry = $viewModule.GetType('StardewTrio.HostView.ModEntry')
    $methods = @($entry.Methods) + @($entry.NestedTypes | ForEach-Object { $_.Methods })
    $calls = $methods | ForEach-Object { $_.Body.Instructions | ForEach-Object { $_.ToString() } }
    foreach ($name in 'add_RenderedHud','add_ButtonPressed','::Suppress(', '::OnWindowSizeChange(', '::WriteConfig<') {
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
        public void Draw(object texture,Rectangle rect,Color ink){}
        public void DrawString(object font,string text,Vector2 pos,Color ink){Text=text;}
    }
}
namespace StardewValley.Audio { public static class SoundsHelper { public static bool ShouldPlayLocal()=>true; } }
namespace StardewValley.Menus {
    public static class IClickableMenu {
        public static Rectangle Button;
        public static void drawTextureBox(SpriteBatch b,object t,Rectangle src,int x,int y,int w,int h,Color c,float s,bool sh)
            =>Button=new(x,y,w,h);
    }
    public class Toolbar {public int yPositionOnScreen=12,height=88;}
}
namespace StardewValley {
    public class Options {
        public const float maxZoom=2,minZoom=0.75f,maxUIZoom=2,minUIZoom=0.75f;
        public float localCoopBaseZoomLevel=1,baseZoomLevel=1,singlePlayerBaseZoomLevel=1;
        public float baseUIScale=1,localCoopDesiredUIScale=1,singlePlayerDesiredUIScale=1,zoomLevel=1,uiScale=1;
    }
    public static class Utility { public static Vector2 ModifyCoordinatesForUIScale(Vector2 v)=>new(v.X/2,v.Y/2); }
    public class GameRunner {
        public static GameRunner instance=new();
        public List<Game1> gameInstances=new();
        public bool Pending;
        public bool WasWindowSizeChanged()=>Pending;
        public void OnWindowSizeChange(object s,EventArgs a)=>Pending=true;
    }
    public class Game1 {
        public int instanceIndex;
        public float zoomModifier=0.5f;
        public Rectangle localMultiplayerWindow;
        public static class defaultDeviceViewport { public static Rectangle Bounds=>new(0,0,1920,1080); }
        public class FakeFont {public Vector2 MeasureString(string s)=>new(72,24);}
        public static FakeFont smallFont=new();
        public static Game1 game1;
        public static Options options=new();
        public Options instanceOptions=new();
        public class Surface {public int Width=1920,Height=1080;}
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
namespace StardewMCP.Agent {
    public enum SeatRole { Ai, Camera, Human, Off }
    public class PlayerSlot {
        public SeatRole Role;
        public PlayerSlot Runtime=>this;
        public PlayerSlot Config=>this;
        public PlayerSlot[] Seats=>Players.Slots;
        public bool IsOff;
    }
    public static class Players {
        public static int ScreenCount;
        public static PlayerSlot[] Slots={new(){Role=SeatRole.Human},new(),new(),new()};
    }
}
namespace StardewModdingAPI {
    public enum SButton { F2,MouseLeft,LeftControl,RightControl }
    public enum LogLevel { Warn,Info }
    public class IMonitor { public void Log(string text,LogLevel level){} }
    public static class Context { public static int ScreenId; public static bool IsMainPlayer=true,IsWorldReady=true,IsPlayerFree=true; }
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
        public IModHelper Get(string id)=>this;
        public IModHelper Manifest=>this;
        public IModHelper Version=>this;
        public bool Legacy;
        public bool IsOlderThan(string version)=>Legacy;
        public Action<object,IModHelper> UpdateTicked,ReturnedToTitle,RenderedHud,ButtonPressed;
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
        public T ReadConfig<T>() where T:new()=>new();
        public void WriteConfig<T>(T value)=>Writes++;
        public void Press(SButton b,bool ctrl=false){Button=b; Ctrl=ctrl; Suppressed=false; ButtonPressed(null,this);}
    }
}
'@
$tests = @'
namespace StardewTrio.HostView {
    public static class Cases {
        static void Check(bool truth,string name) { if(!truth) throw new Exception(name); }
        static object Call(string method,params object[] args) =>
            typeof(ModEntry).GetMethod(method,System.Reflection.BindingFlags.NonPublic|
                System.Reflection.BindingFlags.Static).Invoke(null,args);
        public static void Run() {
            var mod=new ModEntry();
            var h=mod.Helper;
            var runner=GameRunner.instance;
            var screens=runner.gameInstances;
            mod.Entry(h);
            Call("AdjustLayout",new List<CodeInstruction>{new(OpCodes.Call)});
            void Frame() {
                h.UpdateTicked(null,h);
                if(runner.Pending) {
                    foreach (var g in screens) {
                        g.zoomModifier=0.5f;
                        var region=(Vector4)Call("HostRegion",new Vector4(0,0,0.5f,0.5f),g);
                        g.localMultiplayerWindow=new(0,0,(int)(region.Z*1920),(int)(region.W*1080));
                    }
                    runner.Pending=false;
                }
                h.SpriteBatch.Text=null;
                h.RenderedHud(null,h);
            }
            void Verify(bool single) {
                Check(screens.Count==Players.ScreenCount,"screen count changed");
                for(int i=0;i<screens.Count;i++) {
                    var g=Game1.game1=screens[i];
                    Check(g.localMultiplayerWindow.Width==(single && i==0 ? 1920:960),"screen size");
                    Check(g.zoomModifier==(single?1f:0.5f),"native zoom");
                    Check((bool)Call("ShowHost",g)==(!single||i==0),"blit filter");
                    object[] sound={true}; Call("UseHostListener",sound);
                    Check((bool)sound[0]==(!single||i==0),"sound listener");
                    object[] silent={false}; Call("UseHostListener",silent);
                    Check(!(bool)silent[0],"forced sound");
                }
                Game1.game1=screens[0];
            }
            for(int n=2;n<=4;n++) {
                Players.ScreenCount=n;
                screens.Clear();
                for(int i=0;i<n;i++)screens.Add(new(){instanceIndex=i});
                runner.Pending=true;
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
            Game1.IsHudDrawn=false; h.Press(SButton.MouseLeft);
            Check(!h.Suppressed && !runner.Pending,"hidden HUD cannot swallow clicks"); Game1.IsHudDrawn=true;
            h.ScreenPixels=new(0,0); h.Press(SButton.MouseLeft); Check(!h.Suppressed,"outside click");
            Game1.onScreenMenus.Add(new Toolbar()); Frame();
            Check(IClickableMenu.Button.Y>=110,"toolbar clearance");
            Game1.IsChatting=true; Frame(); h.Press(SButton.F2,true);
            Check(h.SpriteBatch.Text==null && !h.Suppressed,"chat safety"); Game1.IsChatting=false;
            Game1.activeClickableMenu=new(); Frame(); Check(h.SpriteBatch.Text==null,"menus");
            Game1.activeClickableMenu=null;
            Context.ScreenId=1; h.Press(SButton.F2,true);
            Check(!h.Suppressed,"no farmhand toggles"); Context.ScreenId=0;
            Players.Slots[1].Role=SeatRole.Camera; Frame(); Verify(false);
            Check(h.SpriteBatch.Text==null,"explicit camera or extra human remains visible");
            Players.Slots[1].IsOff=true; Frame(); Verify(true);
            Players.Slots[2].Role=SeatRole.Camera; Players.Slots[2].IsOff=true; Frame(); Verify(true);
            Players.Slots[3].Role=SeatRole.Human; Frame(); Verify(false);
            Players.Slots[3].Role=SeatRole.Ai; Frame(); Verify(true);
            h.Command("hostview",new[]{"split"}); Frame(); Verify(false);
            h.Command("hostview",new[]{"host"}); Frame(); Verify(true);
            h.Command("hostview",new[]{"toggle"}); Frame(); Verify(false);
            h.ReturnedToTitle(null,h); runner.Pending=true; Frame(); Verify(false);
            h.Command("hostview",new[]{"host"}); Frame(); Verify(true);
            h.ReturnedToTitle(null,h);
            Check((bool)Call("ShowHost",screens[1]),"title restores rendering");
            var old=new ModEntry(); h=old.Helper; h.Legacy=true; old.Entry(h);
            runner.Pending=true; Frame(); Verify(false);
            Check(h.SpriteBatch.Text==null,"older releases cannot distinguish placeholders");
            Players.Slots[1].Role=Players.Slots[2].Role=SeatRole.Ai; Frame(); Verify(true);
            Call("AdjustLayout",new List<CodeInstruction>()); runner.Pending=true; Frame();
            Verify(false); Check(h.SpriteBatch.Text==null,"unsupported layout fallback");
        }
    }
}
'@
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ModEntry.cs'))
Add-Type -TypeDefinition ($source.Replace('namespace StardewTrio.HostView;', 'namespace StardewTrio.HostView {') + "`n}`n" + $fixture + "`n" + $tests)
[StardewTrio.HostView.Cases]::Run()
Write-Output 'HostView layout, split sound, HUD, commands, save transitions and human-seat guards passed offline.'
