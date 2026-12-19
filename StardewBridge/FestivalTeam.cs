using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewValley;

namespace StardewBridge;

internal sealed partial class Festivals
{
    internal Func<long,(string seat,Festivals controls,Farmer local)> Partner { get; init; }

    private static int StepsBetween(Point a, Point b) => Math.Abs(a.X-b.X) + Math.Abs(a.Y-b.Y);

    // 分屏中其他角色的副本可能一直显示满血。位置从本屏地图读，生命从对应的本地角色读。
    private IEnumerable<(Farmer who, string seat, Festivals controls, Farmer local)> Party(Farmer me)
    {
        if (Partner == null || !Game1.IsMultiplayer || mine == null || Game1.currentLocation != mine) yield break;
        foreach (var who in mine.farmers)
        {
            if (who.UniqueMultiplayerID == me.UniqueMultiplayerID || who.currentLocation != mine ||
                !who.isActive()) continue;
            var (seat,controls,local) = Partner(who.UniqueMultiplayerID);
            if (controls != null && controls != this && local?.UniqueMultiplayerID == who.UniqueMultiplayerID && local.health > 0)
                yield return (who,seat,controls,local);
        }
    }

    private List<object> AllyView(Farmer me)
    {
        var result = new List<object>();
        foreach (var (who,seat,other,local) in Party(me))
        {
            var role = other.digging && other.floor == mine.mineLevel ? other.trip?.Op ?? "explore" : null;
            result.Add(new { seat,local.health,local.maxHealth,role,distance=StepsBetween(me.TilePoint,who.TilePoint),
                             threat=NearestThreat(mine,who,fighting:true) != null });
        }
        return result;
    }

    private HashSet<Point> TeammateRocks(Farmer me)
    {
        HashSet<Point> reserved = null;
        foreach (var (_,_,other,_) in Party(me))
            if (other.digging && other.floor == floor && (other.stone != null ||
                other.waitForSwing > 0 && (other.trip == null || other.trip.Held == other.miningPick)))
                (reserved ??= new()).Add(other.goal);
        return reserved;
    }

    private bool AllyPlacing(Farmer me)
    {
        foreach (var (_,_,other,_) in Party(me))
            if (other.digging && other.floor == floor && other.trip is Trip peer &&
                (peer.ApproachingStairs || peer.Placing || peer.PlacedFloor == floor)) return true;
        return false;
    }

    private Farmer CoverTarget(Farmer me)
    {
        foreach (var (who,seat,_,_) in Party(me))
            if (who.UniqueMultiplayerID == trip.CoverId && seat == trip.CoverSeat &&
                StepsBetween(me.TilePoint,who.TilePoint) <= 12) return who;
        return null;
    }

    private void CoverStep(Farmer me, Farmer ally)
    {
        var seat = trip.CoverSeat.ToUpperInvariant();
        var destination = ally.TilePoint;
        if (StepsBetween(me.TilePoint,destination) <= 1)
        {
            // 飞蛇能越墙。守在队友身边等它进入剑程，不追到墙后，也不因怪物不可达而撤离。
            var enemy = NearestThreat(mine,ally,fighting:true);
            ClearRoute();
            trip.State = $"在 {seat} 身边警戒";
            if (enemy == null || StepsBetween(destination,enemy.TilePoint) > 1 || me.TilePoint == destination ||
                !FindRoute(me,p => p == destination,1)) return;
        }
        else if (route == null || trip.FollowTile != destination)
        {
            ClearRoute();
            if (!FindRoute(me,p => StepsBetween(p,destination)==1,12))
            { ReturnToExit("无法靠近掩护对象"); return; }
        }
        trip.FollowTile = destination;
        trip.State = $"靠近 {seat}";
        if (MoveAlongRoute(me) is string error)
        {
            if (error == RouteBlocked) ReturnToExit(error);
            else FinishMining(error);
        }
    }
}
