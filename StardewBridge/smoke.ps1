param([switch]$HotkeysOnly)
$ErrorActionPreference = 'Stop'
$dll = Join-Path $PSScriptRoot 'dist\StardewBridge\StardewBridge.dll'
# 在内存中给真实 ModEntry 源码传入模拟按键，游戏本身不加载。
$entry = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ModEntry.cs'))
$units = foreach ($name in 'PotOrder','Budget','Seats','SeatBinding','IJobAction','JobLedger','JobInbox','HelpFeedback','NativeFrame','CrewActivity','OutingNote','CompanionSignal','FarmJournal','HostVoice') {
    $source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot "$name.cs"))
    "namespace HotkeyTest {`n" + $source.Replace('namespace StardewBridge;', '') + "`n}`n"
}
$stubs = @'
namespace Microsoft.Xna.Framework.Audio {
    public enum SoundState { Playing, Stopped, Paused }
    public class SoundEffect: IDisposable {
        public static int Count,Opened,Live;
        public static SoundEffectInstance Last;
        public string Key;
        public static SoundEffect FromStream(System.IO.Stream source) {
            using var r=new System.IO.StreamReader(source);
            var key=r.ReadToEnd();
            Opened++;
            if (key=="bad") throw new System.IO.InvalidDataException();
            Live++;
            return new SoundEffect{Key=key};
        }
        public SoundEffectInstance CreateInstance()=>new(){Key=Key};
        public void Dispose()=>Live--;
    }
    public class SoundEffectInstance: IDisposable {
        public string Key;
        public float Volume{get;set;}
        public SoundState State {get;set;}=SoundState.Stopped;
        public void Play(){ SoundEffect.Count++; SoundEffect.Last=this; State=SoundState.Playing; }
        public void Stop()=>State=SoundState.Stopped;
        public void Dispose()=>Stop();
    }
}
namespace Microsoft.Xna.Framework {
    public record struct Vector2(int X,int Y);
}
namespace StardewValley.Tools {
    public class WateringCan : Tool {
        public bool IsBottomless;
        public int WaterLeft=10;
        public Game1 User=Game1.player;
        public Game1 getLastFarmerToUse()=>User;
    }
    public class FishingRod : Tool {
        public bool isFishing,isReeling,isTimingCast,isCasting,castedButBobberStillInAir,hit,pullingOutOfWater,fishCaught;
        public Game1 User=Game1.player;
        public Game1 getLastFarmerToUse()=>User;
    }
}
namespace StardewValley.TerrainFeatures {
    public class HoeDirt {
        public Crop crop=new();
        public bool Wet,Ready;
        public bool readyForHarvest()=>Ready && crop!=null;
        public bool isWatered()=>Wet;
        public bool needsWatering()=>!Wet && crop!=null;
    }
}
namespace StardewValley.Objects {
    public class CrabPot {
        public static bool IsValidCrabPotLocationTile(object m,int x,int y)=>true;
        public bool placementAction(GameLocation m,int x,int y,object who){
            m.Objects.Add(new Microsoft.Xna.Framework.Vector2(x/64,y/64),this);
            return true;
        }
        public class Owner { public long Value=3; } public Owner owner=new(); }
}
namespace StardewModdingAPI {
    public enum SButton { F4, F6, F7, F5, F9, LeftAlt, RightAlt, LeftShift, RightShift, LeftControl, RightControl,
        V, D1, D2, D3, D4, D5, L, M, Up, Down }
    public static class Context {
        public static int ScreenId;
        public static bool IsWorldReady=true, IsPlayerFree=true, IsMainPlayer=true, IsSplitScreen=true;
    }
    public static class Constants { public const string SaveFolderName="test-farm"; }
    public enum LogLevel { Trace, Warn }
    public class TestMonitor {
        public string Last;
        public void LogOnce(string message,LogLevel level)=>Last=message;
    }
    public abstract class Mod {
        public TestMonitor Monitor {get;}=new();
        public virtual object GetApi()=>null;
        public abstract void Entry(IModHelper helper);
    }
    public class IModHelper {
        public string DirectoryPath {get;set;}=System.IO.Path.Combine(System.IO.Path.GetTempPath(),Guid.NewGuid().ToString("N"));
        public string Config="{}";
        public T ReadConfig<T>()=>System.Text.Json.JsonSerializer.Deserialize<T>(Config);
        public IModHelper Events=>this;
        public IModHelper GameLoop=>this;
        public IModHelper Input=>this;
        public Action<object,object> OneSecondUpdateTicked, DayEnding, DayStarted, ReturnedToTitle;
        public Action<object,IModHelper> UpdateTicking, UpdateTicked;
        public uint Ticks;
        public Action<object,IModHelper> ButtonPressed;
        public SButton Button;
        public IModHelper Cursor=>this;
        public (float X,float Y) Tile=(21,8);
        private SButton[] modifiers;
        public bool IsDown(SButton key)=>Array.IndexOf(modifiers,key)>=0;
        public bool Suppressed,AlreadyHandled;
        public bool IsSuppressed(SButton key)=>AlreadyHandled;
        public void Suppress(SButton key){Suppressed=key==Button;}
        public void Press(SButton button,params SButton[] keys){
            Suppressed=false; Button=button; modifiers=keys; ButtonPressed(this,this);
        }
    }
}
namespace StardewValley {
    public static class LocalizedContentManager {
        public enum LanguageCode { zh, en, ja }
        public static LanguageCode CurrentLanguageCode=LanguageCode.zh;
    }
    public class Item { public string QualifiedItemId; public int Stack; }
    public class Tool { public bool Scythe; public bool isScythe()=>Scythe; }
    public static class Farmer { public const int farmingSkill=0; }
    public class DialogueBox {}
    public class GameLocation:Game1 {}
    public class Farm:GameLocation {
        public Dictionary<Microsoft.Xna.Framework.Vector2,TerrainFeatures.HoeDirt> terrainFeatures=new();
    }
    public class Crop {
        public class Flag { public bool Value; }
        public Flag dead=new(),forageCrop=new();
        public string Produce="(O)24";
        public string Plant=Guid.NewGuid().ToString("N");
    }
    public class Game1 {
        public static Game1 options=new();
        public float soundVolumeLevel=0.5f;
        public static Game1 Date=new();
        public int TotalDays;
        public static bool paused,HostPaused,dialogueUp,IsHudDrawn=true;
        public static bool IsChatting,eventUp;
        public static object textEntry;
        public Tool CurrentTool;
        public int[] experiencePoints=new int[6];
        public Microsoft.Xna.Framework.Vector2 GetToolLocation()=>new(21*64+32,8*64+32);
        public static object locationRequest,activeClickableMenu;
        public static bool IsFading()=>false;
        public bool CanMove=true,UsingTool;
        public int CurrentToolIndex,Stamina=200;
        public List<Item> Items=new();
        public int freeSpotsInInventory()=>12;
        public static Game1 player=new(), game1=new();
        public bool IsActiveNoOverlay=true;
        public static Game1 CurrentEvent, currentMinigame;
        public bool isFestival;
        public static Game1 MasterPlayer=new();
        public static Game1[] getOnlineFarmers()=>new[]{player};
        public static GameLocation currentLocation=new();
        public Game1 CurrentItem;
        public string QualifiedItemId;
        public int Stack;
        public void reduceActiveItemByOne(){CurrentItem.Stack--;}
        public string Name="Host";
        public bool IsLocalPlayer=true;
        public long UniqueMultiplayerID=1;
        public System.Collections.Generic.Dictionary<Microsoft.Xna.Framework.Vector2,StardewValley.Objects.CrabPot> Objects=
            new(){{new(21,8),new()},{new(19,8),new()}};
        public (int X,int Y) TilePoint=>Name=="Gemini" ? (20,9) : (20,8);
        public bool CanSpawnCharacterHere(Microsoft.Xna.Framework.Vector2 p)=>p.X==20;
        public bool CanItemBePlacedHere(Microsoft.Xna.Framework.Vector2 p)=>p.Y>=8;
        public string NameOrUniqueName="Farm";
        public static int timeOfDay=930;
        public static string Message;
        public static void showGlobalMessage(string text){Message=text;}
    }
}
namespace HotkeyTest {
    static class HostVoiceHud {
        public static void Bind(StardewModdingAPI.IModHelper helper, Func<bool> visible,Func<string> status){}
    }
    public class JrpServer {
        public static string Frame;
        public void Start(int port){}
        public void Publish(object frame)=>Frame=System.Text.Json.JsonSerializer.Serialize(frame);
    }
    public static class Actions {
        public static int Stops,LostFocus,Takeovers;
        public static string Revoked;
        public static string Session=Guid.NewGuid().ToString("N");
        public static string Slot(string seat)=>string.Empty; // 只做空闲采样，不读取真实派单文件。
        public static void Revoke(string seat){Revoked=seat;Takeovers++;}
        public static void NativeStarted(string seat){}
        public static void CancelFarmInput(bool manual=true){if(manual)Takeovers++;else LostFocus++;}
        public static bool Fast, LocalBusy;
        public static void Tick(bool paused,string routine,System.Collections.Generic.IReadOnlyDictionary<string,int> manual){}
        public static void AfterTick(){}
        public static void StopAll(){Stops++;}
        public static void Reset(){}
        public static void BeginDay(){}
        public static void Update(bool paused,bool nativeBusy,string routine,System.Collections.Generic.IReadOnlyDictionary<string,int> manual){}
        public static object Bags()=>new object[0];
        public static object Snapshot(object native)=>new {session=Session,native};
    }
    public class LocalJoin {
        public static int NoticeChecks,Confirmed;
        internal event Action<string> Released;
        internal Func<SeatBinding,bool,string> Activity;
        internal Func<SeatBinding,bool,string[]> Status;
        internal Func<IReadOnlyDictionary<long,string>,string[]> Journal;
        public string[] GetFarmJournal()=>binding==null ? null : Journal?.Invoke(new Dictionary<long,string>{{binding.Farmer,binding.Seat}});
        internal Func<bool,string> CrewNote;
        public string ReadActivity(bool zh)=>binding==null ? null : Activity?.Invoke(binding,zh);
        public string[] ReadStatus(bool zh)=>binding==null ? null : Status?.Invoke(binding,zh);
        public string ReadNote(bool zh)=>CrewNote?.Invoke(zh);
        private SeatBinding binding;
        public long? GetAssistantId(int screen)=>binding?.Screen==screen && binding.Bound ? binding.Farmer : null;
        public LocalJoin(IModHelper helper,object monitor){
            Seats.Confirmed=seat=>Context.IsMainPlayer || Current()?.Seat==seat;
        }
        public void Tick(uint tick,bool paused){}
        internal SeatBinding OvernightSeat()=>Bedtime.Changing && binding?.Screen==Context.ScreenId ? binding : null;
        public void BeginDay(){Bedtime.Changing=false;}
        public void EndDay(){Bedtime.Changing=true;}
        public void Cancel(){if(binding!=null) Release(binding.Screen);}
        public void Bind(string seat){
            int screen=Context.ScreenId;
            var p=Game1.player;
            var world=new SeatBinding.World(Constants.SaveFolderName,Actions.Session,Game1.MasterPlayer.UniqueMultiplayerID);
            var host=new SeatBinding.Player(world.Host,Game1.MasterPlayer.Name,true,false,true,0);
            var hand=new SeatBinding.Player(p.UniqueMultiplayerID,p.Name,true,true,true,screen);
            binding=new SeatBinding(world,seat,hand,screen);
            if(!binding.Check(world,Seats.Names,new[]{host,hand},
                new(screen,hand.Id,hand.Name,Context.IsWorldReady,p.IsLocalPlayer,Context.IsMainPlayer,Context.IsSplitScreen)))
                throw new InvalidOperationException("Invalid simulated seat");
        }
        internal SeatBinding Current()=>!Bedtime.Changing && binding?.Owns(Context.ScreenId,Game1.player.UniqueMultiplayerID)==true ? binding : null;
        public void Release(int screen){
            if(binding?.Screen!=screen) return;
            binding.Revoke();
            Released?.Invoke(binding.Seat);
            binding=null;
        }
    }
    // 本测试不接作业。真实 ModEntry 若意外启动任意作业，立即失败。
    abstract class NoJob : IJobAction {
        protected NoJob()=>throw new InvalidOperationException("A hotkey started a job");
        public string Tick(long sample,long now)=>throw new InvalidOperationException();
        public void ReleaseFrame()=>throw new InvalidOperationException();
        public void Stop()=>throw new InvalidOperationException();
        public string Status=>throw new InvalidOperationException();
        public string Reason=>throw new InvalidOperationException();
        public object Evidence=>throw new InvalidOperationException();
    }
    class SeatWalk:NoJob {
        public SeatWalk(SeatBinding b,JobLedger l,JobRequest c,long s,long d,Func<int,int,bool> reserved){}
        public static bool Blocked(GameLocation map,int x,int y)=>throw new InvalidOperationException();
    }
    class Travel:NoJob { public Travel(params object[] args){} }
    class FieldWork:NoJob { public FieldWork(params object[] args){} }
    class Growing:NoJob { public Growing(params object[] args){} }
    record InventoryMove;
    class InventoryWork:NoJob {
        public InventoryWork(SeatBinding b,JobLedger l,JobRequest c,long s,long d,InventoryMove m,Func<Depot> depot){}
        public static object[] Nearby()=>Array.Empty<object>();
    }
    class Bedtime:NoJob {
        public Bedtime(params object[] args){}
        public readonly record struct HostNight(int Day,bool Due,bool Waiting,bool ReadyCheck,bool Blocked,bool ChangingDay);
        public Func<HostNight> Host {get;init;}
        public static bool Changing;
        public static HostNight ReadHost()=>new(0,false,false,false,Game1.activeClickableMenu!=null,Changing);
        public static bool EarthquakeNotice()=>Game1.activeClickableMenu is DialogueBox;
        public class Night {
            public void Notice(SeatBinding b,string id,bool hostConfirmed){
                LocalJoin.NoticeChecks++;
                if(hostConfirmed) LocalJoin.Confirmed++;
            }
            public bool CanStart(SeatBinding b,HostNight n)=>false;
            public string Observe(SeatBinding b)=>null;
        }
    }
    class SeedBudget { public SeedBudget(string save,string routine,int gold){} public void Revoke(){} }
    record SeedOrder;
    class SeedPurchase:NoJob { public SeedPurchase(params object[] args){} public static object Read()=>null; }
    record AnimalTarget(string animalId);
    class AnimalWork:NoJob { public AnimalWork(params object[] args){} public static object Read()=>null; }
    record CraftOrder;
    static class Workshop {
        public class Craft:NoJob { public Craft(params object[] args){} }
        public static object Recipes()=>null;
    }
    record VisitGift(string id);
    record VisitTarget(string name,VisitGift gift);
    class Visit:NoJob {
        public Visit(SeatBinding b,JobLedger l,JobRequest c,long s,long d,VisitTarget t,Func<VisitTarget,bool> permitted,Func<int,int,bool> reserved){}
        public static object Choices()=>null;
    }
    record FreeChoice;
    class FreeActions:NoJob {
        public FreeActions(SeatBinding b,JobLedger l,JobRequest c,long s,long d,int[] p,FreeChoice a,Func<string,bool> ticket,Func<int,int,bool> reserved,Func<string,long?> assistantId){}
        public static string MenuStamp()=>null;
        public static object Read(string session)=>null;
    }
    class FarmPaths {
        public class Survey {}
        public Survey Latest=>null;
        public void Tick(long now){}
    }
    static class WorldFacts {
        public static object Read(Func<Farm,int,int,bool> blocked)=>new {name=Game1.player.Name};
    }
    static class CommunityNeeds { public static object Read()=>new {partial=true}; }
    public class BaitChest {
        public int Keep; int x,y;
        public static Action Pending;
        public bool BoundTo(int a,int b)=>a==x && b==y;
        public static BaitChest Select(int a,int b,int k)=>new(){Keep=k,x=a,y=b};
        public object Read()=>new {keep=Keep};
        public void Revoke(){}
        public void Supply(int a,int b,Func<bool> active,Action<string> done) {
            Pending=()=>{Pending=null;done(active()?"ok":"cancelled");};
        }
    }
    public class Depot {
        public static object ItemView(Item i,int slot)=>throw new InvalidOperationException();
        public bool Valid()=>true;
        public static Depot Select(int x,int y)=>new Depot();
        public object Read()=>new {stamp="depot",map="Farm",x=21,y=8};
        public string Where=>"Farm (21,8)";
    }
    public static class FarmRoutine {
        public static object Read()=>new { crops=new int[0], pets=0 };
        public static string Produce(StardewValley.Crop crop)=>crop.Produce;
        public static string PlantId(StardewValley.Crop crop,string id)=>
            id!=null && !crop.dead.Value && !crop.forageCrop.Value ? crop.Plant : null;
        public static void ResetPlants(){}
    }
    public static class FarmPreview { public static object Read()=>new { buildings=new int[0] }; }
    public static class CrabPots {
        public static int Calls;
        public static bool NeedsBait;
        public static object Read()=>new { baitCount=2 };
        public static string Tend(int x,int y,out bool n){n=NeedsBait;return Tend(x,y);}
        public static string Tend(int x,int y){Calls++; return $"指定笼 {x},{y}";}
    }
}
'@
Add-Type -TypeDefinition ($entry.Replace('namespace StardewBridge;', 'namespace HotkeyTest {') + "`n}`n" +
    ($units -join "`n") + $stubs)
$helper = [StardewModdingAPI.IModHelper]::new()
$mod = [HotkeyTest.ModEntry]::new()
$mod.Entry($helper)
$helper.Press('F6')
$normal = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($normal.help.at.x -ne 20 -or !$normal.help.id -or $normal.help.PSObject.Properties['to']) { throw 'F6 compatibility' }
if (![StardewValley.Game1]::Message.Contains('已发出求助')) {throw 'Chinese F6 notice'}
[StardewValley.LocalizedContentManager]::CurrentLanguageCode='en'
$helper.Press('F6','RightShift')
$p2 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p2.help.to -ne 'p2' -or $p2.help.id -eq $normal.help.id) { throw 'Shift+F6 target' }
if ([StardewValley.Game1]::Message -ne 'Asked Codex for help.') {throw 'English F6 notice'}
[StardewValley.LocalizedContentManager]::CurrentLanguageCode='zh'
$helper.Press('F6','LeftControl')
$p3 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p3.help.to -ne 'p3' -or $p3.help.id -eq $p2.help.id) { throw 'Ctrl+F6 target' }
$helper.UpdateTicking.Invoke($null,$helper)
$helper.Press('F4')
$walk = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if (!$helper.Suppressed -or $walk.company.follow.to -ne 'auto' -or $walk.company.follow.id -cnotmatch '^[0-9a-f]{32}$' -or
    $walk.help.id -ne $p3.help.id -or ![StardewValley.Game1]::Message.Contains('请求')) {throw 'F4 follow request or F6 interference'}
$helper.Press('F4','RightShift')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow.to -ne 'p2') {throw 'Shift+F4 did not select P2'}
[StardewValley.LocalizedContentManager]::CurrentLanguageCode='en'
$helper.Press('F4','LeftControl')
$walk=([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow
if (!$helper.Suppressed -or $walk.to -ne 'p3' -or [StardewValley.Game1]::Message -notmatch 'request.*Gemini') {throw 'Ctrl+F4 P3 notice'}
$helper.Press('F4','RightAlt')
if ($helper.Suppressed) {throw 'Alt+F4 intercepted'}
$helper.Press('F4','RightShift','RightControl')
if ($helper.Suppressed) {throw 'Disabled P4 intercepted'}
[StardewValley.Game1]::IsChatting=$true
$helper.Press('F4','LeftControl')
if ($helper.Suppressed) {throw 'Ctrl+F4 intercepted chat'}
[StardewValley.Game1]::IsChatting=$false
[StardewValley.Game1]::activeClickableMenu=[object]::new()
$helper.Press('F4','LeftControl')
if ($helper.Suppressed) {throw 'Ctrl+F4 intercepted menu'}
[StardewValley.Game1]::activeClickableMenu=$null
$helper.AlreadyHandled=$true
$helper.Press('F4')
$helper.AlreadyHandled=$false
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow.id -ne $walk.id) {throw 'Invalid keys changed follow request'}
$helper.Press('F4','RightControl')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow) {throw 'Same combo did not withdraw request'}
[StardewValley.LocalizedContentManager]::CurrentLanguageCode='zh'
$helper.Press('F4','RightShift')
$helper.Press('F4')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow) {throw 'Plain F4 did not withdraw named request'}
$helper.Press('F4')
[StardewModdingAPI.Context]::IsPlayerFree = $false
$helper.Press('F7','LeftShift')
[StardewModdingAPI.Context]::IsPlayerFree = $true
[StardewModdingAPI.Context]::IsMainPlayer = $false
$helper.Press('F7','LeftShift')
[StardewModdingAPI.Context]::IsMainPlayer = $true
$helper.Press('F7','LeftShift','LeftControl')
if ([HotkeyTest.CrabPots]::Calls -ne 0) { throw 'Invalid key combination touched a pot' }
$helper.Press('F7','LeftShift')
$potFrame = [HotkeyTest.JrpServer]::Frame
$pot = $potFrame | ConvertFrom-Json
if ([HotkeyTest.CrabPots]::Calls -ne 1 -or $pot.potResult -ne '指定笼 21,8' -or $pot.help.id -ne $p3.help.id) {
    throw 'Shift+F7 target or active ticket changed'
}
$permit=$pot.routine.id
if (!$permit -or !$pot.routine.updated -or $null -eq $pot.routine.farm.crops) {throw 'Missing farm day snapshot'}
$helper.Press('F7')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow) {throw 'F7 left a follow request'}
$newPermit=([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id
if (!$newPermit -or $permit -eq $newPermit) {throw 'F7 did not revoke the daily worker session'}
$helper.Press('F4')
$helper.DayStarted.Invoke($null,$null)
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow) {throw 'Day change left a follow request'}
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id -ne $newPermit) {throw 'Day change lost the farm session'}
if ([HotkeyTest.Actions]::Stops -ne 1) { throw 'F7 must stop minigame input' }
if (($null -ne ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help) -or [HotkeyTest.CrabPots]::Calls -ne 1) {
    throw 'F7 did not cancel immediately'
}
$helper.UpdateTicking.Invoke($null,$helper)
$helper.Press('F4')
[StardewValley.Game1]::game1.IsActiveNoOverlay=$false
$helper.UpdateTicking.Invoke($null,$helper)
[StardewValley.Game1]::game1.IsActiveNoOverlay=$true
$helper.UpdateTicking.Invoke($null,$helper)
$helper.OneSecondUpdateTicked.Invoke($null,$null)
if ([HotkeyTest.Actions]::LostFocus -ne 1) {throw 'A focus change must cancel pending shipment inputs'}
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow) {throw 'Focus change left a follow request'}
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id -eq $newPermit) {throw 'Lost focus between polls did not invalidate the previous grant'}
$helper.Press('F5')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help.to -ne 'auto') { throw 'F5 auto' }
$helper.Press('F5','LeftShift')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help.to -ne 'p2') { throw 'Shift+F5 target' }
$helper.Press('F5','RightControl')
$ticket = ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help
if ($ticket.to -ne 'p3' -or $ticket.pot.x -ne 21 -or $ticket.at.x -ne 20) { throw 'Ctrl+F5 target' }
if ($ticket.at.y -ne 9) { throw 'A crab pot order must prefer a free bank tile over the occupied host tile' }
$helper.Press('F4','LeftShift')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow.to -ne 'p2') {throw 'Missing P2 request before manual takeover'}
$marker = Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$($ticket.id)-p3.ready"
[IO.File]::Open($marker, [IO.FileMode]::CreateNew).Dispose()
try {
    [StardewModdingAPI.Context]::IsMainPlayer = $false
    [StardewModdingAPI.Context]::ScreenId = 1
    [StardewValley.Game1]::player.Name = 'Codex'
    [StardewValley.Game1]::player.UniqueMultiplayerID = -201
    $mod.GetApi().Bind('p2')
    $helper.UpdateTicking.Invoke($null,$helper)
    $helper.UpdateTicked.Invoke($null,$helper)
    $before=[HotkeyTest.Actions]::Takeovers
    $helper.Press('F5')
    if ([HotkeyTest.Actions]::Takeovers -ne $before+1) {throw 'Farmhand input failed to cancel pending shipment inputs'}
    if ([HotkeyTest.Actions]::Revoked -ne 'p2') {throw 'Manual input did not revoke the correct seat'}
    # 即便重新核实 p2，仍不能处理发给 p3 的委托。
    $mod.GetApi().Bind('p2')
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    if ([HotkeyTest.CrabPots]::Calls -ne 1) { throw 'Wrong seat handled the order' }
    [StardewValley.Game1]::player.Name = 'Gemini'
    [StardewModdingAPI.Context]::ScreenId = 2
    [StardewValley.Game1]::player.UniqueMultiplayerID = -301
    $mod.GetApi().Bind('p3')
    $helper.UpdateTicking.Invoke($null,$helper)
    $helper.UpdateTicked.Invoke($null,$helper)
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    [StardewModdingAPI.Context]::IsMainPlayer = $true
    [StardewModdingAPI.Context]::ScreenId = 0
    [StardewValley.Game1]::player.Name = 'Host'
    [StardewValley.Game1]::player.UniqueMultiplayerID = 1
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    $orderFrame = [HotkeyTest.JrpServer]::Frame
    if (($orderFrame | ConvertFrom-Json).company.follow) {throw 'Manual takeover retained a follow request'}
    if (($orderFrame | ConvertFrom-Json).routine.manual.p2 -ne 1) {throw 'Missing manual takeover count'}
    $native = ($orderFrame | ConvertFrom-Json).control.native
    if ($mod.GetApi().ReadActivity($true) -ne '农场' -or $mod.GetApi().ReadActivity($false) -ne 'Farm' -or
        $null -ne $mod.GetApi().ReadNote($false)) {throw 'Missing current assistant activity or unexpected outing'}
    if ($native.seats.p2 -or $native.seats.p3.farmer -ne '-301' -or $native.seats.p3.screen -ne 2) {
        throw 'Old seat retained or current local screen not sampled'
    }
    $receipt = ($orderFrame | ConvertFrom-Json).potReceipt
    if ([HotkeyTest.CrabPots]::Calls -ne 2 -or $receipt.id -ne $ticket.id -or $receipt.seat -ne 'p3') {
        throw 'Missing, wrong, or repeated pot action'
    }
    $helper.Press('F6','LeftShift')
    $mixed = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
    if ($mixed.help.to -ne 'p2' -or $mixed.help.pot -or $mixed.help.id -eq $ticket.id -or
        $mixed.orders.Count -ne 1 -or $mixed.orders[0].receipt.id -ne $ticket.id -or $mixed.potReceipt.id -ne $ticket.id) {
        throw 'F6 discarded a completed pot receipt or hid the ordinary help request'
    }
} finally {
    Remove-Item -LiteralPath $marker
}
# 主屏更新途中弹出通知。副屏不能沿用本帧开始时主屏没有弹窗的状态。
$helper.DayEnding.Invoke($null,$null)
if ($null -ne $mod.GetApi().ReadActivity($true)) {throw 'Stale activity during a day transition'}
$dialog = [StardewValley.DialogueBox]::new()
foreach ($frame in 1..3) {
    $helper.Ticks = 15 * $frame
    [StardewValley.Game1]::activeClickableMenu = if ($frame -eq 2) { $dialog }
    $helper.UpdateTicking.Invoke($null,$helper)
    [StardewValley.Game1]::activeClickableMenu = if ($frame -lt 3) { $dialog }
    $helper.UpdateTicked.Invoke($null,$helper)
    [StardewModdingAPI.Context]::IsMainPlayer = $false
    [StardewModdingAPI.Context]::ScreenId = 2
    [StardewValley.Game1]::activeClickableMenu = $dialog
    $helper.UpdateTicked.Invoke($null,$helper)
    [StardewModdingAPI.Context]::IsMainPlayer = $true
    [StardewModdingAPI.Context]::ScreenId = 0
    if ([HotkeyTest.LocalJoin]::NoticeChecks -ne $frame -or [HotkeyTest.LocalJoin]::Confirmed -ne [int]($frame -eq 3)) {
        throw "Guest notice must wait for the host to dismiss it (frame $frame)"
    }
}
[StardewValley.Game1]::activeClickableMenu = $null
$helper.Ticks = 0
$helper.Press('F7')
$cancelled = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($cancelled.help -or $cancelled.potReceipt -or $cancelled.orders.Count) { throw 'F7 kept an order' }
$helper.DayStarted.Invoke($null,$null)
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).potResult) { throw 'Pot result leaked into next day' }
$helper.Press('F9')
$helper.Press('F9','LeftShift')
$helper.Press('F5','LeftShift')
$helper.Press('F5','LeftShift','LeftControl')
$helper.Tile=[ValueTuple[float,float]]::new(19,8)
$helper.Press('F5','LeftControl')
$pots=[HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
$helper.Press('F6')
$ordinary=([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help
$helper.Press('F6','LeftControl')
$helper.Press('F9','LeftShift','LeftControl')
$board=[HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if (!$board.paused -or $board.orders.Count -ne 2 -or !$board.orders[0].daily -or $board.baitChest.keep -ne 3) {throw 'two orders and shared reserve'}
if (!$ordinary.id -or $ordinary.pot -or $board.help.to -ne 'p3' -or $board.help.id -eq $ordinary.id -or
    $board.orders[0].ticket.id -ne $pots.orders[0].ticket.id -or $board.orders[1].ticket.id -ne $pots.orders[1].ticket.id) {
    throw 'Replacing an ordinary request changed a pot order'
}
$helper.Press('F7','LeftControl')
$remaining=[HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($remaining.orders.Count -ne 1 -or $remaining.help.id -ne $board.help.id) {throw 'withdraw single'}
$helper.DayStarted.Invoke($null,$null)
$day=[HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($day.orders.Count -ne 1 -or $day.help.to -ne 'p2' -or $day.help.id -eq $board.orders[0].ticket.id -or
    $day.help.id -ne $day.orders[0].ticket.id -or !$day.help.pot) {throw 'daily renew or help reset'}
$helper.Press('F6','LeftAlt','LeftShift')
$helper.Press('F5','RightAlt','RightShift')
$helper.OneSecondUpdateTicked.Invoke($null,$null)
$unchanged = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($unchanged.help.id -ne $day.help.id -or $unchanged.orders.Count -ne 1 -or ![StardewValley.Game1]::Message.Contains('P4')) {
    throw 'Disabled P4 replaced a daily order'
}
$helper.ReturnedToTitle.Invoke($null,$null)
if ([HotkeyTest.JrpServer]::Frame -ne 'null') { throw 'Title retained a farm' }
$custom = [StardewModdingAPI.IModHelper]::new()
$custom.Config = '{"Names":{"p4":"青禾"}}'
[HotkeyTest.ModEntry]::new().Entry($custom)
$custom.UpdateTicking.Invoke($null,$custom)
$custom.Press('F4','RightShift','LeftControl')
if (!$custom.Suppressed -or ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.follow.to -ne 'p4' -or
    ![StardewValley.Game1]::Message.Contains('青禾')) {throw 'P4 custom Ctrl+Shift+F4'}
$custom.Press('F6','LeftShift','RightAlt')
$p4 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p4.help.to -ne 'p4' -or ![StardewValley.Game1]::Message.Contains('青禾')) { throw 'P4 custom F6' }
$p4Help=$p4.help.id
$custom.Press('F5','RightShift','LeftAlt')
$p4 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p4.help.to -ne 'p4' -or $p4.help.id -ne $p4Help -or $p4.help.pot -or $p4.orders.Count -ne 1 -or
    $p4.orders[0].ticket.to -ne 'p4' -or ![StardewValley.Game1]::Message.Contains('青禾')) { throw 'P4 custom F5 and F6' }
$custom.Press('F5','LeftShift')
$custom.Press('F6','RightControl')
$custom.Press('F5','LeftControl','RightAlt')
$custom.Press('F6','LeftAlt')
$custom.Press('F5','RightShift','RightControl','LeftAlt')
$custom.OneSecondUpdateTicked.Invoke($null,$null)
$unchanged = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($unchanged.help.id -ne $p4.help.id -or $unchanged.orders.Count -ne 1 -or $unchanged.orders[0].daily) {
    throw 'Disabled P2/P3 or unrelated Alt combination changed a P4 ticket'
}
$custom.Tile=[ValueTuple[float,float]]::new(20,9)
$potItem = [StardewValley.Game1]::new()
$potItem.QualifiedItemId = '(O)710'
$potItem.Stack = 2
[StardewValley.Game1]::player.CurrentItem = $potItem
$custom.Press('F5','RightAlt','LeftShift')
if ($potItem.Stack -ne 2) {throw 'Shift+Alt+F5 placed a pot'}
$custom.Press('F5','RightAlt')
$placed = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($potItem.Stack -ne 1 -or $placed.help.id -ne $p4.help.id -or $placed.potResult -ne '已放置一只蟹笼') {
    throw 'Alt+F5 did not place exactly one crab pot while preserving P4'
}
$custom.ReturnedToTitle.Invoke($null,$null)
$store = [StardewModdingAPI.IModHelper]::new()
[HotkeyTest.ModEntry]::new().Entry($store)
$store.Press('F9')
$bound = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($null -eq $bound.baitChest -or $null -ne $bound.depot) { throw 'F9 must not grant storage' }
$store.Press('F6','LeftControl','RightShift')
$bound = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($bound.depot.stamp -ne 'depot' -or $null -eq $bound.baitChest -or $null -ne $bound.help) { throw 'Separate depot hotkey' }
$store.Press('F6','RightControl','LeftShift')
$cleared = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($null -ne $cleared.depot -or $null -eq $cleared.baitChest) { throw 'Depot toggle touched bait grant' }
$store.Press('F6','LeftControl','RightShift')
$store.Press('F7')
if ($null -ne ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).depot) { throw 'F7 must revoke storage' }
$store.Press('F6','LeftControl','RightShift')
$store.ReturnedToTitle.Invoke($null,$null)
$store.OneSecondUpdateTicked.Invoke($null,$null)
if ($null -ne ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).depot) { throw 'Title must revoke storage' }
Write-Output 'Simulated hotkeys and reset passed.'
if ($HotkeysOnly) {return}
$null = [Reflection.Assembly]::LoadFrom($dll)
$server = [StardewBridge.JrpServer]::new()
$port = $server.Start(0)
# 放一张测试求助单。房主发单后已经移动了两格。
$data = [System.Text.Json.JsonDocument]::Parse(@'
{"save":"test-farm","time":930,"host":{"map":"Farm","x":22,"y":8},"help":{"id":"offline-42","at":{"map":"Farm","x":20,"y":8}}}
'@)
$server.Publish($data.RootElement)
$previousTmp = $env:TMPDIR
$testTmp = [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot ([guid]::NewGuid().ToString('N')))).FullName
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    # 离线监听桩持有自己的临时锁，不与玩家当前使用的控制器竞争。
    $env:TMPDIR = $testTmp
    $env:STARDEW_TEST_JRP = "127.0.0.1:$port"
    python -B -X utf8 -m unittest -v test_farm_help
    if ($LASTEXITCODE -ne 0) { throw 'Stardew bridge smoke test failed' }
    $extra = [System.Text.Json.JsonDocument]::Parse($potFrame)
    $server.Publish($extra.RootElement)
    @'
from jizaihou.protocol.jrp import JrpLoopbackClient
import os
client = JrpLoopbackClient()
endpoint = os.environ["STARDEW_TEST_JRP"]
assert client.handshake(endpoint)["inspect_only"] is True
v = client.inspect(endpoint)["value"]
assert v["save"] == "test-farm" and v["time"] == 930 and v["host"] == v["help"]["at"]
assert v["help"]["to"] == "p3" and v["pots"]["baitCount"] == 2
assert v["preview"]["buildings"] == [] and v["potResult"] == "指定笼 21,8"
print("StardewBridge extended read-only JRP frame passed.")
'@ | python -B -X utf8 -
    if ($LASTEXITCODE -ne 0) { throw 'Extended frame failed' }
    $completed = [System.Text.Json.JsonDocument]::Parse($orderFrame)
    $server.Publish($completed.RootElement)
    @'
import os
from stardew_plugin import Stardew
frame = Stardew(os.environ["STARDEW_TEST_JRP"]).host()
assert frame["potReceipt"] == dict(id=frame["help"]["id"], seat="p3", text="指定笼 21,8")
print("F5 split-screen receipt via JRP passed.")
'@ | python -B -X utf8 -
    if ($LASTEXITCODE -ne 0) { throw 'F5 round trip failed' }
} finally {
    $env:TMPDIR = $previousTmp
    Remove-Item Env:STARDEW_TEST_JRP
    $data.Dispose()
    if ($extra) { $extra.Dispose() }
    if ($completed) { $completed.Dispose() }
    Pop-Location
    [IO.File]::Delete((Join-Path $testTmp 'stardew-trio-crew.lock'))
    [IO.Directory]::Delete($testTmp)
}
