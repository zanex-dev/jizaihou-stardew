using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection.Emit;
using HarmonyLib;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using StardewMCP.Agent;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Audio;
using StardewValley.Menus;

namespace StardewTrio.HostView;

public sealed class ModEntry : Mod
{
    public sealed class ViewConfig { public bool HostOnly { get; set; } = true; }
    private ViewConfig config;
    private static bool layoutSupported, hostOnly, knowsPlaceholder;
    private Rectangle button;
    private static IMonitor log;
    private static (int Screens, int Width, int Height) lastLayout;

    public override void Entry(IModHelper helper)
    {
        log = Monitor;
        config = helper.ReadConfig<ViewConfig>();
        knowsPlaceholder = helper.ModRegistry.Get("Duckxy.StardewMCP")?.Manifest.Version.IsOlderThan("0.8.0") == false;
        var harmony = new Harmony(ModManifest.UniqueID);
        harmony.Patch(AccessTools.Method(typeof(Game1), nameof(Game1.SetWindowSize)),
            transpiler: new HarmonyMethod(typeof(ModEntry), nameof(AdjustLayout)));
        harmony.Patch(AccessTools.Method(typeof(Game1), nameof(Game1.DrawSplitScreenWindow)),
            prefix: new HarmonyMethod(typeof(ModEntry), nameof(ShowHost)));
        harmony.Patch(AccessTools.Method(typeof(SoundsHelper), nameof(SoundsHelper.ShouldPlayLocal)),
            postfix: new HarmonyMethod(typeof(ModEntry), nameof(UseHostListener)));
        helper.Events.GameLoop.UpdateTicked += (_, _) =>
        {
            if (Context.ScreenId == 0 && Context.IsWorldReady) Refresh();
        };
        helper.Events.GameLoop.ReturnedToTitle += (_, _) =>
        {
            if (Context.ScreenId != 0) return;
            button = default;
            hostOnly = false;
            lastLayout = default;
        };
        helper.Events.Display.RenderedHud += (_, e) =>
        {
            if (Context.ScreenId == 0) DrawButton(e.SpriteBatch);
        };
        helper.Events.Input.ButtonPressed += (_, e) =>
        {
            if (!CanInteract() || e.IsSuppressed()) return;
            if (e.Button == SButton.MouseLeft)
            {
                if (!Game1.IsHudDrawn || !button.Contains(Utility.ModifyCoordinatesForUIScale(e.Cursor.ScreenPixels).ToPoint())) return;
            }
            else if (e.Button != SButton.F2 || !(e.IsDown(SButton.LeftControl) || e.IsDown(SButton.RightControl))) return;
            helper.Input.Suppress(e.Button);
            Select(!config.HostOnly);
        };
        helper.ConsoleCommands.Add("hostview", "hostview [toggle|host|split|status]", (_, args) =>
        {
            string action = args.Length == 0 ? "toggle" : args[0].ToLowerInvariant();
            if (action != "status")
            {
                if (action is not ("toggle" or "host" or "split"))
                {
                    log.Log("hostview [toggle|host|split|status]", LogLevel.Warn);
                    return;
                }
                if (!CanInteract())
                {
                    log.Log("请等房主和助手入场并关闭菜单。真人或独立相机席会保留分屏。", LogLevel.Warn);
                    return;
                }
                Select(action == "host" || action == "toggle" && !config.HostOnly);
            }
            var windows = GameRunner.instance.gameInstances.Select(g =>
                $"P{g.instanceIndex+1}={g.localMultiplayerWindow.Width}x{g.localMultiplayerWindow.Height}");
            log.Log($"HostOnly={config.HostOnly}, active={hostOnly}, {string.Join(", ", windows)}", LogLevel.Info);
        });
    }

    private static bool Eligible()
    {
        int count = Players.ScreenCount;
        var slots = Players.Slots;
        if (!layoutSupported || count is < 2 or > 4 || GameRunner.instance.gameInstances.Count != count ||
            slots == null || slots.Length < count || slots[0]?.Role != SeatRole.Human) return false;
        for (int i = 1; i < count; ++i)
        {
            if (slots[i]?.Role == SeatRole.Ai) continue;
            // MCP 0.8 将跳号产生的空位和额外真人都映射为 Camera。只有明确关闭的中间席能隐藏。
            if (!knowsPlaceholder || slots[i]?.Role != SeatRole.Camera || i == count - 1 || !Placeholder(slots[0], i)) return false;
        }
        return true;
    }

    [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
    private static bool Placeholder(PlayerSlot host, int index)
    {
        var seats = host.Runtime?.Config?.Seats;
        return seats != null && index < seats.Length && seats[index]?.IsOff == true;
    }

    private static bool CanInteract() => Context.ScreenId == 0 && Context.IsMainPlayer &&
        Context.IsPlayerFree && !Game1.IsChatting && Game1.activeClickableMenu == null &&
        Game1.currentMinigame == null && !Game1.IsFading() && Eligible();

    private void Select(bool value)
    {
        if (config.HostOnly == value) return;
        config.HostOnly = value;
        Refresh();
        Helper.WriteConfig(config);
    }

    private void Refresh()
    {
        bool desired = Context.IsMainPlayer && config.HostOnly && Eligible();
        if (hostOnly == desired) return;
        hostOnly = desired;
        button = default;
        lastLayout = default;
        // GameRunner 在下一帧依次切换每份实例上下文并重新分配画面，保留全部本地玩家。
        var runner = GameRunner.instance;
        if (!runner.WasWindowSizeChanged()) runner.OnWindowSizeChange(null, EventArgs.Empty);
    }

    private void DrawButton(SpriteBatch batch)
    {
        button = default;
        if (!CanInteract() || !Game1.IsHudDrawn || Game1.smallFont == null) return;
        string text = hostOnly ? "显示分屏" : "只看房主";
        var size = Game1.smallFont.MeasureString(text);
        int w = (int)Math.Ceiling(size.X) + 54, h = Math.Max(44, (int)Math.Ceiling(size.Y) + 18);
        // 给右上角时钟和左上角 MCP 信息区留空。工具栏移到上方时，按钮跟随至其下方。
        int x = Math.Max(16, Game1.uiViewport.Width - 340 - w), y = 14;
        foreach (var menu in Game1.onScreenMenus)
            if (menu is Toolbar toolbar && toolbar.yPositionOnScreen < Game1.uiViewport.Height / 2)
                y = Math.Max(y, toolbar.yPositionOnScreen + toolbar.height + 10);
        if (x < 646) y = Math.Max(y, 190);
        if (x + w > Game1.uiViewport.Width || y + h > Game1.uiViewport.Height - 96) return;
        button = new Rectangle(x, y, w, h);
        bool hover = button.Contains(Utility.ModifyCoordinatesForUIScale(Helper.Input.GetCursorPosition().ScreenPixels).ToPoint());
        IClickableMenu.drawTextureBox(batch, Game1.mouseCursors, new Rectangle(432, 439, 9, 9),
            x, y, w, h, hover ? Color.White : new Color(234, 236, 224), 4f, false);
        var ink = hover ? new Color(109, 50, 18) : new Color(74, 47, 31);
        var icon = new Rectangle(x+13, y+h/2-8, 22, 16);
        batch.Draw(Game1.staminaRect, icon, ink);
        icon.Inflate(-2, -2);
        batch.Draw(Game1.staminaRect, icon, new Color(253, 214, 133));
        if (hostOnly) batch.Draw(Game1.staminaRect, new Rectangle(x+23, icon.Y, 2, icon.Height), ink);
        batch.DrawString(Game1.smallFont, text, new Vector2(x+42, y+(int)(h-size.Y)/2), ink);
    }

    // PlayAll checks this for each local listener before synchronizing a sound.
    // Keep P1's normal location and distance checks, including nearby farmhands.
    private static void UseHostListener(ref bool __result)
    {
        if (__result && hostOnly && Game1.game1 is { instanceIndex: > 0 } && Eligible())
            __result = false;
    }

    // Change the rectangle before vanilla allocates the world and UI buffers.
    // If the game changes the layout calculation, fall back to normal split-screen.
    private static IEnumerable<CodeInstruction> AdjustLayout(IEnumerable<CodeInstruction> instructions)
    {
        var code = instructions.ToList();
        var getRegion = AccessTools.PropertyGetter(typeof(List<Vector4>), "Item");
        if (code.Count(i => i.Calls(getRegion)) != 1)
        {
            layoutSupported = false;
            log.Log("Unrecognized game layout. Keeping ordinary split-screen.", LogLevel.Warn);
            return code;
        }
        int index = code.FindIndex(i => i.Calls(getRegion));
        layoutSupported = true;
        code.Insert(index + 1, new CodeInstruction(OpCodes.Ldarg_0));
        code.Insert(index + 2, CodeInstruction.Call(typeof(ModEntry), nameof(HostRegion)));
        return code;
    }

    private static Vector4 HostRegion(Vector4 region, Game1 screen)
    {
        if (!hostOnly || !Eligible())
            return region;

        // Options reads the current Game1.game1.zoomModifier even when the compositor
        // draws a different player's buffer. The last loaded instance is usually P3.
        screen.zoomModifier = 1f;
        if (screen.instanceIndex != 0)
            return region;

        var options = Game1.options;
        // Old AutoZoom saves can exceed the maximum the in-game slider can select.
        if (options.localCoopBaseZoomLevel > Options.maxZoom)
        {
            options.baseZoomLevel = options.localCoopBaseZoomLevel =
                Math.Clamp(options.singlePlayerBaseZoomLevel, Options.minZoom, Options.maxZoom);
            options.baseUIScale = options.localCoopDesiredUIScale =
                Math.Clamp(options.singlePlayerDesiredUIScale, Options.minUIZoom, Options.maxUIZoom);
        }
        return new Vector4(0, 0, 1, 1);
    }

    // Keep all instances updating and rendering their own buffers. Only filter the final blit.
    private static bool ShowHost(Game1 __instance)
    {
        if (!hostOnly || !Eligible())
            return true;
        var instances = GameRunner.instance.gameInstances;
        var host = instances[0];
        var area = host.localMultiplayerWindow;
        if (area != Game1.defaultDeviceViewport.Bounds || host.screen == null)
            return true;

        var layout = (instances.Count, area.Width, area.Height);
        if (layout != lastLayout)
        {
            lastLayout = layout;
            log.Log($"P1 {area.Width}x{area.Height}, world {host.screen.Width}x{host.screen.Height}, " +
                $"zoom {host.instanceOptions.zoomLevel}, UI {host.instanceOptions.uiScale}, {instances.Count} local players.", LogLevel.Info);
        }
        return __instance == host;
    }
}
