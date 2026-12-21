using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text.Json;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;

namespace StardewBridge;

public sealed class ModEntry : Mod
{
    private readonly JrpServer server = new();
    // F6 只替换普通求助。蟹笼的票、每日巡收与等待中的补饵都由 orders 保存。
    private object help;
    private HelpFeedback feedback;
    private OutingNote outing;
    private readonly CompanionSignal company=new();
    private HostVoice voice;
    private bool HostReady => Context.ScreenId==0 && CanReadCrew && Game1.player.IsLocalPlayer &&
        Game1.game1.IsActiveNoOverlay && !Game1.IsChatting && Game1.textEntry==null && Game1.activeClickableMenu==null &&
        Game1.currentMinigame==null && !Game1.dialogueUp && !Game1.eventUp && Game1.CurrentEvent==null &&
        !Game1.IsFading() && Game1.currentLocation!=null && Game1.locationRequest==null;
    private static bool Chinese => LocalizedContentManager.CurrentLanguageCode==LocalizedContentManager.LanguageCode.zh;
    private string potResult;
    private readonly List<PotOrder> orders = new();
    private BaitChest chest;
    private Depot depot;
    private bool paused;
    private bool hadFocus;
    private int keep = 2;
    // 跨日保留本次联机的派工标记。撤销、暂停、回标题后，旧控制器不能续派。
    private string routineId = Guid.NewGuid().ToString("N");
    private readonly Dictionary<string,int> takeovers = new();
    private object farmWork;
    private FarmPaths survey=new();
    private FarmPaths.Survey paths;
    private long workUpdated;
    private LocalJoin join;
    private readonly NativeFrame native=new(()=>WorldFacts.Read(SeatWalk.Blocked));
    private readonly Dictionary<string,JobLedger> ledgers=new();
    private readonly Dictionary<string,NativeWork> workers=new();
    private Bedtime.HostNight hostNight;
    private readonly Dictionary<string,Bedtime.Night> nights=new();
    private readonly HashSet<string> nightPrompts=new();
    private bool hostSawNotice;
    private readonly Dictionary<(string op,int x,int y),JobRequest> fields=new();
    private readonly Dictionary<string,(RoundPlan plan,SeedBudget seeds,VisitAllowance visits)> rounds=new();
    private JsonElement community;
    private long communityAt;
    private sealed record Plant(int slot,string stamp,string seedId=null);
    private long sample;

    public override object GetApi() => join;

    private bool CanReadCrew => Context.IsWorldReady && Context.IsMainPlayer && hadFocus &&
        !paused && !hostNight.ChangingDay && !Game1.paused && !Game1.HostPaused;

    private NativeWork CrewWork(SeatBinding binding) =>
        CanReadCrew && workers.TryGetValue(binding.Seat,out var work) && work.Binding==binding &&
        !string.IsNullOrEmpty(work.Map) ? work : null;

    private string Role(JobInbox box) => feedback?.OnTheWay(box.Ledger,box.Farmer)==true
        ? "help" : company.Role(box.Ledger,box.Farmer);

    private string Activity(SeatBinding binding,bool chinese) => CrewWork(binding) is { } work
        ? CrewActivity.Describe(work.Inbox.Ledger,work.Inbox.Farmer,work.Map,chinese,Role(work.Inbox)) : null;

    private string[] Status(SeatBinding binding,bool chinese)
    {
        if (CrewWork(binding) is not { } work) return null;
        var box=work.Inbox;
        return CrewActivity.Status(box.Seat,box.Ledger,box.Farmer,work.Map,chinese,Role(box),
            company.RecentAdvice(box.Ledger,work.Map));
    }

    private void Release(string seat)
    {
        company.Clear();
        outing=null;
        if (feedback?.Seat==seat) feedback=null;
        nightPrompts.Remove(seat);
        Actions.Revoke(seat);
        foreach (var work in workers.Values)
            if (work.Involves(seat))
            {
                if (feedback?.Seat==work.Inbox.Seat) feedback=null;
                work.Stop("released");
                native.Remove(work.Inbox.Seat);
            }
        workers.Remove(seat);
        native.Remove(seat);
    }

    private void StopWork(string reason, bool reset=false)
    {
        voice.Stop();
        company.Clear();
        feedback=null;
        outing=null;
        nightPrompts.Clear();
        hostSawNotice=false;
        foreach (var work in workers.Values) work.Stop(reason);
        native.Clear();
        if (reason is "f7" or "focus_lost" or "title" or "pause_changed")
        {
            foreach(var round in rounds.Values) round.seeds.Revoke();
            rounds.Clear();
        }
        if (!reset) return;
        survey=new();
        paths=null;
        workers.Clear();
        ledgers.Clear();
        nights.Clear();
        fields.Clear();
        hostNight=default;
        community=default;
    }

    private NativeWork LocalWork()
    {
        var binding=join.Current();
        return binding!=null && workers.TryGetValue(binding.Seat,out var work) && work.Binding==binding ? work : null;
    }

    private long? AssistantId(string seat)
    {
        if (!workers.TryGetValue(seat,out var other)) return null;
        var target=other.Binding;
        return target.Bound && target.Seat==seat && join.GetAssistantId(target.Screen)==target.Farmer
            ? target.Farmer : null;
    }

    private bool Relay(JobRequest cmd)
    {
        if (!workers.TryGetValue(cmd.args.owner,out var owner) || !owner.Binding.Bound) return false;
        var p=cmd.args.tile;
        JobReceipt last=null;
        if (fields.TryGetValue((cmd.op,p[0],p[1]),out var old))
        {
            if (old.manual!=takeovers.GetValueOrDefault(old.seat) || !ledgers.TryGetValue(old.seat,out var history) ||
                (last=history.Find(old.request))==null) return false;
        }
        return owner.Inbox.CanRelay(cmd,last,DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
    }

    private bool Ticket(string id,string seat)
    {
        bool Matches(object item)
        {
            if (item==null) return false;
            var row=JsonSerializer.SerializeToElement(item);
            return row.GetProperty("id").GetString()==id &&
                (!row.TryGetProperty("to",out var to) || to.GetString()=="auto" || to.GetString()==seat);
        }
        return Matches(help) || orders.Exists(o=>!o.Cancelled && !o.Paused && Matches(o.Ticket));
    }

    private bool CanGive(VisitGift gift)
    {
        if (gift==null) return true;
        if (community.ValueKind!=JsonValueKind.Object || Environment.TickCount64-communityAt>3000 ||
            community.GetProperty("partial").GetBoolean()) return false;
        foreach(var need in community.GetProperty("needs").EnumerateArray())
            if (need.GetProperty("id").GetString()==gift.id) return false;
        return true;
    }

    private IJobAction Create(SeatBinding binding,JobInbox box,JobRequest cmd,long s,long d,JsonElement row,
        Func<int,int,bool> reserved)
    {
        var ledger=box.Ledger;
        var a=cmd.args;
        var tile=a.tile;
        var plot=box.Plot;
        foreach(var other in workers.Values)
        {
            if (other.Inbox.Seat==cmd.seat || other.Inbox.Ledger.Active is not { } peer) continue;
            if (peer.args.map==a.map && peer.args.tile[0]==tile[0] && peer.args.tile[1]==tile[1] &&
                cmd.op is "water" or "harvest" or "till" or "sow" or "feed" or "pet" or "collect" or "take" or
                    "store" or "depot_store" or "depot_take" or "visit" or "talk") return null;
            if (cmd.op is "feed" or "buy" && cmd.op==peer.op) return null;
            if (cmd.op=="sow" && peer.op=="sow" && a.Read<Plant>()?.seedId==peer.args.Read<Plant>()?.seedId)
                return null;
            if (cmd.op is "pet" or "collect" && peer.op is "pet" or "collect" &&
                a.Read<AnimalTarget>()?.animalId is string id && id==peer.args.Read<AnimalTarget>()?.animalId)
                return null;
        }
        (RoundPlan plan,SeedBudget seeds,VisitAllowance visits) round=default;
        if (cmd.op is "buy" or "visit")
        {
            var plan=RoundPlan.Read(cmd,row);
            if (plan==null) return null;
            if (!rounds.TryGetValue(plan.id,out round))
                rounds[plan.id]=round=(plan,new SeedBudget(cmd.save,cmd.routine,plan.gold),new VisitAllowance(plan));
            if (round.plan!=plan) return null;
        }
        if (cmd.op is "walk" or "travel" or "emote") feedback?.Track(ledger,cmd,row,Game1.player.Name);
        if (cmd.op is "walk" or "travel" or "fish" && row.TryGetProperty("follow",out _))
            company.Track(ledger,cmd,row);
        if (cmd.op is "walk" or "travel" or "emote" && row.TryGetProperty("outing",out _))
            (outing??=new OutingNote()).Track(ledger,cmd,row,Environment.TickCount64);
        switch (cmd.op)
        {
            case "walk": return new SeatWalk(binding,ledger,cmd,s,d,reserved:reserved);
            case "travel": return new Travel(binding,ledger,cmd,s,d,reserved,a.data.HasValue ? a.map : null);
            case "water": case "harvest":
                bool relay=a.owner!=cmd.seat;
                if (relay) plot=workers[a.owner].Inbox.Plot;
                fields[(cmd.op,tile[0],tile[1])]=cmd;
                return new FieldWork(binding,ledger,cmd,s,d,plot,relay,reserved);
            case "till": case "sow": case "refill":
                var plant=a.Read<Plant>();
                if (plant==null || plant.slot<0 || string.IsNullOrEmpty(plant.stamp)) return null;
                return new Growing(binding,ledger,cmd,s,d,plot,plant.slot,plant.stamp,plant.seedId,reserved);
            case "take": case "store": case "depot_take": case "depot_store":
                return a.Read<InventoryMove>() is { } move ?
                    new InventoryWork(binding,ledger,cmd,s,d,move,()=>depot) : null;
            case "bedtime":
                return new Bedtime(binding,ledger,cmd,s,d,nights[cmd.seat],reserved){ Host=()=>hostNight };
            case "seed_quote": return new SeedPurchase(binding,ledger,cmd,s,d);
            case "buy":
                return a.Read<SeedOrder>() is { } order ? new SeedPurchase(binding,ledger,cmd,s,d,order,round.seeds) : null;
            case "pet": case "feed": case "collect":
                return a.Read<AnimalTarget>() is { } animal ? new AnimalWork(binding,ledger,cmd,s,d,animal,reserved) : null;
            case "craft":
                return a.Read<CraftOrder>() is { } craft ? new Workshop.Craft(binding,ledger,cmd,s,d,craft) : null;
            case "talk": case "visit":
                var visit=a.Read<VisitTarget>();
                if (visit==null || string.IsNullOrWhiteSpace(visit.name) || cmd.op=="talk" && visit.gift!=null ||
                    !CanGive(visit.gift) || cmd.op=="visit" && !round.visits.Claim(cmd.day,visit.gift!=null)) return null;
                return new Visit(binding,ledger,cmd,s,d,visit,
                    target=>target==visit && ledger.Owns(cmd) && cmd.routine==routineId && CanGive(target.gift),reserved);
            case "say": case "emote": case "clear_area": case "till_area": case "fish": case "rest": case "close_menu":
                return a.Read<FreeChoice>() is { } choice ? new FreeActions(binding,ledger,cmd,s,d,plot,choice,
                    id=>Ticket(id,cmd.seat),reserved,AssistantId) : null;
            default: return null;
        }
    }

    private void RunWork(SeatBinding binding)
    {
        string seat=binding.Seat;
        int day=Game1.Date.TotalDays;
        string map=Game1.currentLocation?.NameOrUniqueName;
        if (!workers.TryGetValue(seat,out var work) || work.Binding!=binding)
        {
            if (work!=null) Release(seat);
            if (!ledgers.TryGetValue(seat,out var ledger))
                ledgers[seat]=ledger=new JobLedger(binding.Farm.Save,Actions.Session,day,seat);
            nights.TryAdd(seat,new Bedtime.Night());
            var inbox=new JobInbox(ledger,seat,binding.Farmer.ToString(CultureInfo.InvariantCulture),
                Budget.Plot(seat,Game1.player.Name)){Relay=Relay};
            bool Reserved(int x,int y)
            {
                foreach (var (key,other) in workers)
                    if (key!=seat && other.NextMap==Game1.currentLocation?.NameOrUniqueName &&
                        other.NextTile==(x,y)) return true;
                return false;
            }
            workers[seat]=work=new NativeWork(binding,inbox,takeovers,(cmd,s,d,row)=>Create(binding,inbox,cmd,s,d,row,Reserved));
        }
        try
        {
            bool sleep=hostNight.Due;
            bool enabled=!paused && hadFocus && (!hostNight.ReadyCheck || hostNight.Waiting) &&
                !hostNight.ChangingDay && Game1.game1.IsActiveNoOverlay && !Game1.paused && !Game1.HostPaused &&
                (!string.IsNullOrEmpty(map) || work.Busy && Game1.locationRequest!=null);
            bool free=Context.IsPlayerFree && Game1.player.CanMove && !Game1.player.UsingTool &&
                Game1.currentMinigame==null && Game1.locationRequest==null && !Game1.IsFading();
            bool wasBusy=work.Busy;
            bool close=!sleep && enabled && !wasBusy && Game1.activeClickableMenu!=null &&
                !Game1.dialogueUp && Game1.CurrentEvent==null && FreeActions.MenuStamp()!=null;
            if (!wasBusy) free=sleep ? nights[seat].CanStart(binding,hostNight) : free || close;
            var row=NativeWork.Take(Actions.Slot(seat));
            work.Tick(row,++sample,DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),Environment.TickCount64,
                routineId,day,map,enabled,free,Actions.LocalBusy,sleep,close);
            if (!wasBusy && work.Busy) Actions.NativeStarted(seat);
        }
        catch
        {
            work.Stop("exception");
            native.Remove(seat);
            throw;
        }
    }

    private void AfterUpdate(uint tick)
    {
        var work=LocalWork();
        try { work?.ReleaseFrame(); }
        finally { Actions.AfterTick(); }
        if(hostNight.ChangingDay && !paused && hadFocus && Context.IsWorldReady &&
            !Context.IsMainPlayer && tick%15==0 && join.OvernightSeat() is { } binding)
        {
            string seat=binding.Seat;
            if(Game1.activeClickableMenu?.GetType().Name is "DialogueBox" or "ShippingMenu" or "LevelUpMenu")
            {
                nightPrompts.Add(seat);
                if(nights.TryGetValue(seat,out var night))
                    night.Notice(binding,routineId,hostSawNotice && !hostNight.Blocked);
            }
            else nightPrompts.Remove(seat);
        }
        if (work==null || tick%15!=0 || !Context.IsWorldReady || Game1.currentLocation==null) return;
        var box=work.Inbox;
        native.Capture(work.Binding,box,Game1.Date.TotalDays,takeovers.GetValueOrDefault(box.Seat),sample,
            DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
            work.Busy ? "busy" : box.Grants.Count>0 ? "ready" : "unavailable",InventoryWork.Nearby(),
            new {shop=SeedPurchase.Read(),animals=AnimalWork.Read(),visits=Visit.Choices(),
                recipes=Workshop.Recipes(),social=FreeActions.Read(Actions.Session)},nights[box.Seat].Observe(work.Binding));
    }

    public override void Entry(IModHelper helper)
    {
        Budget.Load(helper);
        voice=new HostVoice(helper.DirectoryPath,line=>Monitor.LogOnce(line,LogLevel.Warn));
        HostVoiceHud.Bind(helper,()=>voice.Available && HostReady && Context.IsPlayerFree,()=>voice.Status);
        join=new LocalJoin(helper,Monitor);
        join.Activity=Activity;
        join.Status=Status;
        join.Journal=seats=>CanReadCrew ? FarmJournal.Read(Actions.Session,Game1.Date.TotalDays,seats) : null;
        join.CrewNote=chinese=>CanReadCrew ? outing?.Read(Environment.TickCount64,chinese,Seats.Name) : null;
        join.Released+=Release;
        server.Start(8771);
        helper.Events.GameLoop.UpdateTicking += (_, e) =>
        {
            join.Tick(e.Ticks,paused);
            if (Context.IsWorldReady && Context.IsMainPlayer)
            {
                voice.Load();
                hostNight=Bedtime.ReadHost();
                // 和 Blocked 同时采样，避免把弹窗刚出现的那一帧误判为房主已确认。
                if(hostNight.ChangingDay && hostNight.Blocked && !hostSawNotice && !paused && hadFocus)
                    hostSawNotice=Bedtime.EarthquakeNotice();
                if (depot!=null && !depot.Valid()) depot=null;
                // 助手走一段路可能耗时几十秒。即使控制器回来查询时已重新聚焦，也要撤掉此前的派单。
                bool active = Game1.game1.IsActiveNoOverlay;
                if (hadFocus && !active)
                {
                    routineId = Guid.NewGuid().ToString("N");
                    StopWork("focus_lost");
                    Actions.CancelFarmInput(manual:false);
                }
                hadFocus = active;
                if (CanReadCrew) company.BeforeUpdate();
                else { company.Clear(); voice.Stop(); }
            }
            Actions.Tick(paused,routineId,takeovers);
            if (join.Current() is { } binding) RunWork(binding);
        };
        helper.Events.GameLoop.UpdateTicked += (_, e) =>
        {
            AfterUpdate(e.Ticks);
            if (CanReadCrew) company.AfterUpdate(Environment.TickCount64);
            if (CanReadCrew && e.Ticks%15==0 && Game1.IsHudDrawn && Game1.activeClickableMenu==null &&
                !Game1.dialogueUp && Game1.currentMinigame==null && Game1.CurrentEvent==null &&
                (feedback?.Poll(Environment.TickCount64,Chinese) ?? company.Poll(Chinese) ??
                    (e.Ticks%60==0 && workers.Count>0 ? company.Advice(routineId,Chinese,ledgers) : null)) is { } notice)
                Game1.showGlobalMessage(notice);
            if (Context.IsWorldReady && Context.IsMainPlayer && workers.Count>0 && !hostNight.ChangingDay)
                survey.Tick(DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
            if (!Context.IsWorldReady || e.Ticks % 15 != 0 || e.Ticks % 60 == 0 ||
                !Actions.Fast && workers.Count==0) return;
            if (Game1.currentMinigame != null || Game1.CurrentEvent?.isFestival == true || Actions.LocalBusy)
                Actions.Update(paused,LocalWork()?.Busy==true,routineId,takeovers);
            if (Context.IsMainPlayer) Publish();
        };
        helper.Events.GameLoop.OneSecondUpdateTicked += (_, _) =>
        {
            if (!Context.IsWorldReady) return;
            Actions.Update(paused,LocalWork()?.Busy==true,routineId,takeovers);
            if (Context.IsMainPlayer) Publish();
            else foreach (var order in orders) order.Tick(chest);
        };
        helper.Events.Input.ButtonPressed += (_, e) =>
        {
            if (Context.ScreenId!=0)
            {
                if (join.Current() is { } local)
                    takeovers[local.Seat]=takeovers.GetValueOrDefault(local.Seat)+1;
                join.Release(Context.ScreenId);
                return;
            }
            if (voice.Available && helper.Input.IsDown(SButton.V) && !helper.Input.IsSuppressed(SButton.V) &&
                !helper.Input.IsSuppressed(e.Button) && HostReady && Context.IsPlayerFree && voice.Key(e.Button))
            {
                helper.Input.Suppress(e.Button);
                return;
            }
            if ((e.Button != SButton.F4 && e.Button != SButton.F6 && e.Button != SButton.F7 && e.Button != SButton.F5 && e.Button != SButton.F9)
                || !Context.IsWorldReady || !Context.IsMainPlayer || !Game1.player.IsLocalPlayer)
                return;

            bool shift = helper.Input.IsDown(SButton.LeftShift) || helper.Input.IsDown(SButton.RightShift);
            bool ctrl = helper.Input.IsDown(SButton.LeftControl) || helper.Input.IsDown(SButton.RightControl);
            bool alt = helper.Input.IsDown(SButton.LeftAlt) || helper.Input.IsDown(SButton.RightAlt);
            void Say(string scene)
            {
                if (voice.Available && HostReady && !helper.Input.IsSuppressed(e.Button)) voice.Say(scene);
            }
            if (alt && (ctrl || (e.Button != SButton.F5 && !(e.Button == SButton.F6 && shift)))) return;
            if (e.Button == SButton.F4)
            {
                if (helper.Input.IsSuppressed(e.Button) || !HostReady) return;
                string seat=ctrl ? (shift ? "p4" : "p3") : shift ? "p2" : "auto";
                if (Game1.player.UsingTool ? !company.Cancels(seat) : !Context.IsPlayerFree || !Game1.player.CanMove)
                    return;
                var message=company.Toggle(seat,Chinese,out string line);
                if (message==null) return;
                helper.Input.Suppress(e.Button);
                Publish();
                Game1.showGlobalMessage(message);
                voice.Say(line);
                return;
            }
            if (e.Button == SButton.F7 && !shift && !ctrl)
            {
                routineId = Guid.NewGuid().ToString("N");
                depot = null;
                StopWork("f7");
                join.Cancel();
                Actions.StopAll();
                ClearOrders();
                Publish();
                Game1.showGlobalMessage("已撤销求助、派单和物资箱授权，停止小游戏输入");
                Say("cancel_task");
                return;
            }
            if (e.Button == SButton.F9 && shift && ctrl)
            {
                paused = !paused;
                routineId = Guid.NewGuid().ToString("N");
                StopWork("pause_changed");
                Actions.StopAll();
                foreach (var item in orders) item.Paused = paused;
                Game1.showGlobalMessage(paused ? "已暂停派单" : "已恢复派单");
                Publish();
                return;
            }
            // 再次按同一组合可从任何地点撤回，不依赖当前光标。
            if (e.Button == SButton.F6 && shift && ctrl)
            {
                if (depot != null)
                {
                    depot = null;
                    Game1.showGlobalMessage("已解除农场物资箱授权");
                }
                else
                {
                    if (paused || !Context.IsPlayerFree) return;
                    var cursor = e.Cursor.Tile;
                    depot = Depot.Select((int)Math.Floor(cursor.X),(int)Math.Floor(cursor.Y));
                    Game1.showGlobalMessage(depot == null ? "请面向或指向身边空闲的农场普通箱" :
                        $"已授权助手存取物资箱 {depot.Where}，再按 Ctrl+Shift+F6 撤销");
                }
                Publish();
                return;
            }
            if (!Context.IsPlayerFree) return;
            var tile = e.Cursor.Tile;
            int x = (int)Math.Floor(tile.X), y = (int)Math.Floor(tile.Y);
            var previous = orders.Find(o => o.At(Game1.currentLocation.NameOrUniqueName, x, y));
            if (e.Button == SButton.F9)
            {
                if (shift || ctrl)
                {
                    keep = Math.Max(0, keep + (shift ? 1 : -1));
                    if (chest != null) chest.Keep = keep;
                    Game1.showGlobalMessage($"给房主留 {keep} 份普通鱼饵");
                }
                else
                {
                    var next = BaitChest.Select(x, y, keep);
                    if (next == null) { Game1.showGlobalMessage("请指向身边的普通共享箱"); return; }
                    ClearPots();
                    bool unbind = chest?.BoundTo(x, y) == true;
                    chest?.Revoke();
                    chest = unbind ? null : next;
                    Game1.showGlobalMessage(chest == null ? "已解除共享箱授权" : $"已指定鱼饵箱，给房主留 {keep} 份");
                    if (chest!=null) Say("bait_chest");
                }
                Publish();
                return;
            }
            if (shift && ctrl)
            {
                if (e.Button == SButton.F5 && previous != null)
                {
                    previous.Daily = !previous.Daily;
                    Game1.showGlobalMessage(previous.Daily ? "本次联机每天巡收" : "已关闭每日巡收");
                    Publish();
                }
                return;
            }
            if (e.Button == SButton.F7)
            {
                if (previous != null) Withdraw(previous);
                if (ctrl)
                {
                    Publish();
                    Game1.showGlobalMessage(previous == null ? "此处没有委托" : "已撤销这只笼的委托");
                    return;
                }
                potResult = CrabPots.Tend(x, y);
                Publish();
                Game1.showGlobalMessage(potResult);
                return;
            }

            if (e.Button == SButton.F5 && alt && !shift)
            {
                potResult = Place(x, y);
                Game1.showGlobalMessage(potResult);
                Publish();
                return;
            }
            string to = shift ? (alt ? "p4" : "p2") : ctrl ? "p3" : null;
            string target = Seats.Name(to);
            if (to == null ? !Seats.Any : target == null)
            {
                Game1.showGlobalMessage(to == null ? "没有可用助手，请检查席位配置" :
                    $"{to.ToUpperInvariant()} 未启用或角色名重复，请检查席位配置");
                return;
            }
            string id = Guid.NewGuid().ToString("N");
            var at = Position();
            if (e.Button == SButton.F5)
            {
                var selected = PotOrder.Select(id, to ?? "auto", x, y);
                if (selected == null)
                {
                    Game1.showGlobalMessage(Game1.timeOfDay >= 2200 ? "已收工，明天再试" : "请指向身边助手的蟹笼或无主蟹笼");
                    return;
                }
                if (previous != null) Withdraw(previous);
                selected.Assign(Landing(x, y));
                selected.Paused = paused;
                selected.Daily = previous?.Daily ?? false;
                orders.Add(selected);
                Publish();
                Game1.showGlobalMessage(to == null ? "已委托队友照料蟹笼" : $"已请 {target} 照料蟹笼");
                Say("delegate_crabpot");
                return;
            }
            help = to == null ? new { id, at } : new { id, at, to };
            var spot=Game1.player.TilePoint;
            feedback=new HelpFeedback(id,to,Game1.currentLocation.NameOrUniqueName,spot.X,spot.Y);
            Publish();
            Game1.showGlobalMessage(HelpFeedback.Request(target,Chinese));
            Say("call_helper");
        };
        helper.Events.GameLoop.DayEnding += (_, _) =>
        {
            if (!Context.IsMainPlayer) return;
            join.EndDay();
            StopWork("day_ending");
            Actions.StopAll();
        };
        helper.Events.GameLoop.DayStarted += (_, _) =>
        {
            if (!Context.IsMainPlayer) return;
            join.BeginDay();
            StopWork("day_changed",reset:true);
            if (!FarmJournal.Forget(Actions.Session)) Monitor.LogOnce("上个游戏日的日记摘录未能清理。", LogLevel.Trace);
            Actions.BeginDay();
            farmWork = null;
            var daily = new List<PotOrder>();
            foreach (var order in orders)
                if (order.NextDay() is { } next) { next.Paused = paused; daily.Add(next); }
            ClearOrders();
            orders.AddRange(daily);
            potResult = null;
            Publish();
        };
        helper.Events.GameLoop.ReturnedToTitle += (_, _) =>
        {
            if (Context.ScreenId!=0) { join.Release(Context.ScreenId); return; }
            StopWork("title",reset:true);
            voice.Unload();
            join.Cancel();
            ClearOrders();
            if (!FarmJournal.Forget(Actions.Session)) Monitor.LogOnce("本局日记摘录未能清理。", LogLevel.Trace);
            FarmRoutine.ResetPlants();
            Actions.Reset();
            routineId = Guid.NewGuid().ToString("N");
            farmWork = null;
            takeovers.Clear();
            hadFocus = false;
            chest?.Revoke();
            chest = null;
            depot = null;
            paused = false;
            keep = 2;
            potResult = null;
            server.Publish(null);
        };
    }

    private void ClearOrders()
    {
        ClearPots();
        help = null;
        feedback=null;
    }

    private void ClearPots()
    {
        foreach (var order in orders) order.Cancelled = true;
        orders.Clear();
    }

    private void Withdraw(PotOrder order)
    {
        order.Cancelled = true;
        orders.Remove(order);
    }

    private static string Place(int x, int y)
    {
        var actor = Game1.player;
        var tile = actor.TilePoint;
        var here = Game1.currentLocation;
        var spot = new Microsoft.Xna.Framework.Vector2(x, y);
        if (actor.CurrentItem?.QualifiedItemId != "(O)710" || actor.CurrentItem.Stack < 1)
            return "请先在工具栏选中蟹笼";
        if (Math.Abs((long)tile.X-x)>1 || Math.Abs((long)tile.Y-y)>1 || here.Objects.ContainsKey(spot)
            || !CrabPot.IsValidCrabPotLocationTile(here, x, y)) return "这里不能放笼";
        if (!new CrabPot().placementAction(here, x*64, y*64, actor)
            || !here.Objects.TryGetValue(spot, out var result) || result is not CrabPot)
            return "未确认放置，请检查水面";
        actor.reduceActiveItemByOne();
        return "已放置一只蟹笼";
    }

    private static object Position()
    {
        var tile = Game1.player.TilePoint;
        return new { map = Game1.currentLocation.NameOrUniqueName, x = tile.X, y = tile.Y };
    }

    private static (int x,int y) Landing(int potX, int potY)
    {
        // 寻路碰到房主会提前一格停下。优先选房主旁、也够得到笼的空地。
        var host = Game1.player.TilePoint;
        var map = Game1.currentLocation;
        var best = host;
        int distance = int.MaxValue;
        for (int x = potX - 1; x <= potX + 1; x++)
        for (int y = potY - 1; y <= potY + 1; y++)
        {
            int d = Math.Abs(x - host.X) + Math.Abs(y - host.Y);
            if (d == 0 || d >= distance || (x == potX && y == potY)) continue;
            var tile = new Microsoft.Xna.Framework.Vector2(x, y);
            if (!map.CanSpawnCharacterHere(tile) || !map.CanItemBePlacedHere(tile)) continue;
            best.X = x;
            best.Y = y;
            distance = d;
        }
        return (best.X, best.Y);
    }

    private void Publish()
    {
        object pots = null, preview = null;
        try
        {
            pots = CrabPots.Read();
            preview = FarmPreview.Read();
            long now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            if (farmWork == null || now - workUpdated >= 900 || now < workUpdated)
            {
                farmWork = FarmRoutine.Read();
                paths = survey.Latest;
                community=JsonSerializer.SerializeToElement(CommunityNeeds.Read());
                communityAt=Environment.TickCount64;
                workUpdated = now;
            }
        }
        finally
        {
            // 扩展预览出错仍要交付房主的撤销，异常原样交给 SMAPI 报告。
            server.Publish(new
            {
                save = Constants.SaveFolderName, time = Game1.timeOfDay, host = Position(),
                // 没有普通求助时，旧版控制器仍能从 help 看到最近一只蟹笼。
                help = help ?? (orders.Count == 0 ? null : orders[^1].Ticket),
                company=company.Read(Environment.TickCount64),
                bags=Actions.Bags(), control=Actions.Snapshot(native.Publish(
                    DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),workUpdated,
                    new {due=hostNight.Due,waiting=hostNight.Waiting,readyCheck=hostNight.ReadyCheck,
                        blocked=hostNight.Blocked,changingDay=hostNight.ChangingDay,day=hostNight.Day,
                        prompts=nightPrompts})), depot=depot?.Read(),
                routine=new { id=routineId, updated=workUpdated, farm=farmWork, paths, manual=new Dictionary<string,int>(takeovers) },
                pots, preview, potResult, potReceipt = orders.Count == 0 ? null : orders[^1].Receipt,
                orders = orders.ConvertAll(o => o.Snapshot()), paused, baitChest = chest?.Read(), keep
            });
        }
    }
}

// 一个已确认的本地角色只持有一份执行状态。账本在同日换屏时保留。
internal sealed class NativeWork
{
    public SeatBinding Binding { get; }
    public JobInbox Inbox { get; }
    private JobLedger Ledger => Inbox.Ledger;
    private readonly IReadOnlyDictionary<string,int> manual;
    private readonly Func<JobRequest,long,long,JsonElement,IJobAction> create;
    private Dictionary<string,int> team;
    private IJobAction action;
    private JobRequest running;
    public bool Busy => Ledger.Active!=null;
    public string Map { get; private set; }
    public (int X,int Y)? NextTile => action?.NextTile;
    public string NextMap => action?.NextMap ?? running?.args.map;

    public NativeWork(SeatBinding binding, JobInbox inbox, IReadOnlyDictionary<string,int> manual,
        Func<JobRequest,long,long,JsonElement,IJobAction> create)
    {
        Binding=binding;
        Inbox=inbox;
        this.manual=manual;
        this.create=create;
    }

    // 原子投递，取走作业或无效文件，保留仍由 Actions 处理的按钮。
    public static JsonElement? Take(string path)
    {
        if (!File.Exists(path)) return null;
        bool consume=true;
        try
        {
            if (new FileInfo(path).Length>JobInbox.MaxBytes) return null;
            using var doc=JsonDocument.Parse(File.ReadAllText(path));
            consume=JobInbox.IsJob(doc.RootElement);
            return consume ? doc.RootElement.Clone() : null;
        }
        catch (JsonException) { return null; }
        finally { if (consume) File.Delete(path); }
    }

    public bool Involves(string seat) => Inbox.Seat==seat || team?.ContainsKey(seat)==true;

    private bool CheckTeam()
    {
        if (team==null) return true;
        if (!team.ContainsKey(Inbox.Seat)) return false;
        foreach (var (seat,value) in team)
            if (seat is not ("p2" or "p3" or "p4") || manual.GetValueOrDefault(seat)!=value) return false;
        return true;
    }

    public void Tick(JsonElement? row, long sample, long now, long clock, string routine,
        int day, string map, bool enabled, bool free, bool buttons,bool sleep=false,bool close=false)
    {
        try
        {
            int count=manual.GetValueOrDefault(Inbox.Seat);
            Map=map;
            enabled &= Binding.Bound;
            if (Ledger.Active is { } old && (!enabled || buttons || old.day!=day || old.routine!=routine ||
                old.manual!=count || sleep && old.op!="bedtime" ||
                old.args.map!=map && old.op is not ("travel" or "visit" or "talk" or "bedtime" or "rest") ||
                !CheckTeam())) Stop("control_changed");
            Inbox.Refresh(routine,count,map,now,enabled && free && !buttons && !Busy,sleep,close);
            if (row.HasValue)
            {
                var receipt=Inbox.Receive(row.Value,now,buttons);
                if (running!=null && !Ledger.Owns(running)) Stop("cancelled");
                if (receipt?.status=="accepted" && Ledger.Active==receipt.Command)
                {
                    // 可选的团队接管计数只会缩小有效期，不能扩大作业许可。
                    if (row.Value.TryGetProperty("team",out var members) && members.ValueKind!=JsonValueKind.Null)
                    {
                        try { team=members.Deserialize<Dictionary<string,int>>(); }
                        catch (JsonException) { Stop("invalid_team"); return; }
                    }
                    if (!CheckTeam() || receipt.Command.args.owner!=Inbox.Seat &&
                        team?.ContainsKey(receipt.Command.args.owner)!=true) { Stop("team_changed"); return; }
                    running=Ledger.Active;
                    if (!Ledger.TryStart(running)) { Stop("invalid_start"); return; }
                    long deadline=clock+(running.op switch {
                        "travel" or "bedtime" or "visit"=>150000,
                        "fish" or "rest"=>180000,
                        _=>60000
                    });
                    try { action=create(running,sample,deadline,row.Value); }
                    catch (JsonException) { Stop("invalid_options");return; }
                    if (action==null) { Stop("unavailable");return; }
                    Inbox.Refresh(null,0,null,0,false);
                    return;
                }
            }
            if (!Busy) return;
            action.Tick(sample,clock);
            Finish();
        }
        catch
        {
            Stop("exception");
            throw;
        }
    }

    public void ReleaseFrame()
    {
        try
        {
            action?.ReleaseFrame();
            Finish();
        }
        catch
        {
            Stop("exception");
            throw;
        }
    }

    private void Finish()
    {
        string status=action?.Status;
        if (running==null || status==null || status=="running") return;
        Ledger.Finish(running,status,action.Reason,action.Outcome,action.Evidence);
        running=null;
        team=null;
        action=null;
    }

    public void Stop(string reason)
    {
        Map=null;
        Inbox.Refresh(null,0,null,0,false);
        if (Busy) Ledger.Stop(Ledger.Active,reason);
        try
        {
            action?.Stop();
            Finish();
        }
        finally
        {
            running=null;
            team=null;
            action=null;
        }
    }
}
