param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Workshop.cs'))
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.Xml.ReaderWriter','System.Private.Xml','System.Text.Json','System.Memory','System.Linq',
    'System.ObjectModel','xTile',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$tree = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($source)
$dependencies = foreach ($file in 'IJobAction.cs','SeatBinding.cs','JobLedger.cs','Depot.cs') {
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText((Join-Path $PSScriptRoot $file)))
}
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('WorkshopCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]($dependencies+@($tree)), [Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Workshop compilation failed' }
Write-Output 'Workshop compiled against installed game and SMAPI.'

# 只模拟原生菜单允许的点击。测试之外不加载游戏，也不连接任何进程。
$fixture = @'
namespace Microsoft.Xna.Framework.Input {
    public enum Keys { LeftShift,RightShift }
    public class KeyboardState {
        public bool Shift; public bool IsKeyDown(Keys key)=>Shift;
        public int GetPressedKeyCount()=>Shift?1:0;
    }
}
namespace StardewModdingAPI { public static class Context {
    public static bool IsWorldReady=true,IsMainPlayer,IsSplitScreen=true;
    public static bool IsPlayerFree=>Game1.activeClickableMenu==null;
    public static int ScreenId=1;
} }
namespace StardewValley {
    public class Field<T> { public T Value; }
    public class Item {
        public string QualifiedItemId,DisplayName;
        public string Token=Guid.NewGuid().ToString("N"),SetFlagOnPickup;
        public bool isLostItem,Protected;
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
    public class Recipes:Dictionary<string,int> {
        public IEnumerable<KeyValuePair<string,int>> Pairs=>this;
    }
    public class GameLocation { public string NameOrUniqueName="Farm"; }
    public class Farmer {
        public long UniqueMultiplayerID=1;
        public bool IsLocalPlayer=true;
        public Inventory Items=new();
        public Recipes craftingRecipes=new();
        public GameLocation currentLocation;
        public (int X,int Y) TilePoint=(2,5);
        public bool CanMove=true,UsingTool,isEating;
        public Item TemporaryItem,CursorSlotItem;
        public bool isMoving()=>false;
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
        public static GameLocation currentLocation=new();
        public static bool paused,HostPaused,dialogueUp,eventUp;
        public static object currentMinigame,locationRequest;
        public static KeyboardState oldKBState=>Keyboard;
        public static KeyboardState Keyboard=new();
        public static KeyboardState GetKeyboardState()=>Keyboard;
        public static bool IsFading()=>false;
    }
    public static class ItemRegistry {
        public static string QualifyItemId(string raw)=>raw.StartsWith("(")?raw:"(O)"+raw;
        public static bool Exists(string id)=>id!=null && id!="(O)unknown";
    }
    public class CraftingRecipe {
        public static Dictionary<string,string> craftingRecipes=new();
        public static Dictionary<string,int> Materials;
        public static int NativeCap=99,PerCraft=1;
        public static string Product="(O)322";
        public static bool Variable,Substitute;
        public string name,DisplayName="同名配方";
        public bool isCookingRecipe;
        public int numberProducedPerCraft;
        public List<string> itemToProduce;
        public Dictionary<string,int> recipeList;
        public CraftingRecipe(string key,bool cooking=false) {
            name=key;isCookingRecipe=cooking;numberProducedPerCraft=PerCraft;
            itemToProduce=new(){Product}; if(Variable)itemToProduce.Add("(O)999");
            recipeList=new(Materials);
        }
        public class Data {public string QualifiedItemId; public bool IsErrorItem;}
        public Data GetItemData(bool useFirst=false)=>new(){QualifiedItemId=itemToProduce[0]};
        public static bool ItemMatchesForCrafting(Item item,string raw)=>
            item?.QualifiedItemId==ItemRegistry.QualifyItemId(raw) || Substitute && item?.QualifiedItemId=="(O)390";
        public int getCraftableCount(IList<Item> extras)=>NativeCap;
        public bool doesFarmerHaveIngredientsInInventory(IList<Item> extras=null)=>NativeCap>0;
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
        public object Child;
        public object GetChildMenu()=>Child;
        public bool readyToClose()=>Child==null;
        public int Closed;
        public Action OnClosed;
        public void exitThisMenuNoSound(){Closed++;Game1.activeClickableMenu=null;OnClosed?.Invoke();}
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
    public class GameMenu:IClickableMenu {
        public const int craftingTab=4;
        public CraftingPage page=new();
        public int currentTab;
        public GameMenu(int startingTab,int extra=-1,bool playOpeningSound=true){ currentTab=startingTab; }
        public IClickableMenu GetCurrentPage()=>currentTab==craftingTab?page:null;
    }
    public class CraftingPage:IClickableMenu {
        public static int Makes,Places;
        public static bool Auto,SecondPage,WrongSpend,NoOutput,External;
        public static Action After,AfterPlace;
        public bool cooking;
        public Item heldItem;
        public List<object> _materialContainers=External?new(){new object()}:null;
        public InventoryMenu inventory=new();
        public int currentCraftingPage;
        public ClickableTextureComponent downButton=new(600),upButton=new(500);
        public List<Dictionary<ClickableTextureComponent,CraftingRecipe>> pagesOfCraftingRecipes=new();
        public CraftingPage() {
            if(SecondPage)pagesOfCraftingRecipes.Add(new());
            var rows=new Dictionary<ClickableTextureComponent,CraftingRecipe>();
            int x=0;
            foreach(var key in Game1.player.craftingRecipes.Keys)
                rows[new ClickableTextureComponent(x+=40)]=new CraftingRecipe(key);
            pagesOfCraftingRecipes.Add(rows);
        }
        public override void receiveLeftClick(int x,int y,bool sound=true) {
            if(Game1.activeClickableMenu is not GameMenu menu || menu.page!=this || Game1.Keyboard.Shift)
                throw new Exception("foreign crafting page");
            if(downButton.containsPoint(x,y)){currentCraftingPage++;return;}
            if(upButton.containsPoint(x,y)){currentCraftingPage--;return;}
            var bag=Game1.player.Items;
            int slot=inventory.getInventoryPositionOfClick(x,y);
            if(slot>=0){
                if(heldItem==null || bag[slot]!=null && !bag[slot].canStackWith(heldItem))
                    throw new Exception("unsafe deposit");
                if(bag[slot]==null)bag[slot]=heldItem; else bag[slot].Stack+=heldItem.Stack;
                heldItem=null;Places++;AfterPlace?.Invoke();return;
            }
            foreach(var (button,recipe) in pagesOfCraftingRecipes[currentCraftingPage])
                if(button.containsPoint(x,y)) {
                    Makes++;
                    foreach(var (key,n) in recipe.recipeList) {
                        int need=n+(WrongSpend?1:0);
                        for(int i=bag.Count-1;i>=0 && need>0;i--) {
                            if(!CraftingRecipe.ItemMatchesForCrafting(bag[i],key))continue;
                            int used=Math.Min(need,bag[i].Stack);bag[i].Stack-=used;need-=used;
                            if(bag[i].Stack==0)bag[i]=null;
                        }
                        if(need>0)throw new Exception("insufficient ingredients");
                    }
                    if(!NoOutput){
                        var output=new Item(recipe.itemToProduce[0],recipe.numberProducedPerCraft);
                        if(Auto)bag[bag.FindIndex(i=>i==null)]=output;
                        else heldItem=output;
                    }
                    Game1.player.craftingRecipes[recipe.name]++;
                    After?.Invoke();
                    return;
                }
            throw new Exception("incorrect component");
        }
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
    static class Depot {
        public static string Stamp(Item item)=>item.Token;
        public static bool Plain(Item item)=>item!=null && !item.Protected && item.Stack>0 &&
            item.Quality is 0 or 1 or 2 or 4 && item.QualifiedItemId.StartsWith("(O)");
    }
    record JobArgs(string owner,string map,int[] tile);
    record JobRequest(string op,JobArgs args,string seat="p2",string farmer="-123",int day=1);
    class JobLedger { public JobRequest Active; public bool Owns(JobRequest cmd)=>Active==cmd; }
    public static class RecipeChecks {
        const string Name="Wood Fence";
        static Farmer actor;
        static SeatBinding binding;
        static JobLedger ledger;
        static Workshop.Craft work;
        static int checks;
        static void Test(bool ok,string why){ if(!ok)throw new Exception(why+" / "+work?.Reason);checks++; }
        static void Set() {
            Game1.activeClickableMenu=null;Game1.Date.TotalDays=1;Game1.Keyboard.Shift=false;
            Game1.player=actor=new Farmer{UniqueMultiplayerID=-123,currentLocation=Game1.currentLocation};
            actor.Items.AddRange(new Item[]{new Item("(O)388",7),new Item("(O)390",4),null,null});
            actor.craftingRecipes[Name]=0;
            CraftingRecipe.craftingRecipes=new(){{Name,"v1"},{"Chest","v1"}};
            CraftingRecipe.Materials=new(){{"388",2}};
            CraftingRecipe.NativeCap=99;CraftingRecipe.PerCraft=1;CraftingRecipe.Product="(O)322";
            CraftingRecipe.Variable=CraftingRecipe.Substitute=false;
            CraftingPage.Auto=CraftingPage.SecondPage=CraftingPage.WrongSpend=CraftingPage.NoOutput=CraftingPage.External=false;
            CraftingPage.After=CraftingPage.AfterPlace=null;CraftingPage.Makes=CraftingPage.Places=0;
            var world=new SeatBinding.World("save","session",10);
            var who=new SeatBinding.Player(-123,"a",true,true,true,1);
            binding=new(world,"p2",who,1);
            if(!binding.Check(world,new Dictionary<string,string>{{"p2","a"}},
                new[]{new SeatBinding.Player(10,"h",true,true,true,0),who},new(1,-123,"a",true,true,false,true)))
                throw new Exception("binding");
        }
        static JsonElement Catalog()=>JsonSerializer.SerializeToElement(Workshop.Recipes());
        static JsonElement Row()=>Catalog()[0];
        static CraftOrder Order(int n=1)=>new(Name,Row().GetProperty("key").GetString(),n);
        static void Start(CraftOrder order) {
            var job=new JobRequest("craft",new("p2","Farm",new[]{2,5}));
            ledger=new(){Active=job};work=new(binding,ledger,job,10,10000,order);
        }
        static void Tick(long sample) {work.Tick(sample,sample);work.ReleaseFrame();}
        static void Finish(int begin=11){for(int i=begin;i<25;i++)Tick(i);}
        static void Block(CraftOrder order,string why) {
            Start(order);Finish();
            Test(CraftingPage.Makes==0 && work.Status!="running" && work.Status!="completed",why);
        }
        static JsonElement Facts()=>JsonSerializer.SerializeToElement(work.Evidence);
        static void Invalid(Action change,string why) {
            Set();var order=Order();change();Block(order,why);
        }
        public static int Run(){
            Set();var view=Catalog();
            Test(view.GetArrayLength()==1 && view[0].GetProperty("recipe").GetString()==Name &&
                view[0].GetProperty("available").GetInt32()==3 && view[0].GetProperty("output").GetString()=="(O)322",
                "learned recipe and exact output ID only");
            var wood=view[0].GetProperty("ingredients")[0];
            Test(wood.GetProperty("id").GetString()=="(O)388" && wood.GetProperty("count").GetInt32()==2 &&
                wood.GetProperty("stock").GetInt32()==7 && wood.GetProperty("quality").GetInt32()==0,
                "input quantities");
            Test(Order()==Order() && Game1.activeClickableMenu==null && actor.Items[0].Stack==7 &&
                CraftingPage.Makes==0,"stable, passive preview");
            Block(Order() with{recipe="Wood"},"partial recipe key");
            Set();Block(Order() with{recipe="Chest"},"unlearned recipe");
            Set();Block(Order() with{key="forged"},"wrong preview token");
            Set();Block(Order(4),"insufficient ingredients");
            Set();Block(Order(0),"zero crafts");
            Set();Block(Order(100),"craft count cap");
            Invalid(()=>actor.Items[0]=new Item("(O)388",7),"identical replacement");
            Invalid(()=>actor.Items[0]=new Item("(O)390",7){DisplayName="(O)388"},"same name wrong material");
            Invalid(()=>actor.Items[1].Stack++,"unrelated inventory change");
            Invalid(()=>actor.Items[0].Protected=true,"quest material");
            Invalid(()=>actor.craftingRecipes.Clear(),"recipe no longer learned");
            Invalid(()=>CraftingRecipe.PerCraft=2,"yield changed");
            Invalid(()=>CraftingRecipe.Materials["388"]++,"cost changed");
            Invalid(()=>CraftingRecipe.Product="(O)389","output changed");
            Invalid(()=>Game1.Keyboard.Shift=true,"held modifier");
            Invalid(()=>actor.TilePoint=(1,5),"moved");
            Invalid(()=>Game1.Date.TotalDays++,"new day");
            Invalid(()=>Game1.uniqueIDForThisGame++,"other save");
            Invalid(()=>binding.Revoke(),"seat revoked");
            Invalid(()=>Game1.activeClickableMenu=new GameMenu(4),"foreign game menu");
            Test(Game1.activeClickableMenu!=null && Game1.activeClickableMenu.Closed==0,"foreign menu not closed");
            Set();CraftingRecipe.Variable=true;Test(Row().GetProperty("available").GetInt32()==0,"random output");
            Set();CraftingRecipe.Materials=new(){{"-6",1}};Test(Row().GetProperty("available").GetInt32()==0,"category recipe");
            Set();CraftingRecipe.Substitute=true;Test(Row().GetProperty("available").GetInt32()==0,"alternate ID rule");
            Set();actor.Items[2]=new Item("(O)388",5){Quality=1};
            Test(Row().GetProperty("available").GetInt32()==0,"mixed qualities");
            Set();CraftingRecipe.NativeCap=1;Test(Row().GetProperty("available").GetInt32()==1,"native availability");
            Set();actor.Items[2]=new Tool();actor.Items[3]=new Ring();
            Test(Row().GetProperty("available").GetInt32()==0,"no destination");
            Set();actor.Items[2]=new Item("(O)322"){Protected=true};
            Test(Row().GetProperty("available").GetInt32()==0,"avoid implicit merge with protected stack");
            Set();CraftingRecipe.PerCraft=2;actor.Items[2]=new Item("(O)322",996);actor.Items[3]=new Tool();
            Test(Row().GetProperty("available").GetInt32()==1,"room for one complete yield");
            Set();CraftingRecipe.Materials=new(){{"388",1},{"(O)388",1}};
            Test(Row().GetProperty("available").GetInt32()==0,"duplicate aliases in ingredients");
            Set();CraftingPage.External=true;Block(Order(),"workbench containers not allowed");
            Set();Start(Order());Tick(11);var old=Game1.activeClickableMenu;
            Game1.activeClickableMenu=new GameMenu(4);Finish(12);
            Test(old!=null && CraftingPage.Makes==0 && Game1.activeClickableMenu.Closed==0,"menu swapped before action");
            Set();Start(Order());Tick(11);ledger.Active=null;Finish(12);
            Test(CraftingPage.Makes==0 && work.Status=="cancelled","cancel before first action");
            Set();CraftingPage.WrongSpend=true;Start(Order(2));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==1,"extra material lost, no second click");
            Set();CraftingPage.NoOutput=true;Start(Order(2));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==1,"missing product, no replay");
            Set();CraftingPage.After=()=>actor.Items[1].Stack--;Start(Order(2));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==1,"unrelated material changed");
            Set();CraftingPage.After=()=>((GameMenu)Game1.activeClickableMenu).page.heldItem.Stack++;Start(Order(2));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==1 && CraftingPage.Places==0 &&
                Game1.activeClickableMenu!=null,"wrong output quantity stays in hand");
            Set();CraftingPage.After=()=>Game1.activeClickableMenu=new GameMenu(4);Start(Order(2));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==1 && Game1.activeClickableMenu.Closed==0,"other menu after click");
            Set();CraftingPage.AfterPlace=()=>actor.Items[2]=new Item("(O)322");Start(Order(2));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==1,"same-ID foreign product after placement");
            Set();CraftingPage.After=()=>throw new InvalidOperationException();Start(Order(2));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==1,"exception after materials consumed");
            Set();Start(Order());Tick(11);Game1.activeClickableMenu.OnClosed=()=>actor.Items[2]=null;Finish(12);
            Test(work.Status=="unknown" && CraftingPage.Makes==1 && Facts().GetProperty("produced").GetInt32()==0,
                "product vanished at close");
            Set();Start(Order());Tick(11);var own=Game1.activeClickableMenu;
            own.OnClosed=()=>throw new InvalidOperationException();Finish(12);
            Test(work.Status=="unknown" && CraftingPage.Makes==1 && own.Closed==1,"failed close never retried");
            Set();CraftingRecipe.PerCraft=3;CraftingPage.SecondPage=true;
            CraftingRecipe.Materials["390"]=1;Start(Order(2));Finish();
            Test(work.Status=="completed" && work.Outcome=="done" && CraftingPage.Makes==2 &&
                CraftingPage.Places==2 && actor.Items[0].Stack==3 && actor.Items[1].Stack==2 &&
                actor.Items.CountId("(O)322")==6 && Game1.activeClickableMenu==null,"craft twice, six produced, reserve three wood");
            var facts=Facts();
            Test(facts.GetProperty("quantity").GetInt32()==2 && facts.GetProperty("perCraft").GetInt32()==3 &&
                facts.GetProperty("completed").GetInt32()==2 && facts.GetProperty("produced").GetInt32()==6 &&
                facts.GetProperty("spent")[0].GetProperty("count").GetInt32()==4 &&
                facts.GetProperty("spent")[1].GetProperty("count").GetInt32()==2 &&
                facts.GetProperty("actorConfirmed").GetBoolean() && facts.GetProperty("menuClosed").GetBoolean() &&
                facts.GetProperty("afterSample").GetInt64()>facts.GetProperty("beforeSample").GetInt64(),"structured receipt");
            Tick(30);work.Stop();Test(CraftingPage.Makes==2 && work.Status=="completed","terminal no replay");
            Set();CraftingPage.Auto=true;Start(Order());Finish();
            Test(work.Status=="completed" && actor.Items.CountId("(O)322")==1 && CraftingPage.Places==0,"automatic delivery");
            Set();actor.Items[2]=new Item("(O)388",1);actor.Items[0].Stack=1;Start(Order());Finish();
            Test(work.Status=="completed" && actor.Items.CountId("(O)388")==0,"consume two same-quality stacks");
            Set();actor.Items[0].Quality=2;Start(Order());Finish();
            Test(work.Status=="completed" && Facts().GetProperty("spent")[0].GetProperty("quality").GetInt32()==2,
                "single quality accounted");
            Set();Start(Order(3));Tick(11);Tick(12);work.Stop();Finish(13);
            Test(work.Status=="cancelled" && CraftingPage.Makes==1 && Facts().GetProperty("completed").GetInt32()==1,
                "stop between crafts preserves first result");
            Set();Start(Order(3));Tick(11);Tick(12);actor.Items[0]=new Item("(O)388",5);Finish(13);
            Test(work.Status!="completed" && CraftingPage.Makes==1 && Facts().GetProperty("produced").GetInt32()==1,
                "stack replaced between crafts");
            Set();var consumed=Order();Start(consumed);Tick(11);work.Stop();Block(consumed,"consumed key after cancellation");
            Set();CraftingPage.After=()=>{if(CraftingPage.Makes==2)actor.Items[1].Stack--;};
            Start(Order(3));Finish();
            Test(work.Status=="unknown" && CraftingPage.Makes==2 && Facts().GetProperty("completed").GetInt32()==1 &&
                Facts().GetProperty("spent")[0].GetProperty("count").GetInt32()==2,
                "ambiguous second craft leaves only verified first craft");
            return checks;
        }
    }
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
$source+=[IO.File]::ReadAllText("$PSScriptRoot/IJobAction.cs").Replace("namespace StardewBridge;","")
$binding=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'SeatBinding.cs'))
$binding=$binding.Substring($binding.IndexOf('namespace StardewBridge;'))
Add-Type -TypeDefinition ($source.Replace('namespace StardewBridge;', 'namespace StardewBridge {') + "`n}`n" +
    $binding.Replace('namespace StardewBridge;', 'namespace StardewBridge {') + "`n}`n" + $fixture)
[StardewBridge.WorkshopCases]::Run()
Write-Output 'Workshop simulated slots, receipts, material guards, dye and forge passed.'
Write-Output "$([StardewBridge.RecipeChecks]::Run()) recipe checks passed."
