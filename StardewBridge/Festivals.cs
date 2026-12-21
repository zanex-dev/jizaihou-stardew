using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Tools;

namespace StardewBridge;

// 每席独立。展台属于团队，星星币、冰钓计数和邀舞属于当前玩家。
internal sealed partial class Festivals
{
    private sealed record Choice(string Op, string Label, string Key, Func<string> Apply,
        string CoverSeat = null, bool NoSupplies = false, object Food = null, object Stairs = null, int Max = 0);
    private Event current;
    private int? score;
    private string lastStatus;
    private readonly List<string> announcements = new();
    private object lastResult;
    private FishingRod rod;
    private BobberBar bar;
    private bool hooked;
    private GameLocation hunt;
    private Farmer hunter;
    private Point egg;
    private int collected, limit, initialScore;
    public bool Busy => rod != null || route != null || digging || hunt != null;
    public (string phase,string reason,int quantity) Result { get; private set; }

    public object Read() => Inspect(new());

    public string Run(string op, JsonElement args)
    {
        Result=("blocked","changed",0);
        if (!Busy && args.ValueKind == JsonValueKind.Object && args.TryGetProperty("key", out var key)
            && key.ValueKind == JsonValueKind.String)
        {
            var choices = new List<Choice>();
            Inspect(choices);
            foreach (var c in choices)
                if (c.Op == op && c.Key == key.GetString()) {
                    var text=c.Apply();
                    if (op=="festival.mayor") Result=("submitted","talked_to_mayor",0);
                    if (op.StartsWith("festival.enter"))
                        Result=EnteringSkullCave ? ("started","entering",0) : ("blocked","entry_rejected",0);
                    return text;
                }
        }
        return "玩家、节庆、物品或阶段已变化，请刷新";
    }

    private static object Buttons(List<Choice> choices) => choices.ConvertAll(c =>
        new { op = c.Op, label = c.Label, args = new { key = c.Key, coverSeat = c.CoverSeat,
            noSupplies = c.NoSupplies, food=c.Food, stairs=c.Stairs, max=c.Max }, confirm = true });

    private object Inspect(List<Choice> choices)
    {
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer || Game1.currentMinigame != null) return null;
        var e = Game1.CurrentEvent;
        var me = Game1.player;
        if (e != current)
        {
            Stop();
            current = e;
            walkStatus = null;
            openedReward = null;
            beforeGift = null;
            giftResult = null;
            soupReceipt = null;
            tokenReceipt = default;
            score = null;
            announcements.Clear();
            if (e != null) lastResult = null;
        }
        if (e == null)
        {
            if (InTransit)
                return new { phase="DesertFestival", status=TripStatus(), returned=false,
                    run=TripView(floor-120), health=me.health, actions=Buttons(choices) };
            if (Game1.currentLocation?.NameOrUniqueName == "SkullCave" && !Game1.eventUp &&
                CavernOpen(me)) return Entrance(me,choices);
            if (exitReport != null)
            {
                if (Game1.currentLocation?.NameOrUniqueName == "SkullCave" && !Game1.eventUp)
                    return Entrance(me,choices,open:false);
                if (Game1.currentLocation != null && Game1.currentLocation != mine) exitReport = null;
            }
            if (OpenDay() is string day) return DayVisit(day, me, choices);
            return lastResult == null ? null : new { phase = "left", status = "已离场，上次读数为" + lastStatus,
                lastResult, actions = Buttons(choices) };
        }
        if (!e.isFestival) return null;
        string key = $"{me.UniqueMultiplayerID}:{RuntimeHelpers.GetHashCode(e)}:";
        bool free = e.playerControlSequence && me.CanMove && !me.UsingTool && !Game1.dialogueUp &&
            Game1.activeClickableMenu == null && !Game1.IsFading();
        if (e.isSpecificFestival("fall16")) return Fair(me, e, key, free, choices);
        string festival = e.isSpecificFestival("spring24") ? "花舞节" : e.isSpecificFestival("winter8") ? "冰雪节" :
            e.isSpecificFestival("spring13") ? "复活节" : e.isSpecificFestival("summer11") ? "夏威夷宴会" :
            e.isSpecificFestival("summer28") ? "月光水母起舞" : e.isSpecificFestival("fall27") ? "万灵节" :
            e.isSpecificFestival("winter25") ? "冬日星盛宴" : null;
        if (festival == null) return null;
        // 上游离场会等待其他玩家，不能让整队都排在同一把控制器锁后面。
        bool contest = e.playerControlSequenceID is "eggHunt" or "iceFishing";
        if (!Busy && free && !contest && e.festivalTimer <= 0 &&
            me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null)
            Leave(choices, me, e, key + e.playerControlSequenceID, festival);
        if (e.isSpecificFestival("spring24")) return Dance(me, e, key, free, choices);
        if (e.isSpecificFestival("winter8")) return Ice(me, e, key, free, choices);
        if (e.isSpecificFestival("summer11") || e.isSpecificFestival("summer28") ||
            e.isSpecificFestival("fall27") || e.isSpecificFestival("winter25"))
            return Gathering(me, e, festival, key + e.playerControlSequenceID + ":", choices);
        if (e.playerControlSequenceID == "eggHunt")
        {
            int remainingMs = Math.Max(0, e.festivalTimer);
            if (!Busy && free && remainingMs>0 && Free(me) && me.currentLocation==Game1.currentLocation &&
                Game1.currentLocation!=null && e.festivalProps?.Count>0)
                for (int i=1;i<=12;i++)
                {
                    int max=i;
                    choices.Add(new("festival.eggs",$"本席最多找 {max} 枚蛋",
                        key+$"hunt:{me.festivalScore}:{max}",()=>{
                            hunt=Game1.currentLocation;
                            hunter=me;
                            collected=0;
                            initialScore=me.festivalScore;
                            limit=max;
                            Result=("started","hunting",0);
                            return $"正在寻蛋，最多 {max} 枚，F7 停止";
                        },Max:max));
                }
            return new { status = $"复活节 · 寻蛋剩 {(remainingMs + 999) / 1000} 秒，本席 {me.festivalScore} 枚",
                phase = "eggHunt", remainingMs, score = me.festivalScore, actions = Buttons(choices) };
        }
        var advice=e.playerControlSequenceID=="eggFestival" ? AskMayor(me,e,key,choices) : "";
        return new { status = festival+advice, phase = e.playerControlSequenceID, actions = Buttons(choices) };
    }

    private void Leave(List<Choice> choices, Farmer me, Event e, string key, string title) =>
        choices.Add(new("festival.leave", $"准备离开{title}（全员准备后离场）", key,
            () => {
                bool requested=e.TryStartEndFestivalDialogue(me);
                Result=requested ? ("submitted","leave_requested",0) : ("blocked","leave_rejected",0);
                return requested ? "已请求离场，请核对游戏与队友状态" : "未进入离场流程";
            }));

    private static object Dance(Farmer me, Event e, string key, bool free, List<Choice> choices)
    {
        string partner = me.dancePartner.Value?.Name;
        var incoming = me.team.GetIncomingProposal();
        var outgoing = me.team.GetOutgoingProposal();
        string status = "花舞节 · 和想邀请的玩家相邻，双方分别在游戏中决定";
        string phase = "dance";
        if (partner != null) { phase = "paired"; status = $"花舞节 · 舞伴为 {partner}"; }
        else if (incoming != null || outgoing != null)
        {
            var p = incoming ?? outgoing;
            phase = incoming != null ? "incoming" : "outgoing";
            status = p.proposalType.Value != ProposalType.Dance || p.canceled.Value ||
                p.response.Value != ProposalResponse.None ? "请先在游戏中核对已有提议" :
                incoming != null ? $"收到 {p.sender.Value?.Name} 的邀舞，请 {me.Name} 亲自答复" :
                $"已邀请 {p.receiver.Value?.Name} 共舞，等待对方答复";
        }
        else if (Game1.activeClickableMenu is DialogueBox { isQuestion: true })
            status = "花舞节 · 请当事人在游戏中选择";
        else if (free && Game1.IsMultiplayer && e.playerControlSequenceID == "flowerFestival")
        {
            var here = Game1.currentLocation;
            var a = me.TilePoint;
            foreach (var other in here.farmers)
            {
                var b = other.TilePoint;
                if (me.UniqueMultiplayerID == other.UniqueMultiplayerID || other.currentLocation != here ||
                    !other.isActive() || other.hidden.Value || other.dancePartner.Value != null ||
                    Math.Max(Math.Abs(a.X - b.X), Math.Abs(a.Y - b.Y)) != 1) continue;
                choices.Add(new("festival.dance", $"询问 {me.Name} 是否邀请 {other.Name} 共舞",
                    key + $"{other.UniqueMultiplayerID}:{RuntimeHelpers.GetHashCode(other)}", () =>
                        other.checkAction(me, here) && Game1.activeClickableMenu is DialogueBox { isQuestion: true }
                        ? $"已打开邀舞询问，请 {me.Name} 亲自选择" : "未确认打开询问，请查看游戏"));
            }
        }
        if (e.playerControlSequenceID == "flowerFestival")
            status += AskMayor(me,e,key,choices);
        return new { status, phase, partner, actions = Buttons(choices) };
    }

    private object Fair(Farmer me, Event e, string key, bool free, List<Choice> choices)
    {
        var team = me.team;
        var items = team.grangeDisplay;
        int count = 0, empty = -1;
        var display = new List<object>();
        for (int i = 0; i < items.Count; i++)
        {
            if (items[i] != null) count++;
            else if (empty < 0) empty = i;
            display.Add(Describe(items[i], i));
        }
        // 领完星星币后游戏会将 grangeScore 置为 -100，保留本次实际读到的评审分。
        bool judging = !e.grangeJudged && e.grangeScore != -1000;
        bool settled = e.grangeJudged && e.grangeScore == -100;
        if (e.grangeJudged && (e.grangeScore > -100 || e.grangeScore == -666)) score = e.grangeScore;
        string result = score == -666 ? "特殊展品判定" : score.HasValue ? $"评审 {score} 分" :
            settled ? "已结算，未读到分数" : judging ? "镇长评审中" : "等待评审";
        int tokens = me.festivalScore;
        lastStatus = $"展览会 · {result}，星星币 {tokens}，展台 {count} 件";
        lastResult = new { score, settled, tokens, display };
        string status = lastStatus;
        if (count > 0) status += "，离场前请取清";
        var menu = Game1.activeClickableMenu as StorageContainer;
        if (!judging && e.playerControlSequence && e.playerControlSequenceID == "fair" && !Game1.IsFading())
        {
            if (menu != null)
                status += "\n" + DisplayMenu(me, menu, e.grangeJudged ? -1 : empty, key, choices);
            else if (team.grangeMutex.IsLocked()) status += "\n展台使用中，请稍候";
            else if (free)
            {
                var spot = me.TilePoint;
                for (int x = spot.X - 1; x <= spot.X + 1 && choices.Count == 0; x++)
                for (int y = spot.Y - 1; y <= spot.Y + 1 && choices.Count == 0; y++)
                {
                    // 与原生 Event.checkAction 的玩家展位匹配，申请锁仍由游戏负责。
                    if (Game1.currentLocation.getTileIndexAt(x, y, "Buildings", "untitled tile sheet") is < 349 or > 351) continue;
                    var tile = new xTile.Dimensions.Location(x, y);
                    choices.Add(new("festival.open", $"打开共享展台 ({x}, {y})", key + $"{x}:{y}", () =>
                        e.checkAction(tile, Game1.viewport, me) ? "已请求展台，请等菜单和展台锁就绪" : "未打开展台"));
                }
                if (count == 0)
                    Leave(choices, me, e, key + $"{e.grangeJudged}:{settled}:{tokens}", "展览会");
                status += e.grangeJudged ? settled ? "" : "\n请和镇长交谈核对星星币" :
                    "\n靠近展台摆放物品，再由房主和镇长交谈开始评审";
            }
            if (FairStalls(me,e,key,choices) is string stall) status += "\n" + stall;
        }
        return new { status, phase = "fair", count, display, held = Describe(menu?.heldItem, -1), judging,
            judged = e.grangeJudged, score, settled, tokens, actions = Buttons(choices) };
    }

    private static object Describe(Item i, int slot) => i == null ? null :
        new { slot, id = i.QualifiedItemId, name = i.DisplayName, quality = i.Quality, count = i.Stack };

    private static string DisplayMenu(Farmer me, StorageContainer menu, int empty, string key, List<Choice> choices)
    {
        var items = me.team.grangeDisplay;
        var bag = me.Items;
        var slots = menu.ItemsToGrabMenu;
        if (!me.team.grangeMutex.IsLockHeld() || menu.GetChildMenu() != null || items.Count != 9 ||
            slots?.actualInventory?.Count != 9 || menu.inventory?.actualInventory != bag ||
            menu.inventory.highlightMethod != Utility.highlightSmallObjects)
            return "未确认本席持有展台锁或原生菜单";
        for (int i = 0; i < items.Count; i++)
            if (!ReferenceEquals(slots.actualInventory[i], items[i])) return "展台正在同步，请稍候";
        if (menu.heldItem != null || Game1.oldKBState.IsKeyDown(Keys.LeftShift) || Game1.oldKBState.IsKeyDown(Keys.RightShift))
            return "请放回手持物并松开 Shift";

        key += RuntimeHelpers.GetHashCode(menu) + ":";
        int size = Math.Min(Math.Min(bag.Count, me.MaxItems), menu.inventory.inventory.Count);
        void Offer(bool put, int pack, int stand)
        {
            var obj = put ? bag[pack] : items[stand];
            if (obj == null || obj.Stack <= 0 || obj.IsRecipe || !menu.inventory.highlightMethod(obj)) return;
            int before = bag[pack]?.Stack ?? 0;
            string from = $"背包 {pack + 1}", to = $"展台 {stand + 1}";
            choices.Add(new(put ? "festival.put" : "festival.take",
                $"{(put ? from : to)} → {(put ? to : from)} · {obj.DisplayName} ×1（品质 {obj.Quality}）",
                key + $"{pack}:{stand}:{RuntimeHelpers.GetHashCode(obj)}:{obj.QualifiedItemId}:{obj.Quality}:{before}",
                () => Transfer(menu, pack, stand, put, obj, before)));
        }
        int space = -1;
        for (int i = 0; i < size; i++)
        {
            if (bag[i] == null && space < 0) space = i;
            if (empty >= 0 && bag[i] != null) Offer(true, i, empty);
        }
        bool full = false;
        for (int i = 0; i < items.Count; i++)
        {
            if (items[i] is not { Stack: 1 } item) continue;
            int pack = space;
            for (int j = 0; j < size; j++)
                if (bag[j] is Item stack && stack.canStackWith(item) && stack.Stack < stack.maximumStackSize())
                { pack = j; break; }
            if (pack >= 0) Offer(false, pack, i);
            else full = true;
        }
        if (menu.readyToClose())
            choices.Add(new("festival.close", "关上展台（展品仍留在展台）", key, () =>
            {
                var p = menu.okButton.bounds.Center;
                menu.receiveLeftClick(p.X, p.Y);
                return Game1.activeClickableMenu == null ? "已关上展台" : "请检查展台菜单";
            }));
        return full ? "背包空间不足，部分展品暂时无法取回" : "每次移动一件，取回时优先合并同类物品";
    }

    private static string Transfer(StorageContainer menu, int pack, int stand, bool put, Item obj, int before)
    {
        var me = Game1.player;
        var bag = menu.inventory;
        var display = menu.ItemsToGrabMenu;
        if (stand >= display.inventory.Count) return "菜单格数有变，请刷新";
        var b = bag.inventory[pack].bounds.Center;
        var d = display.inventory[stand].bounds.Center;
        if (bag.getInventoryPositionOfClick(b.X, b.Y) != pack || display.getInventoryPositionOfClick(d.X, d.Y) != stand ||
            bag.getInventoryPositionOfClick(d.X, d.Y) >= 0 || display.getInventoryPositionOfClick(b.X, b.Y) >= 0)
            return "菜单格子已变化，请重新确认";
        var src = put ? b : d;
        var dst = put ? d : b;
        string id = obj.QualifiedItemId;
        int quality = obj.Quality;
        bool Match(Item i) => i?.QualifiedItemId == id && i.Quality == quality;
        const string check = "结果未确认，请核对手持物、背包和展台，暂勿重试";
        if (put && before > 1) menu.receiveRightClick(src.X, src.Y);
        else menu.receiveLeftClick(src.X, src.Y);
        if (menu != Game1.activeClickableMenu || !me.team.grangeMutex.IsLockHeld() ||
            !Match(menu.heldItem) || menu.heldItem.Stack != 1) return check;
        menu.receiveLeftClick(dst.X, dst.Y);
        var shown = me.team.grangeDisplay[stand];
        var stored = me.Items[pack];
        if (menu.heldItem != null || !ReferenceEquals(shown, display.actualInventory[stand]) ||
            (put ? !Match(shown) || shown.Stack != 1 : shown != null) ||
            (stored != null && !Match(stored)) || (stored?.Stack ?? 0) != before + (put ? -1 : 1)) return check;
        return $"{(put ? "已摆放" : "已取回")} {obj.DisplayName} ×1，背包第 {pack + 1} 格现有 {stored?.Stack ?? 0} 件";
    }

    private static bool Fishing(Event e) => e.playerControlSequence && e.playerControlSequenceID == "iceFishing" && e.festivalTimer > 0;

    // 以角色为中心按步数由近到远找比赛场地的可钓格，不沿用日常地图坐标。
    private static (int x, int y)? NearestHole(GameLocation map, int x, int y)
    {
        for (int distance = 1; distance <= 12; distance++)
        for (int dx = -distance; dx <= distance; dx++)
        {
            int dy = distance - Math.Abs(dx);
            if (map.isTileOnMap(x + dx, y - dy) && map.isTileFishable(x + dx, y - dy)) return (x + dx, y - dy);
            if (dy > 0 && map.isTileOnMap(x + dx, y + dy) && map.isTileFishable(x + dx, y + dy)) return (x + dx, y + dy);
        }
        return null;
    }

    private static (int x, int y, bool valid) Landing(Farmer me, bool pond)
    {
        // 1.6.15 的最短抛竿从站立像素算起，水平会少 8 像素。仅预检，不写入浮标位置。
        var origin = me.StandingPixel;
        int x = (origin.X + (me.FacingDirection switch { 1 => 120, 3 => -120, _ => 0 })) / 64;
        int y = (origin.Y + (me.FacingDirection switch { 0 => -128, 2 => 128, _ => 0 })) / 64;
        var map = Game1.currentLocation;
        return (x, y, pond && map.isTileOnMap(x, y) && map.isTileFishable(x, y));
    }

    // 1.6.15 的 iceFishingWinner 先记录并列第一的玩家，再判定是否达到 5 条。奖品由游戏自己发放。
    private static readonly FieldInfo festivalWinners = typeof(Event).GetField("festivalWinners",
        BindingFlags.Instance | BindingFlags.NonPublic);

    private object Ice(Farmer me, Event e, string key, bool free, List<Choice> choices)
    {
        bool active = Fishing(e);
        if (active || score.HasValue && me.festivalScore > score.Value) score = me.festivalScore;
        bool? won = !active && score.HasValue && festivalWinners?.GetValue(e) is HashSet<long> { Count: > 0 } winners
            ? score >= 5 && winners.Contains(me.UniqueMultiplayerID) : null;
        if (!active && score.HasValue && Game1.activeClickableMenu is DialogueBox { isQuestion: false } box &&
            box.characterDialogue?.speaker?.Name == "Lewis")
        {
            string line = box.getCurrentString();
            if (!string.IsNullOrWhiteSpace(line) && !announcements.Contains(line)) announcements.Add(line);
        }
        string announcement = announcements.Count > 0 ? string.Join("\n", announcements) : null;
        var pole = me.TemporaryItem as FishingRod;
        var gauge = Game1.activeClickableMenu as BobberBar;
        int remaining = Math.Max(0, e.festivalTimer);
        string phase = active ? "iceFishing" : score.HasValue ? "finished" : "waiting";
        var p = me.TilePoint;
        var map = Game1.currentLocation;
        string facing = me.FacingDirection switch { 0 => "上", 1 => "右", 2 => "下", _ => "左" };
        bool pond = active && map.canFishHere();
        var (x, y, valid) = Landing(me, pond);
        var hole = pond ? NearestHole(map, p.X, p.Y) : null;
        bool canCast = valid && free && !Busy && !me.isMoving() && me.Stamina > 1 && pole != null &&
            pole == me.CurrentTool && !pole.inUse();
        string state = gauge != null ? "控竿" : pole?.isNibbling == true ? "咬钩" :
            pole?.isFishing == true ? "等鱼" : me.UsingTool ? "用竿中" : canCast ? "可短抛" : "暂不可抛竿";
        lastStatus = active ? $"冰钓 · 尚余 {(remaining + 999) / 1000} 秒，本席 {score} 条，{state}" :
            score.HasValue ? $"冰钓计时结束 · 本席 {score} 条，请核对颁奖对话" : "冰雪节 · 等待冰钓比赛开始";
        lastResult = new { score, announcement, won };
        if (won.HasValue) lastStatus += won.Value ? "，本席获胜" : "，本席未获胜";
        if (announcement != null) lastStatus += "\n" + announcement;
        string status = lastStatus;
        if (active)
            status += $"\n当前 ({p.X}, {p.Y}) 朝{facing}，短抛落点 ({x}, {y})" + (valid ? " 可钓" :
                hole is { } h ? $" 不可钓，最近冰洞 ({h.x}, {h.y})，请相距两格并正对它" : "，12 步内未发现可钓冰洞");
        if (active) OfferRod(me, pole, key + score + ":", canCast, x, y, choices);
        else if (!score.HasValue && e.playerControlSequenceID == "iceFestival")
            status += AskMayor(me,e,key,choices);
        else if (score.HasValue && !Busy && !me.UsingTool && !Game1.IsFading() && !Game1.IsChatting &&
            Game1.textEntry == null && map.afterQuestion == null &&
            me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null)
        {
            if (Game1.activeClickableMenu is DialogueBox line && line.characterDialogue?.speaker?.Name == "Lewis")
                OfferPage(line,key,choices);
            // AwardFestivalPrize 只在首胜时给当前事件绑定一个必领奖菜单，往后由游戏直接发奖券。
            if (won == true && me.mailReceived.Contains("Ice Festival") &&
                Game1.activeClickableMenu is ItemGrabMenu {source:0,essential:true} menu &&
                menu.context == e && menu.inventory?.actualInventory == me.Items)
                status += "\n冰钓领奖" + IcePrizes(menu, key, choices);
        }
        return new { status, phase, remainingMs = remaining, score, announcement, won, busy = Busy,
            position = new { x = p.X, y = p.Y, facing }, landing = new { x, y, valid }, canCast,
            nearestHole = hole is { } tile ? new { tile.x, tile.y } : null,
            progress = gauge?.distanceFromCatching, actions = Buttons(choices) };
    }

    private static string IcePrizes(ItemGrabMenu menu, string key, List<Choice> choices)
    {
        var grid = menu.ItemsToGrabMenu;
        if (grid?.actualInventory == null) return "，请在游戏里核对奖品";
        foreach (var item in grid.actualInventory)
            if (item != null) return PrizeSlots(menu, key, true, choices);

        // 只让原版 OK 处理收尾。直接关菜单会错过冰钓颁奖的下一段剧情。
        const string check = "，奖品栏已空，请在游戏里核对后点确定";
        if (menu.GetType() != typeof(ItemGrabMenu) || menu.GetChildMenu() != null || menu.heldItem != null ||
            menu.shippingBin || menu.reverseGrab || !menu.showReceivingMenu || menu.destroyItemOnClick ||
            menu.behaviorFunction != null || menu.behaviorOnItemGrab != null || !Booths.CanMoveInput() ||
            !menu.readyToClose() || menu.okButton is not { visible:true } ok) return check;
        var p = ok.bounds.Center;
        if (!ok.containsPoint(p.X,p.Y) || grid.getInventoryPositionOfClick(p.X,p.Y) >= 0 ||
            menu.inventory.getInventoryPositionOfClick(p.X,p.Y) >= 0) return check;
        choices.Add(new("festival.finishPrize", "确认冰钓奖品已领完，点确定继续剧情",
            key + $"{RuntimeHelpers.GetHashCode(menu)}:{RuntimeHelpers.GetHashCode(ok)}:{p.X}:{p.Y}", () =>
            {
                menu.receiveLeftClick(p.X, p.Y);
                return Game1.activeClickableMenu == menu ? "请核对冰钓领奖菜单" : "已点确定，请核对后续剧情";
            }));
        return "，奖品栏已空，确认后继续剧情";
    }

    private GameLocation water;
    private string fishingDay;
    private string collection;

    private static string CatchKey(FishingRod pole) => pole.fishCaught && pole.whichFish != null
        ? $"{pole.whichFish.QualifiedItemId}:{pole.fishQuality}:{pole.numberOfFishCaught}" : null;

    private void OfferRod(Farmer me, FishingRod pole, string key, bool canCast, int x, int y,
        List<Choice> choices, string day = null)
    {
        if (Busy || pole == null || pole != me.CurrentTool || !Booths.CanMoveInput()) return;
        var gauge = Game1.activeClickableMenu as BobberBar;
        var p = me.TilePoint;
        key += $"{RuntimeHelpers.GetHashCode(pole)}:{p.X}:{p.Y}:{me.FacingDirection}:{x}:{y}";
        void Start()
        {
            rod = pole;
            bar = gauge;
            water = Game1.currentLocation;
            fishingDay = day;
        }
        string cost = day == null ? "" : "，会消耗体力及所装鱼饵或钓具耐久";
        if (day != null && me.UsingTool && Game1.activeClickableMenu == null && CatchKey(pole) is string fish)
            choices.Add(new("festival.collect", $"收取本竿渔获 {pole.whichFish.GetParsedData()?.DisplayName ?? pole.whichFish.QualifiedItemId} ×{Math.Max(1,pole.numberOfFishCaught)}，以背包为准",
                key + ":" + fish, () =>
                {
                    Start();
                    collection = fish;
                    return "已请求收取本竿渔获，请核对背包和奖励菜单";
                }));
        else if (canCast)
            choices.Add(new("festival.cast", $"向 ({x}, {y}) 短抛一次、提竿并协助控竿（最多 35 秒{cost}）", key, () =>
            {
                if (current != null && !current.canPlayerUseTool()) return "现在不能抛竿";
                me.BeginUsingTool();
                Start();
                return "已请求短抛一次，鱼获以游戏结算为准";
            }));
        else if (me.UsingTool && (gauge is { fadeOut: false, handledFishResult: false } ||
            (Game1.activeClickableMenu == null && pole.isFishing && !pole.hit && !pole.pullingOutOfWater)))
            choices.Add(new("festival.reel", $"协助本竿提钩和控竿（最多 35 秒{cost}）", key, () =>
            {
                Start();
                return "只协助当前一竿";
            }));
    }

    private void EndHunt(string phase,string reason)
    {
        hunt=null;
        hunter=null;
        route=null;
        Result=(phase,reason,collected);
    }

    private bool HasEgg(Point p)
    {
        if (!hunt.isTileOnMap(p.X,p.Y) || hunt.getObjectAtTile(p.X,p.Y)!=null) return false;
        foreach (var prop in current.festivalProps)
            if (prop.isColliding(new Rectangle(p.X*64,p.Y*64,64,64))) return true;
        return false;
    }

    private void Hunt(Farmer me)
    {
        if (me!=hunter || me.currentLocation!=hunt || Game1.currentLocation!=hunt ||
            Game1.CurrentEvent!=current || !current.isSpecificFestival("spring13") ||
            !current.playerControlSequence || current.playerControlSequenceID!="eggHunt" ||
            current.festivalTimer<=0 || !me.CanMove || me.UsingTool || Game1.currentMinigame!=null ||
            Game1.activeClickableMenu!=null || Game1.dialogueUp || Game1.IsChatting || Game1.textEntry!=null ||
            !Booths.CanMoveInput() || me.festivalScore!=initialScore+collected)
        { EndHunt("blocked","changed"); return; }
        if (route!=null && !HasEgg(egg)) route=null;
        if (route==null && !FindRoute(me,p=>{
            foreach(var step in steps)
                if (HasEgg(p+step)) { egg=p+step;return true; }
            return false;
        },48)) { EndHunt("blocked","no_route");return; }
        if (MoveAlongRoute(me)!=null) { EndHunt("blocked","movement");return; }
        if (route.Count>0 || me.isMoving()) return;
        route=null;
        if (StepsBetween(me.TilePoint,egg)!=1 || !HasEgg(egg)) return;
        int before=me.festivalScore;
        current.checkAction(new xTile.Dimensions.Location(egg.X,egg.Y),Game1.viewport,me);
        if (me.festivalScore!=before+1 || HasEgg(egg)) { EndHunt("unknown","unverified_egg");return; }
        if (++collected==limit) EndHunt("completed","egg_limit");
    }

    public void Tick()
    {
        var me = Game1.player;
        if (hunt!=null) { Hunt(me); return; }
        if (digging) { MineTick(me); return; }
        if (route != null) { Walk(me); return; }
        if (!Busy || Game1.CurrentEvent != current || Game1.currentLocation != water || Game1.currentMinigame != null ||
            !me.UsingTool || me.CurrentTool != rod || !Booths.CanMoveInput() ||
            (fishingDay == null ? current == null || !Fishing(current) || me.TemporaryItem != rod :
                me.TemporaryItem != null || OpenDay() != fishingDay || !CanFish(water)))
        { Stop(); return; }
        if (collection != null)
        {
            if (Game1.activeClickableMenu == null && CatchKey(rod) == collection) Booths.HoldLeft();
            Stop();
            return;
        }
        if (Game1.activeClickableMenu is BobberBar gauge)
        {
            bar ??= gauge;
            if (bar != gauge || !Booths.PressBar(gauge)) Stop();
            return;
        }
        if (bar != null || Game1.activeClickableMenu != null || rod.pullingOutOfWater || rod.fishCaught)
        { Stop(); return; }
        if (!hooked && rod.isFishing && rod.isNibbling && !rod.hit && !rod.isReeling)
        {
            hooked = true;
            // 与使用中的工具再次收到使用键相同，只让原生鱼竿决定提竿结果。
            var point = me.GetToolLocation();
            rod.DoFunction(Game1.currentLocation, (int)point.X, (int)point.Y, 1, me);
        }
    }

    public void Stop()
    {
        if (hunt!=null) EndHunt("cancelled","stopped");
        digging = false;
        trip = null;
        miningPick = null;
        stone = null;
        route = null;
        maze = null;
        targetChest = null;
        rod = null;
        bar = null;
        hooked = false;
        water = null;
        fishingDay = null;
        collection = null;
    }
}
