using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Monsters;
using StardewValley.Tools;
using Food = StardewValley.Object;

namespace StardewBridge;

internal sealed partial class Festivals
{
    private const int FloorLimit = 3, PickLimit = 36, AttackLimit = 24, SwordReach = 115;
    private const int ExitWaitLimit = 900;
    private sealed class Trip
    {
        public string Op, Returning, State, CoverSeat, FoodId;
        public long CoverId;
        public Point FollowTile;
        public bool Mining => Op is "delve" or "expedition";
        public int PickBudget => Op == "expedition" ? 120 : PickLimit;
        public int AttackBudget => Op == "expedition" ? 72 : AttackLimit;
        public int Seconds => Op switch { "expedition"=>480, "delve"=>120, "cover"=>45, "heal"=>12, _=>30 };
        public int Target, Attacks, Eaten, Wait, Standby;
        public int PickSlot, SwordSlot, FoodSlot, FoodCount, Allowance, Selected;
        public Item Held;
        public MeleeWeapon Sword;
        public Monster LastEnemy;
        public int LastEnemyHealth, Unchanged;
        public Food Meal, Stairs;
        public int StairSlot, StairCount, StairBudget, Placed;
        public int PlacedFloor, ExitDelay, ExitWaited;
        public bool ApproachingStairs, Placing, ExitReplanned;
        public bool Descending, Eating;
        public GameLocation Entrance;
        public DialogueBox Exit;
        public long Started = Environment.TickCount64;
    }

    private Trip trip;
    private string exitReport;
    private long exitFarmer;
    private object exitRun;

    private string TripStatus()
    {
        string plan = trip.Mining ? $"目标第 {trip.Target} 层，挥镐 {strikes}/{trip.PickBudget}，" : "";
        string attacks = trip.Op == "heal" || trip.Sword == null ? "" : $"挥剑 {trip.Attacks}/{trip.AttackBudget}，";
        long remaining = Math.Max(0,trip.Seconds-(Environment.TickCount64-trip.Started)/1000);
        string food = trip.Eating ? $"第 {trip.Eaten+1} 份待结算" : $"进食 {trip.Eaten}/{trip.Allowance}";
        string stairs = trip.StairBudget > 0 ? $"放梯 {trip.Placed}/{trip.StairBudget}，" : "";
        return $"{trip.State} · {plan}{attacks}{stairs}{food}，剩 {remaining} 秒，F7 停止";
    }

    private object TripView(int level) => trip == null ? null : new {
        op=trip.Op, state=trip.State, level, target=trip.Target, returning=trip.Returning, coverSeat=trip.CoverSeat,
        strikes, attacks=trip.Attacks, eaten=trip.Eaten, allowance=trip.Allowance,
        placed=trip.Placed, stairLimit=trip.StairBudget, seconds=trip.Seconds, pickLimit=trip.PickBudget, attackLimit=trip.AttackBudget,
        elapsedSeconds=(Environment.TickCount64-trip.Started)/1000
    };

    internal static bool Sword(Item item) => item is MeleeWeapon blade && !blade.isScythe() &&
        blade.type.Value is MeleeWeapon.stabbingSword or MeleeWeapon.defenseSword;

    internal static bool IsStair(Item item) => item?.QualifiedItemId=="(BC)71" && Depot.Safe(item);

    internal static bool FoodAllowed(Farmer me) =>
        !me.hasBuff("25") && !me.team.SpecialOrderRuleActive("SC_NO_FOOD");

    internal static bool CanEat(Farmer me, Food food) =>
        food is { Edibility:>0, QualifiedItemId:"(O)196" or "(O)403" } && Depot.Safe(food) &&
        food.healthRecoveredOnConsumption() > 0 && FoodAllowed(me);

    private string OfferSurvival(Farmer me, string key, int level, GameMenu rest, List<Choice> choices, Point? door = null)
    {
        int pick = -1, sword = -1, stairs = -1;
        var foods = new List<int>();
        for (int i=0; i<Math.Min(12,me.Items.Count); i++)
        {
            var item = me.Items[i];
            if (item is Pickaxe && (pick < 0 || i == me.CurrentToolIndex)) pick = i;
            if (Sword(item) && (sword < 0 || i == me.CurrentToolIndex)) sword = i;
            if (stairs < 0 && IsStair(item)) stairs = i;
            if (item is Food snack && CanEat(me,snack))
            {
                if (i==me.CurrentToolIndex) foods.Insert(0,i);
                else foods.Add(i);
            }
        }
        var weapon = sword < 0 ? null : (MeleeWeapon)me.Items[sword];
        var tool = pick < 0 ? null : (Pickaxe)me.Items[pick];
        string weaponText = weapon == null ? "无剑" : $"第 {sword+1} 格 {weapon.DisplayName} 最多挥 {AttackLimit} 次";
        string supplies = "";
        string prefix = door.HasValue ? "入洞并" : rest == null ? "" : "关闭背包，";
        key += $"{me.CurrentToolIndex}:{RuntimeHelpers.GetHashCode(me.CurrentItem)}:";

        void Offer(string op, string title, bool eat, int stairLimit = 0, Farmer ally = null, string seat = null)
        {
            if (door.HasValue && op is "retreat" or "heal" or "cover") return;
            if (!eat) Add(op,title,-1,stairLimit,ally,seat);
            else foreach (int slot in foods) Add(op,title,slot,stairLimit,ally,seat);
        }

        void Add(string op, string title, int food, int stairLimit, Farmer ally, string seat)
        {
            bool eat = food >= 0;
            var stack = stairLimit > 0 ? (Food)me.Items[stairs] : null;
            var meal = eat ? (Food)me.Items[food] : null;
            int limit = eat ? Math.Min(meal.Stack,op == "expedition" ? 4 : op == "delve" ? 2 : 1) : 0;
            string label = prefix + title + (eat ? $"，第 {food+1} 格普通 {meal.DisplayName} 最多 {limit} 份" : "，不吃东西");
            string token = key + $"{sword}:{RuntimeHelpers.GetHashCode(weapon)}:{pick}:{RuntimeHelpers.GetHashCode(tool)}";
            if (ally != null) token += $":cover:{seat}:{ally.UniqueMultiplayerID}";
            if (stack != null) token += $":stairs:{stairs}:{Depot.Stamp(stack)}:{stack.Stack}:{stairLimit}";
            if (eat) token += $":{food}:{Depot.Stamp(meal)}:{meal.QualifiedItemId}:{meal.Stack}";
            choices.Add(new((door.HasValue ? "festival.enter" : "festival.")+op, label, token, () =>
            {
                if (!Booths.CanMoveInput()) return "检测到其他输入，未开始";
                if (rest != null) rest.exitThisMenuNoSound();
                if (!Free(me) || !door.HasValue && Game1.currentLocation != mine) return "请先核对站位和菜单";
                trip = new Trip {
                    Op=op, Target=op == "expedition" ? 30 : level+(op == "delve" ? FloorLimit : 0), PickSlot=pick, SwordSlot=sword,
                    CoverSeat=seat, CoverId=ally?.UniqueMultiplayerID ?? 0,
                    StairSlot=stairs, Stairs=stack, StairCount=stack?.Stack ?? 0, StairBudget=stairLimit,
                    Sword=weapon, Meal=meal, FoodId=meal?.QualifiedItemId, FoodSlot=food, FoodCount=meal?.Stack ?? 0, Allowance=limit,
                    Selected=me.CurrentToolIndex, Held=me.CurrentItem, State="准备中"
                };
                miningPick = tool;
                floor = door.HasValue ? 120 : mine.mineLevel;
                health = me.health;
                strikes = waitForSwing = 0;
                exitReport = mineNote = danger = null;
                exitRun=null;
                digging = true;
                if (door is Point tile) return EnterSkullCave(me,tile,label);
                if (op == "retreat") ReturnToExit("按要求撤离");
                return "已开始" + label + "，F7 停止";
            },seat,!eat && stairLimit == 0,Depot.Supply(meal,food,limit),Depot.Supply(stack,stairs,stairLimit)));
        }

        Offer("retreat",$"撤离到洞口 · 30 秒，{weaponText}",false);
        if (me.health < me.maxHealth) Offer("heal","原地回血一次",true);
        if (weapon != null)
        {
            string guard = $"原地迎战 · 30 秒，{weaponText}" +
                (Game1.IsMultiplayer ? "，结束后撤离" : "，遇险撤离");
            Offer("guard",guard,false);
            Offer("guard",guard,true);
            if (me.health > me.maxHealth/2 && Game1.timeOfDay < 2400)
                foreach (var (ally,seat,_,_) in Party(me))
                {
                    if (StepsBetween(me.TilePoint,ally.TilePoint)>12) continue;
                    string cover = $"同层掩护 {seat.ToUpperInvariant()} · 45 秒，{weaponText}，结束后撤离";
                    Offer("cover",cover,false,ally:ally,seat:seat);
                    Offer("cover",cover,true,ally:ally,seat:seat);
                }
            if (tool != null && me.CurrentTool == tool && MineRisk(me) == null && Game1.timeOfDay < 2400)
            {
                string delve = $"连续下矿至第 {level+FloorLimit} 层后撤离 · 120 秒，最多 {PickLimit} 镐，{weaponText}";
                Offer("delve",delve,false);
                Offer("delve",delve,true);
                if (level is >= 1 and < 30 && Game1.timeOfDay < 2200)
                {
                    string plan = $"长程至第 30 层后撤离 · 480 秒，最多 120 镐，第 {sword+1} 格 {weapon.DisplayName} 最多 72 剑";
                    Offer("expedition",plan+"，不放楼梯",false);
                    Offer("expedition",plan+"，不放楼梯",true);
                    int limit = stairs < 0 ? 0 : Math.Min(30-level, Math.Min(Budget.StairLimit(),me.Items[stairs].Stack));
                    supplies = $"\n长程还需下 {30-level} 层，确认后本席最多可放 {limit} 座楼梯" +
                        (limit < 30-level ? $"，至少 {30-level-limit} 层需找梯" : "") +
                        $"。体力预留 22，背包空位 {me.freeSpotsInInventory()} 格";
                    if (limit > 0)
                    {
                        plan += $"，消耗第 {stairs+1} 格最多 {limit} 座楼梯";
                        Offer("expedition",plan,false,limit);
                        Offer("expedition",plan,true,limit);
                    }
                }
            }
        }
        string hint = weapon == null ? "\n迎战需在工具栏放一把剑，连续下矿还需手持镐" :
            me.CurrentTool != tool || tool == null ? "\n连续下矿请手持工具栏中的镐" :
            Game1.timeOfDay >= 2400 ? "\n午夜起不再开始连续下矿" : "";
        return hint + supplies + (foods.Count == 0 ? "\n回血仅用工具栏的普通沙拉或野外零食，禁食或恶心时不可用" :
            "\n选择带食物的迎战、掩护或连续下矿，生命不超过 65% 时才进食");
    }

    // 只放行本席刚刚点击的楼梯、离矿问题、已确认关闭的自动暂停背包。
    private bool InTransit => EnteringSkullCave || trip?.Descending == true && Game1.IsMultiplayer && Game1.currentLocation == null &&
        Game1.locationRequest?.Name == MineShaft.GetLevelName(floor+1,null);

    public bool ExpectedMineChange(object lastMenu)
    {
        if (trip == null) return false;
        if (Game1.activeClickableMenu != null)
            return trip.Exit != null && Game1.activeClickableMenu == trip.Exit && Game1.currentLocation == mine;
        if (InTransit) return true;
        if (Game1.currentLocation == mine) return mineBreak != null && lastMenu == mineBreak;
        return trip.Descending && Game1.currentLocation is MineShaft next && next.mineLevel == floor+1 &&
            next.getMineArea() == MineShaft.desertArea && OpenDay() == "DesertFestival";
    }

    private static bool HasSlot(Farmer me, int slot, Item item) =>
        item != null && slot >= 0 && slot < 12 && slot < me.Items.Count && me.Items[slot] == item;

    private bool Equip(Farmer me, int slot, Item item)
    {
        if (!HasSlot(me,slot,item)) return false;
        if (me.CurrentToolIndex != slot) me.CurrentToolIndex = slot;
        trip.Selected = slot;
        trip.Held = item;
        return me.CurrentItem == item;
    }

    private void ClearRoute()
    {
        trip.ApproachingStairs = false;
        route = null;
        stone = null;
        stepFrames = 0;
    }

    private void ReturnToExit(string reason)
    {
        if (trip.Returning != null) return;
        ClearRoute();
        trip.Returning = reason;
        trip.State = reason + "，正在撤离";
    }

    private void Descend(Farmer me)
    {
        ClearRoute();
        trip.Descending = true;
        trip.Wait = 0;
        trip.State = $"等待第 {floor-119} 层";
        // 调用前已核对本层、相邻站位及 173，下行请求不重试。
        mine.checkAction(new xTile.Dimensions.Location(goal.X,goal.Y),Game1.viewport,me);
    }

    private void Arrive(Farmer me)
    {
        if (Game1.activeClickableMenu != null || Game1.dialogueUp || ++trip.Wait > 360 ||
            Game1.currentLocation != mine && !ExpectedMineChange(null))
        { FinishMining("下层未核实，请接管"); return; }
        if (InTransit || Game1.currentLocation == mine || Game1.IsFading() || !me.CanMove || me.UsingTool) return;
        mine = (MineShaft)Game1.currentLocation;
        floor = mine.mineLevel;
        trip.Descending = false;
        trip.Wait = trip.Standby = 0;
        if (trip.Mining && floor-120 >= trip.Target) ReturnToExit("已到目标层");
    }

    // 找不到路和行走中被怪物堵住共用 900 帧等待额度，期间仍逐帧核对接管、受击和出口。
    private bool WaitForExit()
    {
        const int delay = 30;
        if (!Game1.IsMultiplayer || mine.characters.Count == 0 || trip.ExitWaited+stepFrames+delay > ExitWaitLimit ||
            !AdjacentLadder(mine.tileBeneathLadder.ToPoint(),115)) return false;
        trip.ExitWaited += stepFrames+delay;
        trip.ExitDelay = delay;
        ClearRoute();
        trip.State = "上行梯暂时受阻，正在重新找路";
        return true;
    }

    private void ClimbOut(Farmer me)
    {
        if (trip.ExitDelay > 0 && --trip.ExitDelay > 0) return;
        if (route == null && !FindRoute(me,p => AdjacentLadder(p,115)))
        {
            if (WaitForExit()) return;
            FinishMining("找不到可达的上行梯，请接管",true);
            return;
        }
        trip.State = trip.Returning + "，正在撤离";
        if (MoveAlongRoute(me) is string error)
        {
            if (error == RouteBlocked && !trip.ExitReplanned)
            {
                trip.ExitReplanned = true;
                ClearRoute();
                return;
            }
            // 反复卡在下一格才短暂等候，大幅偏离路线仍只重算一次。
            if (error == RouteBlocked && route.TryPeek(out var next) &&
                StepsBetween(me.TilePoint,next) <= 1 && WaitForExit()) return;
            FinishMining(error,true);
            return;
        }
        if (route.Count > 0 || me.isMoving()) return;
        if (MineTile(mine,goal) != 115 || Array.IndexOf(steps,goal-me.TilePoint) < 0)
        { FinishMining("上行梯已变化，请接管",true); return; }
        OpenExit(me);
    }

    private void OpenExit(Farmer me)
    {
        // 进入梯口相邻格就松开方向键。停稳前若被挤走，下一帧从实际位置重新规划。
        ClearRoute();
        trip.ExitDelay = 0;
        if (me.isMoving())
        {
            trip.State = "等待在上行梯旁站稳";
            if (++trip.ExitWaited > ExitWaitLimit) FinishMining("梯口无法站稳，请接管",true);
            return;
        }
        mine.checkAction(new xTile.Dimensions.Location(goal.X,goal.Y),Game1.viewport,me);
        if (Game1.activeClickableMenu is not DialogueBox { isQuestion:true } box ||
            mine.lastQuestionKey != "ExitMine" || mine.afterQuestion != null)
        { FinishMining("未打开离矿问题，请接管"); return; }
        trip.Exit = box;
        trip.Wait = 0;
        trip.State = "等待离矿问题";
    }

    private void AnswerExit()
    {
        var box = trip.Exit;
        if (Game1.activeClickableMenu != box || mine.afterQuestion != null || mine.lastQuestionKey != "ExitMine" ||
            box.GetChildMenu() != null || ++trip.Wait > 180)
        { FinishMining("离矿问题有变化，请接管"); return; }
        if (!Question(box,"ExitMine","Leave","Do")) return;
        if (!Click(box,0)) { FinishMining("离矿选项未命中，请接管"); return; }
        exitFarmer=Game1.player.UniqueMultiplayerID;
        exitRun=TripView(floor-120);
        exitReport = $"{trip.Returning} · 第 {floor-120} 层，挥镐 {strikes} 次，挥剑 {trip.Attacks} 次，进食 {trip.Eaten} 份，放梯 {trip.Placed} 座";
        FinishMining("已选择离矿，请核对是否回到洞口");
    }

    // 原版允许尝试摆放的范围比能生成梯子的地面更宽。
    private bool StairGround(Point stand)
    {
        foreach (var step in steps)
        {
            var tile = stand + step;
            if (!mine.isTileOnMap(tile.X,tile.Y) || MineTile(mine,tile) is 115 or 173 or 174) continue;
            var position = new Vector2(tile.X,tile.Y);
            if (mine.doesTileHaveProperty(tile.X,tile.Y,"Type","Back") != "Stone" ||
                !mine.isTileOnClearAndSolidGround(position) || mine.IsTileOccupiedBy(position,CollisionMask.All)) continue;
            goal = tile;
            return true;
        }
        return false;
    }

    // 每层最多请求一次。先用已有的普通梯，放置后核对背包和原版实际选中的位置。
    private bool TryStairs(Farmer me)
    {
        if (trip.Placed >= trip.StairBudget || trip.PlacedFloor == floor || strikes >= trip.PickBudget) return false;
        bool walked = trip.ApproachingStairs;
        if (!walked)
        {
            if (route != null || FindDownLadder(me)) return false;
            if (AllyPlacing(me))
            {
                trip.State = "等待队友的楼梯";
                if (++trip.Wait <= 180) return true;
                ReturnToExit("未核实队友的楼梯");
                return true;
            }
            trip.Wait = 0;
            if (!FindRoute(me,StairGround,4)) return false;
            trip.ApproachingStairs = true;
            trip.State = "走向放梯位置";
        }
        var item = trip.Stairs;
        if (!HasSlot(me,trip.StairSlot,item) || !IsStair(item) || item.Stack != trip.StairCount)
        { ReturnToExit("已确认的楼梯发生变化"); return true; }
        if (MoveAlongRoute(me) is string error) { ReturnToExit(error); return true; }
        if (route.Count > 0 || me.isMoving()) return true;
        ClearRoute();
        if (AdjacentLadder(me.TilePoint,173) || walked && FindDownLadder(me) || !StairGround(me.TilePoint)) return false;
        int x = goal.X*64+32, y = goal.Y*64+32;
        if (!Utility.playerCanPlaceItemHere(mine,item,x,y,me,false)) return false;
        if (!Equip(me,trip.StairSlot,item) || me.ActiveObject != item)
        { FinishMining("手持楼梯已变化，请接管",true); return true; }
        trip.Placing = true;
        trip.State = "等待放梯结算";
        trip.Wait = 0;
        if (!Utility.tryToPlaceItem(mine,me.ActiveObject,x,y))
        {
            trip.Placing = false;
            ReturnToExit("未确认放梯，请核对背包");
        }
        return true;
    }

    private void CheckStairs(Farmer me)
    {
        int left = trip.StairCount-1;
        bool consumed = left == 0 ? me.CurrentItem == null :
            me.CurrentItem == trip.Stairs && trip.Stairs.Stack == left;
        // 普通楼梯会在落点不合适时就近改放。放置前已排除附近可达的梯子。
        if (consumed && (MineTile(mine,goal) == 173 || FindRoute(me,p => AdjacentLadder(p,173),4)))
        {
            trip.StairCount = left;
            trip.Placed++;
            trip.PlacedFloor = floor;
            trip.Held = me.CurrentItem;
            trip.Placing = false;
            trip.Wait = 0;
            return;
        }
        if (me.CurrentItem != null && me.CurrentItem != trip.Stairs)
        { FinishMining("放梯后物品变化，请接管"); return; }
        if (++trip.Wait > 90)
        {
            trip.Held = me.CurrentItem;
            trip.Placing = false;
            ReturnToExit("未核实楼梯及余量，勿重复放置");
        }
    }

    private void Eat(Farmer me)
    {
        var meal = trip.Meal;
        if (!HasSlot(me,trip.FoodSlot,meal) || meal.QualifiedItemId != trip.FoodId ||
            meal.Stack != trip.FoodCount || !CanEat(me,meal) ||
            !Equip(me,trip.FoodSlot,meal) || me.ActiveObject != meal)
        {
            if (trip.Op == "heal") FinishMining("食物或进食条件已变化，请接管",true);
            else
            {
                trip.Allowance = trip.Eaten;
                ReturnToExit("食物或进食条件已变化");
            }
            return;
        }
        ClearRoute();
        // 原版 eatHeldObject 会使用 mostRecentlyGrabbedItem。先以游戏自己的持物动作同步并核对。
        me.showCarrying();
        if (me.mostRecentlyGrabbedItem != meal || me.ActiveObject != meal)
        { FinishMining("手持食物未核实，请接管",true); return; }
        health = me.health;
        trip.Eating = true;
        trip.Wait = 0;
        trip.State = $"正在吃 {meal.DisplayName}";
        me.eatHeldObject();
    }

    private void CheckMeal(Farmer me)
    {
        if (++trip.Wait > 240) { FinishMining("进食超时，请核对背包和生命"); return; }
        if (me.isEating || !me.CanMove || trip.Wait < 8) return;
        int left = trip.FoodCount-1;
        if (left == 0 ? me.CurrentItem != null : me.CurrentItem != trip.Meal || trip.Meal.Stack != left)
        { FinishMining("未核实食物消耗，请勿重复操作",true); return; }
        trip.FoodCount = left;
        trip.Held = me.CurrentItem;
        trip.Eating = false;
        trip.Eaten++;
        if (me.health <= health)
        {
            trip.Allowance = trip.Eaten;
            if (trip.Op == "heal") FinishMining("已消耗一份，未观察到回血，请接管",true);
            else ReturnToExit("未观察到回血");
            return;
        }
        if (trip.Op == "heal") FinishMining($"已进食，生命 {health} → {me.health}",true);
        else health = me.health;
    }

    private static int Reach(Point delta) => Math.Max(Math.Abs(delta.X),Math.Abs(delta.Y));

    // 留在原地拦截，不追击。需要返程时优先爬相邻的上行梯。
    private bool Defend(Farmer me, Monster enemy, Point delta, bool hurt)
    {
        if (enemy == null || trip.Sword == null || trip.Attacks >= trip.AttackBudget) return false;
        int dx = delta.X, dy = delta.Y;
        int distance = Reach(delta);
        if (trip.LastEnemy == enemy && enemy.Health >= trip.LastEnemyHealth && trip.Unchanged >= 4)
        {
            // 之前够不到的怪物可能已经贴身。只有撤离途中再次受击才恢复迎战，仍计入原剑数。
            if (trip.Returning != null && hurt && distance <= 96) trip.Unchanged = 0;
            else
            {
                ReturnToExit("连续挥剑未伤敌");
                return false;
            }
        }
        if (trip.Returning != null)
        {
            if (distance > 96) return false;
        }
        else if (distance > SwordReach && trip.Op == "cover") return false;
        else if (distance > SwordReach && trip.Mining)
        {
            // 远敌不改变采掘路线。脚边已有下行梯时，站稳后优先下层。
            if (!AdjacentLadder(me.TilePoint,173)) return false;
            if (me.isMoving()) ClearRoute();
            else Descend(me);
            return true;
        }
        else
        {
            ClearRoute();
            if (distance > SwordReach)
            {
                trip.State = "怪物接近，暂停采掘";
                if (++trip.Standby > 120) ReturnToExit("怪物持续靠近");
                return true;
            }
        }
        if (!Sword(trip.Sword) || !Equip(me,trip.SwordSlot,trip.Sword) || me.CurrentTool != trip.Sword)
        { FinishMining("武器已变化，请接管",true); return true; }
        int direction = dx == 0 && dy == 0 ? me.FacingDirection :
            Math.Abs(dx) >= Math.Abs(dy) ? dx > 0 ? 1 : 3 : dy > 0 ? 2 : 0;
        me.faceDirection(direction);
        var aim = me.TilePoint+steps[direction];
        me.lastClick = new Vector2(aim.X*64+32,aim.Y*64+32);
        trip.Unchanged = trip.LastEnemy == enemy && enemy.Health >= trip.LastEnemyHealth ? trip.Unchanged+1 : 1;
        trip.LastEnemy = enemy;
        trip.LastEnemyHealth = enemy.Health;
        me.BeginUsingTool();
        trip.Attacks++;
        trip.Standby = 0;
        trip.State = trip.Returning == null ? "迎战" : "撤离途中迎战";
        waitForSwing = 1;
        return true;
    }

    private void SurvivalTick(Farmer me)
    {
        if (!me.IsLocalPlayer || me.health <= 0 || Game1.currentMinigame != null ||
            (!InTransit && OpenDay() != "DesertFestival") ||
            me.TemporaryItem != null || me.team.GetIncomingProposal() != null || me.team.GetOutgoingProposal() != null ||
            !Booths.CanMoveInput(trip.Descending) || me.CurrentToolIndex != trip.Selected ||
            !trip.Eating && !trip.Placing && me.CurrentItem != trip.Held)
        { FinishMining("场景、装备或输入有变化，已停止"); return; }
        if (trip.Descending)
        {
            Arrive(me);
            if (trip == null || trip.Descending) return;
        }
        if (Game1.currentLocation != mine || mine.mineLevel != floor || mine.afterQuestion != null)
        { FinishMining("场景或互动有变化，已停止"); return; }
        if (trip.Exit != null) { AnswerExit(); return; }
        if (Game1.activeClickableMenu != null || Game1.dialogueUp || me.canOnlyWalk)
        { FinishMining("菜单或角色状态变化，已停止"); return; }
        if (trip.Eating) { CheckMeal(me); return; }
        if (trip.Placing) { CheckStairs(me); return; }
        if (waitForSwing > 0)
        {
            if (++waitForSwing > 150) { FinishMining("挥动超时，请接管"); return; }
            if (waitForSwing < 12 || me.UsingTool || !me.CanMove) return;
            waitForSwing = 0;
        }
        if (!me.CanMove || me.UsingTool || me.isEating)
        { FinishMining("角色忙碌，已停止"); return; }
        if (trip.Op == "heal")
        {
            if (me.health >= me.maxHealth) FinishMining("已经满血，未进食",true);
            else if (!me.isMoving()) Eat(me);
            return;
        }
        bool mealDue = trip.Eaten < trip.Allowance && me.health*100 <= me.maxHealth*65;
        long elapsed = Environment.TickCount64-trip.Started;
        if (!mealDue && me.health <= me.maxHealth/2) ReturnToExit("生命不超过一半");
        if (Game1.timeOfDay >= 2430 || elapsed >= (trip.Op == "expedition" ? 440000 : trip.Op == "delve" ? 100000 : trip.Op == "cover" ? 30000 : 15000))
            ReturnToExit("预留撤离时间");
        if (trip.Attacks >= trip.AttackBudget-4) ReturnToExit("预留撤离用剑次数");
        if (trip.Mining && strikes >= trip.PickBudget) ReturnToExit("已达到挥镐上限");
        if (trip.Mining && MineRisk(me,mealDue) is string risk) ReturnToExit(risk);
        if (trip.Mining && (!HasSlot(me,trip.PickSlot,miningPick) || !HasSlot(me,trip.SwordSlot,trip.Sword) || !Sword(trip.Sword)))
            ReturnToExit("镐或剑已变化");
        Farmer ally = null;
        if (trip.Op == "cover" && trip.Returning == null && (ally=CoverTarget(me)) == null)
            ReturnToExit("掩护对象已离层、离线或超出范围");
        var enemy = NearestThreat(mine,me,fighting:true);
        var delta = enemy == null ? default : enemy.GetBoundingBox().Center - me.GetBoundingBox().Center;
        // 先记住受击，再开始进食。四格内只有剑程外的怪物也不能继续挥镐或下层。
        bool hurt = me.health < health;
        if (hurt && (enemy == null || Reach(delta) > SwordReach)) ReturnToExit("受到不明攻击");
        health = me.health;
        if (trip.Returning != null && AdjacentLadder(me.TilePoint,115)) { OpenExit(me); return; }
        if (mealDue)
        {
            if (!me.isMoving()) Eat(me);
            return;
        }
        if (Defend(me,enemy,delta,hurt)) return;
        if (trip.Returning == null && trip.Op == "guard")
        {
            trip.State = "原地警戒";
            if (++trip.Standby <= 60) return;
            if (!Game1.IsMultiplayer) { FinishMining("近处已无怪物，请接管",true); return; }
            ReturnToExit("分屏迎战结束");
        }
        if (trip.Returning != null) { ClimbOut(me); return; }
        if (trip.Op == "cover") { CoverStep(me,ally); return; }
        trip.Standby = 0;
        if (TryStairs(me)) return;
        if (!Equip(me,trip.PickSlot,miningPick) || me.CurrentTool != miningPick)
        { FinishMining("镐已变化，已停止"); return; }
        trip.State = "找梯中";
        SearchStep(me);
    }
}
