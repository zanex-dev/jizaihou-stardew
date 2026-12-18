param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
# Check the real API without loading game code or writing a DLL.
$path = Join-Path $PSScriptRoot 'CrabPots.cs'
$source = [IO.File]::ReadAllText($path)
$names = 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections',
    'System.Xml.ReaderWriter','System.Private.Xml','MonoGame.Framework','Stardew Valley','StardewValley.GameData',
    'StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'
$refs = foreach ($name in $names) {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$tree = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($source)
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('PotCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($tree), [Microsoft.CodeAnalysis.MetadataReference[]]$refs, $opts)
$buffer = [IO.MemoryStream]::new()
try {
    $result = $build.Emit($buffer)
    $result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
    if (!$result.Success) { throw 'CrabPots compilation failed' }
} finally { $buffer.Dispose() }
Write-Output 'CrabPots compiled against the installed game and SMAPI.'

# Run the same logic with a tiny in-memory game double. The fake makes any
# accidental pickup of an empty pot a hard failure.
$fixture = @'
namespace Microsoft.Xna.Framework {
    public record struct Vector2(int X,int Y);
}
namespace StardewModdingAPI {
    public static class Context { public static bool IsWorldReady=true, IsPlayerFree=true; }
}
namespace StardewValley {
    public class Field<T> { public T Value; }
    public class Item {
        public string DisplayName="虾", QualifiedItemId="(O)720";
        public int Stack=1, Quality, Category;
    }
    public class Object:Item { public const int baitCategory=-21; }
    public class Inventory : System.Collections.Generic.List<Item> {
        public int CountId(string id) { int n=0; foreach(var item in this) if(item?.QualifiedItemId==id)n+=item.Stack; return n; }
    }
    public class Farmer {
        public bool IsLocalPlayer=true, Full;
        public string Name="Test";
        public long UniqueMultiplayerID=3;
        public Microsoft.Xna.Framework.Vector2 TilePoint=new(2,3);
        public Inventory Items=new();
        public bool couldInventoryAcceptThisItem(Item item)=>!Full;
        public int freeSpotsInInventory()=>Full ? 0 : 9;
    }
    public class Tiles : System.Collections.Generic.Dictionary<Microsoft.Xna.Framework.Vector2,Object> {
        public Tiles Pairs=>this;
    }
    public class GameLocation { public Tiles Objects=new(); public string NameOrUniqueName="Beach"; }
    public static class Game1 { public static Farmer player=new(); public static GameLocation currentLocation=new(); }
}
namespace StardewValley.Objects {
    public class CrabPot : Object {
        public Field<Object> bait=new(), heldObject=new();
        public Field<long> owner=new(){Value=3};
        public Field<bool> readyForHarvest=new();
        public int tileIndexToShow=710, Loads, Collections;
        public bool NoBait, Lost;
        public GameLocation Location=>Game1.currentLocation;
        public bool NeedsBait(Farmer who)=>!NoBait && bait.Value==null;
        public bool checkForAction(Farmer who,bool probe) {
            if(probe || heldObject.Value==null || !readyForHarvest.Value || tileIndexToShow!=714 || who.Full)
                throw new Exception("Unsafe pickup");
            Collections++;
            if(!Lost) who.Items.Add(heldObject.Value);
            heldObject.Value=null; bait.Value=null; readyForHarvest.Value=false; tileIndexToShow=710;
            return true;
        }
        public bool AttemptAutoLoad(Inventory inv,Farmer who) {
            Loads++;
            foreach(var i in inv) if(i is Object o && i.Category==-21 && i.Stack>0) {
                o.Stack--; bait.Value=new Object{Category=-21,QualifiedItemId=o.QualifiedItemId}; return true;
            }
            return false;
        }
    }
}
namespace StardewBridge {
    public static class Cases {
        public static void Run() {
            var who=Game1.player;
            var field=Game1.currentLocation.Objects;
            var pot=new CrabPot();
            field.Add(new Vector2(3,4),pot);
            string Tend()=>CrabPots.Tend(3,4);
            void Assert(bool ok,string test){ if(!ok)throw new Exception(test); }
            void Stock(){pot.heldObject.Value=new StardewValley.Object();pot.readyForHarvest.Value=true;pot.tileIndexToShow=714;}
            Assert(CrabPots.Tend(2,2).Contains("蟹笼"),"missing");
            field.Add(new Vector2(8,4),new CrabPot());
            Assert(CrabPots.Tend(8,4).Contains("远"),"range");
            Assert(Tend().Contains("饵") && pot.Loads==0,"no bait");
            var lure=new StardewValley.Object{Category=-21,QualifiedItemId="(O)685",Stack=4};
            who.Items.Add(lure);
            pot.owner.Value=4; Tend(); pot.owner.Value=3;
            who.IsLocalPlayer=false; Tend(); who.IsLocalPlayer=true;
            Context.IsPlayerFree=false; Tend(); Context.IsPlayerFree=true;
            pot.NoBait=true; Tend(); pot.NoBait=false;
            Assert(pot.Loads==0 && lure.Stack==4,"ownership, local actor, free movement or profession");
            Tend(); Tend();
            Assert(pot.Loads==1 && lure.Stack==3,"bait once, no pickup");
            Stock(); who.Full=true;
            Assert(Tend().Contains("背包") && pot.Collections==0,"full");
            who.Full=false; pot.tileIndexToShow=710; Tend();
            pot.tileIndexToShow=714; pot.readyForHarvest.Value=false; Tend();
            Stock();
            string snapshot = System.Text.Json.JsonSerializer.Serialize(CrabPots.Read());
            using var document = System.Text.Json.JsonDocument.Parse(snapshot);
            var data = document.RootElement;
            var first = data.GetProperty("pots")[0];
            Assert(data.GetProperty("baitCount").GetInt32()==3 && data.GetProperty("playerId").GetInt64()==3 &&
                data.GetProperty("inventory")[0].GetProperty("count").GetInt32()==3 &&
                first.GetProperty("state").GetString()=="ready" && first.GetProperty("nearby").GetBoolean() && first.GetProperty("ready").GetBoolean() &&
                first.GetProperty("catchItem").GetProperty("id").GetString()=="(O)720","snapshot data");
            Assert(pot.Collections==0 && pot.Loads==1,"transient states and snapshot must not change inventory");
            Tend(); Tend();
            Assert(pot.Collections==1 && who.Items.CountId("(O)720")==1 && pot.Loads==2 && lure.Stack==2,"harvest then rebait once");
            pot.tileIndexToShow=714;
            Assert(System.Text.Json.JsonSerializer.Serialize(CrabPots.Read()).Contains("\"state\":\"baited\""),"stale host sprite after split-screen refill");
            Stock(); lure.Stack=0;
            var partial=Tend();
            Assert(partial.Contains("已收") && partial.Contains("没有鱼饵") && pot.Loads==2,"harvest without bait");
            Stock(); pot.Lost=true; lure.Stack=2;
            Assert(Tend().Contains("核") && pot.Loads==2,"unverified catch");
            Context.IsWorldReady=false;
            Assert(CrabPots.Read()==null && Tend().Contains("无法") && pot.Loads==2,"unloaded world");
        }
    }
}
'@
Add-Type -TypeDefinition ($source.Replace('namespace StardewBridge;', 'namespace StardewBridge {') + "`n}`n" + $fixture)
[StardewBridge.Cases]::Run()
Write-Output 'CrabPots simulated boundary checks passed.'
