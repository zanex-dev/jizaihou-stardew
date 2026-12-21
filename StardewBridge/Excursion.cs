using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Tools;

namespace StardewBridge;

// 每个分屏只接管巴士问答和跨门的最后一步。到站由目的地图和实际位置核对。
internal sealed class Excursion
{
    private string op;
    private int quoted, frames;
    private DialogueBox question;
    private GameLocation origin;
    private Point start;
    public bool Busy => op != null;
    public (string phase,string reason,int quantity) Result { get; private set; }
    public void Stop()
    {
        if (Busy) Result=("cancelled","stopped",0);
        op=null;
        question=null;
        origin=null;
    }

    private void End(string phase,string reason)
    {
        Stop();
        Result=(phase,reason,0);
    }

    private static bool Driver(BusStop stop)
    {
        if (Game1.netWorldState.Value.canDriveYourselfToday.Value) return true;
        foreach (var npc in stop.characters)
            if (npc.Name == "Pam" && npc.TilePoint == new Point(21,10)) return true;
        return false;
    }

    private static bool Ready(Farmer me) => Game1.locationRequest == null && !Game1.IsFading() &&
        !Game1.eventUp && Game1.CurrentEvent == null && Game1.currentMinigame == null && !Game1.dialogueUp &&
        Game1.activeClickableMenu == null && Game1.currentLocation.afterQuestion == null &&
        !Game1.IsChatting && Game1.textEntry == null && me.CanMove && !me.UsingTool && !me.isEating &&
        !me.isRidingHorse() && !me.IsSitting() && me.TemporaryItem == null && me.health>0;

    private static int[] Stand(GameLocation map,string to, int offset)
    {
        foreach (var w in map.warps)
            if (w.TargetName==to && map.isTileOnMap(w.X,w.Y+offset))
                return new[]{w.X,w.Y+offset};
        return null;
    }

    private static int Pick(Farmer me)
    {
        for(int i=0;i<Math.Min(me.Items.Count,12);i++)
            if(me.Items[i] is Pickaxe) return i;
        return -1;
    }

    private static bool Armed(Farmer me)
    {
        for(int i=0;i<Math.Min(me.Items.Count,12);i++)
            if(Festivals.Sword(me.Items[i])) return true;
        return false;
    }

    private static bool CanPay(Farmer me,BusStop bus,int price) =>
        price>=0 && price==bus.TicketPrice && me.Money>=price && Budget.Blocked(price)==null &&
        Game1.MasterPlayer.mailReceived.Contains("ccVault") && Driver(bus);

    // 只认原版地图中的巴士售票机、回程触发格和骷髅门。
    public object Read(Farmer me)
    {
        var bus=Game1.getLocationFromName("BusStop") as BusStop;
        if (bus==null || Game1.currentLocation is not { } map) return null;
        int fare=bus.TicketPrice;
        bool fair=Utility.IsPassiveFestivalOpen("DesertFestival");
        bool ready=Ready(me) && !Busy;
        var p=me.TilePoint;
        bool unlocked=Game1.MasterPlayer.mailReceived.Contains("ccVault");
        bool driver=Driver(bus);
        bool key=fair || me.hasSkullKey && me.hasUnlockedSkullDoor;
        int pick=Pick(me);
        var foods=new List<object>();
        var freeToolbar=new List<int>();
        object stairs=null;
        for (int slot=0;slot<Math.Min(12,me.Items.Count);slot++)
        {
            var item=me.Items[slot];
            if (item==null) freeToolbar.Add(slot);
            else if (item is StardewValley.Object food && Festivals.CanEat(me,food)) foods.Add(Depot.Supply(item,slot));
            else if (stairs==null && Festivals.IsStair(item)) stairs=Depot.Supply(item,slot);
        }
        int[] target=null, back=null;
        string step=null,backStep=null;
        var actions=new List<object>();
        void Offer(string code,string title,int[] pos)
        {
            if(!ready || pos==null || p.X!=pos[0] || p.Y!=pos[1] || me.isMoving()) return;
            string stamp=$"{RuntimeHelpers.GetHashCode(map)}:{me.UniqueMultiplayerID}:{p.X}:{p.Y}:{code}:{fare}:{fair}:{pick}";
            actions.Add(new{op=code,label=title,args=new{stamp},confirm=true});
        }
        if(map==bus && bus.getTileIndexAt(17,11,"Buildings","outdoors")==1057)
        {
            target=new[]{17,12};
            step="trip.bus";
            if(CanPay(me,bus,fare) && key) Offer(step,$"乘车去沙漠，票价 {fare} 金",target);
        }
        else if(map is Desert)
        {
            target=Stand(map,"SkullCave",1);
            step="trip.in";
            if(key) Offer(step,"步入骷髅洞穴入口",target);
            if(map.doesTileHaveProperty(18,27,"TouchAction","Back")=="DesertBus")
            {
                back=new[]{18,28};
                backStep="trip.return";
                Offer(backStep,"乘巴士返回山谷",back);
            }
        }
        else if(map.NameOrUniqueName=="SkullCave")
        {
            if(map.doesTileHaveProperty(3,3,"Action","Buildings")=="SkullDoor")
            {
                target=new[]{3,4};
                step="trip.door";
                if(pick>=0 && me.CurrentTool is not Pickaxe) Offer("trip.pick","切换到工具栏上的镐",target);
            }
            back=Stand(map,"Desert",-1) ?? Stand(map,"DesertFestival",-1);
            backStep="trip.out";
            Offer(backStep,"步出洞口",back);
        }
        return new { fare, unlocked, driver, desert=fair?"DesertFestival":"Desert", key, ready,
            foods, canEat=Festivals.FoodAllowed(me), stairs, stairLimit=Budget.StairLimit(), freeToolbar,
            hasPick=pick>=0, pick=me.CurrentTool is Pickaxe, sword=Armed(me), hp=me.health, maxHp=me.maxHealth,
            stamina=(int)me.Stamina,space=me.freeSpotsInInventory(),limit=Budget.GoldLimit(),gold=me.Money,
            x=p.X,y=p.Y,step,target,backStep,back,actions,
            note=!unlocked?"巴士未修好":!key?"请先持钥匙在游戏里解锁骷髅门":!driver?"司机还没有到站":"已核对原版巴士" };
    }

    public string Run(string code,JsonElement args)
    {
        Result=("rejected","offer_changed",0);
        var me=Game1.player;
        if (!Ready(me) || !Booths.CanMoveInput() || Busy || !args.TryGetProperty("stamp",out var stamp))
            return "操作已变化，请核对游戏";
        var offers=JsonSerializer.SerializeToElement(Read(me)).GetProperty("actions");
        foreach(var action in offers.EnumerateArray())
        {
            if(action.GetProperty("op").GetString()!=code ||
                action.GetProperty("args").GetProperty("stamp").GetString()!=stamp.GetString()) continue;
            if (code=="trip.pick")
            {
                int n=Pick(me);
                if(n<0) return "请核对工具栏";
                me.CurrentToolIndex=n;
                if (me.CurrentTool is not Pickaxe) return "未能选中镐";
                Result=("completed","pick_selected",0);
                return "已开始使用工具栏上的镐";
            }
            start=me.TilePoint;
            origin=Game1.currentLocation;
            if(code=="trip.bus")
            {
                quoted=((BusStop)origin).TicketPrice;
                if(!origin.checkAction(new xTile.Dimensions.Location(17,11),Game1.viewport,me) ||
                    Game1.activeClickableMenu is not DialogueBox box || origin.lastQuestionKey!="Bus")
                {
                    End("rejected","ticket_unavailable");
                    return "未打开巴士售票机，请检查站台";
                }
                question=box;
            }
            op=code;
            frames=0;
            Result=("started",question==null ? "approaching" : "ticket_open",0);
            return "已开始"+action.GetProperty("label").GetString();
        }
        return "出行条件已变化，请重新确认";
    }

    public bool ExpectedMenu() => Busy && origin==Game1.currentLocation &&
        Game1.activeClickableMenu is DialogueBox box && box.isQuestion &&
        (op=="trip.bus" && box==question && origin.lastQuestionKey=="Bus" ||
         op=="trip.return" && (question==null || box==question) && origin.lastQuestionKey=="DesertBus");

    public void Tick()
    {
        var me=Game1.player;
        if (++frames>300) { End("blocked","timeout"); return; }
        if (Game1.IsFading() || Game1.locationRequest!=null || Game1.currentLocation!=origin)
        { End("submitted","transition"); return; }
        if (Game1.eventUp || Game1.currentMinigame!=null || !Booths.CanMoveInput())
        { End("interrupted","control_changed"); return; }
        if(ExpectedMenu())
        {
            question ??= (DialogueBox)Game1.activeClickableMenu;
            bool pay=op=="trip.bus";
            if (pay && (me.TilePoint!=start || !CanPay(me,(BusStop)origin,quoted))) { End("blocked","fare_changed");return; }
            if (!Festivals.Question(question,pay?"Bus":"DesertBus","Yes",pay?"No":"Not")) return;
            var box=question;
            End("unknown","unverified");
            Festivals.Click(box,0);
            Result=("submitted","answer_sent",0);
            return;
        }
        if(op=="trip.bus" || question!=null || !Ready(me) || frames>65 || me.TilePoint.X!=start.X ||
            Math.Abs(start.Y-me.TilePoint.Y)>1 || !Booths.HoldMove(op=="trip.out"?2:0))
            End("interrupted","step_failed");
    }
}
