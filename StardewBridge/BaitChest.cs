using System;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;

namespace StardewBridge;

internal sealed class BaitChest
{
    private readonly GameLocation origin;
    private readonly Chest selected;
    private readonly int x, y;
    private int keep;
    private bool revoked, pending;
    private int? awaitingStock;

    public int Keep { get => keep; set => keep = Math.Max(0, value); }
    public void Revoke() => revoked = true;

    private BaitChest(Chest chest, int x, int y, int keep)
    {
        origin = Game1.currentLocation;
        selected = chest;
        this.x = x;
        this.y = y;
        Keep = keep;
    }

    private static bool Adjacent(int x, int y)
    {
        var p = Game1.player.TilePoint;
        return (p.X != x || p.Y != y) && Math.Abs((long)p.X - x) <= 1 && Math.Abs((long)p.Y - y) <= 1;
    }

    private static Chest Find(GameLocation map, int x, int y) =>
        map.Objects.TryGetValue(new Vector2(x, y), out var obj) && obj is Chest chest &&
        chest.Location == map && chest.playerChest.Value && !chest.fridge.Value && !chest.giftbox.Value &&
        chest.SpecialChestType == Chest.SpecialChestTypes.None && chest.GlobalInventoryId == null &&
        chest.QualifiedItemId is "(BC)130" or "(BC)232" ? chest : null;

    public static BaitChest Select(int x, int y, int keep)
    {
        if (!Context.IsWorldReady || !Context.IsMainPlayer || !Context.IsPlayerFree ||
            !Game1.player.IsLocalPlayer || !Adjacent(x, y)) return null;
        var chest = Find(Game1.currentLocation, x, y);
        return chest == null ? null : new BaitChest(chest, x, y, keep);
    }

    private bool Original() => !revoked && Context.IsWorldReady &&
        ReferenceEquals(Find(origin, x, y), selected);

    public bool BoundTo(int x, int y) => x == this.x && y == this.y && Original() &&
        Game1.currentLocation.NameOrUniqueName == origin.NameOrUniqueName;

    private static int Stock(Chest chest, out Item first)
    {
        first = null;
        int count = 0;
        foreach (var item in chest.Items)
        {
            if (item is not StardewValley.Object bait || bait.QualifiedItemId != "(O)685" ||
                bait.Category != StardewValley.Object.baitCategory || bait.Quality != 0 ||
                bait.questItem.Value || bait.Stack <= 0) continue;
            first ??= bait;
            count += bait.Stack;
        }
        return count;
    }

    public object Read()
    {
        if (!Original()) return null;
        int stock = Stock(selected, out _);
        if (stock <= awaitingStock) awaitingStock = null;
        return new { map = origin.NameOrUniqueName, x, y, keep = Keep, stock,
            available = Math.Max(0, stock - Keep) };
    }

    private string Reject(string reason) => reason + (Original() ?
        $"，箱余 {Stock(selected, out _)}，保留 {Keep}" : "，原箱余量未知");

    public void Supply(int x, int y, Func<bool> active, Action<string> done)
    {
        string seat = Seats.Current();
        bool Allowed() => Original() && !Context.IsMainPlayer && Context.IsSplitScreen &&
            seat != null && Seats.Current() == seat &&
            Context.IsPlayerFree && Game1.timeOfDay < 2200 && Adjacent(x, y) &&
            Game1.currentLocation.NameOrUniqueName == origin.NameOrUniqueName && active();

        if (!Allowed()) { done(Reject("订单或授权已失效，或助手不在笼旁")); return; }
        var actor = Game1.player;
        var here = Game1.currentLocation;
        var tile = new Vector2(x, y);
        var chest = Find(here, this.x, this.y);
        if (chest == null || chest.QualifiedItemId != selected.QualifiedItemId ||
            chest.owner.Value != selected.owner.Value)
        { done(Reject("未找到授权箱")); return; }
        if (!here.Objects.TryGetValue(tile, out var target) || target is not CrabPot pot)
        { done(Reject("未找到蟹笼")); return; }

        string Load()
        {
            if (!Allowed() || actor != Game1.player || here != Game1.currentLocation ||
                !ReferenceEquals(chest, Find(here, this.x, this.y)) ||
                chest.owner.Value != selected.owner.Value || chest.QualifiedItemId != selected.QualifiedItemId)
                return Reject("订单、授权箱或助手状态已变化");
            if (!here.Objects.TryGetValue(tile, out var obj) || !ReferenceEquals(obj, pot) ||
                pot.Location != here || (pot.owner.Value != 0 && pot.owner.Value != actor.UniqueMultiplayerID))
                return Reject("蟹笼已更换或属于其他玩家");
            if (pot.heldObject.Value != null || pot.readyForHarvest.Value || pot.tileIndexToShow == 714 ||
                pot.bait.Value != null || !pot.NeedsBait(actor)) return Reject("蟹笼无需补饵或尚有渔获");

            int stock = Stock(chest, out var bait);
            // 分屏各自持有库存副本。上次扣减回传房主前，另一席不能重复使用旧余量。
            if (stock != Stock(selected, out _) || stock > awaitingStock) return Reject("库存仍在同步");
            if (stock <= Keep) return Reject("普通鱼饵已达保留量");
            // 原生自动装填按 ID 扣，会混扣不同品质。单次投饵成功后只扣选中栈。
            if (!pot.performObjectDropInAction(bait, false, actor, false)) return Reject("蟹笼拒绝投饵");
            if (pot.bait.Value is not { QualifiedItemId: "(O)685", Quality: 0, Stack: 1 } ||
                Stock(chest, out _) != stock) return Reject("投饵后状态异常，未追加扣饵");
            int used = chest.Items.Reduce(bait, 1, false);
            int left = Stock(chest, out _);
            awaitingStock = left;
            bool verified = used == 1 && left == stock - 1 &&
                pot.bait.Value is { QualifiedItemId: "(O)685", Quality: 0, Stack: 1 };
            return (verified ? "共享箱已补普通鱼饵 ×1" : "投饵结果未核实，请检查") +
                $"，箱余 {left}，保留 {Keep}";
        }

        var mutex = chest.GetMutex();
        // NetMutex 只保存一对回调，重复申请会覆盖等待者。已有的菜单锁也不能借用。
        if (pending || mutex.IsLocked()) { done(Reject("共享箱正忙")); return; }
        pending = true;
        mutex.RequestLock(() =>
        {
            string message = "投饵异常，余量待核实";
            try { message = Load(); }
            finally
            {
                mutex.ReleaseLock();
                pending = false;
                done(message);
            }
        }, () =>
        {
            pending = false;
            done(Reject("未取得共享箱锁"));
        });
    }
}
