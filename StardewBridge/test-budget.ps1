param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$trees = foreach ($name in 'Budget.cs','Seats.cs','Actions.cs','Casino.cs') {
    $path = Join-Path $PSScriptRoot $name
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
        [IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BudgetCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees[0,1,3],[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
$result = $build.Emit([IO.Stream]::Null)
if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
Write-Output 'Budget compiled against installed game and SMAPI.'

# 运行实际的按钮派发逻辑。配置、菜单、请求文件和扣款计数仅存在于内存里。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using StardewModdingAPI;
using StardewValley;

namespace StardewModdingAPI {
    public static class Context { public static bool IsMainPlayer=true, IsSplitScreen=true, IsWorldReady=true; public static int ScreenId; }
    public record IModHelper(string Json) {
        public T ReadConfig<T>()=>JsonSerializer.Deserialize<T>(Json);
    }
}
namespace StardewValley.Menus {
    public class BobberBar {}
    public class ClickableComponent {
        public ClickableComponent(int x)=>bounds=new(x);
        public record Box(int Left) {
            public (int X,int Y) Center=>(Left,0);
            public bool Contains((int X,int Y) p)=>p==Center;
        }
        public Box bounds;
    }
}
namespace StardewValley.Minigames {
    using StardewValley.Menus;
    public class IMinigame {
        public virtual void receiveLeftClick(int x,int y,bool sound) {}
    }
    public class FishingGame:IMinigame {}
    public class Slots:IMinigame {
        private ClickableComponent spinButton10=new(10),spinButton100=new(100),doneButton=new(0);
        public bool spinning, showResult;
        public int currentBet;
        public override void receiveLeftClick(int x,int y,bool sound) {
            if(x==0){Game1.currentMinigame=null;return;}
            spinning=true;
            Game1.player.clubCoins-=(currentBet=x);
        }
    }
    public class CalicoJack:IMinigame {
        private ClickableComponent hit=new(1),stand=new(2),doubleOrNothing=new(3),playAgain=new(4),quit=new(5);
        private int currentBet=100,bustTimer=0;
        private bool showingResultsScreen,highStakes=false;
        private string endTitle="end";
        public const int bet=100, cardState_up=0;
        public List<int[]> playerCards=new(){new[]{5,0},new[]{6,0}};
        public bool playButtonsActive()=>!showingResultsScreen;
        public override void receiveLeftClick(int x,int y,bool sound) {
            if (x==1) playerCards.Add(new[]{2,0});
            else if(x==2){showingResultsScreen=true;Game1.player.clubCoins+=currentBet;}
            else if(x==4) Game1.currentMinigame=new CalicoJack();
            else if(x==5) Game1.currentMinigame=null;
            else throw new Exception("unsafe bet");
        }
    }
}
namespace StardewValley {
    public class Object { public string QualifiedItemId, Name, DisplayName; public int Quality, Stack; }
    public class Farmer {
        public string Name="Codex";
        public bool IsLocalPlayer=true;
        public int clubCoins=500;
        public long UniqueMultiplayerID=42;
        public List<Object> Items=new();
        public bool isActive()=>true;
    }
    public class Location { public string NameOrUniqueName="Farm"; }
    public class Event { public string id, playerControlSequenceID; public bool isFestival, playerControlSequence; }
    public class Game1 {
        public static Event CurrentEvent;
        public static Minigames.IMinigame currentMinigame;
        public static Game1 game1=new();
        public static bool paused, HostPaused;
        public bool IsActiveNoOverlay=true;
        public static Farmer player=new();
        public static Farmer MasterPlayer=new(){Name="Host",UniqueMultiplayerID=1}, Other;
        public static Farmer[] getOnlineFarmers()=>Other==null ? new[]{player} : new[]{player,Other};
        public static Farmer GetPlayer(long id,bool online)=>player;
        public static object activeClickableMenu=new();
        public static Location currentLocation=new();
        public static class Date { public static int TotalDays=1; }
    }
}
namespace StardewBridge {
    using StardewValley.Minigames;
    class Booths {
        public static void ReleaseFrame(){}
        public void AfterTick(){}
        public bool Busy;
        public static int Ticks;
        public void Tick(){ Ticks++; }
        public void Stop(){ Busy=false; }
        public virtual object Read()=>null;
        public string Run(string op,JsonElement args){ Busy=true;return "started"; }
    }
    class Festivals:Booths {}
    class FairGames:Booths {}
    static class Admission {
        public static object Read(Casino casino)=>null;
        public static string Run(Casino casino,JsonElement args)=>throw new Exception("wrong panel");
    }
    class Arcade:Booths {
        public override object Read()=>Game1.currentMinigame?.GetType()==typeof(IMinigame) ?
            new { actions=new[]{new {op="arcade.run",label="run",args=new{},confirm=true}} } : null;
    }
    static class File {
        public static string Request;
        public static bool Exists(string path)=>Request!=null;
        public static string ReadAllText(string path)=>Request;
        public static void Delete(string path)=>Request=null;
    }
    class EmptyPanel {
        public static void Tick(){}
        public static void Reset(){}
        public static object Read()=>null;
        public static string Run(string op,JsonElement args)=>throw new Exception("wrong panel");
    }
    class Delivery:EmptyPanel {}
    class Workshop:EmptyPanel {}
    class House:EmptyPanel {}
    class Social:EmptyPanel {}
    static class Construction {
        public static int Charges;
        public static void Reset(){}
        public static object Read()=>Budget.Blocked(100)==null
            ? new { actions=new[]{new { op="build.upgrade", label="测试", args=new{}, confirm=true }} } : null;
        public static string Run(string op,JsonElement args){ Charges++; return "charged"; }
    }
    public static class BudgetCases {
        static void Check(bool ok,string name){ if(!ok) throw new Exception(name); }
        static bool Allowed(int amount)=>Budget.Blocked(amount)==null;
        static string Button(string seat="p2"){
            Actions.Update(false);
            return JsonSerializer.SerializeToElement(Actions.Snapshot()).GetProperty("players")
                .GetProperty(seat).GetProperty("buttons")[0].GetProperty("id").GetString();
        }
        static JsonElement View(){
            Actions.Update(false);
            return JsonSerializer.SerializeToElement(Actions.Snapshot()).GetProperty("players").GetProperty("p2");
        }
        static string Find(string op){
            foreach (var row in View().GetProperty("buttons").EnumerateArray())
                if (row.GetProperty("op").GetString()==op) return row.GetProperty("id").GetString();
            return null;
        }
        static void Send(string id,bool confirmed=true){
            File.Request=JsonSerializer.Serialize(new { id, confirmed, request="test",
                expires=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()+7000 });
            Actions.Update(false);
        }
        public static void Run(){
            Budget.Load(new IModHelper("{}"));
            Check(Allowed(int.MaxValue),"P1 default and host name precedence");
            Context.IsMainPlayer=false;
            Check(!Allowed(1) && Allowed(0) && Allowed(-50),"P2 default and refunds");
            Game1.player.Name="Gemini";
            Check(!Allowed(1),"P3 default");
            Budget.Load(new IModHelper("{\"P1\":200,\"P2\":100,\"P3\":50}"));
            Check(Allowed(50) && !Allowed(51),"P3 exact limit");
            Context.IsMainPlayer=true;
            Check(Allowed(200) && !Allowed(201),"P1 exact limit");
            Context.IsMainPlayer=false;
            Game1.player.Name="Other";
            Check(!Allowed(1),"unknown seat");
            Game1.player.Name="Codex";
            Check(Allowed(100) && !Allowed(101),"P2 exact limit");
            var previous=Button();
            Game1.activeClickableMenu=new();
            Send(previous);
            Check(Construction.Charges==0,"stale menu");
            Send(Button(),false);
            Check(Construction.Charges==0,"missing confirmation");
            var first=Button();
            Send(first); Send(first);
            Check(Construction.Charges==1,"confirmed button charged only once");
            Send(Button());
            Check(Construction.Charges==2,"per transaction, not cumulative");
            var before=Button();
            Budget.Load(new IModHelper("{\"P2\":99}"));
            Send(before);
            Check(Construction.Charges==2,"old button rejected after lower limit");
            Budget.Load(new IModHelper("{\"P2\":-2}"));
            Check(!Allowed(1) && Allowed(0),"invalid negative does not unlock spending");
            Budget.Load(new IModHelper("{\"P2\":-1}"));
            Check(Allowed(int.MaxValue),"explicit unlimited");
            Budget.Load(new IModHelper("{\"Names\":{\"p4\":\"青禾\"},\"P2\":999,\"P3\":999,\"P4\":100}"));
            Check(!Allowed(1),"explicit P4 replaces default P2");
            Game1.player.Name="Gemini"; Check(!Allowed(1),"explicit P4 replaces default P3");
            Game1.player.Name="青禾"; Check(Allowed(100) && !Allowed(101),"P4 exact limit");
            Send(Button("p4"));
            Check(Construction.Charges==3,"P4 command routed and charged once");
            var stale=Button("p4");
            Game1.player.UniqueMultiplayerID++;
            Send(stale);
            Check(Construction.Charges==3,"new player cannot inherit stale token");
            Send(Button("p4"));
            Check(Construction.Charges==4,"reconnected P4 can obtain a fresh token");
            Game1.player.IsLocalPlayer=false; Check(!Allowed(1),"not local"); Game1.player.IsLocalPlayer=true;
            Context.IsSplitScreen=false; Check(!Allowed(1),"not split-screen"); Context.IsSplitScreen=true;
            Game1.Other=new Farmer{Name="青禾",UniqueMultiplayerID=90};
            Check(!Allowed(1),"ambiguous online name");
            Check(!JsonSerializer.SerializeToElement(Actions.Snapshot()).GetProperty("players").TryGetProperty("p4",out _),
                "ambiguous screen removed from snapshot");
            Game1.Other=null; Game1.MasterPlayer.Name="青禾"; Check(!Allowed(1),"no host impersonation");
            Game1.MasterPlayer.Name="Host";
            Budget.Load(new IModHelper("{\"Names\":{\"p4\":\"青禾\"}}"));
            Check(!Allowed(1),"P4 defaults to zero");
            Budget.Load(new IModHelper("{\"Names\":{\"p2\":\"青禾\",\"p4\":\"青禾\"},\"P2\":999,\"P4\":999}"));
            Check(!Allowed(1),"duplicate configured name blocked");
            Budget.Load(new IModHelper("{\"Names\":{\"p4\":\"  \"},\"P4\":999}"));
            Game1.player.Name="  "; Check(!Allowed(1),"blank name blocked");
            Budget.Load(new IModHelper("{\"Names\":{},\"P2\":999}"));
            Game1.player.Name="Codex"; Check(!Allowed(1),"empty mapping is not legacy config");
            Budget.Load(new IModHelper("{\"Names\":{\"p2\":\"月\",\"p3\":\"星\",\"p4\":\"青禾\"},\"P2\":8,\"P3\":9,\"P4\":-1}"));
            Game1.player.Name="月"; Check(Allowed(8) && !Allowed(9),"custom P2");
            Game1.player.Name="星"; Check(Allowed(9) && !Allowed(10),"custom P3");
            Game1.player.Name="青禾"; Check(Allowed(int.MaxValue),"custom P4");
            Budget.Load(new IModHelper("{}"));
            Game1.player.Name="Codex"; Game1.activeClickableMenu=null;
            Game1.currentMinigame=new Slots();
            Check(Find("casino.spin")==null,"default zero casino authorization");
            Budget.Load(new IModHelper("{\"ClubCoins\":{\"p2\":110}}"));
            var bet=Find("casino.spin");
            Game1.player.clubCoins++;
            Send(bet);Check(Game1.player.clubCoins==501,"balance change invalidates quote");
            bet=Find("casino.spin"); Game1.currentMinigame=new Slots();Send(bet);
            Check(Game1.player.clubCoins==501,"same kind, different machine");
            bet=Find("casino.spin");Send(bet,false);Check(Game1.player.clubCoins==501,"casino confirmation required");
            bet=Find("casino.spin");Send(bet);Send(bet);
            Check(Game1.player.clubCoins==491 && Find("casino.spin")==null,"spin debits once only");
            ((Slots)Game1.currentMinigame).spinning=false;
            Check(View().GetProperty("panels").GetProperty("casino").GetProperty("last").GetString().Contains("-10"),"loss settlement");
            Send(Find("casino.quit"));
            Game1.currentMinigame=new CalicoJack();
            Send(Find("casino.hit")); Send(Find("casino.stand"));
            Check(Game1.player.clubCoins==591 && Find("casino.again")==null,"per-hand charge, no replenishment on win");
            Send(Find("casino.quit"));Check(Game1.currentMinigame==null,"quit even when out of budget");
            Game1.currentMinigame=new Slots();Check(Find("casino.spin")==null,"cumulative limit across games");
            Actions.BeginDay();Check(Find("casino.spin")!=null,"day reset");
            Game1.currentMinigame=new IMinigame();
            var run=Find("arcade.run");
            Game1.game1.IsActiveNoOverlay=false; Send(run);
            Check(File.Request!=null && Booths.Ticks==0,"new request waits for focus");
            Game1.game1.IsActiveNoOverlay=true; Actions.Update(false); Actions.Tick(false);
            Check(Booths.Ticks==1 && Find("play.stop")!=null && Find("arcade.run")==null,"single command while busy");
            Game1.game1.IsActiveNoOverlay=false; Actions.Tick(false); Game1.game1.IsActiveNoOverlay=true; Actions.Tick(false);
            Check(Booths.Ticks==1 && Find("play.stop")==null,"never resume after focus loss");
            Send(Find("arcade.run"));Actions.StopAll();Actions.Tick(false);
            Check(Booths.Ticks==1 && Find("play.stop")==null,"global stop");
            Send(Find("arcade.run"));Send(Find("play.stop"),false);Actions.Tick(false);
            Check(Booths.Ticks==1,"seat stop");
            Send(Find("arcade.run"));Actions.Tick(true);Actions.Tick(false);
            Check(Booths.Ticks==1,"pause");
            Send(Find("arcade.run")); Game1.currentMinigame=new IMinigame(); Actions.Tick(false);
            Check(Booths.Ticks==1,"game switch");
            Send(Find("arcade.run")); Game1.activeClickableMenu=new(); Actions.Tick(false);
            Check(Booths.Ticks==1,"menu switch");
        }
    }
}
'@
$suite = @($trees) + [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BudgetOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$suite,[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..9],$options)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.BudgetCases')
$cases::Run()
# SMAPI 写回配置前使用 Newtonsoft 读取。只给 P4 不能与缺省 P2、P3 合并。
$context = [System.Runtime.Loader.AssemblyLoadContext]::new('SMAPI-JSON', $true)
try {
    $json = $context.LoadFromAssemblyPath((Join-Path $Game 'smapi-internal\Newtonsoft.Json.dll')).GetType('Newtonsoft.Json.JsonConvert')
    $deserialize = $json.GetMethod('DeserializeObject', [type[]]@([string], [type]))
    $type = $cases.Assembly.GetType('StardewBridge.Budget')
    $only = $deserialize.Invoke($null, @('{"Names":{"p4":"青禾"}}', $type))
    $legacy = $deserialize.Invoke($null, @('{"P2":13}', $type))
    if ($only.Names.Count -ne 1 -or $only.Names['p4'] -ne '青禾' -or $legacy.Names.Count -ne 2 -or $legacy.P2 -ne 13) {
        throw 'SMAPI seat config replacement or compatibility'
    }
} finally { $context.Unload() }
Write-Output 'Seat limits, menu changes and one-use authorizations passed offline.'
