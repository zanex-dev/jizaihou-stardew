param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$source = foreach ($name in 'Arcade.cs','ArcadePlay.cs','Admission.cs','Casino.cs','Budget.cs','Seats.cs') {
    [IO.File]::ReadAllText((Join-Path $PSScriptRoot $name))
}
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.Xml.ReaderWriter','System.Private.Xml','System.Text.Json','System.Memory',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile','System.ObjectModel') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
# 只在本进程建立空的局内对象。跳过游戏构造、资源加载、手柄和存档，执行真实输入读取方法。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Minigames;
using StardewValley.Menus;
using Gun = StardewValley.Minigames.AbigailGame;

namespace StardewBridge;
public static class ArcadeCases
{
    private static Arcade a = new();
    private const BindingFlags Instance = BindingFlags.NonPublic | BindingFlags.Instance;
    private static T Empty<T>() => (T)RuntimeHelpers.GetUninitializedObject(typeof(T));
    private static void Set(object obj, string field, object value) =>
        obj.GetType().GetField(field, Instance).SetValue(obj, value);
    private static void GameField(string name, object value) =>
        typeof(Game1).GetField(name, BindingFlags.NonPublic | BindingFlags.Static).SetValue(null, value);
    private static void Check(bool ok, string title) { if (!ok) throw new Exception(title); }
    private static JsonElement Snapshot() => JsonSerializer.SerializeToElement(a.Read());
    private static JsonElement Find(string op, string label="")
    {
        foreach (var row in Snapshot().GetProperty("actions").EnumerateArray())
            if (row.GetProperty("op").GetString() == "arcade." + op && row.GetProperty("label").GetString().Contains(label))
            {
                Check(row.GetProperty("confirm").GetBoolean(), "confirmation");
                return row.GetProperty("args");
            }
        throw new Exception("missing button: " + op + " " + label);
    }
    private static void Frame(params Keys[] real)
    {
        Game1.input.GetType().GetProperty("KeyboardState").SetValue(Game1.input, new KeyboardState(real));
        a.Tick();
    }
    private static void AfterFrame()
    {
        a.AfterTick();
        Check(Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "frame restored before next SMAPI sample");
    }
    private static bool ChallengeOffered() => Snapshot().GetRawText().Contains("arcade.challenge");

    private static void Challenge()
    {
        var row = Find("challenge", "整局挑战");
        Check(a.Run("arcade.challenge", row).Contains("108000") && a.Busy, "one confirmed challenge with a frame cap");
        Check(Snapshot().GetProperty("actions").GetArrayLength() == 0, "no other input while playing");
    }

    private static void PrairieRun(Gun gun, Gun.CowboyMonster monster, HashSet<Gun.GameKeys> held, MethodInfo input)
    {
        int lives = gun.lives;
        var oldMap = Gun.map;
        var oldShots = Gun.enemyBullets;
        var oldLoot = Gun.powerups;
        try
        {
            Gun.map = new int[16,16];
            for (int x=0; x<16; x++) for (int y=0; y<16; y++) Gun.map[x,y] = Gun.MAP_DESERT;
            Gun.enemyBullets = new();
            Gun.powerups = new();
            gun.activePowerups = new();
            gun.storeItems = new();
            gun.playerPosition = new(360,360);
            gun.playerBoundingBox = new(372,372,24,24);
            gun.lives = 3;
            gun.heldItem = null;
            monster.position = new Rectangle(430,360,48,48);
            Gun.onStartMenu = true;
            Challenge();
            Frame();
            Check(a.Busy && Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "native intro waits");
            AfterFrame();
            Gun.onStartMenu = false;
            Frame();
            held.Clear();
            input.Invoke(gun, null);
            Check(held.Contains(Gun.GameKeys.ShootRight) && held.Contains(Gun.GameKeys.MoveLeft),
                "fire while backing away from a close enemy");
            AfterFrame();
            foreach (Gun.CowboyMonster boss in new Gun.CowboyMonster[]{Empty<Gun.Outlaw>(), Empty<Gun.Dracula>()})
            {
                boss.health = 0;
                boss.position = new Rectangle(360,624,48,48);
                Gun.monsters[0] = boss;
                Frame();
                Check(Game1.input.GetKeyboardState().IsKeyDown(Keys.Down), "a boss still needs the finishing shot at 0 HP");
                AfterFrame();
            }
            Gun.monsters[0] = monster;
            // 真实关卡中，角色与商品列对齐但商人挡在正下方时仍要找侧路。
            Gun.merchantShopOpen = Gun.shopping = Gun.waitingForPlayerToMoveDownAMap = true;
            gun.playerPosition = new(406,204);
            gun.playerBoundingBox = new(418,216,24,24);
            gun.merchantBox = new(384,240,48,48);
            gun.coins = 10;
            gun.storeItems.Add(new Rectangle(408,288,48,48), Gun.ITEM_FIRESPEED1);
            Frame();
            Check(Game1.input.GetKeyboardState().GetPressedKeyCount()>0, "route around the merchant from above");
            AfterFrame();
            Gun.merchantShopOpen = Gun.shopping = Gun.waitingForPlayerToMoveDownAMap = false;
            Gun.deathTimer = 100;
            Frame();
            Check(a.Busy && Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "wait through death");
            AfterFrame();
            Gun.deathTimer = 0;
            Gun.gameOver = true;
            Frame();
            Check(!a.Busy && !ChallengeOffered() && !Game1.input.GetKeyboardState().IsKeyDown(Keys.Space),
                "game over never starts a retry");
            AfterFrame();
            Gun.gameOver = false;
            Challenge();
            Frame(Keys.K);
            Check(!a.Busy && Game1.input.GetKeyboardState().IsKeyDown(Keys.K), "challenge yields to keyboard input");
            Frame();
            Challenge();
            Gun.endCutscene = true;
            Frame();
            Check(!a.Busy && !ChallengeOffered(), "no new game plus");
        }
        finally
        {
            gun.lives = lives;
            Gun.onStartMenu = Gun.gameOver = Gun.endCutscene = false;
            Gun.deathTimer = 0;
            Gun.map = oldMap;
            Gun.enemyBullets = oldShots;
            Gun.powerups = oldLoot;
        }
    }

    private sealed class Room : GameLocation
    {
        public IMinigame game;
        public string mode;
        public override bool answerDialogueAction(string action, string[] args)
        {
            Check(action == mode, "native arcade response");
            GameField("_currentMinigame", game);
            return true;
        }
    }
    private static void Open(DialogueBox box, IMinigame game, string mode, string text)
    {
        GameField("_currentMinigame", null);
        var room = (Room)Game1.currentLocation;
        room.game = game;
        room.mode = mode;
        Game1.dialogueUp = true;
        box.transitioning = false;
        box.width = 600;
        int y = 48 + StardewValley.BellsAndWhistles.SpriteText.getHeightOfString(box.dialogues[0], box.width - 16);
        for (int i = 0; i < box.responses.Length; i++)
        {
            var row = box.responses[i];
            int height = StardewValley.BellsAndWhistles.SpriteText.getHeightOfString(row.responseText, box.width - 16);
            box.responseCC[i] = new ClickableComponent(new Rectangle(0, y, box.width, height), row.responseKey);
            y += height + 16;
        }
        a.Run("arcade.mode", Find("mode", text));
        Check(Game1.currentMinigame == game && Admission.InExitDialogue(game), "arcade launched with native outro");
    }

    public static void Run(Type inputType)
    {
        var previous = Game1.game1;
        var previousInput = Game1.input;
        var previousGame = Game1.currentMinigame;
        var previousMenu = Game1.activeClickableMenu;
        var previousPlayer = Game1.player;
        var previousSounds = Game1.sounds;
        var previousBank = Game1.soundBank;
        var previousDialogue = Game1.dialogueUp;
        var previousMonsters = Gun.monsters;
        try
        {
            GameField("_currentMinigame", null);
            GameField("_activeClickableMenu", null);
            GameField("_player", Empty<Farmer>());
            Game1.sounds = new StardewValley.Audio.SoundsHelper();
            Game1.soundBank = new DummySoundBank();
            Gun.monsters = new();
            Exercise(inputType);
        }
        finally
        {
            Game1.game1 = previous;
            Game1.input = previousInput;
            GameField("_currentMinigame", previousGame);
            GameField("_activeClickableMenu", previousMenu);
            GameField("_player", previousPlayer);
            Game1.sounds = previousSounds;
            Game1.soundBank = previousBank;
            Game1.dialogueUp = previousDialogue;
            Gun.monsters = previousMonsters;
            Gun.merchantShopOpen = false;
        }
    }

    private static void Exercise(Type inputType)
    {
        Game1.game1 = Empty<Game1>();
        GC.SuppressFinalize(Game1.game1);
        Game1.game1.instanceOptions = Empty<Options>();
        Game1.options.useToolButton = Game1.options.actionButton = Array.Empty<InputButton>();
        Game1.game1.instanceGameLocation = Empty<Room>();
        Game1.input = (InputState)Activator.CreateInstance(inputType);
        Check(a.Read() == null, "unrelated screen");
        var box = Empty<DialogueBox>();
        GameField("_activeClickableMenu", box);
        box.isQuestion = true;
        box.dialogues = new() { "Ready?" };
        box.characterIndexInDialogue = 5;
        box.responseCC = new() { null, null, null };
        box.responses = new[] { new Response("Progress","闯关"), new Response("Endless","无尽"), new Response("Exit","退出") };
        Game1.currentLocation.lastQuestionKey = "MinecartGame";
        Find("mode", "无尽");
        box.characterIndexInDialogue = 1;
        Check(a.Read() == null, "click would only reveal the question");
        box.characterIndexInDialogue = 5;
        box.safetyTimer = 1;
        Check(a.Read() == null, "dialogue locked");
        box.safetyTimer = 0;
        Game1.currentLocation.lastQuestionKey = "CowboyGame";
        Check(a.Read() == null, "unknown responses");
        box.responses[0] = new Response("Continue","继续");
        box.responses[1] = new Response("NewGame","覆盖");
        Check(Snapshot().GetProperty("actions").GetArrayLength() == 2 && !Snapshot().GetRawText().Contains("NewGame"), "preserve progress");
        var gun = Empty<Gun>();
        GameField("_currentMinigame", gun);
        gun.SetupBinds();
        box.transitioning = true;
        Check(a.Read() == null, "unbound arcade dialogue");
        Open(box, gun, "CowboyGame_Continue", "继续");
        Check(a.Read() != null, "native cowboy entry outro");
        var held = new HashSet<Gun.GameKeys>();
        Set(gun, "_buttonHeldState", held);
        var update = typeof(Gun).GetMethod("_UpdateInput", Instance);
        var monster = Empty<Gun.CowboyMonster>();
        monster.health = 1;
        monster.position = new Rectangle(90,10,20,20);
        Gun.monsters.Add(monster);
        var move = Find("moveFire","向左走并追射 · 18");
        Check(move.GetRawText() == Find("moveFire","向左走并追射 · 18").GetRawText(), "stable between snapshots");
        a.Run("arcade.moveFire",move);
        for (int i=0; i<18; ++i)
        {
            Frame();
            held.Clear();
            update.Invoke(gun, null);
            AfterFrame();
            Check(held.SetEquals(new[] { Gun.GameKeys.MoveLeft, Gun.GameKeys.ShootRight }), "native move and fire");
        }
        Frame();
        Check(!a.Busy && Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "timed release");
        a.Run("arcade.moveFire", move);
        GameField("_activeClickableMenu", Empty<DialogueBox>());
        Frame();
        Check(!a.Busy && a.Read() == null, "unrelated menu interrupts firing");
        GameField("_activeClickableMenu", null);
        var secondInput = (InputState)Activator.CreateInstance(inputType);
        a.Run("arcade.aim", Find("aim","120"));
        monster.position = new Rectangle(40,40,20,20);
        Frame();
        held.Clear();
        update.Invoke(gun, null);
        AfterFrame();
        Check(held.SetEquals(new[] { Gun.GameKeys.ShootDown, Gun.GameKeys.ShootRight }), "native diagonal");
        Check(secondInput.GetKeyboardState().GetPressedKeyCount() == 0, "other input state untouched");
        monster.invisible = true;
        Frame();
        Check(Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "invisible target");
        a.Stop();
        monster.invisible = false;
        a.Run("arcade.moveFire",move);
        Frame();
        Game1.input.GetType().GetProperty("KeyboardState").SetValue(Game1.input, new KeyboardState(Keys.Z));
        a.AfterTick();
        Check(Game1.input.GetKeyboardState().IsKeyDown(Keys.Z), "preserve subsequent input");
        a.Stop();
        Frame();
        gun.heldItem = Empty<Gun.CowboyPowerup>();
        gun.heldItem.which = Gun.POWERUP_SPEED;
        var item = Find("item");
        gun.heldItem.which = Gun.POWERUP_NUKE;
        a.Run("arcade.item",item);
        Check(!a.Busy, "powerup changed");
        a.Run("arcade.moveFire",move);
        Check(a.Busy, "firing before merchant arrives");
        Gun.merchantShopOpen = true;
        Frame();
        Check(!a.Busy && Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "merchant boundary");
        a.Run("arcade.moveFire",move);
        Check(!a.Busy, "stale operation");
        Gun.merchantShopOpen = false;
        a.Run("arcade.moveFire",move);
        Frame(Keys.W);
        Check(!a.Busy && Game1.input.GetKeyboardState().IsKeyDown(Keys.W), "manual takeover");
        Frame();
        PrairieRun(gun, monster, held, update);
        Challenge();
        var owner = Game1.input;
        Game1.input = secondInput;
        Frame();
        Check(!a.Busy && secondInput.GetKeyboardState().GetPressedKeyCount() == 0, "challenge cannot change input owner");
        Game1.input = owner;
        a.Run("arcade.moveFire",move);
        Check(a.Busy, "firing before scene change");
        var cart = Empty<MineCart>();
        GameField("_currentMinigame", cart);
        Frame();
        Check(!a.Busy && Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "new minigame");

        Set(cart, "gameMode", MineCart.infiniteMode);
        Game1.currentLocation.lastQuestionKey = "MinecartGame";
        box.responses[0] = new Response("Progress","闯关");
        box.responses[1] = new Response("Endless","无尽");
        GameField("_activeClickableMenu", box);
        Check(a.Read() == null, "no reused permission for another arcade game");
        Open(box, Empty<MineCart>(), "MinecartGame_Progress", "闯关");
        Open(box, cart, "MinecartGame_Endless", "无尽");
        Find("advance");
        cart.gameState = MineCart.GameStates.Ingame;
        var player = new MineCart.MineCartCharacter { enabled = true };
        Set(cart, "player", player);
        var pause = Find("pause");
        var controller = inputType.GetProperty("ControllerState");
        controller.SetValue(Game1.input, new GamePadState(Vector2.Zero, Vector2.Zero, 0, 0, Buttons.Back));
        Check(Game1.input.GetGamePadState().IsButtonDown(Buttons.Back), "controller input active");
        Check(a.Run("arcade.pause", pause).Contains("手动") && !cart.gamePaused,
            "do not send P when the native game would quit on Back");
        controller.SetValue(Game1.input, default(GamePadState));
        a.Run("arcade.jump", Find("jump"));
        var mouse = inputType.GetProperty("MouseState");
        mouse.SetValue(Game1.input, new MouseState(0,0,0,default,default,ButtonState.Pressed,default,default));
        Frame();
        Check(!a.Busy && !Game1.input.GetKeyboardState().IsKeyDown(Keys.Space), "right mouse takeover");
        mouse.SetValue(Game1.input, default(MouseState));
        foreach (var n in new[] { 5,24 })
        {
            a.Run("arcade.jump",Find("jump",n + " 帧"));
            for (int i=0; i<n; ++i)
            {
                Frame();
                cart.UpdateInput();
                AfterFrame();
                Check(cart.isJumpPressed, "native jump");
            }
            Frame();
            cart.UpdateInput();
            Check(!a.Busy && !cart.isJumpPressed, "native release");
        }
        var tracks = new Dictionary<int,List<MineCart.Track>>();
        Set(cart, "_tracks", tracks);
        cart.tileSize = 16;
        var track = Empty<MineCart.Track>();
        tracks[0] = new() { track };
        a.Run("arcade.gaps",Find("gaps"));
        Frame();
        cart.UpdateInput();
        AfterFrame();
        Check(a.Busy && !cart.isJumpPressed, "flat rail");
        tracks.Clear();
        Frame();
        cart.UpdateInput();
        AfterFrame();
        Check(a.Busy && cart.isJumpPressed, "gap");
        cart.deathTimer = 1;
        Frame();
        cart.UpdateInput();
        Check(!a.Busy && !cart.isJumpPressed, "death");
        cart.deathTimer = 0;
        var jump = Find("jump");
        cart.gamePaused = true;
        a.Run("arcade.jump",jump);
        Check(!a.Busy, "paused");
        cart.gamePaused = false;
        a.Run("arcade.jump", Find("jump"));
        a.Stop();
        Frame();
        cart.UpdateInput();
        Check(!a.Busy && !cart.isJumpPressed, "cancel before tick");
        CartRun(cart, player, tracks);
    }

    private static void CartRun(MineCart cart, MineCart.MineCartCharacter player, Dictionary<int,List<MineCart.Track>> tracks)
    {
        foreach (int mode in new[]{MineCart.progressMode, MineCart.infiniteMode})
        {
            Set(cart, "gameMode", mode);
            Set(cart, "gameOver", false);
            cart.gameState = MineCart.GameStates.Title;
            cart.pauseBeforeTitleFadeOutTimer = 0;
            Challenge();
            Frame();
            cart.UpdateInput();
            AfterFrame();
            Check(a.Busy && cart.pauseBeforeTitleFadeOutTimer > 0, "start through native title input");
            foreach (var scene in new[]{ MineCart.GameStates.Map, MineCart.GameStates.Cutscene, MineCart.GameStates.FruitsSummary })
            {
                cart.gameState = scene;
                Frame();
                cart.UpdateInput();
                AfterFrame();
                Check(a.Busy && !cart.isJumpPressed, "let transitions advance without jumping");
            }
            cart.gameState = MineCart.GameStates.Ingame;
            cart.deathTimer = 20;
            Frame();
            cart.UpdateInput();
            AfterFrame();
            Check(a.Busy && !cart.isJumpPressed, "no jump during respawn");
            cart.deathTimer = 0;
            Set(cart,"gameOver", true);
            Frame();
            Check(!a.Busy && !ChallengeOffered(), "never drive a second round");
            AfterFrame();
        }
        Set(cart, "gameOver", false);
        Set(cart, "gameMode", MineCart.progressMode);
        player.Initialize(cart);
        player.position = new Vector2(4,94);
        player.velocity = new Vector2(120,0);
        for (int i=0; i<30; i++)
        {
            if (i is 4 or 5 or 6 or 11 or 12) continue;
            var t = Empty<MineCart.Track>();
            t.position = new(i*16, i is >=7 and <11 ? 80 : 96);
            tracks[i] = new(){t};
        }
        Challenge();
        int presses = 0;
        for (int n=0; n<170; n++)
        {
            bool last = cart.isJumpPressed;
            Frame();
            cart.UpdateInput();
            AfterFrame();
            if (cart.isJumpPressed && !last) presses++;
            player.Update(1f/60);
            Check(a.Busy && player.position.Y < 115, "survive multiple gaps using actual cart physics");
        }
        Check(presses >= 2 && player.position.X > 330 && player.IsGrounded(), "land on the far side after different heights");
        Set(cart, "currentTheme", MineCart.heavenlyArea);
        tracks[22][0].trackType = MineCart.Track.TrackType.SlimeUpSlope;
        bool avoided = false;
        for (int i=0; i<5 && !avoided; i++)
        {
            Frame();
            cart.UpdateInput();
            AfterFrame();
            player.Update(1f/60);
            avoided = cart.isJumpPressed;
        }
        Check(avoided, "jump before the slime slows the kart");
        a.Stop();
        cart.UpdateInput();
        Check(!cart.isJumpPressed, "released before spring");
        Set(cart, "currentTheme", MineCart.mushroomArea);
        Set(cart, "levelsBeat", 4);
        Check(Snapshot().GetProperty("levels").GetInt32()==4 && Snapshot().GetProperty("theme").GetInt32()==9,
            "expose real progress separate from score");
        tracks[22][0].trackType = MineCart.Track.TrackType.Straight;
        for (int i=23;i<28;i++) tracks.Remove(i);
        player.position = new(354,94);
        player.Bounce(.15f);
        Challenge();
        Frame();
        Check(Game1.input.GetKeyboardState().IsKeyDown(Keys.Space), "extend a spring bounce across a long gap");
        AfterFrame();
        cart.gamePaused = true;
        Frame();
        Check(!a.Busy && !ChallengeOffered(), "honour pause");
        cart.gamePaused = false;
        Challenge();
        cart.gameState = MineCart.GameStates.Title;
        Frame();
        Check(!a.Busy && !Game1.input.GetKeyboardState().IsKeyDown(Keys.Space), "unexpected return to title ends run");
        RepeatedFall(cart, tracks);
    }

    private static void RepeatedFall(MineCart cart, Dictionary<int,List<MineCart.Track>> tracks)
    {
        var player = new MineCart.MineCartCharacter { enabled = true };
        player.Initialize(cart);
        player.ForceGrounded();
        player.velocity = new(120,0);
        Set(cart, "player", player);
        Set(cart, "currentTheme", MineCart.heavenlyArea);
        cart.gameState = MineCart.GameStates.Ingame;
        tracks.Clear();
        var slime = Empty<MineCart.Track>();
        slime.position = new(192,192);
        slime.trackType = MineCart.Track.TrackType.SlimeUpSlope;
        tracks[12] = new(){slime};
        bool Step()
        {
            Frame();
            cart.UpdateInput();
            AfterFrame();
            Check(a.Busy, "keep only the original challenge alive");
            return cart.isJumpPressed;
        }
        void Fall(float x)
        {
            player.position = new(x,250);
            Step();
            cart.deathTimer = 2;
            Check(!Step() && !Step(), "count a fall once and release input during respawn");
            cart.deathTimer = 0;
        }
        var start = new Vector2(194,188);
        player.position = start;
        Challenge();
        Check(Step(), "normal attempt avoids a slow slope");
        Fall(282);
        player.position = start;
        Check(Step(), "one missed jump does not change the course");
        Fall(288);
        player.position = start;
        Check(!Step(), "after repeated falls move closer instead of wasting a life on the same jump");
        player.position = new(211,171);
        Check(Step(), "take off before the rear wheel leaves the slope");
        Fall(286);
        Set(cart,"currentTheme",MineCart.mushroomArea);
        var first = new MineCart.BalanceTrack(MineCart.Track.TrackType.MushroomLeft,false);
        first.position = new(192,192);
        var second = new MineCart.BalanceTrack(MineCart.Track.TrackType.MushroomLeft,false);
        second.position = new(272,192);
        first.connectedTracks.Add(first);
        first.counterBalancedTracks.Add(second);
        tracks[12] = new(){first};
        tracks[17] = new(){second};
        player.position = new(194,190);
        Check(!Step(), "wait for the other mushroom to rise before jumping");
        player.position = new(211,190);
        Check(Step(), "never wait past the last safe takeoff point on a moving platform");
        Fall(290);
        Set(cart,"currentTheme",MineCart.sunsetArea);
        tracks.Clear();
        var high = Empty<MineCart.Track>();
        high.position = new(192,48);
        var low = Empty<MineCart.Track>();
        low.position = new(288,176);
        tracks[12] = new(){high};
        tracks[18] = new(){low};
        player.position = new(211,46);
        for (int i=0; i<60 && player.position.X<305; i++)
        {
            Check(!Step(), "roll down without a grace jump when every jump overshoots the lower rail");
            player.Update(1f/60);
        }
        Check(player.IsGrounded() && player.position.Y == 174, "land on the low rail in native physics");
        Fall(520);
        Fall(522);
        Set(cart,"currentTheme",MineCart.lavaArea);
        tracks.Clear();
        var approach = Empty<MineCart.Track>();
        approach.position = new(496,80);
        var slope = Empty<MineCart.Track>();
        slope.position = new(512,80);
        slope.trackType = MineCart.Track.TrackType.UpSlope;
        var landing = Empty<MineCart.Track>();
        landing.position = new(624,64);
        tracks[31] = new(){approach};
        tracks[32] = new(){slope};
        tracks[39] = new(){landing};
        var rock = new MineCart.FallingBoulder { enabled = true, position = new(520,41.25f) };
        Set(cart, "_entities", new List<MineCart.Entity>{rock});
        player.position = new(495.99857f,78);
        var time = Game1.currentGameTime;
        Game1.currentGameTime = new GameTime(TimeSpan.Zero,TimeSpan.FromTicks(166666));
        try
        {
            bool early = false;
            for (int i=0; i<3 && !early; i++)
            {
                early = Step();
                player.position.X += 2;
                rock.position.Y += 1.6f;
            }
            Check(early, "rise over the falling boulder while a top bounce is possible");
        }
        finally { Game1.currentGameTime = time; }
        cart.gameState = MineCart.GameStates.Map;
        Check(!Step(), "clear miss history on the level map");
        cart.gameState = MineCart.GameStates.Ingame;
        Set(cart, "currentTheme", MineCart.heavenlyArea);
        tracks.Clear();
        tracks[12] = new(){slime};
        player.position = start;
        Check(Step(), "do not change a jump on a new level at the same X");
        a.Stop();
    }
}
'@
$trees = foreach ($code in ($source + $fixture)) { [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code) }
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('ArcadeCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$buffer = [IO.MemoryStream]::new()
$result = $build.Emit($buffer)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Arcade compilation failed' }
foreach ($name in 'MonoGame.Framework','StardewValley.GameData','xTile','Stardew Valley','StardewModdingAPI') {
    $dll = [Reflection.Assembly]::LoadFrom((Join-Path $Game "$name.dll"))
}
$checks = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.ArcadeCases')
$checks::Run($dll.GetType('StardewModdingAPI.Framework.Input.SInputState', $true))
Write-Output 'Arcade passed offline with actual SMAPI input, Prairie King _UpdateInput and MineCart.UpdateInput.'
