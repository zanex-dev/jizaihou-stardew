using System;
using System.Collections.Generic;
using StardewValley;
using StardewValley.Menus;
using Food = StardewValley.Object;

namespace StardewBridge;

// 仅使用本席在游戏里已经知道的喜好。不枚举未知口味，不提供好感写入或剧情选项。
internal static class Neighbors
{
    private static object Gift(Farmer me, NPC npc)
    {
        object choice = null;
        for (int slot = 0; slot < me.Items.Count; slot++)
        {
            if (me.Items[slot] is not Food item || !Depot.Safe(item) || item.QualifiedItemId is not
                  ("(O)18" or "(O)24" or "(O)192" or "(O)256" or "(O)260" or "(O)266" or "(O)272" or "(O)278" or "(O)591") ||
                !me.hasGiftTasteBeenRevealed(npc,item.ItemId)) continue;
            int taste = npc.getGiftTasteForThisItem(item);
            if (taste is not (NPC.gift_taste_love or NPC.gift_taste_like)) continue;
            var found = new { slot, id=item.QualifiedItemId, count=item.Stack, name=item.Name, loved=taste==NPC.gift_taste_love };
            if (found.loved) return found;
            choice ??= found;
        }
        return choice;
    }

    public static object Read(Farmer me)
    {
        var box = Game1.activeClickableMenu as DialogueBox;
        var people = new List<object>();
        if (Game1.currentMinigame == null && !Game1.eventUp)
        {
            foreach (var npc in Utility.getAllVillagers())
            {
                if (npc == null || npc.IsInvisible || !npc.CanSocialize || npc.currentLocation == null ||
                    string.IsNullOrWhiteSpace(npc.Name)) continue;
                me.friendshipData.TryGetValue(npc.Name, out var friend);
                bool birthday = npc.isBirthday();
                bool talked = friend?.TalkedToToday == true;
                int given = friend?.GiftsToday ?? 0;
                bool mayGive = !talked && given == 0 && (birthday || (friend?.GiftsThisWeek ?? 0)<2);
                people.Add(new { name=npc.Name, label=npc.displayName, map=npc.currentLocation.NameOrUniqueName,
                    birthday, talked, given, points=friend?.Points ?? 0, gift=mayGive ? Gift(me,npc) : null });
            }
        }
        return new { people, speaker=box?.characterDialogue?.speaker?.Name,
            plain=box is { isQuestion:false } && box.characterDialogue?.speaker != null && box.GetChildMenu()==null };
    }
}
