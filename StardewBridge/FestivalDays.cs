using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using StardewValley;
using StardewValley.BellsAndWhistles;
using StardewValley.Constants;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Tools;

namespace StardewBridge;

// 多日活动照常走时钟，场地不会持有传统节庆的 Event。
internal sealed partial class Festivals
{
    private ItemGrabMenu squidRewards;
    private DialogueBox raceNotice;
    private ItemGrabMenu raceRewards;

    private static bool RacePending(DesertFestival map, long id) =>
        map.rewardsToCollect.TryGetValue(id, out int wins) && wins > 0 ||
        map.specialRewardsCollected.TryGetValue(id, out bool taken) && !taken;

    // 只认本席原版领奖对白直接打开的菜单。手动关闭、换场和换菜单都解除关联。
    public void RaceMenuChanged(object previous, object from)
    {
        raceRewards = raceNotice != null && previous == raceNotice && from == Game1.currentLocation &&
            Game1.currentLocation is DesertFestival map && Game1.afterDialogues == null &&
            !RacePending(map,Game1.player.UniqueMultiplayerID) &&
            Game1.activeClickableMenu is ItemGrabMenu { source:0 } prizes ? prizes : null;
        raceNotice = null;
    }

    private static string PrizeSlots(ItemGrabMenu menu, string key, bool ready, List<Choice> choices, bool eggsOnly = false)
    {
        if (menu.ItemsToGrabMenu?.actualInventory is not { } prizes) return "，请在游戏里核对奖品";
        int count = 0;
        for (int i = 0; i < prizes.Count; i++)
        {
            if (prizes[i] is not { } item) continue;
            count++;
            if (!ready || eggsOnly && item.QualifiedItemId != "(O)CalicoEgg" || !Booths.CanClaim(menu, i)) continue;
            int slot = i;
            choices.Add(new("festival.prize", $"收取第 {i+1} 格 · {item.DisplayName} ×{item.Stack}",
                key + $"{RuntimeHelpers.GetHashCode(menu)}:{slot}:{RuntimeHelpers.GetHashCode(item)}:{item.QualifiedItemId}:{item.Quality}:{item.Stack}",
                () => Booths.Claim(menu, slot)));
        }
        return count == 0 ? "，领奖栏已空，请关闭菜单" : $"，还有 {count} 格奖品，请核对背包空间";
    }
    private static readonly FieldInfo showTime = typeof(MermaidHouse).GetField("oldStopWatchTime",
        BindingFlags.Instance | BindingFlags.NonPublic);

    // 游戏在美人鱼演出 68 秒前会忽略贝壳输入。
    private static bool ShellsReady(MermaidHouse boat) => showTime?.GetValue(boat) is float ms && ms >= 68000;

    // 有钥匙但尚未开过门时，先让玩家自己看完原版解锁对话。
    private static bool CavernOpen(Farmer me) => Utility.IsPassiveFestivalOpen("DesertFestival") ||
        me.hasSkullKey && me.hasUnlockedSkullDoor;

    private static string OpenDay()
    {
        if (Game1.eventUp || Game1.CurrentEvent != null) return null;
        string day = Game1.currentLocation switch
        {
            Forest => "TroutDerby",
            BeachNightMarket or Submarine or MermaidHouse => "NightMarket",
            Beach => "SquidFest",
            DesertFestival => "DesertFestival",
            MineShaft mine when mine.getMineArea() == MineShaft.desertArea => "DesertFestival",
            _ => null
        };
        if (Game1.currentLocation is MineShaft && day != null) return CavernOpen(Game1.player) ? day : null;
        return day != null && Utility.IsPassiveFestivalOpen(day) ? day : null;
    }

    private static bool CanFish(GameLocation map) =>
        map is not (MermaidHouse or BeachNightMarket) &&
        (map is not Submarine sub || sub.submerged.Value && !sub.ascending.Value) && map.canFishHere();

    private static bool Free(Farmer me, object allowedMenu = null) => me.CanMove && !me.UsingTool && !me.isMoving() &&
        !Game1.dialogueUp && !Game1.IsChatting && Game1.textEntry == null && Game1.activeClickableMenu == allowedMenu && !Game1.IsFading() &&
        me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null;

    private object DayVisit(string day, Farmer me, List<Choice> choices)
    {
        if (Game1.activeClickableMenu != squidRewards || day != "SquidFest") squidRewards = null;
        var map = Game1.currentLocation;
        var p = me.TilePoint;
        string key = $"{me.UniqueMultiplayerID}:{Game1.year}:{Game1.dayOfMonth}:{day}:{RuntimeHelpers.GetHashCode(map)}:";
        if (map is MineShaft shaft) return Cavern(shaft, me, key, choices);
        bool ready = !Busy && !Game1.IsFading() && map.afterQuestion == null && !me.UsingTool &&
            !Game1.IsChatting && Game1.textEntry == null &&
            me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null;
        if (ready && Game1.activeClickableMenu is ShopMenu shop && ShopName(map, shop.ShopId) is string name)
            return new { phase=day, status=Trade(me, shop, name, key, choices), actions=Buttons(choices) };
        if (ready && map is DesertFestival && Game1.activeClickableMenu is SpecialOrdersBoard { boardType:Marlon } board)
            return new { phase=day, status=Challenges(me, board, key, choices), actions=Buttons(choices) };
        bool free = Free(me);
        if (free && !Busy) Nearby(day, me, map, key, choices);
        string fishing = "";
        object landing = null;
        if (CanFish(map) && me.TemporaryItem == null && me.CurrentTool is FishingRod pole)
        {
            var (x, y, valid) = Landing(me, true);
            landing = new { x, y, valid };
            var gear = new List<string>();
            string castKey = key;
            foreach (var item in pole.attachments)
            {
                if (item == null) { castKey += "-:"; continue; }
                gear.Add($"{item.DisplayName} ×{item.Stack}");
                castKey += $"{RuntimeHelpers.GetHashCode(item)}:{item.QualifiedItemId}:{item.Quality}:{item.Stack}:{item.uses.Value}:";
            }
            bool room = me.freeSpotsInInventory() > 0;
            bool canCast = valid && free && room && me.Stamina > 8 && !pole.inUse();
            OfferRod(me, pole, castKey, canCast, x, y, choices, day);
            string state = Game1.activeClickableMenu is BobberBar ? "控竿" : pole.fishCaught ? "待收鱼" : pole.pullingOutOfWater ? "正在起竿" :
                pole.isNibbling ? "咬钩" : pole.isFishing ? "等鱼" : me.UsingTool ? "用竿中" :
                !room ? "先腾出背包格" : me.Stamina <= 8 ? "体力不足" :
                !valid ? "不可短抛，请正对水面或手动远抛" : canCast ? "可短抛" : "暂不可抛竿";
            fishing = $"\n({p.X}, {p.Y}) 短抛至 ({x}, {y}) · {state}";
            if (gear.Count != 0) fishing += " · " + string.Join("、", gear);
        }
        var box = ready ? Game1.activeClickableMenu as DialogueBox : null;
        if (map is DesertFestival && box?.characterDialogue?.speaker?.Name == "Marlon")
            OfferPage(box, key, choices);
        if (box != null) key += RuntimeHelpers.GetHashCode(box) + ":";
        if (day == "TroutDerby")
        {
            int tags = me.Items.CountId("TroutDerbyTag");
            uint traded = me.stats.Get("GoldenTagsTurnedIn");
            string status = $"鳟鱼大赛 · 金色标签 {tags} 张，累计兑换 {traded} 张。到兑奖摊旁用一张换一份奖品";
            if (Game1.activeClickableMenu is ItemGrabMenu { source:ItemGrabMenu.source_fishingChest } chest &&
                chest.context is FishingRod && chest.context == me.CurrentTool && chest.ItemsToGrabMenu?.actualInventory is { } items)
                foreach (var item in items)
                    if (item?.QualifiedItemId == "(O)TroutDerbyTag")
                    {
                        status += "。渔获宝箱有金色标签，请在游戏中收取";
                        break;
                    }
            if (tags > 0 && Question(box, "TroutDerbyBooth", "Rewards", "Explanation", "Leave"))
            {
                if (me.freeSpotsInInventory() < 1) status += "，背包需要一个空格";
                else choices.Add(new("festival.tag", $"兑换一份奖品 · 金色标签 {tags} → {tags - 1}", key + $"{tags}:{traded}", () =>
                {
                    var before = BagCounts(me);
                    if (!Click(box, 0)) return "未选中奖励";
                    if (me.Items.CountId("TroutDerbyTag") != tags - 1 || me.stats.Get("GoldenTagsTurnedIn") != traded + 1)
                        return "未核实兑换，请核对背包和摊位，勿重复提交";
                    // 原版摊位举起奖品后直接放入背包，合并同类堆叠时按总量差核对。
                    string result = $"已兑换一张金色标签，余 {tags - 1} 张";
                    if (me.mostRecentlyGrabbedItem is { } gift)
                    {
                        int added = me.Items.CountId(gift.QualifiedItemId) - before.GetValueOrDefault(gift.QualifiedItemId);
                        if (added > 0) return $"{result}，背包增加 {gift.DisplayName} ×{added}";
                    }
                    return result + "，未确认奖品入包，请核对背包";
                }));
            }
            return new { phase=day, status=status + fishing, tags, traded, landing, actions=Buttons(choices) };
        }
        if (day == "SquidFest")
        {
            int date = Game1.dayOfMonth;
            uint score = me.stats.Get(StatKeys.SquidFestScore(date, Game1.year));
            string prefix = $"GotSquidFestReward_{Game1.year}_{date}_";
            // 1.6.15 的摊位一次发放当天所有达标且未领的档位，无需交出背包里的鱿鱼。
            int[] goals = date == 12 ? new[] {1,3,5,8} : new[] {2,5,7,10};
            var tiers = new List<object>();
            int pending = 0, available = 0;
            for (int i = 0; i < goals.Length; i++)
            {
                int target = goals[i];
                bool claimed = me.mailReceived.Contains(prefix + i);
                if (!claimed && score >= target) { pending |= 1 << i; available++; }
                tiers.Add(new { target, claimed });
            }
            if (available > 0 && !me.mailReceived.Contains(prefix + 3) &&
                Question(box, "SquidFestBooth", "Rewards", "Explanation", "Leave"))
                choices.Add(new("festival.squid", $"领取今天所有已达标奖励（{available} 档），随后逐格收取奖品",
                    key + $"{score}:{pending}", () =>
                {
                    if (!Click(box, 0)) return "未选中奖励";
                    for (int i = 0; i < goals.Length; i++)
                        if ((pending & 1 << i) != 0 && !me.mailReceived.Contains(prefix + i))
                            return "发奖状态未确认，请核对游戏";
                    if (Game1.activeClickableMenu is ItemGrabMenu { source:ItemGrabMenu.source_gift } rewards)
                        squidRewards = rewards;
                    return $"游戏已登记 {available} 档奖励，请在领奖菜单收取";
                }));
            string status = $"鱿鱼节 · 今日钓获 {score} 条，{available} 档可领";
            if (squidRewards != null) status += PrizeSlots(squidRewards, key, ready, choices);
            else status += "。靠近海滩摊位领奖";
            return new { phase=day, status=status + fishing, score, tiers, available, landing, actions=Buttons(choices) };
        }
        if (map is DesertFestival desert)
            return DesertDay(desert, me, box, key, fishing, landing, choices, ready);

        string night = "夜市 · 靠近魔法船或装饰船买东西，也可登上潜艇或进入美人鱼船";
        if (map is MermaidHouse mermaid)
            night = (ShellsReady(mermaid) ? "夜市 · 走到贝壳旁逐个演奏" : "夜市 · 等待美人鱼表演结束") +
                (me.mailReceived.Contains("gotPearl") ? "，已领过珍珠" : "");
        if (map is Submarine boat)
        {
            bool down = boat.submerged.Value, up = boat.ascending.Value;
            night = "夜市潜艇 · " + (up ? "上浮中" : !down ? "在船长处询问下潜" : boat.canFishHere() ? "可以钓鱼" : "下潜中");
            bool alone = true;
            foreach (var other in boat.farmers)
                if (other != me && other.isActive()) alone = false;
            if (!alone) night += "，同船有队友，请在游戏里商量升降";
            else if (!up && !down && Question(box, "SubmergeQuestion", "Yes", "No"))
            {
                int balance = me.Money;
                string reason = balance < 1000 ? "余额不足" : Budget.Blocked(1000);
                night += $" · 下潜 1000 金，现有 {balance} 金";
                if (reason != null) night += "，" + reason;
                else choices.Add(new("festival.dive", "支付 1000 金，潜艇下潜", key + balance, () =>
                    Click(box, 0) && me.Money == balance - 1000 && boat.submerged.Value ?
                    $"已支付 1000 金，余额 {me.Money} 金，等待潜艇到达" : "未核实下潜，请核对船况和余额，勿重复提交"));
            }
            else if (!up && down && boat.canFishHere() && Question(box, "AscendQuestion", "Yes", "No"))
                choices.Add(new("festival.ascend", "结束本次深海钓鱼，潜艇上浮", key, () =>
                    Click(box, 0) && boat.ascending.Value ? "潜艇开始上浮" : "请核对船况"));
        }
        return new { phase=day, status=night + fishing, landing, actions=Buttons(choices) };
    }

    internal static bool Question(DialogueBox box, string name, params string[] keys)
    {
        if (box is not { isQuestion:true, characterDialogue:null, transitioning:false } ||
            box.safetyTimer > 0 || box.characterIndexInDialogue < box.getCurrentString().Length - 1 ||
            box.responses?.Length != keys.Length || box.responseCC?.Count != keys.Length ||
            Game1.currentLocation.lastQuestionKey != name) return false;
        for (int i = 0; i < keys.Length; i++)
            if (box.responses[i]?.responseKey != keys[i]) return false;
        return true;
    }

    internal static bool Click(DialogueBox box, int index)
    {
        // responseCC 是手柄导航区域。鼠标命中按当前语言、换行及问题框高度另算。
        int width = box.width - 16;
        int x = box.x + box.width / 2;
        int y = box.y + box.height - box.heightForQuestions + 48 +
            SpriteText.getHeightOfString(box.getCurrentString(), width);
        for (int i = 0; i < index; i++)
            y += SpriteText.getHeightOfString(box.responses[i].responseText, width) + 16;
        y += SpriteText.getHeightOfString(box.responses[index].responseText, width) / 2;
        box.performHoverAction(x, y);
        if (box.selectedResponse != index || Game1.activeClickableMenu != box) return false;
        box.receiveLeftClick(x, y);
        return true;
    }

    private static void Nearby(string day, Farmer me, GameLocation map, string key, List<Choice> choices)
    {
        var p = me.TilePoint;
        var offered = new HashSet<string>();
        for (int x = p.X - 1; x <= p.X + 1; x++)
        for (int y = p.Y - 1; y <= p.Y + 1; y++)
        {
            if (!map.isTileOnMap(x, y)) continue;
            var tile = new xTile.Dimensions.Location(x, y);
            if (map is BeachNightMarket)
            {
                int index = map.getTileIndexAt(x, y, "Buildings", "night market");
                string boat = index switch { 595 => "装饰船", 70 => "魔法船", _ => null };
                if (boat != null && offered.Add(boat))
                    choices.Add(new("festival.booth", $"查看夜市{boat} ({x}, {y})", key + $"{x}:{y}:{index}", () =>
                    {
                        map.checkAction(tile, Game1.viewport, me);
                        return Game1.activeClickableMenu is ShopMenu ? "请核对商品和售价" : "请核对商船是否开放";
                    }));
                continue;
            }
            if (map is Submarine sub)
            {
                if (!sub.ascending.Value && (!sub.submerged.Value || sub.canFishHere()) &&
                    map.getTileIndexAt(x, y, "Buildings", "submarine tiles") == 217)
                    choices.Add(new("festival.captain", "与潜艇船长交谈", key + $"{x}:{y}:{sub.submerged.Value}", () =>
                        map.checkAction(tile, Game1.viewport, me) ? "请核对船长的询问" : "请核对潜艇状态"));
                continue;
            }
            if (map is MermaidHouse mermaid)
            {
                if (!ShellsReady(mermaid)) return;
                int shell = map.getTileIndexAt(x, y, "Buildings", "mermaid_tiles") - 55;
                if (shell is >= 1 and <= 5)
                    choices.Add(new("festival.shell", $"敲一次贝壳 {shell}", key + $"{x}:{y}:{shell}", () =>
                        map.checkAction(tile, Game1.viewport, me) ? "已点击贝壳，请听游戏里的音符" : "未触发贝壳"));
                continue;
            }
            string action = map.doesTileHaveProperty(x, y, "Action", "Buildings");
            string title = (day, action) switch
            {
                ("TroutDerby","TroutDerbyBooth") => "鳟鱼大赛兑奖摊",
                ("SquidFest","SquidFestBooth") => "鱿鱼节领奖摊",
                ("DesertFestival","DesertRacerMan") => "竞速预测或领取上轮奖品",
                ("DesertFestival","DesertFishingBoard") => "威利的钓鱼委托",
                ("DesertFestival","DesertEggShop") => "彩蛋商店",
                ("DesertFestival","DesertGil") => "吉尔的矿洞评级",
                ("DesertFestival","DesertMarlon") => "马龙的矿洞挑战",
                _ => null
            };
            if (title != null && offered.Add(action))
                choices.Add(new("festival.booth", $"查看{title} ({x}, {y})", key + $"{x}:{y}:{action}", () =>
                {
                    // 威利的委托板可在打开询问后返回 false。
                    bool handled = map.performAction(action, me, tile);
                    return handled || Game1.activeClickableMenu != null ? "已与摊位互动，请核对游戏" : "请核对摊位是否开放";
                }));
        }
    }

    // 吉尔和矿洞 HUD 都加一显示，今日最高记录为零时游戏还不接受提交。
    private static int BestRating(Farmer me)
    {
        int raw = me.team.highestCalicoEggRatingToday.Value;
        return raw > 0 ? raw + 1 : 0;
    }

    private object DesertDay(DesertFestival desert, Farmer me, DialogueBox box, string key,
        string fishing, object landing, List<Choice> choices, bool ready)
    {
        int eggs = me.Items.CountId("CalicoEgg");
        int best = BestRating(me);
        bool submitted = me.lastGotPrizeFromGil.Value == Game1.Date;
        bool accepted = me.lastDesertFestivalFishingQuest.Value == Game1.Date;
        long id = me.UniqueMultiplayerID;
        int state = (int)desert.currentRaceState.Value;
        bool running = state is >= 4 and < 8;
        bool pending = RacePending(desert,id);
        raceNotice = pending && box != null && Game1.afterDialogues == desert.CollectRacePrizes ? box : null;
        if (raceNotice != null) OfferPage(raceNotice, key, choices, "读完竞速领奖提示，查看奖品");
        bool picked = desert.nextRaceGuesses.TryGetValue(id, out int next);
        string race = running ? "比赛进行中" : picked ? $"已选 {next} 号" :
            desert.CanMakeAnotherRaceGuess() ? "可找竞速摊主预测" : "预测已结束";
        if (running && desert.raceGuesses.TryGetValue(id, out int racer)) race += $"，本轮选了 {racer} 号";
        if (pending) race = "竞速奖励待领，请回竞速摊位";
        if (raceRewards != null && Game1.activeClickableMenu == raceRewards)
            race = "竞速领奖" + PrizeSlots(raceRewards, key, ready, choices, true);
        if (!pending && !running && !picked && desert.CanMakeAnotherRaceGuess() && box != null)
        {
            string raceKey = key + $"{state}:{desert.lastRaceWinner.Value}:";
            if (Question(box, "Race", "Yes", "No"))
                choices.Add(new("festival.race", "查看本轮参赛者（免费）", raceKey, () =>
                    Click(box, 0) ? "请从比赛名单中选一位" : "未打开预测名单"));
            else if (desert.lastQuestionKey == "Race_Guess_")
            {
                var racers = desert.GetRacerResponses();
                if (Question(box, "Race_Guess_", Array.ConvertAll(racers, r => r.responseKey)))
                    for (int i = 0; i < racers.Length; i++)
                    {
                        int index = i;
                        if (!int.TryParse(racers[i].responseKey, out int number) || number < 0) continue;
                        choices.Add(new("festival.guess", $"免费预测 · {number} 号 {racers[i].responseText}",
                            raceKey + number, () =>
                            Click(box, index) && desert.nextRaceGuesses.TryGetValue(id, out int found) && found == number
                                ? $"已选择 {number} 号" : "未核实预测，请查看比赛对话"));
                    }
            }
        }
        if (!submitted && best > 0 && Question(box, "Gil_EggRating", "Yes", "No"))
            choices.Add(new("festival.rating", $"向吉尔提交评级 {best}（今天仅一次）", key + best, () =>
                Click(box, 0) && me.lastGotPrizeFromGil.Value == Game1.Date ? "已提交评级，请核对奖励" : "请核对今日提交状态"));
        if (!accepted && Question(box, "Fishing_Quest", "Yes", "No"))
            choices.Add(new("festival.quest", "接受威利今天的沙漠钓鱼委托", key, () =>
                Click(box, 0) && me.lastDesertFestivalFishingQuest.Value == Game1.Date ? "已接受，请查看任务日志" : "请核对任务日志"));
        string status = $"沙漠节 · 彩蛋 {eggs} 枚，{race}\n团队今日最高评级 {best}（{(submitted ? "已提交" : "未提交")}）" +
            $"，钓鱼委托{(accepted ? "已接过" : "未接")}。靠近摊位互动" + ChallengeProgress(me);
        return new { phase="DesertFestival", status=status + fishing, eggs, best, submitted, accepted, state,
            nextGuess=picked ? (int?)next : null, landing, actions=Buttons(choices) };
    }
}
