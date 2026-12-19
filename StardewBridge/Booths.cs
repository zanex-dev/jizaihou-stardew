using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Minigames;
using StardewValley.Tools;
using ClawState = StardewValley.Minigames.CraneGame.GameLogic.GameStates;

namespace StardewBridge;

internal sealed class Booths
{
    private sealed record Args(string key, int value);
    private sealed record Button(string op, string label, Args args, bool confirm = true);
    private IMinigame active;
    private Farmer owner;
    private Item tool;
    private string op;
    private int value, frame;
    private bool hooked;
    private BobberBar bar;
    private TargetGame.Target target;
    private int lastX;
    private Keys walkKey;
    private static readonly Point[] steps = { new(0,-1), new(1,0), new(0,1), new(-1,0) };
    private static readonly string[] directions = { "上", "右", "下", "左" };
    public bool Busy => active != null;

    // 飞镖和抓娃娃在 tick 内轮询输入，两个游戏的 receiveLeftClick 都是空方法。
    // 仅在 UpdateTicking 改本分屏的当帧鼠标样本，在 UpdateTicked 归还。
    // 不移动系统指针，不替换 Game1.input，不向其他屏幕或下一帧排队发送按键。
    private static readonly Dictionary<object, (MouseState raw, MouseState sent)> samples = new();
    private static readonly Dictionary<object, KeyboardState> moves = new();
    private static PropertyInfo Keyboard => Game1.input?.GetType().GetProperty("KeyboardState");
    private static PropertyInfo Mouse => Game1.input?.GetType().GetProperty("MouseState");
    private static bool InputIdle() => Mouse is { CanWrite: true } m && m.PropertyType == typeof(MouseState)
        && Game1.input.GetMouseState().LeftButton == ButtonState.Released
        && Game1.input.GetMouseState().RightButton == ButtonState.Released
        && !Game1.IsChatting && Game1.textEntry == null;
    private static bool Fading() => Game1.currentMinigame is Darts ? Admission.IsTransitioning() : Game1.IsFading();
    private static bool Available() => InputIdle() && !Fading();

    private static bool Cursor(Vector2? position, bool down)
    {
        if (!Available()) return false;
        var mouse = Game1.input.GetMouseState();
        var xy = position * Game1.options.zoomLevel;
        var sent = new MouseState(
            xy.HasValue ? (int)Math.Round(xy.Value.X) : mouse.X,
            xy.HasValue ? (int)Math.Round(xy.Value.Y) : mouse.Y,
            mouse.ScrollWheelValue, down ? ButtonState.Pressed : ButtonState.Released,
            mouse.MiddleButton, mouse.RightButton, mouse.XButton1, mouse.XButton2);
        Mouse.SetValue(Game1.input, sent);
        samples[Game1.input] = (mouse, sent);
        return true;
    }

    internal static void ReleaseFrame()
    {
        // 失焦时 SMAPI 可能跳过下次采样。若其他模组已更新此席输入，不覆盖它。
        var input = Game1.input;
        if (input != null && samples.Remove(input, out var sample) && input.GetMouseState() == sample.sent)
            Mouse.SetValue(input, sample.raw);
        if (input != null && moves.Remove(input, out var move) && input.GetKeyboardState() == move)
            Keyboard.SetValue(input, default(KeyboardState));
    }

    internal static bool CanMoveInput(bool allowFade = false)
    {
        if (!InputIdle() || !allowFade && Fading() || Keyboard is not { CanWrite:true } keyboard || keyboard.PropertyType != typeof(KeyboardState) ||
            Game1.input.GetKeyboardState().GetPressedKeyCount() != 0) return false;
        var pad = Game1.input.GetGamePadState();
        return pad.Buttons == default && pad.DPad == default && pad.ThumbSticks.Left.LengthSquared() <= 0.04f &&
            pad.ThumbSticks.Right.LengthSquared() <= 0.04f && pad.Triggers.Left <= 0.2f && pad.Triggers.Right <= 0.2f;
    }

    internal static bool HoldMove(int direction)
    {
        if (!CanMoveInput()) return false;
        var key = MoveKey(direction);
        if (key == Keys.None) return false;
        var sent = new KeyboardState(key);
        Keyboard.SetValue(Game1.input, sent);
        moves[Game1.input] = sent;
        return true;
    }

    // 出货箱的原版 doAction 只接受刚按下的交互键。仅在本次调用里提供右键样本。
    internal static bool OpenBin(StardewValley.Buildings.ShippingBin bin, Vector2 tile)
    {
        if (!CanMoveInput()) return false;
        var input = Game1.input;
        var property = Mouse;
        var raw = input.GetMouseState();
        var sent = new MouseState(raw.X, raw.Y, raw.ScrollWheelValue, raw.LeftButton,
            raw.MiddleButton, ButtonState.Pressed, raw.XButton1, raw.XButton2);
        try
        {
            property.SetValue(input, sent);
            return bin.doAction(tile, Game1.player);
        }
        finally
        {
            if (input.GetMouseState() == sent) property.SetValue(input, raw);
        }
    }

    internal static bool HoldLeft() => Cursor(null, true);

    internal static bool PressBar(BobberBar b)
    {
        if (Game1.activeClickableMenu != b || b.handledFishResult || b.fadeOut || !Available()) return false;
        // 绿条有惯性，提前松手减速。只有按键参与游戏自己的鱼获判定。
        float center = b.bobberBarPos + b.bobberBarHeight / 2f - 30;
        return b.fadeIn || center + 9 * b.bobberBarSpeed <= b.bobberPosition + 2 * b.bobberSpeed || HoldLeft();
    }

    private static int? Clock(IMinigame game, string name) =>
        game.GetType().GetField(name, BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(game) as int?;

    public object Read() => Inspect(new());

    private static object Rewards(ItemGrabMenu menu, List<Button> actions)
    {
        var grid = menu.ItemsToGrabMenu;
        var actor = Game1.player;
        var prizes = new List<object>();
        // 1.6.15 的抓娃娃机在领奖菜单关闭前一直处于转场状态。这里只点击已核过来源的菜单格。
        for (int i = 0; i < grid.actualInventory.Count; i++)
        {
            var item = grid.actualInventory[i];
            if (item == null) continue;
            prizes.Add(new { slot = i, name = item.DisplayName, id = item.QualifiedItemId, count = item.Stack });
            // 只领单件。菜单里的配方、特殊消费品等由本人处理。
            if (item.Stack != 1 || !CanClaim(menu, i)) continue;
            string key = $"{actor.UniqueMultiplayerID}/{RuntimeHelpers.GetHashCode(menu)}/{RuntimeHelpers.GetHashCode(item)}/{item.QualifiedItemId}/{item.Quality}";
            actions.Add(new("booth.claim", $"领取第 {i + 1} 格 · {item.DisplayName} ×1", new(key, i)));
        }
        string status = prizes.Count == 0 && menu.heldItem == null ? "抓娃娃 · 领奖栏已空，可在游戏中关闭" :
            $"抓娃娃 · 待领 {prizes.Count} 格 · 手持 {menu.heldItem?.DisplayName ?? "无"}" +
            (actions.Count == 0 ? " · 请核对背包空间和手持物，必要时手动领取" : "");
        return new { status, phase = "Rewards", prizes, actions };
    }

    internal static bool CanClaim(ItemGrabMenu menu, int slot)
    {
        var grid = menu.ItemsToGrabMenu;
        var item = grid.actualInventory[slot];
        if (menu.GetType() != typeof(ItemGrabMenu) || menu.GetChildMenu() != null || menu.heldItem != null
            || menu.shippingBin || menu.reverseGrab || !menu.showReceivingMenu || menu.destroyItemOnClick
            || menu.behaviorFunction != null || menu.behaviorOnItemGrab != null || !InputIdle()
            || item == null || item.Stack <= 0 || item.IsRecipe || slot >= grid.inventory.Count
            || item.QualifiedItemId is "(O)326" or "(O)102" or "(O)434"
            || !Game1.player.couldInventoryAcceptThisItem(item)) return false;
        var p = grid.inventory[slot].bounds.Center;
        return grid.getInventoryPositionOfClick(p.X, p.Y) == slot && menu.inventory.getInventoryPositionOfClick(p.X, p.Y) < 0;
    }

    internal static string Claim(ItemGrabMenu menu, int slot)
    {
        var grid = menu.ItemsToGrabMenu;
        var item = grid.actualInventory[slot];
        string id = item.QualifiedItemId, name = item.DisplayName;
        int quality = item.Quality, count = item.Stack;
        int Stock()
        {
            int total = 0;
            foreach (var bagItem in Game1.player.Items)
                if (bagItem?.QualifiedItemId == id && bagItem.Quality == quality) total += bagItem.Stack;
            return total;
        }
        int before = Stock();
        var p = grid.inventory[slot].bounds.Center;
        menu.receiveLeftClick(p.X, p.Y, true);
        int after = Stock();
        return grid.actualInventory[slot] == null && menu.heldItem == null && after == before + count
            ? $"已领取 {name} ×{count}，背包同品质合计 {after} 件"
            : "未确认领取，请先检查领奖栏、手持物和背包，不要重复提交";
    }

    private object Inspect(List<Button> actions)
    {
        var game = Game1.currentMinigame;
        var menu = Game1.activeClickableMenu;
        if (!Game1.player.IsLocalPlayer) return null;
        if (!Busy && game == null && menu is ItemGrabMenu { context: CraneGame, message: "Rewards" } rewards)
            return Rewards(rewards, actions);
        if (game is not (Darts or CraneGame or TargetGame or FishingGame)) return null;
        bool fishingBar = game is FishingGame && menu is BobberBar;
        bool ready = !Busy && (menu == null || fishingBar || Admission.InExitDialogue(game)) && CanMoveInput();
        string suffix = Busy ? " · 正在操作" : ready ? "" : " · 暂不可操作，请检查菜单和按键";
        string key = $"{Game1.player.UniqueMultiplayerID}/{RuntimeHelpers.GetHashCode(game)}";
        void Add(string name, string label, int n = 0) =>
            actions.Add(new("booth." + name, label, new(key, n)));

        if (game is Darts d)
        {
            key += $"/{d.dartCount}/{d.points}";
            if (ready && d.currentGameState == Darts.GameState.Aiming && !d.gamePaused && d.dartCount > 0
                && d.points > 0 && d.GetPixelScale() > 0 && !d.WasButtonHeld())
            {
                if (d.points < 20) Add("dart", $"瞄准单倍 {d.points} 投一镖", d.points);
                Add("dart", "瞄准靶心投一镖", 50);
                Add("dart", "瞄准三倍 20 投一镖", 60);
                Add("dart", "瞄准单倍 20 投一镖", 20);
                if (d.points != 1) Add("dart", "瞄准单倍 1 投一镖", 1);
            }
            string stage = d.currentGameState switch
            {
                Darts.GameState.Aiming => "可瞄准",
                Darts.GameState.Charging => "蓄力中",
                Darts.GameState.Firing => "已出手",
                Darts.GameState.GameOver => d.gameOverString,
                _ => "计分中 " + d.lastHitString + d.alternateTextString
            };
            return new { status = $"飞镖 · 余 {d.points} 分 · 余 {d.dartCount} 镖 · {stage}" + suffix,
                phase = d.currentGameState.ToString(), d.points, d.dartCount, d.throwsCount, d.lastHitString, d.gameOverString, actions };
        }
        if (game is CraneGame c)
        {
            var logic = c.GetObjectOfType<CraneGame.GameLogic>();
            var claw = c.GetObjectOfType<CraneGame.Claw>();
            if (logic == null || claw == null) return null;
            var phase = logic.GetCurrentState();
            int x = (int)Math.Round(claw.position.X), y = (int)Math.Round(claw.position.Y);
            key += $"/{logic.lives}/{phase}/{x}/{y}";
            var prizes = c.GetObjectsOfType<CraneGame.Prize>().FindAll(p => !p.grabbed && p.CanBeGrabbed())
                .ConvertAll(p => new { x = (int)p.position.X, y = (int)p.position.Y, large = p.isLargeItem });
            var collected = logic.collectedItems.ConvertAll(i => i.DisplayName);
            if (ready && logic.lives > 0 && c.freezeFrames <= 0)
            {
                if (phase == ClawState.Idle)
                    for (int column = logic.playArea.Left + 8; column < logic.playArea.Right; column += 16)
                        if (column > x) Add("right", $"横移到 X {column} 松开，随后需选纵移", column);
                if (phase == ClawState.WaitForMoveDown && logic.currentTimer > 0)
                    for (int row = logic.playArea.Top + 8; row < logic.playArea.Bottom; row += 16)
                        if (row >= y) Add("down", $"纵移到 Y {row} 松开并抓取一次", row);
            }
            var nearby = prizes.FindAll(p => Math.Abs(p.x - x) < 8).ConvertAll(p => p.y);
            string hint = phase switch
            {
                ClawState.Idle => "可横移，奖品位置 " + string.Join("、", prizes.ConvertAll(p => $"({p.x},{p.y})")),
                ClawState.WaitForMoveDown => $"剩 {logic.currentTimer / 60f:0.0} 秒 · 本列奖品 Y " +
                    (nearby.Count == 0 ? "暂无" : string.Join("、", nearby)),
                ClawState.EndGame => "结算中，请等领奖栏打开",
                _ => "机器运行中"
            };
            return new { status = $"抓娃娃 · 余 {logic.lives} 次 · 抓手 ({x}, {y}) · {hint} · 已入槽 {collected.Count} 件" + suffix,
                phase = phase.ToString(), logic.lives, logic.currentTimer, x, y, prizes, collected, actions };
        }

        int? remainingMs = Clock(game, "gameEndTimer"), results = Clock(game, "showResultsTimer");
        bool playing = Clock(game, "timerToStart") <= 0 && results < 0 && remainingMs > 0;
        var actor = Game1.player;
        key += $"/{RuntimeHelpers.GetHashCode(actor.TemporaryItem)}";
        string time = results >= 0 || remainingMs <= 0 ? "结算中" : playing ? $"剩 {(remainingMs + 999) / 1000} 秒" : "准备中";
        if (game is TargetGame t)
        {
            key += $"/{TargetGame.shotsFired}";
            if (ready && playing && remainingMs > 1200 && !actor.UsingTool && actor.CurrentTool is Slingshot
                && actor.CurrentTool == actor.TemporaryItem && t.targets.Count > 0)
                Add("shoot", "瞄准场内移动靶，发射一颗摊位弹药");
            return new { status = $"弹弓 · {time} · {TargetGame.score} 分 · 发射 {TargetGame.shotsFired} 次 · 命中 {TargetGame.successShots} 次 · 持有 {actor.festivalScore} 星星币" + suffix,
                remainingMs, results, TargetGame.score, TargetGame.shotsFired, TargetGame.successShots, actor.festivalScore, actions };
        }
        var f = (FishingGame)game;
        var tile = actor.TilePoint;
        int facing = actor.FacingDirection;
        key += $"/{f.fishCaught}/{f.score}/{tile.X}/{tile.Y}/{facing}";
        var water = new List<int>();
        if (facing >= 0 && facing < steps.Length)
            for (int i = 1; i <= 6; i++)
                if (Fishable(tile.X + steps[facing].X*i, tile.Y + steps[facing].Y*i)) water.Add(i);
        string spot = $"站位 ({tile.X},{tile.Y}) · 面前六格" +
            (water.Count == 0 ? "没有可钓水面" : $"中第 {string.Join("、", water)} 格可钓");
        object landing = null;
        if (actor.CurrentTool is FishingRod line && (line.isFishing || line.castedButBobberStillInAir))
        {
            int bx = (int)(line.bobber.X / 64), by = (int)(line.bobber.Y / 64);
            bool fishable = Fishable(bx, by);
            landing = new { x = bx, y = by, fishable, airborne = line.castedButBobberStillInAir };
            spot += $" · 浮标 ({bx},{by}) " + (fishable ? "可钓" : "不可钓");
        }
        if (ready && !f.gameDone && !f.exit && actor.CurrentTool is FishingRod rod && actor.CurrentTool == actor.TemporaryItem)
        {
            if (fishingBar) Add("reel", "只跟随当前鱼条，结束即停");
            else if (playing && rod.isFishing && !rod.hit) Add("hook", "等本次咬钩并收竿，最多 35 秒");
            else if (playing && !actor.UsingTool && !rod.isTimingCast && !rod.isCasting && !rod.fishCaught
                && !rod.castedButBobberStillInAir && actor.movementDirections.Count == 0)
            {
                Add("cast", "抛竿一次，等咬钩并跟随鱼条，最多 35 秒");
                foreach (int dir in new[] {3, 0, 1, 2})
                    if (MoveKey(dir) != Keys.None)
                        Add("walk", $"向{directions[dir]}走到水边，最多 150 帧，不抛竿", dir);
            }
        }
        return new { status = $"展览会钓鱼 · {time} · 钓获 {f.fishCaught} 条 · {f.score} 分 · 持有 {actor.festivalScore} 星星币\n{spot}" + suffix,
            x = tile.X, y = tile.Y, facing, fishableAhead = water, landing,
            remainingMs, results, f.fishCaught, f.score, f.perfections, f.starTokensWon, actor.festivalScore, actions };
    }

    private static bool Fishable(int x, int y) => Game1.currentLocation.isTileOnMap(x,y) && Game1.currentLocation.isTileFishable(x,y);

    private static Keys MoveKey(int dir)
    {
        var options = Game1.options;
        var buttons = dir switch
        {
            0 => options.moveUpButton, 1 => options.moveRightButton,
            2 => options.moveDownButton, _ => options.moveLeftButton
        };
        foreach (var button in buttons)
            if (button.key is not (Keys.None or Keys.Escape) && !options.doesInputListContain(options.useToolButton, button.key))
                return button.key;
        return Keys.None;
    }

    public string Run(string operation, JsonElement args)
    {
        var actions = new List<Button>();
        Inspect(actions);
        if (args.ValueKind != JsonValueKind.Object || !args.TryGetProperty("key", out var key)
            || key.ValueKind != JsonValueKind.String || !args.TryGetProperty("value", out var raw)
            || raw.ValueKind != JsonValueKind.Number || !raw.TryGetInt32(out int n)
            || !actions.Exists(a => a.op == operation && a.args.key == key.GetString() && a.args.value == n))
            return "摊位、轮次或操作已变化，请重新确认";
        if (operation == "booth.claim") return Claim((ItemGrabMenu)Game1.activeClickableMenu, n);
        active = Game1.currentMinigame;
        owner = Game1.player;
        tool = owner.TemporaryItem;
        op = operation;
        value = n;
        frame = 0;
        hooked = false;
        bar = Game1.activeClickableMenu as BobberBar;
        if (op == "booth.walk") return "已安排走位，到水边或达到帧数上限即停。核对站位和前方水面后再抛竿。";
        return "已安排本次输入，请核对本局读数。停止会松开按键，已蓄力的操作仍可能生效。";
    }

    public void Stop()
    {
        var release = walkKey;
        walkKey = Keys.None;
        if (release != Keys.None && active is FishingGame f && Game1.player == owner
            && !Game1.input.GetKeyboardState().IsKeyDown(release))
            f.receiveKeyRelease(release);
        active = null;
        owner = null;
        tool = null;
        bar = null;
        target = null;
    }

    public void Tick()
    {
        if (!Busy) return;
        if (Game1.currentMinigame != active || Game1.player != owner || owner.TemporaryItem != tool || !CanMoveInput() ||
            (Game1.activeClickableMenu != null && !(active is FishingGame && Game1.activeClickableMenu is BobberBar)
                && !Admission.InExitDialogue(active)))
        { Stop(); return; }
        ++frame;
        bool more = active switch
        {
            Darts d => Dart(d),
            CraneGame c => Crane(c),
            TargetGame t => Shoot(t),
            FishingGame f => Fish(f),
            _ => false
        };
        if (!more) Stop();
    }

    private bool Dart(Darts d)
    {
        if (d.gamePaused || d.dartCount <= 0 || frame > 110) return false;
        if (frame == 1)
        {
            if (d.currentGameState != Darts.GameState.Aiming || d.WasButtonHeld()) return false;
            var aim = d.dartBoardCenter;
            if (value == 60) aim.Y -= 50;
            else if (value != 50)
            {
                int[] sectors = { 20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5 };
                double angle = Array.IndexOf(sectors, value) * Math.PI / 10;
                aim += new Vector2((float)Math.Sin(angle), -(float)Math.Cos(angle)) * 66;
            }
            // 用上帧可见的准星偏移修正指针，落点仍有游戏原生晃动和散布。
            return Cursor(d.TransformDraw(aim - (d.aimPosition - d.cursorPosition)), true);
        }
        return d.currentGameState == Darts.GameState.Charging && d.chargeDirection < 0
            && d.chargeTime > 0.02f && HoldLeft();
    }

    private bool Crane(CraneGame game)
    {
        var logic = game.GetObjectOfType<CraneGame.GameLogic>();
        var claw = game.GetObjectOfType<CraneGame.Claw>();
        if (logic == null || claw == null || logic.lives <= 0 || frame > 600) return false;
        var state = logic.GetCurrentState();
        if (op == "booth.right")
            return state == (frame == 1 ? ClawState.Idle : ClawState.MoveClawRight)
                && claw.position.X < value && claw.GetBounds().Right + 1 < logic.playArea.Right && HoldLeft();
        return state == (frame == 1 ? ClawState.WaitForMoveDown : ClawState.MoveClawDown)
            && (frame == 1 || claw.position.Y < value && claw.GetBounds().Bottom + 1 < logic.playArea.Bottom) && HoldLeft();
    }

    private bool Shoot(TargetGame game)
    {
        if (owner.CurrentTool is not Slingshot sling || sling != owner.TemporaryItem || frame > 240 ||
            Clock(game, "showResultsTimer") is not < 0 || Clock(game, "gameEndTimer") is not > 0) return false;
        var origin = sling.GetShootOrigin(owner);
        if (target == null)
        {
            if (owner.UsingTool || Clock(game, "gameEndTimer") is not > 1200) return false;
            float nearest = float.MaxValue;
            foreach (var t in game.targets)
            {
                if (t.Position.X <= TargetGame.Target.spawnLeftPosition || t.Position.X >= TargetGame.Target.spawnRightPosition) continue;
                float distance = Math.Abs(t.Position.Center.X - origin.X);
                if (distance < nearest) { target = t; nearest = distance; }
            }
            if (target == null) return true;
            lastX = target.Position.Center.X;
        }
        else if (!owner.UsingTool || !game.targets.Contains(target)) return false;
        var center = target.Position.Center;
        var aim = new Vector2(center.X, center.Y);
        aim.X += (center.X - lastX) * Vector2.Distance(origin, aim) / 20;
        lastX = center.X;
        if (Game1.options.useLegacySlingshotFiring)
            aim = owner.getStandingPosition() + (owner.UsingTool ? origin - aim : Vector2.Zero);
        bool hold = !owner.UsingTool || sling.canPlaySound;
        return Cursor(aim - new Vector2(Game1.viewport.X, Game1.viewport.Y), hold) && hold;
    }

    private bool Fish(FishingGame game)
    {
        if (game.gameDone || game.exit || frame > 2100 || owner.CurrentTool is not FishingRod rod
            || rod != owner.TemporaryItem) return false;
        if (op == "booth.walk")
        {
            if (frame > 150 || owner.UsingTool || Game1.activeClickableMenu != null ||
                Clock(game, "gameEndTimer") is not > 0) return false;
            var tile = owner.TilePoint;
            if (owner.FacingDirection == value && Fishable(tile.X + steps[value].X, tile.Y + steps[value].Y))
                return false;
            if (frame == 1)
            {
                if (owner.movementDirections.Count != 0) return false;
                walkKey = MoveKey(value);
                if (walkKey == Keys.None) return false;
                game.receiveKeyPress(walkKey);
            }
            return owner.movementDirections.Contains(value);
        }
        if (Game1.activeClickableMenu is BobberBar b)
        {
            bar ??= b;
            return bar == b && PressBar(b);
        }
        if (bar != null || rod.fishCaught || rod.pullingOutOfWater || Clock(game, "gameEndTimer") is not > 0) return false;
        if (frame == 1 && op == "booth.cast") return !owner.UsingTool && HoldLeft();
        if (rod.isTimingCast) return rod.castingPower >= .86f || HoldLeft();
        if (!hooked && rod.isNibbling && !rod.hit)
        {
            hooked = true;
            return HoldLeft();
        }
        return owner.UsingTool || rod.isFishing || rod.isCasting || rod.castedButBobberStillInAir || rod.hit;
    }
}
