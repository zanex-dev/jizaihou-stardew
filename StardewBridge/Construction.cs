using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Menus;

namespace StardewBridge;

internal static class Construction
{
    private sealed record Offer(Building Target, CarpenterMenu.BlueprintEntry Plan, string Op,
        string Quote, string Label, bool Affordable, Dictionary<string, int> Materials);

    // 分屏可能尚未收到同一天另一席的开工广播。
    private static (ulong Save, int Day, Guid Id, string To) last;
    public static void Reset() => last = default;

    private static string Upgrade(string type) => type switch
    {
        "Coop" => "Big Coop", "Big Coop" => "Deluxe Coop",
        "Barn" => "Big Barn", "Big Barn" => "Deluxe Barn", _ => null
    };

    private static bool Unique(Building target)
    {
        if (target.id.Value == Guid.Empty) return false;
        int count = 0;
        foreach (var building in Game1.getFarm().buildings)
            if (building.id.Value == target.id.Value) ++count;
        return count == 1 && ReferenceEquals(target, Game1.getFarm().getBuildingAt(
            new Vector2(target.tileX.Value, target.tileY.Value)));
    }

    private static bool Busy() => Game1.IsThereABuildingUnderConstruction(Game1.builder_robin) ||
        Game1.player.team.buildLock.IsLocked() || Game1.player.daysUntilHouseUpgrade.Value >= 0 ||
        (last.Save == Game1.uniqueIDForThisGame && last.Day == Game1.Date.TotalDays && last.Id != Guid.Empty);

    private static bool IngredientsMatch(CarpenterMenu menu, Dictionary<string, int> required)
    {
        if (menu.ingredients.Count != required.Count) return false;
        var seen = new HashSet<string>();
        foreach (var item in menu.ingredients)
            if (item == null || !seen.Add(item.QualifiedItemId) ||
                !required.TryGetValue(item.QualifiedItemId, out int n) || n != item.Stack) return false;
        return true;
    }

    private static IEnumerable<Offer> Offers(CarpenterMenu menu)
    {
        if (menu == null || !Game1.player.IsLocalPlayer || menu.readOnly || menu.freeze ||
            menu.GetChildMenu() != null || Game1.IsFading() || Busy() || menu.Builder != Game1.builder_robin ||
            menu.TargetLocation != Game1.getFarm() || string.IsNullOrEmpty(menu.BuilderLocationName) ||
            Game1.getCharacterFromName(Game1.builder_robin)?.currentLocation?.NameOrUniqueName != menu.BuilderLocationName)
            yield break;
        if (menu.onFarm ? menu.Action != CarpenterMenu.CarpentryAction.Upgrade || Game1.currentLocation != menu.TargetLocation
            : menu.Action != CarpenterMenu.CarpentryAction.None || Game1.currentLocation.NameOrUniqueName != menu.BuilderLocationName)
            yield break;

        foreach (var plan in menu.Blueprints)
        {
            if ((menu.onFarm && plan != menu.Blueprint) || !plan.IsUpgrade || Upgrade(plan.UpgradeFrom) != plan.Id ||
                plan.Data.Builder != Game1.builder_robin || plan.BuildCost < 0 || plan.BuildDays < 0 ||
                !GameStateQuery.CheckConditions(plan.Data.BuildCondition, menu.TargetLocation, Game1.player, random: new Random()))
                continue;
            var required = new Dictionary<string, int>();
            var cost = new List<string> { $"{plan.BuildCost} 金" };
            int wallet = Game1.player.Money;
            bool affordable = wallet >= plan.BuildCost;
            bool valid = true;
            foreach (var material in plan.BuildMaterials ?? new())
            {
                string id = ItemRegistry.QualifyItemId(material.ItemId);
                if (id == null || material.Amount <= 0 || !required.TryAdd(id, material.Amount))
                { valid = false; break; }
                cost.Add($"{ItemRegistry.GetData(id)?.DisplayName ?? id}×{material.Amount}");
                affordable &= Game1.player.Items.CountId(id) >= material.Amount;
            }
            if (!valid || (menu.onFarm && (!IngredientsMatch(menu, required) || !menu.CanBuildCurrentBlueprint()))) continue;
            foreach (var b in menu.TargetLocation.buildings)
            {
                if (b.buildingType.Value != plan.UpgradeFrom || b.isUnderConstruction(false) || !Unique(b)) continue;
                int x = b.tileX.Value, y = b.tileY.Value;
                string quote = $"{Game1.uniqueIDForThisGame}:{Game1.Date.TotalDays}:{Game1.player.UniqueMultiplayerID}:" +
                    $"{b.id.Value:N}:{x},{y}:{plan.Index}:{plan.UpgradeFrom}:{plan.Id}:{plan.Skin?.Id}:" +
                    $"{wallet}:{plan.BuildCost}:{plan.BuildDays}:{string.Join(",", required)}";
                string op = menu.onFarm ? "build.upgrade" : "build.select";
                string label = $"{(menu.onFarm ? "开工" : "预览")} {plan.DisplayName} ({x},{y}) · " +
                    $"{string.Join("、", cost)} · {plan.BuildDays}天";
                yield return new Offer(b, plan, op, quote, label, affordable, required);
            }
        }
    }

    public static object Read()
    {
        if (!Context.IsWorldReady) return null;
        var menu = Game1.activeClickableMenu as CarpenterMenu;
        var buildings = new List<object>();
        foreach (var b in Game1.getFarm().buildings)
        {
            string type = b.buildingType.Value;
            if (Upgrade(type) == null && type is not ("Deluxe Coop" or "Deluxe Barn")) continue;
            string to = b.upgradeName.Value;
            bool completed = type == to || (last.Save == Game1.uniqueIDForThisGame && last.Id == b.id.Value && last.To == type);
            string state = b.daysUntilUpgrade.Value > 0 ? "started" : b.isUnderConstruction(false) ?
                "constructing" : completed ? "completed" : "idle";
            buildings.Add(new { id = b.id.Value, type, x = b.tileX.Value, y = b.tileY.Value,
                state, to, days = b.daysUntilUpgrade.Value });
        }
        var actions = new List<object>();
        var quotes = new List<object>();
        string status = null;
        foreach (var q in Offers(menu))
        {
            var denied = Budget.Blocked(q.Plan.BuildCost);
            status ??= denied;
            quotes.Add(new { id = q.Target.id.Value, to = q.Plan.Id, cost = q.Plan.BuildCost,
                days = q.Plan.BuildDays, materials = q.Materials, affordable = q.Affordable, denied });
            if (q.Affordable && denied == null)
                actions.Add(new { op = q.Op, label = q.Label, args = new { quote = q.Quote }, confirm = true });
        }
        return new { status, open = menu != null, placement = menu?.onFarm == true, busy = Busy(), buildings, quotes, actions };
    }

    public static string Run(string op, JsonElement args)
    {
        if (!Context.IsWorldReady || Game1.activeClickableMenu is not CarpenterMenu menu ||
            args.ValueKind != JsonValueKind.Object || !args.TryGetProperty("quote", out var key) ||
            key.ValueKind != JsonValueKind.String) return "请先在罗宾处打开农场建筑菜单并选择报价";
        foreach (var q in Offers(menu))
        {
            if (q.Op != op || key.GetString() != q.Quote) continue;
            if (Budget.Blocked(q.Plan.BuildCost) is string denied) return denied;
            if (!q.Affordable) return "资金或随身材料不足";
            if (op == "build.select")
            {
                menu.SetNewActiveBlueprint(q.Plan);
                if (!menu.CanBuildCurrentBlueprint() || !IngredientsMatch(menu, q.Materials))
                    return "当前菜单材料与报价不符，请重新选图";
                var center = menu.okButton.bounds.Center;
                menu.receiveLeftClick(center.X, center.Y);
                return menu.onFarm ? "进入农场预览，尚未扣款。请确认要升级的建筑坐标" : "未进入预览";
            }
            return UpgradeAt(menu, q);
        }
        return "建筑、罗宾、菜单状态、余额或报价已变化，请重新确认";
    }

    private static string UpgradeAt(CarpenterMenu menu, Offer q)
    {
        var b = q.Target;
        int money = Game1.player.Money;
        var stock = new Dictionary<string, int>();
        foreach (var id in q.Materials.Keys) stock[id] = Game1.player.Items.CountId(id);

        // 1.6.15 的升级分支只读旧鼠标样本。同步调用期间按本屏缩放换算，再按原生公式回读。
        var old = Game1.oldMouseState;
        try
        {
            float zoom = Game1.options.zoomLevel;
            int x = (int)Math.Round((b.tileX.Value * 64 + 32 - Game1.viewport.X) * zoom);
            int y = (int)Math.Round((b.tileY.Value * 64 + 32 - Game1.viewport.Y) * zoom);
            Game1.oldMouseState = new MouseState(x, y, old.ScrollWheelValue, old.LeftButton, old.MiddleButton,
                old.RightButton, old.XButton1, old.XButton2);
            var tile = new Vector2((Game1.viewport.X + Game1.getOldMouseX(false)) / 64,
                (Game1.viewport.Y + Game1.getOldMouseY(false)) / 64);
            if (!ReferenceEquals(menu.TargetLocation.getBuildingAt(tile), b)) return "未对准指定建筑，已停止";
            menu.receiveLeftClick(-1, -1);
        }
        finally { Game1.oldMouseState = old; }

        bool charged = money - Game1.player.Money == q.Plan.BuildCost;
        foreach (var pair in q.Materials)
            charged &= stock[pair.Key] - Game1.player.Items.CountId(pair.Key) == pair.Value;
        bool complete = b.buildingType.Value == q.Plan.Id && !b.isUnderConstruction(false);
        bool started = b.upgradeName.Value == q.Plan.Id && b.daysUntilUpgrade.Value > 0 &&
            Game1.GetBuildingUnderConstruction(Game1.builder_robin)?.id.Value == b.id.Value;
        if (complete || started || money != Game1.player.Money)
            last = (Game1.uniqueIDForThisGame, Game1.Date.TotalDays, b.id.Value, q.Plan.Id);
        if (!charged || !(complete || started)) return "开工或扣费未核实，请检查建筑和背包，勿重复提交";
        return complete ? $"{q.Plan.DisplayName}已完工" : $"{q.Plan.DisplayName}已开工，预计还需 {b.daysUntilUpgrade.Value} 天";
    }
}
