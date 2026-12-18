using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;

namespace StardewBridge;

internal static class House
{
    private sealed record Quote(string owner, string home, string id, int day, int price, int cost, int wallet, int area);

    // 原生菜单同时用选区索引播放动画。保留游戏里的点击确认和取消。
    private sealed class Placement : RenovateMenu
    {
        public HouseRenovation Plan => _renovation;
        public Placement(HouseRenovation plan) : base(plan) { }
        public bool Submit(int area)
        {
            _selectedIndex = area;
            CompleteRenovation(area);
            return _animatingIndex == area;
        }
    }

    private static bool Own(HouseRenovation plan) =>
        plan.location is FarmHouse home && home.OwnerId == Game1.player.UniqueMultiplayerID
        && Game1.player.HouseUpgradeLevel >= 2;

    private static bool Ready() => !Game1.globalFade &&
        Game1.activeClickableMenu is Placement or ShopMenu { ShopId: "HouseRenovations", heldItem: null }
        && Game1.activeClickableMenu.readyToClose();

    private static Quote Price(HouseRenovation plan, int area)
    {
        var who = Game1.player;
        int cost = plan.Price < 0 && !who.mailReceived.Contains("FirstPurchase_" + plan.RoomId) ? 0 : plan.Price;
        return new Quote(who.UniqueMultiplayerID.ToString(), plan.location.NameOrUniqueName,
            plan.Name, Game1.Date.TotalDays, plan.Price, cost, who.Money, area);
    }

    private static string Amount(int cost) => cost > 0 ? $"花费 {cost} 金" :
        cost < 0 ? $"返还 {-(long)cost} 金" : "免费";

    // 原生 EnsureNoObstructions 失败时会弹红字。只读预览单独检查占用。
    private static string Blocked(HouseRenovation plan, int area)
    {
        if (plan.validate == null) return null;
        var home = plan.location;
        foreach (var box in plan.renovationBounds[area])
        {
            foreach (var furniture in home.furniture)
                if (furniture.GetBoundingBox().Intersects(new Rectangle(
                    box.X * 64, box.Y * 64, box.Width * 64, box.Height * 64)))
                    return $"有家具挡住了区域（{furniture.DisplayName}）";
            for (int x = box.Left; x < box.Right; x++)
                for (int y = box.Top; y < box.Bottom; y++)
                {
                    var tile = new Vector2(x, y);
                    if (home.isTileOccupiedByFarmer(tile) != null ||
                        home.IsTileOccupiedBy(tile, CollisionMask.All, CollisionMask.None, false))
                        return $"（{x},{y}）被占用";
                }
        }
        return null;
    }

    private static IEnumerable<HouseRenovation> Offers()
    {
        if (Game1.activeClickableMenu is Placement view && Own(view.Plan))
            yield return view.Plan;
        else if (Game1.activeClickableMenu is ShopMenu shop && shop.ShopId == "HouseRenovations" && shop.heldItem == null)
            foreach (var entry in shop.forSale)
                if (entry is HouseRenovation plan && Own(plan)) yield return plan;
    }

    public static object Read()
    {
        var actions = new List<object>();
        var options = new List<object>();
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer)
            return new { status = "等待屋主进入游戏", options, actions };
        var who = Game1.player;
        var view = Game1.activeClickableMenu as Placement;
        bool ready = Ready();
        string budget = null;
        foreach (var plan in Offers())
        {
            var quote = Price(plan, -1);
            var denied = Budget.Blocked(quote.cost);
            budget ??= denied;
            var areas = new List<object>();
            for (int i = 0; i < plan.renovationBounds.Count; i++)
            {
                string blocked = Blocked(plan, i);
                var bounds = plan.renovationBounds[i].ConvertAll(b => new { x = b.X, y = b.Y, w = b.Width, h = b.Height });
                areas.Add(new { index = i, bounds, blocked });
                if (ready && view != null && denied == null && blocked == null && quote.cost <= who.Money)
                    actions.Add(new { op = "house.confirm", label = $"确认{plan.DisplayName} · 区域 {i+1}（{Amount(quote.cost)}）",
                        args = Price(plan, i), confirm = true });
            }
            options.Add(new { id = plan.Name, name = plan.DisplayName, description = plan.getDescription(),
                change = plan.animationType.ToString(), quote.cost, denied, areas });
            if (ready && view == null && denied == null && areas.Count > 0)
                actions.Add(new { op = "house.preview", label = $"预览{plan.DisplayName}（确认后{Amount(quote.cost)}）",
                    args = quote, confirm = true });
            if (ready && view != null)
                actions.Add(new { op = "house.cancel", label = $"退出{plan.DisplayName}预览（不扣款）",
                    args = quote, confirm = true });
        }
        string status = who.HouseUpgradeLevel < 2 ? "住宅升到二级后才能改造" :
            options.Count == 0 ? "请屋主在木匠店打开住宅改造清单" :
            budget ?? (view == null ? "选一项预览，确认前不扣款" : "请屋主确认区域或退出预览");
        return new { status, owner = who.Name, level = who.HouseUpgradeLevel, money = who.Money, options, actions };
    }

    public static string Run(string op, JsonElement args)
    {
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer || !Ready()) return "请等待屋主的改造菜单就绪";
        if (args.ValueKind != JsonValueKind.Object) return "改造参数无效，请刷新清单";
        Quote expected;
        try { expected = args.Deserialize<Quote>(); }
        catch (JsonException) { return "改造参数无效，请刷新清单"; }
        var view = Game1.activeClickableMenu as Placement;
        foreach (var plan in Offers())
        {
            if (expected == null || expected.id != plan.Name) continue;
            if (op == "house.cancel" && view != null && expected.owner == Game1.player.UniqueMultiplayerID.ToString())
            {
                view.SetupForReturn();
                return "已退出改造预览，未提交";
            }
            var actual = Price(plan, expected.area);
            if (expected != actual) return "屋主、日期、报价或余额已变化，请重新确认";
            if (Budget.Blocked(actual.cost) is string denied) return denied;
            var fresh = HouseRenovation.GetAvailableRenovations().Find(item =>
                item is HouseRenovation p && Own(p) && p.Name == plan.Name && p.Price == plan.Price);
            if (fresh == null) return "该改造已不可用，请重新打开清单";
            if (op == "house.preview" && view == null && expected.area == -1 && plan.renovationBounds.Count > 0)
            {
                // 商店购买回调会退还预扣款。这里仅进入布局页，交给原生确认流程结算。
                Game1.activeClickableMenu = new Placement(plan);
                return "已打开布局预览，尚未改造或扣款";
            }
            if (op != "house.confirm" || view == null || expected.area < 0 ||
                expected.area >= plan.renovationBounds.Count || Game1.currentLocation != plan.location)
                return "改造菜单或选区已变化";
            if (expected.cost > Game1.player.Money) return "余额不足，未改造";
            string blocked = Blocked(plan, expected.area);
            if (blocked != null) return blocked;
            if (!view.Submit(expected.area)) return "游戏未确认改造，请检查房内障碍";
            return Game1.player.Money == expected.wallet - expected.cost
                ? $"游戏已受理{plan.DisplayName}（{Amount(expected.cost)}），请检查布局"
                : "改造已提交，余额变化与预期不符，请核对后再操作";
        }
        return "没有匹配的屋主改造项目";
    }
}
