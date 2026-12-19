using System;
using System.Collections.Generic;
using System.Reflection;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Minigames;
using Gun = StardewValley.Minigames.AbigailGame;

namespace StardewBridge;

internal sealed partial class Arcade
{
    // 每个委托只属于一个分屏的一局。空数组表示这一帧松开按键，null 结束整局授权。
    private string StartPrairie(Gun gun)
    {
        if (typeof(Gun).GetField("_binds", BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(gun)
            is not Dictionary<Gun.GameKeys, List<Keys>> binds) return "请等街机按键就绪";
        var move = new Keys[4];
        for (int i = 0; i < move.Length; ++i)
        {
            if (!binds.TryGetValue((Gun.GameKeys)i, out var keys) || keys.Count == 0 ||
                keys[0] is Keys.None or Keys.Escape or Keys.Space or Keys.Enter or Keys.F7 ||
                Array.IndexOf(move, keys[0]) >= 0 || binds[Gun.GameKeys.UsePowerup].Contains(keys[0]))
                return "本席移动键冲突，请在游戏内核对";
            move[i] = keys[0];
        }
        return Hold(ChallengeFrames, new PrairiePlay(gun, move).Next, true);
    }

    private sealed class PrairiePlay
    {
        private readonly Gun gun;
        private readonly Keys[] move;
        private readonly int round;
        private int wave;
        private Gun.CowboyMonster last;
        private Vector2 lastPosition;
        private bool used;
        private bool clearing;
        private readonly int[] queue = new int[256], parent = new int[256];
        private static readonly Point[] Directions = {
            new(0,-1), new(1,0), new(0,1), new(-1,0), new(1,-1), new(1,1), new(-1,1), new(-1,-1), new(0,0) };

        internal PrairiePlay(Gun game, Keys[] movement)
        {
            gun = game;
            move = movement;
            round = game.whichRound;
            wave = Gun.whichWave;
        }

        // 两种头目的原版 takeDamage 要打到负值才会退场。
        private static bool Target(Gun.CowboyMonster enemy) => !enemy.invisible &&
            (enemy.health > 0 || enemy.health == 0 && enemy is Gun.Outlaw or Gun.Dracula);

        internal Keys[] Next()
        {
            if (Gun.playingWithAbigail || Gun.gameOver || gun.lives < 0 || gun.quit || gun.fadethenQuitTimer > 0 ||
                Gun.endCutscene || gun.gamerestartTimer > 0 || gun.whichRound != round || Gun.whichWave < wave ||
                Gun.map == null || Gun.map.GetLength(0) != 16 || Gun.map.GetLength(1) != 16) return null;
            wave = Gun.whichWave;
            if (Gun.onStartMenu || Gun.startTimer > 0 || Gun.deathTimer > 0 || Gun.scrollingMap ||
                Gun.gopherTrain || gun.motionPause > 0 || Gun.holdItemTimer > 0)
                return Array.Empty<Keys>();

            var here = gun.playerPosition + new Vector2(24,24);
            var keys = new List<Keys>(5);
            bool leaving = Gun.waitingForPlayerToMoveDownAMap;
            if (Gun.shopping && Gun.merchantArriving && !Gun.merchantShopOpen) return Array.Empty<Keys>();
            Gun.CowboyMonster foe = null;
            float nearest = float.MaxValue;
            if (!leaving && !Gun.shopping)
                foreach (var enemy in Gun.monsters)
                {
                    if (!Target(enemy)) continue;
                    var delta = enemy.position.Center.ToVector2() - here;
                    float cost = delta.Length() + Math.Min(55f, AimError(delta));
                    if (cost < nearest) (foe, nearest) = (enemy, cost);
                }
            // 清理围栏两侧的残敌时，不要每走一步就换目标折返。近敌仍可打断。
            if (clearing && foe != null && nearest > 90 && last is { health: > 0, invisible: false } &&
                Gun.monsters.Contains(last)) foe = last;
            Vector2 aim = default;
            if (foe != null)
            {
                var point = foe.position.Center.ToVector2();
                aim = point - here;
                // 原版子弹沿八向飞行，提前量只取横穿射线的分量，避免追着上一帧的位置打。
                var velocity = point - lastPosition;
                if (foe == last && velocity.LengthSquared() <= 49 && aim.LengthSquared() > 1)
                {
                    velocity -= aim * (Vector2.Dot(velocity, aim) / aim.LengthSquared());
                    aim += velocity * Math.Min(10, aim.Length() / Gun.bulletSpeed);
                }
                lastPosition = point;
                if (Math.Abs(aim.X) > Math.Abs(aim.Y)*.414f) keys.Add(aim.X > 0 ? Keys.Right : Keys.Left);
                if (Math.Abs(aim.Y) > Math.Abs(aim.X)*.414f) keys.Add(aim.Y > 0 ? Keys.Down : Keys.Up);
            }
            last = foe;
            clearing = foe != null && !Gun.shootoutLevel && Gun.waveTimer <= 0;
            used = !used && foe != null && ShouldUse(nearest);
            if (used) keys.Add(Keys.Space);

            var goal = Goal(here, leaving, foe);
            var direction = Dodge(here, aim, goal, leaving);
            if (direction.X != 0) keys.Add(move[direction.X < 0 ? 0 : 1]);
            if (direction.Y != 0) keys.Add(move[direction.Y < 0 ? 2 : 3]);
            return keys.ToArray();
        }

        private bool ShouldUse(float distance)
        {
            if (gun.heldItem == null || Gun.zombieModeTimer > 0 ||
                gun.activePowerups?.ContainsKey(gun.heldItem.which) == true) return false;
            return gun.heldItem.which switch
            {
                Gun.POWERUP_NUKE or Gun.POWERUP_ZOMBIE => distance < 95 || Gun.monsters.Count >= 5,
                Gun.POWERUP_SPEED => distance < 125 || Gun.monsters.Count >= 4,
                Gun.POWERUP_SHOTGUN or Gun.POWERUP_SPREAD or Gun.POWERUP_RAPIDFIRE or Gun.POWERUP_SHERRIFF =>
                    Gun.shootoutLevel || distance < 160 || Gun.monsters.Count >= 3,
                _ => false
            };
        }

        private Vector2 Goal(Vector2 here, bool leaving, Gun.CowboyMonster foe)
        {
            if (Gun.merchantShopOpen)
            {
                // 原版靠接触物品成交。先走到目标正下方，避免经过另一件商品。
                Rectangle pick = default;
                int best = 0;
                foreach (var (box, item) in gun.storeItems)
                {
                    if (gun.getPriceForItem(item) > gun.coins) continue;
                    int rank = item switch
                    {
                        Gun.ITEM_AMMO1 or Gun.ITEM_AMMO2 or Gun.ITEM_AMMO3 => 6,
                        Gun.ITEM_FIRESPEED1 or Gun.ITEM_FIRESPEED2 or Gun.ITEM_FIRESPEED3 => 5,
                        Gun.ITEM_RUNSPEED1 => 4, Gun.ITEM_LIFE when gun.lives < 2 => 3,
                        Gun.ITEM_RUNSPEED2 => 2, Gun.ITEM_LIFE => 1, _ => 0
                    };
                    if (rank > best) (pick, best) = (box, rank);
                }
                if (best > 0)
                {
                    if (gun.shoppingCarpetNoPickup.Intersects(gun.playerBoundingBox))
                        return new(here.X, gun.shoppingCarpetNoPickup.Bottom+36);
                    if (here.Y < pick.Top || Math.Abs(here.X-pick.Center.X) > 5)
                        return Via(here, new(pick.Center.X,pick.Bottom+36));
                    return pick.Center.ToVector2();
                }
            }
            if (leaving) return Via(here, new(408,744));
            if (clearing)
            {
                var enemy = foe.position.Center.ToVector2();
                return CanHit(here,enemy) ? here : Via(here,enemy,true);
            }
            float bestCost = float.MaxValue;
            Vector2 goal = default;
            if (Gun.powerups != null)
                foreach (var drop in Gun.powerups)
                {
                    var center = drop.position.ToVector2() + new Vector2(24,24);
                    if (drop.which < 0) return Via(here, center);
                    if (drop.duration <= 0 || drop.which == Gun.POWERUP_TELEPORT ||
                        gun.noPickUpBox.Contains(center) || gun.heldItem != null && drop.which > 1 && drop.which != Gun.POWERUP_LIFE)
                        continue;
                    float distance = Vector2.Distance(here, center);
                    if (distance > drop.duration*.18f + 32) continue;
                    float cost = distance - (drop.which is Gun.POWERUP_LIFE or Gun.coin5 ? 260 : 0);
                    if (cost < bestCost) (goal, bestCost) = (center,cost);
                }
            if (bestCost < float.MaxValue) return Via(here,goal);
            // 决斗场中央有掩体。站在侧边留出躲弹距离，等对手探出再跟随。
            if (foe is Gun.Outlaw)
            {
                int x = foe.position.Center.X;
                return new(x < 480 ? Math.Min(320,x-8) : Math.Max(490,x-6),260);
            }
            if (foe != null && Gun.zombieModeTimer > 700 && !Gun.shootoutLevel) return Via(here,foe.position.Center.ToVector2());
            return new(384,384);
        }

        // 在当前局 16×16 的可走格上找第一步。路径只决定方向，移动和拾取都留给游戏。
        private Vector2 Via(Vector2 here, Vector2 goal, bool firing = false)
        {
            int start = (int)here.X/48 + 16*((int)here.Y/48);
            int end = (int)goal.X/48 + 16*((int)goal.Y/48);
            if (start == end || (uint)start >= 256 || (uint)end >= 256) return goal;
            Array.Fill(parent,-1);
            parent[start] = queue[0] = start;
            int count = 1;
            for (int i = 0; i < count; i++)
            {
                int current = queue[i];
                Vector2 center = new(current%16*48+24,current/16*48+24);
                if (firing ? CanHit(center,goal) : current == end)
                {
                    if (current == start) return center;
                    int first = current;
                    while (parent[first] != start) first = parent[first];
                    if (first == current && !firing) return goal;
                    return new(first%16*48+24,first/16*48+24);
                }
                for (int d = 0; d < 4; d++)
                {
                    int x = current%16 + Directions[d].X, y = current/16 + Directions[d].Y;
                    int node = x + 16*y;
                    if ((uint)x >= 16 || (uint)y >= 16 || parent[node] >= 0 ||
                        !Gun.isMapTilePassable(Gun.map[x,y]) || gun.merchantBox.Contains(x*48+24,y*48+24)) continue;
                    queue[count++] = node;
                    parent[node] = current;
                }
            }
            return goal;
        }

        // 围栏会挡住子弹。清场时沿可行走格绕行到水平、垂直或对角射线上。
        private bool CanHit(Vector2 from, Vector2 enemy)
        {
            var delta = enemy-from;
            if (delta.LengthSquared() < 75*75 || AimError(delta) > 28) return false;
            // 原版枪口偏离角色中心，子弹按八向整步前进。直接连向敌人会在斜射时擦过栅栏角。
            int dx = Math.Abs(delta.X) > Math.Abs(delta.Y)*.414f ? Math.Sign(delta.X) : 0;
            int dy = Math.Abs(delta.Y) > Math.Abs(delta.X)*.414f ? Math.Sign(delta.Y) : 0;
            bool diagonal = dx*dy != 0;
            int x = (int)from.X + dx * (diagonal ? 24 : 16);
            int y = (int)from.Y + (dy == 0 ? -12 : dy < 0 ? (diagonal ? -30 : -28) : (diagonal ? 6 : 4));
            int step = (int)gun.getMovementSpeed(Gun.bulletSpeed,diagonal ? 2 : 1);
            int limit = (int)Math.Max(Math.Abs(delta.X), Math.Abs(delta.Y)) + 24;
            for (int distance=step; distance<limit; distance+=step)
            {
                x += dx*step;
                y += dy*step;
                if ((uint)x >= 768 || (uint)y >= 768 || Gun.map[x/48,y/48] == Gun.MAP_FENCE) return false;
                if (Math.Abs(x+6-enemy.X) < 27 && Math.Abs(y+6-enemy.Y) < 27) return true;
            }
            return false;
        }

        private static float AimError(Vector2 delta)
        {
            float x = Math.Abs(delta.X), y = Math.Abs(delta.Y);
            return Math.Min(Math.Min(x,y), Math.Abs(x-y)*.707f);
        }

        private Point Dodge(Vector2 here, Vector2 aim, Vector2 goal, bool leaving)
        {
            Point best = default;
            float bestCost = float.MaxValue;
            float boost = (gun.activePowerups?.ContainsKey(Gun.POWERUP_SPEED) == true ? 1.5f : 1) *
                (Gun.zombieModeTimer > 0 ? 1.5f : 1) * MathF.Pow(1.25f, gun.runSpeedLevel);
            foreach (var dir in Directions)
            {
                var step = dir.ToVector2() * (gun.getMovementSpeed(Gun.playerSpeed, dir.X*dir.Y == 0 ? 1 : 2) * boost);
                var next = here + step;
                if (dir != Point.Zero && Blocked(next)) continue;
                int horizon = leaving ? 3 : 9;
                while (horizon > 1 && Blocked(here + step*horizon)) horizon--;
                Vector2 offset = step*horizon, future = here + offset;
                float cost = Vector2.Distance(next,goal) + Vector2.Distance(future,goal) * (leaving ? .45f : .21f);
                if (!clearing && aim != Vector2.Zero && last is not Gun.Outlaw)
                    cost += Math.Max(0, AimError(aim-offset)-12) * .75f;
                if (!leaving && Gun.playerInvincibleTimer < 220)
                {
                    if (Gun.zombieModeTimer < 300)
                        foreach (var monster in Gun.monsters)
                        {
                            if (!Target(monster)) continue;
                            var enemy = monster.position.Center.ToVector2();
                            float distance = Vector2.Distance(future,enemy);
                            cost += clearing ? Math.Max(0, 63-distance)*4f :
                                Math.Max(0, 130-distance)*1.1f + Math.Max(0, 78-distance)*4f;
                            if (Vector2.DistanceSquared(next,enemy) < 2600) cost += 500;
                        }
                    if (Gun.enemyBullets != null)
                        foreach (var bullet in Gun.enemyBullets)
                        {
                            var rel = bullet.position.ToVector2() + new Vector2(7,7) - here;
                            var speed = bullet.motion.ToVector2() - step;
                            float t = Math.Clamp(-Vector2.Dot(rel,speed) / Math.Max(.1f,speed.LengthSquared()), 1, 16);
                            float miss = (rel + speed*t).Length();
                            cost += Math.Max(0,34-miss) * (21-t) * 1.8f;
                        }
                }
                if (cost < bestCost) (best,bestCost) = (dir,cost);
            }
            return best;
        }

        private bool Blocked(Vector2 point)
        {
            var body = new Rectangle((int)point.X-12,(int)point.Y-12,24,24);
            return Gun.isCollidingWithMap(body) || gun.merchantBox.Intersects(body) &&
                !gun.merchantBox.Intersects(gun.playerBoundingBox);
        }
    }

    private sealed class CartPlay
    {
        private readonly MineCart cart;
        private readonly object mode;
        private static readonly Keys[] Jump = { Keys.Space };
        private static readonly FieldInfo Speed = typeof(MineCart.MineCartCharacter)
            .GetField("_speedMultiplier", BindingFlags.Instance | BindingFlags.NonPublic);
        private static readonly FieldInfo GasVelocity = typeof(MineCart.NoxiousGas)
            .GetField("_currentRiseSpeed", BindingFlags.Instance | BindingFlags.NonPublic);
        private readonly List<(Rectangle Box, Vector2 Speed, float Start, float Gravity, bool Boulder)> hazards = new();
        private readonly Vector2[] runway = new Vector2[21];
        private int hold;
        private float lastX, missedX, retryAt;
        private bool leftTitle, started, bouncing, dropping;

        internal CartPlay(MineCart game)
        {
            cart = game;
            mode = Field(game, "gameMode");
            leftTitle = game.gameState != MineCart.GameStates.Title;
        }

        internal Keys[] Next()
        {
            if (cart.gamePaused || !Equals(mode, Field(cart,"gameMode")) || Field(cart,"gameOver") is not false ||
                Field(cart,"currentTheme") is not int theme || theme == MineCart.endingCutscene) return null;
            if (cart.gameState == MineCart.GameStates.Title)
            {
                if (leftTitle) return null;
                if (started || Stage(cart) != "标题" || Field(cart,"_buttonState") is not false) return Array.Empty<Keys>();
                started = true;
                return Jump;
            }
            leftTitle = true;
            // 地图、剧情、结算都能自然推进。尤其不能把上一关的跳跃当成跳过剧情的点击。
            if (cart.gameState is MineCart.GameStates.Map or MineCart.GameStates.Cutscene or MineCart.GameStates.FruitsSummary ||
                cart.deathTimer > 0 || Field(cart,"respawnCounter") is int wait && wait > 0 || Field(cart,"reachedFinish") is true)
            {
                // 同关连续两次在相近位置失手才改跳法。死亡动画持续多帧，只记一次。
                if (cart.gameState != MineCart.GameStates.Ingame)
                    missedX = retryAt = 0;
                else if (lastX > 0 && cart.deathTimer > 0)
                {
                    if (missedX > 0 && Math.Abs(missedX-lastX) < 24) retryAt = lastX;
                    missedX = lastX;
                }
                lastX = 0;
                hold = 0;
                dropping = bouncing = false;
                return Array.Empty<Keys>();
            }
            if (cart.gameState != MineCart.GameStates.Ingame || cart.tileSize <= 0 ||
                Field(cart,"player") is not MineCart.MineCartCharacter player ||
                Field(cart,"_tracks") == null || Field(cart,"respawnCounter") is not int ||
                Field(cart,"reachedFinish") is not false) return null;
            if (!player.enabled || player.velocity.X <= 0) return Array.Empty<Keys>();
            lastX = player.position.X;
            if (player.forcedJumpTime > 0 && !bouncing)
            {
                // 弹簧只强制托住前一小段，随后需要继续按住才能越过远处的断轨。
                bouncing = true;
                hold = Plan(player, theme, true);
            }
            else if (player.IsGrounded())
            {
                dropping = bouncing = false;
                if (cart.isJumpPressed) { hold = 0; return Array.Empty<Keys>(); }
                hold = Plan(player, theme);
            }
            else if (!dropping && !cart.isJumpPressed && player.jumpGracePeriod > .025f && player.velocity.Y > 0)
                hold = 30;
            if (hold <= 0) return Array.Empty<Keys>();
            hold--;
            return Jump;
        }

        // 沿轨道中心与两轮探测。只调用轨道几何查询，不更新真实或复制出的游戏角色。
        private MineCart.Track Rail(Vector2 position)
        {
            for (int i=0; i<3; i++)
            {
                var sample = position;
                sample.X += i == 0 ? 0 : i == 1 ? 4 : -4;
                var tracks = cart.GetTracksForXPosition(sample.X);
                if (tracks == null) continue;
                foreach (var track in tracks)
                    if (track.CanLandHere(sample)) return track;
            }
            return null;
        }

        private bool Blocked(Vector2 p, float time)
        {
            var body = new Rectangle((int)p.X-4,(int)p.Y-12,8,12);
            foreach (var obstacle in hazards)
            {
                float t = time-obstacle.Start;
                if (t < 0) continue;
                var box = obstacle.Box;
                // 上升的毒气会在两帧间改变碰撞框，留出取整与生成时差。
                if (obstacle.Gravity < 0) box.Inflate(1,3);
                box.X += (int)(obstacle.Speed.X*t);
                if (body.Right <= box.Left || body.Left >= box.Right) continue;
                box.Y += (int)((obstacle.Speed.Y + obstacle.Gravity*t*.5f)*t);
                if (!body.Intersects(box)) continue;
                // 原版允许从上方踩到落石借力弹起。常规路线优先避开，重复失败时才尝试。
                if (obstacle.Boulder && RetryingGap && p.Y < box.Bottom-1) continue;
                return true;
            }
            return false;
        }

        private bool Roll(ref Vector2 p, float step, float time)
        {
            var track = Rail(p) ?? Rail(p+new Vector2(0,2));
            // 黏液上坡会把车速减半，尽量在碰上前起跳，免得追兵赶上。
            if (track == null || track.trackType == MineCart.Track.TrackType.SlimeUpSlope) return false;
            p.Y = track.GetYAtPoint(p.X);
            p.X += step;
            return !Blocked(p,time);
        }

        // 一次失误可能源于前一跳落点过低，只重算掉落点前两三跳的路线。
        private bool RetryingGap => retryAt > 0 && lastX <= retryAt && lastX >= retryAt-340;

        private int Plan(MineCart.MineCartCharacter player, int theme, bool bounce = false)
        {
            float dt = (float)(Game1.currentGameTime?.ElapsedGameTime.TotalSeconds ?? 0);
            if (dt < .008f || dt > .04f) dt = 1f/60;
            float factor = Speed?.GetValue(player) is float value && value > 0 ? value : 1;
            // 在史莱姆关，离开减速坡的第一帧就会恢复全速。
            float step = player.velocity.X * dt * (theme == MineCart.heavenlyArea ? 1 : factor);
            hazards.Clear();
            if (Field(cart,"_entities") is List<MineCart.Entity> entities)
                foreach (var e in entities)
                {
                    if (e is not MineCart.Obstacle obstacle || obstacle is MineCart.MushroomSpring || !e.IsActive() ||
                        e.position.X < player.position.X-60 || e.position.X > player.position.X+step*125+60) continue;
                    var box = obstacle.GetBounds();
                    // 落石按原版最高下落速度预判，反弹后的路径只作近似。
                    if (e is MineCart.FallingBoulder)
                        hazards.Add((box,new(0,96),0,0,true));
                    else if (e is MineCart.Bubble bubble)
                        hazards.Add((box,bubble._normalizedVelocity*bubble.moveSpeed,0,0,false));
                    else if (e is MineCart.NoxiousGas gas && GasVelocity?.GetValue(gas) is float rise)
                        hazards.Add((box,new(0,rise),0,-40,false));
                    else
                    {
                        hazards.Add((box,Vector2.Zero,0,0,false));
                        if (e is MineCart.NoxiousMushroom mushroom)
                            hazards.Add((new(box.X,box.Top-12,8,12),Vector2.Zero,mushroom.nextFire,-40,false));
                    }
                }
            var p = player.position;
            int count = 0;
            float movingEnd = 0;
            if (!bounce && RetryingGap)
            {
                // 地面速度或轨道高度会变，每帧按实际位置重新试跳，后轮离轨前必须起跳。
                var track = Rail(p);
                if (track is MineCart.BalanceTrack balance)
                {
                    movingEnd = balance.position.X+cart.tileSize+4;
                    foreach (var connected in balance.connectedTracks)
                        movingEnd = Math.Max(movingEnd,connected.position.X+cart.tileSize+4);
                    // 踩低第一块蘑菇，让下一块高出约四格。车一离地，两块蘑菇就停止升降。
                    if (p.X+step < movingEnd)
                        foreach (var other in balance.counterBalancedTracks)
                            if (other.position.X > balance.position.X && p.Y-other.position.Y < 65) return 0;
                }
                else if (track?.trackType == MineCart.Track.TrackType.SlimeUpSlope)
                    movingEnd = track.position.X+cart.tileSize+4;
            }
            while (count < runway.Length)
            {
                runway[count++] = p;
                if (movingEnd > 0 || bounce || !Roll(ref p, step,dt*count)) break;
            }
            if (count == runway.Length) return 0;
            float edge = Math.Max(p.X,movingEnd);
            float best = float.MinValue;
            int jump = 0;
            // 同时比较起跳点和松键时机。落在窄轨上时，要给下一跳留下足够的跑道。
            for (int delay=0; delay<count; delay++)
            {
                int first = bounce ? (int)Math.Ceiling(player.forcedJumpTime/dt) : 3;
                for (int frames=first; frames<=32; frames++)
                {
                    float score = Flight(player, runway[delay], frames, step, dt, edge, theme, delay, bounce);
                    if (score <= best) continue;
                    best = score;
                    jump = delay == 0 ? frames : 0;
                }
            }
            if (best == float.MinValue && movingEnd > p.X+step) return 0;
            // 高台前的低轨有时只能直接滑落。先确认落点，再放弃离轨后短暂的补跳机会。
            if (best == float.MinValue && count <= 2 && !bounce && movingEnd == 0 && RetryingGap &&
                Flight(player, p, 0, step, dt, edge, theme, count-1, false) > float.MinValue)
            {
                dropping = true;
                return 0;
            }
            return best == float.MinValue && count <= 2 ? 32 : jump;
        }

        private float Flight(MineCart.MineCartCharacter player, Vector2 p, int frames, float step,
                             float dt, float edge, int theme, int delay, bool bounce)
        {
            float velocity = bounce ? player.velocity.Y : -player.jumpStrength;
            float gravity = bounce ? player.gravity : 0, age = bounce ? player.jumpFloatDuration : 0;
            float terminal = theme == MineCart.waterArea ? 75 : player.maxFallSpeed;
            bool rising = frames > 0;
            if (!rising) velocity = terminal;
            for (int i=0; i<112; i++)
            {
                if (velocity >= 0 && Rail(p) is { } rail)
                {
                    if (p.X < edge+2) return float.MinValue;
                    p.Y = rail.GetYAtPoint(p.X);
                    int clear = 0;
                    bool margin = Rail(p-new Vector2(7,0)) != null;
                    while (clear < 14 && Roll(ref p,step,dt*(delay+i+clear+1))) clear++;
                    // 夕阳关的上下错轨可能都有落点，重试时优先给下一跳留足高度。
                    float heightCost = RetryingGap && theme == MineCart.sunsetArea ? .35f*p.Y : 0;
                    return clear*4 + (margin ? 6 : 0) - frames*.25f - heightCost;
                }
                if (rising && i == frames)
                {
                    rising = false;
                    gravity = 0;
                    velocity = Math.Max(-30,velocity);
                }
                age += dt;
                if (!rising) gravity += player.fallGravity*dt;
                else if (age < player.jumpFloatDuration) velocity = -player.jumpStrength*age/player.jumpFloatDuration;
                else if (velocity <= -60) gravity += player.jumpGravity*dt;
                else
                {
                    rising = false;
                    gravity = 0;
                    velocity = -30;
                }
                velocity += gravity*dt;
                p.X += step;
                p.Y += velocity*dt;
                if (Blocked(p,dt*(delay+i+1))) break;
                velocity = Math.Min(terminal,velocity);
            }
            return float.MinValue;
        }
    }
}
