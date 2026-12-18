param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Workshop.cs'))
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.Xml.ReaderWriter','System.Private.Xml','System.Text.Json','System.Memory',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$tree = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($source)
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('WorkshopCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($tree), [Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Workshop compilation failed' }
Write-Output 'Workshop compiled against installed game and SMAPI.'

# 只模拟原生菜单允许的点击。测试之外不加载游戏，也不连接任何进程。
$fixture = @'
namespace Microsoft.Xna.Framework.Input {
    public enum Keys { LeftShift,RightShift }
    public class KeyboardState { public bool Shift; public bool IsKeyDown(Keys key)=>Shift; }
}
namespace StardewModdingAPI { public static class Context { public static bool IsWorldReady=true; } }
namespace StardewValley {
    public class Field<T> { public T Value; }
    public class Item {
        public string QualifiedItemId,DisplayName;
        public int Stack=1,Quality,Pot=-1;
        public Item(string id,int n=1){QualifiedItemId=DisplayName=id;Stack=n;}
        public bool canStackWith(Item other)=>other.QualifiedItemId==QualifiedItemId && other.Quality==Quality;
        public int getRemainingStackSpace()=>999-Stack;
        public bool HasContextTag(string tag)=>tag==QualifiedItemId;
    }
    public class Tool:Item { public Tool():base("pick"){} public int UpgradeLevel; public List<string> enchantments=new(); }
    public class Inventory:List<Item> {
        public int CountId(string id){int n=0;foreach(var i in this)if(i?.QualifiedItemId==id)n+=i.Stack; return n;}
    }
    public class Farmer {
        public long UniqueMultiplayerID=1;
        public bool IsLocalPlayer=true;
        public Inventory Items=new();
        public int MaxItems=>Items.Count;
        public Field<Clothing> shirtItem=new(){Value=new Clothing()},pantsItem=new();
        public bool IsEquippedItem(Item i)=>i!=null && (i==shirtItem.Value||i==pantsItem.Value);
        public bool CanDyeShirt()=>true;
        public bool CanDyePants()=>false;
    }
    public static class Game1 {
        public static Farmer player=new();
        public static ulong uniqueIDForThisGame=77;
        public static Calendar Date=new();
        public class Calendar { public int TotalDays=1; }
        public static IClickableMenu activeClickableMenu;
        public static KeyboardState Keyboard=new();
        public static KeyboardState GetKeyboardState()=>Keyboard;
        public static bool IsFading()=>false;
    }
}
namespace StardewValley.Objects {
    public class Ring:Item {public Ring():base("ring"){}}
    public class Boots:Item {public Boots():base("boots"){}}
    public class Clothing:Item {
        public Clothing():base("shirt"){}
        public Field<bool> dyeable=new(){Value=true};
        public Field<uint> clothesColor=new();
    }
}
namespace StardewValley.Menus {
    public class Rect { public int X,Y,Width=20; public (int X,int Y) Center=>(X+Width/2,Y+10); }
    public class ClickableComponent {
        public Rect bounds;
        public Item item;
        public bool visible=true;
        public ClickableComponent(int x){bounds=new Rect{X=x};}
        public bool containsPoint(int x,int y)=>x==bounds.Center.X && y==10;
    }
    public class ClickableTextureComponent:ClickableComponent {public ClickableTextureComponent(int x):base(x){}}
    public class IClickableMenu {
        public object GetChildMenu()=>null;
        public virtual void receiveLeftClick(int x,int y,bool sound=true){}
        public virtual void releaseLeftClick(int x,int y){}
        public bool isWithinBounds(int x,int y)=>x>=0 && x<3000;
    }
    public class InventoryMenu {
        public List<ClickableComponent> inventory=new();
        public Inventory actualInventory=>Game1.player.Items;
        public InventoryMenu(){ for(int i=0;i<12;++i)inventory.Add(new ClickableComponent(1000+i*40)); }
        public int getInventoryPositionOfClick(int x,int y)=>inventory.FindIndex(c=>c.containsPoint(x,y));
    }
    public class MenuWithInventory:IClickableMenu {
        public InventoryMenu inventory=new();
        public Item heldItem;
        public bool Busy,Reject;
        public bool IsBusy()=>Busy;
        public bool HighlightItems(Item item)=>true;
        public int Starts;
        public virtual List<ClickableTextureComponent> Slots=>null;
        public override void receiveLeftClick(int x,int y,bool sound=true){
            if(Busy || Game1.Keyboard.Shift)throw new Exception("unsafe click");
            int idx=inventory.getInventoryPositionOfClick(x,y);
            if(idx>=0){
                var bag=inventory.actualInventory;
                if(bag[idx]!=null && heldItem!=null){
                    if(!bag[idx].canStackWith(heldItem))throw new Exception("overwrite");
                    bag[idx].Stack+=heldItem.Stack; heldItem=null; return;
                }
                (heldItem,bag[idx])=(bag[idx],heldItem); return;
            }
            foreach(var s in Slots)if(s.containsPoint(x,y)){
                if(Reject)return;
                if(this is DyeMenu && heldItem!=null){
                    if(s.item!=null)throw new Exception("overfilled dye");
                    s.item=new Item(heldItem.QualifiedItemId){Pot=heldItem.Pot};
                    if(--heldItem.Stack==0)heldItem=null;
                }else (s.item,heldItem)=(heldItem,s.item);
                return;
            }
            if(x!=810 || heldItem!=null)throw new Exception("non-target click");
            ++Starts;
            if(this is DyeMenu){
                foreach(var s in Slots) s.item=null;
                Game1.activeClickableMenu=new CharacterCustomization();
            } else Busy=true;
        }
    }
    public class Recipe { public List<string> FirstItemTags=new(){"cloth"}; public bool SpendRightItem=true; }
    public class Dual:MenuWithInventory {
        public ClickableTextureComponent leftIngredientSpot=new(100),rightIngredientSpot=new(200),
            startTailoringButton=new(800),craftResultDisplay=new(400);
        public override List<ClickableTextureComponent> Slots=>new(){leftIngredientSpot,rightIngredientSpot};
        public bool Full;
        public bool IsValidCraftIngredient(Item i)=>true;
        public bool IsValidCraft(Item l,Item r)=>l!=null && r!=null && r.QualifiedItemId!="bad";
        public bool CanFitCraftedItem()=>!Full;
    }
    public class TailoringMenu:Dual {
        public List<Recipe> _tailoringRecipes=new(){new Recipe()};
        public bool IsMultipleResultCraft(Item l,Item r)=>false;
        public Recipe GetRecipeForItems(Item l,Item r)=>new Recipe();
    }
    public class ForgeMenu:Dual { public int GetForgeCost(Item l,Item r)=>l is Ring && r is Ring ? 20 : 10; }
    public class DyeMenu:MenuWithInventory {
        public List<ClickableTextureComponent> dyePots=new(){new(100),new(200),new(300),new(400),new(500),new(600)};
        public override List<ClickableTextureComponent> Slots=>dyePots;
        public ClickableTextureComponent dyeButton=new(800);
        public bool CanDye()=>dyePots.TrueForAll(s=>s.item!=null);
        public static bool IsWearingDyeable()=>true;
        public int GetPotIndex(Item i)=>i.Pot;
    }
    public class SliderBar { public int value; public Rect bounds=new(); }
    public class ColorPicker {
        public SliderBar hueBar=new(),saturationBar=new(),valueBar=new();
        public bool containsPoint(int x,int y)=>true;
        public uint getSelectedColor()=>(uint)(10000*hueBar.value+100*saturationBar.value+valueBar.value);
    }
    public class CharacterCustomization:IClickableMenu {
        public enum Source { NewGame, ClothesDye, DyePots }
        public Source source=Source.DyePots;
        public Clothing Returned;
        public ClickableTextureComponent okButton=new(800);
        public ColorPicker hairColorPicker=new(),pantsColorPicker;
        public List<ClickableComponent> colorPickerCCs=new(){new(100),new(100),new(100)};
        public CharacterCustomization(){
            for(int i=0;i<3;i++){colorPickerCCs[i].bounds.Y=i*20;colorPickerCCs[i].bounds.Width=128;}
        }
        public override void receiveLeftClick(int x,int y,bool sound=true){
            if(okButton.containsPoint(x,y)){
                if(Returned!=null)Game1.player.Items[1]=Returned;
                Game1.activeClickableMenu=null;
            }
            if(x>=100 && x<228){
                var bar=y<20?hairColorPicker.hueBar:y<40?hairColorPicker.saturationBar:hairColorPicker.valueBar;
                bar.value=(x-100)*100/128;
                Game1.player.shirtItem.Value.clothesColor.Value=hairColorPicker.getSelectedColor();
            }
        }
    }
}
namespace StardewBridge {
    public static class WorkshopCases {
        public static void Run(){
            void Assert(bool ok,string why){if(!ok)throw new Exception(why);}
            JsonElement State()=>JsonSerializer.SerializeToElement(Workshop.Read());
            JsonElement Find(string op){
                foreach(var a in State().GetProperty("actions").EnumerateArray())
                    if(a.GetProperty("op").GetString()=="craft."+op)return a;
                return default;
            }
            bool Has(string op)=>Find(op).ValueKind==JsonValueKind.Object;
            string Run(JsonElement a)=>Workshop.Run(a.GetProperty("op").GetString(),a.GetProperty("args"));
            string Send(string op){Assert(Has(op),"missing "+op);return Run(Find(op));}
            void Bag(params Item[] items){var bag=Game1.player.Items;bag.Clear();bag.AddRange(items);}
            var inv=Game1.player.Items;
            Assert(Workshop.Read()==null,"no menu");
            var t=new TailoringMenu(); Game1.activeClickableMenu=t; Bag(new Item("cloth",3),new Item("gem"),null);
            var place=Find("place"); inv[0]=new Item("cloth",3); Run(place);
            Assert(t.leftIngredientSpot.item==null,"stale identical replacement");
            t.Reject=true; Send("place"); t.Reject=false;
            Assert(inv[0]?.Stack==3 && t.heldItem==null,"rejected item returned");
            Game1.Keyboard.Shift=true; Assert(!Has("place"),"shift safety"); Game1.Keyboard.Shift=false;
            Send("place"); Assert(t.leftIngredientSpot.item?.Stack==3 && inv[0]==null,"left");
            Send("return"); Assert(inv[0]?.Stack==3 && t.leftIngredientSpot.item==null,"refund");
            Send("place"); Send("place");
            t.craftResultDisplay.item=new Item("hat");
            Assert(State().GetProperty("preview").GetProperty("id").GetString()=="hat","preview");
            t.Full=true; Assert(!Has("start"),"no room"); t.Full=false;
            var start=Find("start"); t.rightIngredientSpot.item.Quality++; Run(start);
            Assert(t.Starts==0,"replacement after preview");
            Send("start"); Run(start); Assert(t.Starts==1 && !Has("return"),"single submission");
            t.Busy=false; t.heldItem=new Item("hat"); t.leftIngredientSpot.item=t.rightIngredientSpot.item=null;
            Assert(State().GetProperty("held").GetProperty("id").GetString()=="hat","read actual result");
            Send("collect"); Assert(inv[0]?.QualifiedItemId=="hat" && t.heldItem==null,"collect");
            var f=new ForgeMenu(); Game1.activeClickableMenu=f;
            Bag(new Tool(),new Item("gem"),new Item("(O)848",9));
            Send("place"); Send("place"); f.craftResultDisplay.item=new Tool();
            Assert(!Has("start"),"low shard"); inv[2].Stack++;
            Assert(Find("start").GetProperty("label").GetString().Contains("10"),"visible shard cost");
            var quoted=Find("start"); inv[2].Stack++; Run(quoted);
            Assert(f.Starts==0 && inv[2].Stack==11,"shard increase invalidates quote");
            quoted=Find("start"); inv[2].Stack--; Run(quoted);
            Assert(f.Starts==0 && inv[2].Stack==10,"still-affordable decrease invalidates quote");
            f.rightIngredientSpot.item=new Item("(O)852",3);
            var warning=Find("start").GetProperty("label").GetString();
            Assert(State().GetProperty("variable").GetBoolean() && warning.Contains("重掷") &&
                warning.Contains("随机") && warning.Contains("替换") && warning.Contains("×1") &&
                State().GetProperty("preview").ValueKind==JsonValueKind.Null,"852 warning");
            f.rightIngredientSpot.item=new Item("gem",3);
            Assert(!State().GetProperty("variable").GetBoolean(),"normal recipe");
            Send("start"); Assert(f.Starts==1,"forge");
            Assert(inv[2].Stack==10 && f.rightIngredientSpot.item.Stack==3,"no manual payment");
            f.Busy=false; f.heldItem=f.leftIngredientSpot.item; f.leftIngredientSpot.item=null;
            ((Tool)f.heldItem).enchantments.Add("gem");
            --f.rightIngredientSpot.item.Stack; inv[2]=null;
            Assert(State().GetProperty("shardStock").GetInt32()==0 &&
                State().GetProperty("slots")[1].GetProperty("count").GetInt32()==2,"remaining materials");
            Send("collect"); Send("return");
            Assert(State().GetProperty("inventory")[0].GetProperty("enchantments").GetInt32()==1 &&
                State().GetProperty("inventory")[1].GetProperty("count").GetInt32()==2,"equipment and material in bag");
            Game1.activeClickableMenu=null;
            var closed=State();
            Assert(closed.GetProperty("shardStock").GetInt32()==0 && !closed.TryGetProperty("inventory",out _) &&
                closed.GetProperty("lastResult").GetProperty("id").GetString()=="pick" &&
                closed.GetProperty("lastResult").GetProperty("enchantments").GetInt32()==1 &&
                closed.GetProperty("materialStock")[1].GetProperty("count").GetInt32()==2 &&
                closed.GetProperty("actions").GetArrayLength()==0,"compact receipt");
            var rings=new ForgeMenu(); Game1.activeClickableMenu=rings;
            Bag(new Ring(),new Ring(),new Item("(O)848",21));
            Send("place"); Send("place"); rings.craftResultDisplay.item=new Ring{DisplayName="combined"};
            Assert(State().GetProperty("shards").GetInt32()==20 &&
                State().GetProperty("preview").GetProperty("name").GetString()=="combined","ring cost and preview");
            Send("start"); Assert(rings.Starts==1 && inv[2].Stack==21,"ring native click only");
            rings.Busy=false; rings.heldItem=new Ring{DisplayName="combined"};
            rings.leftIngredientSpot.item=rings.rightIngredientSpot.item=null; inv[2].Stack=1;
            Send("collect");
            Assert(State().GetProperty("lastResult").GetProperty("name").GetString()=="combined" &&
                State().GetProperty("shardStock").GetInt32()==1,"ring and shard remainder");
            var d=new DyeMenu(); Game1.activeClickableMenu=d;
            Bag(new Item("red",4){Pot=0}); Send("place");
            Assert(inv[0].Stack==3 && d.dyePots[0].item.Stack==1 && !Has("start"),"one dye");
            Send("return"); Assert(inv[0].Stack==4 && d.heldItem==null,"dye restack");
            Send("place"); for(int i=1;i<6;i++)d.dyePots[i].item=new Item("pigment"){Pot=i};
            Send("start"); Assert(d.Starts==1 && Has("apply"),"native color page");
            var colors=(CharacterCustomization)Game1.activeClickableMenu;
            var apply=Find("apply"); Send("color"); Run(apply);
            Assert(colors.hairColorPicker.getSelectedColor()!=0 && Game1.activeClickableMenu==colors,"dye changed, re-confirm required");
            apply=Find("apply"); colors.source=CharacterCustomization.Source.NewGame; Run(apply);
            Assert(Game1.activeClickableMenu==colors,"never approve character creation");
            colors.source=CharacterCustomization.Source.DyePots; Send("apply");
            Assert(Game1.activeClickableMenu==null,"finish dye");
            string rgb=Game1.player.shirtItem.Value.clothesColor.Value.ToString();
            string Shirt(string field)=>State().GetProperty(field).GetProperty("shirt").GetProperty("color").GetString();
            Assert(Shirt("lastDye")==rgb && Shirt("clothes")==rgb,"actual equipped dye");
            Game1.player.shirtItem.Value.clothesColor.Value++;
            Assert(Shirt("lastDye")==rgb && Shirt("clothes")!=rgb,"immutable receipt");
            Bag(new Clothing(),null);
            var single=new CharacterCustomization{source=CharacterCustomization.Source.ClothesDye,
                pantsColorPicker=new ColorPicker(), Returned=new Clothing()};
            single.Returned.clothesColor.Value=234;
            Game1.activeClickableMenu=single; Send("apply");
            var returned=State().GetProperty("lastDye").GetProperty("returned");
            Assert(returned.GetProperty("slot").GetInt32()==1 && returned.GetProperty("color").GetString()=="234",
                "single-garment dye captures actual returned item");
            var player=Game1.player; Game1.player=new Farmer();
            Assert(Workshop.Read()==null,"receipt belongs to one seat"); Game1.player=player;
            Game1.uniqueIDForThisGame++;
            Assert(Workshop.Read()==null,"receipt belongs to one save");
            Game1.uniqueIDForThisGame--; Game1.Date.TotalDays++;
            Assert(Workshop.Read()==null,"receipt expires next day");
        }
    }
}
'@
Add-Type -TypeDefinition ($source.Replace('namespace StardewBridge;', 'namespace StardewBridge {') + "`n}`n" + $fixture)
[StardewBridge.WorkshopCases]::Run()
Write-Output 'Workshop simulated slots, receipts, material guards, dye and forge passed.'
