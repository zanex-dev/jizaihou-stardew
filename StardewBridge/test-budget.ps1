param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$trees = foreach ($name in 'Budget.cs','Seats.cs','Actions.cs','Casino.cs','Admission.cs') {
    $path = Join-Path $PSScriptRoot $name
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
        [IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BudgetCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees[0,1,3,4],[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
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
    static class FarmRoutine { public static object Worker(Farmer me)=>new { x=1,y=2,space=3,water=4 }; }
    static class Neighbors { public static object Read(Farmer me)=>new {available=true}; }
    static class Depot {
        public static object ItemView(StardewValley.Object item,int slot)=>new {slot, id=item.QualifiedItemId,
            name=item.Name,displayName=item.DisplayName,quality=item.Quality,count=item.Stack,safe=true,stamp="bag"};
    }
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
    class Shipping {
        public static int Sold;
        public static bool Path=true, Arrive;
        public (string phase,string reason,int quantity) Result;
        public bool Busy;
        public object Read()=>Game1.currentLocation.NameOrUniqueName=="Bin"?new {busy=Busy,actions=new object[]{
            new {op="ship.walk",label="walk",confirm=true,args=new{}},
            new {op="ship.send",label="send",confirm=true,args=new{shipment=new {id="(O)24",count=3,slot=2,stamp="lot",quantity=1}}}
        }}:null;
        public void Stop()=>Busy=false;
        public string Run(string op, JsonElement args){
            if(op=="ship.send") {Sold++;Result=("completed","shipped",1);}
            else if(!Path)Result=("blocked","no_path",0);
            else {Busy=true; Result=("started","walking",0);}
            return "same display";
        }
        public string Tick(){
            if(!Arrive)return null;
            Result=("completed","arrived",0);Busy=false;return "same display";
        }
    }
    class BinPassage {
        public bool Busy;
        public object Read()=>Game1.currentLocation.NameOrUniqueName=="Bin"?new {actions=new[]{
            new {op="passage.clear",label="open",args=new{},confirm=true}}}:null;
        public void Stop()=>Busy=false;
        public string Run(string op, JsonElement args){Busy=true;return "start";}
        public string Tick() => null;
    }
    class Excursion:Booths {
        public (string phase,string reason,int quantity) Result=>("started","travelling",0);
        public object Read(Farmer me)=>Game1.currentLocation.NameOrUniqueName=="BusStop" ?
            new { fare=500,actions=new[]{new {op="trip.bus",label="buy ticket",args=new{stamp="offer"},confirm=true}} } : null;
        public bool ExpectedMenu()=>Busy && Game1.activeClickableMenu is string s && s=="Bus";
    }
    class Festivals:Booths {
        public (string phase,string reason,int quantity) Result=>Busy ? ("started","hunting",0) : ("completed","egg_limit",4);
        public new void Tick(){base.Tick();if(Game1.currentLocation.NameOrUniqueName=="Eggs") Busy=false;}
        public System.Func<long,(string seat,Festivals controls,Farmer local)> Partner { get; init; }
        public void RaceMenuChanged(object menu,object map){}
        public bool ExpectedMineChange(object lastMenu)=>Busy && Game1.currentLocation.NameOrUniqueName=="MineNext" && Game1.activeClickableMenu==null;
        public void CancelMine(string reason){}
        public override object Read()=>Game1.currentLocation.NameOrUniqueName switch {
            "Eggs" => new { actions=new[]{new {op="festival.eggs",label="hunt",args=new{max=4,key="private"},confirm=true}} },
            "Forest" => new { actions=new[]{new {op="festival.cast",label="one cast",args=new{},confirm=true}} },
            "SkullCave" => new {actions=new object[]{
                new {op="festival.enterexpedition",label="enter",confirm=true,args=new{key="private",noSupplies=false,
                    food=new{id="(O)403",slot=2,count=3,limit=3,stamp="snack"},
                    stairs=new{id="(BC)71",slot=3,count=12,limit=4,stamp="stack"}}},
                new {op="festival.enterdelve",label="enter",confirm=true,args=new{key="other",noSupplies=true}} }},
            _=>null
        };
    }
    class FairGames:Booths {}
    static class Admission {
        public static bool InExitDialogue(object game)=>false;
        public static void Replay(object game)=>throw new Exception("unexpected replay");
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
        static JsonElement Receipt()=>View().GetProperty("receipt");
        static void Send(string id,bool confirmed=true,string request="test"){
            File.Request=JsonSerializer.Serialize(new { id, confirmed, request,
                expires=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()+7000 });
            Actions.Update(false);
        }
        static readonly Dictionary<string,int> Manual=new(){{"p2",2},{"p3",3}};
        static void TeamSend(string op,object team,string routine="current"){
            File.Request=JsonSerializer.Serialize(new { id=Find(op), confirmed=true, request="team-"+op,
                team,routine,expires=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()+7000 });
            Actions.Update(false,false,"current",Manual);
        }
        static void TeamChanged(string phase,string op){
            var row=Receipt();
            Check(row.GetProperty("phase").GetString()==phase && row.GetProperty("reason").GetString()=="team_changed"
                && row.GetProperty("request").GetString()=="team-"+op && Find("play.stop")==null,
                op+" lost team scope before any more input");
        }
        public static void Run(){
            Budget.Load(new IModHelper("{}"));
            Check(Allowed(int.MaxValue),"P1 default and host name precedence");
            Check(Budget.FairGoldLimit()==0 && Budget.FairPrizeLimit()==0,"P1 default does not fund fair stalls");
            Budget.Load(new IModHelper("{\"FairGold\":{\"p1\":100,\"p2\":300},\"FairPrizes\":{\"p2\":600},\"StarTokens\":{\"p2\":42}}"));
            Check(Budget.FairGoldLimit()==100 && Budget.FairPrizeLimit()==0,"unlimited general gold still respects fair limit");
            Context.IsMainPlayer=false;
            Check(Budget.FairGoldLimit()==0 && Budget.FairPrizeLimit()==600 && Budget.WheelLimit()==42,
                "zero general gold limit, separate fair prize and wheel limits");
            Budget.Load(new IModHelper("{\"P2\":200,\"FairGold\":{\"p2\":300},\"FairPrizes\":{\"p2\":-1}}"));
            Check(Budget.FairGoldLimit()==200 && Budget.FairPrizeLimit()==0 && Budget.WheelLimit()==0,
                "fair gold capped by general gold, negative prizes blocked");
            Budget.Load(new IModHelper("{\"P2\":-1,\"StarTokens\":{\"p2\":500}}"));
            Check(Budget.FairGoldLimit()==0 && Budget.FairPrizeLimit()==0,"wheel cannot pay for other fair actions");
            Budget.Load(new IModHelper("{}"));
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
            Check(Budget.Plot("p4","青禾")==null,"missing plot never authorizes field work");
            var label = "{\"p4\":\"青禾\"}";
            void Fields(string plots,string names) =>
                Budget.Load(new IModHelper("{\"Names\":"+names+",\"P4\":100,\"Plots\":"+plots+"}"));
            Fields("{\"p4\":[0,1,300,7]}",label);
            var plot=Budget.Plot("p4","青禾");
            Check(plot is [0,1,300,7] && Allowed(100),"custom field keeps gold bound");
            plot[0]=6;
            Check(Budget.Plot("p4","青禾")[0]==0,"observation cannot edit authorization");
            Check(Budget.Plot("p1","青禾")==null && Budget.Plot("p4","旧名")==null,"host and changed roles blocked");
            foreach(var invalid in new[]{"null","{}","{\"p2\":[1,1,2,2]}","{\"p4\":[0,1,2]}",
                "{\"p4\":[0,1,3,301]}","{\"p4\":[-1,1,3,4]}","{\"p4\":[4,1,3,4]}","{\"p4\":[1,3,2,2]}"}) {
                Fields(invalid,label);
                Check(Budget.Plot("p4","青禾")==null && Allowed(100),"invalid field does not alter manual limit");
            }
            Fields("{\"p2\":[0,0,2,2],\"p4\":[2,2,4,5]}","{\"p2\":\"春\",\"p4\":\"青禾\"}");
            Check(Budget.Plot("p4","青禾")==null,"inclusive boundaries cannot overlap");
            Fields("{\"p4\":[3,4,3,4]}",label);
            Check(Budget.Plot("p4","青禾") is [3,4,3,4],"one tile");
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
            Budget.Load(new IModHelper("{\"Names\":{\"p4\":\"青禾\"},\"P4\":150,\"FairGold\":{\"p4\":100},\"FairPrizes\":{\"p4\":800}}"));
            Check(Budget.FairGoldLimit()==100 && Budget.FairPrizeLimit()==800,"independent P4 fair limits");
            Budget.Load(new IModHelper("{}"));
            Game1.player.Name="Codex"; Game1.activeClickableMenu=null;
            Check(Budget.EggLimit()==0,"default zero egg authorization");
            Check(Budget.StairLimit()==0,"stairs disabled by default");
            Budget.Load(new IModHelper("{\"CavernStairs\":{\"p1\":7,\"p2\":14,\"p3\":-1}}"));
            Check(Budget.StairLimit()==14,"separate per-seat stair budget");
            Game1.player.Name="Gemini";Check(Budget.StairLimit()==0,"negative disables stairs");
            Game1.player.Name="Codex";
            Budget.Load(new IModHelper("{\"CalicoEggs\":{\"p1\":200,\"p2\":20,\"p3\":-1}}"));
            Check(Budget.EggLimit()==20,"per-seat egg cost limit");
            Game1.player.Name="Gemini"; Check(Budget.EggLimit()==0,"negative egg limit disabled");
            Game1.player.Name="Codex";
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
            Game1.currentMinigame=null;Game1.activeClickableMenu=null;
            Game1.currentLocation.NameOrUniqueName="Forest";
            var cast=Find("festival.cast");
            Send(cast,false);Check(Find("play.stop")==null,"personal cast needs consent");
            Send(Find("festival.cast"));
            Game1.activeClickableMenu=new StardewValley.Menus.BobberBar();Actions.Tick(false);
            Check(Booths.Ticks==2 && Find("play.stop")!=null,"ordinary map to bobber bar");
            Actions.StopAll(); Actions.Tick(false);
            Check(Booths.Ticks==2 && Find("play.stop")==null,"F7 stops personal rod");
            Game1.activeClickableMenu=null;
            Send(Find("festival.cast"));Game1.currentLocation=new Location();Actions.Tick(false);
            Check(Booths.Ticks==2 && Find("play.stop")==null,"different water cancels cast");
            Game1.currentLocation.NameOrUniqueName="Forest";
            Send(Find("festival.cast"));var stop=Find("play.stop");
            Game1.currentLocation=new Location{NameOrUniqueName="MineNext"};Actions.Tick(false);
            Check(Booths.Ticks==3 && stop==Find("play.stop"),"keep seat stop through expected floor change");
            Send(stop,false);Actions.Tick(false);
            Check(Booths.Ticks==3 && Find("play.stop")==null,"honor stop queued before expected change");
            Game1.currentLocation=new Location{NameOrUniqueName="BusStop"};
            Check(View().GetProperty("route").GetProperty("fare").GetInt32()==500,"route quoted on this screen");
            var offer=Find("trip.bus");
            Send(offer,false); Check(Find("play.stop")==null,"bus requires affirmative approval");
            Check(Receipt().GetProperty("phase").GetString()=="rejected" &&
                Receipt().GetProperty("reason").GetString()=="confirmation","unconfirmed bus receipt");
            File.Request=JsonSerializer.Serialize(new {id=Find("trip.bus"), confirmed=true, request="old-team",
                routine="revoked",team=new{p2=0,p3=0},expires=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()+7000});
            Actions.Update(false);
            Check(Receipt().GetProperty("phase").GetString()=="rejected" &&
                Find("play.stop")==null,"stale team cannot open ticket dialog");
            Send(Find("trip.bus"));
            Check(Receipt().GetProperty("op").GetString()=="trip.bus" &&
                Receipt().GetProperty("phase").GetString()=="started","ticket is not arrival");
            Game1.activeClickableMenu="Bus";Actions.Tick(false);
            Check(Booths.Ticks==4 && Find("play.stop")!=null,"continue only in the expected ticket dialog");
            Game1.activeClickableMenu="Shop";Actions.Tick(false);
            Check(Booths.Ticks==4 && Find("play.stop")==null,"another menu cancels ticket input");
            Game1.activeClickableMenu=null;
            Send(Find("trip.bus"));Actions.StopAll();Actions.Tick(false);
            Check(Booths.Ticks==4 && Find("play.stop")==null,"F7 cancels trip before first input");
            Send(Find("trip.bus"));Send(Find("play.stop"),false);Actions.Tick(false);
            Check(Booths.Ticks==4 && Find("play.stop")==null,"seat stop cancels trip");
            Send(Find("trip.bus"));Game1.game1.IsActiveNoOverlay=false;Actions.Tick(false);
            Game1.game1.IsActiveNoOverlay=true;Actions.Tick(false);
            Check(Booths.Ticks==4 && Find("play.stop")==null,"trip cannot resume after focus loss");
            Game1.currentLocation.NameOrUniqueName="Bin";
            var ship=Find("ship.send");
            Check(ship!=null,"shipping offer");
            Send(ship,false);Check(Shipping.Sold==0,"shipment confirmation");
            ship=Find("ship.send");Actions.CancelFarmInput();Send(ship);
            Check(Shipping.Sold==0,"manual takeover invalidates pending shipment");
            ship=Find("ship.send");Game1.game1.IsActiveNoOverlay=false;Send(ship);
            Check(Shipping.Sold==0 && File.Request==null,"daily shipment cannot wait for game focus");
            Game1.game1.IsActiveNoOverlay=true;
            Shipping.Path=false;
            Send(Find("ship.walk"));
            Check(Receipt().GetProperty("reason").GetString()=="no_path" &&
                Receipt().GetProperty("phase").GetString()=="blocked","unreachable ship");
            Shipping.Path=true;
            Send(Find("ship.walk"),true,"first");
            var stopFirst=Find("play.stop");
            Check(Receipt().GetProperty("phase").GetString()=="started","walk accepted");
            Shipping.Arrive=true;Actions.Tick(false);Shipping.Arrive=false;
            Check(Receipt().GetProperty("reason").GetString()=="arrived" &&
                Receipt().GetProperty("quantity").GetInt32()==0,"arrival ships nothing");
            Send(Find("ship.walk"),true,"second");
            Send(stopFirst,false,"stale");
            Check(Receipt().GetProperty("phase").GetString()=="rejected" &&
                Find("play.stop")!=null,"old stop cannot cancel another walk");
            Send(Find("play.stop"),false,"cancel");
            Check(Receipt().GetProperty("phase").GetString()=="cancelled" &&
                Receipt().GetProperty("target").GetString()=="second","stop names actual owner");
            var previousButton=Receipt().GetProperty("request").GetString();
            var expired=Find("ship.walk");
            Actions.NativeStarted("p2");
            var midway=JsonSerializer.SerializeToElement(Actions.Snapshot()).GetProperty("players").GetProperty("p2");
            Check(midway.GetProperty("busy").GetBoolean() && midway.GetProperty("buttons").GetArrayLength()==0 &&
                  midway.GetProperty("receipt").GetProperty("request").GetString()==previousButton &&
                  midway.GetProperty("name").GetString()==Game1.player.Name &&
                  midway.GetProperty("focused").GetBoolean(),"native job retains identity and button receipt between updates");
            Check(Find("ship.walk")!=expired,"native job expires previous offer");
            Actions.Revoke("p2");
            Check(!JsonSerializer.SerializeToElement(Actions.Snapshot()).GetProperty("players").TryGetProperty("p2",out _),
                "released screen must disappear");
            Send(Find("ship.walk"));
            Check(JsonSerializer.SerializeToElement(Actions.Snapshot()).GetProperty("players").GetProperty("p2")
                .GetProperty("shipping").GetBoolean(),"walk receipt and current busy reason are atomic");
            Actions.Tick(false);
            Check(Find("play.stop")!=null && Find("ship.send")==null,"can only stop while heading to bin");
            Actions.CancelFarmInput();Actions.Tick(false);
            Check(Find("play.stop")==null,"another seat takes over during shipping");
            var clear=Find("passage.clear");Send(clear,false);
            Check(Find("play.stop")==null,"clearing needs explicit consent");
            Send(Find("passage.clear"));Actions.Tick(false);
            Check(Find("play.stop")!=null,"clearing started");
            Actions.StopAll();Actions.Tick(false);
            Check(Find("play.stop")==null,"F7 interrupts clearing");
            ship=Find("ship.send");Send(ship);
            Check(Receipt().GetProperty("quantity").GetInt32()==1 &&
                Receipt().GetProperty("reason").GetString()=="shipped","shipment quantity comes from verified branch");
            Send(ship);
            Check(Shipping.Sold==1,"one approval can only ship once");
            Game1.currentLocation.NameOrUniqueName="Eggs";
            var eggs=Find("festival.eggs");
            foreach(var row in View().GetProperty("buttons").EnumerateArray())
                if(row.GetProperty("id").GetString()==eggs)
                    Check(row.GetProperty("max").GetInt32()==4,"the egg cap is machine readable");
            Send(eggs,true,"eggs");
            Check(Receipt().GetProperty("reason").GetString()=="hunting","contest started");
            Actions.Tick(false);
            Check(Receipt().GetProperty("quantity").GetInt32()==4 && Receipt().GetProperty("request").GetString()=="eggs","score observed");
            Game1.currentLocation.NameOrUniqueName="SkullCave";
            var trip=View();
            Check(trip.GetProperty("neighbors").GetProperty("available").GetBoolean(),"neighbor snapshot available to this seat");
            int seen=0;
            foreach(var row in trip.GetProperty("buttons").EnumerateArray())
            {
                if(row.GetProperty("op").GetString()=="festival.enterexpedition")
                {
                    Check(!row.GetProperty("noSupplies").GetBoolean() && row.GetProperty("food").GetProperty("stamp").GetString()=="snack" &&
                        row.GetProperty("stairs").GetProperty("limit").GetInt32()==4 && !row.TryGetProperty("args",out _) &&
                        row.GetProperty("confirm").GetBoolean(),"public buttons include both supply descriptions but no private command args");
                    seen++;
                }
                if(row.GetProperty("op").GetString()=="festival.enterdelve")
                {
                    Check(row.GetProperty("noSupplies").GetBoolean() && row.GetProperty("food").ValueKind==JsonValueKind.Null &&
                        row.GetProperty("stairs").ValueKind==JsonValueKind.Null,"no-supplies compatibility");
                    seen++;
                }
            }
            Check(seen==2,"both real button shapes");
            Game1.player.Items.Add(new StardewValley.Object{QualifiedItemId="(O)403",Name="Snack",DisplayName="Snack",Stack=2});
            var item=JsonSerializer.SerializeToElement(Actions.Bags())[0].GetProperty("items")[0];
            Check(item.GetProperty("id").GetString()=="(O)403" && item.GetProperty("slot").GetInt32()==0 &&
                item.GetProperty("safe").GetBoolean() && item.GetProperty("stamp").GetString()=="bag","bag view includes identity and eligibility");

            // 日程跨屏接管要覆盖等待聚焦、游戏内确认、途中和最终出货。不在队内的席位不干预。
            var team=new{p2=2,p3=3};
            Game1.currentLocation=new Location{NameOrUniqueName="BusStop"};
            TeamSend("trip.bus",team,"previous");
            TeamChanged("rejected","trip.bus");
            Game1.game1.IsActiveNoOverlay=false;
            TeamSend("trip.bus",team);
            Check(File.Request!=null,"team can still wait for focus without a takeover");
            Manual["p3"]++;
            Game1.game1.IsActiveNoOverlay=true;
            Actions.Update(false,false,"current",Manual);
            TeamChanged("rejected","trip.bus");
            Manual["p3"]--;
            TeamSend("trip.bus",team);
            Check(Find("play.stop")!=null,"matching team opens ticket only once");
            Game1.activeClickableMenu="Bus";
            int prior=Booths.Ticks;
            Manual["p3"]++;
            Actions.Tick(false,"current",Manual);
            TeamChanged("cancelled","trip.bus");
            Check(Booths.Ticks==prior,"no confirm click after teammate takeover");
            Game1.activeClickableMenu=null;
            Manual["p3"]--;
            Game1.currentLocation=new Location{NameOrUniqueName="SkullCave"};
            TeamSend("festival.enterdelve",team);
            Actions.Tick(false,"next",Manual);
            TeamChanged("cancelled","festival.enterdelve");
            Check(Booths.Ticks==prior,"no more combat input after routine changed");
            Game1.currentLocation=new Location{NameOrUniqueName="Bin"};
            int sold=Shipping.Sold;
            foreach(var wrong in new object[]{null,new{},new{p2=2,p3=4},new{p3=3},new{p2=true},
                    new{p1=0,p2=2},new{p2=-1},new{p2=2,p4=2147483648L}}) {
                TeamSend("ship.send",wrong);
                TeamChanged("rejected","ship.send");
            }
            Check(Shipping.Sold==sold,"invalid or revoked team cannot sell anything");
            TeamSend("passage.clear",team);
            TeamChanged("rejected","passage.clear");
            TeamSend("ship.walk",team);
            Manual["p4"]=1;
            Actions.Tick(false,"current",Manual);
            Check(Find("play.stop")!=null,"unrelated player does not cancel a team trip");
            Manual["p3"]++;
            Shipping.Arrive=true;
            Actions.Tick(false,"current",Manual);
            TeamChanged("cancelled","ship.walk");
            TeamSend("ship.send",team);
            TeamChanged("rejected","ship.send");
            Check(Shipping.Sold==sold,"no sale even on a late walk completion");
            Manual["p3"]--;
            TeamSend("ship.walk",team);
            Send(Find("play.stop"),false,"stop-team-owner");
            Check(Receipt().GetProperty("target").GetString()=="team-ship.walk","no fresh team needed to stop owner");
            TeamSend("ship.send",team);
            Check(Shipping.Sold==sold+1 && Receipt().GetProperty("quantity").GetInt32()==1,"current team ships one");
        }
    }
}
'@
$suite = @($trees[0..3]) + [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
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
