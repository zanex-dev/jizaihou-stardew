using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Objects;

namespace StardewBridge;

internal sealed partial class Festivals
{
    private string openedReward;
    private int rewardBefore;
    private Dictionary<string,int> beforeGift;
    private string giftResult;
    private DialogueBox soupReceipt;

    private static string AskMayor(Farmer me, Event e, string key, List<Choice> choices)
    {
        if (!Context.IsMainPlayer || !e.playerControlSequence || e.festivalTimer > 0 ||
            me.team.GetIncomingProposal() != null || me.team.GetOutgoingProposal() != null ||
            Game1.currentLocation.afterQuestion != null || e.getActorByName("Lewis", true) is not { } mayor) return "";
        var tile = mayor.TilePoint;
        key += $"{e.playerControlSequenceID}:{tile.X}:{tile.Y}:";
        if (Game1.activeClickableMenu is DialogueBox box && box.characterDialogue?.speaker?.Name == "Lewis")
            OfferPage(box,key,choices);
        if (Free(me) && Math.Max(Math.Abs(me.TilePoint.X - tile.X), Math.Abs(me.TilePoint.Y - tile.Y)) == 1)
            choices.Add(new("festival.mayor", $"与镇长交谈，由房主在游戏里确认开场 ({tile.X}, {tile.Y})", key, () =>
            {
                e.checkAction(new xTile.Dimensions.Location(tile.X, tile.Y), Game1.viewport, me);
                return "已与镇长互动，请核对对话或选项";
            }));
        return $"\n请等大家准备好再找镇长 ({tile.X}, {tile.Y})，由房主在游戏里确认开场";
    }

    // 仅继续显示完整的角色对白或指定节庆提示，下一页需要重新确认。
    private static string OfferPage(DialogueBox box, string key, List<Choice> choices, string notice = null)
    {
        if (!Game1.dialogueUp || Game1.IsFading() || Game1.IsChatting || Game1.textEntry != null ||
            box.GetType() != typeof(DialogueBox) || box.GetChildMenu() != null || box.isQuestion ||
            box.responses?.Length > 0 || box.transitioning || box.safetyTimer > 0) return null;
        var name = box.characterDialogue?.speaker?.Name;
        if (notice != null ? box.characterDialogue != null : name == null) return null;
        var line = box.getCurrentString();
        if (string.IsNullOrEmpty(line) || box.characterIndexInDialogue < line.Length - 1) return null;
        choices.Add(new("festival.next", notice ?? $"继续 {name} 的这一页对话",
            key + $"{RuntimeHelpers.GetHashCode(box)}:{RuntimeHelpers.GetHashCode(box.characterDialogue)}:{name}:{line}", () =>
            {
                box.receiveLeftClick(box.x + box.width / 2, box.y + box.height / 2);
                return "已点击一次对话，请核对下一页或选项";
            }));
        return line;
    }

    private static Dictionary<string,int> BagCounts(Farmer me)
    {
        var totals = new Dictionary<string,int>();
        foreach (var item in me.Items)
            if (item != null) totals[item.QualifiedItemId] = totals.GetValueOrDefault(item.QualifiedItemId) + item.Stack;
        return totals;
    }

    // 收礼切场后游戏会清空 playerControlSequenceID。只在当前收礼剧情内比较背包，避免提前透露送礼人。
    private string WinterGift(Farmer me, Event e, string key, List<Choice> choices)
    {
        if (e.doingSecretSanta && giftResult == null)
        {
            var totals = BagCounts(me);
            beforeGift ??= totals;
            string result = null;
            foreach (var item in me.Items)
            {
                if (item == null) continue;
                string id = item.QualifiedItemId;
                int added = totals[id] - beforeGift.GetValueOrDefault(id);
                if (added <= 0) continue;
                totals[id] = beforeGift.GetValueOrDefault(id);
                result = result == null ? $"收礼时背包增加 {item.DisplayName} ×{added}" : "多项物品发生变化，请核对背包";
            }
            giftResult = result;
        }
        if (e.playerControlSequenceID == "christmas2") return giftResult ?? "收礼剧情已结束，请核对背包";
        if (e.doingSecretSanta && !Busy && e.secretSantaRecipient == null && Game1.currentLocation.afterQuestion == null &&
            me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null &&
            Game1.activeClickableMenu is DialogueBox {characterDialogue:null} notice)
            OfferPage(notice,key,choices,"读完本次收礼提示，继续剧情");
        return giftResult ?? (e.doingSecretSanta ? "收礼剧情进行中，请等对白显示完整" : "已送礼，继续对白后进入收礼剧情");
    }

    private object Gathering(Farmer me, Event e, string title, string key, List<Choice> choices)
    {
        string phase = e.playerControlSequenceID;
        bool active = e.playerControlSequence && !Game1.IsFading() && e.festivalTimer <= 0 &&
            me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null;
        bool free = !Busy && active && Free(me);
        var map = Game1.currentLocation;
        var p = me.TilePoint;
        string status = title;
        if (!Busy && Game1.activeClickableMenu is DialogueBox dialogue && map.afterQuestion == null &&
            me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null &&
            dialogue.characterDialogue?.speaker?.Name is string speaker &&
            (e.isSpecificFestival("winter25") || e.isSpecificFestival("summer11") ||
                e.isSpecificFestival("summer28") && speaker == "Lewis" && Context.IsMainPlayer) &&
            e.getActorByName(speaker, true) != null)
            OfferPage(dialogue, key, choices);
        bool Near(int x, int y) => Math.Max(Math.Abs(x - p.X), Math.Abs(y - p.Y)) == 1;
        void Interact(string action, string label, int x, int y, string target = "")
        {
            if (!free || !Near(x, y)) return;
            choices.Add(new("festival." + action, $"{label} ({x}, {y})", key + $"{x}:{y}:{target}", () =>
            {
                e.checkAction(new xTile.Dimensions.Location(x, y), Game1.viewport, me);
                return "已互动，请核对游戏中的对话或菜单";
            }));
        }
        if (e.isSpecificFestival("fall27") && phase == "halloween")
        {
            // 原版奇偶年迷宫布局不同，坐标和箱内物品必须同时吻合。
            var (x, y, reward) = Game1.year % 2 == 0 ? (63,16,"(O)PrizeTicket") : (33,13,"(O)373");
            if (map.isTileOnMap(x, y) && map.getObjectAtTile(x, y) is Chest chest && !chest.playerChest.Value &&
                chest.Items.Count == 1 && chest.Items[0] is { Stack:1 } prize && prize.QualifiedItemId == reward)
            {
                status += $" · 迷宫宝箱 ({x}, {y})，{prize.DisplayName}。当前 ({p.X}, {p.Y})";
                if (route != null) status += $"，还剩 {route.Count} 格，按 F7 停止";
                else if (me.freeSpotsInInventory() < 1) status += "，先腾出背包格";
                else if (chest.frameCounter.Value < 0)
                {
                    string target = $"{RuntimeHelpers.GetHashCode(chest)}:{reward}";
                    if (Near(x, y) && free)
                        choices.Add(new("festival.chest", $"打开迷宫宝箱 · {prize.DisplayName}", key + target, () =>
                        {
                            openedReward = reward;
                            rewardBefore = me.Items.CountId(reward.Substring(3));
                            e.checkAction(new xTile.Dimensions.Location(x, y), Game1.viewport, me);
                            return "已尝试开箱，等待游戏发放奖励";
                        }));
                    else if (free) choices.Add(new("festival.walk", $"走到迷宫宝箱旁 ({x}, {y})，最多 90 秒，另行确认开箱",
                        key + $"{target}:{p.X}:{p.Y}", () => StartWalk(me, chest, new(x,y))));
                    if (walkStatus != null) status += "\n" + walkStatus;
                }
            }
            else if (openedReward == reward)
            {
                int received = me.Items.CountId(reward.Substring(3)) - rewardBefore;
                status += received == 1 ? $" · 背包已增加{(reward == "(O)373" ? "金南瓜" : "奖券")} ×1" :
                    " · 等待确认宝箱奖励，请核对背包";
            }
            else status += " · 未找到匹配的迷宫宝箱，请核对现场和背包";
        }
        if (e.isSpecificFestival("summer28") && phase == "jellies")
        {
            var present = new List<string>();
            var away = new List<string>();
            foreach (var farmer in Game1.getOnlineFarmers())
                if (farmer.isActive()) (farmer.currentLocation == map ? present : away).Add(farmer.Name);
            status += " · 同场 " + string.Join("、", present);
            if (away.Count != 0) status += "，其他地点 " + string.Join("、", away);
            status += "\n请房主等大家准备好再与镇长确认观赏";
            if (Context.IsMainPlayer && e.getActorByName("Lewis") is { } mayor)
                Interact("mayor", "与镇长交谈，由房主在游戏里确认", mayor.TilePoint.X, mayor.TilePoint.Y);
        }
        if (Game1.activeClickableMenu != soupReceipt) soupReceipt = null;
        if (e.isSpecificFestival("summer11") && phase == "luau" && e.playerControlSequence)
        {
            status += e.specialEventVariable2 ? " · 本席已投料" : " · 靠近汤锅，确认后投入一件食材";
            if (e.specialEventVariable2 && active && soupReceipt != null && map.afterQuestion == null)
                OfferPage(soupReceipt,key,choices,"读完本次投料提示");
            if (e.specialEventVariable2 && Context.IsMainPlayer && e.getActorByName("Lewis", true) is { } mayor)
            {
                var tile = mayor.TilePoint;
                status += $"，请等大家准备好再找镇长 ({tile.X}, {tile.Y})";
                Interact("mayor", "与镇长交谈，由房主在游戏里确认品汤", tile.X, tile.Y);
            }
            if (!e.specialEventVariable2 && active)
            {
                if (free)
                    for (int x = p.X - 1; x <= p.X + 1; x++)
                    for (int y = p.Y - 1; y <= p.Y + 1; y++)
                        if (Near(x, y) && map.isTileOnMap(x, y) &&
                            map.doesTileHaveProperty(x, y, "Action", "Buildings") == "LuauSoup")
                        {
                            Interact("pot", "查看汤锅食材", x, y);
                            return new { status, phase, actions=Buttons(choices) };
                        }
                if (Game1.activeClickableMenu is ItemGrabMenu menu)
                    status += "\n" + OfferItem(me, e, menu, key, null, choices);
            }
        }
        if (e.isSpecificFestival("summer11") && !e.playerControlSequence && e.specialEventVariable2)
        {
            status += " · 品汤剧情中，等对白显示完整后逐页继续";
            if (phase == "luau" && !Busy && map.afterQuestion == null &&
                me.team.GetIncomingProposal() == null && me.team.GetOutgoingProposal() == null &&
                Game1.activeClickableMenu is DialogueBox { characterDialogue:null } notice &&
                OfferPage(notice,key,choices,"读完品汤提示，继续剧情") is string text)
            {
                if (!announcements.Contains(text)) announcements.Add(text);
                string announcement = string.Join("\n", announcements);
                lastStatus = title + " · " + announcement;
                lastResult = new { phase, announcement };
                status = lastStatus;
            }
        }
        if (e.isSpecificFestival("winter25"))
        {
            var recipient = e.secretSantaRecipient;
            if (e.doingSecretSanta || phase == "christmas2" || recipient == null && phase == "christmas")
                status += " · " + WinterGift(me,e,key,choices);
            else if (phase == "christmas" && recipient != null)
            {
                status += $" · 本席送礼对象为 {recipient.displayName}";
                key += $"{recipient.Name}:{RuntimeHelpers.GetHashCode(recipient)}:";
                if (active && e.getActorByName(recipient.Name) is { } actor)
                {
                    var tile = actor.TilePoint;
                    status += $" ({tile.X}, {tile.Y})";
                    Interact("recipient", $"与 {recipient.displayName} 交谈", tile.X, tile.Y);
                    if (Game1.activeClickableMenu is DialogueBox box && map.afterQuestion == null &&
                        Question(box, "secretSanta", "Yes", "No"))
                        choices.Add(new("festival.offer", $"为 {recipient.displayName} 挑选礼物", key + RuntimeHelpers.GetHashCode(box),
                            () => Click(box, 0) ? "请核对礼物和数量" : "未打开选礼菜单"));
                    if (Game1.activeClickableMenu is ItemGrabMenu menu)
                        status += "\n" + OfferItem(me, e, menu, key, recipient, choices);
                }
            }
        }
        return new { status, phase, actions=Buttons(choices) };
    }

    private static readonly Point[] steps = { new(0,-1), new(1,0), new(0,1), new(-1,0) };
    private Stack<Point> route;
    private GameLocation maze;
    private Chest targetChest;
    private Point goal;
    private string rewardId, walkStatus;
    private int stepFrames;

    private string StartWalk(Farmer me, Chest chest, Point goalTile)
    {
        if (!FindRoute(me, p => Math.Abs(p.X - goalTile.X) + Math.Abs(p.Y - goalTile.Y) == 1))
            return walkStatus = "找不到通往宝箱的可走路线，已停下";
        maze = Game1.currentLocation;
        goal = goalTile;
        targetChest = chest;
        rewardId = chest.Items[0].QualifiedItemId;
        walkStatus = null;
        return $"已规划 {route.Count} 格，走到箱旁即停，按 F7 可中止";
    }

    // 只在确认后搜索。用玩家实际碰撞箱探路，禁止探测本身触发碰撞效果。
    private bool FindRoute(Farmer me, Func<Point,bool> destination, int radius = int.MaxValue)
    {
        var map = Game1.currentLocation;
        var start = me.TilePoint;
        var box = me.GetBoundingBox();
        var previous = new Dictionary<Point,Point> { [start] = start };
        var queue = new Queue<Point>();
        queue.Enqueue(start);
        while (queue.Count > 0 && previous.Count < 12000)
        {
            var tile = queue.Dequeue();
            if (destination(tile))
            {
                route = new();
                for (var p = tile; p != start; p = previous[p]) route.Push(p);
                stepFrames = 0;
                return true;
            }
            foreach (var step in steps)
            {
                var next = tile + step;
                if (Math.Abs(next.X - start.X) + Math.Abs(next.Y - start.Y) > radius ||
                    !map.isTileOnMap(next.X,next.Y) || !previous.TryAdd(next,tile)) continue;
                box.X = next.X * 64 + 32 - box.Width / 2;
                box.Y = next.Y * 64 + 32 - box.Height / 2;
                if (!map.isCollidingPosition(box, Game1.viewport, true, 0, false, me, false, false, false, true))
                    queue.Enqueue(next);
            }
        }
        return false;
    }

    private void Walk(Farmer me)
    {
        if (Game1.CurrentEvent != current || !current.playerControlSequence || current.playerControlSequenceID != "halloween" ||
            current.festivalTimer > 0 || Game1.currentLocation != maze || Game1.currentMinigame != null ||
            Game1.activeClickableMenu != null || Game1.IsFading() || Game1.dialogueUp || Game1.IsChatting ||
            Game1.textEntry != null || !me.CanMove || me.UsingTool || me.freeSpotsInInventory() < 1 ||
            me.team.GetIncomingProposal() != null || me.team.GetOutgoingProposal() != null ||
            maze.getObjectAtTile(goal.X, goal.Y) != targetChest || targetChest.playerChest.Value ||
            targetChest.frameCounter.Value >= 0 || targetChest.Items.Count != 1 ||
            targetChest.Items[0] is not { Stack:1 } prize || prize.QualifiedItemId != rewardId)
        { Stop(); return; }
        var tile = me.TilePoint;
        if (Math.Abs(tile.X - goal.X) + Math.Abs(tile.Y - goal.Y) == 1)
        {
            walkStatus = "已到宝箱旁，确认后开箱";
            Stop();
            return;
        }
        var error = MoveAlongRoute(me);
        if (error == null && route.Count > 0) return;
        walkStatus = error ?? "已停下，请核对宝箱位置";
        Stop();
    }

    private const string RouteBlocked = "路线受阻，已停下。请核对站位再试";

    private string MoveAlongRoute(Farmer me)
    {
        var center = me.StandingPixel;
        while (route.TryPeek(out Point next))
        {
            int dx = next.X * 64 + 32 - center.X, dy = next.Y * 64 + 32 - center.Y;
            if (Math.Abs(dx) <= 3 && Math.Abs(dy) <= 3)
            {
                route.Pop();
                stepFrames = 0;
                continue;
            }
            if (++stepFrames > 75 || Math.Max(Math.Abs(dx),Math.Abs(dy)) > 100)
                return RouteBlocked;
            int direction = Math.Abs(dx) > Math.Abs(dy) ? dx > 0 ? 1 : 3 : dy > 0 ? 2 : 0;
            return Booths.HoldMove(direction) ? null : "检测到其他输入或无法使用方向键，已停下";
        }
        return null;
    }

    private string OfferItem(Farmer me, Event e, ItemGrabMenu menu, string key, NPC recipient, List<Choice> choices)
    {
        var grid = menu.inventory;
        bool soup = recipient == null;
        if (menu.GetType() != typeof(ItemGrabMenu) || menu.context != e || menu.GetChildMenu() != null ||
            !menu.reverseGrab || menu.shippingBin || menu.showReceivingMenu || grid?.actualInventory != me.Items ||
            (soup ? menu.behaviorFunction != e.clickToAddItemToLuauSoup || grid.highlightMethod != Utility.highlightLuauSoupItems
                  : menu.behaviorFunction != e.chooseSecretSantaGift || grid.highlightMethod != Utility.highlightSantaObjects))
            return "未确认当前节庆的选物菜单";
        if (menu.heldItem != null || Game1.oldKBState.IsKeyDown(Keys.LeftShift) || Game1.oldKBState.IsKeyDown(Keys.RightShift))
            return "请放回手持物并松开 Shift";
        key += RuntimeHelpers.GetHashCode(menu) + ":";
        int size = Math.Min(Math.Min(me.Items.Count, me.MaxItems), grid.inventory.Count);
        for (int i = 0; i < size; i++)
        {
            var item = me.Items[i];
            if (item == null || item.IsRecipe || item.Stack <= 0 || !item.canBeTrashed() ||
                item.QualifiedItemId is "(O)789" or "(O)71" || !grid.highlightMethod(item)) continue;
            var point = grid.inventory[i].bounds.Center;
            if (grid.getInventoryPositionOfClick(point.X, point.Y) != i) continue;
            string id = item.QualifiedItemId, name = item.DisplayName;
            int quality = item.Quality;
            int Count()
            {
                int n = 0;
                foreach (var obj in me.Items)
                    if (obj?.QualifiedItemId == id && obj.Quality == quality) n += obj.Stack;
                return n;
            }
            int before = Count();
            string label = soup ? "投入汤锅" : $"送给 {recipient.displayName}";
            string target = $"{i}:{RuntimeHelpers.GetHashCode(item)}:{id}:{quality}:{item.Stack}:{before}";
            choices.Add(new(soup ? "festival.soup" : "festival.gift",
                $"{label} · 背包 {i+1} {name} ×1（品质 {quality}，同品质余 {before-1}）", key + target, () =>
                {
                    menu.receiveLeftClick(point.X, point.Y);
                    if (Count() != before - 1 || (soup ? !e.specialEventVariable2 : e.secretSantaRecipient != null))
                        return "未核实消耗，请先查看背包和节庆对话，勿重复提交";
                    if (soup) soupReceipt = Game1.activeClickableMenu as DialogueBox;
                    return $"{(soup ? "已投入" : "已送出")} {name} ×1，同品质余 {before-1}";
                }));
        }
        return "只取一件。请核对品质和剩余数量，预留的物品请勿选择";
    }
}
