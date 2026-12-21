param([string]$Game)
$ErrorActionPreference = 'Stop'
# 假帧只允许读地图、发本席方向键。实际坐标由测试推进，走路代码不能改写。
$fixture = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
namespace Microsoft.Xna.Framework
{
    public readonly record struct Point(int X,int Y);
    public readonly record struct Vector2(float X,float Y);
}
namespace StardewModdingAPI
{
    static class Context
    {
        public static int ScreenId;
        public static bool IsWorldReady=true, IsPlayerFree=true, IsSplitScreen=true, IsMainPlayer=false;
    }
}
namespace StardewValley
{
    [Flags] enum CollisionMask { Buildings=1, Furniture=2, Objects=4, TerrainFeatures=8, LocationSpecific=16, Characters=32 }
    class GameLocation
    {
        public string NameOrUniqueName="Farm";
        public readonly List<Farmer> farmers=new();
        public readonly List<Point> warps=new();
        public readonly HashSet<Point> Walls=new(), Actors=new(), Touch=new(), Objects=new();
        public int LayerWidth=5, LayerHeight=1, Reads;
        public GameLocation Map => this;
        public GameLocation GetLayer(string layer) => this;
        public bool isTileOnMap(int x,int y) => x>=0 && x<LayerWidth && y>=0 && y<LayerHeight;
        public bool isTilePassable(Vector2 t)
        {
            Reads++;
            return !Walls.Contains(new((int)t.X,(int)t.Y));
        }
        public string doesTileHaveProperty(int x,int y,string key,string layer) =>
            key=="TouchAction" && Touch.Contains(new(x,y)) ? "Warp" : null;
        public bool IsTileOccupiedBy(Vector2 t, CollisionMask mask, CollisionMask passable=0)
        {
            var p=new Point((int)t.X,(int)t.Y);
            return (mask&CollisionMask.Characters)!=0 && Actors.Contains(p) || (mask&CollisionMask.Objects)!=0 && Objects.Contains(p);
        }
    }
    class Farmer
    {
        public long UniqueMultiplayerID;
        public bool IsLocalPlayer=true, CanMove=true, UsingTool=false, isEating=false;
        public int health=100;
        public object controller, TemporaryItem, CursorSlotItem;
        public bool isRidingHorse() => false;
        public bool IsSitting() => false;
        public GameLocation currentLocation;
        public Point StandingPixel { get; private set; } = new(32,32);
        public Point TilePoint => new(StandingPixel.X/64,StandingPixel.Y/64);
        public void Advance(int dx,int dy) => StandingPixel=new(StandingPixel.X+dx,StandingPixel.Y+dy);
    }
    class Game1
    {
        public static Farmer player;
        public static GameLocation currentLocation;
        public static object input, CurrentEvent, activeClickableMenu, currentMinigame, locationRequest;
        public static readonly Game1 game1=new(), Date=new();
        public int TotalDays;
        public bool IsActiveNoOverlay=true;
        public static bool paused, HostPaused, freezeControls, eventUp, dialogueUp;
        public static bool IsFading() => false;
    }
}
namespace StardewBridge
{
    static class Booths
    {
        public static readonly Dictionary<object,int> Held=new();
        public static bool Manual;
        public static bool CanMoveInput() => !Manual && !Held.ContainsKey(Game1.input);
        public static bool HoldMove(int dir) => CanMoveInput() && Held.TryAdd(Game1.input,dir);
        public static void ReleaseFrame() => Held.Remove(Game1.input);
    }

    public static class WalkChecks
    {
        private static int checks;
        private static void Check(bool ok,string name)
        {
            if (!ok) throw new Exception(name);
            checks++;
        }

        private sealed class Scene
        {
            public readonly GameLocation Map=new();
            public readonly Farmer Actor;
            public readonly JobLedger Ledger;
            public readonly JobRequest Job;
            public readonly SeatBinding Binding;
            public readonly SeatWalk Walk;
            public readonly object Input=new();
            public readonly HashSet<Point> Reserved=new();
            public long Now=0, Sample=1;
            public int Key => Booths.Held.GetValueOrDefault(Input,-1);

            public Scene(int x=4,int y=0,int reach=0,int screen=1,int budget=128)
            {
                string seat="p"+(screen+1);
                var world=new SeatBinding.World("farm","load",101);
                var helper=new SeatBinding.Player(200+screen,"Helper",true,true,true,screen);
                var host=new SeatBinding.Player(101,"Host",true,false,true,0);
                Binding=new SeatBinding(world,seat,helper,screen);
                if (!Binding.Check(world,new Dictionary<string,string>{{seat,helper.Name}},new[]{host,helper},
                    new(screen,helper.Id,helper.Name,true,true,false,true))) throw new Exception("invalid binding");
                Actor=new Farmer {UniqueMultiplayerID=helper.Id,currentLocation=Map};
                Map.farmers.Add(Actor);
                Select();
                Ledger=new JobLedger("farm","day",0,seat);
                Job=new JobRequest(1,"job","farm","day",0,"round",seat,helper.Id.ToString(),0,1,"A",
                    "scope",7000,reach==0 ? "walk" : "water",new JobArgs(seat,"Farm",new[]{x,y}));
                Ledger.Receive(Job,0);
                if (!Ledger.TryStart(Job)) throw new Exception("invalid job");
                Walk=new SeatWalk(Binding,Ledger,Job,Sample,20000,reach,(a,b)=>Reserved.Contains(new(a,b)),budget);
            }
            public void Select()
            {
                Context.ScreenId=Binding.Screen;
                Game1.input=Input;
                Game1.player=Actor;
                Game1.currentLocation=Actor.currentLocation;
            }
            public string Tick()
            {
                Select();
                return Walk.Tick(++Sample,Now+=20);
            }
            public void Advance()
            {
                Select();
                Actor.Advance(Key==1 ? 4 : Key==3 ? -4 : 0,Key==2 ? 4 : Key==0 ? -4 : 0);
                Walk.ReleaseFrame();
                if (Key!=-1) throw new Exception("key held after frame");
            }
            public string Run()
            {
                for(int i=0; i<220; i++)
                {
                    string status=Tick();
                    if (status!="running") return status;
                    Advance();
                }
                throw new Exception("no bounded exit");
            }
        }

        private static void PassInFrontOfCabins(int first,int second,bool sameFrame=false)
        {
            // 春 16 日返程现场的 (19,10) 至 (26,14)。两人从 (23,11)、(22,11) 迎面错车。
            var west=new Scene(0,0,screen:first);
            var east=new Scene(7,0,screen:second);
            west.Actor.Advance(4*64,64);
            east.Actor.Advance(3*64,64);
            foreach(var s in new[]{west,east})
            {
                s.Map.LayerWidth=8;
                s.Map.LayerHeight=5;
                foreach(int x in new[]{2,5,6}) s.Map.Walls.Add(new(x,0));
                s.Map.farmers.Add(s==west ? east.Actor : west.Actor);
            }
            void Step(Scene s,Scene peer,(int X,int Y)? reservation)
            {
                if(s.Walk.Status!="running") return;
                s.Reserved.Clear();
                if(reservation is { } tile) s.Reserved.Add(new(tile.X,tile.Y));
                s.Tick();
                s.Advance();
                if(s.Actor.TilePoint==peer.Actor.TilePoint) throw new Exception("walked into another helper");
            }
            for(int i=0;i<400 && (west.Walk.Status=="running" || east.Walk.Status=="running");i++)
            {
                var last=west.Walk.NextTile;
                Step(west,east,east.Walk.NextTile);
                Step(east,west,sameFrame ? west.Walk.NextTile : last);
            }
            Check(west.Walk.Status=="completed" && east.Walk.Status=="completed" &&
                west.Actor.TilePoint==new Point(0,0) && east.Actor.TilePoint==new Point(7,0),
                $"two helpers stuck in a mirrored detour: {first}/{second}");
        }

        public static int Run()
        {
            PassInFrontOfCabins(2,3);
            PassInFrontOfCabins(2,3,true);
            PassInFrontOfCabins(3,2);
            PassInFrontOfCabins(1,2);
            PassInFrontOfCabins(2,1);
            PassInFrontOfCabins(1,3);
            PassInFrontOfCabins(3,1);
            var gap=new GameLocation();
            gap.Actors.Add(new(1,0));
            Check(!SeatWalk.Blocked(gap,1,0),"a passing actor cannot close the cabin");
            gap.Objects.Add(new(1,0));
            Check(SeatWalk.Blocked(gap,1,0),"blocked by a solid object");
            gap.Objects.Clear();
            Check(!SeatWalk.Blocked(gap,1,0),"reopen a cleared tile");
            gap.warps.Add(new(2,0));
            Check(SeatWalk.Blocked(gap,2,0),"a warp is not a walkable way out");
            var standing=new Scene(0);
            Check(standing.Walk.Tick(1,10)=="running" && standing.Key==-1,"cached sample does not confirm arrival");
            Check(standing.Tick()=="completed" && standing.Key==-1,"already there, next fresh sample confirms");
            var s=new Scene();
            s.Map.LayerHeight=2;
            s.Map.Actors.Add(new(3,1));
            Check(s.Tick()=="running" && s.Key==1,"visible teammate does not stop movement");
            s.Advance();
            s.Map.Objects.Add(new(1,0));
            Check(s.Tick()=="running" && s.Key is 2 or 3,"new object requires detour");
            s.Advance();
            Check(s.Run()=="completed" && s.Actor.TilePoint==new Point(4,0),"turn and arrive");
            var result=s.Ledger.Finish(s.Job,"completed",s.Walk.Reason,"done",s.Walk.Evidence);
            Check(result.status=="completed" && result.evidence.GetProperty("afterSample").GetInt64()>1,"observed arrival");

            s=new Scene();
            s.Map.NameOrUniqueName="BusStop";
            var leg=new SeatWalk(s.Binding,s.Ledger,s.Job,1,20000,waypoint:("BusStop",1,0));
            Check(leg.Tick(2,20)=="running" && s.Key==1,"internal waypoint uses current map");
            leg.ReleaseFrame();
            s.Actor.Advance(64,0);
            Check(leg.Tick(3,40)=="completed" && s.Ledger.Owns(s.Job) && s.Job.args.map=="Farm"
                && s.Job.args.tile[0]==4,"a leg preserves original owner and destination");
            Check(s.Tick()=="interrupted" && s.Key==-1,"normal walk still rejects a different map");
            leg=new SeatWalk(s.Binding,s.Ledger,s.Job,3,20000,waypoint:("Town",1,0));
            Check(leg.Tick(4,60)=="interrupted" && s.Key==-1,"wrong waypoint map");

            s=new Scene();
            var other=new Farmer {UniqueMultiplayerID=303};
            other.Advance(64,0);
            s.Map.farmers.Add(other);
            Check(s.Tick()=="running" && s.Key==-1 && s.Walk.Reason=="occupied","yield without moving");
            int reads=s.Map.Reads;
            Check(s.Tick()=="running" && s.Key==-1 && s.Map.Reads==reads,"no search every waiting frame");
            s.Map.farmers.Remove(other);
            s.Map.Walls.Add(new(2,0));
            Check(s.Run()=="blocked" && s.Walk.Reason=="no_path","new wall observed when replanning after yield");
            s=new Scene();
            s.Map.Actors.Add(new(2,0));
            Check(s.Tick()=="running" && s.Key==-1,"moving NPC in narrow corridor");
            s.Map.Actors.Clear();
            Check(s.Run()=="completed","resume on fresh path");
            s=new Scene(reach:1);
            s.Reserved.Add(new(4,0));
            Check(s.Tick()=="running" && s.Key==-1,"another seat owns target");
            s.Reserved.Clear();
            s.Map.Walls.Add(new(4,0));
            Check(s.Run()=="completed" && s.Actor.TilePoint==new Point(3,0) && s.Ledger.Owns(s.Job),
                "field work still owns the command at adjacent position");
            s=new Scene();
            s.Map.warps.Add(new(1,0));
            Check(s.Tick()=="blocked" && s.Key==-1,"no stepping on a warp");
            s=new Scene();
            s.Map.Touch.Add(new(1,0));
            Check(s.Tick()=="blocked" && s.Key==-1,"no touch action");
            s=new Scene(budget:1);
            Check(s.Tick()=="blocked" && s.Walk.Reason=="route_limit" && s.Map.Reads<=1,"search budget is not no path");
            s=new Scene();
            for(int i=0; i<100 && s.Tick()=="running"; i++) s.Walk.ReleaseFrame();
            Check(s.Walk.Reason=="stuck" && s.Key==-1,"same pixel, no progress");
            s=new Scene();
            s.Now=20000;
            Check(s.Tick()=="blocked" && s.Walk.Reason=="timeout" && s.Key==-1,"monotonic deadline");
            s=new Scene();
            s.Tick();
            s.Actor.currentLocation=new GameLocation();
            Check(s.Tick()=="interrupted" && s.Key==-1,"replacement map, same name");
            s=new Scene();
            s.Actor.UniqueMultiplayerID=303;
            Check(s.Tick()=="interrupted" && s.Key==-1,"human replaced assistant on bound screen");
            s=new Scene();
            s.Tick();
            s.Actor.Advance(128,0);
            Check(s.Tick()=="interrupted" && s.Key==-1,"unexpected displacement");
            s=new Scene();
            s.Tick();
            s.Walk.ReleaseFrame();
            Booths.Manual=true;
            Check(s.Tick()=="interrupted" && s.Key==-1,"manual input");
            Booths.Manual=false;
            Check(s.Tick()=="interrupted" && s.Key==-1,"manual stop is terminal");
            s=new Scene();
            s.Tick();
            s.Binding.Revoke();
            Check(s.Tick()=="cancelled" && s.Key==-1,"bound screen revoked");

            var a=new Scene();
            var b=new Scene(screen:2);
            a.Walk.Tick(2,20);
            Check(a.Key==-1 && b.Key==-1,"wrong screen cannot press");
            a.Tick();
            b.Tick();
            Check(a.Key==1 && b.Key==1,"two independent seats");
            a.Walk.ReleaseFrame();
            Check(a.Key==1 && b.Key==1,"wrong screen cannot release");
            a.Select();
            a.Ledger.Stop(a.Job,"manual");
            a.Walk.Stop();
            Check(a.Key==-1 && b.Key==1,"release only the correct owner");
            b.Advance();
            Check(b.Run()=="completed" && a.Tick()=="cancelled","unrelated seat finishes");

            a=new Scene();
            b=new Scene(screen:2);
            b.Actor.Advance(128,0);
            var left=b.Job with {args=new JobArgs("p3","Farm",new[]{0,0}),request="left",seq=2};
            b.Ledger.Stop(b.Job,"replace");
            b.Ledger.Receive(left,0);
            b.Ledger.TryStart(left);
            var back=new SeatWalk(b.Binding,b.Ledger,left,1,20000,0,(x,y)=>a.Walk.NextTile==(x,y));
            a.Tick();
            b.Select();
            Check(back.Tick(2,20)=="running" && back.Reason=="occupied" && b.Key==-1,"other path reserves next step");
            a.Select();
            Booths.ReleaseFrame();
            a.Ledger.Stop(a.Job,"new_task");
            var replacement=a.Job with {request="B",seq=2};
            a.Ledger.Receive(replacement,0);
            a.Ledger.TryStart(replacement);
            var next=new SeatWalk(a.Binding,a.Ledger,replacement,2,20000);
            next.Tick(3,40);
            a.Walk.Stop();
            Check(a.Key==1 && a.Walk.NextTile==null,"old release cannot clear the new owner");
            next.Stop();
            b.Select();
            Check(back.Tick(3,200)=="running" && b.Key==3,"reservation removed, fresh route to left");
            back.Stop();
            Check(Booths.Held.Count==0,"no held frame remains");
            return checks;
        }
    }
}
'@

$sources = foreach ($file in 'IJobAction.cs','SeatBinding.cs','JobLedger.cs','RouteSearch.cs','SeatWalk.cs') {
    [IO.File]::ReadAllText((Join-Path $PSScriptRoot $file))
}
$names = 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory'
function Test-WalkCompilation([string]$Root,[string[]]$References,[string]$Extra,[IO.Stream]$OutputStream) {
    $refs = foreach ($name in $References) {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Root "$name.dll"))
    }
    $trees = foreach ($code in ($sources + $Extra)) {
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code)
    }
    $opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('SeatWalkChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
    $result = $build.Emit($OutputStream)
    if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
}
$buffer = [IO.MemoryStream]::new()
Test-WalkCompilation $PSHOME $names $fixture $buffer
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.WalkChecks')
Write-Output "$($cases::Run()) walking checks passed in simulated frames."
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
    Test-WalkCompilation $Game $refs $inputSignatures ([IO.Stream]::Null)
    Write-Output 'SeatWalk compiled against installed game and SMAPI assemblies.'
}
