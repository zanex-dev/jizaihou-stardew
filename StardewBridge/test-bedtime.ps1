param([string]$Game)
$ErrorActionPreference='Stop'
# 真实 Travel、SeatWalk 与账本在内存中按帧运行。位置、过门、上床、出题和进入准备框分别由假游戏驱动。
$fixture = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Locations;
using StardewValley.Objects;
using StardewValley.Menus;
namespace Microsoft.Xna.Framework
{
    public readonly record struct Point(int X,int Y);
    public readonly record struct Vector2(float X,float Y);
    public readonly record struct Rectangle(int X,int Y,int Width,int Height)
    { public int Left=>X; public int Right=>X+Width; }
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
    [Flags] enum CollisionMask { Buildings=1, Furniture=2, Objects=4, TerrainFeatures=8, LocationSpecific=16, Characters=32 }
    class Net<T> { public T Value; }
    record Warp(int X,int Y,string TargetName,int TargetX,int TargetY)
    { public readonly Net<bool> npcOnly=new(); }
    class DoorList { public readonly Dictionary<Point,string> Pairs=new(); }
    class GameLocation
    {
        public string NameOrUniqueName="Farm",lastQuestionKey;
        public object afterQuestion,actionObjectForQuestionDialogue;
        public readonly List<Farmer> farmers=new();
        public readonly List<Warp> warps=new();
        public readonly List<Building> buildings=new();
        public readonly DoorList doors=new();
        public int LayerWidth=7, LayerHeight=3;
        public GameLocation Map=>this;
        public GameLocation GetLayer(string layer)=>this;
        public bool isTileOnMap(int x,int y)=>x>=0 && x<LayerWidth && y>=0 && y<LayerHeight;
        public bool isTilePassable(Vector2 p)=>true;
        public string doesTileHaveProperty(int x,int y,string key,string layer)
        {
            if(BedFurniture.GetBedAtTile(this,x,y) is not { } bed || y!=bed.Spot.Y) return null;
            return key=="Bed" ? "T" : key=="TouchAction" && x==bed.Spot.X ? "Sleep" : null;
        }
        public Vector2? Character;
        public bool FarmerPassesThrough;
        public bool IsTileOccupiedBy(Vector2 p,CollisionMask mask,CollisionMask ignorePassables=0) =>
            (mask&CollisionMask.Furniture)!=0 && BedFurniture.GetBedAtTile(this,(int)p.X,(int)p.Y)!=null ||
            (mask&CollisionMask.Characters)!=0 && p==Character &&
            (!FarmerPassesThrough || (ignorePassables&CollisionMask.Characters)==0);
        public bool IsGreenRainingHere()=>false;
        public bool IsWinterHere()=>false;
        public static bool AreStoresClosedForFestival()=>false;
        public Warp getWarpFromDoor(Point p,Farmer who)=>new(p.X,p.Y,buildings[0].Home.NameOrUniqueName,0,1);
        public bool performAction(string action,Farmer who,xTile.Dimensions.Location at)=>throw new Exception("not a home");
    }
    class Friendship { public int Points; }
    class Farmer
    {
        public long UniqueMultiplayerID=-201;
        public bool IsLocalPlayer=true,CanMove=true,UsingTool,isEating,HasTownKey,passedOut;
        public int health=100,freezePause;
        public object controller,TemporaryItem,CursorSlotItem;
        public bool isRidingHorse()=>false;
        public bool IsSitting()=>false;
        public GameLocation currentLocation;
        public readonly Net<string> homeLocation=new(){Value="Cabin_a"},lastSleepLocation=new();
        public readonly Net<bool> isInBed=new();
        public readonly Net<int> timeWentToBed=new();
        public readonly Net<Point> lastSleepPoint=new();
        public readonly HashSet<string> mailReceived=new();
        public readonly Dictionary<string,Friendship> friendshipData=new();
        public Point StandingPixel { get; private set; }=new(32,96);
        public Point TilePoint=>new(StandingPixel.X/64,StandingPixel.Y/64);
        public void Place(int x,int y)=>StandingPixel=new(x*64+32,y*64+32);
    }
    record LocationRequest(string Name);
    static class Utility { public static bool HasAnyPlayerSeenEvent(string id)=>false; }
    class TextBank { public string LoadString(string key)=>key; }
    class Game1
    {
        public static readonly TextBank content=new();
        public static object farmEvent;
        public static GameLocation Farm,Home,currentLocation;
        public static GameLocation getLocationFromName(string name)=>name==Home.NameOrUniqueName? Home : Farm;
        public static Farmer player,MasterPlayer;
        public static object input=new(),CurrentEvent,currentMinigame;
        public static IClickableMenu activeClickableMenu;
        public static LocationRequest locationRequest;
        public static readonly Game1 game1=new(),Date=new(),newDaySync=new();
        public int TotalDays;
        public bool IsActiveNoOverlay=true,isLocalMultiplayerNewDayActive,Sync;
        public static int timeOfDay=2200,dayOfMonth=1,year=1,xLocationAfterWarp,yLocationAfterWarp;
        public static string shortDayNameFromDayOfSeason(int day)=>"Mon";
        public static bool paused,HostPaused,freezeControls,eventUp,dialogueUp,isWarping,Fading,newDay,Festival;
        public static bool IsFading()=>Fading;
        public static bool isFestival()=>Festival;
        public bool hasInstance()=>Sync;
    }
    record Response(string responseKey);
}
namespace StardewValley.Events { class SoundInTheNightEvent {} }
namespace StardewValley.Locations
{
    class FarmHouse:GameLocation
    {
        public long OwnerId=-201;
        public BedFurniture Bed=new();
        public BedFurniture GetPlayerBed()=>Bed;
        public Point GetPlayerBedSpot()=>Bed?.Spot ?? new Point(0,1);
    }
    class Cabin:FarmHouse {}
    class MineShaft:GameLocation {}
    class VolcanoDungeon:GameLocation {}
}
namespace StardewValley.Objects
{
    class BedFurniture
    {
        public Point Spot=new(4,1);
        public Rectangle GetBoundingBox()=>new((Spot.X-1)*64,0,128,192);
        public static BedFurniture GetBedAtTile(GameLocation map,int x,int y)=>
            map is Cabin c && c.Bed is { } bed && y>=0 && y<3 && x>=bed.Spot.X-1 && x<=bed.Spot.X ? bed : null;
    }
}
namespace StardewValley.Buildings
{
    class Building
    {
        public Cabin Home;
        public int Calls;
        public Point getPointForHumanDoor()=>new(1,0);
        public GameLocation GetIndoors()=>Home;
        public bool isUnderConstruction(bool ignoreUpgrades=false)=>false;
        public bool doAction(Vector2 p,Farmer who)
        {
            if(who!=Game1.player || who.TilePoint!=new Point(1,1) || p!=new Vector2(1,0)) throw new Exception("door");
            ++Calls;
            Game1.locationRequest=new(Home.NameOrUniqueName);
            Game1.Fading=true;
            return true;
        }
    }
}
namespace StardewValley.Menus
{
    class IClickableMenu
    {
        public object Child;
        public object GetChildMenu()=>Child;
    }
    class ReadyCheckDialog:IClickableMenu { public string checkName="sleep"; }
    class DialogueBox:IClickableMenu
    {
        public int x,y,width=300,height=100,characterIndexInDialogue=100,Clicks;
        public bool transitioning;
        public string Line=@"Strings\Events:SoundInTheNight_Earthquake";
        public string getCurrentString()=>Line;
        public void receiveLeftClick(int x,int y)=>Clicks++;
        public bool isQuestion=true,Ready=true;
        public object characterDialogue;
        public Response[] responses={new("Yes"),new("No")};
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
    static class Festivals
    {
        public static int Calls;
        public static bool Question(DialogueBox box,string name,params string[] keys)=>
            box.Ready && name=="Sleep" && keys.Length==2 && keys[0]=="Yes" && keys[1]=="No";
        public static bool Click(DialogueBox box,int index)
        {
            if(index!=0 || Game1.activeClickableMenu!=box || !box.Ready || Context.IsMainPlayer ||
                !Game1.player.isInBed.Value || Game1.player.TilePoint!=((Cabin)Game1.Home).GetPlayerBedSpot())
                throw new Exception("unauthorized answer");
            ++Calls;
            return true;
        }
    }
}
'@

$cases = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Locations;
using StardewValley.Menus;
namespace StardewBridge;
public static class BedChecks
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
        public readonly JobLedger Ledger;
        public readonly JobRequest Job;
        public readonly Farmer Me=new();
        public readonly GameLocation Farm=new();
        public readonly Cabin Home=new(){NameOrUniqueName="Cabin_a"};
        public readonly Building House;
        public readonly Bedtime Bed;
        public readonly Bedtime.Night Night;
        public Bedtime.HostNight Host;
        public long Now=0,Sample=1;
        public int Key=>Booths.Key;

        public Scene(bool inside=true,int time=2200,Bedtime.Night night=null,int screen=1,int x=4,string seat="p2")
        {
            Booths.Manual=Game1.eventUp=Game1.Festival=Game1.newDay=Game1.newDaySync.Sync=Game1.Fading=false;
            Game1.isWarping=Game1.dialogueUp=Game1.freezeControls=false;
            Game1.Date.TotalDays=0;
            Game1.timeOfDay=time;
            Game1.activeClickableMenu=null;
            Game1.CurrentEvent=null;
            Game1.locationRequest=null;
            Game1.input=new();
            Context.ScreenId=screen;
            Context.IsPlayerFree=true;
            Context.IsMainPlayer=false;
            Booths.Key=-1;
            Festivals.Calls=0;
            Game1.MasterPlayer=new Farmer{UniqueMultiplayerID=101,currentLocation=Farm};
            Game1.player=Me;
            if(seat=="p3")
            {
                Me.UniqueMultiplayerID=Home.OwnerId=-202;
                Me.homeLocation.Value=Home.NameOrUniqueName="Cabin_b";
            }
            Game1.Farm=Farm;
            Game1.Home=Home;
            Farm.buildings.Add(House=new Building{Home=Home});
            Home.warps.Add(new(0,2,"Farm",1,1));
            Land(inside ? Home : Farm);
            var world=new SeatBinding.World("save","session",101);
            var helper=new SeatBinding.Player(Me.UniqueMultiplayerID,"Helper",true,true,true,screen);
            var host=new SeatBinding.Player(101,"Host",true,false,true,0);
            Binding=new SeatBinding(world,seat,helper,screen);
            if(!Binding.Check(world,new Dictionary<string,string>{{seat,"Helper"}},new[]{host,helper},
                new(screen,helper.Id,helper.Name,true,true,false,true))) throw new Exception("binding");
            // 生产动作白名单由 T29 汇合。沿用账本能启动的原单，真实过门、行走和撤销全程持有它。
            Ledger=new JobLedger("save","session",0,seat);
            Job=new JobRequest(1,"job","save","session",0,"round",seat,Me.UniqueMultiplayerID.ToString(),0,1,"A","grant",5000,
                "walk",new JobArgs(seat,Home.NameOrUniqueName,new[]{x,1}));
            Ledger.Receive(Job,0);
            if(!Ledger.TryStart(Job)) throw new Exception("job");
            Night=night ?? new Bedtime.Night();
            HostScreen();
            Bed=new Bedtime(Binding,Ledger,Job,Sample,60000,Night);
        }
        public void HostScreen(string check=null,bool inBed=false)
        {
            var old=Game1.activeClickableMenu;
            Context.IsMainPlayer=true;
            Context.ScreenId=0;
            Game1.player=Game1.MasterPlayer;
            Game1.currentLocation=Game1.MasterPlayer.currentLocation;
            Game1.player.isInBed.Value=inBed;
            Game1.activeClickableMenu=check==null ? null : new ReadyCheckDialog{checkName=check};
            Host=Bedtime.ReadHost();
            Context.IsMainPlayer=false;
            Context.ScreenId=Binding.Screen;
            Game1.player=Me;
            Game1.currentLocation=Me.currentLocation;
            Game1.activeClickableMenu=old;
        }
        public void Land(GameLocation map)
        {
            Game1.locationRequest=null;
            Game1.isWarping=Game1.Fading=false;
            Me.currentLocation=Game1.currentLocation=map;
            Me.Place(0,1);
        }
        public string Tick()=>Bed.Tick(++Sample,Now+=20,Host);
        public void Advance()
        {
            var p=Me.TilePoint;
            Me.Place(p.X+(Key==1 ? 1 : Key==3 ? -1 : 0),p.Y+(Key==2 ? 1 : Key==0 ? -1 : 0));
            Bed.ReleaseFrame();
            if(Key!=-1) throw new Exception("key still held");
            Me.isInBed.Value=Me.currentLocation==Home && Me.TilePoint.X is 3 or 4;
        }
        public DialogueBox Prompt(bool ready=true)
        {
            Me.Place(4,1);
            Me.isInBed.Value=true;
            Home.lastQuestionKey="Sleep";
            Context.IsPlayerFree=false;
            var q=new DialogueBox{Ready=ready};
            Game1.activeClickableMenu=q;
            return q;
        }
        public void Waiting()
        {
            Me.timeWentToBed.Value=Game1.timeOfDay;
            Game1.activeClickableMenu=new ReadyCheckDialog();
        }
    }

    public static int Run()
    {
        var s=new Scene(time:2150);
        Check(!s.Host.Due && !s.Night.CanStart(s.Binding,s.Host) && s.Tick()=="blocked" && s.Key==-1,"too early");
        s=new Scene(time:1850);
        s.HostScreen("sleep",true);
        Check(s.Host.Waiting && s.Host.ReadyCheck && s.Host.Due && s.Night.CanStart(s.Binding,s.Host),"host sleeping early");
        Check(s.Tick()=="running" && s.Key==1,"host sleep allows return");
        s.Advance();
        s.HostScreen();
        Check(s.Tick()=="interrupted" && s.Key==-1,"host got up before threshold");
        s=new Scene();
        s.HostScreen("festival",true);
        Check(s.Host.ReadyCheck && !s.Host.Waiting && !s.Host.Due && s.Tick()=="blocked","festival ready check");
        s=new Scene();
        s.HostScreen("sleep",false);
        Check(!s.Host.Due && s.Tick()=="blocked","sleep check without host in bed");
        s=new Scene(time:2550);
        Check(s.Host.Due && s.Tick()=="running" && s.Key==1,"late arrival before pass out");
        s.Advance();
        s.Me.passedOut=true;
        Check(s.Tick()=="interrupted" && s.Key==-1,"pass out");
        s=new Scene();
        s.Land(new MineShaft{NameOrUniqueName="QuarryMine"});
        Check(!s.Night.CanStart(s.Binding,s.Host) && s.Tick()=="blocked" && s.Key==-1,"do not leave a mine");
        s=new Scene();
        Game1.newDaySync.Sync=true;
        s.HostScreen("sleep",true);
        Check(s.Host.ChangingDay && !s.Host.Due && s.Tick()=="blocked","old sleep menu during morning sync");
        s=new Scene();
        s.Home.Bed=null;
        Check(!s.Night.CanStart(s.Binding,s.Host) && s.Tick()=="blocked" && s.Key==-1,"no bed, entry is not a bed");
        s=new Scene(x:3);
        Check(s.Tick()=="blocked" && s.Key==-1,"unapproved bed tile");
        s=new Scene();
        s.Tick();
        s.Advance();
        s.Home.Bed=new();
        Check(s.Tick()=="interrupted" && s.Key==-1,"bed replaced at same coordinates");
        s=new Scene();
        s.Tick();
        Game1.CurrentEvent=new();
        Check(s.Tick()=="interrupted" && s.Key==-1,"cutscene stops movement");
        s=new Scene();
        s.Tick();
        s.Binding.Revoke();
        Check(s.Tick()=="cancelled" && s.Key==-1,"taken over");
        s=new Scene(night:s.Night,screen:2);
        Check(!s.Night.CanStart(s.Binding,s.Host) && s.Tick()=="blocked" && s.Key==-1,"same-night rebind cannot resend");
        s=new Scene(inside:false);
        s.Tick();
        s.Advance();
        s.Tick();
        s.Now=60001;
        Check(s.Tick()=="unknown" && s.House.Calls==1 && s.Key==-1,"timeout in flight is unknown");
        s=new Scene(inside:false);
        s.Tick();
        s.Advance();
        s.Tick();
        Check(s.House.Calls==1 && s.Key==-1,"own door once");
        for(int i=0;i<10;i++) if(s.Tick()!="running" || s.House.Calls!=1 || s.Key!=-1) throw new Exception("door replay");
        s.Ledger.Stop(s.Job,"cancel");
        s.Land(s.Home);
        Check(s.Tick()=="cancelled" && Festivals.Calls==0 && s.Key==-1,"cancel in fade");
        s=new Scene(inside:false);
        s.Tick(); s.Advance(); s.Tick(); s.Tick();
        s.Land(s.Home);
        Check(s.Tick()=="running" && s.Bed.Reason=="home" && s.Key==-1,"own cabin confirmed before approaching bed");
        for(int i=0;i<12 && s.Me.TilePoint.X!=4;i++)
        {
            if(s.Tick()!="running" || s.Key!=1) throw new Exception("failed to walk to bed: "+s.Bed.Reason);
            s.Advance();
        }
        Check(s.House.Calls==1 && s.Me.TilePoint==s.Home.GetPlayerBedSpot() && s.Me.isInBed.Value &&
            s.Tick()=="running" && Festivals.Calls==0 && s.Key==-1,"walked through bed edge, awaiting native prompt");
        var q=s.Prompt(false);
        Check(Bedtime.SleepPrompt() && s.Tick()=="running" && Festivals.Calls==0,"wait for readable sleep prompt");
        q.Ready=true;
        Check(s.Tick()=="running" && Festivals.Calls==1 && s.Bed.Evidence==null,"one answer alone is not proof");
        s.Waiting();
        Check(s.Bed.Tick(s.Sample,s.Now,s.Host)=="running" && s.Bed.Evidence==null,"cached frame");
        Check(s.Tick()=="completed" && s.Night.Observe(s.Binding)=="waiting" && Festivals.Calls==1,"actual sleep ready check");
        var result=s.Ledger.Finish(s.Job,"completed",s.Bed.Reason,"done",s.Bed.Evidence);
        Check(result.status=="completed" && result.evidence.GetProperty("inBed").GetBoolean(),"ledger evidence");
        Game1.Date.TotalDays++;
        Game1.timeOfDay=600;
        Game1.newDaySync.Sync=true;
        Game1.farmEvent=new StardewValley.Events.SoundInTheNightEvent();
        var notice=new DialogueBox{isQuestion=false,responses=null};
        Game1.activeClickableMenu=notice;
        s.Night.Notice(s.Binding,"round",false);
        s.Night.Notice(s.Binding,"changed",true);
        Context.IsMainPlayer=true;
        s.Night.Notice(s.Binding,"round",true);
        Context.IsMainPlayer=false;
        Check(notice.Clicks==0,"host, revoked or unconfirmed notice");
        notice.isQuestion=true;
        s.Night.Notice(s.Binding,"round",true);
        notice.isQuestion=false;
        notice.responses=new[]{new Response("Yes")};
        s.Night.Notice(s.Binding,"round",true);
        notice.responses=null;
        notice.characterDialogue=new object();
        s.Night.Notice(s.Binding,"round",true);
        notice.characterDialogue=null;
        string earthquake=notice.Line;
        notice.Line="Different message";
        s.Night.Notice(s.Binding,"round",true);
        notice.Line=earthquake;
        new Bedtime.Night().Notice(s.Binding,"round",true);
        Check(notice.Clicks==0,"no choice, NPC, unrelated message or manual sleeper");
        s.Night.Notice(s.Binding,"round",true);
        s.Night.Notice(s.Binding,"round",true);
        Check(notice.Clicks==1,"confirm the same non-interactive notice once");
        Game1.farmEvent=null;
        Game1.newDaySync.Sync=false;
        Game1.Date.TotalDays--;
        Game1.timeOfDay=2200;
        Game1.activeClickableMenu=null;
        s.Me.timeWentToBed.Value=0;
        s.Me.isInBed.Value=false;
        Check(s.Night.Observe(s.Binding)=="got_up" && !s.Night.CanStart(s.Binding,s.Host),"getting up cannot retry");
        s=new Scene(inside:false);
        s.Tick(); s.Advance(); s.Tick(); s.Tick();
        var loaded=new Cabin{NameOrUniqueName=s.Home.NameOrUniqueName};
        s.Land(loaded);
        Game1.Home=loaded;
        Check(s.Tick()=="running" && s.Bed.Reason=="home" && s.Key==-1,"freshly loaded cabin has same owner and bed target");
        s=new Scene(inside:false);
        s.Tick(); s.Advance(); s.Tick(); s.Tick();
        s.Home.OwnerId=101;
        s.Land(s.Home);
        Check(s.Tick()=="interrupted" && s.Key==-1 && Festivals.Calls==0,"changed cabin owner on landing");
        s=new Scene();
        s.Prompt();
        Check(s.Night.CanStart(s.Binding,s.Host) && s.Tick()=="running" && Festivals.Calls==1,"already on sleep question");
        s.Me.isInBed.Value=false;
        s.Waiting();
        Check(s.Tick()!="completed" && s.Bed.Evidence==null && Festivals.Calls==1,"ready without real bed");
        s=new Scene();
        s.Prompt();
        s.Me.isInBed.Value=false;
        Check(!Bedtime.SleepPrompt() && s.Tick()=="blocked" && Festivals.Calls==0,"bed flag missing");
        s=new Scene();
        s.Me.Place(3,1);
        s.Tick();
        s.Advance();
        s.Prompt();
        s.Me.isInBed.Value=false;
        Check(s.Tick()=="running" && Festivals.Calls==0 && s.Key==-1,"own prompt can precede the bed flag");
        s.Me.isInBed.Value=true;
        Check(s.Tick()=="running" && Festivals.Calls==1,"only answer after the actual bed flag");
        s=new Scene();
        s.Tick();
        s.Bed.ReleaseFrame();
        s.Prompt();
        Check(s.Tick()=="interrupted" && Festivals.Calls==0,"displacement from a walking route is not an authorized arrival");
        s=new Scene();
        s.Prompt();
        s.Home.lastQuestionKey="SleepTent";
        Check(!Bedtime.SleepPrompt() && s.Tick()=="blocked" && Festivals.Calls==0,"tent confirmation rejected");
        s=new Scene();
        s.Prompt();
        s.Home.afterQuestion=new();
        Check(!Bedtime.SleepPrompt() && s.Tick()=="blocked" && Festivals.Calls==0,"other callback");
        s=new Scene();
        s.Prompt().Child=new();
        Check(!Bedtime.SleepPrompt() && s.Tick()=="blocked" && Festivals.Calls==0,"child menu");
        s=new Scene();
        s.Prompt(false);
        s.Tick();
        s.Prompt();
        Check(s.Tick()=="interrupted" && Festivals.Calls==0,"question replaced");
        s=new Scene();
        s.Prompt(false);
        s.Tick();
        var other=new Scene(seat:"p3",screen:2);
        Check(other.Tick()=="running" && other.Key==1 && s.Tick()=="running" &&
            s.Night.Observe(s.Binding)=="unavailable","another screen can travel while this prompt is pending");
        s.Bed.Stop();
        Check(other.Key==1 && other.Bed.NextMap=="Cabin_b","cancelling a different seat leaves current input intact");
        other.Bed.Stop();
        Check(other.Key==-1 && other.Bed.NextTile==null,"current seat releases its own input");
        s=new Scene();
        s.Prompt(false);
        s.Tick();
        s.Prompt();
        s.Binding.Revoke();
        Check(s.Tick()=="cancelled" && Festivals.Calls==0,"manual control before an answer");
        s=new Scene();
        s.Prompt();
        s.Tick();
        s.Waiting();
        s.Ledger.Stop(s.Job,"manual");
        Check(s.Tick()=="cancelled" && Festivals.Calls==1 && s.Night.Observe(s.Binding)=="waiting",
            "a late observation cannot revive the cancelled request");
        s=new Scene();
        s.Prompt();
        s.Tick();
        for(int i=0;i<5;i++) s.Tick();
        s.Now=60000;
        Check(s.Tick()=="unknown" && s.Bed.Evidence==null && Festivals.Calls==1,"unverified response not retried");
        s=new Scene(night:s.Night);
        s.Prompt();
        Check(s.Tick()=="blocked" && s.Bed.Reason=="already_sent" && Festivals.Calls==0,
            "a fresh request cannot repeat an unknown answer");
        s=new Scene();
        s.Prompt().responses[0]=new("Leave");
        Check(!Bedtime.SleepPrompt() && s.Tick()=="blocked" && Festivals.Calls==0,"wrong response keys");
        s=new Scene();
        s.Me.Place(2,1);
        var occupant=new Farmer{UniqueMultiplayerID=444,currentLocation=s.Home};
        occupant.Place(3,1);
        s.Home.farmers.Add(occupant);
        Check(s.Tick()=="running" && s.Key==-1 && s.Bed.Reason=="occupied","someone is on the bedside");
        occupant.Place(1,1);
        Check(s.Tick()=="running" && s.Key==1 && s.Bed.NextTile==(3,1),"approach continues after yielding");
        s.Bed.Stop();
        Check(s.Key==-1 && s.Bed.Status=="cancelled","stop on the way into bed");
        s=new Scene(seat:"p3",screen:2);
        s.Home.LayerHeight=4; // 床尾留一条通道，可从另一侧进床。
        s.Me.Place(2,1);
        occupant=new Farmer{UniqueMultiplayerID=444,currentLocation=s.Home};
        occupant.Place(3,1);
        s.Home.farmers.Add(occupant);
        Check(s.Tick()=="running" && s.Key==-1,"yield to temporary bedside traffic");
        bool detour=false;
        for(int i=0;i<120 && s.Me.TilePoint!=s.Home.GetPlayerBedSpot();i++)
        {
            if(s.Tick()!="running" || Festivals.Calls!=0) throw new Exception("left bed approach failed early");
            s.Advance();
            if(s.Me.TilePoint==occupant.TilePoint) throw new Exception("pushed past an occupied bedside");
            if(s.Me.TilePoint==new Point(5,1)) detour=true;
        }
        Check(detour && s.Me.TilePoint==s.Home.GetPlayerBedSpot(),"occupied bedside should lead around the foot of the bed");
        s.Prompt();
        Check(s.Tick()=="running" && Festivals.Calls==1,"same job answers once from the second side");
        s.Waiting();
        Check(s.Tick()=="completed" && s.Night.Used && Festivals.Calls==1,"second side still needs the ready check");
        s=new Scene();
        s.Home.LayerHeight=4;
        s.Me.Place(3,1);
        occupant=new Farmer{UniqueMultiplayerID=444,currentLocation=s.Home};
        occupant.Place(4,1);
        s.Home.farmers.Add(occupant);
        for(int i=0;i<100;i++)
            if(s.Tick()!="running" || s.Key!=-1 || Festivals.Calls!=0) throw new Exception("occupied sleep tile");
        s.Binding.Revoke();
        Check(s.Tick()=="cancelled" && s.Key==-1 && Festivals.Calls==0,"revoke while sleep tile is occupied");
        s=new Scene();
        s.Me.Place(2,1);
        occupant=new Farmer{UniqueMultiplayerID=444,currentLocation=s.Home};
        occupant.Place(3,1);
        s.Home.farmers.Add(occupant);
        int turns=0;
        for(int i=0;i<150;i++)
        {
            if(s.Tick()!="running" || s.Key!=-1) throw new Exception("no space behind the bed");
            if(s.Bed.Reason=="other_side") turns++;
        }
        Check(turns==2 && s.Bed.Reason=="occupied","failed detour waits on the original side without looping");
        occupant.Place(1,1);
        Check(s.Tick()=="running" && s.Key==1,"blocked detour does not discard the original job");
        s.Bed.Stop();
        s=new Scene();
        s.Me.Place(2,1);
        s.Home.Character=new Vector2(3,1);
        Check(s.Tick()=="running" && s.Key==-1 && s.Bed.Reason=="occupied","solid NPC on the bed");
        s.Home.FarmerPassesThrough=true;
        Check(s.Tick()=="running" && s.Key==1,"the game allows walking past a sleeping pet");
        s.Advance();
        s.Home.Character=new Vector2(4,1);
        Check(s.Tick()=="running" && s.Key==1 && Festivals.Calls==0,"passable pet on the sleep tile");
        s.Advance();
        s.Prompt();
        s.Tick();
        s.Waiting();
        Check(s.Tick()=="completed" && Festivals.Calls==1,"still require the native sleep prompt and confirmation");
        s=new Scene();
        s.Prompt();
        s.Tick();
        s.Waiting();
        Game1.activeClickableMenu=new ReadyCheckDialog{checkName="festival"};
        Check(s.Tick()=="interrupted" && s.Bed.Evidence==null && Festivals.Calls==1,"wrong ready screen");
        s=new Scene();
        s.Prompt();
        s.Tick();
        Game1.activeClickableMenu=null;
        s.Me.timeWentToBed.Value=2200;
        s.Me.lastSleepLocation.Value=s.Home.NameOrUniqueName;
        s.Me.lastSleepPoint.Value=s.Me.TilePoint;
        Check(s.Tick()=="running" && s.Bed.Evidence==null,"old lastSleepLocation and lastSleepPoint alone");
        s.Me.freezePause=2000;
        Check(s.Tick()=="completed" && s.Night.Observe(s.Binding)=="asleep","others already ready");
        s.Me.freezePause=0;
        Check(s.Night.Observe(s.Binding)=="asleep","retains verified sleep");
        Game1.newDaySync.Sync=true;
        Check(s.Night.Observe(s.Binding)=="day_sync" && !s.Night.CanStart(s.Binding,s.Host),"day sync");
        Game1.newDaySync.Sync=false;
        Game1.Date.TotalDays++;
        Check(s.Night.Observe(s.Binding)=="next_day","fresh next day");
        s=new Scene();
        s.Tick();
        Game1.Date.TotalDays++;
        Check(s.Tick()=="interrupted" && s.Key==-1 && Festivals.Calls==0,"old day");
        s=new Scene();
        s.Host=s.Host with {Farmer=303};
        Check(s.Tick()=="blocked" && s.Key==-1,"wrong host");
        s=new Scene();
        s.Prompt();
        Context.ScreenId=0;
        Context.IsMainPlayer=true;
        Check(s.Tick()=="running" && Festivals.Calls==0,"host screen never receives the answer");
        Context.ScreenId=1;
        Context.IsMainPlayer=false;
        Booths.Manual=true;
        Check(s.Tick()=="blocked" && Festivals.Calls==0,"manual at prompt");
        return count;
    }
}
'@

$sources = foreach ($file in 'IJobAction.cs','SeatBinding.cs','JobLedger.cs','RouteSearch.cs','SeatWalk.cs','Travel.cs','Bedtime.cs') {
    [IO.File]::ReadAllText((Join-Path $PSScriptRoot $file))
}
$names = 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Linq'
function Test-BedtimeCompilation([string]$Root,[string[]]$References,[string[]]$Extra,[IO.Stream]$OutputStream) {
    $refs = foreach ($name in $References) {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Root "$name.dll"))
    }
    $trees = foreach ($code in ($sources + $Extra)) {
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code)
    }
    $opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BedChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
    $result = $build.Emit($OutputStream)
    if (!$result.Success) { throw (($result.Diagnostics | Where-Object Severity -eq Error) -join [Environment]::NewLine) }
}
$buffer = [IO.MemoryStream]::new()
Test-BedtimeCompilation $PSHOME $names @($fixture,$cases) $buffer
$checks = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.BedChecks')
Write-Output "$($checks::Run()) bedtime checks passed in simulated frames."
if ($Game) {
    $refs = $names + @('System.Xml.ReaderWriter','System.Private.Xml','xTile','MonoGame.Framework',
        'Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces')
    $inputSignatures = @'
namespace StardewBridge;
static class Booths
{
    public static bool CanMoveInput(bool allowFade=false) => throw new System.NotSupportedException();
    public static bool HoldMove(int direction) => throw new System.NotSupportedException();
    public static void ReleaseFrame() => throw new System.NotSupportedException();
}
static class Festivals
{
    public static bool Question(StardewValley.Menus.DialogueBox box,string name,params string[] keys) => throw new System.NotSupportedException();
    public static bool Click(StardewValley.Menus.DialogueBox box,int index) => throw new System.NotSupportedException();
}
'@
    Test-BedtimeCompilation $Game $refs @($inputSignatures) ([IO.Stream]::Null)
    Write-Output 'Bedtime and Travel compiled against installed game and SMAPI assemblies.'
}
