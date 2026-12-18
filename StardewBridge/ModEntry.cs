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
    private bool paused;
    private int keep = 2;

    public override void Entry(IModHelper helper)
    {
        Budget.Load(helper);
        server.Start(8771);
        helper.Events.GameLoop.UpdateTicking += (_, _) => Actions.Tick(paused);
        helper.Events.GameLoop.UpdateTicked += (_, e) =>
        {
            Actions.AfterTick();
            if (!Context.IsWorldReady || e.Ticks % 15 != 0 || e.Ticks % 60 == 0 || !Actions.Fast) return;
            if (Game1.currentMinigame != null || Game1.CurrentEvent?.isFestival == true) Actions.Update(paused);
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
            if ((e.Button != SButton.F6 && e.Button != SButton.F7 && e.Button != SButton.F5 && e.Button != SButton.F9)
                || !Context.IsWorldReady || !Context.IsMainPlayer || !Game1.player.IsLocalPlayer)
                return;

            bool shift = helper.Input.IsDown(SButton.LeftShift) || helper.Input.IsDown(SButton.RightShift);
            bool ctrl = helper.Input.IsDown(SButton.LeftControl) || helper.Input.IsDown(SButton.RightControl);
            bool alt = helper.Input.IsDown(SButton.LeftAlt) || helper.Input.IsDown(SButton.RightAlt);
            if (alt && (ctrl || (e.Button != SButton.F5 && !(e.Button == SButton.F6 && shift)))) return;
            if (e.Button == SButton.F7 && !shift && !ctrl)
            {
                Actions.StopAll();
                ClearOrders();
                Publish();
                Game1.showGlobalMessage("已撤销求助并停止小游戏输入");
                return;
            }
            if (e.Button == SButton.F9 && shift && ctrl)
            {
                paused = !paused;
                Actions.StopAll();
                foreach (var item in orders) item.Paused = paused;
                Game1.showGlobalMessage(paused ? "已暂停派单" : "已恢复派单");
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
            chest?.Revoke();
            chest = null;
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
        }
        finally
        {
            // 扩展预览出错仍要交付房主的撤销，异常原样交给 SMAPI 报告。
            server.Publish(new
            {
                save = Constants.SaveFolderName, time = Game1.timeOfDay, host = Position(), help,
                bags=Actions.Bags(), control=Actions.Snapshot(),
                pots, preview, potResult, potReceipt = orders.Count == 0 ? null : orders[^1].Receipt,
                orders = orders.ConvertAll(o => o.Snapshot()), paused, baitChest = chest?.Read(), keep
            });
        }
    }
}
