using System;
using System.Collections.Generic;
using System.Globalization;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;

namespace StardewBridge;

// 在已核实的副屏创建并逐帧推进。一单只有一个行走实例，行走到邻格不结清田间作业。
internal sealed class SeatWalk : IJobAction
{
    private const CollisionMask Solids = CollisionMask.Buildings | CollisionMask.Furniture |
        CollisionMask.Objects | CollisionMask.TerrainFeatures | CollisionMask.LocationSpecific;
    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly Farmer actor;
    private readonly GameLocation origin;
    private readonly string expectedMap;
    private readonly (int X,int Y) target;
    private readonly long beforeSample, deadlineMs;
    private readonly int reach, searchBudget;
    private readonly Func<int,int,bool> reserved;
    private IReadOnlyList<(int X,int Y)> route;
    private (int X,int Y) from;
    private int step, stalled, bestDistance;
    private long lastSample, retryAt;
    private object held;
    public string Status { get; private set; } = "running";
    public string Reason { get; private set; } = "starting";
    public object Evidence { get; private set; }
    public (int X,int Y)? NextTile => Status=="running" && route!=null && binding.Bound && ledger.Owns(job)
        ? route[step] : null;

    public SeatWalk(SeatBinding binding, JobLedger ledger, JobRequest cmd, long beforeSample, long deadlineMs,
        int reach=0, Func<int,int,bool> reserved=null, int searchBudget=4096,
        (string Map,int X,int Y)? waypoint=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        job=cmd;
        actor=Game1.player;
        origin=Game1.currentLocation;
        var tile=cmd.args.tile;
        // 只改变这段路的站位，授权、撤销和最终目的地仍归原单。
        expectedMap=waypoint?.Map ?? cmd.args.map;
        target=waypoint is { } leg ? (leg.X,leg.Y) : (tile[0],tile[1]);
        this.beforeSample=lastSample=beforeSample;
        this.deadlineMs=deadlineMs;
        this.reach=reach;
        this.reserved=reserved;
        this.searchBudget=searchBudget;
    }

    // UpdateTicked 归还本帧样本。旧回调不清下一单的输入，其他屏只撤权。
    public void ReleaseFrame()
    {
        if (held==null || Context.ScreenId!=binding.Screen) return;
        if (ReferenceEquals(held,Game1.input) && (ledger.Active==null || ledger.Active==job))
            Booths.ReleaseFrame();
        held=null;
    }

    public void Stop()
    {
        if (Status=="running") End("cancelled","stopped");
        ReleaseFrame();
    }

    private string End(string status, string reason)
    {
        Reason=reason;
        return Status=status;
    }

    private bool Occupied(int x,int y)
    {
        if (reserved?.Invoke(x,y)==true || origin.IsTileOccupiedBy(new Vector2(x,y),CollisionMask.Characters))
            return true;
        foreach (var other in origin.farmers)
            if (other!=actor && other.TilePoint==new Point(x,y)) return true;
        return false;
    }

    // 探路不走原版碰撞触发分支。不踩传送格，暂占单独交给寻路器决定绕行或等待。
    internal static bool Blocked(GameLocation map,int x,int y)
    {
        var tile=new Vector2(x,y);
        if (!map.isTileOnMap(x,y) || !map.isTilePassable(tile) ||
            map.doesTileHaveProperty(x,y,"TouchAction","Back")!=null ||
            map.doesTileHaveProperty(x,y,"TemporaryBarrier","Back")!=null ||
            map.IsTileOccupiedBy(tile,Solids,Solids)) return true;
        foreach (var warp in map.warps)
            if (warp.X==x && warp.Y==y) return true;
        return false;
    }

    private RouteSearch.Cell Read(int x,int y)
    {
        if (Blocked(origin,x,y)) return RouteSearch.Cell.Blocked;
        return Occupied(x,y) ? RouteSearch.Cell.Occupied : RouteSearch.Cell.Open;
    }

    private string Yield(long now, bool crossing=false)
    {
        route=null;
        // 两席迎面相遇时，同时重算会反复绕到同一侧。按席位错开约一步的时间。
        int delay=crossing ? binding.Seat switch { "p3"=>400, "p4"=>800, _=>0 } : 0;
        retryAt=now+160+delay;
        Reason="occupied";
        return Status;
    }

    public string Tick(long sample, long nowMs)
    {
        if (Context.ScreenId!=binding.Screen) return Status;
        ReleaseFrame();
        if (Status!="running") return Status;
        if (!ledger.Owns(job) || !binding.Bound) return End("cancelled","revoked");
        if (!Context.IsWorldReady || Context.IsMainPlayer || !Context.IsSplitScreen ||
            actor==null || Game1.player!=actor || !actor.IsLocalPlayer ||
            !binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) ||
            binding.Seat!=job.seat || binding.Farm.Save!=job.save ||
            actor.UniqueMultiplayerID.ToString(CultureInfo.InvariantCulture)!=job.farmer)
            return End("interrupted","seat_changed");
        if (origin==null || Game1.currentLocation!=origin || actor.currentLocation!=origin ||
            origin.NameOrUniqueName!=expectedMap || Game1.Date.TotalDays!=job.day)
            return End("interrupted","world_changed");
        if (!Context.IsPlayerFree || !Game1.game1.IsActiveNoOverlay || Game1.paused || Game1.HostPaused ||
            Game1.freezeControls || Game1.locationRequest!=null || Game1.IsFading() || Game1.eventUp ||
            Game1.CurrentEvent!=null || Game1.currentMinigame!=null || Game1.activeClickableMenu!=null ||
            Game1.dialogueUp || actor.controller!=null || !actor.CanMove || actor.UsingTool || actor.isEating ||
            actor.isRidingHorse() || actor.IsSitting() || actor.TemporaryItem!=null || actor.CursorSlotItem!=null ||
            actor.health<=0 || !Booths.CanMoveInput()) return End("interrupted","control_changed");
        if (nowMs>=deadlineMs) return End("blocked","timeout");
        if (sample<=lastSample) return Status;
        lastSample=sample;
        if (nowMs<retryAt) return Status;
        var layer=origin.Map?.GetLayer("Back");
        if (layer==null || origin.Map.GetLayer("Buildings")==null ||
            !origin.isTileOnMap(target.X,target.Y) || reach is not (0 or 1))
            return End("blocked","invalid_target");
        if (Occupied(target.X,target.Y)) return Yield(nowMs);
        var tile=actor.TilePoint;
        var here=(tile.X,tile.Y);
        var center=actor.StandingPixel;
        if (route!=null)
        {
            var next=route[step];
            if (here!=from && here!=next) return End("interrupted","displaced");
            if (Math.Abs(next.X*64+32-center.X)<=3 && Math.Abs(next.Y*64+32-center.Y)<=3)
            {
                from=next;
                bestDistance=int.MaxValue;
                if (++step==route.Count) route=null;
            }
            if (route!=null)
            {
                var cell=Read(route[step].X,route[step].Y);
                if (cell==RouteSearch.Cell.Occupied) return Yield(nowMs,crossing:true);
                if (cell==RouteSearch.Cell.Blocked) route=null;
            }
        }
        if (route==null)
        {
            var plan=RouteSearch.Find(layer.LayerWidth,layer.LayerHeight,here,target,reach,Read,searchBudget);
            switch (plan.State)
            {
                case RouteSearch.Status.Wait: return Yield(nowMs);
                case RouteSearch.Status.NoPath: return End("blocked","no_path");
                case RouteSearch.Status.Limit: return End("blocked","route_limit");
                case RouteSearch.Status.Arrived:
                    Evidence=new {map=origin.NameOrUniqueName,tile=new[]{tile.X,tile.Y},
                        beforeSample,afterSample=sample,actorConfirmed=true};
                    return End("completed","arrived");
            }
            route=plan.Steps;
            from=here;
            step=0;
            bestDistance=int.MaxValue;
        }

        // 转弯先向当前通道中心对齐。只发送一个方向，下一帧再看实际像素进展。
        var goal=route[step];
        int dx=goal.X*64+32-center.X, dy=goal.Y*64+32-center.Y;
        int distance=Math.Abs(dx)+Math.Abs(dy);
        if (distance<bestDistance) { bestDistance=distance; stalled=0; }
        else if (++stalled>=60) return End("blocked","stuck");
        bool horizontal=from.Y==goal.Y ? Math.Abs(dy)<=3 : Math.Abs(dx)>3;
        int direction=horizontal ? dx>0 ? 1 : 3 : dy>0 ? 2 : 0;
        if (!Booths.HoldMove(direction)) return End("interrupted","input_busy");
        held=Game1.input;
        Reason="moving";
        return Status;
    }
}
