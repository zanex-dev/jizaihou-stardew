param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$file = Join-Path $PSScriptRoot 'Shipping.cs'
if (!(Test-Path -LiteralPath $file)) { throw 'Missing Shipping.cs' }
$source = [IO.File]::ReadAllText($file)
$script:checks = 0
function Assert-Shipping([bool]$ok, [string]$title) {
    if (!$ok) { throw $title }
    $script:checks++
}

# 路径探索只能读取地图，送货只能点击本席刚开启、仍属于该出货箱的原版菜单。
foreach ($guard in 'Booths.HoldMove(', 'Booths.CanMoveInput(', 'Booths.OpenBin(', 'skipCollisionEffects:true',
    'TouchAction', 'map.warps', 'isUnderConstruction(', 'typeof(ShippingBin)', 'GetChildMenu()',
    'GetParentMenu()', 'readyToClose()', 'GetInvocationList()', 'Utility.highlightShippableObjects',
    'Game1.oldKBState', 'getInventoryPositionOfClick(', 'menu.receiveRightClick(', 'menu.receiveLeftClick(',
    'Depot.Stamp(', 'Depot.Safe(', 'lastItemShipped', 'getShippingBin(', 'ship.walk', 'ship.send',
    '已开始走向出货箱', '已到出货箱旁', '无路到出货箱', '已核实出货 ×') {
    Assert-Shipping ($source.Contains($guard)) "Missing guard $guard"
}
Assert-Shipping ($source -notmatch 'new\s+ItemGrabMenu|\.shipItem\(|\.removeItemFromInventory\(|\.addItemToInventory|\.ConsumeStack\(|\.warpFarmer|\.setTileLocation|\.Position\s*=(?!=)|\.Stack\s*(?:[-+]=|=(?!=)|\+\+|--)|\.Items\s*\[[^]]+\]\s*=(?!=)') 'Direct transfer, menu fabrication or movement'
Assert-Shipping (([regex]::Matches($source,'menu\.receive(?:Left|Right)Click\(')).Count -eq 2) 'Unexpected click count'
Assert-Shipping (([regex]::Matches($source,'Booths\.OpenBin\(')).Count -eq 1) 'Never reopen or retry'

# 对真实游戏类编译，输入桥只提供签名。无需启动游戏或写入生产 DLL。
$fixture = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Buildings;
using Stock=StardewValley.Object;

namespace StardewBridge;
internal static class Booths {
    public static bool CanMoveInput(bool allowFade = false) => throw new Exception("no live input");
    public static bool HoldMove(int direction) => throw new Exception("no live movement");
    public static bool OpenBin(ShippingBin bin,Vector2 tile) => throw new Exception("no live bin");
}
public static class ShippingChecks {
    private static int checks;
    private static void Check(bool condition, string title) {
        if (!condition) throw new Exception(title);
        checks++;
    }
    public static int Run() {
        foreach (int id in new[]{24,192,264,256,258,260,278,272,280,282}) {
            var item = new Stock { ItemId=id.ToString(), Stack=4 };
            Check(Shipping.Produce(item),"fresh produce "+id);
            item.Quality=1; Check(!Shipping.Produce(item),"never premium "+id);
            item.Quality=0; item.questItem.Value=true;
            Check(!Shipping.Produce(item),"quest item "+id);
        }
        foreach (int id in new[]{472,591,597,74,454,388})
            Check(!Shipping.Produce(new Stock{ItemId=id.ToString(),Stack=4}),"other item "+id);
        Check(!Shipping.Produce(null),"no empty slot");
        Stock Parsnip(int count) => new Stock {ItemId="24",Stack=count};
        var source=Parsnip(4);
        var whole=new Shipping.Shipment("(O)24",3,Depot.Stamp(source),4,4);
        var sold=new List<Item>{ Parsnip(1), source };
        Check(whole.Verified(source,null,source,sold,1),"whole original stack arrived");
        Check(!whole.Verified(source,source,source,sold,1),"unchanged slot");
        Check(!whole.Verified(source,null,sold[0],sold,1),"stale last shipped");
        Check(!whole.Verified(source,null,source,sold,0),"other simultaneous shipment");
        var substitute=Parsnip(4);
        sold[1]=substitute;
        Check(!whole.Verified(source,null,substitute,sold,1),"same count different whole stack");
        Check(!whole.Verified(substitute,null,substitute,sold,1),"same id but stale stamp");
        var one=whole with {quantity=1};
        var single=Parsnip(1);
        sold[1]=single;
        Check(!one.Verified(source,source,single,sold,1),"undebited right click");
        source.Stack=3;
        Check(one.Verified(source,source,single,sold,1),"single click leaves original stack");
        Check(!one.Verified(source,Parsnip(3),single,sold,1),"replaced remainder");
        single.Quality=1;
        Check(!one.Verified(source,source,single,sold,1),"wrong quality");
        source.Quality=2;single.Quality=2;
        Check(!one.Verified(source,source,single,sold,1),"cannot change quality after approval");
        Check((one with {quality=2}).Verified(source,source,single,sold,1),"explicit gold quality");
        single.questItem.Value=true;
        Check(!(one with {quality=2}).Verified(source,source,single,sold,1),"quest items remain protected");
        single.questItem.Value=false;source.Quality=0;
        single.Quality=0; single.Stack=2; source.Stack=2;
        Check(!one.Verified(source,source,single,sold,1),"Shift took half, not one");
        Check(!(one with { quantity=2 }).Verified(source,source,single,sold,1),"never authorize arbitrary quantities");
        var begin = new Point(1,1);
        bool Map(Point p) => p.X>=0 && p.X<=6 && p.Y>=0 && p.Y<=5;
        var goals = new HashSet<Point>{new(5,1),new(1,4)};
        var result = Shipping.Path(begin,goals,Map);
        Check(result.Count==3 && result.Pop()==new Point(1,2),"nearest of several bins");
        Check(result.Pop()==new Point(1,3)&&result.Pop()==new Point(1,4),"ordered four-way path");
        goals.Remove(new Point(1,4));
        result = Shipping.Path(begin,goals,p=>Map(p) && (p.X!=3 || p.Y==4));
        Check(result.Count==10,"walk around wall via gap");
        Point current=begin;
        foreach(var step in result){
            Check(Math.Abs(step.X-current.X)+Math.Abs(step.Y-current.Y)==1,"no diagonals");
            current=step;
        }
        Check(current==new Point(5,1),"end next to actual bin");
        Check(Shipping.Path(begin,goals,p=>Map(p)&&p.X!=3)==null,"no static route");
        Check(Shipping.Path(begin,goals,p=>Map(p)&&!goals.Contains(p))==null,"occupied landing");
        Check(Shipping.Path(begin,new(){begin},Map).Count==0,"already arrived");
        Check(Shipping.Path(begin,new(),Map)==null,"no bin");
        int scans=0;
        Check(Shipping.Path(begin,new(){new(10000,0)},p=>++scans>0)==null && scans<=12004,"bounded search");
        var instance = new Shipping();
        Check(!instance.Busy && instance.Tick()==null,"no movement without confirmation");
        instance.Stop();
        Check(!instance.Busy,"idle stop");
        return checks;
    }
}
'@
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections',
    'System.ObjectModel','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile'){
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$trees = foreach ($code in $source, $fixture, ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Seats.cs'))),
                  ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Depot.cs')))) {
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code)
}
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('ShippingCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$buffer = [IO.MemoryStream]::new()
$result = $build.Emit($buffer)
if (!$result.Success){ throw ($result.Diagnostics -join [Environment]::NewLine) }
foreach ($name in 'MonoGame.Framework','StardewValley.GameData','xTile','Stardew Valley','StardewModdingAPI'){
    [void][Reflection.Assembly]::LoadFrom((Join-Path $Game "$name.dll"))
}
$cases=[Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.ShippingChecks')
Write-Output "$($script:checks + $cases::Run()) shipping checks passed with installed game classes."
