param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$trees = foreach ($name in 'Budget.cs','Seats.cs','Construction.cs') {
    $path = Join-Path $PSScriptRoot $name
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
        [IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.ObjectModel','System.Xml.ReaderWriter','System.Private.Xml','System.Text.Json','System.Memory',
    'MonoGame.Framework','xTile','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BuildingCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees, [Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Construction compilation failed' }
Write-Output 'Construction compiled against installed game and SMAPI.'

# 用独立的菜单和货币桩模拟原生分支。升级读旧鼠标样本而忽略传入的点击坐标。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Menus;

namespace Microsoft.Xna.Framework { public record struct Vector2(float X,float Y); }
namespace Microsoft.Xna.Framework.Input {
    public enum ButtonState { Released, Pressed }
    public record struct MouseState(int X,int Y,int ScrollWheelValue,ButtonState LeftButton,
        ButtonState MiddleButton,ButtonState RightButton,ButtonState XButton1,ButtonState XButton2);
}
namespace StardewModdingAPI {
    public interface IModHelper { T ReadConfig<T>(); }
    public static class Context { public static bool IsWorldReady=true, IsMainPlayer=true, IsSplitScreen=true; }
}
namespace StardewValley {
    public class Field<T> { public T Value; public Field(T v){Value=v;} }
    public class Inventory {
        public int Wood=500;
        public int CountId(string id)=>id=="(O)388"?Wood:0;
    }
    public class Farmer {
        public string Name="Gemini";
        public long UniqueMultiplayerID=777;
        public Field<int> daysUntilHouseUpgrade=new(-1);
        public bool IsLocalPlayer=true;
        public int Money=15000;
        public Inventory Items=new();
        public Team team=new();
    }
    public class Team { public Lock buildLock=new(); }
    public class Lock { public bool Busy; public bool IsLocked()=>Busy; }
    public class NPC { public GameLocation currentLocation; }
    public class GameLocation {
        public string NameOrUniqueName="ScienceHouse";
        public List<Building> buildings=new();
        public Building getBuildingAt(Vector2 t)=>buildings.Find(b=>t.X>=b.tileX.Value && t.X<b.tileX.Value+5 &&
            t.Y>=b.tileY.Value && t.Y<b.tileY.Value+3);
    }
    public class Item { public string QualifiedItemId="(O)388",DisplayName="木材"; public int Stack=200; }
    public static class ItemRegistry {
        public static string QualifyItemId(string id)=>id.StartsWith("(")?id:"(O)"+id;
        public static Item GetData(string id)=>new Item();
    }
    public static class GameStateQuery {
        public static bool CheckConditions(string condition, GameLocation location=null, Farmer player=null,Random random=null)
            =>condition!="NO";
    }
    public class PlanData { public string Builder="Robin",BuildCondition; }
    public class Material { public string ItemId="388"; public int Amount=200; }
    public class Skin { public string Id; }
    public static class Game1 {
        public const string builder_robin="Robin";
        public static ulong uniqueIDForThisGame=888;
        public static class Date { public static int TotalDays=10; }
        public static class viewport { public static int X=640,Y=200; }
        public static class options { public static float zoomLevel=1.25f; }
        public static MouseState oldMouseState=new(1,2,3,0,0,0,0,0);
        public static int getOldMouseX(bool ui)=>(int)(oldMouseState.X/options.zoomLevel);
        public static int getOldMouseY(bool ui)=>(int)(oldMouseState.Y/options.zoomLevel);
        public static GameLocation currentLocation=new(), farm=new(){NameOrUniqueName="Farm"};
        public static NPC Robin=new(){currentLocation=currentLocation};
        public static NPC getCharacterFromName(string name)=>Robin;
        public static Farmer player=new();
        public static Farmer MasterPlayer=new(){Name="Host"};
        public static Farmer[] getOnlineFarmers()=>new[]{player};
        public static CarpenterMenu activeClickableMenu;
        public static Building Work;
        public static GameLocation getFarm()=>farm;
        public static bool IsFading()=>false;
        public static bool IsThereABuildingUnderConstruction(string name)=>Work!=null;
        public static Building GetBuildingUnderConstruction(string name)=>Work;
    }
}
namespace StardewValley.Buildings {
    public class Building {
        public Field<Guid> id=new(Guid.NewGuid());
        public Field<string> buildingType=new("Coop"),upgradeName=new(null);
        public Field<int> tileX=new(35),tileY=new(10),daysUntilUpgrade=new(0),daysOfConstructionLeft=new(0);
        public bool isUnderConstruction(bool ignoreUpgrades)=>daysOfConstructionLeft.Value>0 || daysUntilUpgrade.Value>0;
    }
}
namespace StardewValley.Menus {
    public class CarpenterMenu {
        public enum CarpentryAction { None, Upgrade, Demolish }
        public class BlueprintEntry {
            public int Index,BuildCost=10000,BuildDays=2;
            public string Id="Big Coop",UpgradeFrom="Coop",DisplayName="大鸡舍";
            public PlanData Data=new();
            public Skin Skin;
            public List<Material> BuildMaterials=new(){new Material()};
            public bool IsUpgrade=true;
        }
        public class Button {
            public bool visible=true;
            public class Bounds { public (int X,int Y) Center=(80,80); }
            public Bounds bounds=new();
            public bool containsPoint(int x,int y)=>x==80 && y==80;
        }
        public Button okButton=new();
        public GameLocation TargetLocation=Game1.farm;
        public string Builder="Robin",BuilderLocationName="ScienceHouse";
        public bool onFarm,freeze,readOnly,Throw;
        public CarpentryAction Action;
        public BlueprintEntry Blueprint=new();
        public List<BlueprintEntry> Blueprints=new();
        public List<Item> ingredients=new(){new Item()};
        public CarpenterMenu(){Blueprints.Add(Blueprint);}
        public object GetChildMenu()=>null;
        public bool CanBuildCurrentBlueprint()=>Game1.player.Money>=Blueprint.BuildCost && Game1.player.Items.Wood>=ingredients[0].Stack;
        public void SetNewActiveBlueprint(BlueprintEntry bp){Blueprint=bp; ingredients[0].Stack=bp.BuildMaterials[0].Amount;}
        public int Calls;
        public void receiveLeftClick(int x,int y,bool sound=true){
            if(!onFarm){
                if(!okButton.containsPoint(x,y))throw new Exception("not preview");
                onFarm=true; Game1.currentLocation=Game1.farm; Action=CarpentryAction.Upgrade; return;
            }
            if(Throw)throw new InvalidOperationException("click failed");
            var t=new Vector2((Game1.viewport.X+Game1.getOldMouseX(false))/64,(Game1.viewport.Y+Game1.getOldMouseY(false))/64);
            var b=TargetLocation.getBuildingAt(t);
            if(b==null || b.buildingType.Value!=Blueprint.UpgradeFrom)throw new Exception("bad tile");
            Calls++;
            Game1.player.Money-=Blueprint.BuildCost; Game1.player.Items.Wood-=ingredients[0].Stack;
            b.upgradeName.Value=Blueprint.Id; b.daysUntilUpgrade.Value=Blueprint.BuildDays; Game1.Work=b;
        }
    }
}
namespace StardewBridge {
    public static class BuildingCases {
        public static void Run(){
            void Assert(bool ok,string test){if(!ok)throw new Exception(test);}
            JsonElement Read()=>JsonSerializer.SerializeToElement(Construction.Read());
            JsonElement Buttons()=>Read().GetProperty("actions");
            string Send(JsonElement a)=>Construction.Run(a.GetProperty("op").GetString(),a.GetProperty("args"));
            var b=new Building(); var other=new Building(); other.tileX.Value=5;
            Game1.farm.buildings.Add(other); Game1.farm.buildings.Add(b);
            var p=Game1.player;
            Assert(Buttons().GetArrayLength()==0,"no menu");
            var m=Game1.activeClickableMenu=new CarpenterMenu();
            m.readOnly=true; Assert(Buttons().GetArrayLength()==0,"read only"); m.readOnly=false;
            Game1.Robin.currentLocation=null; Assert(Buttons().GetArrayLength()==0,"Robin absent");
            Game1.Robin.currentLocation=Game1.currentLocation;
            p.Money=99; Assert(Buttons().GetArrayLength()==0,"short gold"); p.Money=15000;
            p.Items.Wood=199; Assert(Buttons().GetArrayLength()==0,"short wood"); p.Items.Wood=500;
            other.id.Value=b.id.Value; Assert(Buttons().GetArrayLength()==0,"duplicate id"); other.id.Value=Guid.NewGuid();
            p.Money=200000; var preview=Buttons()[0]; p.Money=199999; Send(preview);
            Assert(!m.onFarm && p.Money==199999 && m.Calls==0,"wallet changed before affordable preview");
            p.Money=15000;
            var select=Buttons()[0];
            Context.IsMainPlayer=false;
            Assert(Buttons().GetArrayLength()==0 && Read().GetProperty("status").GetString().Contains("上限"),"farmhand over limit");
            Assert(Send(select).Contains("上限") && !m.onFarm && m.Calls==0,"old preview blocked");
            Context.IsMainPlayer=true;
            Send(select);
            Assert(m.onFarm && p.Money==15000 && m.Calls==0,"preview free");
            var list=Buttons();
            Assert(list.GetArrayLength()==2 && list[1].GetProperty("confirm").GetBoolean(),"two unique targets");
            var a=list[1];
            Context.IsMainPlayer=false;
            Assert(Buttons().GetArrayLength()==0 && Read().GetProperty("quotes").GetArrayLength()==2,"read-only over-budget quotes");
            Assert(Send(a).Contains("上限") && m.Calls==0 && p.Money==15000 && p.Items.Wood==500,"old upgrade blocked");
            Context.IsMainPlayer=true;
            Assert(Send(select).Contains("变化") && m.Calls==0,"preview not reusable in upgrade menu");
            Assert(a.GetProperty("label").GetString().Contains("10000"),"visible cost");
            p.Money=200000; var expensive=Buttons()[1]; p.Money=199999; Send(expensive);
            Assert(m.Calls==0 && Game1.Work==null && p.Money==199999 && p.Items.Wood==500,
                "wallet 200000 to 199999 must invalidate an affordable upgrade");
            var refreshed=Buttons()[1];
            Assert(expensive.GetProperty("args").GetProperty("quote").GetString()!=
                refreshed.GetProperty("args").GetProperty("quote").GetString(),"new wallet issues a new quote");
            p.Money=200001; Send(refreshed);
            Assert(m.Calls==0 && Game1.Work==null && p.Money==200001 && p.Items.Wood==500,"wallet increase");
            p.Money=15000;
            Send(select);
            m.Blueprint.BuildCost++; Send(a); m.Blueprint.BuildCost--;
            m.ingredients[0].Stack++; Send(a); m.ingredients[0].Stack--;
            b.tileX.Value++; Send(a); b.tileX.Value--;
            p.Money=200; Send(a); p.Money=15000;
            p.Items.Wood=1; Send(a); p.Items.Wood=500;
            p.UniqueMultiplayerID++; Send(a); p.UniqueMultiplayerID--;
            Game1.Work=other; Send(a); Game1.Work=null;
            p.team.buildLock.Busy=true; Send(a); p.team.buildLock.Busy=false;
            m.Action=CarpenterMenu.CarpentryAction.Demolish; Send(a); m.Action=CarpenterMenu.CarpentryAction.Upgrade;
            Assert(m.Calls==0 && p.Money==15000 && p.Items.Wood==500,"stale or busy quote");
            var cursor=Game1.oldMouseState;
            m.Throw=true;
            try{Send(a);throw new Exception("swallowed click error");}
            catch(InvalidOperationException e)when(e.Message=="click failed"){}
            m.Throw=false; Assert(Game1.oldMouseState.Equals(cursor),"restored after exception");
            string message=Send(a); Send(a);
            Assert(m.Calls==1 && Game1.Work==b && p.Money==5000 && p.Items.Wood==300 && Game1.oldMouseState.Equals(cursor),"charged once");
            Assert(message.Contains("开工") && Read().GetProperty("buildings")[1].GetProperty("state").GetString()=="started","started");
            b.buildingType.Value=b.upgradeName.Value; b.daysUntilUpgrade.Value=0; Game1.Work=null;
            Assert(Read().GetProperty("buildings")[1].GetProperty("state").GetString()=="completed","completion");
            Game1.Date.TotalDays+=3;
            p.Money=20000;
            other.buildingType.Value=m.Blueprint.UpgradeFrom="Barn"; m.Blueprint.Id="Big Barn";
            Assert(Buttons().GetArrayLength()==1,"barn");
            Context.IsWorldReady=false; Assert(Construction.Read()==null,"title");
        }
    }
}
'@
$suite = @($trees) + [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('BuildingOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$suite,[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..9],$opts)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) {
    $result.Diagnostics | ForEach-Object { $_.ToString() }
    throw 'Construction offline cases failed to compile'
}
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.BuildingCases')
$cases::Run()
Write-Output 'Construction menu, stale quote, single charge, upgrade and completion checks passed.'
