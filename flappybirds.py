#!/usr/bin/env python3
import math, os, struct, wave
from random import randint
import pygame
from pygame.locals import *

W, H, FPS, SR = 568, 512, 60, 44100
DIR = os.path.dirname(os.path.abspath(__file__))
HS_FILE, SND = os.path.join(DIR, "flappybird_highscore.txt"), os.path.join(DIR, "sounds")
WHITE, DARK, GOLD, GREEN, BLUE, MUTED = (255,)*3, (22, 39, 58), (255, 214, 74), (76, 190, 105), (70, 116, 156), (218, 232, 239)
BW = BH = 32   # bird size
PW, PH = 80, 32  # pipe width, piece height


def tone(dur, f0, f1=None, vol=0.3, square=False):
    """Synthesize a 16-bit mono tone (frequency sweep f0 -> f1) as raw bytes."""
    f1, n, ph, out = f1 or f0, int(SR * dur), 0.0, bytearray()
    for i in range(n):
        ph += 2 * math.pi * (f0 + (f1 - f0) * i / n) / SR
        s = math.sin(ph)
        s = (1.0 if s >= 0 else -1.0) if square else s
        out += struct.pack("<h", int(s * vol * min(1, i / 530, (n - i) / 1985) * 32767))
    return bytes(out)


def make_assets():
    notes = [523.25, 659.25, 783.99, 659.25, 587.33, 698.46, 880.0, 698.46,
             523.25, 659.25, 783.99, 987.77, 880.0, 783.99, 659.25, 587.33] * 2
    files = {"flap": tone(.11, 560, 920), "score": tone(.2, 740, 1320, .25),
             "hit": tone(.36, 260, 55, .38), "click": tone(.06, 640, 420, .22),
             "music": b"".join(tone(.4, f, f, .12, True) + bytes(2 * int(SR * .05)) for f in notes)}
    os.makedirs(SND, exist_ok=True)
    for name, data in files.items():
        path = os.path.join(SND, name + ".wav")
        if not os.path.exists(path):
            with wave.open(path, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data)


class Bird:
    def __init__(self, imgs):
        self.x, self.y, self.climb, self.imgs = 50, H / 2 - BH / 2, 0, imgs
        self.masks = [pygame.mask.from_surface(i) for i in imgs]

    def flap(self): self.climb = 333.3

    def update(self):
        ms = 1000 / FPS
        if self.climb > 0:
            self.y -= 0.3 * ms * (1 - math.cos((1 - self.climb / 333.3) * math.pi))
            self.climb -= ms
        else:
            self.y += 0.18 * ms

    def frame(self): return int(pygame.time.get_ticks() % 500 >= 250)

    @property
    def rect(self): return Rect(self.x, self.y, BW, BH)


class Pipes:
    def __init__(self, end, body):
        self.x, self.counted = W - 1.0, False
        self.img = pygame.Surface((PW, H), SRCALPHA)
        total = int((H - 3 * BH - 3 * PH) / PH)
        bottom = randint(1, total)
        top = total - bottom
        for i in range(1, bottom + 1): self.img.blit(body, (0, H - i * PH))
        self.img.blit(end, (0, H - bottom * PH - PH))
        for i in range(top): self.img.blit(body, (0, i * PH))
        self.img.blit(end, (0, top * PH))
        self.mask = pygame.mask.from_surface(self.img)

    def hits(self, b):
        return self.mask.overlap(b.masks[b.frame()], (int(b.x - self.x), int(b.y))) is not None


def button(s, rect, label, font, fill, hover):
    pygame.draw.rect(s, tuple(min(255, c + 18) for c in fill) if hover else fill, rect, border_radius=10)
    pygame.draw.rect(s, WHITE, rect, 2, border_radius=10)
    t = font.render(label, True, WHITE)
    s.blit(t, t.get_rect(center=rect.center))


def main():
    pygame.mixer.pre_init(SR, -16, 1, 512)
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    pygame.display.set_caption("Flappy Bird")
    clock = pygame.time.Clock()
    img = {n: pygame.image.load(os.path.join(DIR, "images", f + ".png")).convert_alpha() for n, f in
           [("bg", "background"), ("end", "pipe_end"), ("body", "pipe_body"),
            ("up", "bird_wing_up"), ("down", "bird_wing_down")]}
    try:
        make_assets()
        sounds = {n: pygame.mixer.Sound(os.path.join(SND, n + ".wav")) for n in ("flap", "score", "hit", "click")}
        for s in sounds.values(): s.set_volume(0.55)
        pygame.mixer.music.load(os.path.join(SND, "music.wav"))
        pygame.mixer.music.set_volume(0.22)
    except (pygame.error, OSError):
        sounds = {}
    audio = bool(sounds)

    big, med, body, small = (pygame.font.SysFont(None, s, bold=b) for s, b in [(58, 1), (38, 1), (25, 0), (20, 0)])
    try:
        best = max(0, int(open(HS_FILE).read().strip()))
    except (OSError, ValueError):
        best = 0

    def say(font, text, y, color=WHITE):
        t = font.render(text, True, color)
        screen.blit(t, (W // 2 - t.get_width() // 2, y))

    def play(name):
        if audio and name in sounds: sounds[name].play()

    def overlay(alpha):
        o = pygame.Surface((W, H), SRCALPHA)
        o.fill((12, 25, 40, alpha))
        screen.blit(o, (0, 0))

    def panel(rect, border, radius):
        pygame.draw.rect(screen, DARK, rect, border_radius=radius)
        pygame.draw.rect(screen, border, rect, 3, border_radius=radius)

    play_btn, retry_btn, home_btn = Rect(W // 2 - 90, 230, 180, 52), Rect(W // 2 - 90, 302, 180, 52), Rect(W // 2 - 90, 370, 180, 45)
    state, paused, score, frames, pipes, bird = "menu", False, 0, 0, [], None

    def start():
        nonlocal state, paused, score, frames, pipes, bird
        state, paused, score, frames, pipes, bird = "playing", False, 0, 0, [], Bird((img["up"], img["down"]))

    while True:
        clock.tick(FPS)
        mouse = pygame.mouse.get_pos()
        for e in pygame.event.get():
            key = e.key if e.type == KEYDOWN else None
            click = e.type == MOUSEBUTTONUP and e.button == 1
            if e.type == QUIT or (key == K_ESCAPE and state == "menu"):
                pygame.quit()
                print("Game closed. Score: %i | Best: %i" % (score, best))
                return
            if key == K_ESCAPE: state = "menu"
            elif key == K_m and sounds: audio = not audio
            elif state == "menu":
                if (click and play_btn.collidepoint(e.pos)) or key in (K_RETURN, K_SPACE): play("click"); start()
            elif state == "playing":
                if key in (K_p, K_PAUSE): paused = not paused
                elif click or key in (K_UP, K_SPACE, K_RETURN): bird.flap(); play("flap")
            elif state == "game_over":
                if (click and retry_btn.collidepoint(e.pos)) or key in (K_r, K_RETURN, K_SPACE): play("click"); start()
                elif (click and home_btn.collidepoint(e.pos)) or key == K_h: play("click"); state = "menu"

        if state == "playing" and not paused:
            if frames % int(FPS * 3) == 0: pipes.append(Pipes(img["end"], img["body"]))
            pipes = [p for p in pipes if p.x > -PW]
            for p in pipes: p.x -= 0.18 * 1000 / FPS
            bird.update()
            if any(p.hits(bird) for p in pipes) or not 0 < bird.y < H - BH:
                state = "game_over"; play("hit")
            else:
                for p in pipes:
                    if p.x + PW < bird.x and not p.counted:
                        p.counted, score = True, score + 1
                        play("score")
            if score > best:
                best = score
                try: open(HS_FILE, "w").write(str(best))
                except OSError: pass
            frames += 1

        if audio and state == "playing" and not pygame.mixer.music.get_busy(): pygame.mixer.music.play(-1)
        elif (not audio or state != "playing") and pygame.mixer.get_init() and pygame.mixer.music.get_busy(): pygame.mixer.music.stop()

        screen.blit(img["bg"], (0, 0)); screen.blit(img["bg"], (W / 2, 0))
        if state in ("playing", "game_over"):
            for p in pipes: screen.blit(p.img, (p.x, 0))
            screen.blit(img["up" if bird.frame() == 0 else "down"], bird.rect)
            say(med, str(score), 20)
            say(small, "BEST  %02d" % best, 59)
            if paused:
                overlay(150); say(big, "PAUSED", 185, GOLD); say(body, "Press P to continue", 240, MUTED)
            if state == "game_over":
                overlay(165); panel(Rect(26, 105, W - 52, 335), GOLD, 18)
                say(big, "GAME OVER", 130, GOLD); say(body, "Nice flight! Try to beat your best.", 198, MUTED)
                say(med, "SCORE  %02d" % score, 240)
                button(screen, retry_btn, "RETRY", body, GREEN, retry_btn.collidepoint(mouse))
                button(screen, home_btn, "HOME", body, BLUE, home_btn.collidepoint(mouse))
        else:
            overlay(105); panel(Rect(25, 80, W - 50, 350), WHITE, 20)
            say(big, "FLAPPY BIRD", 108, GOLD); say(body, "Fly through the pipes and chase a new high score!", 180, MUTED)
            button(screen, play_btn, "PLAY", body, GREEN, play_btn.collidepoint(mouse))
            say(body, "BEST SCORE  %02d" % best, 305)
            say(small, "SPACE / UP / CLICK  -  P pause  -  M sound  -  ESC menu", 382, MUTED)
        t = small.render("SOUND ON  [M]" if audio else "SOUND OFF  [M]", True, MUTED)
        screen.blit(t, (W - t.get_width() - 10, H - 26))
        pygame.display.flip()


if __name__ == "__main__":
    main()