param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Arcade.cs'))
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.Xml.ReaderWriter','System.Private.Xml','System.Text.Json','System.Memory',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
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

    public static void Run(Type inputType)
    {
        var previous = Game1.game1;
        var previousInput = Game1.input;
        var previousGame = Game1.currentMinigame;
        var previousMenu = Game1.activeClickableMenu;
        var previousMonsters = Gun.monsters;
        try
        {
            GameField("_currentMinigame", null);
            GameField("_activeClickableMenu", null);
            Gun.monsters = new();
            Exercise(inputType);
        }
        finally
        {
            Game1.game1 = previous;
            Game1.input = previousInput;
            GameField("_currentMinigame", previousGame);
            GameField("_activeClickableMenu", previousMenu);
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
        Game1.game1.instanceGameLocation = Empty<GameLocation>();
        Game1.input = (InputState)Activator.CreateInstance(inputType);
        Check(a.Read() == null, "unrelated screen");
        var box = Empty<DialogueBox>();
        GameField("_activeClickableMenu", box);
        box.isQuestion = true;
        box.responseCC = new() { null, null, null };
        box.responses = new[] { new Response("Progress","闯关"), new Response("Endless","无尽"), new Response("Exit","退出") };
        Game1.currentLocation.lastQuestionKey = "MinecartGame";
        Find("mode", "无尽");
        box.safetyTimer = 1;
        Check(a.Read() == null, "dialogue locked");
        box.safetyTimer = 0;
        Game1.currentLocation.lastQuestionKey = "CowboyGame";
        Check(a.Read() == null, "unknown responses");
        box.responses[0] = new Response("Continue","继续");
        box.responses[1] = new Response("NewGame","覆盖");
        Check(Snapshot().GetProperty("actions").GetArrayLength() == 2 && !Snapshot().GetRawText().Contains("NewGame"), "preserve progress");
        GameField("_activeClickableMenu", null);

        var gun = Empty<Gun>();
        GameField("_currentMinigame", gun);
        gun.SetupBinds();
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
        gun.heldItem = Empty<Gun.CowboyPowerup>();
        gun.heldItem.which = Gun.POWERUP_SPEED;
        var item = Find("item");
        gun.heldItem.which = Gun.POWERUP_NUKE;
        a.Run("arcade.item",item);
        Check(!a.Busy, "powerup changed");
        a.Run("arcade.moveFire",move);
        Gun.merchantShopOpen = true;
        Frame();
        Check(!a.Busy && Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "merchant boundary");
        a.Run("arcade.moveFire",move);
        Check(!a.Busy, "stale operation");
        Gun.merchantShopOpen = false;
        a.Run("arcade.moveFire",move);
        Frame(Keys.W);
        Check(!a.Busy && Game1.input.GetKeyboardState().IsKeyDown(Keys.W), "manual takeover");
        a.Run("arcade.moveFire",move);
        var cart = Empty<MineCart>();
        GameField("_currentMinigame", cart);
        Frame();
        Check(!a.Busy && Game1.input.GetKeyboardState().GetPressedKeyCount() == 0, "new minigame");

        Set(cart, "gameMode", MineCart.infiniteMode);
        Find("advance");
        cart.gameState = MineCart.GameStates.Ingame;
        var player = new MineCart.MineCartCharacter { enabled = true };
        Set(cart, "player", player);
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
    }
}
'@
$trees = foreach ($code in $source,$fixture) { [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code) }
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
