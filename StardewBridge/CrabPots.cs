using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;

namespace StardewBridge;

// 只在 SMAPI 的当前分屏主线程调用。快照不保留对游戏对象的引用。
public static class CrabPots
{
    // 1.6.15 的 checkForAction 按这个显示状态进入收取分支，其他状态有拔笼风险。
    private const int CatchTile = 714;

    private static bool Ready(CrabPot pot) =>
        pot.tileIndexToShow == CatchTile && pot.readyForHarvest.Value && pot.heldObject.Value?.Stack > 0;

    private static string State(CrabPot pot, Farmer actor)
    {
        if (Ready(pot)) return "ready";
        // 屏幕各自缓存笼的图块。队友收完后，房主的图块仍可能停留在 714。
        if (pot.heldObject.Value != null || pot.readyForHarvest.Value)
            return "unknown";
        if (pot.bait.Value != null) return "baited";
        return pot.NeedsBait(actor) ? "empty" : "no_bait_needed";
    }

    private static bool Nearby(Farmer actor, int x, int y)
    {
        var p = actor.TilePoint;
        return Math.Abs((long)p.X - x) <= 1 && Math.Abs((long)p.Y - y) <= 1;
    }

    private static object Describe(Item item, int? slot = null) =>
        item == null ? null : new { slot, id = item.QualifiedItemId, name = item.DisplayName,
            count = item.Stack, quality = item.Quality };

    private static int BaitCount(Farmer actor)
    {
        int count = 0;
        foreach (var item in actor.Items)
            if (item is StardewValley.Object && item.Category == StardewValley.Object.baitCategory)
                count += item.Stack;
        return count;
    }

    public static object Read()
    {
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer) return null;
        var actor = Game1.player;
        var map = Game1.currentLocation;
        var inventory = new List<object>();
        for (int i = 0; i < actor.Items.Count; ++i)
            if (actor.Items[i] is Item item) inventory.Add(Describe(item, i));
        var pots = new List<object>();
        foreach (var entry in map.Objects.Pairs)
        {
            if (entry.Value is not CrabPot pot) continue;
            int x = (int)entry.Key.X, y = (int)entry.Key.Y;
            pots.Add(new { x, y, owner = pot.owner.Value, nearby = Nearby(actor, x, y),
                state = State(pot, actor), ready = Ready(pot), needsBait = pot.NeedsBait(actor),
                bait = Describe(pot.bait.Value), catchItem = Describe(pot.heldObject.Value) });
        }
        return new { map = map.NameOrUniqueName, player = actor.Name, playerId = actor.UniqueMultiplayerID,
            x = actor.TilePoint.X, y = actor.TilePoint.Y, baitCount = BaitCount(actor),
            freeSlots = actor.freeSpotsInInventory(), inventory, pots };
    }

    public static string Tend(int x, int y)
    {
        string text = Tend(x, y, out bool needsBait);
        return needsBait ? text + "背包里没有鱼饵" : text;
    }

    public static string Tend(int x, int y, out bool needsBait)
    {
        needsBait = false;
        if (!Context.IsWorldReady || !Context.IsPlayerFree || !Game1.player.IsLocalPlayer)
            return "当前角色无法操作蟹笼";
        var actor = Game1.player;
        if (!Nearby(actor, x, y)) return "距离太远，请走到蟹笼旁";
        var map = Game1.currentLocation;
        var tile = new Vector2(x, y);
        if (!map.Objects.TryGetValue(tile, out var obj) || obj is not CrabPot pot || pot.Location != map)
            return "指定位置没有蟹笼";
        // 原生投饵会重写 owner，避免把队友的笼转给当前角色。
        if (pot.owner.Value != 0 && pot.owner.Value != actor.UniqueMultiplayerID)
            return "这只蟹笼属于其他玩家";

        string result = "";
        if (pot.heldObject.Value != null || pot.readyForHarvest.Value || pot.tileIndexToShow == CatchTile)
        {
            if (!Ready(pot)) return "蟹笼状态尚未就绪";
            var item = pot.heldObject.Value;
            if (!actor.couldInventoryAcceptThisItem(item)) return "背包放不下渔获，已留在笼内";
            string id = item.QualifiedItemId, name = item.DisplayName;
            int before = actor.Items.CountId(id), expected = item.Stack;
            bool accepted = pot.checkForAction(actor, false);
            int gained = actor.Items.CountId(id) - before;
            if (!accepted || gained < expected || pot.heldObject.Value != null || pot.readyForHarvest.Value ||
                !map.Objects.TryGetValue(tile, out var current) || current != pot)
                return "收取结果未核实，请检查背包和蟹笼";
            result = $"已收{name} ×{gained}，";
        }

        if (!pot.NeedsBait(actor))
            return result + (pot.bait.Value == null ? "无需鱼饵" : "已有鱼饵");
        int baitBefore = BaitCount(actor);
        if (baitBefore == 0)
        {
            needsBait = true;
            return result;
        }
        // 指定当前角色的物品栏。此重载自己扣饵，不再手动扣减或从相邻箱子取饵。
        bool loaded = pot.AttemptAutoLoad(actor.Items, actor);
        if (!loaded || pot.bait.Value == null || BaitCount(actor) != baitBefore - 1)
            return result + "补饵结果未核实，请检查背包和蟹笼";
        return result + $"已补{pot.bait.Value.DisplayName} ×1";
    }
}
