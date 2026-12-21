using System;
using System.Globalization;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Objects;

namespace StardewBridge;

internal sealed class Bedtime : IJobAction
{
    // 主屏本帧采一次，副屏不切到房主上下文，也不替房主应答。
    public readonly record struct HostNight(long Farmer,int Day,int Time,bool ReadyCheck,bool Waiting,
        bool Blocked,bool ChangingDay)
    {
        public bool Due => !Blocked && !ChangingDay && Time<2600 && (Waiting || Time>=2200);
    }

    private static bool ChangingDay => Game1.newDay || Game1.game1.isLocalMultiplayerNewDayActive ||
        Game1.newDaySync?.hasInstance()==true;

    private static bool Interrupted => Game1.eventUp || Game1.CurrentEvent!=null || Game1.isFestival() ||
        Game1.currentMinigame!=null || !Game1.game1.IsActiveNoOverlay || Game1.paused || Game1.HostPaused;

    public static HostNight ReadHost()
    {
        if(!Context.IsWorldReady || !Context.IsMainPlayer || Context.ScreenId!=0 ||
            Game1.player is not { IsLocalPlayer:true } host || host!=Game1.MasterPlayer) return default;
        var menu=Game1.activeClickableMenu;
        bool waiting=menu is ReadyCheckDialog {checkName:"sleep"} && menu.GetChildMenu()==null && host.isInBed.Value;
        bool blocked=Interrupted || host.passedOut || Game1.dialogueUp || Game1.locationRequest!=null ||
            Game1.IsFading() || menu!=null && !waiting;
        return new(host.UniqueMultiplayerID,Game1.Date.TotalDays,Game1.timeOfDay,menu is ReadyCheckDialog,
            waiting,blocked,ChangingDay);
    }

    private static bool Local(SeatBinding binding) => Context.IsWorldReady && Context.IsSplitScreen &&
        !Context.IsMainPlayer && Game1.player is { IsLocalPlayer:true } me &&
        binding.Owns(Context.ScreenId,me.UniqueMultiplayerID) && binding.Farm.Host==Game1.MasterPlayer?.UniqueMultiplayerID;

    private static bool AtBed(Cabin home,Farmer me) => home!=null && Game1.currentLocation==home &&
        me.currentLocation==home && me.TilePoint==home.GetPlayerBedSpot() && me.isInBed.Value &&
        home.GetPlayerBed() is { } bed && BedFurniture.GetBedAtTile(home,me.TilePoint.X,me.TilePoint.Y)==bed;

    // 仅允许这一副屏自己床上的原版睡觉问题。文本和本地化选项不参与匹配。
    public static bool SleepPrompt() => Context.IsWorldReady && Context.IsSplitScreen && !Context.IsMainPlayer &&
        Game1.player is { IsLocalPlayer:true } me && Travel.Home(me) is { } home && AtBed(home,me) &&
        Game1.activeClickableMenu is DialogueBox box && SleepQuestion(home,box);

    private static bool SleepQuestion(Cabin home,DialogueBox box) =>
        home.lastQuestionKey=="Sleep" && home.afterQuestion==null && home.actionObjectForQuestionDialogue==null &&
        box.isQuestion && box.characterDialogue==null &&
        box.GetChildMenu()==null && box.responses is { Length:2 } && box.responses[0]?.responseKey=="Yes" &&
        box.responses[1]?.responseKey=="No";

    private static bool Authorized(SeatBinding binding,HostNight host)
    {
        var me=Game1.player;
        return host.Due && host.Day==Game1.Date.TotalDays && host.Farmer==binding.Farm.Host &&
            !ChangingDay && !Interrupted && !me.passedOut && me.health>0 && me.controller==null &&
            !me.UsingTool && !me.isEating && !me.isRidingHorse() && !me.IsSitting() &&
            me.TemporaryItem==null && me.CursorSlotItem==null && Booths.CanMoveInput(true);
    }

    // 只识别原版地震通知。剧情、选项、NPC 对话和其它换日提示都留给玩家。
    public static bool EarthquakeNotice() =>
        Game1.newDaySync?.hasInstance()==true && Game1.timeOfDay==600 &&
        Game1.farmEvent is StardewValley.Events.SoundInTheNightEvent &&
        Game1.activeClickableMenu is DialogueBox {isQuestion:false,characterDialogue:null} box &&
        box.GetType()==typeof(DialogueBox) && box.GetChildMenu()==null && !(box.responses?.Length>0) &&
        box.getCurrentString()==Game1.content.LoadString(@"Strings\Events:SoundInTheNight_Earthquake");

    // 和当日该席账本一起保留。换屏、换轮次、取消或一次结果不明都不重置。
    public sealed class Night
    {
        private int day;
        private long farmer;
        private bool slept,asleep;
        private SeatBinding sleeper;
        private string routine;
        public bool Used { get; private set; }

        internal void Confirm(SeatBinding binding,string id)
        {
            sleeper=binding;
            routine=id;
        }

        internal void Notice(SeatBinding binding,string id,bool hostConfirmed)
        {
            if(!hostConfirmed || sleeper!=binding || routine!=id || Game1.Date.TotalDays!=day+1 ||
                !Local(binding) || Interrupted || !EarthquakeNotice() ||
                Game1.activeClickableMenu is not DialogueBox box || box.transitioning ||
                box.characterIndexInDialogue<box.getCurrentString().Length-1) return;
            sleeper=null;
            box.receiveLeftClick(box.x+box.width/2,box.y+box.height/2);
        }

        internal void Claim(SeatBinding binding)
        {
            day=Game1.Date.TotalDays;
            farmer=binding.Farmer;
            Used=true;
        }

        public bool CanStart(SeatBinding binding,HostNight host)
        {
            if(Used || !Local(binding) || !Authorized(binding,host) || Game1.freezeControls || Game1.IsFading() ||
                Game1.isWarping || Game1.locationRequest!=null || Game1.currentLocation is not { } map ||
                Game1.player.currentLocation!=map || Game1.player.timeWentToBed.Value!=0 ||
                Travel.Home(Game1.player)?.GetPlayerBed()==null) return false;
            if(map is MineShaft or VolcanoDungeon || string.IsNullOrEmpty(map.NameOrUniqueName) ||
                map.NameOrUniqueName is "Mine" or "SkullCave" or "QuarryMine")
                return false;
            return SleepPrompt() || Game1.activeClickableMenu==null && !Game1.dialogueUp &&
                Context.IsPlayerFree && Game1.player.CanMove;
        }

        // 完成后仍可在本席采样。原版取消会清 timeWentToBed，昨天留下的 lastSleepPoint 不能单独作证。
        public string Observe(SeatBinding binding)
        {
            if(!Local(binding) || Used && farmer!=binding.Farmer) return "unavailable";
            if(ChangingDay) return "day_sync";
            if(Used && Game1.Date.TotalDays!=day)
                return Game1.Date.TotalDays==day+1 ? "next_day" : "unavailable";
            var me=Game1.player;
            var home=Travel.Home(me);
            bool onBed=AtBed(home,me);
            var menu=Game1.activeClickableMenu;
            if(menu is ReadyCheckDialog {checkName:not "sleep"}) return "other_ready";
            if(onBed && me.timeWentToBed.Value>0)
            {
                bool waiting=menu is ReadyCheckDialog {checkName:"sleep"} && menu.GetChildMenu()==null;
                // doSleep 会同步写入本次床位并冻结人物。旧睡眠坐标可能仍指向同一张床。
                if(waiting || menu==null && (me.freezePause>0 || asleep) &&
                    me.lastSleepLocation.Value==home.NameOrUniqueName && me.lastSleepPoint.Value==me.TilePoint)
                {
                    if(!Used) Claim(binding);
                    slept=true;
                    asleep=!waiting;
                    return waiting ? "waiting" : "asleep";
                }
            }
            if(slept) return "got_up";
            return onBed ? "in_bed" : "awake";
        }
    }

    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly Farmer actor;
    private readonly Night night;
    public Func<HostNight> Host { private get; init; }
    string IJobAction.Tick(long sample,long nowMs)=>Tick(sample,nowMs,Host?.Invoke() ?? default);
    private readonly Func<int,int,bool> reserved;
    private readonly long beforeSample,deadlineMs;
    private long lastSample,answered;
    private Cabin home;
    private BedFurniture bed;
    private Point spot,from,step;
    private Travel travel;
    private SeatWalk approach;
    private DialogueBox question;
    private bool right,entering;
    private long occupiedSince=-1;
    private bool triedDetour;
    private int frames;
    private object held;
    private (int X,int Y)? enteringTile;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="starting";
    public object Evidence { get; private set; }
    public (int X,int Y)? NextTile => Status!="running" || !binding.Bound || !ledger.Owns(job) ? null :
        travel?.NextTile ?? approach?.NextTile ?? enteringTile;
    public string NextMap => !NextTile.HasValue ? null : travel?.NextMap ?? job.args.map;

    public Bedtime(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,
        Night night,Func<int,int,bool> reserved=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        job=cmd;
        actor=Game1.player;
        this.beforeSample=lastSample=beforeSample;
        this.deadlineMs=deadlineMs;
        this.night=night;
        this.reserved=reserved;
        question=Game1.activeClickableMenu as DialogueBox;
    }

    public void ReleaseFrame()
    {
        travel?.ReleaseFrame();
        approach?.ReleaseFrame();
        if(held==null || Context.ScreenId!=binding.Screen) return;
        if(ReferenceEquals(held,Game1.input) && (ledger.Active==null || ledger.Active==job)) Booths.ReleaseFrame();
        held=null;
    }

    public void Stop()
    {
        if(Status=="running") Report("cancelled","stopped");
        travel?.Stop();
        approach?.Stop();
        ReleaseFrame();
    }

    private string Report(string status,string reason)
    {
        Reason=reason;
        return Status=status;
    }

    private string Approach(long previous,long sample,long now)
    {
        var p=actor.TilePoint;
        if(!entering)
        {
            if(BedFurniture.GetBedAtTile(home,p.X,p.Y)!=bed)
            {
                // 通用寻路不穿家具。先到床侧，再沿游戏允许横向进入的那一行走。
                var bounds=bed.GetBoundingBox();
                int side=right ? bounds.Right/64 : bounds.Left/64-1;
                approach??=new SeatWalk(binding,ledger,job,previous,deadlineMs,reserved:reserved,
                    waypoint:(home.NameOrUniqueName,side,spot.Y));
                string result=approach.Tick(sample,now);
                // 默认从左侧进床。若因占位绕行失败，只回原来能到达的左侧等候。
                bool tryRight=!right && !triedDetour;
                bool returnLeft=right && triedDetour;
                if(result=="blocked" && (approach.Reason is "no_path" or "invalid_target") &&
                    (tryRight || returnLeft))
                {
                    approach=null;
                    right=tryRight;
                    return Report("running","other_side");
                }
                if(result!="completed") return Report(result,approach.Reason);
                approach=null;
            }
            entering=true;
            from=step=p;
        }
        if(p.Y!=spot.Y || p!=from && p!=step) return Report("interrupted","displaced");
        int dx=Math.Sign(spot.X-p.X);
        from=p;
        step=new(p.X+dx,p.Y);
        if(BedFurniture.GetBedAtTile(home,step.X,step.Y)!=bed ||
            home.doesTileHaveProperty(step.X,step.Y,"Bed","Back")==null ||
            home.doesTileHaveProperty(step.X,step.Y,"TouchAction","Back") is { } action &&
                (action!="Sleep" || step!=spot)) return Report("blocked","invalid_bed_entry");
        // 游戏允许穿过睡在床上的宠物。保留实心角色、其他玩家和预约格的阻挡。
        bool occupied=reserved?.Invoke(step.X,step.Y)==true ||
            home.IsTileOccupiedBy(new Vector2(step.X,step.Y),CollisionMask.Characters,CollisionMask.Characters);
        foreach(var other in home.farmers)
            if(other!=actor && other.TilePoint==step) occupied=true;
        if(occupied)
        {
            // 床沿短暂被占时先让行。仍在床外才可绕行，不能挤过角色或代答就寝。
            if(occupiedSince<0) occupiedSince=now;
            if(!right && !triedDetour && step!=spot && now-occupiedSince>=1000 &&
                BedFurniture.GetBedAtTile(home,p.X,p.Y)!=bed)
            {
                triedDetour=true;
                right=true;
                entering=false;
                return Report("running","other_side");
            }
            return Report("running","occupied");
        }
        occupiedSince=-1;
        if(++frames>120) return Report("blocked","stuck");
        int offset=spot.Y*64+32-actor.StandingPixel.Y;
        int direction=Math.Abs(offset)>3 ? offset>0 ? 2 : 0 : dx>0 ? 1 : 3;
        if(!Booths.HoldMove(direction)) return Report("interrupted","input_busy");
        held=Game1.input;
        enteringTile=(step.X,step.Y);
        return Report("running","entering_bed");
    }

    private string Verify(long sample)
    {
        if(!AtBed(home,actor)) return Report("interrupted","left_bed");
        var phase=night.Observe(binding);
        if(phase is "waiting" or "asleep")
        {
            night.Confirm(binding,job.routine);
            Evidence=new {map=home.NameOrUniqueName,tile=new[]{spot.X,spot.Y},beforeSample,
                answerSample=answered,afterSample=sample,actorConfirmed=true,inBed=true,phase};
            return Report("completed",phase);
        }
        if(Game1.activeClickableMenu!=null && Game1.activeClickableMenu!=question)
            return Report("interrupted","unexpected_menu");
        return Report("running","checking_sleep");
    }

    public string Tick(long sample,long nowMs,HostNight host)
    {
        if(Context.ScreenId!=binding.Screen) return Status;
        ReleaseFrame();
        if(Status!="running") return Status;
        if(!binding.Bound || !ledger.Owns(job)) return Report("cancelled","revoked");
        if(!Local(binding) || Game1.player!=actor || job.seat!=binding.Seat || job.save!=binding.Farm.Save ||
            job.farmer!=actor.UniqueMultiplayerID.ToString(CultureInfo.InvariantCulture) || job.day!=Game1.Date.TotalDays)
            return Report("interrupted","seat_or_day_changed");
        if(nowMs>=deadlineMs && travel==null) return Report(answered>0 ? "unknown" : "blocked","timeout");
        if(sample<=lastSample) return Status;
        enteringTile=null;
        long previous=lastSample;
        lastSample=sample;
        if(home==null)
        {
            if(!night.CanStart(binding,host)) return Report("blocked",night.Used ? "already_sent" : "not_available");
            home=Travel.Home(actor);
            bed=home.GetPlayerBed();
            spot=home.GetPlayerBedSpot();
            var target=job.args.tile;
            if(job.args.owner!=job.seat || job.args.map!=home.NameOrUniqueName || target[0]!=spot.X ||
                target[1]!=spot.Y || BedFurniture.GetBedAtTile(home,spot.X,spot.Y)!=bed)
                return Report("blocked","invalid_bed");
            night.Claim(binding);
            if(Game1.currentLocation!=home)
                travel=new Travel(binding,ledger,job,previous,deadlineMs,reserved,home.NameOrUniqueName);
        }
        if(!Authorized(binding,host)) return Report("interrupted","control_changed");
        if(travel!=null)
        {
            string status=travel.Tick(sample,nowMs);
            if(status!="completed") return Report(status,travel.Reason);
            travel=null;
            // 客户端进屋时可换成新加载的室内实例。只在已核实的落地帧绑定床，之后禁止换床。
            home=Travel.Home(actor);
            if(home==null || home!=Game1.currentLocation || home.NameOrUniqueName!=job.args.map ||
                home.GetPlayerBedSpot()!=spot || home.GetPlayerBed() is not { } current ||
                BedFurniture.GetBedAtTile(home,spot.X,spot.Y)!=current)
                return Report("interrupted","bed_changed");
            bed=current;
            return Report("running","home");
        }
        if(Travel.Home(actor)!=home || home.GetPlayerBed()!=bed || home.GetPlayerBedSpot()!=spot)
            return Report("interrupted","bed_changed");
        if(Game1.currentLocation!=home || actor.currentLocation!=home || Game1.isWarping ||
            Game1.locationRequest!=null || Game1.IsFading()) return Report("interrupted","unexpected_transition");
        if(answered>0) return Verify(sample);
        if(actor.TilePoint==spot && (approach!=null || entering && step!=spot))
            return Report("interrupted","displaced");

        if(Game1.activeClickableMenu is DialogueBox box)
        {
            if(question!=null && question!=box || actor.TilePoint!=spot || !SleepQuestion(home,box))
                return Report("interrupted","unexpected_question");
            question=box;
            if(!AtBed(home,actor)) return Report("running","awaiting_bed");
            if(!Festivals.Question(box,"Sleep","Yes","No")) return Report("running","sleep_question");
            answered=sample;
            if(!Festivals.Click(box,0)) return Report("unknown","answer_unverified");
            return Report("running","checking_sleep");
        }
        if(question!=null || Game1.activeClickableMenu!=null || Game1.dialogueUp ||
            !Context.IsPlayerFree || !actor.CanMove || Game1.freezeControls)
            return Report("interrupted","control_changed");
        if(actor.TilePoint==spot)
            return Report("running",actor.isInBed.Value ? "awaiting_question" : "awaiting_bed");
        return Approach(previous,sample,nowMs);
    }
}
