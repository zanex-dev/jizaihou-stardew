using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text.Json;
using StardewModdingAPI;
using StardewValley;

namespace StardewBridge;

// 仅在本地屏幕上读取游戏对象，发布线程只会看到已冻结的值。
internal sealed class NativeFrame
{
    private readonly Dictionary<string,JsonElement> seats = new();
    private readonly Func<object> readWorld;
    private readonly Dictionary<string,(long at,string map,object menu,JsonElement data)> worlds=new();
    private long revision;

    public NativeFrame(Func<object> readWorld=null) => this.readWorld=readWorld;

    public void Remove(string seat) { seats.Remove(seat); worlds.Remove(seat); }
    public void Clear() { seats.Clear(); worlds.Clear(); }

    private (long at,JsonElement? data) World(string seat,long now)
    {
        if (readWorld==null || !Context.IsWorldReady || Context.IsMainPlayer!=(seat=="p1")) return default;
        string map=Game1.currentLocation?.NameOrUniqueName;
        var menu=Game1.activeClickableMenu;
        if (!worlds.TryGetValue(seat,out var saved) || saved.map!=map || saved.menu!=menu ||
            now<saved.at || now-saved.at>=900)
        {
            saved=(now,map,menu,JsonSerializer.SerializeToElement(readWorld()));
            worlds[seat]=saved;
        }
        return (saved.at,saved.data);
    }

    public void Capture(SeatBinding binding, JobInbox inbox, int day, int manual, long sample, long updated, string phase,
        object[] chests=null,object options=null,string sleep=null)
    {
        if (!Context.IsWorldReady || Context.IsMainPlayer || binding.Seat!=inbox.Seat ||
            !Game1.player.IsLocalPlayer || !binding.Owns(Context.ScreenId,Game1.player.UniqueMultiplayerID) ||
            inbox.Farmer!=binding.Farmer.ToString(CultureInfo.InvariantCulture)) return;
        var me=Game1.player;
        var p=me.TilePoint;
        // Actions.Bags 只列房主看到的 Object 子集。这里采本席全部类型和准确空槽。
        var items=new List<object>();
        var emptySlots=new List<int>();
        for (int slot=0;slot<me.Items.Count;slot++)
            if (me.Items[slot] is Item item) items.Add(Depot.ItemView(item,slot));
            else emptySlots.Add(slot);

        var facts=World(binding.Seat,updated);
        seats[binding.Seat] = JsonSerializer.SerializeToElement(new {
            name=me.Name, farmer=inbox.Farmer, screen=binding.Screen, manual, day, sample, updated, phase,
            map=Game1.currentLocation.NameOrUniqueName, tile=new[]{p.X,p.Y}, menu=Game1.activeClickableMenu?.GetType().Name,
            dialogue=Game1.dialogueUp, energy=me.Stamina, selectedSlot=me.CurrentToolIndex,
            capacity=me.Items.Count, space=me.freeSpotsInInventory(), emptySlots, items, chests, plot=inbox.Plot,
            world=facts.data,worldUpdated=facts.at,options,sleep,
            nextSeq=inbox.Ledger.NextSeq, capabilities=inbox.Grants.Keys, grants=inbox.Grants, grantUntil=inbox.GrantUntil,
            active=inbox.Ledger.ActiveReceipt, receipts=inbox.Ledger.Receipts
        });
    }

    // 作物使用同一帧 routine.farm 的实际采样时刻，不能用重新发布的序号证明田况有变化。
    public object Publish(long now, long farmUpdated,object night=null)
    {
        var visible=new Dictionary<string,JsonElement>();
        foreach (var (seat,row) in seats)
        {
            long age=now-row.GetProperty("updated").GetInt64();
            if (age>=0 && age<=3000) visible.Add(seat,row);
        }
        var host=World("p1",now);
        return new {v=1,seq=++revision,farmUpdated,host=host.data,hostUpdated=host.at,night,seats=visible};
    }
}
