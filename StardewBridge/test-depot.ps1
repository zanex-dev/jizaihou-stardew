param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
# 真实 NetFields 和对象实例，只在内存构造测试样品。箱子、地图和出行的联动见 test-festivals.ps1。
$fixture = @'
using System;
using System.Text.Json;
using StardewValley;
using Stock=StardewValley.Object;

namespace StardewBridge;
public static class DepotChecks
{
    private static int checks;
    private static void Check(bool condition, string title)
    {
        if(!condition) throw new Exception(title);
        checks++;
    }
    private sealed class Custom : Stock {}
    private static Stock Sample(string id="196") => new Stock { ItemId=id, Stack=5 };
    private static JsonElement Read(Item sample,int? limit=null) =>
        JsonSerializer.SerializeToElement(Depot.Supply(sample,2,limit));

    public static int Run()
    {
        foreach (var id in new[]{"196","403","390","388","771","92","382","378","380","766","767","684"})
            Check(Depot.Safe(Sample(id)), "normal supply "+id);
        var staircase=Sample("71");
        staircase.bigCraftable.Value=true;
        Check(Depot.Safe(staircase) && staircase.QualifiedItemId=="(BC)71","ordinary staircase");
        var machine=Sample("130");
        machine.bigCraftable.Value=true;
        Check(!Depot.Safe(machine),"other big craftables excluded");
        Check(!Depot.Safe(new Custom{ItemId="196",Stack=5}),"subclass");
        Check(!Depot.Safe(Sample("example.mod.food")),"custom object ID");
        Check(!Depot.Safe(null),"empty slot");
        var food=Sample();
        var original=Read(food);
        string stamp=original.GetProperty("stamp").GetString();
        Check(!string.IsNullOrEmpty(stamp) && original.GetProperty("id").GetString()=="(O)196" &&
            !original.TryGetProperty("limit",out _),"route has an exact identity");
        food.Stack=4;
        var click=Read(food,2);
        Check(click.GetProperty("count").GetInt32()==4 && click.GetProperty("slot").GetInt32()==2 &&
            click.GetProperty("limit").GetInt32()==2 && click.GetProperty("stamp").GetString()==stamp,
            "same object shares identity between route and button");
        var replacement=Sample();replacement.Stack=4;
        Check(Depot.Stamp(replacement)!=stamp,"equal stack is not the same item");
        food.Quality=1; Check(!Depot.Safe(food),"quality"); food.Quality=0;
        food.IsRecipe=true; Check(!Depot.Safe(food),"recipe"); food.IsRecipe=false;
        food.questItem.Value=true; Check(!Depot.Safe(food),"quest object"); food.questItem.Value=false;
        food.questId.Value="7"; Check(!Depot.Safe(food),"quest marker"); food.questId.Value=null;
        food.orderData.Value="QI_COOKING"; Check(!Depot.Safe(food),"special order"); food.orderData.Value=null;
        food.specialItem=true; Check(!Depot.Safe(food),"special item"); food.specialItem=false;
        food.heldObject.Value=Sample("403"); Check(!Depot.Safe(food),"held contents"); food.heldObject.Value=null;
        food.modData["offline/test"]="1"; Check(!Depot.Safe(food),"modded object");
        Check(food.modData["offline/test"]=="1" && food.Stack==4 && Depot.Stamp(food)==stamp,"inspection is read-only");
        return checks;
    }
}
'@
$refs=foreach($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections',
    'System.ObjectModel','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile'){
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$source=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Depot.cs'))
$trees=foreach($code in $source,$fixture){ [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code) }
$opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('DepotCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$buffer=[IO.MemoryStream]::new()
$result=$build.Emit($buffer)
if(!$result.Success){ throw ($result.Diagnostics -join [Environment]::NewLine) }
foreach($name in 'MonoGame.Framework','StardewValley.GameData','xTile','Stardew Valley','StardewModdingAPI'){
    [void][Reflection.Assembly]::LoadFrom((Join-Path $Game "$name.dll"))
}
$cases=[Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.DepotChecks')
Write-Output "$($cases::Run()) depot checks passed with installed item classes."
