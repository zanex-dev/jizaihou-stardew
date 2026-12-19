using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Tools;
using Stock = StardewValley.Object;

namespace StardewBridge;

// 仅应玩家请求查找通往出货箱的完整路径。确认只授权沿途逐格清障，不负责投递。
internal sealed class BinPassage
{
    private static readonly Point[] Steps = { new(0,-1),new(1,0),new(0,1),new(-1,0) };
    private const int MaxHits = 3, Reserve = 22;
    private const string Changed = "出货路线、角色或工具已变化，请重新查看";
    private sealed record Target(int Index, Stock Item, string Id, string Name, int Hardness);
    private sealed record Preview(Farm Map, Farmer Owner, int Day, Point Start, ShippingBin Bin, Point BinTile,
        List<Point> Route, List<Target> Targets, Pickaxe Pick, int Slot, int Selected, int Health,
        string Key, string Label);

    private Preview plan;
    private int index, cleared, winding, frames, stepFrames;
    private string note;
    public bool Busy { get; private set; }

    public void Stop()
    {
        plan = null;
        Busy = false;
        note = null;
        index = cleared = winding = frames = stepFrames = 0;
    }

    private string End(string message)
    {
        Stop();
        return note = message;
    }

    // 每个格子的进入代价固定。优先队列按已清格数、步数排序，首次到达即为该格最优方案。
    // -1 禁行，0 可行，1 为能清掉的障碍。只返回完整路径，且不包含起点。
    internal static List<Point> Path(Point start, HashSet<Point> goals, Func<Point,int> cost)
    {
        if (goals.Count == 0) return null;
        var previous = new Dictionary<Point,Point> { [start] = start };
        var queue = new PriorityQueue<Point,(int hits,int distance)>();
        queue.Enqueue(start,(0,0));
        while (queue.TryDequeue(out var p,out var rank))
        {
            if (goals.Contains(p))
            {
                var path = new List<Point>();
                for (;p != start;p = previous[p]) path.Add(p);
                path.Reverse();
                return path;
            }
            foreach (var step in Steps)
            {
                var next = p+step;
                if (previous.Count >= 12000) return null;
                if (!previous.TryAdd(next,p)) continue;
                int delta = cost(next);
                if (delta is 0 or 1 && rank.hits+delta <= MaxHits)
                    queue.Enqueue(next,(rank.hits+delta,rank.distance+1));
            }
        }
        return null;
    }

    // 仅限原版农场自然生成的两种石头和季节杂草。普通背包石头、矿脉、树枝均不在内。
    internal static string Kind(Stock item)
    {
        if (!Depot.Safe(item) || item.Stack != 1 || item.MinutesUntilReady is < 0 or > 1 ||
            item.readyForHarvest.Value || item.shakeTimer > 0) return null;
        return item.QualifiedItemId switch
        {
            "(O)343" or "(O)450" when item.IsBreakableStone() && item.fragility.Value == 0 => "小石头",
            "(O)674" or "(O)675" or "(O)676" or "(O)677" or "(O)678" or "(O)679" or
            "(O)784" or "(O)785" or "(O)786" when item.IsWeeds() && item.fragility.Value == 2 => "杂草",
            _ => null
        };
    }

    private static Stock Obstacle(Farm map, Point p)
    {
        var pos = p.ToVector2();
        if (!map.isTileOnMap(p.X,p.Y) || !map.Objects.TryGetValue(pos,out var item) ||
            Kind(item)==null || item.Location!=map || item.TileLocation!=pos ||
            map.terrainFeatures.ContainsKey(pos) || map.isWaterTile(p.X,p.Y) ||
            map.IsTileBlockedBy(pos,CollisionMask.All & ~(CollisionMask.Objects | CollisionMask.Farmers),CollisionMask.None,false) ||
            map.doesTileHaveProperty(p.X,p.Y,"TouchAction","Back")!=null ||
            map.doesTileHaveProperty(p.X,p.Y,"TemporaryBarrier","Back")!=null ||
            map.doesTileHaveProperty(p.X,p.Y,"Action","Buildings")!=null) return null;
        foreach (var w in map.warps)
            if (w.X==p.X && w.Y==p.Y) return null;
        var area = new Rectangle(p.X*64,p.Y*64,64,64);
        foreach (var f in map.farmers)
            if (f.TilePoint==p || area.Intersects(f.GetBoundingBox())) return null;
        return item;
    }

    private static List<Point> Route(Farm map, Farmer me) =>
        Path(me.TilePoint,Shipping.Goals(map),p => Shipping.Walkable(map,me,p) ? 0 : Obstacle(map,p)!=null ? 1 : -1);

    private static bool Local(Farm map,Farmer me) =>
        Context.IsWorldReady && !Context.IsMainPlayer && me.IsLocalPlayer && Seats.Current() is "p2" or "p3" or "p4" &&
        map==Game1.getFarm() && map.NameOrUniqueName=="Farm" && me.currentLocation==map &&
        Game1.locationRequest==null && Game1.currentMinigame==null && Game1.CurrentEvent==null &&
        Game1.activeClickableMenu==null && !Game1.dialogueUp && !Game1.eventUp && !Game1.IsFading() &&
        !Game1.IsChatting && Game1.textEntry==null && map.afterQuestion==null && me.controller==null &&
        !me.isEating && !me.isRidingHorse() && !me.IsSitting() && !me.canOnlyWalk &&
        me.TemporaryItem==null && me.CursorSlotItem==null && me.health>me.maxHealth/2 &&
        me.team.GetIncomingProposal()==null && me.team.GetOutgoingProposal()==null;

    private static bool Control() => Game1.game1.IsActiveNoOverlay && !Game1.paused && !Game1.HostPaused &&
        !Game1.freezeControls && Booths.CanMoveInput() && Game1.input.GetMouseState() is
            { MiddleButton:ButtonState.Released, XButton1:ButtonState.Released, XButton2:ButtonState.Released };

    private static string InspectKey(Farmer me) => $"{Game1.Date.TotalDays}:{me.UniqueMultiplayerID}:{me.TilePoint.X}:{me.TilePoint.Y}";

    public object Read()
    {
        var actions = new List<object>();
        var me = Game1.player;
        if (!Busy && Game1.currentLocation is Farm map && Local(map,me) && me.CanMove && !me.UsingTool && !me.isMoving())
        {
            actions.Add(new {op="passage.inspect",label="查看出货路线",args=new {key=InspectKey(me)},confirm=false});
            if (plan!=null && !PreviewValid(map,me)) End(Changed);
            if (plan!=null)
                actions.Add(new {op="passage.clear",label=plan.Label,args=new {key=plan.Key},confirm=true});
        }
        else if (!Busy && plan!=null) End(Changed);
        return new {status=note,actions};
    }

    private string Inspect(Farm map, Farmer me)
    {
        Stop();
        var route = Route(map,me);
        if (route==null) return note="未找到只需清理至多三格小石头或杂草的完整路线，请检查通道和出货箱";
        var targets = new List<Target>();
        var labels = new List<string>();
        for (int i=0;i<route.Count;i++)
        {
            var p = route[i];
            if (Shipping.Walkable(map,me,p)) continue;
            var obj = Obstacle(map,p);
            if (obj==null) return End(Changed);
            string kind = Kind(obj);
            targets.Add(new(i,obj,obj.QualifiedItemId,kind,obj.MinutesUntilReady));
            labels.Add($"({p.X},{p.Y}) {kind}");
        }
        int n=targets.Count;
        if (n==0) return note="已有通往出货箱的路，无需清障";
        int slot=-1;
        for (int i=0;i<Math.Min(12,me.Items.Count);i++)
            if (me.Items[i] is Pickaxe tool && tool.GetType()==typeof(Pickaxe) && tool.isHeavyHitter())
            { slot=i; break; }
        if (slot<0) return note="请在本席工具栏准备一把原版镐";
        if (me.Stamina < Reserve+2*n || Game1.timeOfDay >= 2200)
            return note="开路后须预留 22 体力，22:00 起不再清障";
        foreach (var bin in Shipping.Bins(map))
            if (Shipping.Adjacent(bin,route[^1],out var tile))
            {
                string label=$"清理出货路线 · {string.Join("、",labels)}。第 {slot+1} 格镐，每格一次，"+
                    $"最多 {n} 镐，消耗至多 {2*n} 体力，限 90 秒。清完即停，须另行确认出货";
                plan=new(map,me,Game1.Date.TotalDays,me.TilePoint,bin,tile,route,targets,(Pickaxe)me.Items[slot],
                    slot,me.CurrentToolIndex,me.health,Guid.NewGuid().ToString("N"),label);
                return note=label;
            }
        return End(Changed);
    }

    private bool Same(Farm map, Farmer me) =>
        map==plan.Map && me==plan.Owner && Game1.Date.TotalDays==plan.Day &&
        me.health>=plan.Health && Game1.timeOfDay<2200 && me.Items.Count>plan.Slot &&
        ReferenceEquals(me.Items[plan.Slot],plan.Pick) && plan.Pick.isHeavyHitter();

    private bool PreviewValid(Farm map, Farmer me) =>
        Same(map,me) && me.TilePoint==plan.Start && me.CurrentToolIndex==plan.Selected &&
        me.Stamina>=Reserve+2*plan.Targets.Count && RemainingPath(map,me);

    private bool Unchanged(Target hit)
    {
        var item = Obstacle(plan.Map,plan.Route[hit.Index]);
        return ReferenceEquals(item,hit.Item) && item.QualifiedItemId==hit.Id &&
               item.MinutesUntilReady==hit.Hardness && Kind(item)==hit.Name;
    }

    private bool RemainingPath(Farm map, Farmer me)
    {
        foreach (var bin in Shipping.Bins(map))
        {
            if (bin!=plan.Bin || !Shipping.Adjacent(bin,plan.Route[^1],out var tile) || tile!=plan.BinTile) continue;
            int t=cleared;
            for (int i=index;i<plan.Route.Count;i++)
            {
                if (t<plan.Targets.Count && plan.Targets[t].Index==i)
                {
                    if (!Unchanged(plan.Targets[t++])) return false;
                }
                else if (!Shipping.Walkable(map,me,plan.Route[i])) return false;
            }
            return t==plan.Targets.Count;
        }
        return false;
    }

    public string Run(string op,JsonElement args)
    {
        if (Busy) return "本席正在清障";
        var me=Game1.player;
        if (Game1.currentLocation is not Farm map || !Local(map,me) || !Control() ||
            !me.CanMove || me.UsingTool || me.isMoving() || args.ValueKind!=JsonValueKind.Object ||
            !args.TryGetProperty("key",out var k) || k.ValueKind!=JsonValueKind.String) return End(Changed);
        if (op=="passage.inspect" && k.GetString()==InspectKey(me)) return Inspect(map,me);
        if (op!="passage.clear" || plan==null || k.GetString()!=plan.Key || !PreviewValid(map,me))
            return End(Changed);
        // 确认前若已有更省力的路，原预览作废，不把新路线当成同一次授权。
        var fresh = Route(map,me);
        if (fresh==null || fresh.Count!=plan.Route.Count) return End(Changed);
        for (int i=0;i<fresh.Count;i++) if (fresh[i]!=plan.Route[i]) return End(Changed);
        me.CurrentToolIndex=plan.Slot;
        if (me.CurrentTool!=plan.Pick) return End(Changed);
        Busy=true;
        return note="已开始清理出货路线，每格只挥镐一次";
    }

    public string Tick()
    {
        if (!Busy) return null;
        var me=Game1.player;
        if (++frames>5400 || Game1.currentLocation is not Farm map || !Local(map,me) || !Control() ||
            !Same(map,me) || me.CurrentToolIndex!=plan.Slot || me.CurrentTool!=plan.Pick)
            return End("清障已停止，请核对位置、输入和工具");
        var hit=plan.Targets[cleared];
        var goal=plan.Route[hit.Index];
        if (winding>0)
        {
            if (++winding>150) return End("未核实挥镐结果，请接管，勿重复挥镐");
            if (winding<12 || me.UsingTool || !me.CanMove) return null;
            if (map.getObjectAtTile(goal.X,goal.Y)!=null || !Shipping.Walkable(map,me,goal))
                return End($"未核实 ({goal.X},{goal.Y}) {hit.Name} 清除，不再挥镐，请接管");
            winding=0;
            if (++cleared==plan.Targets.Count)
                return End($"已清理 {cleared} 格，已停止，须另行确认出货");
            return null;
        }
        if (!me.CanMove || me.UsingTool || me.Stamina<Reserve+2*(plan.Targets.Count-cleared) || !Unchanged(hit))
            return End(Changed);
        while (index<hit.Index)
        {
            var next=plan.Route[index];
            var center=me.StandingPixel;
            int dx=next.X*64+32-center.X,dy=next.Y*64+32-center.Y;
            if (Math.Abs(dx)<=3 && Math.Abs(dy)<=3) { index++; stepFrames=0; continue; }
            if (++stepFrames>75 || Math.Max(Math.Abs(dx),Math.Abs(dy))>100 || !Shipping.Walkable(map,me,next))
                return End("路线受阻，已停止清障");
            int dir=Math.Abs(dx)>Math.Abs(dy) ? dx>0 ? 1 : 3 : dy>0 ? 2 : 0;
            return Booths.HoldMove(dir) ? null : End("检测到其他输入，已停止清障");
        }
        if (me.isMoving()) return null;
        int direction=Array.IndexOf(Steps,goal-me.TilePoint);
        if (direction<0 || me.toolPower.Value!=0 || !RemainingPath(map,me)) return End(Changed);
        me.faceDirection(direction);
        me.lastClick=new Vector2(goal.X*64+32,goal.Y*64+32);
        var aim=me.GetToolLocation();
        if ((int)aim.X/64!=goal.X || (int)aim.Y/64!=goal.Y) return End("落点不符，未挥镐");
        me.BeginUsingTool();
        winding=1;
        return null;
    }
}
