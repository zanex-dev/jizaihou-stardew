using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Network;
using static StardewBridge.SeatBinding;

namespace StardewBridge;

// HostView 经 SMAPI 只读已确认的席位和近况。入场与接管仍在游戏更新线程执行。
public sealed class LocalJoin
{
    private const string Usage = "jz_join 查看候选，jz_join p2 角色ID [p3 角色ID ...] 逐个加入，" +
        "jz_join bind p2 角色ID 屏ID 确认手动入场，jz_join cancel 取消并交还控制。";
    private readonly record struct Request(string Seat, Player Actor, int? Screen);
    private sealed class Entry
    {
        public Game1 Instance;
        public SeatBinding Binding;
        public uint Tick;
        public bool Selected;
        public bool CheckLocal;
    }

    private readonly IModHelper helper;
    private readonly IMonitor log;
    private readonly Func<long> milliseconds;
    private long? focusDeadline;
    private readonly List<Player> roster = new();
    private readonly HashSet<long> unavailable = new();
    private readonly Queue<Request> queue = new();
    private readonly Dictionary<int, Entry> active = new();
    private readonly Dictionary<string, int> unfinished = new();
    private Entry pending;
    private World world;
    private ulong saveId;
    private int day;
    private uint hostTick;
    private bool overnight, refreshHost;
    internal event Action<string> Released;
    internal Func<SeatBinding,bool,string> Activity;
    internal Func<SeatBinding,bool,string[]> Status;
    internal Func<IReadOnlyDictionary<long,string>,string[]> Journal;
    internal Func<bool,string> CrewNote;

    internal LocalJoin(IModHelper helper, IMonitor monitor, Func<long> milliseconds = null)
    {
        this.helper = helper;
        log = monitor;
        this.milliseconds = milliseconds ?? (() => Environment.TickCount64);
        Seats.Confirmed = seat => Context.IsMainPlayer
            ? active.Values.Any(e => e.Binding.Seat == seat && GetAssistantId(e.Binding.Screen) != null)
            : Current()?.Seat == seat;
        helper.ConsoleCommands.Add("jz_join", Usage, (_, args) => Command(args));
        helper.Events.Multiplayer.PeerDisconnected += (_, e) =>
        {
            if (!Context.IsMainPlayer) return;
            long id = e.Peer.PlayerID;
            if (focusDeadline.HasValue && queue.Any(r => r.Actor.Id == id)) StopJoining("入场前断线");
            if (pending?.Binding.Farmer == id) Fail("入场时断线");
            foreach (var item in active.Values)
                if (item.Binding.Farmer == id) { Release(item.Binding.Screen); break; }
        };
    }

    private static bool HostReady => Context.ScreenId == 0 && Context.IsMainPlayer && Context.IsWorldReady &&
        !Game1.exitToTitle && Game1.player?.IsLocalPlayer == true && Game1.MasterPlayer == Game1.player;

    // 只在房主屏取名册和 peer。先检查所有空闲角色，避免原版列候选时尝试重分配缺失的小屋。
    private void ReadHost()
    {
        var host = Game1.MasterPlayer;
        if (world.Session == null || saveId != Game1.uniqueIDForThisGame || world.Host != host.UniqueMultiplayerID)
        {
            Cancel();
            saveId = Game1.uniqueIDForThisGame;
            // 主屏快照和任务使用存档目录名，副屏以原版同步的存档 ID 复核。
            world = new(Constants.SaveFolderName, Guid.NewGuid().ToString("N"), host.UniqueMultiplayerID);
        }
        if (day != Game1.Date.TotalDays) StopJoining("换日");
        day = Game1.Date.TotalDays;
        roster.Clear();
        unavailable.Clear();
        roster.Add(new(world.Host, host.Name, true, false, true, 0));
        foreach (var f in Game1.getAllFarmhands())
        {
            long id = f.UniqueMultiplayerID;
            var cabin = Game1.getLocationFromName(f.homeLocation.Value) as Cabin;
            var peer = helper.Multiplayer.GetConnectedPlayer(id);
            bool leaving = Game1.Multiplayer.isDisconnecting(id);
            bool online = f.isActive() && !leaving;
            if (leaving || peer != null || cabin?.isInventoryOpen() == true) unavailable.Add(id);
            int? screen = online && peer?.PlayerID == id && !peer.IsHost ? peer.ScreenID : null;
            roster.Add(new(id, f.Name, f.isCustomized.Value && !f.isUnclaimedFarmhand,
                cabin?.OwnerId == id, online, screen));
        }
    }

    private static string Reason(Issue issue) => issue switch
    {
        Issue.Host => "房主身份未确认", Issue.Configuration => "席位未配置", Issue.Ambiguous => "重名或身份冲突",
        Issue.Unclaimed => "尚未建角", Issue.NoCabin => "缺少本人的小屋", _ => "找不到已配置的角色"
    };

    private void Command(string[] args)
    {
        if (!HostReady) { log.Log("请在本机房主进入存档后执行。", LogLevel.Warn); return; }
        if (args.Length == 1 && args[0] == "cancel")
        {
            Cancel();
            log.Log("已取消入场并交还助手控制，保留原版分屏。", LogLevel.Info);
            return;
        }
        if (overnight || refreshHost) { log.Log("请等次日角色同步完成。", LogLevel.Warn); return; }
        ReadHost();
        if (args.Length == 0)
        {
            log.Log(Usage, LogLevel.Info);
            foreach (var seat in Seats.Names.Keys)
            {
                var issue = Find(world, Seats.Names, seat, roster, out var p);
                string status = issue != Issue.None ? Reason(issue) :
                    p.Screen is int screen ? $"屏 {screen}，{(GetAssistantId(screen) == p.Id ? "已确认" : "手动控制")}" :
                    p.Online || unavailable.Contains(p.Id) ? "已占用" : "可申请";
                log.Log($"{seat} {p.Name} {(p.Id == 0 ? "" : p.Id.ToString(CultureInfo.InvariantCulture))} {status}", LogLevel.Info);
            }
            return;
        }
        if (focusDeadline is long deadline && milliseconds() >= deadline) StopJoining("切回游戏超时");
        if (pending != null || queue.Count != 0) { log.Log("正在入场，请勿重复申请。", LogLevel.Warn); return; }

        bool manual = args[0] == "bind";
        int screenId = 0;
        if (manual ? args.Length != 4 || !int.TryParse(args[3], out screenId) || screenId <= 0 :
            args.Length > 6 || args.Length % 2 != 0) { log.Log(Usage, LogLevel.Warn); return; }
        var requests = new List<Request>();
        var seen = new HashSet<string>();
        for (int i = manual ? 1 : 0; i < args.Length - 1; i += 2)
        {
            string seat = args[i];
            if (!seen.Add(seat) || !long.TryParse(args[i+1], NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture,
                out long id) || id == 0) { log.Log(Usage, LogLevel.Warn); return; }
            var issue = Find(world, Seats.Names, seat, roster, out var actor);
            if (issue != Issue.None || actor.Id != id)
            {
                log.Log($"{seat} 未申请，{(issue == Issue.None ? "角色 ID 不符" : Reason(issue))}。", LogLevel.Warn);
                continue;
            }
            requests.Add(new(seat, actor, manual ? screenId : null));
        }
        foreach (var request in requests) queue.Enqueue(request);
        // 控制台命令在房主屏更新前执行。只给提交时已切出游戏的新申请留出切回时间。
        if (requests.Count != 0 && !Game1.game1.IsActive)
        {
            focusDeadline = milliseconds() + 15000;
            log.Log("请在 15 秒内切回游戏，届时会重新核实入场申请。", LogLevel.Info);
        }
    }

    private void Start(Request request)
    {
        var (seat, approved, screen) = request;
        var issue = Find(world, Seats.Names, seat, roster, out var actor);
        void Refuse(string why) => log.Log($"{seat} 未入场，{why}。可用原版分屏手动进入后再确认。", LogLevel.Warn);
        if (issue != Issue.None) { Refuse(Reason(issue)); return; }
        if (actor != approved || active.Values.Any(e => e.Binding.Seat == seat))
        { Refuse("身份或占用已变，或本席已确认"); return; }

        var runner = GameRunner.instance;
        Game1 instance;
        if (screen is int id)
        {
            instance = runner.gameInstances.Find(g => g.instanceId == id);
            if (!actor.Online || actor.Screen != id || instance == null || runner.gameInstancesToRemove.Contains(instance)
                || active.ContainsKey(id)) { Refuse("手动角色和本地屏不匹配"); return; }
        }
        else
        {
            if (actor.Online || unavailable.Contains(actor.Id)) { Refuse("角色或小屋已占用"); return; }
            if (unfinished.TryGetValue(seat, out int previous) && runner.gameInstances.Exists(g => g.instanceId == previous)
                && !roster.Any(p => p.Screen == previous)) { Refuse($"请先手动完成或退出屏 {previous}"); return; }
            if (roster.Any(p => !p.Online && !p.HasCabin)) { Refuse("有空闲角色缺少自己的小屋"); return; }
            if (!Context.IsPlayerFree || Game1.activeClickableMenu != null || Game1.currentMinigame != null ||
                Game1.IsFading() || !Game1.game1.IsLocalCoopJoinable() || runner.gameInstancesToRemove.Count != 0)
            { Refuse("当前无法增加分屏"); return; }
            var before = runner.gameInstances.ToArray();
            int pad = Enumerable.Range(1, 3).FirstOrDefault(i => before.All(g => g.instancePlayerOneIndex != (PlayerIndex)i));
            if (pad == 0) { Refuse("没有空闲的副屏手柄位"); return; }
            runner.AddGameInstance((PlayerIndex)pad);
            var added = runner.gameInstances.Except(before).ToArray();
            if (added.Length != 1 || added[0].instanceId <= 0 || added[0].instancePlayerOneIndex != (PlayerIndex)pad ||
                before.Any(g => g.instanceId == added[0].instanceId)) { Refuse("无法确认新增的本地屏"); return; }
            instance = added[0];
        }
        pending = new Entry { Instance=instance, Binding=new(world, seat, actor, instance.instanceId),
            Selected=screen.HasValue, Tick=hostTick };
        log.Log($"{seat} 正等待屏 {instance.instanceId} 的角色就绪。", LogLevel.Info);
    }

    private static bool Present(Entry item) => GameRunner.instance.gameInstances.Contains(item.Instance) &&
        !GameRunner.instance.gameInstancesToRemove.Contains(item.Instance) && item.Instance.instanceId == item.Binding.Screen;

    private bool Matches(Entry item, out Player actor) =>
        Find(world, Seats.Names, item.Binding.Seat, roster, out actor) == Issue.None &&
        actor.Id == item.Binding.Farmer && Present(item);

    private void AdvanceHost(uint tick)
    {
        hostTick = tick;
        if (!HostReady) { Cancel(); return; }
        ReadHost();
        if (refreshHost)
        {
            refreshHost = false;
            foreach (var entry in active.Values) entry.Tick=tick;
        }
        foreach (var item in active.Values)
            if (!Matches(item, out var actor) || !actor.Online || actor.Screen != item.Binding.Screen ||
                unchecked(tick - item.Tick) > 1) Release(item.Binding.Screen);

        if (pending == null)
        {
            if (!focusDeadline.HasValue && queue.Count > 0) Start(queue.Dequeue());
            return;
        }
        if (unchecked(tick - pending.Tick) >= 1800) Fail("等待入场超时");
        else if (!Matches(pending, out var p) || p.Screen != null && p.Screen != pending.Binding.Screen ||
            !pending.Selected && (p.Online || unavailable.Contains(p.Id))) Fail("角色、屏幕或占用已变");
    }

    private void SelectFarmhand()
    {
        if (Context.IsWorldReady) { Fail("已经有人手动进入"); return; }
        if (Game1.activeClickableMenu == null) return;
        if (Game1.activeClickableMenu is not FarmhandMenu menu ||
            menu.client is not LidgrenClient { address: "localhost", timedOut: false } ||
            menu.loading || menu.approvingFarmhand || menu.selected >= 0)
        { Fail("菜单或连接已变"); return; }
        if (menu.gettingFarmhands || menu.client.availableFarmhands == null) return;
        if (!Matches(pending, out var actor)) { Fail("身份已变"); return; }
        FarmhandMenu.FarmhandSlot selected = null;
        foreach (var item in menu.MenuSlots)
        {
            if (item is not FarmhandMenu.FarmhandSlot slot || slot.Farmer is not Farmer f) continue;
            if (f.UniqueMultiplayerID != actor.Id && !string.Equals(f.Name?.Trim(), actor.Name, StringComparison.OrdinalIgnoreCase))
                continue;
            if (selected != null || f.UniqueMultiplayerID != actor.Id || f.Name != actor.Name || !f.isCustomized.Value ||
                slot.BelongsToAnotherPlayer() || !menu.client.availableFarmhands.Contains(f))
            { Fail("选角冲突或角色不可用"); return; }
            selected = slot;
        }
        if (selected == null) { Fail("列表中没有获准的角色"); return; }
        pending.Selected = true;
        selected.Activate();
    }

    private bool SameWorld() => Context.IsWorldReady && !Game1.exitToTitle && saveId == Game1.uniqueIDForThisGame &&
        (Context.IsMainPlayer || Game1.serverHost != null) && Game1.MasterPlayer?.UniqueMultiplayerID == world.Host;

    // 夜间不同本地实例的更新可以错开。只保留房主选中的候选，复验前不提供身份。
    internal void EndDay()
    {
        StopJoining("换日");
        overnight=true;
        foreach (var entry in active.Values) entry.CheckLocal=true;
    }

    internal void BeginDay()
    {
        overnight=false;
        refreshHost=active.Count!=0;
    }

    internal void Tick(uint tick, bool paused = false)
    {
        if (pending == null && queue.Count == 0 && active.Count == 0) return;
        try
        {
            int screen = Context.ScreenId;
            if (paused || HostReady && (Game1.paused || Game1.HostPaused)) StopJoining("已暂停");
            else if (focusDeadline is long deadline && milliseconds() >= deadline) StopJoining("切回游戏超时");
            else if (Game1.game1.IsActiveNoOverlay)
            {
                if (screen == 0) focusDeadline = null;
            }
            else if (!focusDeadline.HasValue || Game1.game1.IsActive) StopJoining("已失焦");
            if (overnight || refreshHost && screen!=0) return;
            if (screen == 0) { AdvanceHost(tick); return; }
            bool entering = pending?.Binding.Screen == screen;
            var item = entering ? pending : active.GetValueOrDefault(screen);
            if (item == null) return;
            if (hostTick != tick || item.Instance != Game1.game1 || !Present(item) || Game1.exitToTitle)
            { Release(screen); return; }
            if (!item.Selected) { SelectFarmhand(); return; }
            if (entering && !Context.IsWorldReady) return;
            var f = Game1.player;
            if (!SameWorld() || f == null || f.UniqueMultiplayerID != item.Binding.Farmer) { Release(screen); return; }
            if (entering && Matches(item, out var actor) && actor.Screen == null) return;
            var local = new Local(screen, f.UniqueMultiplayerID, f.Name, Context.IsWorldReady,
                f.IsLocalPlayer, Context.IsMainPlayer, Context.IsSplitScreen);
            if (!item.Binding.Check(world, Seats.Names, roster, local)) { Release(screen); return; }
            item.Tick = tick;
            item.CheckLocal=false;
            if (!entering) return;
            pending = null;
            unfinished.Remove(item.Binding.Seat);
            active.Add(screen, item);
            log.Log($"{item.Binding.Seat} 已确认，角色 {item.Binding.Farmer} 在本地屏 {screen}。", LogLevel.Info);
        }
        catch
        {
            Cancel();
            throw;
        }
    }

    public long? GetAssistantId(int screen)
    {
        if (overnight || refreshHost || !active.TryGetValue(screen, out var item) || item.CheckLocal ||
            !SameWorld() || !item.Binding.Bound ||
            unchecked(hostTick - item.Tick) > 1 || !Matches(item, out var actor) || actor.Screen != screen) return null;
        if (Context.IsMainPlayer)
        {
            var peer = helper.Multiplayer.GetConnectedPlayer(actor.Id);
            if (peer?.PlayerID != actor.Id || peer.IsHost || peer.ScreenID != screen ||
                Game1.Multiplayer.isDisconnecting(actor.Id)) return null;
        }
        if (Context.ScreenId == screen && (Game1.game1 != item.Instance || Game1.player?.IsLocalPlayer != true ||
            !Context.IsSplitScreen || Game1.player.UniqueMultiplayerID != actor.Id || Game1.player.Name != actor.Name)) return null;
        return actor.Id;
    }

    // 主屏和副屏可能在同一帧分开更新。读近况前重新核对当前身份，不能沿用原屏号。
    public string GetAssistantActivity(int screen,long farmerId,bool chinese)
    {
        if (!Context.IsMainPlayer || Context.ScreenId!=0 || screen<=0 ||
            GetAssistantId(screen)!=farmerId) return null;
        return Activity?.Invoke(active[screen].Binding,chinese);
    }

    // [席位, 状态码, 短词, 详情]。每次返回独立数组，不向 HUD 暴露账本或游戏实例。
    public string[] GetAssistantStatus(int screen,long farmerId,bool chinese)
    {
        if (!HostReady || !Game1.game1.IsActiveNoOverlay || Game1.paused || Game1.HostPaused ||
            screen<=0 || GetAssistantId(screen)!=farmerId) return null;
        return Status?.Invoke(active[screen].Binding,chinese);
    }

    public string[] GetFarmJournal()
    {
        if (!HostReady || !Game1.game1.IsActiveNoOverlay || Game1.paused || Game1.HostPaused || overnight || refreshHost)
            return null;
        var seats=new Dictionary<long,string>();
        foreach (var (screen,item) in active)
            if (GetAssistantId(screen) is long id && id==item.Binding.Farmer)
                seats.Add(id,item.Binding.Seat);
        return seats.Count==0 ? null : Journal?.Invoke(seats);
    }

    public string GetCrewNote(bool chinese)
    {
        if (!Context.IsMainPlayer || Context.ScreenId!=0 || active.Count<2) return null;
        foreach (int screen in active.Keys)
            if (GetAssistantId(screen)==null) return null;
        return CrewNote?.Invoke(chinese);
    }

    internal SeatBinding Current() =>
        GetAssistantId(Context.ScreenId) != null ? active[Context.ScreenId].Binding : null;

    // 换日时只为原实例上的提示核对身份。Current 和对外的助手接口仍关闭。
    internal SeatBinding OvernightSeat()
    {
        int screen=Context.ScreenId;
        if (!overnight || screen==0 || Context.IsMainPlayer || !Context.IsSplitScreen || !SameWorld() ||
            !active.TryGetValue(screen,out var item) || item.Instance!=Game1.game1 || !Matches(item,out var actor) ||
            actor.Screen!=screen || Game1.player is not { IsLocalPlayer:true } me || me.Name!=actor.Name ||
            !item.Binding.Owns(screen,me.UniqueMultiplayerID)) return null;
        return item.Binding;
    }

    private void Fail(string why)
    {
        var item = pending;
        pending = null;
        // 只记实例号防止反复新增空屏，不复用该屏的选角权。
        unfinished[item.Binding.Seat] = item.Binding.Screen;
        item.Binding.Revoke();
        log.Log($"{item.Binding.Seat} 未确认，{why}。保留分屏，可手动进入后再确认。", LogLevel.Warn);
    }

    private void StopJoining(string why)
    {
        focusDeadline = null;
        if (queue.Count != 0) log.Log($"{why}，已取消剩余入场申请。", LogLevel.Info);
        queue.Clear();
        if (pending != null) Fail(why);
    }

    internal void Release(int screen)
    {
        if (queue.TryPeek(out var request) && request.Screen == screen) StopJoining("本屏退出或接管");
        if (pending?.Binding.Screen == screen) Fail("本屏退出、接管或身份已变");
        if (!active.Remove(screen, out var entry)) return;
        entry.Binding.Revoke();
        Released?.Invoke(entry.Binding.Seat);
        log.Log($"{entry.Binding.Seat} 已交还手动控制。", LogLevel.Info);
    }

    internal void Cancel()
    {
        overnight=refreshHost=false;
        StopJoining("已撤销");
        foreach (int screen in active.Keys) Release(screen);
        roster.Clear();
        unavailable.Clear();
        world = default;
    }
}
