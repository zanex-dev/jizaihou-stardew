using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Minigames;

namespace StardewBridge;

// 每个屏幕只接受自己刚列出的按钮。请求文件只有按钮号，具体参数由游戏端保管。
internal static class Actions
{
    private sealed class Screen
    {
        private object menu, game, festival, map;
        public Farmer Actor;
        public long Farmer;
        public int Id;
        public Dictionary<string, string> Tokens = new();
        public object Receipt;
        public object View;
        public readonly Arcade Arcade = new();
        public readonly Shipping Shipping = new();
        public readonly BinPassage Passage = new();
        public readonly Excursion Trip = new();
        public readonly Booths Booth = new();
        public readonly Festivals Festival = new() { Partner=MinePartner };
        public readonly Casino Casino = new();
        public readonly FairGames Fair = new();
        public bool Busy => Shipping.Busy || Passage.Busy || Trip.Busy || Arcade.Busy || Booth.Busy || Festival.Busy || Fair.Busy;
        public bool Fast => game != null || Busy || festival is Event { isFestival:true };
        public long Deadline;
        public string Note;
        public bool Cancelled;

        public void Sync()
        {
            var next = Game1.activeClickableMenu;
            if (game == Game1.currentMinigame && festival == Game1.CurrentEvent && map == Game1.currentLocation && menu == next)
                return;
            if (!Passage.Busy) Passage.Stop();
            Festival.RaceMenuChanged(menu,map);
            bool bar = game is FishingGame || Festival.Busy;
            bool mineChange = game == null && Game1.currentMinigame == null && festival == null &&
                Game1.CurrentEvent == null && Festival.ExpectedMineChange(menu);
            if (Busy && !mineChange && !Trip.ExpectedMenu() && !(bar && (menu == null || menu is BobberBar) && (next == null || next is BobberBar) &&
                game == Game1.currentMinigame && festival == Game1.CurrentEvent && map == Game1.currentLocation))
                Stop("场景已变化，已停止输入");
            // 已确认的换层或离矿问答期间，唯一有效的按钮仍是停止本席。
            if (!mineChange) Tokens.Clear();
            game = Game1.currentMinigame;
            festival = Game1.CurrentEvent;
            map = Game1.currentLocation;
            menu = next;
        }

        public void Stop(string message)
        {
            Cancelled = false;
            Tokens.Clear();
            if (!Busy) { Passage.Stop(); return; }
            Shipping.Stop();
            Passage.Stop();
            Note = message;
            Trip.Stop();
            Arcade.Stop();
            Booth.Stop();
            if (Context.IsWorldReady && Id == Context.ScreenId && Farmer == Game1.player.UniqueMultiplayerID)
                Festival.CancelMine(message);
            Festival.Stop();
            Fair.Stop();
        }

        public string Run(string op, JsonElement args)
        {
            if (op == "play.stop")
            {
                Stop("已停止本席输入，原生游戏会继续");
                return Note;
            }
            Note = null;
            Deadline = Environment.TickCount64 + (Game1.currentMinigame is FishingGame ||
                op is "festival.cast" or "festival.reel" ? 35000 :
                op == "arcade.challenge" ? 1800000 :
                op is "festival.walk" or "ship.walk" or "passage.clear" ? 90000 : op == "festival.explore" ? 60000 :
                op is "festival.expedition" or "festival.enterexpedition" ? 480000 :
                op is "festival.delve" or "festival.enterdelve" ? 120000 : op == "festival.cover" ? 45000 :
                op is "festival.guard" or "festival.enterguard" or "festival.retreat" ? 30000 : 12000);
            return op.Split('.')[0] switch
            {
                "ship" => Shipping.Run(op,args),
                "passage" => Passage.Run(op,args),
                "trip" => Trip.Run(op,args),
                "arcade" => Arcade.Run(op,args),
                "festival" => Festival.Run(op,args),
                "booth" => Booth.Run(op,args),
                "fair" => Fair.Run(op,args),
                "casino" => Casino.Run(op,args),
                "entry" => Admission.Run(Casino,args),
                _ => "没有此操作"
            };
        }
    }
    private static readonly Dictionary<string, Screen> screens = new();
    private static string session = Key();
    private static string Key() => Guid.NewGuid().ToString("N");

    private static bool Focused => Game1.game1.IsActiveNoOverlay && !Game1.paused && !Game1.HostPaused;

    private static (string seat, Festivals controls, Farmer local) MinePartner(long farmer)
    {
        foreach (var (seat,screen) in screens)
            if (screen.Farmer == farmer && !screen.Cancelled) return (seat,screen.Festival,screen.Actor);
        return default;
    }

    public static bool LocalBusy
    {
        get
        {
            foreach (var screen in screens.Values)
                if (screen.Id == Context.ScreenId && screen.Busy) return true;
            return false;
        }
    }

    public static bool Fast
    {
        get
        {
            foreach (var screen in screens.Values)
                if (screen.Fast) return true;
            return false;
        }
    }

    // 已经写入文件但未消费的出货请求，不能在接管或重新聚焦后生效。
    public static void CancelFarmInput(bool manual=true)
    {
        foreach (var screen in screens.Values)
        {
            foreach (var key in new List<string>(screen.Tokens.Keys))
                if (key.StartsWith("ship:") || manual && key.StartsWith("passage:")) screen.Tokens.Remove(key);
            if (screen.Shipping.Busy || screen.Passage.Busy) screen.Cancelled = true;
            else if (manual) screen.Passage.Stop();
        }
    }

    // F7 从主屏发出。只在各屏自己的更新中松开输入。
    public static void StopAll()
    {
        foreach (var screen in screens.Values)
        {
            screen.Tokens.Clear();
            screen.Cancelled = screen.Busy;
            if (!screen.Passage.Busy) screen.Passage.Stop();
        }
    }

    public static void Tick(bool paused)
    {
        foreach (var (seat, s) in screens)
        {
            if (s.Id != Context.ScreenId) continue;
            if (!Context.IsWorldReady || s.Farmer != Game1.player.UniqueMultiplayerID)
            {
                s.Stop("已离开当前分屏");
                continue;
            }
            s.Sync();
            if (!s.Busy) continue;
            if (paused || s.Cancelled || !Focused || Seats.Current() != seat || Environment.TickCount64 >= s.Deadline)
            {
                s.Stop("输入已停止，请重新确认后再操作");
                continue;
            }
            try
            {
                if (s.Shipping.Busy) s.Note = s.Shipping.Tick();
                else if (s.Passage.Busy) s.Note = s.Passage.Tick();
                else if (s.Trip.Busy) s.Trip.Tick();
                else if (s.Arcade.Busy) s.Arcade.Tick();
                else if (s.Booth.Busy) s.Booth.Tick();
                else if (s.Fair.Busy) s.Fair.Tick();
                else s.Festival.Tick();
            }
            catch
            {
                s.Stop("输入异常，已停止");
                throw;
            }
        }
    }

    public static void AfterTick()
    {
        if (screens.Count == 0) return;
        Booths.ReleaseFrame();
        foreach (var s in screens.Values)
            if (s.Id == Context.ScreenId) s.Arcade.AfterTick();
    }

    public static void BeginDay()
    {
        screens.Clear();
        session = Key();
        Delivery.Reset();
        Social.Reset();
    }

    public static void Reset()
    {
        BeginDay();
        Construction.Reset();
    }

    public static object Bags()
    {
        var bags = new List<object>();
        foreach (var f in Game1.getOnlineFarmers())
        {
            var items = new List<object>();
            for (int slot = 0; slot < f.Items.Count; slot++)
                if (f.Items[slot] is StardewValley.Object o)
                    items.Add(Depot.ItemView(o,slot));
            bags.Add(new {name=f.Name, items});
        }
        return bags;
    }

    public static object Snapshot()
    {
        var players = new Dictionary<string,object>();
        foreach (var (seat,screen) in screens)
            if (Game1.GetPlayer(screen.Farmer, true) is Farmer actor && actor.isActive() &&
                (seat == "p1" ? actor.UniqueMultiplayerID == Game1.MasterPlayer.UniqueMultiplayerID
                    : Seats.Name(seat) is string name && actor.Name == name))
                players[seat] = screen.View;
        return new {session, day=Game1.Date.TotalDays, players};
    }

    public static void Update(bool paused)
    {
        string seat = Seats.Current();
        if (seat == null) return;
        Delivery.Tick();
        if (!screens.TryGetValue(seat, out var screen) || screen.Farmer != Game1.player.UniqueMultiplayerID || screen.Actor != Game1.player)
            screens[seat] = screen = new Screen { Farmer=Game1.player.UniqueMultiplayerID, Actor=Game1.player, Id=Context.ScreenId };
        if (screen.Id != Context.ScreenId)
        {
            screen.Stop("分屏已变化");
            screen.Id = Context.ScreenId;
        }
        screen.Sync();
        var mini = Game1.currentMinigame;
        bool normal = mini == null && Game1.CurrentEvent?.isFestival != true;
        var route=seat=="p1" ? null : screen.Trip.Read(Game1.player);
        var panels = JsonSerializer.SerializeToElement(new {
            trip=route,
            ship=normal && seat!="p1" ? screen.Shipping.Read() : null,
            passage=normal && seat!="p1" ? screen.Passage.Read() : null,
            build=normal ? Construction.Read() : null, house=normal ? House.Read() : null,
            delivery=normal ? Delivery.Read() : null, craft=normal ? Workshop.Read() : null,
            social=normal ? Social.Read() : null, festival=screen.Festival.Read(), arcade=screen.Arcade.Read(),
            booth=screen.Booth.Read(), fair=screen.Fair.Read(), casino=screen.Casino.Read(), entry=Admission.Read(screen.Casino),
            play=screen.Busy ? new { status="正按本席的游戏帧操作，F7 可全部停止", actions=new[]{
                new { op="play.stop", label="停止本席输入", args=new {}, confirm=false } } } : null
        });
        var next = new Dictionary<string,string>();
        var buttons = new List<object>();
        var choices = new Dictionary<string, JsonElement>();
        foreach (var panel in panels.EnumerateObject())
        {
            if (screen.Busy && panel.Name != "play") continue;
            if (panel.Value.ValueKind != JsonValueKind.Object ||
                !panel.Value.TryGetProperty("actions", out var offered) || offered.ValueKind != JsonValueKind.Array) continue;
            foreach (var row in offered.EnumerateArray())
            {
                var raw = row.GetRawText();
                var group = row.GetProperty("op").GetString().Split('.')[0];
                if (group is "ship" or "passage") raw = group + ":" + raw;
                if (!screen.Tokens.TryGetValue(raw, out var id)) id = Key();
                next[raw] = id;
                choices[id] = row;
                bool hasArgs=row.TryGetProperty("args",out var data) && data.ValueKind==JsonValueKind.Object;
                buttons.Add(new { id, op=row.GetProperty("op"), label=row.GetProperty("label"),
                                  noSupplies=hasArgs && data.TryGetProperty("noSupplies",out var safe) && safe.ValueKind==JsonValueKind.True,
                                  food=hasArgs && data.TryGetProperty("food",out var food) ? food : (JsonElement?)null,
                                  shipment=hasArgs && data.TryGetProperty("shipment",out var shipment) ? shipment : (JsonElement?)null,
                                  stairs=hasArgs && data.TryGetProperty("stairs",out var stairs) ? stairs : (JsonElement?)null,
                                  confirm=row.TryGetProperty("confirm",out var ask) && ask.GetBoolean() });
            }
        }
        screen.Tokens = next;
        var path = Path.Combine(Path.GetTempPath(), $"stardew-trio-{session}-{seat}.action");
        if (File.Exists(path))
        {
            var text = File.ReadAllText(path);
            string request = "";
            bool waiting = false;
            try
            {
                using var doc = JsonDocument.Parse(text);
                var cmd = doc.RootElement;
                request = cmd.GetProperty("request").GetString();
                var id = cmd.GetProperty("id").GetString();
                var expiry = cmd.GetProperty("expires").GetInt64() - DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                string result;
                if (paused || screen.Cancelled || expiry <= 0 || expiry > 15000 || !choices.TryGetValue(id, out var row))
                    result = "操作已过期、游戏已暂停或选项已变化，请刷新";
                else if (row.TryGetProperty("confirm", out var ask) && ask.GetBoolean() && !cmd.GetProperty("confirmed").GetBoolean())
                    result = "需要玩家确认";
                else
                {
                    var op = row.GetProperty("op").GetString();
                    var args = row.GetProperty("args");
                    // 点击派单台本身会失焦。仅允许尚未起动的一次选择等玩家切回，在原有效期内每次重验。
                    if (!Focused && op.Split('.')[0] is "passage" or "trip" or "arcade" or "casino" or "booth" or "festival" or "entry" or "fair")
                    {
                        waiting = true;
                        return;
                    }
                    result = !Focused && op.StartsWith("ship.") ? "游戏已失焦，未出货" : op.Split('.')[0] switch
                    {
                        "build" => Construction.Run(op,args),
                        "house" => House.Run(op,args),
                        "delivery" => Delivery.Run(op,args),
                        "craft" => Workshop.Run(op,args),
                        "social" => Social.Run(op,args),
                        _ => screen.Run(op,args)
                    };
                }
                screen.Receipt = new {request, result};
            }
            catch (Exception ex)
            {
                screen.Stop("操作异常，已停止");
                screen.Receipt = new {request, result="未确认结果，请核对游戏，不要重复提交。"+ex.Message};
                throw;
            }
            finally
            {
                if (!waiting)
                {
                    File.Delete(path);
                    screen.Tokens.Clear();
                    buttons.Clear();
                }
            }
        }
        screen.View = new {name=Game1.player.Name, map=Game1.currentLocation?.NameOrUniqueName,
            route, worker=seat == "p1" ? null : FarmRoutine.Worker(Game1.player),
            neighbors=seat == "p1" ? null : Neighbors.Read(Game1.player),
            minigame=mini?.GetType().Name, focused=Focused, busy=screen.Busy, shipping=screen.Shipping.Busy, stopped=screen.Note,
            festival=Game1.CurrentEvent is { isFestival:true } e ? new { e.id, control=e.playerControlSequenceID, free=e.playerControlSequence } : null,
            menu=Game1.activeClickableMenu?.GetType().Name, panels, buttons, receipt=screen.Receipt };
    }
}
