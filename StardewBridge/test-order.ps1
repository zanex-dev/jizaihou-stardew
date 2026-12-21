param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$path = Join-Path $PSScriptRoot 'PotOrder.cs'
$source = [IO.File]::ReadAllText($path)
$seats = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Seats.cs'))
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.ObjectModel','System.Xml.ReaderWriter','System.Private.Xml','MonoGame.Framework',
    'Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$trees = foreach ($file in 'PotOrder.cs','CrabPots.cs','BaitChest.cs','Seats.cs') {
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText((Join-Path $PSScriptRoot $file)))
}
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('OrderCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees, [Microsoft.CodeAnalysis.MetadataReference[]]$refs, $opts)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'PotOrder compilation failed' }
Write-Output 'PotOrder and CrabPots compiled against the installed assemblies.'

# 同一张海滩地图为每个分屏创建不同对象。只在本次进程的独立测试目录创建标记。
$stubs = @'
namespace Microsoft.Xna.Framework { public record struct Vector2(int X,int Y); }
namespace StardewModdingAPI {
    public static class Context {
        public static bool IsMainPlayer, IsSplitScreen=true, IsWorldReady=true, IsPlayerFree=true;
    }
}
namespace StardewValley {
    public class Farmer {
        public bool IsLocalPlayer=true;
        public string Name;
        public long UniqueMultiplayerID;
        public Vector2 TilePoint=new(2,3);
    }
    public class GameLocation {
        public string NameOrUniqueName="Beach";
        public System.Collections.Generic.Dictionary<Vector2,CrabPot> Objects=new();
    }
    public static class Game1 {
        public static Farmer player;
        public static Farmer MasterPlayer=new(){Name="Host"};
        public static Farmer[] getOnlineFarmers()=>new[]{player};
        public static GameLocation currentLocation;
        public static int timeOfDay=1000;
    }
}
namespace StardewValley.Objects {
    public class CrabPot { public class Owner { public long Value; } public Owner owner=new(); }
}
namespace StardewBridge {
    public class BaitChest { public void Supply(int a,int b,Func<bool> active,Action<string> done)=>done("ok"); }
    public static class CrabPots {
        public static int Calls;
        public static bool Fail;
        public static string Tend(int x,int y,out bool needs) {
            needs=false;
            if(x!=3 || y!=4)throw new Exception("Wrong tile");
            Calls++;
            if(Fail)throw new InvalidOperationException("mock failure");
            return "单笼回执";
        }
    }
    public static class OrderCases {
        public static void Run(string dir) {
            void Assert(bool ok,string test){if(!ok)throw new Exception(test);}
            void Screen(string name,long owner=2) {
                Context.IsMainPlayer=name=="Host";
                Game1.player=new Farmer{Name=name,UniqueMultiplayerID=name=="Host"?1:name=="Codex"?2:3};
                Game1.currentLocation=new GameLocation();
                Game1.currentLocation.Objects.Add(new Vector2(3,4),new CrabPot{owner={Value=owner}});
            }
            string id=Guid.NewGuid().ToString("N");
            string p2=Path.Combine(dir,$"stardew-trio-{id}-p2.ready");
            string p3=Path.Combine(dir,$"stardew-trio-{id}-p3.ready");
            string p4=Path.Combine(dir,$"stardew-trio-{id}-p4.ready");
            PotOrder Pick(string to="auto")=>PotOrder.Select(id,to,3,4);
            Assert(Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar)==dir,"marker isolation");
            try {
                Screen("Host",1); Assert(Pick()==null,"host-owned");
                Screen("Host"); Assert(PotOrder.Select(id,"auto",2,3)==null,"missing");
                Game1.player.TilePoint=new Vector2(3,4); Assert(Pick()==null,"same tile");
                Game1.player.TilePoint=new Vector2(0,0); Assert(Pick()==null,"far");
                Screen("Codex"); Assert(Pick()==null,"non-host");
                Screen("Host"); Assert(Pick("unknown")==null && PotOrder.Select("../","auto",3,4)==null,"invalid order");
                var a=Pick("p2"); Assert(a!=null && a.Receipt==null,"selection");
                Assert(System.Text.Json.JsonSerializer.SerializeToElement(a.Snapshot()).GetProperty("owner").GetString()=="2","order owner");
                Assert(System.Text.Json.JsonSerializer.Serialize(a.Target)=="{\"x\":3,\"y\":4}","target");
                Screen("Codex"); a.Tick(); Assert(a.Receipt==null,"missing file");
                File.WriteAllText(p2,"x"); a.Tick(); Assert(a.Receipt==null,"nonempty file");
                File.WriteAllBytes(p2,Array.Empty<byte>()); File.WriteAllBytes(p3,Array.Empty<byte>());
                Screen("Host"); a.Tick(); Screen("Gemini"); a.Tick(); Screen("Other"); a.Tick();
                Screen("Codex"); Game1.player.IsLocalPlayer=false; a.Tick();
                Game1.player.IsLocalPlayer=true; Context.IsPlayerFree=false; a.Tick(); Context.IsPlayerFree=true;
                Context.IsWorldReady=false; a.Tick(); Context.IsWorldReady=true;
                Context.IsSplitScreen=false; a.Tick(); Context.IsSplitScreen=true;
                Assert(CrabPots.Calls==0 && a.Receipt==null,"wrong actor or busy");
                a.Tick(); var receipt=a.Receipt; a.Tick();
                Assert(CrabPots.Calls==1 && receipt==a.Receipt && File.Exists(p2),"one operation and no marker deletion");
                using var doc=System.Text.Json.JsonDocument.Parse(System.Text.Json.JsonSerializer.Serialize(receipt));
                var r=doc.RootElement;
                Assert(r.GetProperty("id").GetString()==id && r.GetProperty("seat").GetString()=="p2" &&
                    r.GetProperty("text").GetString()=="单笼回执","receipt fields");
                Screen("Host",0); a=Pick(); Screen("Gemini",0); a.Tick(); Screen("Codex",0); a.Tick();
                Assert(CrabPots.Calls==2,"auto once, two split screens");
                Screen("Host"); a=Pick(); Screen("Codex",3); a.Tick();
                Assert(a.Receipt!=null,"owner change receipt");
                Screen("Host"); a=Pick(); Screen("Codex"); Game1.currentLocation.NameOrUniqueName="Town"; a.Tick();
                Assert(a.Receipt!=null,"map change receipt");
                Screen("Host"); a=Pick(); Screen("Codex"); Game1.currentLocation.Objects.Clear(); a.Tick();
                Assert(a.Receipt!=null,"missing pot receipt");
                Screen("Host"); a=Pick(); Screen("Codex"); Game1.timeOfDay=2200; a.Tick();
                Assert(a.Receipt!=null && CrabPots.Calls==2,"different owner, wrong map, missing pot or bedtime");
                Game1.timeOfDay=1000; Screen("Host"); a=Pick(); Screen("Codex");
                Game1.player.TilePoint=new(3,3); a.Tick();
                Assert(a.Receipt!=null && CrabPots.Calls==2,"left assigned shore after marker");
                Game1.timeOfDay=2200;
                Screen("Host",3); Assert(Pick()==null,"no late order");
                Game1.timeOfDay=1000; a=Pick("p3"); Screen("Codex",3); a.Tick();
                Assert(a.Receipt==null,"p3 directed");
                Screen("Gemini",3); CrabPots.Fail=true;
                try { a.Tick(); throw new Exception("failure swallowed"); }
                catch(InvalidOperationException e) when(e.Message=="mock failure") {}
                CrabPots.Fail=false; a.Tick();
                Assert(CrabPots.Calls==3 && a.Receipt!=null,"failed native action is not repeated");
                Screen("Host",0); Assert(Pick("p4")==null,"P4 disabled by default");
                Seats.Configure(new System.Collections.Generic.Dictionary<string,string>{{"p4","青禾"}});
                Assert(Pick("p2")==null && Pick("p3")==null,"disabled seats not selectable");
                a=Pick("p4"); Assert(a!=null,"custom P4 target");
                File.WriteAllBytes(p4,Array.Empty<byte>());
                Screen("Codex",0); a.Tick(); Screen("Gemini",0); a.Tick();
                Assert(a.Receipt==null && CrabPots.Calls==3,"disabled seats cannot claim P4");
                Screen("青禾",0); a.Tick(); a.Tick();
                Assert(CrabPots.Calls==4 && System.Text.Json.JsonSerializer.SerializeToElement(a.Receipt)
                    .GetProperty("seat").GetString()=="p4","P4 handles one pot");
                Screen("Host",0); a=Pick();
                Screen("Codex",0); a.Tick(); Assert(a.Receipt==null,"disabled P2 cannot claim auto");
                Screen("青禾",0); a.Tick(); Assert(CrabPots.Calls==5,"auto works with only P4");
            } finally { File.Delete(p2); File.Delete(p3); File.Delete(p4); }
        }
    }
}
'@
Add-Type -TypeDefinition ($source.Replace('namespace StardewBridge;', 'namespace StardewBridge {') + "`n}`n" +
    "namespace StardewBridge {`n" + $seats.Replace('namespace StardewBridge;', '') + "`n}`n" + $stubs)
$isolation = [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot ([guid]::NewGuid().ToString('N')))).FullName
$tmp = $env:TMP
$temp = $env:TEMP
try {
    $env:TEMP = $env:TMP = $isolation
    [StardewBridge.OrderCases]::Run($isolation)
} finally {
    $env:TMP = $tmp
    $env:TEMP = $temp
    [IO.Directory]::Delete($isolation)
}
Write-Output 'PotOrder offline split-screen, marker and single-use checks passed.'
