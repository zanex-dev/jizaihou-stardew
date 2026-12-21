using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection.Emit;
using HarmonyLib;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Audio;
using StardewValley.Menus;

namespace StardewTrio.HostView;

public interface ISeatApi
{
    long? GetAssistantId(int screen);
}

// 旧版桥接只提供身份查询。缺少近况接口时仍然能切换显示方式。
public interface ICrewApi
{
    string GetAssistantActivity(int screen, long farmerId, bool chinese);
    string GetCrewNote(bool chinese);
}

// 此接口独立于旧版的近况接口。每位助手只返回席位、状态、短词、详情。
public interface ICrewStatusApi
{
    string[] GetAssistantStatus(int screen, long farmerId, bool chinese);
}

public sealed partial class ModEntry : Mod
{
    public sealed class ViewConfig
    {
        public bool HostOnly { get; set; } = true;
        public bool ShowCrewBar { get; set; } = true;
        public bool Immersive { get; set; }
    }
    private ViewConfig config;
    private static bool layoutSupported, hostOnly;
    private static ISeatApi seats;
    private Rectangle button;
    private ICrewApi crew;
    private ICrewStatusApi status;
    private static IMonitor log;
    private static (int Screens, int Width, int Height) lastLayout;

    public override void Entry(IModHelper helper)
    {
        log = Monitor;
        config = helper.ReadConfig<ViewConfig>();
        helper.Events.GameLoop.GameLaunched += (_, _) =>
        {
            seats = helper.ModRegistry.GetApi<ISeatApi>("ZanexDev.StardewBridge");
            if (seats == null) log.Log("未取得助手身份接口，保留原版分屏。", LogLevel.Warn);
            else
            {
                try { crew = helper.ModRegistry.GetApi<ICrewApi>("ZanexDev.StardewBridge"); }
                catch (Exception ex) { log.LogOnce($"队友近况不可用。{ex.Message}", LogLevel.Warn); }
                if (crew != null)
                {
                    try { status = helper.ModRegistry.GetApi<ICrewStatusApi>("ZanexDev.StardewBridge"); }
                    catch (Exception ex) { log.LogOnce($"保留悬停查看队友近况。{ex.Message}", LogLevel.Info); }
                    try { journal = helper.ModRegistry.GetApi<ICrewJournalApi>("ZanexDev.StardewBridge"); }
                    catch (Exception ex) { log.LogOnce($"农场日记不可用。{ex.Message}", LogLevel.Info); }
                }
            }
        };
        var harmony = new Harmony(ModManifest.UniqueID);
        harmony.Patch(AccessTools.Method(typeof(Game1), nameof(Game1.SetWindowSize)),
            transpiler: new HarmonyMethod(typeof(ModEntry), nameof(AdjustLayout)));
        harmony.Patch(AccessTools.Method(typeof(Game1), nameof(Game1.DrawSplitScreenWindow)),
            prefix: new HarmonyMethod(typeof(ModEntry), nameof(ShowHost)));
        harmony.Patch(AccessTools.Method(typeof(SoundsHelper), nameof(SoundsHelper.ShouldPlayLocal)),
            postfix: new HarmonyMethod(typeof(ModEntry), nameof(UseHostListener)));
        helper.Events.GameLoop.UpdateTicked += (_, e) =>
        {
            if (Context.ScreenId == 0)
            {
                Refresh();
                if (e.Ticks % 15 == 0) refreshCrew = true;
                if (noticeTicks > 0) --noticeTicks;
            }
            else if (hostOnly && !Eligible()) Apply(false);
        };
        helper.Events.GameLoop.ReturnedToTitle += (_, _) =>
        {
            button = default;
            pinned = false;
            ResetCrew();
            Apply(false);
        };
        helper.Events.Display.RenderedHud += (_, e) =>
        {
            if (Context.ScreenId == 0) DrawButton(e.SpriteBatch);
        };
        helper.Events.Input.ButtonPressed += (_, e) =>
        {
            if (!CanInteract() || e.IsSuppressed()) return;
            bool ctrl = e.IsDown(SButton.LeftControl) || e.IsDown(SButton.RightControl);
            if (e.Button == SButton.F8 && ctrl && CanHideBars && Game1.IsHudDrawn)
            {
                ToggleImmersive();
                helper.Input.Suppress(e.Button);
                return;
            }
            if (e.Button == SButton.J && ctrl && journalReady && Game1.IsHudDrawn &&
                hudWidth == Game1.uiViewport.Width && hudHeight == Game1.uiViewport.Height)
            {
                ToggleJournal();
                helper.Input.Suppress(e.Button);
                return;
            }
            if (e.Button == SButton.F3 && ctrl && crew != null && Game1.IsHudDrawn)
            {
                ToggleCrew();
                helper.Input.Suppress(e.Button);
                return;
            }
            if (e.Button == SButton.MouseLeft)
            {
                if (!Game1.IsHudDrawn || hudWidth != Game1.uiViewport.Width || hudHeight != Game1.uiViewport.Height) return;
                var point = Utility.ModifyCoordinatesForUIScale(e.Cursor.ScreenPixels).ToPoint();
                if (CanHideBars && modeButton.Contains(point))
                {
                    ToggleImmersive();
                    helper.Input.Suppress(e.Button);
                    return;
                }
                if (journalReady && journalTab.Contains(point))
                {
                    ToggleJournal();
                    helper.Input.Suppress(e.Button);
                    return;
                }
                if (journalOpen && (older.Contains(point) || newer.Contains(point)))
                {
                    journalPage += older.Contains(point) ? 1 : -1;
                    older = newer = default;
                    helper.Input.Suppress(e.Button);
                    return;
                }
                if (crewButton.Contains(point))
                {
                    ToggleCrew();
                    helper.Input.Suppress(e.Button);
                    return;
                }
                if (!button.Contains(point)) return;
            }
            else if (e.Button != SButton.F2 || !ctrl) return;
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
                    log.Log("请等房主确认所有助手并关闭菜单。真人或未确认的副屏会保留分屏。", LogLevel.Warn);
                    return;
                }
                Select(action == "host" || action == "toggle" && !config.HostOnly);
            }
            var windows = GameRunner.instance.gameInstances.Select(g =>
                $"屏 {g.instanceId}={g.localMultiplayerWindow.Width}x{g.localMultiplayerWindow.Height}");
            log.Log($"HostOnly={config.HostOnly}, active={hostOnly}, Immersive={config.Immersive}, {string.Join(", ", windows)}", LogLevel.Info);
        });
    }

    private static bool Eligible() => Eligible(stackalloc long[4]);

    private static bool Eligible(Span<long> ids)
    {
        var runner = GameRunner.instance;
        var screens = runner?.gameInstances;
        if (!layoutSupported || seats == null || !Context.IsWorldReady || !Context.IsSplitScreen ||
            screens == null || screens.Count is < 2 or > 4 || runner.gameInstancesToRemove.Count != 0 ||
            screens[0]?.instanceId != 0 || !screens.Contains(Game1.game1) || Game1.player?.IsLocalPlayer != true ||
            Context.IsMainPlayer != (Game1.game1 == screens[0]) || !Context.IsMainPlayer && Game1.serverHost == null ||
            Game1.MasterPlayer?.UniqueMultiplayerID is not long host || host == 0) return false;

        // 合成画面时当前实例可能还停在最后一屏。逐个按实例 ID 查询，另核当前屏的实际角色。
        ids[0] = host;
        for (int i = 1; i < screens.Count; ++i)
        {
            var screen = screens[i];
            if (screen == null || screen.instanceId <= 0) return false;
            try
            {
                ids[i] = seats.GetAssistantId(screen.instanceId) ?? 0;
            }
            catch (Exception ex)
            {
                log.LogOnce($"助手身份查询失败，保留分屏。{ex.Message}", LogLevel.Warn);
                return false;
            }
            if (ids[i] == 0) return false;
            var actor = screen == Game1.game1 ? Game1.player : Game1.GetPlayer(ids[i], true);
            if (actor?.UniqueMultiplayerID != ids[i]) return false;
            for (int j = 0; j < i; ++j)
                if (ids[i] == ids[j] || screen.instanceId == screens[j].instanceId) return false;
        }
        return true;
    }

    private static bool CanInteract() => CanInteract(stackalloc long[4]);

    private static bool CanInteract(Span<long> ids) => Context.ScreenId == 0 && Context.IsMainPlayer &&
        Context.IsPlayerFree && !Game1.IsChatting && Game1.activeClickableMenu == null &&
        Game1.currentMinigame == null && !Game1.IsFading() && Eligible(ids);

    private void Select(bool value)
    {
        if (config.HostOnly == value) return;
        config.HostOnly = value;
        Refresh();
        Helper.WriteConfig(config);
    }

    private void Refresh() => Apply(Context.IsMainPlayer && config.HostOnly && Eligible());

    private bool CanHideBars => hostOnly && status != null;
    private bool Immersive => CanHideBars && config.Immersive;

    private void ToggleImmersive()
    {
        config.Immersive = !config.Immersive;
        pinned = false;
        button = crewButton = modeButton = default;
        CloseJournal();
        hoverFrames = -1;
        refreshCrew = true;
        Helper.WriteConfig(config);
    }

    private void Apply(bool desired)
    {
        if (hostOnly == desired) return;
        hostOnly = desired;
        button = default;
        ResetCrew();
        lastLayout = default;
        // GameRunner 在下一帧依次切换每份实例上下文并重新分配画面，保留全部本地玩家。
        var runner = GameRunner.instance;
        if (!runner.WasWindowSizeChanged()) runner.OnWindowSizeChange(null, EventArgs.Empty);
    }

    private void DrawButton(SpriteBatch batch)
    {
        button = crewButton = modeButton = default;
        ResetJournalButtons();
        hudWidth = Game1.uiViewport.Width;
        hudHeight = Game1.uiViewport.Height;
        Span<long> ids = stackalloc long[4];
        if (!CanInteract(ids) || !Game1.IsHudDrawn || Game1.smallFont == null)
        {
            hoverFrames = noticeTicks = 0;
            CloseJournal();
            refreshCrew = true;
            return;
        }
        bool chinese = LocalizedContentManager.CurrentLanguageCode == LocalizedContentManager.LanguageCode.zh;
        string text = chinese ? hostOnly ? "显示分屏" : "只看房主" : hostOnly ? "Split screen" : "Host only";
        var size = Game1.smallFont.MeasureString(text);
        int w = (int)Math.Ceiling(size.X) + 54, h = Math.Max(44, (int)Math.Ceiling(size.Y) + 18);
        // 给右上角时钟和左上角提示留空。工具栏移到上方时，按钮跟随至其下方。
        int x = Math.Max(16, Game1.uiViewport.Width - 340 - w), y = 14;
        int bottom = Game1.uiViewport.Height - 96;
        foreach (var menu in Game1.onScreenMenus)
            if (menu is Toolbar toolbar)
            {
                // 原版工具栏从 yPositionOnScreen - 104 向下画 96 像素，菜单的 height 包括额外留白。
                if (toolbar.yPositionOnScreen < hudHeight / 2)
                    y = Math.Max(y, Math.Max(104, toolbar.yPositionOnScreen) + 10);
                else bottom = Math.Min(bottom, toolbar.yPositionOnScreen - 114);
            }
        if (x < 646) y = Math.Max(y, 190);
        if (x + w > hudWidth - 340 || y + h > bottom) return;
        var anchor = new Rectangle(x, y, w, h);
        if (Immersive)
        {
            DrawCrew(batch, ids, chinese, false, bottom, anchor);
            return;
        }
        button = anchor;
        bool hover = button.Contains(Utility.ModifyCoordinatesForUIScale(Helper.Input.GetCursorPosition().ScreenPixels).ToPoint());
        DrawBox(batch, button, hover);
        var ink = hover ? new Color(109, 50, 18) : new Color(74, 47, 31);
        var icon = new Rectangle(x+13, y+h/2-8, 22, 16);
        batch.Draw(Game1.staminaRect, icon, ink);
        icon.Inflate(-2, -2);
        batch.Draw(Game1.staminaRect, icon, new Color(253, 214, 133));
        if (hostOnly) batch.Draw(Game1.staminaRect, new Rectangle(x+23, icon.Y, 2, icon.Height), ink);
        batch.DrawString(Game1.smallFont, text, new Vector2(x+42, y+(int)(h-size.Y)/2), ink);
        if (crew != null) DrawCrew(batch, ids, chinese, hover, bottom, anchor);
    }

    // PlayAll checks this for each local listener before synchronizing a sound.
    // Keep P1's normal location and distance checks, including nearby farmhands.
    private static void UseHostListener(ref bool __result)
    {
        if (__result && hostOnly && Eligible() && Game1.game1 != GameRunner.instance.gameInstances[0])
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
        if (!hostOnly || !Eligible() || !GameRunner.instance.gameInstances.Contains(screen))
            return region;

        // Options reads the current Game1.game1.zoomModifier even when the compositor
        // draws a different player's buffer. The last loaded instance is usually P3.
        screen.zoomModifier = 1f;
        if (screen != GameRunner.instance.gameInstances[0])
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
        if (!instances.Contains(__instance) || area != Game1.defaultDeviceViewport.Bounds ||
            host.screen == null || host.screen.IsContentLost)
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
