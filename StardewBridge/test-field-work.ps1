param([string]$Game)
$ErrorActionPreference = 'Stop'
# 离线替身只开放实际读数和原版交互入口。站位与同席去重另由 T07、T02 覆盖。
$cases = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Tools;
using StardewValley.GameData.Crops;
using StardewValley.TerrainFeatures;
namespace Microsoft.Xna.Framework
{
    public readonly record struct Point(int X,int Y);
    public readonly record struct Vector2(float X,float Y);
}
namespace StardewModdingAPI
{
    static class Context { public static int ScreenId=1; public static bool IsWorldReady=true, IsPlayerFree=true; }
}
namespace StardewValley.GameData.Crops { enum HarvestMethod { Grab, Scythe } }
namespace StardewValley.Tools
{
    class WateringCan:Tool
    {
        public int WaterLeft=3;
        public bool IsBottomless;
        public Farmer User;
        public Farmer getLastFarmerToUse()=>User;
    }
}
namespace StardewValley.TerrainFeatures
{
    class HoeDirt
    {
        public Crop crop=new();
        public bool Wet, Ready=true, Regrow, NoGain;
        public int Picks;
        public bool isWatered()=>Wet;
        public bool needsWatering()=>crop!=null;
        public bool readyForHarvest()=>Ready && crop!=null;
        public bool performUseAction(Vector2 tile)
        {
            Picks++;
            if(!NoGain) Game1.player.Items[0].Stack+=2;
            if(!Regrow) crop=null;
            Ready=false;
            return !Regrow;
        }
    }
}
namespace StardewValley
{
    class Net<T> { public T Value; }
    class Crop
    {
        public Net<bool> dead=new(), forageCrop=new();
        public Net<string> indexOfHarvest=new() {Value="258"};
        public bool isWildSeedCrop()=>false;
        public HarvestMethod GetHarvestMethod()=>HarvestMethod.Grab;
    }
    static class ItemRegistry { public static string QualifyItemId(string id)=>"(O)"+id; }
    class Item { public string QualifiedItemId="(O)258"; public int Stack=1; }
    class Tool:Item { public bool isScythe()=>this is not WateringCan; }
    class Farmer
    {
        public long UniqueMultiplayerID;
        public Farm currentLocation;
        public Point TilePoint=new(2,7);
        public List<Item> Items=new(){new Item(),new WateringCan()};
        public int CurrentToolIndex, Calls, Space=1;
        public Tool CurrentTool=>Items[CurrentToolIndex] as Tool;
        public float Stamina=30;
        public Net<int> toolPower=new();
        public bool UsingTool, CanMove=true;
        public int freeSpotsInInventory()=>Space;
        public bool isMoving()=>false;
        public Vector2 lastClick;
        public void faceDirection(int dir) {}
        public Vector2 GetToolLocation()=>lastClick;
        public void BeginUsingTool() { Calls++; UsingTool=true; ((WateringCan)CurrentTool).User=this; }
    }
    [Flags] enum CollisionMask { Objects=1, Buildings=2, Furniture=4, Farmers=8, Characters=16, LocationSpecific=32 }
    class Farm
    {
        public string NameOrUniqueName="Farm";
        public Dictionary<Vector2,object> terrainFeatures=new();
        public bool Busy, Refill;
        public bool isTileOnMap(int x,int y)=>true;
        public bool IsTileOccupiedBy(Vector2 tile, CollisionMask mask, CollisionMask ignorePassables=0, bool useFarmerTile=false)=>Busy;
        public bool CanRefillWateringCanOnTile(int x,int y)=>Refill;
    }
    class Game1
    {
        public static Farm currentLocation;
        public static Farm getFarm()=>currentLocation;
        public static Farmer player;
        public static int timeOfDay=900;
        public static Game1 Date=new();
        public int TotalDays;
    }
}
namespace StardewBridge
{
    class SeatBinding { public int Screen=1; public bool Owns(int s,long f)=>Screen==s && Game1.player.UniqueMultiplayerID==f; }
    class SeatWalk
    {
        public SeatWalk(SeatBinding b,JobLedger l,JobRequest j,long sample,long deadline,int reach,Func<int,int,bool> reserved) {}
        public (int X,int Y)? NextTile=>null;
        public string Tick(long sample,long now)=>"completed";
        public string Reason=>"arrived";
        public void ReleaseFrame() {}
        public void Stop() {}
    }
    static class Booths { public static bool CanMoveInput()=>true; }
    static class FarmRoutine
    {
        public const string Token="1234567890abcdef1234567890abcdef";
        public static Crop Seen;
        public static string KnownPlant(Crop plant)=>plant!=null && plant==Seen ? Token : null;
    }
    public static class FieldChecks
    {
        private static int checks;
        private static void Check(bool ok,string name)
        {
            if(!ok) throw new Exception(name);
            checks++;
        }
        public static int Run()
        {
            var owner=new SeatBinding();
            var plot=new[]{3,7,6,7};
            Farmer me=null;
            HoeDirt soil=null;
            FieldWork work=null;
            JobRequest cmd=null;
            JobLedger ledger=null;
            void Start(string op="water",string seat="p2",bool relay=false,int[] bounds=null)
            {
                soil=new HoeDirt();
                FarmRoutine.Seen=soil.crop;
                var map=Game1.currentLocation=new Farm();
                map.terrainFeatures[new Vector2(3,7)]=soil;
                me=Game1.player=new Farmer{currentLocation=map,UniqueMultiplayerID=seat=="p2"?202:303};
                ledger=new JobLedger("farm","today",0,seat);
                cmd=new(1,"job","farm","today",0,"round",seat,me.UniqueMultiplayerID.ToString(),0,1,
                    seat+"-1","grant",7000,op,new JobArgs("p2","Farm",new[]{3,7}));
                ledger.Receive(cmd,0);
                ledger.TryStart(cmd);
                work=new FieldWork(owner,ledger,cmd,1,10000,bounds??plot,relay);
            }
            JobReceipt Finish() {
                var receipt=ledger.Finish(cmd,work.Status,work.Reason,work.Outcome,work.Evidence);
                if(receipt.done.Length==0) Check(!receipt.evidence.TryGetProperty("plant",out _),"no identity without confirmed effect");
                return receipt;
            }
            void Act() { work.Tick(2,20); work.Tick(3,40); }
            Start();
            work.Tick(2,20);
            soil.Wet=true;
            work.Tick(3,40);
            Check(Finish().skipped.Length==1 && me.Calls==0,"already wet before tool");
            Start(); Act(); work.ReleaseFrame(); soil.Wet=true; work.Tick(4,60);
            Check(Finish().unknown.Length==1 && me.Calls==1,"wet later without attribution");
            Start(); Act(); ((WateringCan)me.CurrentTool).WaterLeft--; work.ReleaseFrame();
            work.Tick(4,60); soil.Wet=true; work.ReleaseFrame();
            Check(Finish().unknown.Length==1,"spent water earlier cannot confirm another frame");
            Start(); Act(); me.Items[1]=new WateringCan(); soil.Wet=true; work.ReleaseFrame();
            Check(Finish().unknown.Length==1 && me.Calls==1,"same slot replacement cannot prove effect");
            foreach(bool bottomless in new[]{false,true})
            {
                Start();
                var can=(WateringCan)me.Items[1];
                can.IsBottomless=bottomless;
                Act();
                Check(me.Calls==1 && me.CurrentToolIndex==1,"typed slot");
                if(!bottomless) can.WaterLeft--;
                me.Stamina-=2;
                soil.Wet=true;
                work.ReleaseFrame();
                me.UsingTool=false;
                work.Tick(4,60);
                work.Stop();
                var receipt=Finish();
                Check(receipt.done.Length==1 && me.Calls==1,"verified water, preserved after stop");
                Check(receipt.evidence.GetProperty("plant").GetString()==FarmRoutine.Token,"water identifies the host-observed crop");
            }
            Start(); Act(); work.Stop(); work.Tick(4,60);
            Check(Finish().unknown.Length==1 && me.Calls==1,"cancel in progress");
            Start(); me.Stamina=3; Act(); Check(Finish().remaining.Length==1 && me.Calls==0,"reserve stamina");
            Start(); ((WateringCan)me.Items[1]).WaterLeft=0; Act(); Check(Finish().remaining.Length==1 && me.Calls==0,"empty can");
            Start(); me.Items.RemoveAt(1); Act(); Check(me.Calls==0 && Finish().remaining.Length==1,"missing tool");
            Start(); me.toolPower.Value=1; Act(); Check(me.Calls==0 && work.Status=="blocked","charged tool");
            Start(); Game1.currentLocation.Refill=true; Act(); Check(me.Calls==0 && work.Status=="blocked","not a refill");
            Start(); me.TilePoint=new Point(1,7); Act(); Check(me.Calls==0 && work.Status!="running","wrong stance");
            Start(); Game1.currentLocation.Busy=true; Act(); Check(me.Calls==0 && work.Status=="blocked","occupied");
            Start(bounds:new[]{4,7,6,7}); Act(); Check(me.Calls==0 && work.Status=="blocked","outside owner plot");
            Start(seat:"p3"); Act(); Check(me.Calls==0 && work.Status=="blocked","unauthorized relay");
            Start(seat:"p3",relay:true); Act(); Check(me.Calls==1,"approved relay"); work.Stop();
            Start("harvest"); soil.crop=null; Act(); Check(Finish().skipped.Length==1 && soil.Picks==0,"empty dirt");
            Start("harvest"); soil.Ready=false; Act(); Check(Finish().skipped.Length==1 && soil.Picks==0,"not ready");
            Start("harvest"); me.Space=0; Act(); Check(Finish().remaining.Length==1 && soil.Picks==0,"bag full");
            Start("harvest"); me.Items[0]=new Tool(); Act(); Check(soil.Picks==0 && work.Status=="blocked","no area swing");
            Start("harvest"); soil.NoGain=true; Act(); Check(Finish().unknown.Length==1 && soil.Picks==1,"missing item delta");
            foreach(bool regrow in new[]{false,true})
            {
                Start("harvest"); soil.Regrow=regrow; Act();
                var receipt=Finish();
                Check(receipt.done.Length==1 && receipt.evidence.GetProperty("itemDelta").GetInt32()==2 &&
                    (soil.crop!=null)==regrow && soil.Picks==1,"harvest including regrowth and merging");
                Check(regrow ? !receipt.evidence.TryGetProperty("plant",out _) :
                    receipt.evidence.GetProperty("plant").GetString()==FarmRoutine.Token,"only complete removal identifies harvest");
            }
            Start("harvest"); FarmRoutine.Seen=new Crop(); Act();
            var copy=Finish();
            Check(copy.done.Length==1 && !copy.evidence.TryGetProperty("plant",out _),
                "a separate local copy cannot impersonate the host crop");
            Start(); work.Tick(2,20); var first=work;
            Start(seat:"p3",relay:true); Act();
            Check(work.Status=="blocked" && me.Calls==0,"two seats cannot work same tile");
            first.Stop();
            Start(); work.Tick(2,20); var second=work; first.Stop();
            Start(seat:"p3",relay:true); Act();
            Check(work.Status=="blocked" && me.Calls==0,"stale stop cannot release another reservation");
            second.Stop();
            return checks;
        }
    }
}
'@
$files = 'IJobAction.cs','JobLedger.cs','FieldWork.cs'
$refs = 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory'
function Test-FieldCompilation([string]$Root,[string]$Fixture,[IO.Stream]$Stream) {
    $references = foreach ($name in $refs) {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Root "$name.dll"))
    }
    $trees = foreach ($file in $files) {
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText((Join-Path $PSScriptRoot $file)))
    }
    $trees += [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($Fixture)
    $opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('FieldWorkChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$references,$opts)
    $result = $build.Emit($Stream)
    if (!$result.Success) { throw (($result.Diagnostics | Where-Object Severity -eq 'Error') -join [Environment]::NewLine) }
}
$buffer = [IO.MemoryStream]::new()
Test-FieldCompilation $PSHOME $cases $buffer
$type = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.FieldChecks')
Write-Output "$($type::Run()) field checks passed in simulated frames."
if ($Game) {
    $files += 'SeatBinding.cs','SeatWalk.cs','RouteSearch.cs','FarmRoutine.cs','Budget.cs','Seats.cs','CommunityNeeds.cs','Depot.cs'
    $refs += 'System.Xml.ReaderWriter','System.Private.Xml','xTile','MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'
    $inputSignatures = @'
namespace StardewBridge;
static class Booths
{
    public static bool CanMoveInput(bool allowFade=false) => throw new System.NotSupportedException();
    public static bool HoldMove(int direction) => throw new System.NotSupportedException();
    public static void ReleaseFrame() => throw new System.NotSupportedException();
}
'@
    Test-FieldCompilation $Game $inputSignatures ([IO.Stream]::Null)
    Write-Output 'FieldWork and SeatWalk compiled against game and SMAPI assemblies.'
}
