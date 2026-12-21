using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Locations;

namespace StardewBridge;

// 每段只保留当前屏的实景出口。过门后重新读图，不把入口动作或淡出当作抵达。
internal sealed class Travel : IJobAction
{
    private sealed record Exit(Point At,string Map,Point Landing,string Action=null,Building House=null)
    {
        public bool WalkThrough => Action==null && House==null;
    }

    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly Farmer actor;
    private readonly string destination;
    private readonly bool enterOnly;
    private readonly long beforeSample,deadlineMs;
    private readonly Func<int,int,bool> reserved;
    private readonly HashSet<string> visited=new();
    private readonly List<(Exit Gate,Point Stand)> choices=new();
    private GameLocation here;
    private SeatWalk walk;
    private Exit gate;
    private Point stand,landing;
    private long lastSample;
    private bool crossing,transition;
    private LocationRequest pending;
    private int steps,hops;
    private object held;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="starting";
    public object Evidence { get; private set; }
    public (int X,int Y)? NextTile => Status!="running" || !binding.Bound || !ledger.Owns(job) ? null :
        crossing && !transition && gate.WalkThrough ? (gate.At.X,gate.At.Y) : walk?.NextTile;
    public string NextMap => NextTile.HasValue ? here.NameOrUniqueName : null;

    // 内部作业可在本人小屋入口继续。外部仅进图的作业只能选公共地图，args.tile 必须是出发格。
    public Travel(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,
        Func<int,int,bool> reserved=null,string enterOnly=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        job=cmd;
        actor=Game1.player;
        here=Game1.currentLocation;
        destination=enterOnly ?? cmd.args.map;
        this.enterOnly=enterOnly!=null;
        this.beforeSample=lastSample=beforeSample;
        this.deadlineMs=deadlineMs;
        this.reserved=reserved;
    }

    public static Cabin Home(Farmer who) =>
        !string.IsNullOrEmpty(who?.homeLocation.Value) &&
        Game1.getLocationFromName(who.homeLocation.Value) is Cabin home &&
        home.OwnerId==who.UniqueMultiplayerID && home.NameOrUniqueName==who.homeLocation.Value ? home : null;

    private static bool PublicMap(string name) => name is "Farm" or "FarmHouse" or "Town" or "Forest" or "Beach"
        or "BusStop" or "Mountain" or "Mine" or "Saloon" or "SeedShop" or "Blacksmith" or "AnimalShop"
        or "FishShop" or "ScienceHouse" or "Hospital" or "CommunityCenter" or "ArchaeologyHouse"
        or "ManorHouse";

    private bool Allowed(string name) => PublicMap(name) ||
        name!=null && name==actor.homeLocation.Value && Home(actor)!=null;

    private IEnumerable<Exit> Exits(GameLocation map)
    {
        foreach(var w in map.warps)
            if(!w.npcOnly.Value && Allowed(w.TargetName) && (!map.isTileOnMap(w.X,w.Y) ||
                map.doesTileHaveProperty(w.X,w.Y,"TouchAction","Back")==null &&
                map.doesTileHaveProperty(w.X,w.Y,"TemporaryBarrier","Back")==null))
                yield return new(new(w.X,w.Y),w.TargetName,new(w.TargetX,w.TargetY));
        foreach(var pair in map.doors.Pairs)
        {
            if(!Allowed(pair.Value)) continue;
            var p=pair.Key;
            string action=map.doesTileHaveProperty(p.X,p.Y,"Action","Buildings");
            if(action==null || action.Split(' ',2)[0] is not ("Warp" or "LockedDoorWarp" or "WarpCommunityCenter"))
                continue;
            var w=map.getWarpFromDoor(p,actor);
            if(w!=null && w.TargetName==pair.Value)
                yield return new(p,w.TargetName,new(w.TargetX,w.TargetY),action);
        }
        if(map.NameOrUniqueName!="Farm") yield break;
        foreach(var b in map.buildings)
        {
            if(b.GetIndoors() is not FarmHouse home || !Allowed(home.NameOrUniqueName) ||
                home.warps.Count==0 || b.isUnderConstruction(true)) continue;
            var p=b.getPointForHumanDoor();
            var w=map.getWarpFromDoor(p,actor);
            if(w!=null && w.TargetName==home.NameOrUniqueName)
                yield return new(p,w.TargetName,new(w.TargetX,w.TargetY),House:b);
        }
    }

    // 在门前再验一次时段与可见条件。实际开门仍交原版 performAction / doAction 裁决。
    private bool Open(GameLocation map,Exit exit)
    {
        if(exit.Action==null) return true;
        var a=exit.Action.Split(' ',StringSplitOptions.RemoveEmptyEntries);
        if(a[0]=="WarpCommunityCenter")
            return exit.Map=="CommunityCenter" && (Game1.MasterPlayer.mailReceived.Contains("ccDoorUnlock") ||
                Game1.MasterPlayer.mailReceived.Contains("JojaMember"));
        if(a.Length<4 || a[3]!=exit.Map) return false;
        if(a[0]=="Warp") return true;
        if(a.Length<6 || !int.TryParse(a[4],out int open) || !int.TryParse(a[5],out int close) ||
            GameLocation.AreStoresClosedForFestival()) return false;
        if(exit.Map=="SeedShop" && Game1.shortDayNameFromDayOfSeason(Game1.dayOfMonth)=="Wed" &&
            !Utility.HasAnyPlayerSeenEvent("191393") && !actor.HasTownKey) return false;
        if(Game1.year==1 && map.IsGreenRainingHere() && map.NameOrUniqueName is not ("Beach" or "Forest"))
            return true;
        if(exit.Map=="FishShop" && actor.mailReceived.Contains("willyHours")) open=800;
        if(!actor.HasTownKey && (Game1.timeOfDay<open || Game1.timeOfDay>=close)) return false;
        return a.Length<8 || int.TryParse(a[7],out int min) && (min<=0 || map.IsWinterHere() ||
            actor.friendshipData.TryGetValue(a[6],out var friend) && friend.Points>=min);
    }

    // 地图名只约束范围。连通性、门和落点都来自本局，不猜农场布局。
    private string FirstHop(out string reason)
    {
        reason="no_route";
        var seen=new HashSet<string>(visited);
        var queue=new Queue<(GameLocation Map,string First)>();
        queue.Enqueue((here,null));
        while(queue.Count!=0)
        {
            var (map,first)=queue.Dequeue();
            foreach(var exit in Exits(map))
            {
                if(seen.Contains(exit.Map)) continue;
                if(!Open(map,exit))
                {
                    if(exit.Map==destination) reason="closed";
                    continue;
                }
                if(exit.Map==destination) return first ?? exit.Map;
                if(Game1.getLocationFromName(exit.Map) is not { } next || next.NameOrUniqueName!=exit.Map) continue;
                seen.Add(exit.Map);
                queue.Enqueue((next,first ?? exit.Map));
            }
        }
        return null;
    }

    private void Approaches(string next)
    {
        foreach(var exit in Exits(here))
        {
            if(exit.Map!=next || !Open(here,exit)) continue;
            void Add(int dx,int dy)
            {
                var p=new Point(exit.At.X+dx,exit.At.Y+dy);
                if(here.isTileOnMap(p.X,p.Y) && here.isTilePassable(new Vector2(p.X,p.Y))) choices.Add((exit,p));
            }
            Add(0,1);
            if(exit.WalkThrough) { Add(0,-1); Add(-1,0); Add(1,0); }
        }
        var from=actor.TilePoint;
        int Distance(Point p) => Math.Abs(from.X-p.X)+Math.Abs(from.Y-p.Y);
        choices.Sort((a,b)=>Distance(b.Stand).CompareTo(Distance(a.Stand)));
    }

    private bool Occupied(GameLocation map,Point p)
    {
        if(map==here && reserved?.Invoke(p.X,p.Y)==true) return true;
        if(map.isTileOnMap(p.X,p.Y) && map.IsTileOccupiedBy(new Vector2(p.X,p.Y),CollisionMask.Characters)) return true;
        foreach(var other in map.farmers)
            if(other!=actor && other.currentLocation==map && other.TilePoint==p) return true;
        return false;
    }

    public void ReleaseFrame()
    {
        walk?.ReleaseFrame();
        if(held==null || Context.ScreenId!=binding.Screen) return;
        if(ReferenceEquals(held,Game1.input) && (ledger.Active==null || ledger.Active==job)) Booths.ReleaseFrame();
        held=null;
    }

    public void Stop()
    {
        if(Status=="running") Report("cancelled","stopped");
        walk?.Stop();
        ReleaseFrame();
    }

    private string Report(string status,string reason)
    {
        Reason=reason;
        return Status=status;
    }

    // 只建议落点旁的一格。助手须另持步行授权，起步时再次验证实际碰撞与占用。
    private int[] StepAside(Point p)
    {
        if (here.NameOrUniqueName is not ("BusStop" or "Forest" or "Town" or "Saloon")) return null;
        foreach (var (dx,dy) in new[]{(0,1),(0,-1),(1,0),(-1,0)})
        {
            var q=new Point(p.X+dx,p.Y+dy);
            if (!SeatWalk.Blocked(here,q.X,q.Y) && !Occupied(here,q)) return new[]{q.X,q.Y};
        }
        return null;
    }

    private string Arrived(long sample)
    {
        var p=actor.TilePoint;
        if (enterOnly && job.op=="travel")
        {
            if (!here.isTileOnMap(p.X,p.Y)) return Report("interrupted","unexpected_landing");
            // tile 与原单逐项核对，另存游戏实际落点。地图过场或失去控制时不会走到这里。
            Evidence=new {map=here.NameOrUniqueName,tile=job.args.tile,actualTile=new[]{p.X,p.Y},enterOnly=true,
                stepAside=StepAside(p),beforeSample,afterSample=sample,actorConfirmed=true,ready=true,hops};
        }
        else Evidence=new {map=here.NameOrUniqueName,tile=new[]{p.X,p.Y},beforeSample,afterSample=sample,
            actorConfirmed=true,ready=true,hops};
        return Report("completed","arrived");
    }

    private string Cross()
    {
        if(actor.TilePoint!=stand && (!gate.WalkThrough || actor.TilePoint!=gate.At))
            return Report("interrupted","displaced");
        if(!Exits(here).Contains(gate)) return Report("interrupted","exit_changed");
        if(!Open(here,gate)) return Report("blocked","closed");
        var next=Game1.getLocationFromName(gate.Map);
        if(next==null || next.NameOrUniqueName!=gate.Map) return Report("blocked","no_route");
        if(Occupied(here,gate.At) || Occupied(next,gate.Landing))
            return Report("running","occupied");
        landing=gate.Landing;
        if(gate.WalkThrough)
        {
            if(++steps>60) return Report("blocked","stuck");
            int dir=gate.At.Y<stand.Y ? 0 : gate.At.X>stand.X ? 1 : gate.At.Y>stand.Y ? 2 : 3;
            if(!Booths.HoldMove(dir)) return Report("interrupted","input_busy");
            held=Game1.input;
        }
        else
        {
            bool used=gate.House!=null ? gate.House.doAction(new Vector2(gate.At.X,gate.At.Y),actor)
                : here.performAction(gate.Action,actor,new xTile.Dimensions.Location(gate.At.X,gate.At.Y));
            if(!used && Game1.locationRequest==null) return Report("blocked","door_refused");
            pending=Game1.locationRequest;
        }
        crossing=true;
        return Report("running","crossing");
    }

    public string Tick(long sample,long nowMs)
    {
        if(Context.ScreenId!=binding.Screen) return Status;
        ReleaseFrame();
        if(Status!="running") return Status;
        if(!ledger.Owns(job) || !binding.Bound) return Report("cancelled","revoked");
        if(!Context.IsWorldReady || Context.IsMainPlayer || !Context.IsSplitScreen || actor==null ||
            Game1.player!=actor || !actor.IsLocalPlayer || !binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) ||
            binding.Seat!=job.seat || binding.Farm.Save!=job.save ||
            actor.UniqueMultiplayerID.ToString(CultureInfo.InvariantCulture)!=job.farmer)
            return Report("interrupted","seat_changed");
        if(here==null || Game1.Date.TotalDays!=job.day) return Report("interrupted","world_changed");
        if(Game1.eventUp || Game1.CurrentEvent!=null || Game1.currentMinigame!=null ||
            Game1.activeClickableMenu!=null || Game1.dialogueUp || !Game1.game1.IsActiveNoOverlay ||
            Game1.paused || Game1.HostPaused || actor.controller!=null || actor.UsingTool || actor.isEating ||
            actor.isRidingHorse() || actor.IsSitting() || actor.TemporaryItem!=null || actor.CursorSlotItem!=null ||
            actor.health<=0 || !Booths.CanMoveInput(crossing)) return Report("interrupted","control_changed");
        if(nowMs>=deadlineMs) return Report(crossing ? "unknown" : "blocked","timeout");
        if(sample<=lastSample) return Status;
        long previous=lastSample;
        lastSample=sample;
        var current=Game1.currentLocation;
        bool fading=Game1.locationRequest!=null || Game1.isWarping || Game1.IsFading();
        bool free=Context.IsPlayerFree && actor.CanMove && !Game1.freezeControls;
        if(crossing)
        {
            if(Game1.locationRequest is { } request)
            {
                if(request.Name!=gate.Map || pending!=null && !ReferenceEquals(pending,request))
                    return Report("interrupted","unexpected_warp");
                // 农场布局与巴士站会修正默认入口。取原版在本屏排定的实际落点。
                if(pending==null && (gate.Map=="BusStop" || gate.Map=="Farm" &&
                    here.NameOrUniqueName is "BusStop" or "Forest"))
                    landing=new(Game1.xLocationAfterWarp,Game1.yLocationAfterWarp);
                pending=request;
            }
            if(fading) { transition=true; return Report("running","crossing"); }
            if(current==here)
            {
                if(transition || !gate.WalkThrough) return Report("running","crossing");
                if(!free || actor.currentLocation!=here) return Report("interrupted","control_changed");
                return Cross();
            }
            if(current?.NameOrUniqueName!=gate.Map || actor.currentLocation!=current || actor.TilePoint!=landing ||
                !current.isTileOnMap(landing.X,landing.Y) || !Allowed(gate.Map))
                return Report("interrupted","unexpected_landing");
            if(!free) return Report("running","landing");
            here=current;
            crossing=transition=false;
            pending=null;
            steps=0;
            ++hops;
            gate=null;
            choices.Clear();
        }
        if(fading || current!=here || actor.currentLocation!=here) return Report("interrupted","unexpected_warp");
        if(!free) return Report("interrupted","control_changed");
        if(!Allowed(here.NameOrUniqueName) || !Allowed(destination)) return Report("blocked","invalid_map");
        if (enterOnly && job.op=="travel" && previous==beforeSample)
        {
            if (!PublicMap(destination) || destination!=job.args.map) return Report("blocked","invalid_map");
            var start=job.args.tile;
            if (actor.TilePoint!=new Point(start[0],start[1]) || !here.isTileOnMap(start[0],start[1]))
                return Report("blocked","start_changed");
        }
        bool final=here.NameOrUniqueName==destination;
        if(final && enterOnly) return Arrived(sample);
        if(!final && gate==null)
        {
            if(choices.Count==0)
            {
                if(!visited.Add(here.NameOrUniqueName)) return Report("blocked","no_route");
                string next=FirstHop(out var reason);
                if(next==null) return Report("blocked",reason);
                Approaches(next);
                if(choices.Count==0) return Report("blocked","no_path");
            }
            (gate,stand)=choices[^1];
            choices.RemoveAt(choices.Count-1);
        }
        walk??=new SeatWalk(binding,ledger,job,previous,deadlineMs,reserved:reserved,searchBudget:12000,
            waypoint:final ? null : (here.NameOrUniqueName,stand.X,stand.Y));
        string status=walk.Tick(sample,nowMs);
        if(status=="blocked" && walk.Reason=="no_path" && choices.Count!=0)
        {
            gate=null;
            walk=null;
            return Report("running","alternate_exit");
        }
        if(status!="completed") return Report(status,walk.Reason);
        walk=null;
        return final ? Arrived(sample) : Cross();
    }
}
