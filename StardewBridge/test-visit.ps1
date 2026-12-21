param([string]$Game="${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference='Stop'
# 驱动真实跨图、行走和走访执行器。送出、拒收及异常扣物都由假 NPC 控制。
$fixture=@'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Locations;
using StardewValley.Menus;
namespace Microsoft.Xna.Framework
{
    public readonly record struct Point(int X,int Y);
    public readonly record struct Vector2(float X,float Y);
}
namespace xTile.Dimensions { public readonly record struct Location(int X,int Y); }
namespace StardewModdingAPI
{
    static class Context
    {
        public static int ScreenId=1;
        public static bool IsWorldReady=true,IsPlayerFree=true,IsSplitScreen=true,IsMainPlayer;
    }
}
namespace StardewValley
{
    [Flags] enum CollisionMask { Buildings=1,Furniture=2,Objects=4,TerrainFeatures=8,LocationSpecific=16,Characters=32 }
    class Net<T> { public T Value; }
    record Warp(int X,int Y,string TargetName,int TargetX,int TargetY)
    { public readonly Net<bool> npcOnly=new(); }
    class DoorList { public readonly Dictionary<Point,string> Pairs=new(); }
    class GameLocation
    {
        public string NameOrUniqueName="Town";
        public readonly List<Farmer> farmers=new();
        public readonly List<NPC> characters=new();
        public readonly List<Warp> warps=new();
        public readonly List<Building> buildings=new();
        public readonly DoorList doors=new();
        public readonly HashSet<Point> Walls=new();
        public int LayerWidth=6,LayerHeight=3;
        public GameLocation Map=>this;
        public GameLocation GetLayer(string layer)=>this;
        public bool isTileOnMap(int x,int y)=>x>=0 && x<LayerWidth && y>=0 && y<LayerHeight;
        public bool isTilePassable(Vector2 p)=>!Walls.Contains(new((int)p.X,(int)p.Y));
        public string doesTileHaveProperty(int x,int y,string key,string layer)=>null;
        public bool IsTileOccupiedBy(Vector2 p,CollisionMask mask,CollisionMask passable=0)=>
            (mask&CollisionMask.Characters)!=0 && characters.Exists(n=>n.TilePoint==new Point((int)p.X,(int)p.Y));
        public bool IsGreenRainingHere()=>false;
        public bool IsWinterHere()=>false;
        public static bool AreStoresClosedForFestival()=>false;
        public Warp getWarpFromDoor(Point p,Farmer who)=>null;
        public bool performAction(string action,Farmer who,xTile.Dimensions.Location at)=>throw new Exception("door");
    }
    class Item
    {
        public string QualifiedItemId="(O)24",ItemId="24",Stamp="a",Name="vegetable",SetFlagOnPickup;
        public int Quality,Stack=2;
        public bool Safe=true,isLostItem;
        public int maximumStackSize()=>999;
        public bool canBeGivenAsGift()=>true;
    }
    class Tool:Item {}
    class Object:Item {}
    class Order { public Func<Farmer,NPC,Item,bool,int> onItemDelivered; }
    class Team { public readonly List<Order> specialOrders=new(); }
    class Friendship { public int Points,GiftsThisWeek,GiftsToday; public bool TalkedToToday; }
    class Farmer
    {
        public long UniqueMultiplayerID=-201;
        public bool IsLocalPlayer=true,CanMove=true,UsingTool,isEating,HasTownKey,Known=true,Proposing,Moving;
        public int health=100,CurrentToolIndex;
        public object controller,TemporaryItem,CursorSlotItem;
        public string spouse;
        public Net<bool> netItemStowed=new();
        public bool isRidingHorse()=>false;
        public bool IsSitting()=>false;
        public bool isMoving()=>Moving;
        public string QuestId;
        public bool hasQuest(string id)=>QuestId==id;
        public bool hasGiftTasteBeenRevealed(NPC npc,string id)=>Known;
        public GameLocation currentLocation;
        public readonly Net<string> homeLocation=new();
        public readonly HashSet<string> mailReceived=new();
        public readonly Dictionary<string,Friendship> friendshipData=new();
        public readonly Dictionary<string,Dictionary<string,int>> giftedItems=new();
        public readonly List<Item> Items=new(){new Tool(),new Object(),null};
        public int MaxItems=>Items.Count;
        public Item CurrentItem=>Items[CurrentToolIndex];
        public Object ActiveObject=>CurrentItem as Object;
        public readonly Team team=new();
        public readonly List<Quests.Quest> questLog=new();
        public Point StandingPixel { get; private set; }=new(32,96);
        public Point TilePoint=>new(StandingPixel.X/64,StandingPixel.Y/64);
        public void Place(int x,int y)=>StandingPixel=new(x*64+32,y*64+32);
    }
    class NPC
    {
        public const int gift_taste_love=0,gift_taste_like=2;
        public string Name="Leah",Mode="accept",displayName="莉亚";
        public bool IsVillager=true,CanSocialize=true,IsInvisible,Birthday,Moving;
        public int Taste=2,Calls;
        public Stack<Dialogue> CurrentDialogue=new();
        public readonly Net<bool> isSleeping=new();
        public GameLocation currentLocation;
        public Point TilePoint=new(3,1);
        public bool isBirthday()=>Birthday;
        public bool isMoving()=>Moving;
        public bool canTalk()=>true;
        public bool CanReceiveGifts()=>true;
        public bool isDivorcedFrom(Farmer who)=>false;
        public object GetUnseenLeoEvent()=>null;
        public int getGiftTasteForThisItem(Item item)
        {
            if(!Game1.player.Known) throw new Exception("read unknown taste");
            return Taste;
        }
        private void Open()
        {
            if(Game1.player.currentLocation!=currentLocation || Game1.player.TilePoint.Y!=TilePoint.Y ||
                Math.Abs(Game1.player.TilePoint.X-TilePoint.X)!=1) throw new Exception("not nearby");
            ++Calls;
            Game1.activeClickableMenu=new DialogueBox{characterDialogue=new Dialogue{speaker=this},isQuestion=Mode=="question"};
        }
        public bool checkAction(Farmer who,GameLocation map)
        {
            if(who.ActiveObject!=null) throw new Exception("talk with active object");
            Open();
            if(Mode!="nothing") who.friendshipData[Name].TalkedToToday=true;
            return true;
        }
        public bool tryToReceiveActiveObject(Farmer who,bool probe)
        {
            if(probe || who.ActiveObject==null || who.CurrentToolIndex!=1) throw new Exception("wrong object");
            Open();
            if(Mode=="refuse") { Game1.activeClickableMenu=null; return false; }
            var f=who.friendshipData[Name];
            var item=who.ActiveObject;
            if(Mode!="bag_only")
            {
                f.GiftsToday++; f.GiftsThisWeek++;
                if(Mode!="wrong_id") who.giftedItems[Name][item.ItemId]++;
            }
            if(Mode!="record_only")
            {
                item.Stack-=Mode=="two" ? 2 : 1;
                if(item.Stack==0) who.Items[1]=null;
            }
            if(Mode=="replace") who.Items[1]=new Object{Stamp="other",Stack=1};
            if(Mode=="other") who.Items[0]=new Tool{Stamp="other"};
            if(Mode=="throw") throw new InvalidOperationException("inventory event");
            return true;
        }
    }
    class DialogueLine { public Action SideEffects; public string Text="ordinary text"; }
    class Dialogue
    {
        public const string dialogueEvent="$v",dialogueRunAction="$action";
        public NPC speaker;
        public object answerQuestionBehavior,onFinish;
        public int currentDialogueIndex;
        public List<DialogueLine> dialogues=new(){new()};
        public List<object> Choices;
        public List<object> getNPCResponseOptions()=>Choices;
        public bool isCurrentDialogueAQuestion()=>false;
    }
    record LocationRequest(string Name);
    static class Utility
    {
        public static bool HasAnyPlayerSeenEvent(string id)=>false;
        public static readonly List<NPC> Villagers=new();
        public static IEnumerable<NPC> getAllVillagers()=>Villagers;
    }
    class Game1
    {
        public static GameLocation Farm,Town,currentLocation;
        public static GameLocation getLocationFromName(string name)=>name==Town.NameOrUniqueName ? Town : Farm;
        public static Farmer player,MasterPlayer;
        public static object input=new(),CurrentEvent,currentMinigame,afterDialogues,farmEvent;
        public static IClickableMenu activeClickableMenu;
        public static LocationRequest locationRequest;
        public static readonly Game1 game1=new(),Date=new();
        public int TotalDays;
        public bool IsActiveNoOverlay=true;
        public static int timeOfDay=1100,dayOfMonth=1,year=1,xLocationAfterWarp,yLocationAfterWarp;
        public static string shortDayNameFromDayOfSeason(int day)=>"Mon";
        public static bool paused,HostPaused,freezeControls,eventUp,dialogueUp,isWarping,Fading,Festival;
        public static bool IsFading()=>Fading;
        public static bool isFestival()=>Festival;
    }
}
namespace StardewValley.Quests
{
    class Quest
    {
        public bool Delivery,Social;
        public bool OnNpcSocialized(NPC npc,bool probe)=>probe ? Social : throw new Exception("executed quest");
        public bool OnItemOfferedToNpc(NPC npc,Item item,bool probe)=>probe ? Delivery : throw new Exception("executed quest");
    }
    class SocializeQuest:Quest {}
}
namespace StardewValley.Locations
{
    class FarmHouse:GameLocation { public long OwnerId; }
    class Cabin:FarmHouse {}
}
namespace StardewValley.Buildings
{
    class Building
    {
        public Point getPointForHumanDoor()=>new();
        public GameLocation GetIndoors()=>null;
        public bool isUnderConstruction(bool ignoreUpgrades=false)=>false;
        public bool doAction(Vector2 p,Farmer who)=>throw new Exception("house");
    }
}
namespace StardewValley.Menus
{
    class IClickableMenu
    {
        public object Child;
        public object GetChildMenu()=>Child;
    }
    class DialogueBox:IClickableMenu
    {
        public bool isQuestion,transitioning,NoProgress;
        public Dialogue characterDialogue;
        public int Clicks,safetyTimer,characterIndexInDialogue=99,x,y,width=500,height=200;
        public Stack<string> characterDialoguesBrokenUp=new();
        public object[] responses;
        public string getCurrentString()=>"无关本地化文字";
        public void receiveLeftClick(int x,int y)
        {
            if(isQuestion || Child!=null || characterDialogue.answerQuestionBehavior!=null ||
                characterDialogue.onFinish!=null || Game1.activeClickableMenu!=this) throw new Exception("unsafe answer");
            Clicks++;
            if(NoProgress) return;
            if(characterDialogue.currentDialogueIndex+1<characterDialogue.dialogues.Count)
                characterDialogue.currentDialogueIndex++;
            else Game1.activeClickableMenu=null;
        }
    }
}
namespace StardewBridge
{
    static class Booths
    {
        public static int Key=-1;
        public static bool Manual;
        public static bool CanMoveInput(bool allowFade=false)=>!Manual && Key==-1 && (allowFade || !Game1.Fading);
        public static bool HoldMove(int dir)
        {
            if(!CanMoveInput() || Context.IsMainPlayer || Game1.activeClickableMenu!=null) return false;
            Key=dir;
            return true;
        }
        public static void ReleaseFrame()=>Key=-1;
    }
    static class Social { public static bool HasProposal(Farmer who)=>who.Proposing; }
    static class Depot
    {
        public static bool Safe(Item item)=>item.Safe && item.Quality==0;
        public static string Stamp(Item item)=>item.Stamp;
    }
    // T29 注册新操作前模拟收件端。正式 JobLedger 与其余生产文件在下方整桥实编。
    record JobArgs(string owner,string map,int[] tile);
    record JobRequest(string op,JobArgs args,string save="save",string seat="p2",string farmer="-201",int day=0);
    class JobLedger
    {
        public JobRequest Active;
        public bool Owns(JobRequest job)=>Active==job;
    }
}
'@

$cases=@'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewModdingAPI;
using StardewValley.Menus;
namespace StardewBridge;
public static class VisitChecks
{
    private static int count;
    private static void Check(bool ok,string name)
    {
        if(!ok) throw new Exception(name);
        count++;
    }
    private sealed class Scene
    {
        public readonly SeatBinding Binding;
        public readonly Farmer Me=new();
        public readonly GameLocation Town=new(),Farm=new(){NameOrUniqueName="Farm"};
        public readonly NPC Npc=new();
        public readonly Friendship Friend=new();
        public readonly Visit Work;
        public readonly VisitTarget Target;
        public readonly JobLedger Ledger=new();
        public bool Allowed=true;
        public long Now,Sample=1;
        public int Key=>Booths.Key;
        public DialogueBox Box=>Game1.activeClickableMenu as DialogueBox;
        public Scene(bool give=true,bool away=false,string op="visit",string map="Town",int time=1100,int quantity=2,
            string name="Leah",Point? goal=null)
        {
            Context.ScreenId=1;
            Context.IsMainPlayer=false;
            Game1.input=new();
            Game1.eventUp=Game1.Festival=Game1.Fading=Game1.freezeControls=Booths.Manual=false;
            Game1.Date.TotalDays=0;
            Game1.timeOfDay=time;
            Game1.CurrentEvent=Game1.afterDialogues=null;
            Game1.activeClickableMenu=null;
            Game1.locationRequest=null;
            Game1.MasterPlayer=new Farmer{UniqueMultiplayerID=101};
            Game1.player=Me;
            Game1.Farm=Farm;
            Game1.Town=Town;
            Town.NameOrUniqueName=map;
            Npc.Name=name;
            Town.characters.Add(Npc);
            Npc.currentLocation=Town;
            if(goal.HasValue) Npc.TilePoint=goal.Value;
            Town.LayerHeight=Npc.TilePoint.Y+2;
            Farm.warps.Add(new(6,1,map,0,Npc.TilePoint.Y));
            Me.currentLocation=Game1.currentLocation=away ? Farm : Town;
            Me.Place(away ? 5 : 2,1);
            Me.friendshipData[Npc.Name]=Friend;
            Me.giftedItems[Npc.Name]=new(){{"24",4}};
            Me.Items[1].Stack=quantity;
            Utility.Villagers.Clear();
            Utility.Villagers.Add(Npc);
            Booths.Key=-1;
            var world=new SeatBinding.World("save","session",101);
            var helper=new SeatBinding.Player(-201,"Helper",true,true,true,1);
            var host=new SeatBinding.Player(101,"Host",true,false,true,0);
            Binding=new SeatBinding(world,"p2",helper,1);
            if(!Binding.Check(world,new Dictionary<string,string>{{"p2","Helper"}},new[]{host,helper},
                new(1,helper.Id,helper.Name,true,true,false,true))) throw new Exception("binding");
            Target=new VisitTarget(Npc.Name,give ? new VisitGift("(O)24",1,0,quantity,"a") : null);
            Ledger.Active=new JobRequest(op,new("p2",map,new[]{Npc.TilePoint.X,Npc.TilePoint.Y}));
            Work=new Visit(Binding,Ledger,Ledger.Active,Sample,60000,Target,t=>Allowed && t==Target);
        }
        public string Tick()=>Work.Tick(++Sample,Now+=20);
        public void Advance()
        {
            var p=Me.TilePoint;
            Me.Place(p.X+(Key==1 ? 1 : Key==3 ? -1 : 0),p.Y+(Key==2 ? 1 : Key==0 ? -1 : 0));
            Work.ReleaseFrame();
            if(Key!=-1) throw new Exception("held input");
        }
        public string UntilAction()
        {
            for(int i=0;i<20;i++)
            {
                var status=Tick();
                if(status!="running" || Npc.Calls>0) return status;
                Advance();
            }
            throw new Exception("no action: "+Work.Reason);
        }
        public string Run()
        {
            for(int i=0;i<50;i++)
            {
                var status=Tick();
                if(status!="running") return status;
                Advance();
            }
            throw new Exception("no result: "+Work.Reason);
        }
    }
    private static Scene Door(bool give=true)
    {
        var s=new Scene(give:give,away:true,map:"SeedShop",name:"Pierre",goal:new Point(4,17));
        Check(s.Tick()=="running" && s.Work.Reason=="crossing","controlled shop entry");
        s.Work.ReleaseFrame();
        Game1.locationRequest=new("SeedShop");
        Game1.Fading=true;
        Game1.currentLocation=null;
        Check(s.Tick()=="running" && s.Key==-1 && s.Npc.Calls==0,"blank map during fade");
        return s;
    }
    private static NPC Reload(Scene s)
    {
        var map=new GameLocation{NameOrUniqueName="SeedShop",LayerHeight=19};
        Game1.Town=Game1.currentLocation=s.Me.currentLocation=map;
        s.Me.Place(0,17);
        var local=new NPC{Name="Pierre",currentLocation=map,TilePoint=new(4,17)};
        map.characters.Add(local);
        Utility.Villagers.Clear();
        Utility.Villagers.Add(local);
        Game1.locationRequest=null;
        Game1.Fading=false;
        return local;
    }
    public static int Run()
    {
        var s=new Scene();
        s.Npc.Birthday=true;
        s.Npc.Taste=NPC.gift_taste_love;
        var seen=JsonSerializer.SerializeToElement(Visit.Choices())[0];
        Check(seen.GetProperty("name").GetString()=="Leah" && seen.GetProperty("loved").GetBoolean() &&
            seen.GetProperty("birthday").GetBoolean() && seen.GetProperty("map").GetString()=="Town" &&
            seen.GetProperty("tile")[0].GetInt32()==3 && seen.GetProperty("gift").Deserialize<VisitGift>()==s.Target.gift,
            "preview uses current slot and actual coordinates");
        s.Me.Known=false;
        Check(JsonSerializer.SerializeToElement(Visit.Choices())[0].GetProperty("gift").ValueKind==JsonValueKind.Null,
            "no unrevealed preference in preview");
        s.Npc.IsInvisible=true;
        Check(Visit.Choices().Length==0,"no hidden target");
        s=new Scene(map:"Saloon");
        Check(Visit.Choices().Length==0,"no early saloon in preview");
        s=new Scene();
        Game1.Festival=true;
        Check(Visit.Choices().Length==0 && s.UntilAction()=="interrupted","no festival preview or interaction");
        s=new Scene();
        Utility.Villagers.Add(new NPC{currentLocation=s.Farm});
        Check(Visit.Choices().Length==0 && s.UntilAction()=="blocked" && s.Npc.Calls==0,"duplicate names");
        s=new Scene();
        s.Allowed=false;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"no grant or reserved gift");
        s=new Scene(op:"talk");
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"a standalone talk cannot send a gift");
        s=new Scene(time:850);
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"too early");
        s=new Scene(time:1530);
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"too late to schedule");
        s=new Scene(map:"Saloon");
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"saloon before noon");
        s=new Scene(map:"Private");
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"private map");
        s=new Scene();
        s.Me.Proposing=true;
        Check(s.UntilAction()!="completed" && s.Npc.Calls==0,"pending player proposal");
        s=new Scene(give:false,name:"Krobus");
        s.Me.QuestId="28";
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"dark talisman script");
        s=new Scene();
        s.Me.netItemStowed.Value=true;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"stowed hands");
        s=new Scene();
        s.Friend.GiftsToday=1;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"already gifted");
        s=new Scene();
        s.Friend.TalkedToToday=true;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"already talked");
        s=new Scene();
        s.Friend.GiftsThisWeek=2;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"weekly limit");
        s=new Scene();
        s.Friend.GiftsThisWeek=2;
        s.Npc.Birthday=true;
        Check(s.Run()=="completed" && s.Friend.GiftsToday==1,"birthday exception");
        s=new Scene();
        s.Me.Known=false;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"unknown preference");
        s=new Scene();
        s.Npc.Taste=8;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"not liked");
        s=new Scene();
        s.Me.Items[1].Quality=2;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"quality changed");
        s=new Scene();
        s.Me.Items[1].Safe=false;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"unsafe gift");
        s=new Scene();
        s.Me.Items[1].isLostItem=true;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"lost item");
        s=new Scene();
        s.Me.questLog.Add(new(){Delivery=true});
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"gift would deliver a quest");
        s=new Scene();
        s.Me.team.specialOrders.Add(new(){onItemDelivered=(who,npc,item,probe)=>probe ? 2 : throw new Exception("delivered")});
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"special order would take the stack");
        s=new Scene(give:false);
        s.Me.questLog.Add(new(){Social=true});
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"do not turn in another quest");
        s=new Scene(give:false);
        s.Npc.CurrentDialogue.Push(new Dialogue{speaker=s.Npc,dialogues=new(){new(){Text="$v 123"}}});
        Check(s.UntilAction()=="interrupted" && s.Npc.Calls==0,"do not open preloaded event");
        s=new Scene(give:false);
        s.Npc.CurrentDialogue.Push(new Dialogue{speaker=s.Npc,Choices=new(){new()}});
        Check(s.UntilAction()=="interrupted" && s.Npc.Calls==0,"do not open scripted choices");
        s=new Scene();
        s.Me.Place(0,1);
        Check(s.Tick()=="running" && s.Key==1 && s.Work.NextTile==(1,1),"plan next to occupied villager");
        s.Advance();
        s.Allowed=false;
        Check(s.UntilAction()!="completed" && s.Npc.Calls==0 && s.Key==-1,"protection changed during approach");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick(); s.Advance();
        s.Me.Items[1]=new StardewValley.Object{Stamp="b"};
        Check(s.UntilAction()!="completed" && s.Npc.Calls==0,"replacement stack");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick(); s.Advance();
        s.Npc.TilePoint=new Point(4,1);
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"villager left selected tile");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick(); s.Advance();
        s.Me.Items[1].Stack++;
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0,"count changed in same stack");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick(); s.Advance();
        s.Npc.currentLocation=s.Farm;
        Check(s.UntilAction()!="completed" && s.Npc.Calls==0,"left map");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick(); s.Advance();
        s.Town.characters.Clear();
        s.Town.characters.Add(new NPC{currentLocation=s.Town});
        Check(s.UntilAction()!="completed" && s.Npc.Calls==0,"same name different villager");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick(); s.Advance();
        Game1.timeOfDay=1700;
        Check(s.UntilAction()!="completed" && s.Npc.Calls==0,"late before handing over");
        s=new Scene();
        s.Me.Place(0,1);
        for(int y=0;y<3;y++) s.Town.Walls.Add(new(1,y));
        Check(s.UntilAction()=="blocked" && s.Npc.Calls==0 && s.Key==-1,"unreachable");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick();
        s.Binding.Revoke();
        Check(s.Tick()=="cancelled" && s.Npc.Calls==0 && s.Key==-1,"manual takeover releases movement");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick();
        s.Work.Stop(); s.Work.Stop();
        Check(s.Tick()=="cancelled" && s.Npc.Calls==0 && s.Key==-1,"explicit stop releases movement");
        s=new Scene();
        Game1.Date.TotalDays++;
        Check(s.Tick()=="interrupted" && s.Npc.Calls==0,"changed day");
        s=new Scene();
        Context.ScreenId=2;
        Check(s.Tick()=="running" && s.Npc.Calls==0 && s.Key==-1,"wrong screen");
        Context.ScreenId=1;
        Game1.player=new Farmer{UniqueMultiplayerID=s.Me.UniqueMultiplayerID};
        Check(s.Tick()=="interrupted" && s.Npc.Calls==0,"new actor with same id");
        s=new Scene(away:true);
        s.Tick(); s.Work.ReleaseFrame();
        Game1.timeOfDay=1600;
        Check(s.Tick()=="blocked" && s.Npc.Calls==0,"late for another exit");
        s=new Scene();
        s.Me.Place(0,1);
        s.Tick();
        Game1.CurrentEvent=new();
        Check(s.Tick()=="interrupted" && s.Npc.Calls==0 && s.Key==-1,"cutscene");
        s=new Scene(away:true);
        Check(s.Tick()=="running" && s.Key==1 && s.Work.NextMap=="Farm","walk through real exit");
        s.Work.ReleaseFrame();
        Game1.locationRequest=new("Town");
        Game1.Fading=true;
        Check(s.Tick()=="running" && s.Key==-1 && s.Npc.Calls==0,"no interaction during fade");
        Game1.locationRequest=null; Game1.Fading=false;
        Game1.currentLocation=s.Me.currentLocation=s.Town;
        s.Me.Place(0,1);
        Check(s.Run()=="completed" && s.Me.TilePoint==new Point(2,1) && s.Npc.Calls==1,"travel, walk, one gift");
        s=Door();
        var pierre=Reload(s);
        s.Town.characters.Clear();
        s.Npc.currentLocation=null;
        Game1.Fading=true;
        Check(s.Tick()=="running" && s.Key==-1 && pierre.Calls==0,"no binding or input during shop fade");
        Game1.Fading=false;
        Check(s.Tick()=="running" && s.Work.Reason=="arrived" && pierre.Calls==0,"new map and local Pierre");
        Check(s.Run()=="completed" && s.Npc.Calls==0 && pierre.Calls==1 && s.Me.Items[1].Stack==1,
            "local shop keeper accepts exactly one gift");
        s=Door(false);
        pierre=Reload(s);
        Check(s.Run()=="completed" && s.Npc.Calls==0 && pierre.Calls==1 && s.Friend.TalkedToToday,
            "remote object still exists on previous copy, use the loaded map");
        s=Door();
        s.Npc.TilePoint=new(4,16);
        Check(s.Tick()=="blocked" && s.Npc.Calls==0,"remote villager moved while crossing");
        foreach(string error in new[]{"name","map","tile","location","hidden","duplicate","global duplicate",
            "taste","talked","given","gift","slot","reserved","landing","another load","same map replacement"})
        {
            s=Door();
            pierre=Reload(s);
            switch(error)
            {
                case "name": pierre.Name="Robin"; break;
                case "map": Game1.Town.NameOrUniqueName="Town"; break;
                case "tile": pierre.TilePoint=new(4,16); break;
                case "location": pierre.currentLocation=s.Town; break;
                case "hidden": pierre.IsInvisible=true; break;
                case "duplicate": Game1.Town.characters.Add(new NPC{Name="Pierre",currentLocation=Game1.Town}); break;
                case "global duplicate": Utility.Villagers.Add(new NPC{Name="Pierre",currentLocation=s.Farm}); break;
                case "taste": pierre.Taste=8; break;
                case "talked": s.Friend.TalkedToToday=true; break;
                case "given": s.Friend.GiftsToday=1; break;
                case "gift": s.Me.Items[1]=new StardewValley.Object(); break;
                case "slot": s.Me.Items[0].Stack++; break;
                case "reserved": s.Allowed=false; break;
                case "landing": s.Me.Place(1,17); break;
                case "another load":
                    Check(s.Tick()=="running" && s.Work.Reason=="arrived","first arrival");
                    pierre=Reload(s); break;
                case "same map replacement":
                    Game1.Town=Game1.currentLocation=s.Me.currentLocation=pierre.currentLocation=s.Town;
                    s.Town.characters.Clear();
                    s.Town.characters.Add(pierre); break;
            }
            Check(s.Run()!="completed" && pierre.Calls==0 && s.Npc.Calls==0 && s.Me.Items[1].Stack==2,
                "refuse changed "+error+" on arrival");
        }
        s=Door();
        pierre=Reload(s);
        for(int i=0;i<20 && pierre.Calls==0;i++) { s.Tick(); s.Advance(); }
        var replacement=Reload(s);
        Check(s.Tick()=="interrupted" && s.Tick()=="interrupted" && replacement.Calls==0 && pierre.Calls==1 &&
            s.Me.Items[1].Stack==1,"a second load after gift cannot repeat interaction");
        s=new Scene(give:false,op:"talk");
        s.Me.CurrentToolIndex=1;
        Check(s.Run()=="completed" && s.Work.Outcome=="done" && s.Friend.TalkedToToday &&
            s.Me.Items[1].Stack==2 && s.Me.CurrentToolIndex==1,"talk never offers held object");
        s=new Scene();
        s.Me.Items[2]=new StardewValley.Object{Name=s.Me.Items[1].Name,QualifiedItemId="(O)192",ItemId="192",Stamp="c"};
        Check(s.UntilAction()=="running" && s.Npc.Calls==1 && s.Me.CurrentToolIndex==0,"one gift and original slot restored");
        Check(s.Work.Tick(s.Sample,s.Now)=="running" && s.Box.Clicks==0,"no same-sample proof or click");
        Check(s.Run()=="completed" && s.Me.Items[1].Stack==1 && s.Me.Items[2].Stack==2 && s.Npc.Calls==1,
            "same displayed name ignored");
        var proof=JsonSerializer.SerializeToElement(s.Work.Evidence);
        Check(proof.GetProperty("actorConfirmed").GetBoolean() && proof.GetProperty("givenAfter").GetInt32()==1 &&
            proof.GetProperty("itemAfter").GetInt32()==5 && proof.GetProperty("bagAfter").GetInt32()==1 &&
            proof.GetProperty("afterSample").GetInt64()>proof.GetProperty("beforeSample").GetInt64(),"receipt facts");
        s=new Scene(quantity:1);
        Check(s.Run()=="completed" && s.Me.Items[1]==null && s.Friend.GiftsToday==1,"last item");
        s=new Scene(give:false);
        s.Npc.Mode="nothing";
        s.UntilAction();
        Check(s.Tick()=="unknown" && s.Box.Clicks==0 && s.Npc.Calls==1,"dialogue without a social record is not a conversation");
        s=new Scene();
        s.Npc.Mode="refuse";
        Check(s.Run()=="blocked" && s.Npc.Calls==1 && s.Friend.GiftsToday==0 && s.Me.Items[1].Stack==2,"refusal");
        foreach(string mode in new[]{"bag_only","record_only","wrong_id","two","replace","other","throw"})
        {
            s=new Scene();
            s.Npc.Mode=mode;
            Check(s.Run()=="unknown" && s.Npc.Calls==1 && s.Me.CurrentToolIndex==0,mode+" is not proof");
        }
        s=new Scene();
        s.Npc.Mode="question";
        s.UntilAction();
        var box=s.Box;
        Check(s.Tick()=="interrupted" && box.Clicks==0 && s.Work.Outcome=="done" && s.Npc.Calls==1,
            "one verified gift, leave question to user");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.characterDialogue.dialogues[0].SideEffects=()=>{};
        Check(s.Tick()=="interrupted" && box.Clicks==0,"no scripted line");
        foreach(var command in new[]{"$v 99","$action Test","Mail}Hello","[24]"})
        {
            s=new Scene(give:false);
            s.UntilAction(); box=s.Box;
            box.characterDialogue.dialogues.Add(new(){Text=command});
            Check(s.Tick()=="interrupted" && box.Clicks==0,"do not activate "+command);
        }
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        s.Allowed=false;
        Check(s.Tick()=="interrupted" && box.Clicks==0,"permission lost during chat");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.safetyTimer=1;
        Check(s.Tick()=="running" && box.Clicks==0,"observe native click timer");
        box.safetyTimer=0; box.characterIndexInDialogue=0;
        Check(s.Tick()=="running" && box.Clicks==0,"wait for text");
        box.characterIndexInDialogue=99;
        Check(s.Run()=="completed" && box.Clicks==1,"one completed line");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.characterDialogue.onFinish=new();
        Check(s.Tick()=="interrupted" && box.Clicks==0,"scripted ending");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.responses=new[]{new object()};
        Check(s.Tick()=="interrupted" && box.Clicks==0,"response list without question flag");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        Game1.afterDialogues=new();
        Check(s.Tick()=="interrupted" && box.Clicks==0,"leave pending story callback alone");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.Child=new();
        Check(s.Tick()=="interrupted" && box.Clicks==0,"sub-menu requires player");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.characterDialogue.dialogues.Add(new());
        Check(s.Run()=="completed" && box.Clicks==2,"ordinary lines of the same speaker");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.characterDialogue.speaker=new NPC();
        Check(s.Tick()=="interrupted" && box.Clicks==0,"changed speaker");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        Game1.activeClickableMenu=new DialogueBox{characterDialogue=box.characterDialogue};
        Check(s.Tick()=="interrupted" && s.Box.Clicks==0,"replacement menu");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        box.NoProgress=true;
        s.Tick(); s.Tick(); s.Tick();
        Check(box.Clicks==1,"no repeated click on same page");
        s.Now=60001;
        Check(s.Tick()!="completed" && s.Npc.Calls==1,"timeout hands off");
        s=new Scene(give:false);
        s.UntilAction(); box=s.Box;
        s.Ledger.Active=null;
        Check(s.Tick()=="cancelled" && box.Clicks==0,"cancel before dialogue advancement");
        return count;
    }
}
'@

function Test-VisitBuild([string]$root,[string[]]$refs,[string[]]$sources,[IO.Stream]$stream) {
    $metadata=foreach($name in $refs){
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $root "$name.dll"))
    }
    $trees=foreach($code in $sources) { [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code) }
    $options=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('VisitChecks',[Microsoft.CodeAnalysis.SyntaxTree[]]$trees,
        [Microsoft.CodeAnalysis.MetadataReference[]]$metadata,$options)
    $result=$build.Emit($stream)
    if(!$result.Success){throw (($result.Diagnostics | Where-Object Severity -eq Error) -join [Environment]::NewLine)}
}
$names='System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.Linq','System.Text.Json','System.Memory'
$files='IJobAction.cs','SeatBinding.cs','RouteSearch.cs','SeatWalk.cs','Travel.cs','Visit.cs'
$code=foreach($file in $files){[IO.File]::ReadAllText((Join-Path $PSScriptRoot $file))}
$stream=[IO.MemoryStream]::new()
Test-VisitBuild $PSHOME $names ($code+@($fixture,$cases)) $stream
$checks=[Reflection.Assembly]::Load($stream.ToArray()).GetType('StardewBridge.VisitChecks')
Write-Output "$($checks::Run()) visit checks passed in simulated frames."

# 只取主桥编译清单的字面文件名，不执行构建脚本，不写公用 DLL。
$ast=[Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot 'build.ps1'),[ref]$null,[ref]$null)
$literal={param($node) $node -is [Management.Automation.Language.StringConstantExpressionAst]}
$names=$ast.Find({param($node) $node -is [Management.Automation.Language.AssignmentStatementAst] -and
    $node.Left.Extent.Text -eq '$names'},$true).Right.FindAll($literal,$true).Value
$units=$ast.FindAll($literal,$true).Value | Where-Object { $_ -like '*.cs' }
$compiled=@(($units + $files) | Select-Object -Unique)
$code=foreach($file in $compiled){[IO.File]::ReadAllText((Join-Path $PSScriptRoot $file))}
Test-VisitBuild $Game $names $code ([IO.Stream]::Null)
Write-Output "Visit compiled in memory with $($compiled.Count) bridge sources and $($names.Count) real references."
