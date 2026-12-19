$ErrorActionPreference = 'Stop'
$dll = Join-Path $PSScriptRoot 'dist\StardewBridge\StardewBridge.dll'
# 在内存中给真实 ModEntry 源码传入模拟按键，游戏本身不加载。
$entry = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ModEntry.cs'))
$order = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'PotOrder.cs'))
$budget = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Budget.cs'))
$seats = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Seats.cs'))
$stubs = @'
namespace Microsoft.Xna.Framework {
    public record struct Vector2(int X,int Y);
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
    public enum SButton { F6, F7, F5, F9, LeftAlt, RightAlt, LeftShift, RightShift, LeftControl, RightControl }
    public static class Context { public static bool IsWorldReady=true, IsPlayerFree=true, IsMainPlayer=true, IsSplitScreen=true; }
    public static class Constants { public const string SaveFolderName="test-farm"; }
    public abstract class Mod { public abstract void Entry(IModHelper helper); }
    public class IModHelper {
        public string Config="{}";
        public T ReadConfig<T>()=>System.Text.Json.JsonSerializer.Deserialize<T>(Config);
        public IModHelper Events=>this;
        public IModHelper GameLoop=>this;
        public IModHelper Input=>this;
        public Action<object,object> OneSecondUpdateTicked, DayStarted, ReturnedToTitle;
        public Action<object,IModHelper> UpdateTicking, UpdateTicked;
        public uint Ticks;
        public Action<object,IModHelper> ButtonPressed;
        public SButton Button;
        public IModHelper Cursor=>this;
        public (float X,float Y) Tile=(21,8);
        private SButton[] modifiers;
        public bool IsDown(SButton key)=>Array.IndexOf(modifiers,key)>=0;
        public void Press(SButton button,params SButton[] keys){
            Button=button; modifiers=keys; ButtonPressed(this,this);
        }
    }
}
namespace StardewValley {
    public class GameLocation:Game1 {}
    public class Game1 {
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
        public (int X,int Y) TilePoint=>(20,8);
        public bool CanSpawnCharacterHere(Microsoft.Xna.Framework.Vector2 p)=>p.X==20;
        public bool CanItemBePlacedHere(Microsoft.Xna.Framework.Vector2 p)=>p.Y>=8;
        public string NameOrUniqueName=>"Farm";
        public static int timeOfDay=930;
        public static string Message;
        public static void showGlobalMessage(string text){Message=text;}
    }
}
namespace HotkeyTest {
    public class JrpServer {
        public static string Frame;
        public void Start(int port){}
        public void Publish(object frame)=>Frame=System.Text.Json.JsonSerializer.Serialize(frame);
    }
    public static class Actions {
        public static int Stops,LostFocus,Takeovers;
        public static void CancelFarmInput(bool manual=true){if(manual)Takeovers++;else LostFocus++;}
        public static bool Fast, LocalBusy;
        public static void Tick(bool paused){}
        public static void AfterTick(){}
        public static void StopAll(){Stops++;}
        public static void Reset(){}
        public static void BeginDay(){}
        public static void Update(bool paused){}
        public static object Bags()=>new object[0];
        public static object Snapshot()=>null;
    }
    public class BaitChest {
        public int Keep; int x,y;
        public bool BoundTo(int a,int b)=>a==x && b==y;
        public static BaitChest Select(int a,int b,int k)=>new(){Keep=k,x=a,y=b};
        public object Read()=>new {keep=Keep};
        public void Revoke(){}
        public void Supply(int a,int b,Func<bool> active,Action<string> done)=>done("ok");
    }
    public class Depot {
        public bool Valid()=>true;
        public static Depot Select(int x,int y)=>new Depot();
        public object Read()=>new {stamp="depot",map="Farm",x=21,y=8};
        public string Where=>"Farm (21,8)";
    }
    public static class FarmRoutine { public static object Read()=>new { crops=new int[0], pets=0 }; }
    public static class FarmPreview { public static object Read()=>new { buildings=new int[0] }; }
    public static class CrabPots {
        public static int Calls;
        public static object Read()=>new { baitCount=2 };
        public static string Tend(int x,int y,out bool n){n=false;return Tend(x,y);}
        public static string Tend(int x,int y){Calls++; return $"指定笼 {x},{y}";}
    }
}
'@
Add-Type -TypeDefinition ($entry.Replace('namespace StardewBridge;', 'namespace HotkeyTest {') + "`n}`n" +
    "namespace HotkeyTest {`n" + $budget.Replace('namespace StardewBridge;', '') + "`n}`n" +
    "namespace HotkeyTest {`n" + $seats.Replace('namespace StardewBridge;', '') + "`n}`n" +
    "namespace HotkeyTest {`n" + $order.Replace('namespace StardewBridge;', '') + "`n}`n" + $stubs)
$helper = [StardewModdingAPI.IModHelper]::new()
[HotkeyTest.ModEntry]::new().Entry($helper)
$helper.Press('F6')
$normal = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($normal.help.at.x -ne 20 -or !$normal.help.id -or $normal.help.PSObject.Properties['to']) { throw 'F6 compatibility' }
$helper.Press('F6','RightShift')
$p2 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p2.help.to -ne 'p2' -or $p2.help.id -eq $normal.help.id) { throw 'Shift+F6 target' }
$helper.Press('F6','LeftControl')
$p3 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p3.help.to -ne 'p3' -or $p3.help.id -eq $p2.help.id) { throw 'Ctrl+F6 target' }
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
$newPermit=([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id
if (!$newPermit -or $permit -eq $newPermit) {throw 'F7 did not revoke the daily worker session'}
$helper.DayStarted.Invoke($null,$null)
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id -ne $newPermit) {throw 'Day change lost the farm session'}
if ([HotkeyTest.Actions]::Stops -ne 1) { throw 'F7 must stop minigame input' }
if (($null -ne ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help) -or [HotkeyTest.CrabPots]::Calls -ne 1) {
    throw 'F7 did not cancel immediately'
}
$helper.UpdateTicking.Invoke($null,$null)
[StardewValley.Game1]::game1.IsActiveNoOverlay=$false
$helper.UpdateTicking.Invoke($null,$null)
[StardewValley.Game1]::game1.IsActiveNoOverlay=$true
$helper.UpdateTicking.Invoke($null,$null)
$helper.OneSecondUpdateTicked.Invoke($null,$null)
if ([HotkeyTest.Actions]::LostFocus -ne 1) {throw 'A focus change must cancel pending shipment inputs'}
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id -eq $newPermit) {throw 'Lost focus between polls did not invalidate the previous grant'}
$helper.Press('F5')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help.to -ne 'auto') { throw 'F5 auto' }
$helper.Press('F5','LeftShift')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help.to -ne 'p2') { throw 'Shift+F5 target' }
$helper.Press('F5','RightControl')
$ticket = ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help
if ($ticket.to -ne 'p3' -or $ticket.pot.x -ne 21 -or $ticket.at.x -ne 20) { throw 'Ctrl+F5 target' }
if ($ticket.at.y -ne 9) { throw 'A crab pot order must prefer a free bank tile over the occupied host tile' }
$marker = Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$($ticket.id)-p3.ready"
[IO.File]::Open($marker, [IO.FileMode]::CreateNew).Dispose()
try {
    [StardewModdingAPI.Context]::IsMainPlayer = $false
    [StardewValley.Game1]::player.Name = 'Codex'
    $before=[HotkeyTest.Actions]::Takeovers
    $helper.Press('F5')
    if ([HotkeyTest.Actions]::Takeovers -ne $before+1) {throw 'Farmhand input failed to cancel pending shipment inputs'}
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    if ([HotkeyTest.CrabPots]::Calls -ne 1) { throw 'Wrong seat handled the order' }
    [StardewValley.Game1]::player.Name = 'Gemini'
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    [StardewModdingAPI.Context]::IsMainPlayer = $true
    [StardewValley.Game1]::player.Name = 'Host'
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    $orderFrame = [HotkeyTest.JrpServer]::Frame
    $receipt = ($orderFrame | ConvertFrom-Json).potReceipt
    if ([HotkeyTest.CrabPots]::Calls -ne 2 -or $receipt.id -ne $ticket.id -or $receipt.seat -ne 'p3') {
        throw 'Missing, wrong, or repeated pot action'
    }
} finally {
    Remove-Item -LiteralPath $marker
}
$helper.Press('F7')
$cancelled = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($cancelled.help -or $cancelled.potReceipt) { throw 'F7 kept an order' }
$helper.DayStarted.Invoke($null,$null)
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).potResult) { throw 'Pot result leaked into next day' }
$helper.Press('F9')
$helper.Press('F9','LeftShift')
$helper.Press('F5','LeftShift')
$helper.Press('F5','LeftShift','LeftControl')
$helper.Tile=[ValueTuple[float,float]]::new(19,8)
$helper.Press('F5','LeftControl')
$helper.Press('F9','LeftShift','LeftControl')
$board=[HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if (!$board.paused -or $board.orders.Count -ne 2 -or !$board.orders[0].daily -or $board.baitChest.keep -ne 3) {throw 'two orders and shared reserve'}
$helper.Press('F7','LeftControl')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).orders.Count -ne 1) {throw 'withdraw single'}
$helper.DayStarted.Invoke($null,$null)
$day=[HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($day.orders.Count -ne 1 -or $day.help.to -ne 'p2' -or $day.help.id -eq $board.orders[0].ticket.id) {throw 'daily renew'}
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
$custom.Press('F6','LeftShift','RightAlt')
$p4 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p4.help.to -ne 'p4' -or ![StardewValley.Game1]::Message.Contains('青禾')) { throw 'P4 custom F6' }
$custom.Press('F5','RightShift','LeftAlt')
$p4 = [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json
if ($p4.help.to -ne 'p4' -or $p4.orders.Count -ne 1 -or ![StardewValley.Game1]::Message.Contains('青禾')) { throw 'P4 custom F5' }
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
