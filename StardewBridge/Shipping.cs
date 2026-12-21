using System;
using System.Collections.Generic;
using System.Reflection;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Menus;

namespace StardewBridge;

// 每席独立。走路的授权到箱旁就结束，投递必须重新选择当下背包中的一堆。
internal sealed class Shipping
{
    internal sealed record Shipment(string id, int slot, string stamp, int count, int quantity,int quality=0)
    {
        // 左键投原堆，右键投新拆出的一件。两个分支都要在原版清单末尾看到同一件回执。
        internal bool Verified(Item original, Item left, Item last, IList<Item> deliveries, int index)
        {
            if (!Shippable(original) || original.Quality!=quality || original.QualifiedItemId!=id || Depot.Stamp(original)!=stamp ||
                !Shippable(last) || last.Quality!=quality || last.Stack!=quantity || last.QualifiedItemId!=id ||
                index<0 || deliveries.Count!=index+1 || deliveries[index]!=last) return false;
            if (quantity==count) return left==null && last==original;
            return quantity==1 && count>1 && left==original && left.Stack==count-1 && last!=original;
        }
    }
    private sealed record Offer(long farmer, int day, int x, int y, Guid bin, int tileX, int tileY, Shipment shipment);
    private sealed record Button(string op, string label, Offer args, bool confirm = true);
    private static readonly Point[] Steps = { new(0,-1), new(1,0), new(0,1), new(-1,0) };
    private const string NoPath = "无路到出货箱";
    private const string Changed = "出货条件已变化，请重新核对";
    private const string Unverified = "出货回执未能核实，请检查背包和出货箱，勿重复提交";
    // 原版 shipItem 在出货箱第一次 Update 前没有农场引用，不能让菜单在这时取走物品。
    private static readonly FieldInfo BinFarm = typeof(ShippingBin).GetField("farm", BindingFlags.Instance | BindingFlags.NonPublic);
    private Farmer actor;
    private Farm origin;
    private int day, frames, stepFrames, replans;
    private Stack<Point> route;
    public bool Busy => actor != null;
    public (string phase,string reason,int quantity) Result { get; private set; }

    private string Report(string phase,string reason,string text,int quantity=0)
    {
        Result=(phase,reason,quantity);
        return text;
    }

    public void Stop()
    {
        if (Busy) Result=("cancelled","stopped",0);
        actor = null;
        origin = null;
        route = null;
    }

    private static bool Idle() => Booths.CanMoveInput() &&
        Game1.input.GetMouseState() is { MiddleButton:ButtonState.Released, XButton1:ButtonState.Released, XButton2:ButtonState.Released };

    private static bool Ready(Farm map, Farmer me) =>
        Context.IsWorldReady && Context.IsPlayerFree && !Context.IsMainPlayer && me.IsLocalPlayer &&
        Seats.Current() is "p2" or "p3" or "p4" &&
        Game1.game1.IsActiveNoOverlay && !Game1.paused && !Game1.HostPaused && !Game1.freezeControls &&
        map == Game1.getFarm() && map.NameOrUniqueName == "Farm" && me.currentLocation == map &&
        Game1.locationRequest == null && !Game1.IsFading() && !Game1.eventUp && Game1.CurrentEvent == null &&
        Game1.currentMinigame == null && !Game1.dialogueUp && map.afterQuestion == null &&
        Game1.activeClickableMenu == null && me.controller == null && me.CanMove && !me.UsingTool && !me.isEating &&
        !me.isRidingHorse() && !me.IsSitting() && me.TemporaryItem == null && me.CursorSlotItem == null &&
        me.health > 0 && Idle();

    internal static IEnumerable<ShippingBin> Bins(Farm map)
    {
        foreach (var b in map.buildings)
            if (b is ShippingBin bin && bin.GetType() == typeof(ShippingBin) && bin.buildingType.Value == "Shipping Bin" &&
                !bin.isUnderConstruction(false) && bin.id.Value != Guid.Empty && bin.GetParentLocation() == map &&
                ReferenceEquals(BinFarm?.GetValue(bin),map))
                yield return bin;
    }

    // doAction 只接受箱体底部的两格。相邻按上下左右算，不隔角操作。
    internal static bool Adjacent(ShippingBin bin, Point p, out Point tile)
    {
        int x = bin.tileX.Value, y = bin.tileY.Value;
        tile = new(p.X > x ? x+1 : x, y);
        return Math.Abs(tile.X-p.X) + Math.Abs(tile.Y-p.Y) == 1;
    }

    internal static bool Produce(Item item) => Depot.Safe(item) && item.Stack <= 999 &&
        item.QualifiedItemId is "(O)24" or "(O)192" or "(O)264" or "(O)256" or "(O)258" or "(O)260" or
            "(O)278" or "(O)272" or "(O)280" or "(O)282";

    private static bool Shippable(Item item) => Depot.Plain(item) && item.Stack<=999 &&
        !item.isLostItem && string.IsNullOrEmpty(item.SetFlagOnPickup);

    private static bool Eligible(Farmer me, int slot)
    {
        if (slot < 0 || slot >= me.MaxItems || slot >= me.Items.Count) return false;
        var item = me.Items[slot];
        if (!Shippable(item) || !item.canBeShipped() || string.IsNullOrEmpty(item.Name)) return false;
        for (int i=0; i<me.Items.Count; i++)
        {
            if (i==slot || me.Items[i] is not StardewValley.Object other) continue;
            if (other.QualifiedItemId == item.QualifiedItemId || other.Name == item.Name || other.DisplayName == item.Name ||
                other.Name == item.DisplayName || other.DisplayName == item.DisplayName) return false;
        }
        return true;
    }

    private string Inspect(Farm map, Farmer me, List<Button> actions, out ShippingBin near)
    {
        near = null;
        bool found = false;
        var p = me.TilePoint;
        Point tile = default;
        foreach (var bin in Bins(map))
        {
            found = true;
            if (Adjacent(bin,p,out tile)) { near = bin; break; }
        }
        if (!found) return "没有可用的原版出货箱";
        if (Busy) return "正在走向出货箱";
        if (!Ready(map,me) || me.isMoving() || Game1.oldKBState.GetPressedKeyCount()!=0)
            return "等待本席停稳、松开按键并关闭菜单";
        if (near == null) tile = default;
        var offer = new Offer(me.UniqueMultiplayerID, Game1.Date.TotalDays, p.X, p.Y,
                              near?.id.Value ?? Guid.Empty, tile.X, tile.Y, null);
        for (int i=0; i<me.Items.Count; i++)
        {
            if (!Eligible(me,i)) continue;
            if (near == null)
            {
                actions.Add(new("ship.walk","走到可达的出货箱旁",offer));
                return "确认后走到箱旁，抵达后另行确认出货";
            }
            var item = me.Items[i];
            var one = new Shipment(item.QualifiedItemId,i,Depot.Stamp(item),item.Stack,1,item.Quality);
            string grade=item.Quality switch { 1=>"银星",2=>"金星",4=>"铱星",_=>"普通" };
            void Add(Shipment s) => actions.Add(new("ship.send",$"出货 {grade}{item.DisplayName} ×{s.quantity}（背包 {i+1}）",
                                                   offer with { shipment = s }));
            Add(one);
            if (item.Stack > 1) Add(one with { quantity=item.Stack });
        }
        return actions.Count > 0 ? "已到出货箱旁" : "没有可单独核实的出货物品";
    }

    public object Read()
    {
        if (!Context.IsWorldReady || Context.IsMainPlayer || Game1.currentLocation is not Farm map) return null;
        var actions = new List<Button>();
        string status = Inspect(map,Game1.player,actions,out var near);
        // 每个分屏拥有各自的背包物件。房主网络副本与助手本地物件分别绑定。
        var lots = new List<object>();
        for (int i=0; i<Game1.player.Items.Count; i++)
            if (Eligible(Game1.player,i))
            {
                var item=Game1.player.Items[i];
                lots.Add(new { id=item.QualifiedItemId, slot=i, count=item.Stack, quality=item.Quality,
                    daily=Produce(item), stamp=Depot.Stamp(item) });
            }
        return new { status, adjacent=near!=null, busy=Busy, lots, actions };
    }

    public string Run(string op, JsonElement args)
    {
        Result=("rejected","offer_changed",0);
        if (Busy || args.ValueKind != JsonValueKind.Object || !Context.IsWorldReady ||
            Game1.currentLocation is not Farm map || Context.IsMainPlayer) return Changed;
        var me = Game1.player;
        var offers = new List<Button>();
        Inspect(map,me,offers,out var near);
        string raw = args.GetRawText();
        foreach (var button in offers)
        {
            if (button.op != op || JsonSerializer.Serialize(button.args) != raw) continue;
            if (op == "ship.send") return Send(map,me,near,button.args);
            var path = Plan(map,me,null);
            if (path == null || path.Count == 0) return Report("blocked","no_path",NoPath);
            actor = me;
            origin = map;
            day = button.args.day;
            route = path;
            frames = stepFrames = replans = 0;
            return Report("started","walking","已开始走向出货箱");
        }
        return Changed;
    }

    // 仅在确认后搜索。路径不包含起点，移动时每一帧再检查下一格。
    internal static Stack<Point> Path(Point start, HashSet<Point> goals, Func<Point,bool> open)
    {
        if (goals.Count == 0) return null;
        var previous = new Dictionary<Point,Point> { [start] = start };
        var queue = new Queue<Point>();
        queue.Enqueue(start);
        while (queue.TryDequeue(out var here) && previous.Count < 12000)
        {
            if (goals.Contains(here))
            {
                var path = new Stack<Point>();
                for (var p=here; p!=start; p=previous[p]) path.Push(p);
                return path;
            }
            foreach (var step in Steps)
            {
                var next = here+step;
                if (previous.TryAdd(next,here) && open(next)) queue.Enqueue(next);
            }
        }
        return null;
    }

    internal static bool Walkable(Farm map, Farmer me, Point p)
    {
        if (!map.isTileOnMap(p.X,p.Y) || !map.isTilePassable(p.ToVector2()) ||
            map.doesTileHaveProperty(p.X,p.Y,"TouchAction","Back")!=null ||
            map.doesTileHaveProperty(p.X,p.Y,"TemporaryBarrier","Back")!=null) return false;
        foreach (var w in map.warps)
            if (w.X == p.X && w.Y == p.Y) return false;
        foreach (var other in map.farmers)
            if (other != me && other.TilePoint == p) return false;
        var box = me.GetBoundingBox();
        box.X = p.X*64 + 32 - box.Width/2;
        box.Y = p.Y*64 + 32 - box.Height/2;
        return !map.isCollidingPosition(box,Game1.viewport,true,0,false,me,false,false,false,skipCollisionEffects:true);
    }

    internal static HashSet<Point> Goals(Farm map)
    {
        var goals = new HashSet<Point>();
        foreach (var bin in Bins(map))
            for (int i=0; i<=1; i++)
                foreach (var offset in Steps)
                {
                    var p = new Point(bin.tileX.Value+i,bin.tileY.Value) + offset;
                    if (Adjacent(bin,p,out _)) goals.Add(p);
                }
        return goals;
    }

    private static Stack<Point> Plan(Farm map, Farmer me, Point? avoid) =>
        Path(me.TilePoint,Goals(map),p => p != avoid && Walkable(map,me,p));

    private string End(string phase,string reason,string text)
    {
        Stop();
        return Report(phase,reason,text);
    }

    public string Tick()
    {
        if (!Busy) return null;
        if (!Context.IsWorldReady || Game1.player != actor || Game1.currentLocation != origin ||
            Game1.Date.TotalDays != day || !Ready(origin,actor)) return End("interrupted","control_changed","出货行走已停止，请接管本席");
        if (++frames > 5400) return End("blocked","timeout",NoPath);
        foreach (var bin in Bins(origin))
            if (Adjacent(bin,actor.TilePoint,out _)) return End("completed","arrived","已到出货箱旁");
        var center = actor.StandingPixel;
        while (route.TryPeek(out var next))
        {
            int dx = next.X*64 + 32 - center.X, dy = next.Y*64 + 32 - center.Y;
            if (Math.Abs(dx)<=3 && Math.Abs(dy)<=3)
            {
                route.Pop();
                stepFrames = 0;
                continue;
            }
            if (Math.Max(Math.Abs(dx),Math.Abs(dy))>100) return End("interrupted","displaced",Changed);
            if (++stepFrames>75 || !Walkable(origin,actor,next)) break;
            int dir = Math.Abs(dx)>Math.Abs(dy) ? dx>0 ? 1 : 3 : dy>0 ? 2 : 0;
            return Booths.HoldMove(dir) ? null : End("interrupted","input_busy","检测到其他输入，已停止走向出货箱");
        }
        if (++replans>2) return End("blocked","no_path",NoPath);
        route = Plan(origin,actor,route.TryPeek(out var blocked) ? blocked : null);
        stepFrames = 0;
        return route == null ? End("blocked","no_path",NoPath) : null;
    }

    private static bool Original(ItemGrabMenu menu, ShippingBin bin, Farmer me)
    {
        if (Game1.activeClickableMenu != menu || menu.GetType()!=typeof(ItemGrabMenu) || menu.context!=bin ||
            !menu.shippingBin || !menu.reverseGrab || menu.showReceivingMenu || !menu.destroyItemOnClick ||
            !menu.allowRightClick || menu.behaviorOnItemGrab!=null || menu.sourceItem!=null ||
            menu.inventory?.GetType()!=typeof(InventoryMenu) || menu.inventory.actualInventory!=me.Items ||
            menu.inventory.highlightMethod!=Utility.highlightShippableObjects ||
            menu.GetParentMenu()!=null || menu.GetChildMenu()!=null || menu.superEssential || menu.essential ||
            menu.exitFunction!=null || menu.behaviorBeforeCleanup!=null || menu.heldItem!=null ||
            me.CursorSlotItem!=null || !menu.readyToClose()) return false;
        var handler = menu.behaviorFunction;
        return handler?.GetInvocationList().Length==1 && handler.Target==bin &&
            handler.Method.DeclaringType==typeof(ShippingBin) && handler.Method.Name=="shipItem";
    }

    private string Send(Farm map, Farmer me, ShippingBin bin, Offer offer)
    {
        var s = offer.shipment;
        var item = me.Items[s.slot];
        if (!Booths.OpenBin(bin,new(offer.tileX,offer.tileY)) ||
            Game1.activeClickableMenu is not ItemGrabMenu menu || !Original(menu,bin,me))
            return Report("rejected","unexpected_menu","未核实原版出货菜单，未点击物品");
        try
        {
            if (!Idle() || Game1.oldKBState.GetPressedKeyCount()!=0 || Game1.player!=me ||
                Game1.currentLocation!=map || me.TilePoint!=new Point(offer.x,offer.y) ||
                !Adjacent(bin,me.TilePoint,out var tile) || tile!=new Point(offer.tileX,offer.tileY) ||
                !Eligible(me,s.slot) || me.Items[s.slot]!=item || item.Stack!=s.count || item.QualifiedItemId!=s.id ||
                Depot.Stamp(item)!=s.stamp || item.Quality!=s.quality || s.slot>=menu.inventory.inventory.Count) return Changed;
            var p = menu.inventory.inventory[s.slot].bounds.Center;
            if (!menu.isWithinBounds(p.X,p.Y) || menu.inventory.getInventoryPositionOfClick(p.X,p.Y)!=s.slot ||
                menu.lastShippedHolder==null || menu.lastShippedHolder.containsPoint(p.X,p.Y) ||
                menu.trashCan?.containsPoint(p.X,p.Y)==true || menu.okButton?.containsPoint(p.X,p.Y)==true ||
                menu.upperRightCloseButton?.containsPoint(p.X,p.Y)==true || menu.organizeButton!=null ||
                menu.fillStacksButton!=null || !menu.inventory.highlightMethod(item)) return Changed;
            var deliveries = map.getShippingBin(me);
            int index = deliveries.Count;
            if (s.quantity==s.count) menu.receiveLeftClick(p.X,p.Y,false);
            else if (s.quantity==1) menu.receiveRightClick(p.X,p.Y,false);
            else return Changed;

            if (deliveries!=map.getShippingBin(me) || !s.Verified(item,me.Items[s.slot],map.lastItemShipped,deliveries,index) ||
                !Original(menu,bin,me)) return Report("unknown","unverified",Unverified);
            return Report("completed","shipped",$"已核实出货 ×{s.quantity}",s.quantity);
        }
        finally
        {
            if (Game1.player==me && Game1.currentLocation==map && Original(menu,bin,me)) menu.exitThisMenu(false);
        }
    }
}
