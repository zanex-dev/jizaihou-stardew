using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Minigames;
using Gun = StardewValley.Minigames.AbigailGame;

namespace StardewBridge;

internal sealed partial class Arcade
{
    private sealed record Choice(string Op, string Label, string Key, Func<string> Run);
    private readonly List<Choice> choices = new();
    private IMinigame target;
    private Func<Keys[]> nextKeys;
    private PropertyInfo keyboard;
    private InputState injected, owner;
    private KeyboardState before, pressed;
    private string stage;
    private int remaining;
    private bool challenge;
    private const int ChallengeFrames = 108000;

    public bool Busy => remaining > 0;

    // 两台机器在 tick 内轮询本席按键。只在这一帧的 UpdateTicking 到 UpdateTicked 之间按住。
    private string Hold(int frames, Func<Keys[]> keys, bool wholeGame = false)
    {
        keyboard = Game1.input.GetType().GetProperty("KeyboardState");
        if (keyboard?.CanWrite != true || keyboard.PropertyType != typeof(KeyboardState))
            return "当前输入接口不支持本席逐帧按键，请在游戏内操作";
        target = Game1.currentMinigame;
        owner = Game1.input;
        challenge = wholeGame;
        stage = Stage(target);
        nextKeys = keys;
        remaining = frames;
        return $"已安排本席输入，最多 {frames} 帧，请核对游戏读数";
    }

    private static bool ManualInput()
    {
        var input = Game1.input;
        var pad = input.GetGamePadState();
        var mouse = input.GetMouseState();
        return input.GetKeyboardState().GetPressedKeyCount() != 0 ||
            mouse.LeftButton == ButtonState.Pressed || mouse.RightButton == ButtonState.Pressed ||
            pad.ThumbSticks.Left.LengthSquared() > 0.04f || pad.ThumbSticks.Right.LengthSquared() > 0.04f ||
            pad.Buttons != default || pad.DPad != default || pad.Triggers.Left > 0.2f || pad.Triggers.Right > 0.2f;
    }

    public void Tick()
    {
        if (!Busy) return;
        var input = Game1.input;
        if (input != owner || Game1.currentMinigame != target ||
            Game1.activeClickableMenu != null && !Admission.InExitDialogue(target) ||
            Game1.IsChatting || Game1.textEntry != null || (challenge ? Game1.eventUp : Stage(target) != stage) || ManualInput())
        {
            Stop();
            return;
        }
        var keys = nextKeys();
        if (keys == null)
        {
            Stop();
            return;
        }
        if (keys.Length > 0)
        {
            before = input.GetKeyboardState();
            pressed = new KeyboardState(keys);
            keyboard.SetValue(input, pressed);
            injected = input;
        }
        if (--remaining == 0) Stop();
    }

    public void AfterTick()
    {
        // 失焦后 SMAPI 可能跳过下帧采样。保留其他模组随后写入的输入。
        if (injected == null) return;
        var input = injected;
        injected = null;
        if (Game1.input == input && input.GetKeyboardState() == pressed)
            keyboard.SetValue(input, before);
    }

    public void Stop()
    {
        remaining = 0;
        owner = null;
        challenge = false;
        target = null;
        nextKeys = null;
    }

    private void Offer(string op, string label, string key, Func<string> run)
    {
        if (!Busy) choices.Add(new("arcade." + op, label, key, run));
    }

    private object Rows() => choices.ConvertAll(c =>
        new { op = c.Op, label = c.Label, confirm = true, args = new { key = c.Key } });

    public string Run(string op, JsonElement args)
    {
        Read();
        // 赛车原版先查手柄 Back 再查 P。本人已在操作时，发送暂停键也可能直接退出。
        if (ManualInput()) return "本席正在手动操作，未发送街机输入";
        if (args.ValueKind == JsonValueKind.Object && args.TryGetProperty("key", out var k) &&
            k.ValueKind == JsonValueKind.String && choices.Find(c => c.Op == op && c.Key == k.GetString()) is { } choice)
            return choice.Run();
        return "本局、阶段或选项已变化，请刷新街机";
    }

    public object Read()
    {
        choices.Clear();
        if (Game1.IsChatting || Game1.textEntry != null) return null;
        if (Game1.currentMinigame == null) return ModeMenu();
        var game = Game1.currentMinigame;
        if (Game1.activeClickableMenu != null && !Admission.InExitDialogue(game)) return null;
        var phase = Stage(game);
        var key = $"{RuntimeHelpers.GetHashCode(game)}:{phase}";
        if (game is Gun gun) return Prairie(gun, phase, key + $":{Gun.whichWave}:{gun.lives}");
        if (game is MineCart cart) return Kart(cart, phase, key);
        return null;
    }

    private object ModeMenu()
    {
        if (Game1.activeClickableMenu is not DialogueBox box || !box.isQuestion || box.characterDialogue != null ||
            box.GetChildMenu() != null ||
            box.transitioning || box.safetyTimer > 0 || box.responses?.Length != 3 || box.responseCC?.Count != 3 ||
            box.characterIndexInDialogue < box.getCurrentString().Length - 1 ||
            Game1.eventUp || Game1.currentLocation?.afterQuestion != null) return null;
        var question = Game1.currentLocation?.lastQuestionKey;
        bool kart = question == "MinecartGame";
        if ((!kart && question != "CowboyGame") || box.responses[0].responseKey != (kart ? "Progress" : "Continue") ||
            box.responses[1].responseKey != (kart ? "Endless" : "NewGame") || box.responses[2].responseKey != "Exit")
            return null;
        for (int i = 0; i < box.responses.Length; i++)
        {
            int index = i;
            var row = box.responses[index];
            if (row.responseKey == "NewGame") continue; // 覆盖已有进度由本人决定。
            Offer("mode", row.responseText, $"{RuntimeHelpers.GetHashCode(box)}:{question}:{row.responseKey}", () =>
            {
                var point = box.responseCC[index].bounds.Center;
                box.performHoverAction(point.X, point.Y);
                if (box.selectedResponse != index) return "没有选中指定模式，请在游戏内确认";
                box.receiveLeftClick(point.X, point.Y);
                if (kart ? Game1.currentMinigame is MineCart : Game1.currentMinigame is Gun) Admission.Remember(box);
                return "已点击「" + row.responseText + "」，请核对街机画面";
            });
        }
        return new { status = kart ? "祝尼魔赛车 · 选择模式" : "草原之王 · 覆盖进度请本人操作", question, actions = Rows() };
    }

    // 赛车只有部分读数公开，缺少关键状态时不发跳跃。
    private static object Field(MineCart cart, string name) =>
        typeof(MineCart).GetField(name, BindingFlags.NonPublic | BindingFlags.Instance)?.GetValue(cart);

    private static string Stage(IMinigame game)
    {
        if (game is Gun gun)
        {
            if (gun.quit || gun.fadethenQuitTimer > 0 || Gun.endCutscene) return "结束中";
            if (Gun.gameOver) return "本局结束";
            if (Gun.onStartMenu || gun.gamerestartTimer > 0 || Gun.startTimer > 0) return "准备中";
            if (Gun.shopping || Gun.merchantShopOpen) return "商店，请本人操作";
            if (Gun.deathTimer > 0 || Gun.scrollingMap || Gun.gopherTrain || gun.motionPause > 0) return "等待恢复";
            return "作战中";
        }
        if (game is not MineCart cart) return null;
        if (cart.gamePaused) return "已暂停";
        if (cart.gameState == MineCart.GameStates.Title)
            return cart.pauseBeforeTitleFadeOutTimer == 0 && Field(cart, "screenDarkness") is 0f &&
                cart.fadeDelta <= 0 ? "标题" : "准备中";
        if (cart.gameState == MineCart.GameStates.Map) return "地图";
        if (cart.gameState == MineCart.GameStates.Cutscene) return "过场";
        if (cart.gameState == MineCart.GameStates.FruitsSummary) return "结算";
        if (Field(cart, "gameOver") is true) return "本局结束";
        if (Field(cart, "reachedFinish") is true) return "已到终点";
        return cart.gameState == MineCart.GameStates.Ingame && cart.deathTimer <= 0 &&
            Field(cart, "respawnCounter") is int wait && wait <= 0 && Field(cart, "gameOver") is false &&
            Field(cart, "reachedFinish") is false && Field(cart, "player") is MineCart.MineCartCharacter { enabled: true }
            ? "行驶中" : "等待恢复";
    }

    private object Prairie(Gun gun, string phase, string key)
    {
        if (!Game1.eventUp && !Gun.playingWithAbigail && gun.gamerestartTimer <= 0 &&
            gun.lives >= 0 && phase is not ("结束中" or "本局结束") && Gun.map is { Length: 256 })
            Offer("challenge", "整局挑战 · 自动移动射击、用局内道具和街机币升级，最多 30 分钟，结束不重开",
                key + ":" + gun.whichRound, () => StartPrairie(gun));
        if (phase == "作战中")
        {
            foreach (var n in new[] { 120, 480 })
                Offer("aim", $"原地追射最近的可见敌人 · {n} 帧", key + n, () => Hold(n, () => Aim(gun, Keys.None)));
            var binds = typeof(Gun).GetField("_binds", BindingFlags.Instance | BindingFlags.NonPublic)?
                .GetValue(gun) as Dictionary<Gun.GameKeys, List<Keys>>;
            foreach (var (name, direction, shot) in new[] { ("上", Gun.GameKeys.MoveUp, Keys.Up),
                ("右", Gun.GameKeys.MoveRight, Keys.Right), ("下", Gun.GameKeys.MoveDown, Keys.Down),
                ("左", Gun.GameKeys.MoveLeft, Keys.Left) })
            {
                Offer("fire", $"向{name}射击 · 45 帧", key + name, () => Hold(45, () => new[] { shot }));
                if (binds == null || !binds.TryGetValue(direction, out var bound) || bound.Count == 0) continue;
                var move = bound[0];
                if (move is Keys.None or Keys.Space or Keys.Enter or Keys.Escape) continue;
                Offer("move", $"向{name}走 · 16 帧", key + move, () => Hold(16, () => new[] { move }));
                foreach (var n in new[] { 18, 48 })
                    Offer("moveFire", $"向{name}走并追射 · {n} 帧", $"{key}:{move}:{n}", () => Hold(n, () => Aim(gun, move)));
            }
            if (gun.heldItem is { } item && Gun.zombieModeTimer <= 0)
            {
                string name = item.which switch
                {
                    Gun.POWERUP_SPREAD => "八向射击", Gun.POWERUP_RAPIDFIRE => "快速射击",
                    Gun.POWERUP_NUKE => "炸弹", Gun.POWERUP_ZOMBIE => "僵尸模式",
                    Gun.POWERUP_SPEED => "加速", Gun.POWERUP_SHOTGUN => "霰弹枪",
                    Gun.POWERUP_TELEPORT => "传送", Gun.POWERUP_SHERRIFF => "警长徽章", _ => null
                };
                if (name != null) Offer("item", $"消耗手持道具 · {name}", key + item.which, () => Hold(1, () => new[] { Keys.Space }));
            }
        }
        if (phase == "本局结束" && !Gun.playingWithAbigail)
        {
            if (gun.gameOverOption == Gun.option_retry)
                Offer("retry", "重新挑战", key, () => Hold(1, () => new[] { Keys.Space }));
            else Offer("up", "选中重新挑战", key, () => Hold(1, () => new[] { Keys.Up }));
        }
        if (!Gun.playingWithAbigail && phase is "作战中" or "本局结束" or "商店，请本人操作")
            Offer("exit", "退出草原之王", key, () => Hold(1, () => new[] { Keys.Escape }));
        return new
        {
            status = $"草原之王 · {(challenge && Gun.shopping ? "商店升级" : phase)} · 第 {Gun.whichWave + 1} 波 · 余命 {gun.lives} · 街机币 {gun.coins}" + ChallengeStatus(),
            phase, wave = Gun.whichWave, waveMs = Gun.waveTimer, gun.lives, gun.coins, gun.score,
            x = gun.playerPosition.X, y = gun.playerPosition.Y, enemies = Gun.monsters.Count,
            bullets = gun.bullets?.Count, powerup = gun.heldItem?.which, remaining, actions = Rows()
        };
    }

    private static Keys[] Aim(Gun gun, Keys move)
    {
        var keys = new List<Keys>(3);
        if (move != Keys.None) keys.Add(move);
        float best = float.MaxValue, x = 0, y = 0;
        foreach (var enemy in Gun.monsters)
        {
            if (enemy.invisible || enemy.health <= 0) continue;
            float dx = enemy.position.Center.X - gun.playerBoundingBox.Center.X;
            float dy = enemy.position.Center.Y - gun.playerBoundingBox.Center.Y;
            float d = dx * dx + dy * dy;
            if (d < best) (best, x, y) = (d, dx, dy);
        }
        if (Math.Abs(x) > Math.Abs(y) * 0.414f) keys.Add(x > 0 ? Keys.Right : Keys.Left);
        if (Math.Abs(y) > Math.Abs(x) * 0.414f) keys.Add(y > 0 ? Keys.Down : Keys.Up);
        return keys.ToArray();
    }

    private object Kart(MineCart cart, string phase, string key)
    {
        var player = Field(cart, "player") as MineCart.MineCartCharacter;
        var score = Field(cart, "score");
        var lives = Field(cart, "livesLeft");
        var levels = Field(cart, "levelsBeat");
        var theme = Field(cart, "currentTheme");
        var mode = Field(cart, "gameMode") switch { MineCart.infiniteMode => "无尽", MineCart.progressMode => "闯关", _ => "未知模式" };
        var progress = mode == "闯关" && theme is int t && t >= 0 ? $" · 已过 {levels} 关 · 余命 {lives}" : "";
        key += $":{mode}:{theme}:{lives}";
        if (!Game1.eventUp && !cart.gamePaused && mode != "未知模式" && Field(cart, "gameOver") is false &&
            theme is int track && track != MineCart.endingCutscene &&
            phase is "标题" or "地图" or "过场" or "行驶中" or "等待恢复" or "准备中" or "结算" or "已到终点")
            Offer("challenge", $"整局挑战 · {mode}模式，自动起跳和过关，最多 30 分钟，本局结束停手",
                key + ":" + levels, () => Hold(ChallengeFrames, new CartPlay(cart).Next, true));
        if (phase is "标题" or "地图" or "过场")
            Offer("advance", phase == "标题" ? "开始赛车" : "跳过当前" + phase, key, () => Hold(1, () => new[] { Keys.Space }));
        if (phase == "行驶中" && !cart.isJumpPressed)
        {
            Offer("jump", "短跳 · 5 帧", key + ":short", () => Hold(5, () => new[] { Keys.Space }));
            Offer("jump", "长跳 · 24 帧", key + ":long", () => Hold(24, () => new[] { Keys.Space }));
            Offer("gaps", "遇断轨或障碍尝试起跳 · 最多 480 帧", key, () =>
            {
                int hold = 0;
                return Hold(480, () =>
                {
                    if (player.IsGrounded() && !cart.isJumpPressed && NeedJump(cart, player)) hold = 24;
                    if (hold == 0) return Array.Empty<Keys>();
                    hold--;
                    return new[] { Keys.Space };
                });
            });
        }
        if (cart.CanPause() && !Game1.options.gamepadControls)
            Offer("pause", cart.gamePaused ? "继续赛车" : "暂停赛车", key, () =>
            {
                cart.receiveKeyPress(Keys.P);
                return cart.gamePaused ? "赛车已暂停" : "赛车已继续";
            });
        Offer("exit", "退出祝尼魔赛车", key, () =>
        {
            cart.receiveKeyPress(Keys.Escape);
            return "已按退出键，请核对本局状态";
        });
        return new
        {
            status = $"祝尼魔赛车 · {mode} · {phase}{progress} · 得分 {score ?? "未知"} · 金币 {cart.coinCount}" + ChallengeStatus(),
            phase, mode, score, lives, levels, theme, cart.coinCount, cart.isJumpPressed, x = player?.position.X, y = player?.position.Y,
            grounded = player?.IsGrounded(), jumping = player?.IsJumping(), remaining, actions = Rows()
        };
    }

    private string ChallengeStatus() => challenge ? $" · 整局挑战剩余 {remaining} 帧，F7 全停" : "";

    private static bool NeedJump(MineCart cart, MineCart.MineCartCharacter player)
    {
        float edge = player.position.X + 5;
        var tracks = cart.GetTracksForXPosition(edge);
        if (tracks == null || !tracks.Exists(t => Math.Abs(t.GetYAtPoint(edge) - player.position.Y) <= 8)) return true;
        return cart.GetTracksForXPosition(edge + cart.tileSize)?.Exists(t => t.obstacle != null && t.obstacle.enabled) == true;
    }
}
