using System;
using System.Collections.Generic;
using System.Reflection;
using Netcode;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Network;

namespace StardewBridge;

// 只读房主已经能查看的六个房间。缺项是原版菜单中的独立材料格，同种物品可以占多个格。
internal static class CommunityNeeds
{
    private sealed record Need(int bundle, string id, int count, int quality, int choose);
    private sealed record Board(string state, List<Need> needs, bool partial=false, string reason=null, bool currency=false);
    private static readonly Board Unknown = new("unknown",new(),true,"data");

    // 1.6.15 的 BundleData 在空世界会调用 SetBundleData。直接读取已有网络字典，缺失时不初始化。
    private static readonly FieldInfo Definitions = typeof(NetWorldState).GetField("netBundleData",
        BindingFlags.NonPublic | BindingFlags.Instance);

    public static object Read()
    {
        if (!Context.IsWorldReady || !Context.IsMainPlayer || Game1.MasterPlayer is not Farmer host ||
            Game1.player!=host) return Unknown;
        if (host.hasOrWillReceiveMail("JojaMember")) return new Board("joja",new());
        if (host.hasCompletedCommunityCenter() || host.mailReceived.Contains("ccIsComplete"))
            return new Board("complete",new());
        if (!host.mailReceived.Contains("ccDoorUnlock")) return new Board("closed",new(),false,"door");
        if (!host.mailReceived.Contains("canReadJunimoText")) return new Board("closed",new(),false,"unread");
        if (Game1.getLocationFromName("CommunityCenter") is not CommunityCenter center ||
            center.areasComplete.Length!=6) return Unknown;
        if (center.areAllAreasComplete()) return new Board("complete",new());
        if (Game1.netWorldState?.Value is not NetWorldState world || world.Bundles==null ||
            Definitions?.GetValue(world) is not NetStringDictionary<string,NetString> data || data.Length==0)
            return Unknown;

        var visible = new HashSet<string>();
        for (int area=0; area<6; area++)
            if (!center.areasComplete[area] && center.shouldNoteAppearInArea(area))
                visible.Add(CommunityCenter.getAreaNameFromNumber(area));
        var seen = new HashSet<int>();
        var verified = new HashSet<string>();
        var needs = new List<Need>();
        bool partial = false, currency = false;
        foreach (string key in data.Keys)
        {
            int slash = key.IndexOf('/');
            if (slash<=0) continue;
            string area = key[..slash];
            if (!visible.Contains(area)) continue;
            if (!int.TryParse(key[(slash+1)..],out int index) || index<0)
            {
                partial = true;
                continue;
            }
            if (!seen.Add(index)) return Unknown;
            if (world.Bundles.TryGetValue(index,out var paid) &&
                Add(needs,index,data[key],paid,area=="Vault",ref partial,ref currency)) verified.Add(area);
            else partial = true;
        }
        if (verified.Count==0) return Unknown;
        partial |= visible.Count!=verified.Count;
        return new Board("ready",needs,partial,partial ? "partial" : null,currency);
    }

    private static bool Add(List<Need> needs, int index, string raw, bool[] paid, bool vault,
                            ref bool partial, ref bool currency)
    {
        if (string.IsNullOrEmpty(raw) || paid==null) return false;
        var fields = raw.Split('/');
        if (fields.Length<=Bundle.ColorIndex) return false;
        var tokens = fields[Bundle.IngredientsIndex].Split(' ',StringSplitOptions.RemoveEmptyEntries);
        if (tokens.Length==0 || tokens.Length%3!=0) return false;
        int entries=tokens.Length/3, choose=entries;
        if (paid.Length<entries || fields.Length>Bundle.NumberOfSlotsIndex &&
            fields[Bundle.NumberOfSlotsIndex].Length>0 &&
            (!int.TryParse(fields[Bundle.NumberOfSlotsIndex],out choose) || choose<=0 || choose>entries))
            return false;
        // 网络数组通常有材料数的三倍长。原版 Bundle 构造函数只按每项的序号读取前段。
        for (int i=0; i<entries; i++)
            if (paid[i]) choose--;
        if (choose<=0) return true;
        // 原版四笔金库款项没有物品缺口。只认可对应房间、收集包编号及完整金额三元组。
        if (vault && entries==1 && tokens[0]=="-1" && tokens[1]==tokens[2] &&
            tokens[1]==(index switch {23=>"2500",24=>"5000",25=>"10000",26=>"25000",_=>null}))
        {
            currency = true;
            return true;
        }
        for (int i=0; i<entries; i++)
        {
            if (paid[i]) continue;
            string id=tokens[3*i];
            if (id.StartsWith("(O)",StringComparison.Ordinal)) id=id[3..];
            // 负编号可能代表金库金额或任意一类材料，不能猜成具体物品。
            if (id.Length==0 || id[0] is '-' or '(' || !Game1.objectData.ContainsKey(id) ||
                !int.TryParse(tokens[3*i+1],out int count) || count<=0 ||
                !int.TryParse(tokens[3*i+2],out int quality) || quality is not (0 or 1 or 2 or 4))
            {
                partial = true;
                continue;
            }
            needs.Add(new(index,"(O)"+id,count,quality,choose));
        }
        return true;
    }
}
