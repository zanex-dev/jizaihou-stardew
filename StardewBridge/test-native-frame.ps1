$ErrorActionPreference = 'Stop'
$sources = @((Join-Path $PSScriptRoot 'SeatBinding.cs'), (Join-Path $PSScriptRoot 'JobLedger.cs'), (Join-Path $PSScriptRoot 'JobInbox.cs'), (Join-Path $PSScriptRoot 'NativeFrame.cs'))
$checks = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using StardewValley;
using StardewModdingAPI;

namespace StardewModdingAPI {
    static class Context { public static int ScreenId=1; public static bool IsWorldReady=true, IsMainPlayer=false; }
}
namespace StardewValley {
    class Item { public string Name {get;set;}="first"; }
    class Farmer {
        public bool IsLocalPlayer=true;
        public long UniqueMultiplayerID=-202;
        public string Name="a";
        public (int X,int Y) TilePoint=(1,3);
        public float Stamina=30;
        public int CurrentToolIndex=2;
        public int freeSpotsInInventory()=>3;
        public List<Item> Items=new(){new Item()};
    }
    class Location {public string NameOrUniqueName="Farm";}
    static class Game1 {
        public static Farmer player=new Farmer();
        public static Location currentLocation=new Location();
        public static object activeClickableMenu=null;
        public static bool dialogueUp=false;
    }
}
namespace StardewBridge {
    static class Depot { public static object ItemView(Item item,int slot)=>new {item,slot}; }
    public static class FrameTests {
        public static int Run() {
            int n=0;
            void Test(bool b,string msg){if(!b)throw new Exception(msg);n++;}
            var farm=new SeatBinding.World("test","session",101);
            var who=new SeatBinding.Player(-202,"a",true,true,true,1);
            var binding=new SeatBinding(farm,"p2",who,1);
            var list=new[]{new SeatBinding.Player(101,"host",true,true,true,0),who};
            Test(binding.Check(farm,new Dictionary<string,string>{{"p2","a"}},list,
                new SeatBinding.Local(1,-202,"a",true,true,false,true)),"bound");
            var inbox=new JobInbox(new JobLedger("test","session",0,"p2"),"p2","-202",new[]{3,7,38,37});
            inbox.Refresh("r",0,"Farm",400,true);
            var f=new NativeFrame();
            void Take(long sample,long now)=>f.Capture(binding,inbox,0,0,sample,now,"ready",
                options:new {animals=new[]{Game1.player.Items[0]}},sleep:"awake");
            JsonElement Snap(long now)=>JsonSerializer.SerializeToElement(f.Publish(now,390));
            Take(10,400);
            var before=f.Publish(410,390);
            Game1.player.Items[0].Name="changed";
            Game1.player.TilePoint=(2,3);
            var again=Snap(430);
            var p=again.GetProperty("seats").GetProperty("p2");
            Test(p.GetProperty("sample").GetInt64()==10 && p.GetProperty("updated").GetInt64()==400,"republish");
            Test(p.GetProperty("grantUntil").GetInt64()==30400,"publish actual deadline without extending it");
            Test(p.GetProperty("farmer").GetString()=="-202" && p.GetProperty("day").GetInt32()==0,"identity");
            Test(p.GetProperty("tile")[0].GetInt32()==1 && p.GetProperty("items")[0].GetProperty("item").GetProperty("Name").GetString()=="first","frozen observation");
            Test(again.GetProperty("farmUpdated").GetInt64()==390,"farm clock independent");
            Test(p.GetProperty("options").GetProperty("animals")[0].GetProperty("Name").GetString()=="first" &&
                p.GetProperty("sleep").GetString()=="awake","frozen offers from the same seat");
            Take(11,450);
            Test(Snap(460).GetProperty("seats").GetProperty("p2").GetProperty("tile")[0].GetInt32()==2,"new sample");
            Test(JsonSerializer.SerializeToElement(before).GetProperty("seats").GetProperty("p2").GetProperty("tile")[0].GetInt32()==1,"old frame unchanged");
            Test(!Snap(10000).GetProperty("seats").TryGetProperty("p2",out _),"stale");
            f.Clear();
            Context.ScreenId=2;
            Take(12,470);
            Test(!Snap(480).GetProperty("seats").TryGetProperty("p2",out _),"wrong screen");
            Context.ScreenId=1;
            Take(13,490);
            f.Remove("p2");
            Test(!Snap(500).GetProperty("seats").TryGetProperty("p2",out _),"offline");
            Take(14,510);
            f.Clear();
            Test(!Snap(520).GetProperty("seats").TryGetProperty("p2",out _),"cleared");
            return n;
        }
    }
}
'@
$tempFile = Join-Path ([IO.Path]::GetTempPath()) ("stardew-check-" + [guid]::NewGuid().ToString('N') + ".cs")
try {
    [IO.File]::WriteAllText($tempFile, $checks)
    Add-Type -Path ($sources + @($tempFile))
    Write-Output "$([StardewBridge.FrameTests]::Run()) checks passed."
} finally {
    [IO.File]::Delete($tempFile)
}
