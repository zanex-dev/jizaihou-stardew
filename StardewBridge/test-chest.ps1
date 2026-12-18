param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'BaitChest.cs'))
$seats = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Seats.cs'))
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.ObjectModel','System.Xml.ReaderWriter','System.Private.Xml','MonoGame.Framework',
    'Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$tree = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($source)
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('ChestCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($tree,[Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($seats)),
    [Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'BaitChest compilation failed' }
Write-Output 'BaitChest compiled against installed game and SMAPI.'

# 三屏各有一份对象，锁授予、同步和外部变更由测试显式推进。
$fixture = @'
namespace Microsoft.Xna.Framework { public record struct Vector2(int X,int Y); }
namespace StardewModdingAPI {
    public static class Context {
        public static bool IsWorldReady=true, IsPlayerFree=true, IsSplitScreen=true, IsMainPlayer=true;
    }
}
namespace StardewValley {
    public class Field<T> { public T Value; }
    public class Item { public int Stack=1, Quality, Category=-21; public string QualifiedItemId="(O)685"; }
    public class Object:Item {
        public const int baitCategory=-21;
        public Field<long> owner=new();
        public Field<bool> questItem=new();
        public GameLocation Location;
    }
    public class Farmer {
        public bool IsLocalPlayer=true;
        public string Name;
        public long UniqueMultiplayerID;
        public Vector2 TilePoint;
    }
    public class GameLocation {
        public string NameOrUniqueName="Beach";
        public System.Collections.Generic.Dictionary<Vector2,Object> Objects=new();
    }
    public static class Game1 {
        public static Farmer player;
        public static Farmer MasterPlayer=new(){Name="Host"};
        public static Farmer[] getOnlineFarmers()=>new[]{player};
        public static GameLocation currentLocation;
        public static int timeOfDay=1200;
    }
}
namespace StardewValley.Objects {
    public class Lock {
        public bool Held;
        public int Releases;
        public Action Ok, Fail;
        public bool IsLocked()=>Held;
        public void RequestLock(Action ok,Action fail){
            if(Ok!=null || Held)throw new Exception("overwritten callback or borrowed existing lock");
            Ok=ok; Fail=fail;
        }
        public void Resolve(bool win=true){
            var f=win?Ok:Fail; Ok=Fail=null; Held=win; f();
        }
        public void ReleaseLock(){if(!Held)throw new Exception("wrong release"); Releases++; Held=false;}
    }
    public class Inventory:System.Collections.Generic.List<Item> {
        public int Reduce(Item i,int n,bool fallback) {
            if(fallback || n!=1 || i.Quality!=0 || i.QualifiedItemId!="(O)685" || !Contains(i))
                throw new Exception("wrong reduction");
            if(i.Stack==1)this[IndexOf(i)]=null; else i.Stack--;
            return 1;
        }
    }
    public class Chest:Object {
        public enum SpecialChestTypes { None, JunimoChest }
        public SpecialChestTypes SpecialChestType;
        public Field<bool> playerChest=new(){Value=true}, fridge=new(), giftbox=new();
        public string GlobalInventoryId;
        public Inventory Items=new();
        public Lock Gate=new();
        public Lock GetMutex()=>Gate;
        public Chest(){ QualifiedItemId="(BC)130"; }
    }
    public class CrabPot:Object {
        public Field<Object> bait=new(),heldObject=new();
        public Field<bool> readyForHarvest=new();
        public int tileIndexToShow=710;
        public bool Refuse, Throw, NoEffect;
        public bool NeedsBait(Farmer actor)=>bait.Value==null;
        public bool performObjectDropInAction(Item item,bool probe,Farmer actor,bool ignored){
            if(Throw)throw new InvalidOperationException("drop error");
            if(Refuse || probe || bait.Value!=null || actor!=Game1.player)return false;
            if(NoEffect)return true;
            bait.Value=new Object{QualifiedItemId=item.QualifiedItemId,Quality=item.Quality};
            owner.Value=actor.UniqueMultiplayerID;
            return true;
        }
    }
}
namespace StardewBridge {
    public static class ChestCases {
        public static void Run(){
            void Assert(bool ok,string test){if(!ok)throw new Exception(test);}
            var boxTile=new Vector2(3,4); var potTile=new Vector2(12,10);
            GameLocation MakeMap(){
                var map=new GameLocation();
                var box=new Chest{Location=map};
                box.Items.Add(new StardewValley.Object{QualifiedItemId="(O)774",Stack=5});
                box.Items.Add(new StardewValley.Object{Quality=2,Stack=6});
                box.Items.Add(null);
                box.Items.Add(new StardewValley.Object{Stack=1});
                box.Items.Add(new StardewValley.Object{Stack=2});
                map.Objects.Add(boxTile,box);
                map.Objects.Add(potTile,new CrabPot{Location=map});
                return map;
            }
            var host=MakeMap(); var seat=MakeMap(); var other=MakeMap();
            var hostPlayer=new Farmer{Name="Host",UniqueMultiplayerID=1};
            var codex=new Farmer{Name="Codex",UniqueMultiplayerID=2};
            var gemini=new Farmer{Name="Gemini",UniqueMultiplayerID=3};
            void Screen(GameLocation map){
                Context.IsMainPlayer=map==host; Game1.currentLocation=map;
                Game1.player=map==host?hostPlayer:map==seat?codex:gemini;
                Game1.player.TilePoint=map==host?new Vector2(3,3):new Vector2(11,10);
            }
            var h=(Chest)host.Objects[boxTile]; var c=(Chest)seat.Objects[boxTile]; var p=(CrabPot)seat.Objects[potTile];
            Screen(host);
            BaitChest Pick()=>BaitChest.Select(3,4,2);
            h.fridge.Value=true; Assert(Pick()==null,"fridge"); h.fridge.Value=false;
            h.SpecialChestType=Chest.SpecialChestTypes.JunimoChest; Assert(Pick()==null,"special");
            h.SpecialChestType=Chest.SpecialChestTypes.None;
            Game1.player.TilePoint=new Vector2(6,6); Assert(Pick()==null,"far selection");
            Screen(host); var a=Pick(); Assert(a.BoundTo(3,4) && !a.BoundTo(4,3),"binding");
            string json=System.Text.Json.JsonSerializer.Serialize(a.Read());
            Assert(json=="{\"map\":\"Beach\",\"x\":3,\"y\":4,\"keep\":2,\"stock\":3,\"available\":1}","read "+json);
            bool live=true; string msg=null;
            void Send(){ msg=null; a.Supply(12,10,()=>live,s=>msg=s); }
            Send(); Assert(msg!=null && h.Gate.Ok==null,"host must not supply");
            Screen(seat); Assert(Pick()==null,"assistant may not bind");
            seat.NameOrUniqueName="Farm"; Send(); seat.NameOrUniqueName="Beach";
            Assert(msg!=null && c.Gate.Ok==null,"different map");
            Send(); a.Revoke(); c.Gate.Resolve(); Assert(msg!=null && c.Items[3]!=null && !c.Gate.Held,"revoked");
            Screen(host); a=Pick(); Screen(seat);
            c.Gate.Held=true; Send(); Assert(msg!=null && c.Gate.Held,"foreign lock"); c.Gate.Held=false;
            Send(); c.Gate.Resolve(false); Assert(msg!=null && c.Gate.Releases==1,"denied");
            Send(); live=false; c.Gate.Resolve(); live=true;
            Assert(msg!=null && !c.Gate.Held && c.Items[3]!=null,"cancel inside lock");
            Send(); h.Items[3]=null; c.Gate.Resolve(); h.Items[3]=new StardewValley.Object();
            Assert(msg!=null && c.Items[3]!=null,"host stock changed");
            Send(); a.Keep=3; c.Gate.Resolve(); a.Keep=2;
            Assert(msg!=null && c.Items[3]!=null,"new reserve");
            Send(); seat.Objects[boxTile]=new Chest{Location=seat}; c.Gate.Resolve(); seat.Objects[boxTile]=c;
            Assert(msg!=null && c.Items[3]!=null,"replaced local box");
            Send(); host.Objects[boxTile]=new Chest{Location=host}; c.Gate.Resolve();
            Assert(msg!=null && c.Items[3]!=null && a.Read()==null,"replaced host box"); host.Objects[boxTile]=h;
            Send(); p.owner.Value=3; c.Gate.Resolve(); p.owner.Value=0;
            Assert(msg!=null && c.Items[3]!=null,"owner changed");
            Send(); seat.Objects[potTile]=new CrabPot{Location=seat}; c.Gate.Resolve(); seat.Objects[potTile]=p;
            Assert(msg!=null && c.Items[3]!=null,"replaced pot");
            Send(); p.heldObject.Value=new StardewValley.Object(); c.Gate.Resolve(); p.heldObject.Value=null;
            Assert(msg!=null && c.Items[3]!=null,"catch inside");
            Send(); p.bait.Value=new StardewValley.Object(); c.Gate.Resolve(); p.bait.Value=null;
            Assert(msg!=null && c.Items[3]!=null,"another player baited first");
            Send(); Game1.player.TilePoint=new Vector2(3,4); c.Gate.Resolve(); Screen(seat);
            Assert(msg!=null && c.Items[3]!=null,"out of range");
            Send(); p.Refuse=true; c.Gate.Resolve(); p.Refuse=false;
            Assert(msg!=null && c.Items[3]!=null,"refused bait");
            Send(); p.NoEffect=true; c.Gate.Resolve(); p.NoEffect=false;
            Assert(msg!=null && c.Items[3]!=null,"native claimed success but no bait");
            Send(); p.Throw=true;
            try{c.Gate.Resolve(); throw new Exception("swallowed error");}
            catch(InvalidOperationException e)when(e.Message=="drop error"){}
            p.Throw=false; Assert(!c.Gate.Held && c.Items[3]!=null,"lock after error");
            Send(); Assert(msg==null,"deferred");
            Screen(other); Send(); Assert(msg!=null && ((Chest)other.Objects[boxTile]).Gate.Ok==null,"second seat");
            Screen(seat); c.Gate.Resolve();
            Assert(msg.Contains("2") && !c.Gate.Held && c.Items[3]==null && c.Items[4].Stack==2 &&
                c.Items[0].Stack==5 && c.Items[1].Stack==6 && p.bait.Value?.Quality==0,"exact bait, no other stock");
            Screen(other); Send(); var c3=(Chest)other.Objects[boxTile];
            if(c3.Gate.Ok!=null)c3.Gate.Resolve();
            Assert(msg!=null && c3.Items[3]!=null,"unconfirmed stock cannot be spent twice");
            h.Items[3]=c3.Items[3]=null; Screen(host); a.Read(); Screen(other); Send();
            if(c3.Gate.Ok!=null)c3.Gate.Resolve();
            Assert(msg!=null && c3.Items[4].Stack==2,"reserve");
            a.Keep=1; Send(); c3.Gate.Resolve();
            Assert(msg!=null && c3.Items[4].Stack==1 && !c3.Gate.Held,"adjusted reserve");
            Seats.Configure(new System.Collections.Generic.Dictionary<string,string>{{"p4","青禾"}});
            host=MakeMap(); seat=MakeMap(); Screen(host); a=Pick(); Screen(seat);
            c=(Chest)seat.Objects[boxTile];
            Send(); Assert(msg!=null && c.Gate.Ok==null,"disabled P2 cannot use chest");
            Game1.player.Name="青禾"; Send(); Assert(c.Gate.Ok!=null,"P4 may request lock");
            Game1.player.Name="Gemini"; c.Gate.Resolve();
            Assert(c.Items[3]!=null && !c.Gate.Held,"recheck authorization under lock");
            Game1.player.Name="青禾"; Send(); c.Gate.Resolve();
            Assert(c.Items[3]==null && c.Items[4].Stack==2 && !c.Gate.Held,"P4 spent one bait");
        }
    }
}
'@
Add-Type -TypeDefinition ($source.Replace('namespace StardewBridge;', 'namespace StardewBridge {') + "`n}`n" +
    "namespace StardewBridge {`n" + $seats.Replace('namespace StardewBridge;', '') + "`n}`n" + $fixture)
[StardewBridge.ChestCases]::Run()
Write-Output 'BaitChest offline authorization, concurrency, reserve and native call tests passed.'
