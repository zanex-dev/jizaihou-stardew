param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$path = Join-Path $PSScriptRoot 'CommunityNeeds.cs'
$source = [IO.File]::ReadAllText($path)
$refs = foreach ($name in 'System.Private.CoreLib','mscorlib','netstandard','System.Runtime','System.Collections',
    'System.ObjectModel','System.Text.Json','System.Memory','MonoGame.Framework','Stardew Valley','StardewValley.GameData',
    'xTile','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces','System.Xml.ReaderWriter','System.Private.Xml'){
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$src = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($source)
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$real = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('CommunityCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($src),[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$result = $real.Emit([IO.Stream]::Null)
if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
# 产品为避免初始化进度而读取私有字段，另查实装版本是否仍有同名同型的只读来源。
foreach ($name in 'MonoGame.Framework','StardewValley.GameData','xTile','Stardew Valley') {
    $assembly = [Reflection.Assembly]::LoadFrom((Join-Path $Game "$name.dll"))
}
$world = $assembly.GetType('StardewValley.Network.NetWorldState')
$field = $world.GetField('netBundleData',[Reflection.BindingFlags]'Instance, NonPublic')
if (!$field -or $field.FieldType.ToString() -cne 'StardewValley.Network.NetStringDictionary`2[System.String,Netcode.NetString]') {
    throw 'Cannot read the installed game bundle definitions without initializing them.'
}
Write-Output 'CommunityNeeds compiled against the installed game.'

# 不载入游戏或任何存档。下列桩只允许读进度、读现存条目和判断区域可见性。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Network;
using Netcode;

namespace StardewModdingAPI {
    public static class Context { public static bool IsMainPlayer=true, IsWorldReady=true; }
}
namespace Netcode { public class NetString {} }
namespace StardewValley.Network {
    public class NetStringDictionary<T,U> : Dictionary<string,T> {
        public int Length=>Count;
    }
    public class NetWorldState {
        private NetStringDictionary<string,NetString> netBundleData=new();
        public Dictionary<string,string> BundleData=>throw new Exception("must not initialize bundle data");
        public Dictionary<int,bool[]> Bundles {get;} = new();
        public void Set(string key,string data,bool[] state) {
            netBundleData[key]=data;
            if(int.TryParse(key.Split('/')[1],out int id)) Bundles[id]=state;
        }
    }
}
namespace StardewValley {
    public class Farmer {
        public HashSet<string> mailReceived=new();
        public bool Complete;
        public bool hasCompletedCommunityCenter()=>Complete;
        public bool hasOrWillReceiveMail(string id)=>mailReceived.Contains(id);
    }
    public class World { public NetWorldState Value=new(); }
    public static class Game1 {
        public static Farmer MasterPlayer=new(),player=MasterPlayer;
        public static World netWorldState=new();
        public static CommunityCenter center=new();
        public static Dictionary<string,string> objectData=new();
        public static object getLocationFromName(string id)=>id=="CommunityCenter" ? center : null;
    }
}
namespace StardewValley.Locations {
    public class CommunityCenter {
        public bool[] areasComplete=new bool[6];
        public HashSet<int> visible=new(){1};
        public bool shouldNoteAppearInArea(int n)=>visible.Contains(n);
        public bool areAllAreasComplete()=>Array.TrueForAll(areasComplete,v=>v);
        public static string getAreaNameFromNumber(int n)=>new[]{"Pantry","Crafts Room","Fish Tank","Boiler Room","Vault","Bulletin Board"}[n];
    }
}
namespace StardewValley.Menus {
    public class Bundle {public const int IngredientsIndex=2,ColorIndex=3,NumberOfSlotsIndex=4;}
}
namespace StardewBridge {
    public static class CommunityChecks {
        static int checks;
        static void Check(bool ok,string title){if(!ok)throw new Exception(title);checks++;}
        static JsonElement Read()=>JsonSerializer.SerializeToElement(CommunityNeeds.Read());
        static JsonElement State(string state,string reason=null) {
            var result=Read();
            Check(result.GetProperty("state").GetString()==state,"expected "+state+", got "+result);
            if(state!="ready") Check(result.GetProperty("needs").GetArrayLength()==0,"hidden materials");
            if(reason!=null) Check(result.GetProperty("reason").GetString()==reason,reason);
            return result;
        }
        public static int Run(Dictionary<string,string> real) {
            var host=Game1.MasterPlayer;
            var mail=host.mailReceived;
            Context.IsWorldReady=false;State("unknown");Context.IsWorldReady=true;
            Context.IsMainPlayer=false;State("unknown");Context.IsMainPlayer=true;
            Game1.player=new();State("unknown");Game1.player=host;
            State("closed","door");
            mail.Add("ccDoorUnlock");State("closed","unread");
            mail.Add("canReadJunimoText");State("unknown");
            host.Complete=true;State("complete");
            mail.Add("JojaMember");State("joja");mail.Remove("JojaMember");host.Complete=false;
            var world=Game1.netWorldState.Value;
            var center=Game1.center;
            foreach(var pair in real) {
                var fields=pair.Value.Split('/')[2].Split(' ',StringSplitOptions.RemoveEmptyEntries);
                world.Set(pair.Key,pair.Value,new bool[fields.Length]);
                for(int i=0;i<fields.Length;i+=3)Game1.objectData[fields[i]]="prototype";
            }
            var crafts=State("ready");
            Check(!crafts.GetProperty("partial").GetBoolean(),"unknown data in unopened rooms stays hidden");
            var needs=crafts.GetProperty("needs");
            Check(needs.GetArrayLength()==28,"only the initial unlocked Crafts Room");
            Check(!crafts.GetProperty("currency").GetBoolean(),"no unrevealed vault");
            int wood=0;
            foreach(var n in needs.EnumerateArray()){
                int b=n.GetProperty("bundle").GetInt32();
                Check(b>=13 && b<=19,"no pantry, vault or missing bundle leak");
                if(b==17 && n.GetProperty("id").GetString()=="(O)388" && n.GetProperty("count").GetInt32()==99)wood++;
            }
            Check(wood==2,"separate repeated ingredients are not collapsed");
            center.visible.Add(0);
            world.Bundles[13][1]=true;
            world.Bundles[3][2]=true;
            world.Bundles[3][8]=true; // 网络数组尾部是填充，不是额外的捐赠。
            var current=State("ready").GetProperty("needs");
            int gold=0;
            foreach(var n in current.EnumerateArray()){
                int b=n.GetProperty("bundle").GetInt32();
                string id=n.GetProperty("id").GetString();
                if (b==3){
                    Check(n.GetProperty("quality").GetInt32()==2 && n.GetProperty("count").GetInt32()==5 &&
                          n.GetProperty("choose").GetInt32()==2 && id!="(O)276","remaining gold choices");
                    gold++;
                }
                if (b==13) Check(id!="(O)18" && n.GetProperty("choose").GetInt32()==3,"donated item suppressed");
            }
            Check(gold==3 && !world.Bundles[3][1],"read only, optional count");
            world.Bundles[3][1]=world.Bundles[3][3]=true;
            foreach(var n in Read().GetProperty("needs").EnumerateArray())
                if(n.GetProperty("bundle").GetInt32()==3)throw new Exception("complete optional bundle");
            Check(needs.GetArrayLength()==28,"previous snapshot immutable");
            center.areasComplete[1]=true;
            foreach(var n in Read().GetProperty("needs").EnumerateArray())
                if(n.GetProperty("bundle").GetInt32()>=6)throw new Exception("closed area");
            center.visible.Add(4);
            var withVault=State("ready");
            Check(withVault.GetProperty("currency").GetBoolean() && !withVault.GetProperty("partial").GetBoolean() &&
                  !withVault.ToString().Contains("(O)-1"),"original cash requests are recognized, never stock");
            for(int i=23;i<=26;i++)world.Bundles[i][0]=true;
            Check(!Read().GetProperty("currency").GetBoolean(),"paid vault needs no currency");
            world.Set("Vault/23","Edited//-1 2500 1/4",new bool[3]);
            var edited=Read();
            Check(edited.GetProperty("partial").GetBoolean() && !edited.GetProperty("currency").GetBoolean(),
                  "nonstandard negative ID is not a known currency quote");
            Array.Fill(center.areasComplete,true);State("complete");
            Game1.center=center=new();Game1.netWorldState.Value=world=new();
            world.Set("Crafts Room/12","Example//(O)24 3 1 Powdermelon 4 4 -6 5 0 X 1 0 388 1 3/0/2",new bool[15]);
            Game1.objectData["Powdermelon"]="prototype";
            var mixed=State("ready");
            var rows=mixed.GetProperty("needs");
            Check(mixed.GetProperty("partial").GetBoolean() && rows.GetArrayLength()==2,"unknown category, quality and ID omitted");
            Check(rows[0].GetProperty("id").GetString()=="(O)24" && rows[0].GetProperty("quality").GetInt32()==1 &&
                  rows[1].GetProperty("id").GetString()=="(O)Powdermelon" && rows[1].GetProperty("quality").GetInt32()==4,"qualified id and named item");
            foreach(string id in new[]{"Carrot","SummerSquash","Broccoli","Moss","PrizeTicket","MysteryBox"}) {
                Game1.objectData[id]="prototype";
                world.Set("Crafts Room/12","Example//"+id+" 1 0/0",new bool[3]);
                var named=Read();
                Check(!named.GetProperty("partial").GetBoolean() &&
                      named.GetProperty("needs")[0].GetProperty("id").GetString()=="(O)"+id,"named vanilla item "+id);
            }
            world.Set("Crafts Room/12","Example//24 1/0",new bool[3]);State("unknown");
            world.Set("Crafts Room/12","Example//24 1 0/0/2",new bool[3]);State("unknown");
            world.Set("Crafts Room/12","Example//24 1 0/0",Array.Empty<bool>());State("unknown");
            world.Set("Crafts Room/12","Example//24 1 0/0",new bool[3]);
            world.Set("Crafts Room/13","Broken",new bool[3]);
            Check(State("ready").GetProperty("partial").GetBoolean(),"one broken entry leaves verified needs");
            world.Set("Pantry/12","Duplicate//24 1 0/0",new bool[3]);
            center.visible.Add(0);State("unknown");
            Game1.center=null;State("unknown");
            Check(mail.Count==2,"no mail changes");
            return checks;
        }
    }
}
'@
$cases = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('CommunityOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($src,$cases),[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..7],$opts)
$buffer = [IO.MemoryStream]::new()
$result = $build.Emit($buffer)
if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }

# 对照本机游戏内置的普通收集包数据，不读取存档。
$xnb = [IO.File]::ReadAllBytes((Join-Path $Game 'Content\Data\Bundles.xnb'))
$stream = [IO.MemoryStream]::new($xnb)
$stream.Position = 14
$size = [BitConverter]::ToInt32($xnb,10)
$type = [Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll')).GetType('MonoGame.Framework.Utilities.LzxDecoderStream')
$lzx = [Activator]::CreateInstance($type,[object[]]@($stream,$size,[int]($xnb.Length-14)))
$reader = [IO.BinaryReader]::new($lzx)
$data = [Collections.Generic.Dictionary[string,string]]::new()
try {
    $readers = $reader.Read7BitEncodedInt()
    for ($i=0; $i -lt $readers; $i++) { [void]$reader.ReadString(); [void]$reader.ReadInt32() }
    [void]$reader.Read7BitEncodedInt()
    [void]$reader.Read7BitEncodedInt()
    $count = $reader.ReadInt32()
    for ($i=0; $i -lt $count; $i++) {
        [void]$reader.Read7BitEncodedInt()
        $key = $reader.ReadString()
        [void]$reader.Read7BitEncodedInt()
        $data.Add($key,$reader.ReadString())
    }
} finally {
    $reader.Dispose()
    $stream.Dispose()
}
$checks = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.CommunityChecks')
Write-Output "$($checks::Run($data)) community checks passed with $($data.Count) original definitions."
