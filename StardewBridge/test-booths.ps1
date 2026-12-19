param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$trees = foreach ($name in 'Booths.cs','FairGames.cs') {
    $path = Join-Path $PSScriptRoot $name
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
        [IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile','System.ObjectModel') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$dependencies = foreach($name in 'Admission.cs','Casino.cs','Budget.cs','Seats.cs') {
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText((Join-Path $PSScriptRoot $name)))
}
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BoothCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]($trees+$dependencies),[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Booth compilation failed' }
Write-Output 'Booths and FairGames compiled against installed game and SMAPI.'

# 确认本机 SMAPI 的输入样本仍按帧覆盖。无需加载游戏进程或写入游戏目录。
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'smapi-internal\Mono.Cecil.dll'))
$smapi = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $Game 'StardewModdingAPI.dll'))
try {
    $state = $smapi.GetType('StardewModdingAPI.Framework.Input.SInputState')
    $prop = $state.Properties | Where-Object Name -eq MouseState
    $refresh = $state.Methods | Where-Object Name -eq TrueUpdate
    if (!$prop.SetMethod -or $refresh.Body.Instructions.Operand.Name -notcontains 'set_MouseState') {
        throw 'SMAPI per-frame mouse sample changed'
    }
} finally { $smapi.Dispose() }

# 用原生 MonoGame 的按键、向量和矩形。测试替身只记录输入，不执行游戏判分或领奖。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Minigames;
using StardewValley.Tools;
using StardewValley.Menus;

namespace StardewValley
{
    public class Input
    {
        public MouseState MouseState { get; private set; }
        public KeyboardState Keys;
        public KeyboardState KeyboardState {get=>Keys;private set=>Keys=value;}
        public KeyboardState GetKeyboardState() => Keys;
        public GamePadState Pad;
        public GamePadState GetGamePadState() => Pad;
        public void Override() => MouseState = new MouseState(78, 90, 40, ButtonState.Pressed, 0, 0, 0, 0);
        public MouseState GetMouseState() => MouseState;
        public void Refresh(ButtonState left = ButtonState.Released) =>
            MouseState = new MouseState(15, 18, 23, left, 0, 0, 0, 0);
    }
    public class Farmer
    {
        public bool IsLocalPlayer = true, UsingTool;
        public long UniqueMultiplayerID;
        public int festivalScore;
        public Point TilePoint = new(14,7);
        public int FacingDirection = 3;
        public List<int> movementDirections = new();
        public Item CurrentTool, TemporaryItem;
        public Vector2 getStandingPosition() => new(400, 800);
        public List<Item> Items = new();
        public bool Full;
        public bool couldInventoryAcceptThisItem(Item item) => !Full;
    }
    public class Item
    {
        public string DisplayName = "小熊", QualifiedItemId = "(F)123";
        public int Stack = 1, Quality;
        public bool IsRecipe;
    }
    public record InputButton(Keys key);
    public class Options
    {
        public float zoomLevel = .5f;
        public bool useLegacySlingshotFiring;
        public InputButton[] moveLeftButton = {new(Keys.Left)}, moveRightButton = {new(Keys.Right)},
            moveUpButton = {new(Keys.Up)}, moveDownButton = {new(Keys.Down)}, useToolButton = {new(Keys.C)};
        public bool doesInputListContain(InputButton[] list, Keys key) => Array.Exists(list, b => b.key == key);
    }
    public class Location
    {
        public object afterQuestion;
        public string lastQuestionKey;
        public bool isTileOnMap(int x, int y) => x >= 0 && y >= 0;
        public bool isTileFishable(int x, int y) => x <= 10 && y == 7;
    }
    public class Event
    {
        public bool playerControlSequence = true, specialEventVariable2;
        public string playerControlSequenceID = "fair";
        public bool isSpecificFestival(string name) => name == "fall16";
    }
    public static class Game1
    {
        public static Event CurrentEvent;
        public static Farmer player = new();
        public static IMinigame currentMinigame;
        public static object activeClickableMenu;
        public static Input input = new();
        public static bool IsChatting;
        public static object textEntry;
        public static Options options = new();
        public static Location currentLocation = new();
        public static Rectangle viewport;
        public static bool Fading;
        public static bool IsFading() => Fading;
    }
}
namespace StardewValley.Buildings
{
    public class ShippingBin
    {
        public bool otherMod;
        public bool doAction(Vector2 tile,Farmer who)
        {
            if(Game1.input.GetMouseState().RightButton != ButtonState.Pressed) return false;
            if(otherMod)Game1.input.Override();
            return who==Game1.player;
        }
    }
}
namespace StardewValley.Tools
{
    public class Slingshot : Item
    {
        public bool canPlaySound = true;
        public Vector2 GetShootOrigin(Farmer owner) => owner.getStandingPosition();
    }
    public class FishingRod : Item
    {
        public Vector2 bobber;
        public bool isFishing, hit, isCasting, isTimingCast, fishCaught, pullingOutOfWater, isNibbling, castedButBobberStillInAir;
        public float castingPower;
    }
}
namespace StardewValley.Menus
{
    public class StrengthGame
    {
        private bool clicked;
        private float power = 98;
        public int Clicks, xPositionOnScreen, yPositionOnScreen;
        public void Peak() => power=99;
        public void receiveLeftClick(int x,int y) { clicked=true; ++Clicks; }
    }
    public class WheelSpinGame {}
    public class ClickableComponent : Component {}
    public class NumberSelectionMenu
    {
        public ClickableComponent leftButton, rightButton, okButton;
        public void receiveLeftClick(int x,int y) => throw new Exception("unexpected wager");
    }
    public record Response(string responseKey);
    public class DialogueBox
    {
        public bool isQuestion, transitioning;
        public int safetyTimer, selectedResponse;
        public object characterDialogue;
        public Response[] responses;
        public List<ClickableComponent> responseCC;
        public void performHoverAction(int x,int y) => throw new Exception("unexpected hover");
        public void receiveLeftClick(int x,int y) => throw new Exception("unexpected choice");
    }
    public class Component { public Rectangle bounds = new(12,24,64,64); }
    public class Grid
    {
        public List<Component> inventory = new() { new() };
        public List<Item> actualInventory = new() { new() };
        public int getInventoryPositionOfClick(int x, int y) => inventory.Count > 0 && inventory[0].bounds.Contains(x,y) ? 0 : -1;
    }
    public class ItemGrabMenu
    {
        public Grid ItemsToGrabMenu = new(), inventory = new();
        public object context, behaviorFunction, behaviorOnItemGrab;
        public string message = "Rewards";
        public bool shippingBin, reverseGrab, showReceivingMenu = true, destroyItemOnClick, Stuck;
        public Item heldItem;
        public object GetChildMenu() => null;
        public int Clicks;
        public void receiveLeftClick(int x, int y, bool sound)
        {
            ++Clicks;
            int slot = ItemsToGrabMenu.getInventoryPositionOfClick(x,y);
            if (!Stuck)
            {
                Game1.player.Items.Add(ItemsToGrabMenu.actualInventory[slot]);
                ItemsToGrabMenu.actualInventory[slot] = null;
            }
        }
    }
    public class BobberBar
    {
        public bool handledFishResult, fadeIn, fadeOut;
        public int bobberBarHeight;
        public float bobberBarPos, bobberBarSpeed, bobberPosition, bobberSpeed;
    }
}
namespace StardewValley.Minigames
{
    public interface IMinigame {}
    public class Darts : IMinigame
    {
        public enum GameState { Aiming, Charging, Firing, GameOver, ShowScore }
        public GameState currentGameState;
        public int points = 301, dartCount = 16, throwsCount;
        public string lastHitString, gameOverString, alternateTextString;
        public bool gamePaused;
        public float chargeDirection = -1, chargeTime = 1;
        public Vector2 aimPosition, cursorPosition, dartBoardCenter = new(160, 160);
        public float GetPixelScale() => 2;
        public bool WasButtonHeld() => false;
        public Vector2 TransformDraw(Vector2 p) => p * GetPixelScale();
    }
    public class CraneGame : IMinigame
    {
        public class GameLogic
        {
            public enum GameStates { Idle, MoveClawRight, WaitForMoveDown, MoveClawDown, EndGame }
            public GameStates State;
            public GameStates GetCurrentState() => State;
            public int lives = 3, currentTimer = 900;
            public Rectangle playArea = new(16,48,272,64);
            public List<Item> collectedItems = new();
        }
        public class Claw
        {
            public Vector2 position = new(24,56);
            public Rectangle GetBounds() => new((int)position.X-8, (int)position.Y-8, 16,16);
        }
        public class Prize { public bool grabbed, isLargeItem; public Vector2 position; public bool CanBeGrabbed() => true; }
        public GameLogic Logic = new();
        public Claw Hand = new();
        public int freezeFrames;
        public T GetObjectOfType<T>() => (T)(typeof(T) == typeof(GameLogic) ? (object)Logic : Hand);
        public List<T> GetObjectsOfType<T>() => new();
    }
    public class TargetGame : IMinigame
    {
        public class Target
        {
            public Rectangle Position;
            public static int spawnLeftPosition = 0, spawnRightPosition = 960;
        }
        public List<Target> targets = new();
        public static int shotsFired, successShots, score;
        private int timerToStart = 0, gameEndTimer = 40000, showResultsTimer = -1;
    }
    public class FishingGame : IMinigame
    {
        public int fishCaught, score, perfections, starTokensWon;
        public bool gameDone, exit;
        private int timerToStart = 0, gameEndTimer = 60000, showResultsTimer = -1;
        public int Presses, Releases;
        public void receiveKeyPress(Keys key)
        {
            if (key != Keys.Left) throw new Exception("expected left");
            ++Presses;
            Game1.player.movementDirections.Add(3);
        }
        public void receiveKeyRelease(Keys key)
        {
            if (key != Keys.Left) throw new Exception("expected left");
            ++Releases;
            Game1.player.movementDirections.Remove(3);
        }
    }
}
namespace StardewBridge
{
    internal static class Budget { public static int WheelLimit() => 0; }
    internal static class Admission {
        public static bool InExitDialogue(object game) => false;
        public static bool IsTransitioning() => Game1.IsFading();
    }
    public static class BoothChecks
    {
        static readonly Booths booth = new();
        static int checks;
        static void Check(bool ok, string name)
        {
            if (!ok) throw new Exception(name);
            checks++;
        }
        static JsonElement Buttons() => JsonSerializer.SerializeToElement(booth.Read()).GetProperty("actions");
        static JsonElement Find(string op, int n = 0)
        {
            foreach(var button in Buttons().EnumerateArray())
                if (button.GetProperty("op").GetString() == op && button.GetProperty("args").GetProperty("value").GetInt32() == n)
                    return button;
            throw new Exception("Unavailable action " + op);
        }
        static void Start(JsonElement choice)
        {
            Check(choice.GetProperty("confirm").GetBoolean(), "confirmation");
            booth.Run(choice.GetProperty("op").GetString(), choice.GetProperty("args"));
            Check(booth.Busy && Buttons().GetArrayLength() == 0, "single active operation");
        }
        static bool Held()
        {
            Booths.ReleaseFrame();
            Game1.input.Refresh();
            booth.Tick();
            return Game1.input.GetMouseState().LeftButton == ButtonState.Pressed;
        }
        static void Strength()
        {
            var fair = new FairGames();
            Game1.CurrentEvent = new Event();
            var input = Game1.input;
            JsonElement Offers() => JsonSerializer.SerializeToElement(fair.Read()).GetProperty("actions");
            foreach (var takeover in new Action[] {
                () => input.Pad = new GamePadState(Vector2.UnitX,Vector2.Zero,0,0,default(Buttons)),
                () => input.Pad = new GamePadState(Vector2.Zero,Vector2.Zero,0,0,Microsoft.Xna.Framework.Input.Buttons.DPadRight),
                () => input.Pad = new GamePadState(Vector2.Zero,Vector2.Zero,0,1,default(Buttons)),
                () => input.Keys = new KeyboardState(Keys.X),
                () => input.Refresh(ButtonState.Pressed)
            })
            {
                var menu = new StrengthGame();
                Game1.activeClickableMenu = menu;
                var swing = Offers()[0];
                Check(swing.GetProperty("confirm").GetBoolean(),"strength confirmation");
                var args = swing.GetProperty("args");
                fair.Run("fair.swing",args);
                fair.Tick();
                Check(fair.Busy && menu.Clicks==0,"strength waits for peak");
                takeover();
                menu.Peak();
                fair.Tick();
                Check(!fair.Busy && menu.Clicks==0,"manual takeover prevents peak strike");
                fair.Run("fair.swing",args);
                Check(!fair.Busy && Offers().GetArrayLength()==0,"no new swing during takeover");
                input.Pad=default;input.Keys=default;input.Refresh();
                fair.Tick();
                Check(!fair.Busy && menu.Clicks==0,"no delayed swing on release");
                fair.Run("fair.swing",Offers()[0].GetProperty("args"));
                fair.Tick();
                Check(!fair.Busy && menu.Clicks==1 && Offers().GetArrayLength()==0,"one freshly confirmed strike");
            }
            Game1.CurrentEvent=null;
            Game1.activeClickableMenu=null;
        }
        public static int Run()
        {
            Game1.input.Refresh();
            Strength();
            var bin=new StardewValley.Buildings.ShippingBin();
            var originalMouse=Game1.input.GetMouseState();
            Check(Booths.OpenBin(bin,Vector2.Zero) && Game1.input.GetMouseState()==originalMouse,"bin action restores right click before returning");
            Game1.input.Keys=new(Keys.LeftShift);
            Check(!Booths.OpenBin(bin,Vector2.Zero),"cannot open during takeover");
            Game1.input.Keys=default;
            bin.otherMod=true;
            Check(Booths.OpenBin(bin,Vector2.Zero) && Game1.input.GetMouseState().X==78,"bin respects changed input state");
            Game1.input.Refresh();
            Check(Booths.HoldMove(1) && Game1.input.Keys.IsKeyDown(Keys.Right),"one frame move");
            Booths.ReleaseFrame();Check(Game1.input.Keys==default,"restore movement");
            Check(Booths.HoldMove(0),"one frame up");
            Game1.input.Keys=new(Keys.X);Booths.ReleaseFrame();
            Check(Game1.input.Keys.IsKeyDown(Keys.X) && !Booths.HoldMove(3),"preserve other input");
            Game1.input.Keys=default;
            Game1.Fading=true;
            Check(Booths.CanMoveInput(true) && !Booths.CanMoveInput() && !Booths.HoldMove(0),"fade can be observed without moving");
            Game1.input.Keys=new(Keys.X);
            Check(!Booths.CanMoveInput(true),"manual takeover during fade");
            Game1.Fading=false;Game1.input.Keys=default;
            Check(booth.Read() == null, "unrelated game");
            var d = new Darts();
            Game1.currentMinigame = d;
            var dart = Find("booth.dart", 50);
            Game1.currentMinigame = new Darts();
            booth.Run("booth.dart", dart.GetProperty("args"));
            Check(!booth.Busy, "new game instance");
            Game1.currentMinigame = d;
            d.points = 17;
            booth.Run("booth.dart", dart.GetProperty("args"));
            Check(!booth.Busy, "stale score");
            Start(Find("booth.dart", 50));
            Check(Held() && Game1.input.MouseState.X == 160 && Game1.input.MouseState.Y == 160, "aim");
            Check(Game1.input.MouseState.ScrollWheelValue == 23, "preserve wheel");
            var primary = Game1.input;
            Game1.input = new Input();
            Game1.input.Refresh();
            Check(Booths.HoldLeft(), "independent second screen");
            Booths.ReleaseFrame();
            Check(Game1.input.MouseState.LeftButton == ButtonState.Released && primary.MouseState.LeftButton == ButtonState.Pressed, "release current screen only");
            Game1.input = primary;
            Booths.ReleaseFrame();
            Check(primary.MouseState.LeftButton == ButtonState.Released && primary.MouseState.X == 15, "restore even if next input refresh skipped");
            Booths.HoldLeft();
            primary.Override();
            Booths.ReleaseFrame();
            Check(primary.MouseState.X == 78 && primary.MouseState.LeftButton == ButtonState.Pressed, "respect later overrides");
            d.currentGameState = Darts.GameState.Charging;
            Check(Held(), "hold");
            d.chargeTime = .01f;
            Check(!Held() && !booth.Busy && d.dartCount == 16 && d.points == 17, "let game score");
            d.currentGameState = Darts.GameState.Aiming;
            Start(Find("booth.dart", 17));
            var owner = Game1.player;
            Game1.player = new Farmer();
            Check(!Held() && !booth.Busy, "wrong player");
            Game1.player = owner;
            Start(Find("booth.dart", 60));
            Game1.input.Refresh(ButtonState.Pressed);
            booth.Tick();
            Check(!booth.Busy && Game1.input.MouseState.X == 15, "human override");
            Game1.input.Refresh();
            Start(Find("booth.dart", 60));
            Game1.input.Keys = new KeyboardState(Keys.X);
            Check(!Held() && !booth.Busy, "keyboard takeover");
            Game1.input.Keys = default;

            var c = new CraneGame();
            Game1.currentMinigame = c;
            Start(Find("booth.right", 72));
            Check(Held(), "begin horizontal");
            c.Logic.State = CraneGame.GameLogic.GameStates.MoveClawRight;
            Check(Held(), "move right");
            c.Hand.position.X = 72;
            Check(!Held() && !booth.Busy, "end horizontal");
            c.Logic.State = CraneGame.GameLogic.GameStates.WaitForMoveDown;
            Start(Find("booth.down", 88));
            Check(Held(), "begin vertical");
            c.Logic.State = CraneGame.GameLogic.GameStates.MoveClawDown;
            c.Hand.position.Y = 88;
            Check(!Held() && !booth.Busy && c.Logic.collectedItems.Count == 0, "release");
            c.Logic.State = CraneGame.GameLogic.GameStates.EndGame;
            Check(Buttons().GetArrayLength() == 0, "no replay");

            Game1.Fading = true;
            c.Logic.State = CraneGame.GameLogic.GameStates.Idle;
            Check(Buttons().GetArrayLength() == 0, "no crane movement during fade");
            Game1.currentMinigame = null;
            var menu = new ItemGrabMenu();
            Game1.activeClickableMenu = menu;
            Check(booth.Read() == null, "unrelated reward menu");
            menu.context = c;
            Check(Buttons().GetArrayLength() == 0, "overlapping slots");
            menu.inventory.inventory.Clear();
            owner.Full = true;
            Check(Buttons().GetArrayLength() == 0, "bag full");
            owner.Full = false;
            menu.heldItem = new Item();
            Check(Buttons().GetArrayLength() == 0, "hands busy");
            menu.heldItem = null;
            Check(Buttons().GetArrayLength() == 1, "native reward menu stays in fade until closed");
            var old = Find("booth.claim");
            menu.ItemsToGrabMenu.actualInventory[0] = new Item { IsRecipe = true };
            Check(Buttons().GetArrayLength() == 0, "no recipe by accident");
            menu.ItemsToGrabMenu.actualInventory[0] = new Item();
            booth.Run("booth.claim", old.GetProperty("args"));
            Check(menu.Clicks == 0, "replaced prize");
            var claim = Find("booth.claim");
            menu.Stuck = true;
            Check(booth.Run("booth.claim", claim.GetProperty("args")).Contains("未确认"), "no fake reward");
            menu.Stuck = false;
            Check(booth.Run("booth.claim", claim.GetProperty("args")).Contains("已领取"), "single prize");
            booth.Run("booth.claim", claim.GetProperty("args"));
            Check(owner.Items.Count == 1 && menu.Clicks == 2 && Buttons().GetArrayLength() == 0, "claim once");
            var stack=new Item{Stack=20};
            menu.ItemsToGrabMenu.actualInventory[0]=stack;
            Check(Buttons().GetArrayLength()==0,"crane continues to require single prizes");
            Check(Booths.Claim(menu,0).Contains("×20") && owner.Items.Contains(stack),"native reward stack counted");
            Game1.Fading = false;
            Game1.activeClickableMenu = null;

            var t = new TargetGame();
            var sling = new Slingshot();
            owner.CurrentTool = owner.TemporaryItem = sling;
            Game1.currentMinigame = t;
            t.targets.Add(new TargetGame.Target { Position = new(300, 100, 56, 56) });
            var oldShot = Find("booth.shoot");
            owner.CurrentTool = owner.TemporaryItem = new Slingshot();
            booth.Run("booth.shoot", oldShot.GetProperty("args"));
            Check(!booth.Busy, "replaced slingshot");
            owner.CurrentTool = owner.TemporaryItem = sling;
            Start(Find("booth.shoot"));
            Check(Held(), "charge");
            owner.UsingTool = true;
            Check(Held(), "keep charge");
            sling.canPlaySound = false;
            Check(!Held() && !booth.Busy && TargetGame.shotsFired == 0, "single release");
            owner.UsingTool = false;
            owner.TemporaryItem = null;
            Check(Buttons().GetArrayLength() == 0, "never spend own ammo");

            var f = new FishingGame();
            var rod = new FishingRod();
            owner.CurrentTool = owner.TemporaryItem = rod;
            Game1.currentMinigame = f;
            var before = Find("booth.cast");
            Check(JsonSerializer.SerializeToElement(booth.Read()).GetProperty("fishableAhead")[0].GetInt32() == 4, "initial dry tile at distance 3");
            Start(Find("booth.walk", 3));
            Check(!Held() && booth.Busy && f.Presses == 1 && owner.movementDirections.Contains(3), "walk with configured key");
            owner.TilePoint = new Point(11,7);
            Check(!Held() && !booth.Busy && f.Releases == 1 && owner.movementDirections.Count == 0, "stop on bank without casting");
            booth.Run("booth.cast", before.GetProperty("args"));
            Check(!booth.Busy, "stale position");
            owner.TilePoint = new Point(14,7);
            Start(Find("booth.walk", 3));
            Held();
            booth.Stop();
            Check(!Held() && f.Releases == 2 && owner.movementDirections.Count == 0, "walk cancellation");
            Start(Find("booth.walk", 3));
            for (int i = 0; i < 151; i++) Held();
            Check(!booth.Busy && f.Presses == 3 && f.Releases == 3, "walk frame limit");
            Game1.options.moveLeftButton[0] = new InputButton(Keys.C);
            Check(Buttons().GetArrayLength() == 4, "prevent accidental tool press");
            Game1.options.moveLeftButton[0] = new InputButton(Keys.Left);
            owner.TilePoint = new Point(11,7);
            Start(Find("booth.cast"));
            Check(Held(), "press rod");
            owner.UsingTool = rod.isTimingCast = true;
            Check(Held(), "hold cast");
            rod.castingPower = .9f;
            Check(!Held() && booth.Busy, "cast once");
            rod.isTimingCast = false;
            rod.isFishing = true;
            rod.bobber = new Vector2(11*64, 7*64);
            Check(!JsonSerializer.SerializeToElement(booth.Read()).GetProperty("landing").GetProperty("fishable").GetBoolean(), "native dry landing");
            rod.bobber = new Vector2(8*64, 7*64);
            Check(JsonSerializer.SerializeToElement(booth.Read()).GetProperty("landing").GetProperty("fishable").GetBoolean(), "native water landing");
            Check(!Held() && booth.Busy, "wait");
            rod.isNibbling = true;
            Check(Held() && !Held(), "hook once");
            var bar = new BobberBar { bobberPosition = 100, bobberBarPos = 200, bobberBarHeight = 100 };
            Game1.activeClickableMenu = bar;
            Check(Held(), "raise bar");
            bar.bobberBarSpeed = -16;
            Check(!Held() && booth.Busy, "brake");
            Game1.activeClickableMenu = null;
            Check(!Held() && !booth.Busy && f.fishCaught == 0, "bar exit");
            Start(Find("booth.hook"));
            booth.Stop();
            Check(!Held() && !booth.Busy, "explicit stop");
            f.gameDone = true;
            Check(Buttons().GetArrayLength() == 0, "no cast on results");
            return checks;
        }
    }
}
'@
$tests = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BoothOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]($trees+$tests),[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..9],$options)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) {
    $result.Diagnostics | ForEach-Object { $_.ToString() }
    throw 'Booth offline test compilation failed'
}
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll'))
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.BoothChecks')
Write-Output "$($cases::Run()) booth input checks passed."
