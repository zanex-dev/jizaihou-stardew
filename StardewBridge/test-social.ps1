param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$path = Join-Path $PSScriptRoot 'Social.cs'
$tree = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
    [IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('SocialCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($tree),[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Social compilation failed' }
Write-Output 'Social compiled against installed game and SMAPI.'

# 模拟原生游戏只提供“打开问题”，不向被测代码提供发送、接受或拒绝的方法。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using StardewValley;
using StardewValley.Events;
using StardewValley.Menus;

namespace StardewModdingAPI { public static class Context { public static bool IsWorldReady=true, IsPlayerFree=true; } }
namespace StardewValley.Events { public class QuestionEvent { public void Ask() {} } }
namespace StardewValley.Menus { public class DialogueBox { public bool isQuestion=true; public string getCurrentString()=>"提议领养吗？"; } }
namespace StardewValley
{
    public class Ref<T> { public T Value; }
    public enum ProposalType { Gift, Marriage, Dance, Baby }
    public enum ProposalResponse { None, Accepted, Rejected }
    public class Proposal
    {
        public Ref<Farmer> sender=new(),receiver=new();
        public Ref<bool> canceled=new();
        public Ref<ProposalType> proposalType=new();
        public Ref<ProposalResponse> response=new();
    }
    public class Team
    {
        public Proposal In,Out;
        public Proposal GetIncomingProposal()=>In;
        public Proposal GetOutgoingProposal()=>Out;
        public bool Married;
        public long? GetSpouse(long id)=>Married ? (id==1 ? 2L : 1L) : null;
    }
    public class Item { public string QualifiedItemId="(O)801"; public int Stack=1; }
    public class Farmer
    {
        public string Name;
        public long UniqueMultiplayerID;
        public Team team=new();
        public GameLocation currentLocation;
        public bool IsLocalPlayer=true, CanMove=true, Married, Engaged, Active=true;
        public Ref<bool> hidden=new();
        public (int X,int Y) TilePoint;
        public Item CurrentItem,TemporaryItem;
        public int CurrentToolIndex, Questions;
        public bool isEngaged()=>Engaged;
        public bool isMarriedOrRoommates()=>Married;
        public bool isRidingHorse()=>false;
        public bool isActive()=>Active;
        public bool checkAction(Farmer me,GameLocation here)
        {
            Questions++;
            Game1.activeClickableMenu=new DialogueBox();
            return true;
        }
    }
    public class GameLocation { public Action afterQuestion; public List<Farmer> farmers=new(); }
    public class Clock { public int TotalDays=5; }
    public static class Game1
    {
        public static Farmer player;
        public static GameLocation currentLocation=new();
        public static bool IsMultiplayer=true;
        public static Clock Date=new();
        public static object CurrentEvent, farmEvent, activeClickableMenu;
        public static Farmer GetPlayer(long id,bool online)=>currentLocation.farmers.Find(p=>p.UniqueMultiplayerID==id && p.Active);
    }
}
namespace StardewBridge
{
    public static class SocialCases
    {
        static void Check(bool value,string label) { if (!value) throw new Exception(label); }
        static JsonElement Read()=>JsonSerializer.SerializeToElement(Social.Read());
        static bool NoActions()=>Read().GetProperty("actions").GetArrayLength()==0;
        static JsonElement Button()=>Read().GetProperty("actions")[0].GetProperty("args");
        static string Ask(JsonElement args)=>Social.Run("social.propose",args);
        public static void Run()
        {
            var map=Game1.currentLocation;
            var a=Game1.player=new Farmer{Name="甲",UniqueMultiplayerID=1,currentLocation=map};
            var b=new Farmer{Name="乙",UniqueMultiplayerID=2,currentLocation=map,TilePoint=(1,1)};
            map.farmers.AddRange(new[]{a,b});
            Check(NoActions(),"no ring");
            a.CurrentItem=new Item();
            b.Engaged=true; Check(NoActions(),"engaged"); b.Engaged=false;
            b.Married=true; Check(NoActions(),"married"); b.Married=false;
            b.TilePoint=(2,1); Check(NoActions(),"distance"); b.TilePoint=(1,0);
            Game1.CurrentEvent=new object(); Check(NoActions(),"festival"); Game1.CurrentEvent=null;

            var stale=Button();
            a.CurrentItem=new Item();
            Ask(stale);
            Check(b.Questions==0,"ring replaced");
            stale=Button(); Game1.Date.TotalDays++; Ask(stale);
            Check(b.Questions==0,"new day");
            stale=Button(); Social.Reset(); Ask(stale);
            Check(b.Questions==0,"reset");
            var valid=Button();
            Check(valid.GetRawText()==Button().GetRawText(),"stable between UI refreshes");
            Game1.player=b; Ask(valid); Check(b.Questions==0,"wrong actor");
            Game1.player=a; Ask(valid);
            Check(b.Questions==1 && Read().GetProperty("phase").GetString()=="question","open question");
            Check(NoActions() && a.CurrentItem.Stack==1 && a.team.Out==null,"no automatic consent");
            Game1.activeClickableMenu=null;
            Ask(valid); Check(b.Questions==1,"one use only");
            Check(Button().GetRawText()!=valid.GetRawText(),"new consent required after decline");

            var proposal=a.team.Out=b.team.In=new Proposal();
            proposal.sender.Value=a; proposal.receiver.Value=b; proposal.proposalType.Value=ProposalType.Marriage;
            Check(NoActions() && Read().GetProperty("phase").GetString()=="outgoing","sending");
            Game1.player=b;
            Check(NoActions() && Read().GetProperty("phase").GetString()=="incoming","receiving");
            Social.Run("social.accept",valid);
            Check(proposal.response.Value==ProposalResponse.None,"no remote answer");
            proposal.canceled.Value=true;
            Check(!Read().TryGetProperty("phase",out _),"withdrawn");
            proposal.canceled.Value=false;
            proposal.proposalType.Value=ProposalType.Dance;
            Check(!Read().TryGetProperty("phase",out _),"ignore dance");
            proposal.proposalType.Value=ProposalType.Gift;
            Check(!Read().TryGetProperty("phase",out _),"ignore delivery");
            proposal.proposalType.Value=ProposalType.Baby;
            Check(!Read().GetProperty("eligible").GetBoolean(),"wrong spouse");
            a.team.Married=b.team.Married=true;
            Check(NoActions() && Read().GetProperty("eligible").GetBoolean(),"spouse proposal");
            a.team.Out=b.team.In=null;
            var question=new QuestionEvent();
            Game1.farmEvent=question;
            Game1.activeClickableMenu=new DialogueBox();
            map.afterQuestion=new QuestionEvent().Ask;
            Check(!Read().TryGetProperty("phase",out _),"unrelated menu");
            map.afterQuestion=question.Ask;
            Check(NoActions() && Read().GetProperty("kind").GetString()=="Baby","natural question");
            Ask(valid);
            Check(b.Questions==1 && proposal.response.Value==ProposalResponse.None,"marriage never answers baby question");
        }
    }
}
'@
$tests = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('SocialOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($tree,$tests),[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..8],$options)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) {
    $result.Diagnostics | ForEach-Object { $_.ToString() }
    throw 'Social offline test compilation failed'
}
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.SocialCases')
$cases::Run()
Write-Output 'Offline checks passed for ring, menu, eligibility, participant, expiry and consent.'
