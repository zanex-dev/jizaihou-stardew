param([string]$Game)
$ErrorActionPreference = 'Stop'
# 不提供修改人物坐标、传送、支付、开锁的接口。仅测试驱动在独立帧改画面和人物位置。
$fixture = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Buildings;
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
        public static bool IsWorldReady=true, IsPlayerFree=true, IsSplitScreen=true, IsMainPlayer=false;
    }
}
namespace StardewValley
{
    [Flags] enum CollisionMask { Buildings=1, Furniture=2, Objects=4, TerrainFeatures=8, LocationSpecific=16, Characters=32 }
    class Net<T> { public T Value; }
    record Warp(int X,int Y,string TargetName,int TargetX,int TargetY)
    {
        public readonly Net<bool> npcOnly=new();
    }
    class DoorList { public readonly Dictionary<Point,string> Pairs=new(); }
    class GameLocation
    {
        public string NameOrUniqueName;
        public readonly List<Farmer> farmers=new();
        public readonly List<Warp> warps=new();
        public readonly List<Building> buildings=new();
        public readonly DoorList doors=new();
        public readonly Dictionary<Point,Warp> Gates=new();
        public readonly Dictionary<Point,string> Actions=new();
        public readonly HashSet<Point> Touch=new();
        public readonly HashSet<Point> Walls=new();
        public bool Reject, Green, Winter;
        public int Calls;
        public static bool Festival;
        public int LayerWidth=5, LayerHeight=3;
        public GameLocation Map => this;
        public GameLocation GetLayer(string layer) => this;
        public bool isTileOnMap(int x,int y) => x>=0 && x<LayerWidth && y>=0 && y<LayerHeight;
        public bool isTilePassable(Vector2 p) => !Walls.Contains(new((int)p.X,(int)p.Y));
        public string doesTileHaveProperty(int x,int y,string key,string layer) =>
            key=="Action" ? Actions.GetValueOrDefault(new(x,y)) :
            key=="TouchAction" && Touch.Contains(new(x,y)) ? "Bus" : null;
        public bool IsTileOccupiedBy(Vector2 p, CollisionMask mask, CollisionMask passable=0) => false;
        public bool IsGreenRainingHere() => Green;
        public bool IsWinterHere() => Winter;
        public static bool AreStoresClosedForFestival() => Festival;
        public Warp getWarpFromDoor(Point p,Farmer who)
        {
            foreach(var b in buildings)
                if(b.Door==p) return b.Entrance();
            return Gates.GetValueOrDefault(p);
        }
        public bool performAction(string action,Farmer who,xTile.Dimensions.Location at)
        {
            var p=new Point(at.X,at.Y);
            if(who!=Game1.player || who.currentLocation!=this || who.TilePoint!=new Point(at.X,at.Y+1)
                || Actions[p]!=action) throw new Exception("unexpected interaction");
            Calls++;
            if(Reject) return false;
            Game1.Begin(Gates[p]);
            return true;
        }
    }
    class Friendship { public int Points; }
    class Farmer
    {
        public long UniqueMultiplayerID=-201;
        public bool IsLocalPlayer=true, CanMove=true, UsingTool, isEating, HasTownKey;
        public int health=100;
        public object controller, TemporaryItem, CursorSlotItem;
        public bool isRidingHorse() => false;
        public bool IsSitting() => false;
        public GameLocation currentLocation;
        public readonly Net<string> homeLocation=new(){Value="Cabin_a"};
        public readonly HashSet<string> mailReceived=new();
        public readonly Dictionary<string,Friendship> friendshipData=new();
        public Point StandingPixel { get; private set; } = new(32,96);
        public Point TilePoint => new(StandingPixel.X/64,StandingPixel.Y/64);
        public void Place(int x,int y) => StandingPixel=new(x*64+32,y*64+32);
    }
    record LocationRequest(string Name);
    static class Utility { public static bool HasAnyPlayerSeenEvent(string id) => false; }
    class Game1
    {
        public static readonly Dictionary<string,GameLocation> Locations=new();
        public static GameLocation getLocationFromName(string name) => Locations.GetValueOrDefault(name);
        public static Farmer player, MasterPlayer;
        public static GameLocation currentLocation;
        public static object input=new(), CurrentEvent, activeClickableMenu, currentMinigame;
        public static LocationRequest locationRequest;
        public static readonly Game1 game1=new(), Date=new();
        public int TotalDays;
        public bool IsActiveNoOverlay=true;
        public static int timeOfDay=1000,dayOfMonth=1,year=1,xLocationAfterWarp,yLocationAfterWarp;
        public static string shortDayNameFromDayOfSeason(int day) => day==3 ? "Wed" : "Mon";
        public static bool paused, HostPaused, freezeControls, eventUp, dialogueUp, isWarping, Fading;
        public static bool IsFading() => Fading;
        public static void Begin(Warp gate)
        {
            locationRequest=new(gate.TargetName);
            xLocationAfterWarp=gate.TargetX;
            yLocationAfterWarp=gate.TargetY;
            Fading=isWarping=true;
        }
    }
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
        public GameLocation Inside;
        public Point Door=new(0,0);
        public bool BuildingNow;
        public int Calls;
        public Point getPointForHumanDoor() => Door;
        public GameLocation GetIndoors() => Inside;
        public bool isUnderConstruction(bool ignoreUpgrades=false) => BuildingNow;
        public Warp Entrance() => new(Door.X,Door.Y,Inside.NameOrUniqueName,Inside.warps[0].X,Inside.warps[0].Y-1);
        public bool doAction(Vector2 p,Farmer who)
        {
            if(who!=Game1.player || who.TilePoint!=new Point(Door.X,Door.Y+1)
                || p!=new Vector2(Door.X,Door.Y)) throw new Exception("wrong cabin");
            ++Calls;
            Game1.Begin(Entrance());
            return true;
        }
    }
}
namespace StardewBridge
{
    static class Booths
    {
        public static int Key=-1;
        public static bool Manual;
        public static bool CanMoveInput(bool allowFade=false) => !Manual && Key==-1 && (allowFade || !Game1.Fading);
        public static bool HoldMove(int dir)
        {
            if(!CanMoveInput()) return false;
            Key=dir;
            return true;
        }
        public static void ReleaseFrame() => Key=-1;
    }
}
'@

$cases = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Buildings;
namespace StardewBridge;
public static class TravelChecks
{
    public static string Arrival;
    public static string MapEntry;
    private static int checks;
    private static void Check(bool ok,string name)
    {
        if(!ok) throw new Exception(name);
        ++checks;
    }
    private sealed class Scene
    {
        internal readonly Farmer Me=new();
        internal readonly JobLedger Ledger=new("farm","load",0,"p2");
        internal readonly SeatBinding Binding;
        internal readonly JobRequest Job;
        internal readonly Travel Trip;
        internal readonly HashSet<Point> Reserved=new();
        internal readonly GameLocation Farm=new(){NameOrUniqueName="Farm"};
        internal readonly GameLocation Bus=new(){NameOrUniqueName="BusStop"};
        internal readonly GameLocation Town=new(){NameOrUniqueName="Town"};
        internal readonly GameLocation Shop=new(){NameOrUniqueName="SeedShop"};
        internal readonly Cabin Home=new(){NameOrUniqueName="Cabin_a",OwnerId=-201};
        internal readonly Warp Exit=new(5,1,"BusStop",0,1);
        internal readonly Building House;
        internal long Sample=1,Now=0;
        internal int Key => Booths.Key;
        internal Scene(string goal="BusStop",string start="Farm",int x=0,string enterOnly=null,bool entry=false)
        {
            Booths.Key=-1;
            Booths.Manual=Game1.eventUp=Game1.freezeControls=Game1.isWarping=Game1.Fading=GameLocation.Festival=false;
            Context.IsPlayerFree=true;
            Context.ScreenId=1;
            Game1.input=new();
            Game1.timeOfDay=1000;
            Game1.dayOfMonth=1;
            Game1.Date.TotalDays=0;
            Game1.locationRequest=null;
            Game1.Locations.Clear();
            foreach(var map in new[]{Farm,Bus,Town,Shop,Home}) Game1.Locations.Add(map.NameOrUniqueName,map);
            Game1.MasterPlayer=new Farmer{UniqueMultiplayerID=101};
            Game1.player=Me;
            Me.currentLocation=Game1.currentLocation=Game1.Locations[start];
            Farm.warps.Add(Exit);
            Bus.warps.Add(new(-1,1,"Farm",4,1));
            Bus.warps.Add(new(5,1,"Town",0,1));
            Home.warps.Add(new(1,2,"Farm",0,1));
            Farm.buildings.Add(House=new Building{Inside=Home});
            Door("SeedShop","LockedDoorWarp 0 1 SeedShop 900 1700");
            var world=new SeatBinding.World("farm","load",101);
            var helper=new SeatBinding.Player(-201,"Helper",true,true,true,1);
            var host=new SeatBinding.Player(101,"Host",true,false,true,0);
            Binding=new SeatBinding(world,"p2",helper,1);
            if(!Binding.Check(world,new Dictionary<string,string>{{"p2","Helper"}},new[]{host,helper},
                new(1,helper.Id,helper.Name,true,true,false,true))) throw new Exception("invalid binding");
            Job=new JobRequest(1,"job","farm","load",0,"round","p2","-201",0,1,"A","grant",5000,
                enterOnly!=null ? "bedtime" : "travel",new JobArgs("p2",enterOnly ?? goal,new[]{x,1},
                    entry ? System.Text.Json.JsonSerializer.SerializeToElement(new{enterOnly=true}) : null));
            Ledger.Receive(Job,0);
            if(!Ledger.TryStart(Job)) throw new Exception("invalid job");
            Trip=new Travel(Binding,Ledger,Job,Sample,60000,(x,y)=>Reserved.Contains(new(x,y)),
                Job.args.data.HasValue ? Job.args.map : enterOnly);
        }
        internal void Door(string name,string action)
        {
            Point p=new(0,0);
            Town.doors.Pairs[p]=name;
            Town.Actions[p]=action;
            Town.Gates[p]=new Warp(0,0,name,0,1);
            Game1.Locations[name]=Shop;
            Shop.NameOrUniqueName=name;
        }
        internal string Tick() => Trip.Tick(++Sample,Now+=20);
        internal void Advance()
        {
            var p=Me.TilePoint;
            var to=new Point(p.X+(Key==1 ? 1 : Key==3 ? -1 : 0),p.Y+(Key==2 ? 1 : Key==0 ? -1 : 0));
            Trip.ReleaseFrame();
            if(Key!=-1) throw new Exception("held across frames");
            var w=Me.currentLocation.warps.Find(w=>w.X==to.X && w.Y==to.Y);
            if(w!=null) Game1.Begin(w);
            else Me.Place(to.X,to.Y);
        }
        internal void Land(GameLocation map,int x=0,int y=1)
        {
            Game1.locationRequest=null;
            Game1.isWarping=Game1.Fading=false;
            Me.currentLocation=Game1.currentLocation=map;
            Me.Place(x,y);
        }
    }

    public static int Run()
    {
        var s=new Scene();
        s.Me.Place(4,1);
        Check(s.Tick()=="running" && s.Key==1,"edge uses a single direction");
        s.Advance();
        Check(s.Tick()=="running" && s.Key==-1 && s.Trip.Evidence==null,"pending warp is not arrival");
        s.Land(s.Bus,2);
        Check(s.Tick()=="interrupted" && s.Key==-1 && s.Trip.Evidence==null,"wrong landing");
        s=new Scene();
        s.Me.Place(4,1);
        s.Tick();
        s.Advance();
        Game1.xLocationAfterWarp=2;
        s.Tick();
        s.Land(s.Bus,2);
        Check(s.Tick()=="running" && s.Key==3 && s.Trip.NextMap=="BusStop" && s.Trip.NextTile==(1,1),
            "original engine adjusted map entrance, continue on local map");
        s.Trip.Stop();
        s=new Scene();
        s.Me.Place(4,1);
        s.Tick();
        s.Advance();
        s.Land(s.Town);
        Check(s.Tick()=="interrupted" && s.Key==-1,"unplanned transition");
        s=new Scene();
        s.Tick();
        s.Ledger.Stop(s.Job,"manual");
        Check(s.Tick()=="cancelled" && s.Key==-1,"release on revoked approach");
        s=new Scene("SeedShop","Town");
        Check(s.Tick()=="running" && s.Town.Calls==1,"native door once");
        s.Ledger.Stop(s.Job,"manual");
        s.Land(s.Shop);
        Check(s.Tick()=="cancelled" && s.Trip.Evidence==null && s.Town.Calls==1,"cancel while crossing");
        s=new Scene("SeedShop","Town");
        s.Tick();
        Game1.freezeControls=true;
        Context.IsPlayerFree=false;
        for(int i=0;i<20;i++)
            if(s.Tick()!="running" || s.Key!=-1 || s.Town.Calls!=1) throw new Exception("replayed door");
        s.Land(s.Shop);
        Check(s.Tick()=="running" && s.Trip.Evidence==null,"wait for actionable landing");
        Game1.freezeControls=false;
        Context.IsPlayerFree=true;
        Check(s.Tick()=="completed" && s.Town.Calls==1,"control restored");
        s=new Scene("SeedShop","Town");
        s.Tick();
        s.Now=60000;
        Check(s.Tick()=="unknown" && s.Key==-1 && s.Town.Calls==1,"unfinished warp has unknown effect");
        s=new Scene("SeedShop","Town");
        s.Tick();
        Game1.eventUp=true;
        Check(s.Tick()=="interrupted" && s.Town.Calls==1,"unexpected event in transition");
        s=new Scene("SeedShop","Town");
        s.Tick();
        s.Tick();
        Game1.locationRequest=new LocationRequest("SeedShop");
        Check(s.Tick()=="interrupted" && s.Key==-1 && s.Town.Calls==1,"another warp to same map");
        s=new Scene("SeedShop","Town");
        s.Tick();
        Booths.Manual=true;
        Check(s.Tick()=="interrupted" && s.Town.Calls==1,"manual input during fade");
        s=new Scene("SeedShop","Town");
        var occupant=new Farmer{UniqueMultiplayerID=555,currentLocation=s.Shop};
        s.Shop.farmers.Add(occupant);
        Check(s.Tick()=="running" && s.Town.Calls==0 && s.Key==-1,"occupied landing");
        occupant.Place(4,1);
        Check(s.Tick()=="running" && s.Town.Calls==1,"only continue when landing clears");
        s=new Scene("SeedShop","Town");
        Game1.timeOfDay=1700;
        Check(s.Tick()=="blocked" && s.Trip.Reason=="closed" && s.Town.Calls==0,"at closing time");
        s=new Scene("SeedShop","Town");
        Game1.dayOfMonth=3;
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"unrestored Wednesday");
        s=new Scene("SeedShop","Town");
        GameLocation.Festival=true;
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"festival");
        s=new Scene("SeedShop","Town");
        s.Town.Reject=true;
        Check(s.Tick()=="blocked" && s.Tick()=="blocked" && s.Town.Calls==1,"game refused entry");
        s=new Scene("SeedShop","Town");
        s.Me.Place(1,1);
        s.Tick();
        s.Advance();
        Game1.timeOfDay=1800;
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"door closed en route");
        s=new Scene("SeedShop","Town");
        s.Door("SeedShop","Bus");
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"unknown action refused");
        s=new Scene("CommunityCenter","Town");
        s.Door("CommunityCenter","WarpCommunityCenter");
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"locked community center");
        s=new Scene("CommunityCenter","Town");
        s.Door("CommunityCenter","WarpCommunityCenter");
        Game1.MasterPlayer.mailReceived.Add("ccDoorUnlock");
        Check(s.Tick()=="running" && s.Town.Calls==1,"already unlocked center");
        s=new Scene("FishShop","Town");
        s.Door("FishShop","LockedDoorWarp 0 1 FishShop 900 1700");
        Game1.timeOfDay=800;
        s.Me.mailReceived.Add("willyHours");
        Check(s.Tick()=="running" && s.Town.Calls==1,"Willy early opening");
        s=new Scene("SeedShop","Town");
        s.Door("SeedShop","LockedDoorWarp 0 1 SeedShop 900 1700 Pierre 500");
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"friendship threshold");
        s=new Scene();
        s.Exit.npcOnly.Value=true;
        Check(s.Tick()=="blocked" && s.Key==-1,"NPC-only warp");
        s=new Scene();
        s.Farm.warps.Clear();
        s.Farm.warps.Add(new(1,1,"BusStop",0,1));
        s.Farm.Touch.Add(new(1,1));
        Check(s.Tick()=="blocked" && s.Key==-1,"no unrelated touch action on an exit");
        s=new Scene();
        s.Farm.Walls.Add(new(4,1));
        s.Farm.warps.Add(new(5,2,"BusStop",0,1));
        Check(s.Tick()=="running" && s.Trip.NextMap=="Farm","other exit on same map");
        s.Trip.Stop();
        s=new Scene("Desert");
        s.Farm.warps.Add(new(5,2,"Desert",0,1));
        Check(s.Tick()=="blocked" && s.Key==-1,"no bus fare or outside map");
        s=new Scene("Cabin_a","Farm",1);
        Check(Travel.Home(s.Me)==s.Home && s.Tick()=="running" && s.House.Calls==1,"own cabin");
        s.Land(s.Home,1);
        Check(s.Tick()=="completed","cabin landing");
        s=new Scene("Cabin_a");
        s.Home.OwnerId=101;
        Check(Travel.Home(s.Me)==null && s.Tick()=="blocked" && s.House.Calls==0,"not this seat's cabin");
        s=new Scene("Cabin_a");
        s.House.BuildingNow=true;
        Check(s.Tick()=="blocked" && s.House.Calls==0,"under construction");
        s=new Scene(enterOnly:"Cabin_a");
        s.Tick();
        s.Land(s.Home,1);
        Check(s.Tick()=="completed" && s.Ledger.Owns(s.Job),"internal return does not settle bedtime");
        s=new Scene("Cabin_a",entry:true);
        Check(s.Tick()=="blocked" && s.House.Calls==0 && s.Key==-1,"public entry cannot substitute for bedtime");
        s=new Scene("SeedShop","Town",entry:true);
        s.Me.Place(1,1);
        Check(s.Tick()=="blocked" && s.Town.Calls==0 && s.Key==-1,"entry rejected after original tile changed");
        s=new Scene("SeedShop","Town",entry:true);
        Game1.timeOfDay=1800;
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"entry only still checks opening hours");
        s=new Scene("SeedShop","Town",entry:true);
        Check(s.Tick()=="running" && s.Town.Calls==1,"entry still asks original door");
        s.Land(s.Shop,1);
        Check(s.Tick()=="interrupted" && s.Trip.Evidence==null,"entry still checks exact doorway landing");
        s=new Scene("Saloon","Town",entry:true);
        s.Door("Saloon","LockedDoorWarp 0 1 Saloon 1200 2400");
        Game1.timeOfDay=1150;
        Check(s.Tick()=="blocked" && s.Town.Calls==0,"saloon closed before noon");
        s=new Scene("Saloon","Town",entry:true);
        s.Door("Saloon","LockedDoorWarp 0 1 Saloon 1200 2400");
        Game1.timeOfDay=1200;
        Check(s.Tick()=="running" && s.Town.Calls==1,"saloon entry uses native door at noon");
        s.Land(s.Shop);
        s.Reserved.Add(new(0,2));
        Check(s.Tick()=="completed" && s.Town.Calls==1 && s.Shop.Calls==0,"no shop interaction after entry");
        var side=System.Text.Json.JsonSerializer.SerializeToElement(s.Trip.Evidence).GetProperty("stepAside");
        Check(side.ValueKind==System.Text.Json.JsonValueKind.Array && side[0].GetInt32()==0 &&
            side[1].GetInt32()==0,"saloon suggests a clear tile for the guest");
        s=new Scene(x:4,entry:true);
        s.Me.Place(4,1);
        Check(s.Tick()=="running" && s.Key==1,"entry walks toward real exit");
        s.Advance();
        Game1.xLocationAfterWarp=2;
        Check(s.Tick()=="running" && s.Trip.Evidence==null,"pending warp cannot finish entry");
        s.Land(s.Bus,2);
        Game1.freezeControls=true;
        Check(s.Tick()=="running" && s.Trip.Evidence==null,"entry waits for control");
        Game1.freezeControls=false;
        s.Reserved.Add(new(2,2));
        s.Bus.Walls.Add(new(1,1));
        s.Bus.Touch.Add(new(3,1));
        Check(s.Tick()=="completed" && s.Key==-1 && s.Me.TilePoint==new Point(2,1),
            "enter only stays at adjusted landing");
        var entered=s.Ledger.Finish(s.Job,"completed",s.Trip.Reason,"done",s.Trip.Evidence);
        Check(entered.status=="completed" && entered.evidence.GetProperty("enterOnly").GetBoolean() &&
            entered.evidence.GetProperty("map").GetString()=="BusStop" && entered.evidence.GetProperty("ready").GetBoolean() &&
            entered.evidence.GetProperty("tile")[0].GetInt32()==4 && entered.evidence.GetProperty("actualTile")[0].GetInt32()==2,
            "original ticket and actual landing are distinct");
        var aside=entered.evidence.GetProperty("stepAside");
        Check(aside[0].GetInt32()==2 && aside[1].GetInt32()==0,
            "offer a passable tile beside the landing, avoiding warps, walls and reservations");
        MapEntry=System.Text.Json.JsonSerializer.Serialize(new{job=s.Job,receipt=entered});
        s=new Scene("Farm","Cabin_a");
        s.Me.Place(1,1);
        Check(s.Tick()=="running" && s.Key==2,"walk out of cabin");
        s.Advance();
        s.Land(s.Farm);
        Check(s.Tick()=="completed","farm landing");
        s=new Scene();
        s.Me.Place(4,1);
        s.Reserved.Add(new(4,1));
        Check(s.Tick()=="running" && s.Key==-1,"reserved standing tile");
        s=new Scene();
        s.Tick();
        s.Advance();
        s.Exit.npcOnly.Value=true;
        for(int i=0;i<10 && s.Tick()=="running";i++) s.Advance();
        Check(s.Trip.Status!="completed" && Game1.locationRequest==null,"warp revoked while walking");
        s=new Scene();
        s.Tick();
        s.Advance();
        s.Land(s.Bus);
        Check(s.Tick()=="interrupted","no unexpected shortcut");
        s=new Scene();
        Context.ScreenId=2;
        Check(s.Tick()=="running" && s.Key==-1,"unrelated screen");
        Context.ScreenId=1;
        s.Me.UniqueMultiplayerID=313;
        Check(s.Tick()=="interrupted" && s.Key==-1,"seat replaced by human");
        s=new Scene();
        s.Tick();
        s.Trip.Stop();
        Check(s.Key==-1 && s.Tick()=="cancelled","explicit stop");
        s=new Scene();
        s.Me.Place(4,1);
        s.Tick();
        s.Binding.Revoke();
        Check(s.Tick()=="cancelled" && s.Key==-1 && s.Trip.NextMap==null,"lost binding during exit");
        s=new Scene();
        s.Tick();
        Game1.Date.TotalDays++;
        Check(s.Tick()=="interrupted" && s.Key==-1,"next day");
        s=new Scene("SeedShop","Farm",2);
        var friend=new Farmer{UniqueMultiplayerID=101,currentLocation=s.Farm};
        friend.Place(1,2);
        s.Farm.farmers.Add(friend);
        for(int i=0;i<60 && s.Tick()=="running";i++)
        {
            if(!s.Ledger.Owns(s.Job)) throw new Exception("waypoint replaced the command");
            friend.currentLocation=s.Bus;
            if(Game1.locationRequest is { } request)
            {
                int calls=s.Town.Calls;
                if(s.Trip.Tick(s.Sample,s.Now)!="running" || s.Town.Calls!=calls)
                    throw new Exception("cached sample resumed movement");
                s.Land(Game1.Locations[request.Name]);
            }
            else s.Advance();
        }
        Check(s.Trip.Status=="completed" && s.Town.Calls==1 && s.Key==-1 && s.Me.TilePoint==new Point(2,1)
            && s.Me.currentLocation==s.Shop,"Farm to BusStop to Town to shop then requested tile");
        var result=s.Ledger.Finish(s.Job,"completed",s.Trip.Reason,"done",s.Trip.Evidence);
        Check(result.status=="completed" && result.evidence.GetProperty("hops").GetInt32()==3,"verified final landing");
        Check(result.evidence.GetProperty("ready").GetBoolean(),"Python checks control after landing");
        Arrival=System.Text.Json.JsonSerializer.Serialize(new {job=result.Command,receipt=result});
        return checks;
    }
}
'@

$sources = foreach ($file in 'IJobAction.cs','SeatBinding.cs','JobLedger.cs','RouteSearch.cs','SeatWalk.cs','Travel.cs') {
    [IO.File]::ReadAllText((Join-Path $PSScriptRoot $file))
}
$names = 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Linq'
function Test-TravelCompilation([string]$Root,[string[]]$References,[string[]]$Extra,[IO.Stream]$OutputStream) {
    $refs = foreach ($name in $References) {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Root "$name.dll"))
    }
    $trees = foreach ($code in ($sources + $Extra)) {
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code)
    }
    $opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('TravelChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
    $result = $build.Emit($OutputStream)
    if (!$result.Success) { throw (($result.Diagnostics | Where-Object Severity -eq Error) -join [Environment]::NewLine) }
}
$buffer = [IO.MemoryStream]::new()
Test-TravelCompilation $PSHOME $names @($fixture,$cases) $buffer
$checks = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.TravelChecks')
Write-Output "$($checks::Run()) travel checks passed in simulated frames."
if ($env:JIZAI_TRAVEL_TEST -eq 'print') { Write-Output $checks::Arrival }
if ($env:JIZAI_TRAVEL_TEST -eq 'entry') { Write-Output $checks::MapEntry }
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
'@
    Test-TravelCompilation $Game $refs @($inputSignatures) ([IO.Stream]::Null)
    Write-Output 'Travel compiled against installed game and SMAPI assemblies.'
}
