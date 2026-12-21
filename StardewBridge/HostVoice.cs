using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using Microsoft.Xna.Framework.Audio;
using StardewModdingAPI;
using StardewValley;

namespace StardewBridge;

// 主屏本地播放。热键只访问已载入的短音频，不从作业或消息读取文件名。
internal sealed class HostVoice
{
    private sealed record Clip(string scene,string wav);
    private sealed record Manifest(string language,Clip[] clips);
    private sealed record Settings(string Language="auto",int Volume=65,bool Muted=false);
    private readonly string root;
    private readonly Action<string> warn;
    private Settings settings=new();
    private Dictionary<string,List<SoundEffect>> clips=new();
    private readonly Dictionary<string,int> next=new();
    private SoundEffectInstance current;
    private long lastStart=-100000;
    private string language;
    private bool initialized;
    private static readonly string[] Languages={"zh-CN","en-US","ja-JP"};
    private static string GameLanguage => LocalizedContentManager.CurrentLanguageCode switch {
        LocalizedContentManager.LanguageCode.zh=>"zh-CN",
        LocalizedContentManager.LanguageCode.ja=>"ja-JP",
        _=>"en-US"
    };

    public HostVoice(string directory,Action<string> warning)
    {
        root=Path.Combine(directory,"Host");
        warn=warning;
    }

    private static bool Ordinary(string path) => (File.GetAttributes(path)&FileAttributes.ReparsePoint)==0;

    private static T Read<T>(string path)
    {
        if (!Ordinary(path) || new FileInfo(path).Length>65536) throw new InvalidDataException("Invalid voice metadata");
        return JsonSerializer.Deserialize<T>(File.ReadAllText(path));
    }

    public void Load()
    {
        if (initialized) return;
        initialized=true;
        if (!Directory.Exists(root)) return;
        try
        {
            if (!Ordinary(root)) return;
            string file=Path.Combine(root,"settings.json");
            settings=File.Exists(file) ? Read<Settings>(file) ?? new() : new();
            settings=settings with { Volume=Math.Clamp(settings.Volume,0,100) };
            if (settings.Language!="auto" && Array.IndexOf(Languages,settings.Language)<0) return;
            string preferred=settings.Language=="auto" ? GameLanguage : settings.Language;
            if (!TryLoad(preferred) && settings.Language=="auto")
                foreach (string code in Languages)
                    if (code!=preferred && TryLoad(code)) break;
        }
        catch (Exception e) { warn("Host voice unavailable: "+e.Message); }
    }

    private bool TryLoad(string code)
    {
        try { return LoadLanguage(code); }
        catch (Exception e) { warn($"Host voice {code}: {e.Message}"); return false; }
    }

    private bool LoadLanguage(string code)
    {
        string dir=Path.Combine(root,code), manifest=Path.Combine(dir,"voice_pack.json");
        if (!Directory.Exists(dir) || !Ordinary(dir) || !File.Exists(manifest)) return false;
        var pack=Read<Manifest>(manifest);
        if (pack?.language!=code || pack.clips==null || pack.clips.Length>64)
            throw new InvalidDataException("Invalid voice_pack.json for "+code);
        if (!Ordinary(Path.Combine(dir,"wav"))) return false;
        var loaded=new Dictionary<string,List<SoundEffect>>();
        foreach (var clip in pack.clips)
        {
            if (clip==null || string.IsNullOrWhiteSpace(clip.scene) || clip.wav==null ||
                !clip.wav.StartsWith("wav/",StringComparison.Ordinal) || !clip.wav.EndsWith(".wav",StringComparison.OrdinalIgnoreCase))
                continue;
            string name=clip.wav[4..];
            if (name.Length>100 || name.IndexOfAny(Path.GetInvalidFileNameChars())>=0 ||
                name.Contains('\\') || name.Contains('/') || name.Contains(':')) continue;
            try
            {
                string path=Path.Combine(dir,"wav",name);
                if (!Ordinary(path)) continue;
                using var stream=File.OpenRead(path);
                if (stream.Length is 0 or >524288) continue;
                var sound=SoundEffect.FromStream(stream);
                if (!loaded.TryGetValue(clip.scene,out var bank)) loaded.Add(clip.scene,bank=new());
                bank.Add(sound);
            }
            catch (Exception e) { warn($"Host voice {code}/{name}: {e.Message}"); }
        }
        if (loaded.Count==0) return false;
        ClearBank();
        clips=loaded;
        language=code;
        return true;
    }

    public bool Available => language!=null;
    public string Status => $"{language}   {(settings.Muted ? "OFF" : settings.Volume+"%")}";
    private float Volume => Math.Clamp(Game1.options.soundVolumeLevel,0f,1f)*settings.Volume/100f;

    public void Say(string scene)
    {
        if (settings.Muted || !clips.TryGetValue(scene,out var bank) || Volume<=0) return;
        long now=Environment.TickCount64;
        if (now-lastStart<1250) return;
        try
        {
            if (current?.State==SoundState.Playing) return;
            Stop();
            int index=next.GetValueOrDefault(scene);
            current=bank[index].CreateInstance();
            current.Volume=Volume;
            current.Play();
            next[scene]=(index+1)%bank.Count;
            lastStart=now;
        }
        catch (Exception e) { Stop(); warn("Host voice playback: "+e.Message); }
    }

    // V + 数字只说一句话，不派单、不改变当前工具或联机状态。
    public bool Key(SButton key)
    {
        if (!Available) return false;
        switch (key)
        {
            case SButton.D1: Say("share_watering"); return true;
            case SButton.D2: Say("shop_wait"); return true;
            case SButton.D3: Say("path_cleared"); return true;
            case SButton.D4: Say("wrap_up"); return true;
            case SButton.D5: Say("good_night"); return true;
            case SButton.M: settings=settings with { Muted=!settings.Muted }; break;
            case SButton.Up: case SButton.Down:
                settings=settings with { Volume=Math.Clamp(settings.Volume+(key==SButton.Up?10:-10),0,100) };
                break;
            case SButton.L:
                int start=Array.IndexOf(Languages,language);
                for (int i=1;i<Languages.Length;i++)
                    if (TryLoad(Languages[(start+i)%Languages.Length])) break;
                settings=settings with { Language=language };
                break;
            default: return false;
        }
        try
        {
            if (settings.Muted || settings.Volume==0) Stop();
            else if (current!=null) current.Volume=Volume;
            string file=Path.Combine(root,"settings.json");
            if (Ordinary(root) && (!File.Exists(file) || Ordinary(file)))
                File.WriteAllText(file,JsonSerializer.Serialize(settings));
        }
        catch (Exception e) { warn("Host voice settings: "+e.Message); }
        return true;
    }

    public void Stop()
    {
        var playing=current;
        current=null;
        if (playing==null) return;
        try { playing.Stop(); playing.Dispose(); }
        catch (Exception e) { warn("Host voice stop: "+e.Message); }
    }

    private void ClearBank()
    {
        Stop();
        foreach (var bank in clips.Values)
            foreach (var sound in bank) sound.Dispose();
        clips.Clear();
        next.Clear();
    }

    public void Unload()
    {
        ClearBank();
        initialized=false;
        language=null;
        lastStart=-100000;
    }
}
