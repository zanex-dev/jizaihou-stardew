using System;

namespace StardewBridge;

// 主屏只看到约定的活动和地名。角色 ID、菜单文本、作业负载和自定义地图名均不进入提示。
internal static class CrewActivity
{
    private static string Place(string map,bool zh) => map switch
    {
        "Farm" => zh ? "农场" : "Farm",
        "FarmHouse" => zh ? "农舍" : "Farmhouse",
        "Town" => zh ? "小镇" : "Town",
        "Forest" => zh ? "森林" : "Forest",
        "Beach" => zh ? "海滩" : "Beach",
        "BusStop" => zh ? "巴士站" : "Bus Stop",
        "Mountain" => zh ? "山区" : "Mountain",
        "Mine" => zh ? "矿井" : "Mines",
        "Desert" => zh ? "沙漠" : "Desert",
        "Saloon" => zh ? "酒吧" : "Saloon",
        "SeedShop" => zh ? "杂货店" : "General Store",
        "Blacksmith" => zh ? "铁匠铺" : "Blacksmith",
        "AnimalShop" => zh ? "牧场" : "Ranch",
        "FishShop" => zh ? "鱼店" : "Fish Shop",
        "ScienceHouse" => zh ? "木匠店" : "Carpenter's Shop",
        "Hospital" => zh ? "诊所" : "Clinic",
        "CommunityCenter" => zh ? "社区中心" : "Community Center",
        "ArchaeologyHouse" => zh ? "博物馆" : "Museum",
        "ManorHouse" => zh ? "镇长家" : "Mayor's Manor",
        "Cabin" or "Home" => zh ? "小屋" : "Cabin",
        _ when map is { Length: 45 } && map.StartsWith("FarmHouse",StringComparison.Ordinal) &&
            Guid.TryParseExact(map.AsSpan(9),"D",out _) => zh ? "小屋" : "Cabin",
        _ when map?.StartsWith("Cabin_",StringComparison.Ordinal)==true => zh ? "小屋" : "Cabin",
        _ when map?.StartsWith("UndergroundMine",StringComparison.Ordinal)==true => zh ? "矿洞" : "Mine level",
        _ => null
    };

    // 短词和长文案都从原单或已核实的提示码生成，不反查屏幕文字。
    public static string[] Status(string seat,JobLedger ledger,string farmer,string map,bool chinese,
        string role=null,string hint=null)
    {
        if (seat is not ("p2" or "p3" or "p4") || ledger==null || string.IsNullOrWhiteSpace(farmer) ||
            string.IsNullOrEmpty(map)) return null;
        bool zh=chinese;
        string[] Row(string kind,string cn,string en,string detail) => new[]{seat,kind,zh ? cn : en,detail};
        if (ledger.Active==null && hint!=null)
        {
            string[] alert=hint switch {
                "water"=>Row("empty","缺水","No water",zh ? "水壶空了，还有地没浇完。" : "Empty watering can. Some crops still need water."),
                "energy"=>Row("tired","疲惫","Tired",zh ? "体力不够，需要休息。" : "Too tired to keep working."),
                "bag"=>Row("full","包满","Bag full",zh ? "背包满了，还有作物没收。" : "Bag full. Some crops are still ready to pick."),
                "path"=>Row("blocked","受阻","Blocked",zh ? "走不到剩下的地块。" : "Can't reach the remaining crops."),
                "gate"=>Row("blocked","受阻","Blocked",zh ? "小屋门口被挡住了。" : "The cabin doorway is blocked."),
                "door"=>Row("wait","等候","Waiting",zh ? "在门外等你。" : "Waiting for you outside."),
                _=>null
            };
            if (alert!=null) return alert;
        }
        string detail=Describe(ledger,farmer,map,zh,role);
        if (ledger.ActiveReceipt is {status:"running"} job && job.farmer==farmer)
        {
            return (role??job.op) switch {
                "follow"=>Row("follow","同行","Follow",detail),
                "return"=>Row("return","返程","Return",detail),
                "help"=>Row("help","来帮忙","Helping",detail),
                "water"=>Row("water","浇水","Watering",detail),
                "harvest"=>Row("harvest","采收","Harvest",detail),
                "sow"=>Row("sow","播种","Sowing",detail),
                "fish"=>Row("fish","钓鱼","Fishing",detail),
                "walk" or "travel"=>Row("walk","赶路","Walking",detail),
                "refill"=>Row("work","补水","Refill",detail),
                _=>Row("work","忙碌","Working",detail)
            };
        }
        // 只报告本日已核实的格数，不把完成一格说成全部收工。
        return ledger.FieldCounts(farmer) switch {
            (0,0,0)=>Row("idle","待命","Idle",detail),
            (_,0,0)=>Row("done","已浇","Watered",detail),
            (0,_,0)=>Row("done","已收","Picked",detail),
            (0,0,_)=>Row("done","已播","Sown",detail),
            _=>Row("done","进度","Progress",detail)
        };
    }

    public static string Describe(JobLedger ledger,string farmer,string map,bool chinese,string role=null)
    {
        if (string.IsNullOrWhiteSpace(farmer)) return null;
        bool zh=chinese;
        var here=Place(map,zh);
        if (ledger?.ActiveReceipt is {status:"running"} current && current.farmer==farmer)
        {
            if (role=="help") return zh ? "正赶往求助点" : "Coming to help";
            if (role=="return") return zh ? "同行结束，正回农场" : "Returning to the farm";
            if (role=="fish") return zh ? "正和你一起钓鱼" : "Fishing with you";
            if (role=="follow") return zh ? "正在跟随你" : "Following you";
            if (current.op is "travel" or "visit" or "talk" or "rest" or "bedtime" &&
                current.Command.args.map!=map && Place(current.Command.args.map,zh) is string destination)
                return zh ? $"正前往{destination}" : $"Heading to {destination}";
            string activity=current.op switch
            {
                "water" => zh ? "浇水" : "Watering",
                "harvest" => zh ? "采收" : "Harvesting",
                "sow" => zh ? "播种" : "Sowing",
                "till" or "till_area" => zh ? "锄地" : "Tilling",
                "refill" => zh ? "给水壶补水" : "Refilling can",
                "walk" or "travel" => zh ? "赶路" : "Walking",
                "take" or "depot_take" => zh ? "取物资" : "Getting supplies",
                "store" or "depot_store" => zh ? "存放物资" : "Storing items",
                "seed_quote" => zh ? "查看种价" : "Checking prices",
                "buy" => zh ? "买种子" : "Buying seeds",
                "pet" => zh ? "抚摸动物" : "Petting animals",
                "feed" => zh ? "喂动物" : "Feeding animals",
                "collect" => zh ? "收集畜产品" : "Collecting goods",
                "visit" => zh ? "拜访村民" : "Visiting",
                "talk" or "say" => zh ? "聊天" : "Chatting",
                "craft" => zh ? "制作物品" : "Crafting",
                "emote" => zh ? "做表情" : "Emoting",
                "clear_area" => zh ? "清理杂物" : "Clearing debris",
                "fish" => zh ? "钓鱼" : "Fishing",
                "rest" => zh ? "休息" : "Resting",
                "bedtime" => zh ? "准备睡觉" : "Getting to bed",
                _ => null
            };
            if (activity!=null) return here==null ? activity : $"{activity} · {here}";
        }
        var (water,harvest,sow)=ledger?.FieldCounts(farmer) ?? default;
        int n=water+harvest+sow;
        if (n==0) return here ?? (zh ? "位置未知" : "Location unknown");
        string summary;
        if (water==n) summary=zh ? $"已浇 {n} 格" : $"{n} watered";
        else if (harvest==n) summary=zh ? $"已收 {n} 格" : $"{n} harvested";
        else if (sow==n) summary=zh ? $"已播 {n} 格" : $"{n} sown";
        else if (zh) summary=(water>0 ? $"浇{water} " : "")+(harvest>0 ? $"收{harvest} " : "")+
                             (sow>0 ? $"播{sow}" : "");
        else summary=$"{n} field tasks";
        return here==null ? summary.TrimEnd() : $"{here} · {summary.TrimEnd()}";
    }
}
