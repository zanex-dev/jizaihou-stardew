using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Internal;
using StardewValley.Locations;
using StardewValley.Menus;

namespace StardewBridge;

// 在各自的本地更新取值。估价只用于筹备，当前菜单的报价也不代表可直接购买。
internal static class WorldFacts
{
    private sealed record Estimate(int price, string material, int quantity);
    private static Estimate HouseCost(int level) => level switch
    {
        // 本机 1.6.15 GameLocation.houseUpgradeAccept 的普通住宅用料。
        0 => new(10000,"(O)388",450),
        1 => new(65000,"(O)709",100),
        2 => new(100000,null,0),
        _ => null
    };

    private static object Plans(Farmer me,Random random)
    {
        var result=new List<object>();
        var farm=Game1.getFarm();
        var menu=Game1.activeClickableMenu as CarpenterMenu;
        if (menu!=null && (menu.readOnly || menu.freeze || menu.onFarm || menu.GetChildMenu()!=null ||
            menu.Builder!=Game1.builder_robin || menu.TargetLocation!=farm)) menu=null;
        foreach (var (id,data) in Game1.buildingData)
        {
            if (data.Builder!=Game1.builder_robin || !string.IsNullOrEmpty(data.BuildingToUpgrade)) continue;
            bool unlocked=GameStateQuery.CheckConditions(data.BuildCondition,farm,me,random:random);
            var plan=unlocked ? menu?.Blueprints.Find(p=>p.Id==id && !p.IsUpgrade) : null;
            int cost=plan?.BuildCost ?? data.BuildCost;
            int days=plan?.BuildDays ?? data.BuildDays;
            var materials=new List<object>();
            foreach (var mat in (plan==null ? data.BuildMaterials : plan.BuildMaterials) ?? new())
                materials.Add(new {id=ItemRegistry.QualifyItemId(mat.ItemId), amount=mat.Amount});
            result.Add(new {id,unlocked,source=plan!=null?"menu":"estimate",
                cost=cost>=0 ? cost : (int?)null, days=days>=0 ? days : (int?)null,materials});
        }
        return result;
    }

    private static object Tools(Farmer me,Random random)
    {
        var result=new List<object>();
        for (int slot=0;slot<me.Items.Count;slot++)
        {
            if (me.Items[slot] is not Tool tool) continue;
            var upgrades=new List<object>();
            foreach (var (id,next) in Game1.toolData)
            {
                if ((next.UpgradeFrom==null || next.UpgradeFrom.Count==0) &&
                    (next.ConventionalUpgradeFrom==tool.ItemId || next.ConventionalUpgradeFrom==tool.QualifiedItemId))
                {
                    // 原版四种常规工具通过 ShopBuilder 在读取商店数据时推导价格与金属锭。
                    var quote=ShopBuilder.GetToolUpgradeData(next,me);
                    if (quote!=null)
                        upgrades.Add(new {id,level=next.UpgradeLevel,unlocked=true,source="estimate",
                            price=quote.Price,material=ItemRegistry.QualifyItemId(quote.TradeItemId),
                            quantity=quote.TradeItemAmount});
                }
                foreach (var option in next.UpgradeFrom ?? new())
                {
                    string from=option.RequireToolId ?? next.ConventionalUpgradeFrom;
                    if (string.IsNullOrEmpty(from) || from!=tool.ItemId && from!=tool.QualifiedItemId) continue;
                    bool unlocked=GameStateQuery.CheckConditions(option.Condition,Game1.currentLocation,me,random:random);
                    upgrades.Add(new {id,level=next.UpgradeLevel,unlocked,source="estimate",
                        price=option.Price>=0 ? option.Price : (int?)null,
                        material=string.IsNullOrEmpty(option.TradeItemId)?null:ItemRegistry.QualifyItemId(option.TradeItemId),
                        quantity=option.TradeItemAmount});
                }
            }
            result.Add(new {slot,id=tool.QualifiedItemId,type=tool.GetType().Name,level=tool.UpgradeLevel,upgrades});
        }
        return result;
    }

    private static object Nearby(Farmer actor)
    {
        var result=new List<object>();
        var map=Game1.currentLocation;
        var p=actor.TilePoint;
        for(int y=p.Y-4;y<=p.Y+4;y++)
        for(int x=p.X-4;x<=p.X+4;x++)
        {
            if (!map.isTileOnMap(x,y)) continue;
            var tile=new Vector2(x,y);
            map.Objects.TryGetValue(tile,out var item);
            map.terrainFeatures.TryGetValue(tile,out var feature);
            if (item!=null || feature!=null)
                result.Add(new {x,y,id=item?.QualifiedItemId,terrain=feature?.GetType().Name});
        }
        return result;
    }

    // null 表示没有核实到自己的出口，空数组表示至少有一条路。路过的角色不算固定障碍。
    private static object[] GateBlocks(int[] gate,Func<Farm,int,int,bool> blocked)
    {
        if (gate==null) return null;
        var map=Game1.getFarm();
        int gx=gate[0], gy=gate[1];
        var result=new List<object>(4);
        foreach (var (x,y) in new[]{(gx,gy+1),(gx-1,gy),(gx+1,gy),(gx,gy-1)})
        {
            if (!blocked(map,x,y)) return Array.Empty<object>();
            var tile=new Vector2(x,y);
            map.Objects.TryGetValue(tile,out var item);
            map.terrainFeatures.TryGetValue(tile,out var feature);
            result.Add(new {x,y,id=item?.QualifiedItemId,terrain=feature?.GetType().Name});
        }
        return result.ToArray();
    }

    public static object Read(Func<Farm,int,int,bool> blocked)
    {
        if (!Context.IsWorldReady || Game1.player is not { IsLocalPlayer:true } me ||
            Game1.currentLocation==null || Game1.getFarm()==null) return null;
        var quests=new List<object>();
        foreach (var q in me.questLog)
            if(q!=null) quests.Add(new {id=q.id.Value,type=q.questType.Value,daily=q.dailyQuest.Value,
                done=q.completed.Value,days=q.daysLeft.Value});
        var calendar=new List<object>();
        var random=new Random(0);
        var passiveDates=DataLoader.PassiveFestivals(Game1.content);
        for (int day=1; day<=28; day++)
        {
            bool festival=Utility.isFestivalDay(day,Game1.season);
            var events=new List<string>();
            foreach(var (id,rule) in passiveDates)
                if (rule.Season==Game1.season && rule.ShowOnCalendar && rule.StartDay<=day && rule.EndDay>=day &&
                    GameStateQuery.CheckConditions(rule.Condition,Game1.currentLocation,me,random:random)) events.Add(id);
            if (festival || events.Count>0) calendar.Add(new {day,festival,passive=events.Count>0,events});
        }
        var people=new List<object>();
        foreach (var npc in Utility.getAllVillagers())
        {
            if (npc==null || !npc.CanSocialize || npc.IsInvisible || npc.currentLocation==null) continue;
            me.friendshipData.TryGetValue(npc.Name,out var f);
            people.Add(new {name=npc.Name,map=npc.currentLocation.NameOrUniqueName,x=npc.TilePoint.X,y=npc.TilePoint.Y,
                birthday=npc.isBirthday(),talked=f?.TalkedToToday,points=f?.Points,given=f?.GiftsToday,week=f?.GiftsThisWeek});
        }
        var construction=new List<object>();
        foreach (var b in Game1.getFarm().buildings)
        {
            int upgrade=b.daysUntilUpgrade.Value, build=b.daysOfConstructionLeft.Value;
            construction.Add(new {type=b.buildingType.Value,x=b.tileX.Value,y=b.tileY.Value,
                state=upgrade>0?"upgrading":build>0?"building":"idle",to=b.upgradeName.Value,
                days=Math.Max(0,Math.Max(upgrade,build))});
        }
        // GameLocation.GetWeather 在上下文缺失时会初始化并消耗随机数。这里只读取山谷的现有状态。
        string weather=Game1.isGreenRain?"GreenRain":Game1.isLightning?"Storm":Game1.isSnowing?"Snow":
            Game1.isRaining?"Rain":Game1.isDebrisWeather?"Wind":"Sun";
        var tool=me.toolBeingUpgraded.Value;
        int left=me.daysLeftForToolUpgrade.Value,level=me.HouseUpgradeLevel;
        int homeDays=me.daysUntilHouseUpgrade.Value;
        int[] bed=null, entry=null, farmGate=null;
        if (!Context.IsMainPlayer && !string.IsNullOrEmpty(me.homeLocation.Value) &&
            Game1.getLocationFromName(me.homeLocation.Value) is Cabin cabin &&
            cabin.NameOrUniqueName==me.homeLocation.Value && cabin.OwnerId==me.UniqueMultiplayerID)
        {
            var door=cabin.getEntryLocation();
            entry=new[]{door.X,door.Y};
            foreach (var warp in cabin.warps)
                if (warp.TargetName=="Farm" && warp.TargetX>=0 && warp.TargetY>=0)
                {
                    farmGate=new[]{warp.TargetX,warp.TargetY};
                    break;
                }
            if (cabin.GetPlayerBed()!=null)
            {
                var spot=cabin.GetPlayerBedSpot();
                bed=new[]{spot.X,spot.Y};
            }
        }
        return new {
            name=me.Name,home=me.homeLocation.Value,year=Game1.year,season=Game1.season.ToString().ToLowerInvariant(),
            dayOfMonth=Game1.dayOfMonth,time=Game1.timeOfDay,weather,tomorrow=Game1.weatherForTomorrow,
            calendar,quests,people,nearby=Nearby(me),money=me.Money,
            bed,entry,farmGate,gateBlocks=GateBlocks(farmGate,blocked),
            inBed=me.isInBed.Value,readyCheck=(Game1.activeClickableMenu as ReadyCheckDialog)?.checkName,
            house=new{level,days=homeDays,estimate=homeDays>0 ? null : HouseCost(level)},
            builds=Plans(me,random),construction,tools=Tools(me,random),
            toolUpgrade=tool==null?null:new {id=tool.QualifiedItemId,type=tool.GetType().Name,level=tool.UpgradeLevel,
                days=left,ready=left<=0},
            community=Context.IsMainPlayer ? CommunityNeeds.Read() : null
        };
    }
}
