using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace StardewBridge;

// 只在房主打开或翻看日记时读取。返回值只包含游戏日、固定事件码和当前已确认的席位。
internal static class FarmJournal
{
    private static string Snapshot(string session) =>
        Guid.TryParseExact(session,"N",out var key) && key.ToString("N")==session
            ? Path.Combine(Path.GetTempPath(),$"stardew-trio-{session}.journal") : null;

    // 退出这一局时只回收本局摘录。跨日的回忆保留在控制器的账本里。
    public static bool Forget(string session)
    {
        try
        {
            if (Snapshot(session) is not string path) return false;
            var file=new FileInfo(path);
            if (!file.Exists) return true;
            if ((file.Attributes & FileAttributes.ReparsePoint)!=0) return false;
            file.Delete();
            return true;
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
    }

    public static string[] Read(string session,int today,IReadOnlyDictionary<long,string> seats)
    {
        string text;
        try
        {
            if (seats.Count==0 || Snapshot(session) is not string path) return Array.Empty<string>();
            var file=new FileInfo(path);
            if (!file.Exists || file.Length is <1 or >4096 || (file.Attributes & FileAttributes.ReparsePoint)!=0)
                return Array.Empty<string>();
            using var input=file.Open(FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete);
            var bytes=new byte[(int)file.Length];
            for (int at=0;at<bytes.Length;)
            {
                int count=input.Read(bytes,at,bytes.Length-at);
                if (count==0) return Array.Empty<string>();
                at+=count;
            }
            if (input.ReadByte()!=-1) return Array.Empty<string>();
            text=Encoding.ASCII.GetString(bytes);
        }
        catch (IOException) { return Array.Empty<string>(); }
        catch (UnauthorizedAccessException) { return Array.Empty<string>(); }

        string Seat(string raw) =>
            long.TryParse(raw,NumberStyles.AllowLeadingSign,CultureInfo.InvariantCulture,out long id) &&
            id!=0 && raw==id.ToString(CultureInfo.InvariantCulture) && seats.TryGetValue(id,out var seat) &&
            seat is "p2" or "p3" or "p4" ? seat : null;
        static bool Day(string raw,out int value) =>
            int.TryParse(raw,NumberStyles.None,CultureInfo.InvariantCulture,out value) &&
            raw==value.ToString(CultureInfo.InvariantCulture);

        var entries=new List<(int Day,string Line)>();
        foreach (string line in text.Replace("\r\n","\n").Split('\n'))
        {
            var parts=line.Split(' ');
            if (parts.Length is not (4 or 5) || !Day(parts[0],out int day) || day>today) continue;
            string code=parts[1];
            bool linked=code is "picked" or "rainfish" or "welcome";
            bool pair=code is "relay" or "BusStop" or "Town" or "Forest" or "Saloon" or "welcome";
            if (!pair && !linked && code is not ("water" or "gate" or "path" or "greet" or "follow" or "cast")) continue;
            if (parts.Length!=(linked ? 5 : 4)) continue;
            if (linked && (!Day(parts[4],out int since) || day-since<(code=="welcome" ? 4 : 1) || day-since>28)) continue;
            string first=Seat(parts[2]),second=pair ? Seat(parts[3]) : "-";
            if (first==null || second==null || first==second || !pair && parts[3]!="0") continue;
            string suffix=linked ? " "+parts[4] : "";
            entries.Add((day,$"{parts[0]} {code} {first} {second}{suffix}"));
        }
        return entries.OrderByDescending(e=>e.Day).Take(24).Select(e=>e.Line).ToArray();
    }
}
