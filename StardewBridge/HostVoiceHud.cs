using System;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;

namespace StardewBridge;

// 仅在房主按住 V 时绘制，不打开菜单或暂停游戏。
internal static class HostVoiceHud
{
    public static void Bind(IModHelper helper,Func<bool> visible,Func<string> status)
    {
        helper.Events.Display.RenderedHud+=(_,e)=>
        {
            if (Context.ScreenId!=0 || !Game1.IsHudDrawn || !helper.Input.IsDown(SButton.V) ||
                helper.Input.IsSuppressed(SButton.V) || !visible()) return;
            var lines=LocalizedContentManager.CurrentLanguageCode switch {
                LocalizedContentManager.LanguageCode.zh => new[]{"房主语音", "1  分头浇水     2  去买东西     3  路通了",
                    "4  收工            5  晚安，Nova", "L  语言       M  静音       上 / 下  音量"},
                LocalizedContentManager.LanguageCode.ja => new[]{"ホストの声", "1  水やり    2  買い物    3  通れるよ",
                    "4  お疲れさま    5  おやすみ、ノヴァ", "L  言語    M  消音    上 / 下  音量"},
                _ => new[]{"Host voice", "1  Water    2  Shop    3  Path clear",
                    "4  Wrap up    5  Good night, Nova", "L  Language    M  Mute    Up / Down  Volume"}
            };
            lines[0]+="    "+status();
            var font=Game1.smallFont;
            int width=0,gap=font.LineSpacing+4;
            foreach(string line in lines) width=Math.Max(width,(int)Math.Ceiling(font.MeasureString(line).X));
            var view=Game1.uiViewport;
            float scale=Math.Min(1f,Math.Min((view.Width-52)/Math.Max(1f,width),(view.Height-50)/(4f*gap)));
            if (scale<=0) return;
            int w=(int)Math.Ceiling(scale*width)+44,h=(int)Math.Ceiling(scale*4*gap)+36;
            int x=(view.Width-w)/2,y=Math.Max(4,view.Height-h-100);
            var batch=e.SpriteBatch;
            IClickableMenu.drawTextureBox(batch,Game1.mouseCursors,new Rectangle(432,439,9,9),
                x,y,w,h,Color.White,4f,false);
            for(int i=0;i<lines.Length;i++)
                batch.DrawString(font,lines[i],new Vector2(x+22,y+18+(int)(i*gap*scale)),
                    i==0 ? new Color(40,88,53) : i==3 ? new Color(38,82,113) : new Color(78,43,23),
                    0,Vector2.Zero,scale,Microsoft.Xna.Framework.Graphics.SpriteEffects.None,0.99f);
        };
    }
}
