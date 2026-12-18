param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml','MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$src = foreach($name in 'Festivals.cs','Booths.cs') {
    $path = Join-Path $PSScriptRoot $name
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('FestivalsCheck',[Microsoft.CodeAnalysis.SyntaxTree[]]$src,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Festivals compilation failed' }
Write-Output 'Festivals and Booths compiled against installed game and SMAPI.'

# 只模拟节庆的菜单、锁和临时鱼竿。断言操作只发出玩家输入，不自行给分、回赠物品或答复邀请。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Tools;

namespace StardewModdingAPI { public static class Context { public static bool IsWorldReady = true; } }
namespace xTile.Dimensions { public record Location(int X,int Y); }
namespace StardewValley
{
    public class Ref<T> { public T Value; }
    public enum ProposalType { Gift, Dance }
    public enum ProposalResponse { None, Accepted, Rejected }
    public class Proposal
    {
        public Ref<Farmer> sender = new(), receiver = new();
        public Ref<ProposalType> proposalType = new();
        public Ref<ProposalResponse> response = new();
        public Ref<bool> canceled = new();
    }
    public class Team
    {
        public Proposal In, Out;
        public Proposal GetIncomingProposal()=>In;
        public Proposal GetOutgoingProposal()=>Out;
        public List<Item> grangeDisplay = new(new Item[9]);
        public Mutex grangeMutex = new();
    }
    public class Mutex
    {
        public bool Held, Locked;
        public bool IsLockHeld()=>Held;
        public bool IsLocked()=>Locked || Held;
    }
    public class Farmer
    {
        public long UniqueMultiplayerID;
        public string Name;
        public Team team = new();
        public Point TilePoint, StandingPixel;
        public int FacingDirection, festivalScore, Asks, Casts;
        public float Stamina = 200;
        public bool IsLocalPlayer = true, CanMove = true, UsingTool, Moving, Online = true;
        public Ref<bool> hidden = new();
        public Ref<Farmer> dancePartner = new();
        public List<Item> Items = new();
        public int MaxItems => Items.Count;
        public GameLocation currentLocation = Game1.currentLocation;
        public Item TemporaryItem, CurrentTool;
        public bool isMoving()=>Moving;
        public bool isActive()=>Online;
        public bool checkAction(Farmer me, GameLocation map)
        {
            Asks++;
            Game1.activeClickableMenu = new DialogueBox { isQuestion = true };
            return true;
        }
        public Point GetToolLocation()=>StandingPixel;
        public void BeginUsingTool(){Casts++;UsingTool=true;}
    }
    public class GameLocation
    {
        public List<Farmer> farmers = new();
        public bool Fishable = true;
        public bool canFishHere()=>Fishable;
        public bool isTileOnMap(int x, int y)=>x>=0 && y>=0;
        public bool isTileFishable(int x, int y)=>x==10 && y==12;
        public int getTileIndexAt(int x, int y, string layer,string sheet)=>x==9 && y==10 ? 350 : -1;
    }
    public class Event
    {
        public string id, playerControlSequenceID;
        public bool isFestival = true, playerControlSequence = true, grangeJudged, Permit = true;
        public int grangeScore = -1000, festivalTimer, Opens, Leaves;
        public bool isSpecificFestival(string name)=>isFestival && name==id;
        public bool checkAction(xTile.Dimensions.Location t, int v, Farmer me) {Opens++;return true;}
        public bool TryStartEndFestivalDialogue(Farmer me) {Leaves++;return true;}
        public bool canPlayerUseTool()=>Permit;
    }
    public class Item
    {
        public string QualifiedItemId = "(O)24";
        public string DisplayName => QualifiedItemId;
        public int Stack = 1, Quality;
        public bool IsRecipe;
        public bool canStackWith(Item other)=>QualifiedItemId==other.QualifiedItemId && Quality==other.Quality;
        public int maximumStackSize()=>999;
    }
    public static class Game1
    {
        public static Farmer player;
        public static Event CurrentEvent;
        public static GameLocation currentLocation = new();
        public static object activeClickableMenu, currentMinigame;
        public static bool dialogueUp, IsMultiplayer = true;
        public static KeyboardState oldKBState;
        public static int viewport;
        public static bool IsFading()=>false;
    }
    public static class Utility { public static bool highlightSmallObjects(Item i)=>i!=null && i.QualifiedItemId.StartsWith("(O)"); }
}
namespace StardewValley.Tools
{
    public class FishingRod: Item
    {
        public int Hooks;
        public bool isNibbling, isFishing, hit, pullingOutOfWater, fishCaught, isReeling;
        public bool inUse()=>isFishing;
        public void DoFunction(GameLocation map, int x, int y, int n, Farmer me){Hooks++;}
    }
}
namespace StardewValley.Menus
{
    public class BobberBar { public float distanceFromCatching; public bool fadeOut, handledFishResult; }
    public class Dialogue { public Farmer speaker; }
    public class DialogueBox { public bool isQuestion; public Dialogue characterDialogue; public string text; public string getCurrentString()=>text; }
    public record Slot(Rectangle bounds);
    public class InventoryMenu
    {
        public List<Item> actualInventory;
        public List<Slot> inventory = new();
        public Func<Item,bool> highlightMethod = Utility.highlightSmallObjects;
        public InventoryMenu(List<Item> items,int y)
        {
            actualInventory=items;
            for(int i=0;i<items.Count;i++) inventory.Add(new Slot(new Rectangle(i,y,1,1)));
        }
        public int getInventoryPositionOfClick(int x,int y)=>inventory.FindIndex(s=>s.bounds.Contains(x,y));
    }
    public class StorageContainer
    {
        public InventoryMenu inventory, ItemsToGrabMenu;
        public Slot okButton = new(new Rectangle(0,2,1,1));
        public Item heldItem;
        public int Clicks;
        public bool IgnoreSecond;
        public StorageContainer(Farmer me)
        {
            inventory=new(me.Items,0);
            ItemsToGrabMenu=new(new List<Item>(me.team.grangeDisplay),1);
        }
        public object GetChildMenu()=>null;
        public bool readyToClose()=>heldItem==null;
        public void receiveRightClick(int x,int y)
        {
            Clicks++;
            var src=inventory.actualInventory[x];
            heldItem=new Item{QualifiedItemId=src.QualifiedItemId,Quality=src.Quality};
            src.Stack--;
        }
        public void receiveLeftClick(int x,int y)
        {
            Clicks++;
            if(y==2){Game1.activeClickableMenu=null;return;}
            var list=y==0?inventory.actualInventory:ItemsToGrabMenu.actualInventory;
            if(heldItem==null) {heldItem=list[x];list[x]=null;}
            else if(!IgnoreSecond)
            {
                if(list[x]==null) list[x]=heldItem; else list[x].Stack+=heldItem.Stack;
                heldItem=null;
            }
            if(y==1)Game1.player.team.grangeDisplay[x]=list[x];
        }
    }
}
namespace StardewBridge
{
    public static class Booths
    {
        public static int Frames;
        public static bool PressBar(BobberBar b){Frames++;return true;}
    }
    public static class FestivalChecks
    {
        static int checks;
        static readonly Festivals f = new();
        static void Check(bool condition,string label){if(!condition)throw new Exception(label);checks++;}
        static JsonElement View()=>JsonSerializer.SerializeToElement(f.Read());
        static JsonElement Find(string op)
        {
            foreach(var button in View().GetProperty("actions").EnumerateArray())
                if(button.GetProperty("op").GetString()=="festival."+op)
                    return button.GetProperty("args");
            return default;
        }
        static bool Has(string op)=>Find(op).ValueKind==JsonValueKind.Object;
        static string Act(string op)=>f.Run("festival."+op,Find(op));
        public static int Run()
        {
            var a=Game1.player=new Farmer{Name="A",UniqueMultiplayerID=1,TilePoint=new(10,10),StandingPixel=new(672,672)};
            var b=new Farmer{Name="B",UniqueMultiplayerID=2,TilePoint=new(10,11)};
            Game1.currentLocation.farmers.AddRange(new[]{a,b});
            Check(f.Read()==null,"no festival");
            var e=Game1.CurrentEvent=new Event{id="spring24",playerControlSequenceID="flowerFestival"};
            var invite=Find("dance");
            Check(invite.GetRawText()==Find("dance").GetRawText(),"stable invitation");
            b.hidden.Value=true; Check(!Has("dance"),"hidden"); b.hidden.Value=false;
            b.dancePartner.Value=a; Check(!Has("dance"),"already paired"); b.dancePartner.Value=null;
            b.Online=false; Check(!Has("dance"),"offline"); b.Online=true;
            b.TilePoint=new(10,12); f.Run("festival.dance",invite);
            Check(b.Asks==0,"stale distance"); b.TilePoint=new(10,11);
            Game1.player=b; f.Run("festival.dance",invite); Check(a.Asks==0 && b.Asks==0,"wrong screen"); Game1.player=a;
            Act("dance"); f.Run("festival.dance",invite);
            Check(b.Asks==1 && a.team.Out==null && a.dancePartner.Value==null,"one local question only");
            Game1.activeClickableMenu=null;
            var proposal=a.team.In=new Proposal();
            proposal.sender.Value=b;proposal.receiver.Value=a;proposal.proposalType.Value=ProposalType.Dance;
            Act("accept");
            Check(!Has("dance") && proposal.response.Value==ProposalResponse.None,"no remote consent");
            a.team.In=null;a.team.Out=proposal;
            Check(!Has("dance"),"pending"); Check(!Has("leave"),"proposal blocks departure"); a.team.Out=null;
            Check(Has("leave"),"each player can ready up at the dance");
            e=Game1.CurrentEvent=new Event{id="spring13",playerControlSequenceID="eggFestival"};
            var leave=Find("leave");
            e.playerControlSequenceID="eggHunt";f.Run("festival.leave",leave);
            Check(!Has("leave") && e.Leaves==0,"no leaving the egg hunt");
            e.festivalTimer=28500;a.festivalScore=3;
            Check(View().GetProperty("score").GetInt32()==3 && View().GetProperty("remainingMs").GetInt32()==28500,"native egg count and clock");
            e.festivalTimer=0;a.festivalScore=0;
            e.playerControlSequenceID="eggFestival";Act("leave");
            Check(e.Leaves==1,"one local ready request");
            e=Game1.CurrentEvent=new Event{id="fall16",playerControlSequenceID="fair"};
            var open=Find("open");
            a.team.grangeMutex.Locked=true; f.Run("festival.open",open);
            Check(e.Opens==0 && !Has("leave"),"someone else's lock");
            a.team.grangeMutex.Locked=false; Act("open"); Check(e.Opens==1,"native open");
            var stack=new Item{Stack=3,Quality=2};
            a.Items.AddRange(new[]{stack,new Item{IsRecipe=true},new Item{QualifiedItemId="(T)Rod"}});
            var menu=new StorageContainer(a); Game1.activeClickableMenu=menu;
            Check(!Has("put"),"lock required"); a.team.grangeMutex.Held=true;
            Check(View().GetProperty("actions").GetArrayLength()==2,"only stack and close");
            var put=Find("put");
            a.Items[0]=new Item{Stack=3,Quality=2}; f.Run("festival.put",put); Check(menu.Clicks==0,"identical replacement");
            a.Items[0]=stack; stack.Quality=4; f.Run("festival.put",put); Check(menu.Clicks==0,"quality change"); stack.Quality=2;
            Game1.oldKBState=new KeyboardState(Keys.LeftShift); Check(!Has("put"),"shift"); Game1.oldKBState=default;
            menu.heldItem=stack; Check(!Has("put"),"held item"); menu.heldItem=null;
            menu.ItemsToGrabMenu.actualInventory[1]=stack;Check(!Has("put"),"sync mismatch");menu.ItemsToGrabMenu.actualInventory[1]=null;
            Act("put");f.Run("festival.put",put);
            Check(stack.Stack==2 && menu.Clicks==2 && a.team.grangeDisplay[0]?.Stack==1 && menu.heldItem==null,"one from stack");
            e.grangeScore=15;Check(!Has("take") && !Has("put") && !Has("leave"),"judging");
            e.grangeJudged=true;Check(Has("take") && !Has("put"),"collect only after judging");
            e.grangeScore=-1000;e.grangeJudged=false;
            var take=Find("take"); Game1.activeClickableMenu=null; a.team.grangeMutex.Held=false;
            Check(!Has("leave"),"collect before leaving");
            a.team.grangeMutex.Held=true;Game1.activeClickableMenu=menu;stack.Stack=999;
            f.Run("festival.take",take); Check(menu.Clicks==2 && !Has("take"),"no room");
            stack.Stack=2; Act("take"); Check(stack.Stack==3 && a.team.grangeDisplay[0]==null && menu.Clicks==4,"merge back");
            menu.IgnoreSecond=true;Check(Act("put").Contains("未确认") && menu.heldItem!=null && !Has("put"),"partial move");
            menu.receiveLeftClick(0,0);menu.IgnoreSecond=false;menu.receiveLeftClick(0,0);
            Act("close");Check(Game1.activeClickableMenu==null,"close");
            a.team.grangeMutex.Held=false;
            e.grangeJudged=true;e.grangeScore=86; Check(View().GetProperty("score").GetInt32()==86,"native score");
            e.grangeScore=-100;a.festivalScore=17;var result=View();
            Check(result.GetProperty("score").GetInt32()==86 && result.GetProperty("tokens").GetInt32()==17,"settlement keeps actual score");
            Act("leave");Check(e.Leaves==1,"leave cleared");
            Game1.CurrentEvent=null;Check(View().GetProperty("phase").GetString()=="left","exit");
            e=Game1.CurrentEvent=new Event{id="winter8",playerControlSequenceID="iceFishing",festivalTimer=18000};
            Check(!Has("leave"),"no leaving ice fishing");
            a.festivalScore=0;
            var rod=new FishingRod();a.CurrentTool=rod;
            Check(!Has("cast"),"personal rod blocked");a.TemporaryItem=rod;
            Check(!Has("cast") && View().GetProperty("nearestHole").GetProperty("y").GetInt32()==12,"locate ice hole, reject bad aim");
            a.FacingDirection=2;
            var cast=Find("cast");
            a.Moving=true; Check(!Has("cast"),"moving"); a.Moving=false;
            a.Stamina=1; Check(!Has("cast"),"exhausted");a.Stamina=200;
            Game1.currentLocation.Fishable=false;f.Run("festival.cast",cast);
            Check(a.Casts==0,"nonfishable");Game1.currentLocation.Fishable=true;
            Game1.currentMinigame=new object();Check(f.Read()==null,"not the fair booth");Game1.currentMinigame=null;
            Act("cast");Check(f.Busy && a.Casts==1,"cast once");
            f.Tick();Check(rod.Hooks==0,"wait");
            rod.isNibbling=rod.isFishing=true;
            f.Tick();f.Tick();Check(rod.Hooks==1 && a.festivalScore==0,"one hook, no score injection");
            Game1.activeClickableMenu=new BobberBar();f.Tick();Check(Booths.Frames==1,"bar input");
            f.Stop(); f.Tick();Check(!f.Busy && Booths.Frames==1,"cancel");
            Act("reel");f.Tick();Check(Booths.Frames==2,"assist current bar");
            Game1.activeClickableMenu=new BobberBar();f.Tick();Check(!f.Busy && Booths.Frames==2,"menu replaced");
            Act("reel");a.TemporaryItem=new FishingRod();f.Tick();Check(!f.Busy && Booths.Frames==2,"rod changed");
            a.TemporaryItem=rod;Act("reel");Game1.CurrentEvent=null;f.Tick();
            Check(!f.Busy && Booths.Frames==2,"festival changed");Game1.CurrentEvent=e;Act("reel");
            e.festivalTimer=0;f.Tick();Check(!f.Busy && Booths.Frames==2,"timer expiry");
            Game1.activeClickableMenu=null; a.festivalScore=1;
            Check(View().GetProperty("score").GetInt32()==1 && !Has("cast"),"festival count after timer");
            var awards=new DialogueBox { characterDialogue=new(){speaker=new Farmer{Name="Lewis"}},text="winner" };
            Game1.activeClickableMenu=awards;View();View();
            awards.text="";View();awards.text="prize";a.festivalScore=0;
            Check(View().GetProperty("announcement").GetString()=="winner\nprize","keep both announcements once");
            Game1.CurrentEvent=null; Check(View().GetProperty("lastResult").GetProperty("score").GetInt32()==1,"retained result");
            Check(View().GetProperty("status").GetString().Contains("winner"),"keep announcement after leaving");
            return checks;
        }
    }
}
'@

$tests = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('FestivalsOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($src[0],$tests),[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..9],$options)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) {
    $result.Diagnostics | ForEach-Object { $_.ToString() }
    throw 'Festivals offline test compilation failed'
}
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll'))
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.FestivalChecks')
Write-Output "$($cases::Run()) festival checks passed."
