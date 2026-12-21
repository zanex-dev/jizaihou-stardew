using System.Collections.Generic;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Locations;

namespace StardewBridge;

internal sealed partial class Festivals
{
    // 原版开门后先在洞口淡出。只认本次点击发出的第 1 层请求，不等玩家以后自行进洞。
    private bool EnteringSkullCave => trip is { Descending:true, Entrance:{ } room } && floor == 120 &&
        Game1.currentLocation == room && !Game1.eventUp && Game1.CurrentEvent == null &&
        Game1.locationRequest?.Name == MineShaft.GetLevelName(121,null);

    private static bool ClearDoor(GameLocation room, Farmer me, Point tile)
    {
        if (!room.isTileOnMap(tile.X,tile.Y) ||
            room.doesTileHaveProperty(tile.X,tile.Y,"Action","Buildings") != "SkullDoor" ||
            room.getObjectAtTile(tile.X,tile.Y) != null) return false;
        // checkAction 优先处理门格上的其他玩家、角色，也会询问门下方的 NPC。
        var area = new Rectangle(tile.X*64,tile.Y*64,64,64);
        foreach (var other in room.farmers)
            if (other != me && area.Intersects(other.GetBoundingBox())) return false;
        foreach (var npc in room.characters)
            if (npc.TilePoint == tile || npc.TilePoint == tile + new Point(0,1)) return false;
        return true;
    }

    private object Entrance(Farmer me, List<Choice> choices, bool open=true)
    {
        var room = Game1.currentLocation;
        var p = me.TilePoint;
        bool returned=exitReport!=null && exitRun!=null && me.UniqueMultiplayerID==exitFarmer &&
            me.currentLocation==room && !Busy && !Game1.IsFading() && Game1.locationRequest==null;
        string status = !returned ? (Utility.IsPassiveFestivalOpen("DesertFestival") ? "沙漠节 · 骷髅洞穴入口" : "骷髅洞穴入口") : "已回到骷髅洞穴入口 · " + exitReport;
        status += $"\n本席生命 {me.health}/{me.maxHealth}，体力 {(int)me.Stamina}。在骷髅门旁可确认入洞和后续行动。";
        if (!open) status += "\n当前不能入洞";
        else if (me.health <= me.maxHealth/2) status += "\n生命不超过一半，请先恢复再入洞";
        else if (Game1.timeOfDay >= 2430) status += "\n已到返程时间，不再入洞";
        else if (!Busy && Free(me) && !me.isEating && !me.canOnlyWalk && !me.IsSitting() && !me.isRidingHorse() &&
            me.TemporaryItem == null && room.afterQuestion == null && Game1.locationRequest == null)
        {
            foreach (var step in steps)
            {
                var door = p + step;
                if (!ClearDoor(room,me,door)) continue;
                string key = $"{me.UniqueMultiplayerID}:{Game1.year}:{Game1.dayOfMonth}:SkullDoor:" +
                    $"{RuntimeHelpers.GetHashCode(room)}:{p.X}:{p.Y}:{door.X}:{door.Y}:";
                status += OfferSurvival(me,key,1,null,choices,door);
                if (Game1.IsMultiplayer) status += "\n分屏停手后怪物仍会攻击，请及时接管";
                break;
            }
        }
        return new { phase="SkullCave", status, returned, exit=returned?exitRun:null, health=me.health, maxHealth=me.maxHealth,
            stamina=(int)me.Stamina, actions=Buttons(choices) };
    }

    private string EnterSkullCave(Farmer me, Point door, string label)
    {
        mine = null;
        trip.Entrance = Game1.currentLocation;
        trip.Descending = true;
        trip.State = "等待进入骷髅洞穴第 1 层";
        // 钥匙、节日开放和切场都由原版门处理。未入洞则保留原版菜单，取消后续授权。
        if (!trip.Entrance.checkAction(new xTile.Dimensions.Location(door.X,door.Y),Game1.viewport,me) ||
            Game1.activeClickableMenu != null || Game1.dialogueUp || !EnteringSkullCave)
        {
            Stop();
            return "未确认进入第 1 层，请核对原版门和对话，后续行动已取消";
        }
        return "已开始" + label + "，F7 停止";
    }
}
