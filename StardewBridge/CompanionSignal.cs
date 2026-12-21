using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.TerrainFeatures;
using StardewValley.Tools;

namespace StardewBridge;

// 只在房主的更新帧采样。快照里只放请求和观察结果，不保留可操作的游戏对象。
internal sealed class CompanionSignal
{
    private sealed record Follow(string id,string to);
    private sealed record Assignment(string id,string step,JobLedger ledger,JobRequest job);
    private sealed record Hint(JobLedger Ledger,long Next,string Code,DateTime Stamp,string Ticket,string Room);
    private sealed record FieldSignal(string id,int x,int y,string plant);
    private sealed record Cast(string id);
    private readonly record struct Pour(Farm Farm,Vector2 Tile,HoeDirt Soil,Crop Crop,WateringCan Can,int Water,float Energy);
    private readonly record struct Pick(Farm Farm,Vector2 Tile,HoeDirt Soil,Crop Crop,string Produce,string Plant,int Count);
    private Follow follow;
    private Assignment assignment;
    private bool announced;
    private string lastWait;
    private string lastAdvice;
    private string rainSeat;
    private DateTime rainStamp;
    private Hint hint;
    private DateTime cleared;
    private FieldSignal water,harvest;
    private long waterUntil,harvestUntil;
    private Pour? before;
    private readonly List<Pick> nearby=new(9);
    private long picker;
    private int farmingXp;
    private Cast cast;
    private FishingRod rod;
    private bool withdrawnCast;

    private static string Id() => Guid.NewGuid().ToString("N");

    public void Clear()
    {
        follow=null;
        assignment=null;
        lastAdvice=null;
        rainSeat=null;
        hint=null;
        cleared=DateTime.UtcNow;
        announced=false;
        before=null;
        water=harvest=null;
        nearby.Clear();
        // 暂停或撤销后，仍在水里的同一竿不能当成新一竿。
        withdrawnCast|=cast!=null;
        cast=null;
        rod=null;
    }

    public bool Cancels(string to) => follow!=null && (to=="auto" || to==follow.to);

    public string Toggle(string to,bool chinese,out string voice)
    {
        voice=null;
        if (Cancels(to))
        {
            voice="end_follow";
            rainSeat=null;
            follow=null;
            return chinese ? "已撤回同行请求。" : "Withdrew the company request.";
        }
        string name=Seats.Name(to);
        if (to=="auto" ? !Seats.Any : name==null) return null;
        voice=rainSeat!=null && (to=="auto" || rainSeat==to) && (DateTime.UtcNow-rainStamp).TotalSeconds is >=0 and <=6
            ? "accept_fishing" : "invite_follow";
        rainSeat=null;
        if (assignment?.id!=follow?.id) assignment=null;
        announced=false;
        lastWait=null;
        follow=new(Id(),to);
        return chinese ? $"已向日程发出同行请求（{name??"自动安排"}），按 F4 撤回。" :
            $"Sent a request to the schedule to walk with {name??"a free companion"}. F4 to cancel.";
    }

    // 只观察已启动的原单。撤回后可接续同一角色的返程，不能靠普通走路推断同行。
    public void Track(JobLedger ledger,JobRequest job,JsonElement row)
    {
        if (!ledger.Owns(job) || job.args.owner!=job.seat || row.ValueKind!=JsonValueKind.Object ||
            row.TryGetProperty("helpId",out _) || row.TryGetProperty("outing",out _) ||
            !row.TryGetProperty("follow",out var tag) || tag.ValueKind!=JsonValueKind.Object ||
            !tag.TryGetProperty("id",out var key) || key.ValueKind!=JsonValueKind.String ||
            !tag.TryGetProperty("step",out var value) || value.ValueKind!=JsonValueKind.String) return;
        string id=key.GetString(),step=value.GetString();
        bool moving=job.op is "walk" or "travel" && !job.args.data.HasValue;
        bool linked=assignment?.id==id;
        if (linked && (assignment.ledger!=ledger || assignment.job.farmer!=job.farmer ||
            assignment.job.manual!=job.manual || assignment.job.routine!=job.routine ||
            assignment.job.seq+1!=job.seq)) return;
        // 原落点明确无路后，控制器可以再走到农场相邻格。其余回执均不延续返程。
        if (linked && assignment.step=="return" && !(step=="return" && job.op=="walk" &&
            ledger.Find(assignment.job.request) is { status:"blocked", reason:"no_path" })) return;
        if (step=="return")
        {
            if (!linked || !moving || job.args.map!="Farm") return;
        }
        else if (follow?.id!=id || follow.to!="auto" && follow.to!=job.seat ||
            !(step=="seek" && moving || step=="fish" && job.op=="fish")) return;
        assignment=new(id,step,ledger,job);
    }

    public string Role(JobLedger ledger,string farmer)
    {
        if (assignment is not { } a || a.ledger!=ledger || a.job.farmer!=farmer || !ledger.Owns(a.job)) return null;
        if (a.step=="return") return "return";
        if (a.id!=follow?.id) return null;
        return a.step=="fish" ? "fish" : "follow";
    }

    // 固定短码仅用于主屏显示，不经作业槽，也不参与派单和回执。
    private static string ReadHint(string suffix,int maxBytes,out DateTime stamp)
    {
        stamp=default;
        try
        {
            var file=new FileInfo(Path.Combine(Path.GetTempPath(), $"stardew-trio-{suffix}"));
            if (!file.Exists || file.Length<2 || file.Length>maxBytes || (file.Attributes & FileAttributes.ReparsePoint)!=0) return null;
            stamp=file.LastWriteTimeUtc;
            using var input=file.Open(FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete);
            Span<byte> bytes=stackalloc byte[maxBytes+1];
            int count=input.Read(bytes);
            if (count!=file.Length) return null;
            return System.Text.Encoding.ASCII.GetString(bytes[..count]);
        }
        catch (IOException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
    }

    // HUD 不访问文件。取原提示的时间而非显示时间，新作业结束后旧提醒也不复活。
    public string RecentAdvice(JobLedger ledger,string map)
    {
        if (hint is not { } h || h.Ledger!=ledger || ledger.Active!=null || ledger.NextSeq!=h.Next ||
            (DateTime.UtcNow-h.Stamp).TotalSeconds is <0 or >6) return null;
        if (h.Ticket!=null)
        {
            if (follow?.id!=h.Ticket || Game1.currentLocation?.NameOrUniqueName!=h.Room ||
                assignment?.id==h.Ticket && (assignment.ledger!=ledger || assignment.step=="return")) return null;
            // 与 farm_follow.OUTSIDE 对齐。房主已经出门才收到旧提示时，不显示门外等候。
            string street=h.Room switch {
                "SeedShop" or "Blacksmith" or "Hospital" or "CommunityCenter" or "ArchaeologyHouse" or "ManorHouse"=>"Town",
                "FishShop"=>"Beach", "AnimalShop"=>"Forest", "ScienceHouse"=>"Mountain", "FarmHouse"=>"Farm",
                _=>null
            };
            if (street!=map) return null;
        }
        return h.Code;
    }

    public string Advice(string routine,bool chinese,IReadOnlyDictionary<string,JobLedger> ledgers)
    {
        string value=ReadHint($"{Actions.Session}-{routine}.advice",40,out var stamp);
        if (value==null || stamp<=cleared || (DateTime.UtcNow-stamp).TotalSeconds is <0 or >6)
        {
            hint=null;
            return null;
        }
        if (value==lastAdvice) return null;
        hint=null;
        var parts=value.Split(' ');
        if (parts.Length is <2 or >3 || Seats.Name(parts[0]) is not string name) return null;
        bool door=parts[1]=="door";
        if (door ? parts.Length!=3 || follow?.id!=parts[2] || follow.to!="auto" && follow.to!=parts[0]
                 : parts.Length!=2) return null;
        string line=parts[1] switch {
            "door" => chinese ? "我在门外等你，90 秒内出来就继续走。" : "I'll wait outside for 90 seconds.",
            "water" => chinese ? "我的水壶空了，还有地没浇完。" : "My watering can is empty. There are still dry crops.",
            "energy" => chinese ? "我体力不够了，得歇一歇。" : "I'm too tired to finish the field.",
            "bag" => chinese ? "我的背包满了，还有作物没收。" : "My bag is full. There are still crops to pick.",
            "path" => chinese ? "剩下的地块我走不过去，能帮我留条路吗？" : "I can't reach the remaining crops. Could you clear a path?",
            "gate" => chinese ? "小屋门口堵住了，能帮我挪开吗？" : "I can't get out. Could you clear the cabin door?",
            "gate_ok" => chinese ? "路通了，谢谢帮忙！" : "The way is clear. Thanks!",
            "path_ok" => chinese ? "我又能走到田里了！" : "I can reach the field again!",
            "ripe" => chinese ? "你看，咱俩浇的那一垄，今天能收了！" : "Look! The row we watered is ready!",
            "picked" => chinese ? "你收这头，我收那头，和浇水那天一样！" : "One end each, just like when we watered it!",
            "rain" => chinese ? "又下雨了。还想一起钓鱼吗？按 F4 同行。" : "Rain again. Fish together like last time? Press F4.",
            "welcome" => chinese ? "好几天没见了，欢迎回来！" : "It's been a few days. Welcome back!",
            "night" => chinese ? "晚安，明天见。" : "Good night. See you tomorrow!",
            _ => null
        };
        if (line==null) return null;
        lastAdvice=value;
        rainSeat=parts[1]=="rain" ? parts[0] : null;
        rainStamp=stamp;
        if (parts[1] is "door" or "water" or "energy" or "bag" or "path" or "gate" &&
            ledgers.TryGetValue(parts[0],out var book) && book.Active==null)
            hint=new(book,book.NextSeq,parts[1],stamp,door ? parts[2] : null,door ? Game1.currentLocation?.NameOrUniqueName : null);
        return $"{name} · {line}";
    }

    private string Waiting(bool chinese)
    {
        string reason=ReadHint($"{follow.id}.follow",6,out _);
        if (reason==lastWait) return null;
        lastWait=reason;
        return reason switch {
            "off" => chinese ? "本轮未开启同行。请在新日程勾选 F4 同行。" : "Enable F4 walks in a new schedule.",
            "seat" => chinese ? "这位助手不在本轮日程中，请换一位。" : "That companion isn't on this schedule. Choose another.",
            "review" => chinese ? "有动作还没核实，请先核对日程账本。" : "Check the schedule log for an unconfirmed action.",
            "limit" => chinese ? "今天的行动次数用完了。下次可以给 F4 预留一次。" : "No actions left today. Reserve one for F4 next time.",
            "map" => chinese ? "这里暂不支持同行，回农场再会合吧。" : "Walks aren't available here. Meet back on the farm.",
            "gate" => chinese ? "小屋门口被挡住了，请留一条路。" : "Please clear a path outside the cabin.",
            "busy" => chinese ? "等助手空闲后会合，再按 F4 可撤回。" : "Waiting for a free companion. Press F4 to cancel.",
            _ => null
        };
    }

    public string Poll(bool chinese)
    {
        if (announced || follow==null) return null;
        if (assignment is not { } a || a.id!=follow.id) return Waiting(chinese);
        if (a.step=="return" || a.ledger.NextSeq!=a.job.seq+1 || a.ledger.Find(a.job.request) is not { } receipt ||
            receipt.Command!=a.job || receipt.status!="running" && !(receipt.status=="completed" && receipt.outcome=="done") ||
            Seats.Name(a.job.seat) is not string name) return null;
        announced=true;
        return chinese ? $"{name} 已接下同行请求。" : $"{name} agreed to join you.";
    }

    private static int Count(string id)
    {
        int total=0;
        foreach (var item in Game1.player.Items)
            if (item?.QualifiedItemId==id) total+=item.Stack;
        return total;
    }

    private void WatchHarvest(Farm farm)
    {
        var actor=Game1.player;
        if (!actor.IsLocalPlayer || !actor.CanMove || actor.CurrentTool?.isScythe()==true ||
            Game1.activeClickableMenu!=null || Game1.currentMinigame!=null || Game1.dialogueUp ||
            Game1.CurrentEvent!=null || Game1.IsChatting) return;
        var here=actor.TilePoint;
        for (int dy=-1;dy<=1;dy++)
        for (int dx=-1;dx<=1;dx++)
        {
            var tile=new Vector2(here.X+dx,here.Y+dy);
            if (!farm.terrainFeatures.TryGetValue(tile,out var feature) || feature is not HoeDirt dirt ||
                dirt.crop is not { } crop || !dirt.readyForHarvest()) continue;
            string produce=FarmRoutine.Produce(crop), plant=FarmRoutine.PlantId(crop,produce);
            nearby.Add(new(farm,tile,dirt,crop,produce,plant,plant==null ? 0 : Count(produce)));
        }
        if (nearby.Count==0) return;
        picker=actor.UniqueMultiplayerID;
        farmingXp=actor.experiencePoints[Farmer.farmingSkill];
    }

    private void ObserveHarvest(long now)
    {
        // 房主本帧必须同时得到耕种经验和对应物品。手边若有多株同时变化，不能确认哪一株是谁摘的。
        var actor=Game1.player;
        if (actor.UniqueMultiplayerID!=picker || !actor.IsLocalPlayer || actor.CurrentTool?.isScythe()==true ||
            actor.experiencePoints[Farmer.farmingSkill]<=farmingXp) return;
        Pick? picked=null;
        foreach (var p in nearby)
        {
            if (p.Farm!=Game1.currentLocation || !p.Farm.terrainFeatures.TryGetValue(p.Tile,out var soil) ||
                soil!=p.Soil) return;
            if (p.Soil.crop==p.Crop && p.Soil.readyForHarvest()) continue;
            if (picked!=null || p.Soil.crop!=null || p.Plant==null || Count(p.Produce)<=p.Count) return;
            picked=p;
        }
        if (picked is not { } hit) return;
        harvest=new(Id(),(int)hit.Tile.X,(int)hit.Tile.Y,hit.Plant);
        harvestUntil=now+8000;
    }

    public void BeforeUpdate()
    {
        before=null;
        nearby.Clear();
        var actor=Game1.player;
        if (Game1.currentLocation is not Farm { NameOrUniqueName:"Farm" } farm) return;
        if (!actor.UsingTool) { WatchHarvest(farm); return; }
        if (actor.CurrentTool is not WateringCan can) return;
        var aim=actor.GetToolLocation();
        var tile=new Vector2((int)aim.X/64,(int)aim.Y/64);
        if (!farm.terrainFeatures.TryGetValue(tile,out var feature) || feature is not HoeDirt dirt ||
            dirt.crop is not { } crop || crop.dead.Value || crop.forageCrop.Value ||
            dirt.isWatered() || !dirt.needsWatering()) return;
        before=new(farm,tile,dirt,crop,can,can.WaterLeft,actor.Stamina);
    }

    public void AfterUpdate(long now)
    {
        if (hint is {Ticket:not null} h && (h.Ticket!=follow?.id || h.Room!=Game1.currentLocation?.NameOrUniqueName))
            hint=null;
        var actor=Game1.player;
        // 和田间作业一样，必须本屏本帧同一株由干变湿，并核实房主所持水壶的消耗。
        if (Game1.currentLocation is not Farm { NameOrUniqueName:"Farm" }) water=harvest=null;
        else if (nearby.Count>0) ObserveHarvest(now);
        else if (before is { } p && Game1.currentLocation==p.Farm &&
            actor.CurrentTool==p.Can && p.Can.getLastFarmerToUse()==actor &&
            (p.Can.IsBottomless ? actor.Stamina<p.Energy : p.Can.WaterLeft<p.Water) &&
            p.Farm.terrainFeatures.TryGetValue(p.Tile,out var soil) && soil==p.Soil &&
            p.Soil.crop==p.Crop && p.Soil.isWatered())
        {
            string plant=FarmRoutine.PlantId(p.Crop,FarmRoutine.Produce(p.Crop));
            water=new(Id(),(int)p.Tile.X,(int)p.Tile.Y,plant);
            waterUntil=now+8000;
        }
        before=null;
        nearby.Clear();

        if (actor.UsingTool && actor.CurrentTool is FishingRod current && current.getLastFarmerToUse()==actor &&
            (current.isFishing || current.hit || current.isReeling) && !current.fishCaught && !current.pullingOutOfWater &&
            !current.isTimingCast && !current.isCasting && !current.castedButBobberStillInAir)
        {
            if (!withdrawnCast && rod!=current)
            {
                rod=current;
                cast=new(Id());
            }
        }
        else
        {
            rod=null;
            cast=null;
            withdrawnCast=false;
        }
    }

    public object Read(long now) => new {
        follow,water=now<waterUntil ? water : null,harvest=now<harvestUntil ? harvest : null,cast
    };
}
