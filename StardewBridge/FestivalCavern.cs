using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Monsters;
using StardewValley.Tools;

namespace StardewBridge;

internal sealed partial class Festivals
{
    private const int SwingLimit = 12;
    private bool digging;
    private MineShaft mine;
    private Pickaxe miningPick;
    private GameMenu mineBreak;
    private StardewValley.Object stone;
    private bool searchReplanned;
    private int floor, health, strikes, waitForSwing;
    private Point stoppedAt;
    private string mineNote, danger;

    private static Monster NearestThreat(MineShaft map, Farmer me, bool fighting = false)
    {
        var p = me.TilePoint;
        var center = me.GetBoundingBox().Center;
        Monster nearest = null;
        int distance = int.MaxValue, offset = int.MaxValue;
        foreach (var npc in map.characters)
        {
            if (npc is not Monster { Health: > 0 } monster) continue;
            // 木乃伊倒地时生命已回满，复活前挥剑无效。单层找梯仍保留遇敌停手。
            if (fighting && monster is Mummy { reviveTimer.Value: > 0 }) continue;
            var tile = monster.TilePoint;
            if (Math.Max(Math.Abs(tile.X-p.X),Math.Abs(tile.Y-p.Y)) > 4) continue;
            // 与 Defend 使用相同的挥剑距离。等距时优先偏离挥剑方向更少的目标。
            var delta = monster.GetBoundingBox().Center - center;
            int dx = Math.Abs(delta.X), dy = Math.Abs(delta.Y);
            int range = Math.Max(dx,dy), side = Math.Min(dx,dy);
            if (range > distance || range == distance && side >= offset) continue;
            distance = range;
            offset = side;
            nearest = monster;
        }
        return nearest;
    }

    private static string MineRisk(Farmer me, bool healing = false)
    {
        if (Game1.timeOfDay >= 2500) return "已经凌晨一点，请尽快返程";
        if (!healing && me.health <= me.maxHealth / 2) return "生命值不超过一半";
        if (me.Stamina <= 22) return "体力不足，保留返程余量";
        if (me.freeSpotsInInventory() < 1) return "请先腾出一个背包格";
        return null;
    }

    private static int MineTile(MineShaft map, Point p) =>
        map.isTileOnMap(p.X,p.Y) ? map.getTileIndexAt(p.X,p.Y,"Buildings","mine") : -1;

    private object Cavern(MineShaft map, Farmer me, string key, List<Choice> choices)
    {
        if (mine != map && !digging) { mine = map; mineNote = null; mineBreak = null; }
        if (Game1.activeClickableMenu != mineBreak) mineBreak = null;
        var p = me.TilePoint;
        if (p != stoppedAt) mineNote = null;
        int level = map.mineLevel - 120;
        int eggs = me.Items.CountId("CalicoEgg");
        int rating = me.team.calicoEggSkullCavernRating.Value + 1;
        int best = BestRating(me);
        bool festival = Utility.IsPassiveFestivalOpen("DesertFestival");
        string status = (festival ? "沙漠节 · " : "") +
            $"骷髅洞穴第 {level} 层 ({p.X}, {p.Y})，生命 {me.health}/{me.maxHealth}，体力 {(int)me.Stamina}";
        if (festival) status += $"\n本席彩蛋 {eggs} 枚，团队当前评级 {rating}，今日最高 {best}" + ChallengeProgress(me);
        key += $"{level}:{p.X}:{p.Y}:";
        bool threat = NearestThreat(map,me) != null;
        string risk = threat ? "四格内有怪物" : MineRisk(me);
        bool ready = !Busy && Free(me) && me.TemporaryItem == null && me.health > 0 && !me.isEating;
        var rest = mineBreak;
        bool resting = !Busy && !Game1.IsMultiplayer && rest != null && rest.currentTab == GameMenu.inventoryTab &&
            rest.GetChildMenu() == null && rest.readyToClose() && me.TemporaryItem == null && me.health > 0 && !me.isEating && Free(me,rest);
        if (resting) key += $"rest:{RuntimeHelpers.GetHashCode(rest)}:";
        bool ladder = false;
        foreach (var step in steps)
        {
            var target = p + step;
            int index = MineTile(map,target);
            if (index == 174) status += "\n旁边是竖井，跳井会损失生命，请在游戏里决定";
            if (index != 173) continue;
            ladder = true;
            status += $"\n下行梯 ({target.X}, {target.Y})";
            if ((!ready && !resting) || risk != null) continue;
            choices.Add(new("festival.descend", (resting ? "关闭背包，" : "") + $"从 ({target.X}, {target.Y}) 下到第 {level+1} 层，请接管新楼层",
                key + $"{target.X}:{target.Y}", () =>
                {
                    if (!Booths.CanMoveInput()) return "检测到其他输入，未下层";
                    if (resting)
                    {
                        rest.exitThisMenuNoSound();
                        if (!Free(me) || Game1.currentLocation != map || MineTile(map,target) != 173)
                            return "未下层，请核对站位和菜单";
                    }
                    map.checkAction(new xTile.Dimensions.Location(target.X,target.Y),Game1.viewport,me);
                    return "已点击下行梯，请核对新楼层";
                }));
        }
        string warning = Game1.IsMultiplayer ? "多人停手后怪物仍会攻击，请立即接管" : "单人找到梯子或遇敌时打开背包";
        if (trip != null) status += "\n" + TripStatus() + (Game1.IsMultiplayer ? "\n" + warning : "");
        else if (digging) status += $"\n本层找梯中，已挥镐 {strikes}/{SwingLimit} 次，按 F7 停止\n{warning}";
        else
        {
            if (mineNote != null) status += "\n" + mineNote;
            if (risk != null && mineNote?.Contains(risk) != true) status += "\n" + risk;
            if (Game1.IsMultiplayer) status += "\n" + warning;
            if ((ready || resting) && map.afterQuestion == null && !me.canOnlyWalk)
                status += OfferSurvival(me, key, level, resting ? rest : null, choices);
            if (risk == null && !ladder && ready)
            {
                if (me.CurrentTool is Pickaxe pick)
                    choices.Add(new("festival.explore", $"本层找梯 · 最多挥镐 {SwingLimit} 次或 60 秒，消耗体力。{warning}",
                        key + RuntimeHelpers.GetHashCode(pick), () =>
                        {
                            if (!Booths.CanMoveInput()) return "检测到其他输入，未开始";
                            exitReport = null;
                            miningPick = pick;
                            floor = map.mineLevel;
                            health = me.health;
                            strikes = waitForSwing = 0;
                            mineNote = danger = null;
                            digging = true;
                            return "开始在本层找梯。" + warning;
                        }));
                else status += "\n手持镐站稳后可以在本层找梯";
            }
        }
        return new { phase="DesertFestival", status, level, eggs, rating, best, digging, health=me.health, maxHealth=me.maxHealth,
            stamina=(int)me.Stamina, threat, allies=AllyView(me), run=TripView(level), actions=Buttons(choices) };
    }

    public void CancelMine(string reason)
    {
        if (digging && Game1.player?.IsLocalPlayer == true && Game1.currentLocation == mine)
            FinishMining(reason);
    }

    private void FinishMining(string reason, bool rest = false)
    {
        if (rest && !Game1.IsMultiplayer && Game1.activeClickableMenu == null &&
            Game1.player is { health: > 0, UsingTool:false, CanMove:true })
        {
            mineBreak = new GameMenu();
            Game1.activeClickableMenu = mineBreak;
        }
        stoppedAt = Game1.player.TilePoint;
        mineNote = $"{reason} · 本次挥镐 {strikes} 次";
        if (trip != null)
        {
            mineNote += $"，挥剑 {trip.Attacks} 次";
            if (!trip.Eating || trip.Eaten > 0) mineNote += $"，已确认进食 {trip.Eaten} 份";
            if (trip.StairBudget > 0) mineNote += $"，已确认放梯 {trip.Placed} 座";
            if (trip.Placing) mineNote += "。放置可能继续结算，请先核对楼梯和背包";
            if (trip.Eating) mineNote += "。本次进食可能继续结算，请先核对背包和生命";
        }
        if (Game1.IsMultiplayer && Game1.currentLocation == mine && exitReport == null)
            Game1.showGlobalMessage("矿洞协助已停止，怪物仍会攻击，请立即接管");
        Stop();
    }

    private bool AdjacentLadder(Point tile, int index)
    {
        foreach (var step in steps)
            if (MineTile(mine,tile+step) == index)
            {
                goal = tile+step;
                return true;
            }
        return false;
    }

    private bool FindDownLadder(Farmer me) =>
        FindRoute(me, p => AdjacentLadder(p,173), trip == null ? 12 : 24);

    // 先找已有的下行梯，再找可敲石块。连续下矿时也检查远处队友挖出的梯子。
    private bool PlanMine(Farmer me)
    {
        var reserved = TeammateRocks(me);
        bool AdjacentStone(Point tile)
        {
            foreach (var step in steps)
            {
                var next = tile + step;
                if (!mine.isTileOnMap(next.X,next.Y) || reserved?.Contains(next) == true) continue;
                var obj = mine.getObjectAtTile(next.X,next.Y);
                if (obj == null || !obj.IsBreakableStone()) continue;
                stone = obj;
                goal = next;
                return true;
            }
            return false;
        }
        stone = null;
        return FindDownLadder(me) || FindRoute(me, AdjacentStone, trip?.Op == "expedition" ? 24 : 8);
    }

    private void MineTick(Farmer me)
    {
        if (trip != null) { SurvivalTick(me); return; }
        if (Game1.currentLocation != mine || mine.mineLevel != floor || Game1.currentMinigame != null ||
            Game1.activeClickableMenu != null || OpenDay() != "DesertFestival" || Game1.dialogueUp ||
            me.CurrentTool != miningPick || me.TemporaryItem != null || me.team.GetIncomingProposal() != null ||
            me.team.GetOutgoingProposal() != null || !Booths.CanMoveInput())
        { FinishMining("场景、工具或输入有变化，已停止"); return; }
        if (me.health > health) health = me.health;
        danger ??= me.health < health ? "角色受伤" : NearestThreat(mine,me) != null ? "四格内有怪物" : null;
        if (danger != null)
        {
            if (!Game1.IsMultiplayer && me.health > 0)
            {
                // 已挥出的镐由游戏收尾。只有本席仍在自动找梯且无人接管时才打开普通背包。
                if ((me.UsingTool || !me.CanMove) && ++waitForSwing < 150) return;
                if (me.CanMove && !me.UsingTool)
                {
                    FinishMining(danger + "，已停手并打开背包，关闭后请接管", true);
                    return;
                }
            }
            FinishMining(danger + "，已停手，游戏仍在继续，请立即接管");
            return;
        }
        var risk = MineRisk(me);
        if (risk != null) { FinishMining(risk); return; }
        if (waitForSwing > 0)
        {
            if (++waitForSwing > 150) { FinishMining("未等到挥镐结束，已停止"); return; }
            if (waitForSwing < 12 || me.UsingTool || !me.CanMove) return;
            waitForSwing = 0;
        }
        if (!me.CanMove || me.UsingTool) { FinishMining("角色忙碌，已停止"); return; }
        SearchStep(me);
    }

    private void EndSearch(string reason)
    {
        if (trip == null) FinishMining(reason,true);
        else ReturnToExit(reason);
    }

    private void SearchStep(Farmer me)
    {
        bool approachingStone = route != null && stone != null;
        if (route == null)
        {
            if (strikes >= (trip?.PickBudget ?? SwingLimit)) { EndSearch("已达到挥镐上限"); return; }
            searchReplanned = false;
            if (!PlanMine(me)) { EndSearch("附近没有可达的下行梯或石块"); return; }
        }
        // 队友挖掉目标时，只在本次行路中重新规划一次。换成别的物件则不碰。
        if (stone != null)
        {
            var target = mine.getObjectAtTile(goal.X,goal.Y);
            if (target == null)
            {
                if (searchReplanned || !PlanMine(me)) { EndSearch("目标石块已消失"); return; }
                searchReplanned = true;
            }
            else if (target != stone || !stone.IsBreakableStone())
            { EndSearch("目标已变化"); return; }
            else if (AdjacentLadder(me.TilePoint,173))
            {
                stone = null;
                route.Clear();
            }
        }
        else if (MineTile(mine,goal) != 173)
        { EndSearch("目标已变化"); return; }
        if (MoveAlongRoute(me) is string error) { EndSearch(error); return; }
        if (route.Count > 0 || me.isMoving()) return;
        int direction = Array.IndexOf(steps,goal-me.TilePoint);
        if (direction < 0) { EndSearch("目标不在相邻格"); return; }
        if (stone == null)
        {
            if (trip == null) FinishMining("已到下行梯旁，确认后下层",true);
            else Descend(me);
            return;
        }
        // 多人走到石块旁再核对一次，队友可能在路上挖出了另一处梯子。
        if (approachingStone && Game1.IsMultiplayer && !searchReplanned && FindDownLadder(me))
        {
            stone = null;
            return;
        }
        // 与本席点击相邻石块相同，挥镐动画、体力、掉落和出梯都由游戏处理。
        me.faceDirection(direction);
        me.lastClick = new Vector2(goal.X * 64 + 32,goal.Y * 64 + 32);
        var hit = me.GetToolLocation();
        if ((int)hit.X / 64 != goal.X || (int)hit.Y / 64 != goal.Y)
        { EndSearch("挥镐落点不符"); return; }
        me.BeginUsingTool();
        strikes++;
        waitForSwing = 1;
        route = null;
        stone = null;
    }
}
