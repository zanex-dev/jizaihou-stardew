using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.SpecialOrders;
using StardewValley.SpecialOrders.Rewards;

namespace StardewBridge;

internal sealed partial class Festivals
{
    private const string Marlon = "DesertFestivalMarlon";

    private static SpecialOrder ActiveChallenge(Farmer me)
    {
        foreach (var order in me.team.specialOrders)
            if (order.orderType.Value == Marlon) return order;
        return null;
    }

    // 游戏发奖后会从团队列表移除任务，保留本席当天亲眼见过的任务和结算前后的读数。
    private SpecialOrder tracked;
    private (long player, int year, int day) trackedDate;
    private int? eggsBefore, eggsAfter;

    private static int RewardEggs(SpecialOrder order)
    {
        int total = 0;
        foreach (var reward in order.rewards)
            if (reward is ObjectReward item && item.itemKey.Value is "CalicoEgg" or "(O)CalicoEgg")
                total += item.amount.Value;
        return total;
    }

    private string ChallengeProgress(Farmer me)
    {
        var date = (me.UniqueMultiplayerID, Game1.year, Game1.dayOfMonth);
        var order = ActiveChallenge(me);
        if (trackedDate != date || order != null && tracked != order)
        {
            trackedDate = date;
            tracked = order;
            eggsBefore = eggsAfter = null;
        }
        if (order == null && tracked != null && tracked.questState.Value != SpecialOrderStatus.InProgress)
            order = tracked;
        if (order == null) return me.team.acceptedSpecialOrderTypes.Contains(Marlon)
            ? "\n团队今天已选过矿洞挑战" : "\n今天还可找马龙选一项团队挑战";
        var status = "\n团队挑战 · " + order.GetName();
        if (order.questState.Value == SpecialOrderStatus.Failed) return status + " · 挑战失败";
        int amount = RewardEggs(order);
        if (amount > 0) status += $" · 奖励 {amount} 枚彩蛋";
        if (order.questState.Value == SpecialOrderStatus.Complete)
        {
            status += " · 已完成";
            if (order.unclaimedRewards.ContainsKey(me.UniqueMultiplayerID)) return status + "，等待游戏发奖";
            eggsAfter ??= me.Items.CountId("CalicoEgg");
            return status + (amount > 0 && eggsAfter - eggsBefore == amount
                ? $"，本席彩蛋 {eggsBefore} → {eggsAfter}" : "，请核对本席背包和领奖菜单");
        }
        eggsBefore = me.Items.CountId("CalicoEgg");
        var descriptions = order.GetObjectiveDescriptions();
        for (int i = 0; i < order.objectives.Count; i++)
        {
            var objective = order.objectives[i];
            status += $"\n{descriptions[i]} · {objective.GetCount()}/{objective.GetMaxCount()}";
        }
        return status;
    }

    private string Challenges(Farmer me, SpecialOrdersBoard board, string key, List<Choice> choices)
    {
        if (me.team.acceptedSpecialOrderTypes.Contains(Marlon) || ActiveChallenge(me) != null)
            return "沙漠节" + ChallengeProgress(me);
        if (board.GetType() != typeof(SpecialOrdersBoard) || board.GetChildMenu() != null) return "请核对挑战板";
        string status = "马龙的矿洞挑战 · 全队每天只能选一项，请先和队友商量";
        for (int side = 0; side < 2; side++)
        {
            var order = side == 0 ? board.leftOrder : board.rightOrder;
            var button = side == 0 ? board.acceptLeftQuestButton : board.acceptRightQuestButton;
            if (button?.visible != true || order?.orderType.Value != Marlon ||
                me.team.GetAvailableSpecialOrder(side, Marlon) != order) continue;
            var point = button.bounds.Center;
            string id = order.questKey.Value, name = order.GetName();
            int seed = order.generationSeed.Value;
            string label = (side == 0 ? "左侧" : "右侧") + " · " + name;
            status += $"\n{label} · {order.GetDescription()}";
            int amount = RewardEggs(order);
            if (amount > 0) status += $" · 奖励 {amount} 枚彩蛋";
            choices.Add(new("festival.challenge", $"为全队接受{label}（今天仅一次）",
                key + $"{RuntimeHelpers.GetHashCode(board)}:{side}:{RuntimeHelpers.GetHashCode(order)}:{id}:{seed}", () =>
                {
                    board.receiveLeftClick(point.X, point.Y);
                    var active = ActiveChallenge(me);
                    return me.team.acceptedSpecialOrderTypes.Contains(Marlon) && active?.questKey.Value == id &&
                        active.generationSeed.Value == seed ? $"团队已接受 {name}，请查看任务日志" : "请核对团队任务日志，勿重复提交";
                }));
        }
        return choices.Count == 0 ? "当前没有可接的马龙挑战" : status;
    }

    private (Farmer Buyer, DialogueBox Box) tokenReceipt;

    private string FairStalls(Farmer me, Event e, string key, List<Choice> choices)
    {
        var map = Game1.currentLocation;
        if (Game1.IsChatting || Game1.textEntry != null || map.afterQuestion != null || me.UsingTool ||
            me.team.GetIncomingProposal() != null || me.team.GetOutgoingProposal() != null) return null;
        if (Game1.activeClickableMenu is ShopMenu { ShopId:"Festival_StardewValleyFair_StarTokens" } shop)
            return Trade(me, shop, "展览会兑奖", key, choices, fair:true);
        if (Game1.activeClickableMenu is NumberSelectionMenu numbers)
            return BuyTokens(me, e, numbers, key, choices);
        if (Game1.activeClickableMenu is DialogueBox box && box.GetType() == typeof(DialogueBox) && box.GetChildMenu() == null)
        {
            key += RuntimeHelpers.GetHashCode(box) + ":";
            if (tokenReceipt.Box == box)
                return tokenReceipt.Buyer == me && Game1.afterDialogues == null
                    ? OfferPage(box,key,choices,"读完本次购币收据") : null;
            // 展览会的两个问题键仅首字母大小写不同，买币扣金币，兑奖扣星星币。
            if (Question(box,"StarTokenShop","Buy","Leave"))
            {
                choices.Add(new("festival.tokens","选择要买的星星币数量（暂不扣款）",key,() =>
                    Click(box,0) ? "请核对数量和总价" : "未打开数量菜单"));
                return "购买星星币 · 每枚 50 金";
            }
            if (Question(box,"starTokenShop","Yes","No"))
            {
                choices.Add(new("festival.shop","查看星星币奖品",key,() =>
                    Click(box,0) ? "请查看兑奖商店或售罄提示" : "未打开奖品列表"));
                return "展览会兑奖";
            }
            string flag = "fortuneTeller" + Game1.year;
            if (me.mailReceived.Contains(flag))
                return Game1.afterDialogues == e.fadeClearAndviewportUnfreeze &&
                    OfferPage(box,key,choices,"继续本次占卜对白") is string line ? "占卜 · " + line : null;
            if (Question(box,"fortuneTeller","Read","No"))
            {
                int money = me.Money, limit = Budget.FairGoldLimit();
                if (money >= 100 && limit >= 100)
                    choices.Add(new("festival.fortune",$"占卜一次 · 付 100 金（今年仅一次），余额 {money} → {money-100}",
                        key + $"{flag}:{money}",() =>
                        Click(box,0) && me.Money == money-100 && me.mailReceived.Contains(flag)
                            ? "占卜已付 100 金，请等对白" : "未核实占卜，请先核对余额"));
                return $"占卜 · 100 金，余额 {money} 金，本席单笔上限 {limit} 金";
            }
        }
        if (!Free(me)) return null;
        var p = me.TilePoint;
        for (int x = p.X-1; x <= p.X+1; x++)
        for (int y = p.Y-1; y <= p.Y+1; y++)
        {
            if (!map.isTileOnMap(x,y)) continue;
            string label = map.getTileIndexAt(x,y,"Buildings","untitled tile sheet") switch {
                87 or 88 => "购买星星币", 505 or 506 => "占卜", 510 or 511 => "星星币兑奖", _ => null
            };
            if (label == null) continue;
            var tile = new xTile.Dimensions.Location(x,y);
            choices.Add(new("festival.stall",$"查看{label}摊位 ({x}, {y})",key + $"{label}:{x}:{y}",() =>
                e.checkAction(tile,Game1.viewport,me) ? "请核对摊位提示" : "未打开摊位"));
            return "已到" + label + "摊位，请先查看提示";
        }
        return null;
    }

    private string BuyTokens(Farmer me, Event e, NumberSelectionMenu menu, string key, List<Choice> choices)
    {
        object Field(string name) => typeof(NumberSelectionMenu).GetField(name,
            BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(menu);
        if (menu.GetType() != typeof(NumberSelectionMenu) || menu.GetChildMenu() != null ||
            Field("behaviorFunction") is not NumberSelectionMenu.behaviorOnNumberSelect buy || buy != e.buyStarTokens ||
            Field("price") is not 50 || Field("minValue") is not 0 || Field("maxValue") is not 999 ||
            Field("currentValue") is not int n || Field("numberSelectedBox") is not TextBox box) return null;
        int money = me.Money, tokens = me.festivalScore, limit = Budget.FairGoldLimit(), cost = n*50;
        int max = Math.Min(999,Math.Min(money,limit)/50);
        key += $"{RuntimeHelpers.GetHashCode(menu)}:{money}:{tokens}:{n}:";
        choices.Add(new("festival.cancelTokens","取消购买星星币，不扣款",key + box.Text,() =>
        {
            var p = menu.cancelButton.bounds.Center;
            menu.receiveLeftClick(p.X,p.Y);
            return Game1.activeClickableMenu == null && me.CanMove ? "已取消购买" : "请核对数量菜单";
        }));
        if (n < 0 || n > 999 || box.Text != n.ToString()) return "请等游戏核对数量，或取消购买";
        if (n > 0)
            choices.Add(new("festival.less","星星币少选一枚",key,() =>
            {
                var p = menu.leftButton.bounds.Center;
                menu.receiveLeftClick(p.X,p.Y);
                return "请核对数量";
            }));
        if (n < max)
            choices.Add(new("festival.more","星星币多选一枚",key,() =>
            {
                var p = menu.rightButton.bounds.Center;
                menu.receiveLeftClick(p.X,p.Y);
                return "请核对数量";
            }));
        // 只向原生数量框输入数字，下一帧游戏解析完后才允许单独确认付款。
        if (box.Selected)
            foreach (int amount in new[]{10,100,300,400,500})
                if (amount <= max && amount != n)
                    choices.Add(new("festival.amount",$"填入 {amount} 枚（暂不扣款）",key + amount,() =>
                    {
                        int digits = box.Text.Length;
                        for (int i=0;i<digits;i++) box.RecieveCommandInput('\b');
                        box.RecieveTextInput(amount.ToString());
                        return "请核对数量和总价";
                    }));
        if (n > 0 && n <= max)
            choices.Add(new("festival.buyTokens",$"购买 {n} 枚星星币 · 付 {cost} 金，余额 {money} → {money-cost}",key,() =>
            {
                var p = menu.okButton.bounds.Center;
                menu.receiveLeftClick(p.X,p.Y);
                if (me.Money != money-cost || me.festivalScore != tokens+n)
                    return "未核实购买，请核对金币和星星币，勿重复提交";
                // 原版从问题直接切到数量框，成交只关闭菜单。仍无法移动时，让本席读完收据，走正常对白退场。
                if (!me.CanMove && me == Game1.player && e == Game1.CurrentEvent && !Game1.IsFading() &&
                    Game1.activeClickableMenu == null && !Game1.dialogueUp && Game1.afterDialogues == null)
                {
                    Game1.drawObjectDialogue($"桥接收据 · 购买 {n} 枚星星币，实付 {cost} 金，余额 {me.Money} 金。");
                    tokenReceipt = (me, Game1.activeClickableMenu as DialogueBox);
                }
                return $"已付 {cost} 金，星星币 {tokens} → {me.festivalScore}";
            }));
        return $"每枚 50 金，已选 {n} 枚，共 {cost} 金。余额 {money} 金，本席单笔上限 {limit} 金";
    }

    private static string ShopName(GameLocation map, string id) => map switch
    {
        DesertFestival when id == "DesertFestival_EggShop" => "沙漠节彩蛋商店",
        BeachNightMarket when id == "Festival_NightMarket_DecorationBoat" => "夜市装饰船",
        BeachNightMarket when id == $"Festival_NightMarket_MagicBoat_Day{Game1.dayOfMonth - 14}" => "夜市魔法船",
        _ => null
    };

    private static string Trade(Farmer me, ShopMenu shop, string name, string key, List<Choice> choices, bool fair = false)
    {
        var grid = shop.inventory;
        if (shop.GetType() != typeof(ShopMenu) || shop.GetChildMenu() != null || grid?.actualInventory != me.Items ||
            shop.readOnly || shop.currency != (fair ? 1 : 0) || shop.onPurchase != null || shop.canPurchaseCheck != null)
            return name + " · 仅支持原版单币种商品，请在游戏里操作";
        if (shop.safetyTimer > 0 || shop.heldItem != null ||
            Game1.oldKBState.IsKeyDown(Keys.LeftShift) || Game1.oldKBState.IsKeyDown(Keys.RightShift) ||
            Game1.GetKeyboardState().IsKeyDown(Keys.LeftShift) || Game1.GetKeyboardState().IsKeyDown(Keys.RightShift))
            return name + " · 请放回手持物、松开 Shift 并等菜单就绪";
        bool eggs = !fair && Game1.currentLocation is DesertFestival;
        int Balance() => fair ? me.festivalScore : eggs ? me.Items.CountId("CalicoEgg") : me.Money;
        int balance = Balance();
        int cap = fair ? Budget.FairPrizeLimit() : Budget.EggLimit();
        string unit = fair ? " 枚星星币" : eggs ? " 枚彩蛋" : " 金";
        int start = shop.currentItemIndex;
        key += $"{RuntimeHelpers.GetHashCode(shop)}:{shop.ShopId}:{start}:{balance}:";
        string status = $"{name} · 持有 {balance}{unit}" + (eggs || fair ? $"，本席单笔上限 {cap} 枚" : "");
        void Scroll(int direction, string label) =>
            choices.Add(new("festival.scroll", label, key + direction, () =>
            {
                shop.receiveScrollWheelAction(direction);
                return shop.currentItemIndex == start - direction ? "已滚动一行" : "请核对当前商品列表";
            }));
        if (start > 0) Scroll(1, "向上查看一行");
        if (start + shop.forSaleButtons.Count < shop.forSale.Count) Scroll(-1, "向下查看一行");
        int slot = 0;
        int size = Math.Min(Math.Min(me.Items.Count, me.MaxItems), grid.inventory.Count);
        while (slot < size && me.Items[slot] != null) slot++;
        if (slot == size) return status + "，请先腾出一个背包格";
        var empty = grid.inventory[slot].bounds.Center;
        if (grid.getInventoryPositionOfClick(empty.X, empty.Y) != slot) return status + "，请核对背包位置";
        for (int row = 0; row < shop.forSaleButtons.Count && start + row < shop.forSale.Count; row++)
        {
            int index = start + row;
            var button = shop.forSaleButtons[row];
            if (!button.visible || shop.forSale[index] is not Item { Stack:1, IsRecipe:false } item ||
                shop.buyBackItems.Contains(item) || !shop.itemPriceAndStock.TryGetValue(item, out var stock) ||
                stock.Stock <= 0 || stock.ActionsOnPurchase?.Count > 0) continue;
            // 星之果实会立即食用并关闭商店，只由玩家在游戏中决定。
            if (fair && item.QualifiedItemId == "(O)434") continue;
            if (eggs ? stock.Price != 0 || stock.TradeItem is not ("CalicoEgg" or "(O)CalicoEgg") :
                stock.TradeItem != null || stock.TradeItemCount != null) continue;
            int price = eggs ? stock.TradeItemCount ?? 0 : stock.Price;
            if (price <= 0) continue;
            var point = button.bounds.Center;
            if (grid.getInventoryPositionOfClick(point.X, point.Y) >= 0) continue;
            string id = item.QualifiedItemId, title = item.DisplayName;
            string reason = balance < price ? "余额不足" : fair ? price > cap ? "超出兑奖限额" : null :
                eggs ? price > cap ? "超出彩蛋限额" : null : Budget.Blocked(price);
            status += $"\n{index + 1}. {title} · {price}{unit}" + (reason == null ? "" : $"（{reason}）");
            if (reason != null) continue;
            choices.Add(new("festival.buy", $"买 {title} ×1，{balance} → {balance-price}{unit}，放入第 {slot+1} 格",
                key + $"{index}:{RuntimeHelpers.GetHashCode(item)}:{id}:{item.Quality}:{stock.Stock}:{price}:{slot}", () =>
                {
                    // 原版先把一件商品放到光标上。只把这次买到的商品放入确认时的空格。
                    shop.receiveLeftClick(point.X, point.Y);
                    int left = Balance();
                    if (left != balance - price) return "扣款未核实，请核对余额和背包，勿重复购买";
                    if (Game1.activeClickableMenu == shop && shop.GetChildMenu() == null &&
                        shop.heldItem is Item { Stack:1 } held && held.QualifiedItemId == id && me.Items[slot] == null &&
                        grid.getInventoryPositionOfClick(empty.X, empty.Y) == slot)
                        shop.receiveLeftClick(empty.X, empty.Y);
                    return shop.heldItem == null && me.Items[slot]?.QualifiedItemId == id
                        ? $"已买 {title} ×1，余 {left}{unit}" : $"余 {left}{unit}，请核对光标和背包，勿重复购买";
                }));
        }
        return status;
    }
}
