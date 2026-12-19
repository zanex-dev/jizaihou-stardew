using System;
using System.Collections.Generic;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;

namespace StardewBridge;

public sealed class ModEntry : Mod
{
    private readonly JrpServer server = new();
    private object help;
    private string potResult;
    private readonly List<PotOrder> orders = new();
    private BaitChest chest;
    private Depot depot;
    private bool paused;
    private bool hadFocus;
    private int keep = 2;
    // 跨日保留本次联机的派工标记。撤销、暂停、回标题后，旧控制器不能续派。
    private string routineId = Guid.NewGuid().ToString("N");
    private readonly Dictionary<string,int> takeovers = new();
    private object farmWork;
    private long workUpdated;

    public override void Entry(IModHelper helper)
    {
        Budget.Load(helper);
        server.Start(8771);
        helper.Events.GameLoop.UpdateTicking += (_, _) =>
        {
            if (Context.IsWorldReady && Context.IsMainPlayer)
            {
                if (depot!=null && !depot.Valid()) depot=null;
                // 助手走一段路可能耗时几十秒。即使控制器回来查询时已重新聚焦，也要撤掉此前的派单。
                bool active = Game1.game1.IsActiveNoOverlay;
                if (hadFocus && !active)
                {
                    routineId = Guid.NewGuid().ToString("N");
                    Actions.CancelFarmInput(manual:false);
                }
                hadFocus = active;
            }
            Actions.Tick(paused);
        };
        helper.Events.GameLoop.UpdateTicked += (_, e) =>
        {
            Actions.AfterTick();
            if (!Context.IsWorldReady || e.Ticks % 15 != 0 || e.Ticks % 60 == 0 || !Actions.Fast) return;
            if (Game1.currentMinigame != null || Game1.CurrentEvent?.isFestival == true || Actions.LocalBusy) Actions.Update(paused);
            if (Context.IsMainPlayer) Publish();
        };
        helper.Events.GameLoop.OneSecondUpdateTicked += (_, _) =>
        {
            if (!Context.IsWorldReady) return;
            Actions.Update(paused);
            if (Context.IsMainPlayer) Publish();
            else foreach (var order in orders) order.Tick(chest);
        };
        helper.Events.Input.ButtonPressed += (_, e) =>
        {
            if (Context.IsWorldReady && !Context.IsMainPlayer && Seats.Current() is string seat)
            {
                takeovers[seat] = takeovers.GetValueOrDefault(seat) + 1;
                Actions.CancelFarmInput();
                return;
            }
            if ((e.Button != SButton.F6 && e.Button != SButton.F7 && e.Button != SButton.F5 && e.Button != SButton.F9)
                || !Context.IsWorldReady || !Context.IsMainPlayer || !Game1.player.IsLocalPlayer)
                return;

            bool shift = helper.Input.IsDown(SButton.LeftShift) || helper.Input.IsDown(SButton.RightShift);
            bool ctrl = helper.Input.IsDown(SButton.LeftControl) || helper.Input.IsDown(SButton.RightControl);
            bool alt = helper.Input.IsDown(SButton.LeftAlt) || helper.Input.IsDown(SButton.RightAlt);
            if (alt && (ctrl || (e.Button != SButton.F5 && !(e.Button == SButton.F6 && shift)))) return;
            if (e.Button == SButton.F7 && !shift && !ctrl)
            {
                routineId = Guid.NewGuid().ToString("N");
                depot = null;
                Actions.StopAll();
                ClearOrders();
                Publish();
                Game1.showGlobalMessage("已撤销求助、派单和物资箱授权，停止小游戏输入");
                return;
            }
            if (e.Button == SButton.F9 && shift && ctrl)
            {
                paused = !paused;
                routineId = Guid.NewGuid().ToString("N");
                Actions.StopAll();
                foreach (var item in orders) item.Paused = paused;
                Game1.showGlobalMessage(paused ? "已暂停派单" : "已恢复派单");
                Publish();
                return;
            }
            // F8 留给 StardewMCP。再次按同一组合可从任何地点撤回，不依赖当前光标。
            if (e.Button == SButton.F6 && shift && ctrl)
            {
                if (depot != null)
                {
                    depot = null;
                    Game1.showGlobalMessage("已解除农场物资箱授权");
                }
                else
                {
                    if (paused || !Context.IsPlayerFree) return;
                    var cursor = e.Cursor.Tile;
                    depot = Depot.Select((int)Math.Floor(cursor.X),(int)Math.Floor(cursor.Y));
                    Game1.showGlobalMessage(depot == null ? "请面向或指向身边空闲的农场普通箱" :
                        $"已授权助手存取物资箱 {depot.Where}，再按 Ctrl+Shift+F6 撤销");
                }
                Publish();
                return;
            }
            if (!Context.IsPlayerFree) return;
            var tile = e.Cursor.Tile;
            int x = (int)Math.Floor(tile.X), y = (int)Math.Floor(tile.Y);
            var previous = orders.Find(o => o.At(Game1.currentLocation.NameOrUniqueName, x, y));
            if (e.Button == SButton.F9)
            {
                if (shift || ctrl)
                {
                    keep = Math.Max(0, keep + (shift ? 1 : -1));
                    if (chest != null) chest.Keep = keep;
                    Game1.showGlobalMessage($"给房主留 {keep} 份普通鱼饵");
                }
                else
                {
                    var next = BaitChest.Select(x, y, keep);
                    if (next == null) { Game1.showGlobalMessage("请指向身边的普通共享箱"); return; }
                    ClearOrders();
                    bool unbind = chest?.BoundTo(x, y) == true;
                    chest?.Revoke();
                    chest = unbind ? null : next;
                    Game1.showGlobalMessage(chest == null ? "已解除共享箱授权" : $"已指定鱼饵箱，给房主留 {keep} 份");
                }
                Publish();
                return;
            }
            if (shift && ctrl)
            {
                if (e.Button == SButton.F5 && previous != null)
                {
                    previous.Daily = !previous.Daily;
                    Game1.showGlobalMessage(previous.Daily ? "本次联机每天巡收" : "已关闭每日巡收");
                    Publish();
                }
                return;
            }
            if (e.Button == SButton.F7)
            {
                if (previous != null) Withdraw(previous);
                if (ctrl)
                {
                    Publish();
                    Game1.showGlobalMessage(previous == null ? "此处没有委托" : "已撤销这只笼的委托");
                    return;
                }
                potResult = CrabPots.Tend(x, y);
                Publish();
                Game1.showGlobalMessage(potResult);
                return;
            }

            if (e.Button == SButton.F5 && alt && !shift)
            {
                potResult = Place(x, y);
                Game1.showGlobalMessage(potResult);
                Publish();
                return;
            }
            string to = shift ? (alt ? "p4" : "p2") : ctrl ? "p3" : null;
            string target = Seats.Name(to);
            if (to == null ? !Seats.Any : target == null)
            {
                Game1.showGlobalMessage(to == null ? "没有可用助手，请检查席位配置" :
                    $"{to.ToUpperInvariant()} 未启用或角色名重复，请检查席位配置");
                return;
            }
            string id = Guid.NewGuid().ToString("N");
            var at = Position();
            if (e.Button == SButton.F5)
            {
                var selected = PotOrder.Select(id, to ?? "auto", x, y);
                if (selected == null)
                {
                    Game1.showGlobalMessage(Game1.timeOfDay >= 2200 ? "已收工，明天再试" : "请指向身边助手的蟹笼或无主蟹笼");
                    return;
                }
                if (previous != null) Withdraw(previous);
                selected.Assign(Landing(x, y));
                selected.Paused = paused;
                selected.Daily = previous?.Daily ?? false;
                orders.Add(selected);
                help = selected.Ticket;
                Publish();
                Game1.showGlobalMessage(to == null ? "已委托队友照料蟹笼" : $"已请 {target} 照料蟹笼");
                return;
            }
            ClearOrders();
            help = to == null ? new { id, at } : new { id, at, to };
            Publish();
            Game1.showGlobalMessage(to == null ? "已发出求助，等队友回话…" : $"已向 {target} 求助");
        };
        helper.Events.GameLoop.DayStarted += (_, _) =>
        {
            if (!Context.IsMainPlayer) return;
            Actions.BeginDay();
            farmWork = null;
            var daily = new List<PotOrder>();
            foreach (var order in orders)
                if (order.NextDay() is { } next) { next.Paused = paused; daily.Add(next); }
            ClearOrders();
            orders.AddRange(daily);
            if (orders.Count > 0) help = orders[^1].Ticket;
            potResult = null;
            Publish();
        };
        helper.Events.GameLoop.ReturnedToTitle += (_, _) =>
        {
            ClearOrders();
            Actions.Reset();
            routineId = Guid.NewGuid().ToString("N");
            farmWork = null;
            takeovers.Clear();
            hadFocus = false;
            chest?.Revoke();
            chest = null;
            depot = null;
            paused = false;
            keep = 2;
            potResult = null;
            server.Publish(null);
        };
    }

    private void ClearOrders()
    {
        foreach (var order in orders) order.Cancelled = true;
        orders.Clear();
        help = null;
    }

    private void Withdraw(PotOrder order)
    {
        order.Cancelled = true;
        orders.Remove(order);
        help = orders.Count == 0 ? null : orders[^1].Ticket;
    }

    private static string Place(int x, int y)
    {
        var actor = Game1.player;
        var tile = actor.TilePoint;
        var here = Game1.currentLocation;
        var spot = new Microsoft.Xna.Framework.Vector2(x, y);
        if (actor.CurrentItem?.QualifiedItemId != "(O)710" || actor.CurrentItem.Stack < 1)
            return "请先在工具栏选中蟹笼";
        if (Math.Abs((long)tile.X-x)>1 || Math.Abs((long)tile.Y-y)>1 || here.Objects.ContainsKey(spot)
            || !CrabPot.IsValidCrabPotLocationTile(here, x, y)) return "这里不能放笼";
        if (!new CrabPot().placementAction(here, x*64, y*64, actor)
            || !here.Objects.TryGetValue(spot, out var result) || result is not CrabPot)
            return "未确认放置，请检查水面";
        actor.reduceActiveItemByOne();
        return "已放置一只蟹笼";
    }

    private static object Position()
    {
        var tile = Game1.player.TilePoint;
        return new { map = Game1.currentLocation.NameOrUniqueName, x = tile.X, y = tile.Y };
    }

    private static object Landing(int potX, int potY)
    {
        // 寻路碰到房主会提前一格停下。优先选房主旁、也够得到笼的空地。
        var host = Game1.player.TilePoint;
        var map = Game1.currentLocation;
        var best = host;
        int distance = int.MaxValue;
        for (int x = potX - 1; x <= potX + 1; x++)
        for (int y = potY - 1; y <= potY + 1; y++)
        {
            int d = Math.Abs(x - host.X) + Math.Abs(y - host.Y);
            if (d == 0 || d >= distance || (x == potX && y == potY)) continue;
            var tile = new Microsoft.Xna.Framework.Vector2(x, y);
            if (!map.CanSpawnCharacterHere(tile) || !map.CanItemBePlacedHere(tile)) continue;
            best.X = x;
            best.Y = y;
            distance = d;
        }
        return new { map = map.NameOrUniqueName, x = best.X, y = best.Y };
    }

    private void Publish()
    {
        object pots = null, preview = null;
        try
        {
            pots = CrabPots.Read();
            preview = FarmPreview.Read();
            long now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            if (farmWork == null || now - workUpdated >= 900 || now < workUpdated)
            {
                farmWork = FarmRoutine.Read();
                workUpdated = now;
            }
        }
        finally
        {
            // 扩展预览出错仍要交付房主的撤销，异常原样交给 SMAPI 报告。
            server.Publish(new
            {
                save = Constants.SaveFolderName, time = Game1.timeOfDay, host = Position(), help,
                bags=Actions.Bags(), control=Actions.Snapshot(), depot=depot?.Read(),
                routine=new { id=routineId, updated=workUpdated, farm=farmWork, manual=new Dictionary<string,int>(takeovers) },
                pots, preview, potResult, potReceipt = orders.Count == 0 ? null : orders[^1].Receipt,
                orders = orders.ConvertAll(o => o.Snapshot()), paused, baitChest = chest?.Read(), keep
            });
        }
    }
}
