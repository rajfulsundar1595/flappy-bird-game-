#! /usr/bin/env python3
import math
import os
import struct
import wave
from collections import deque
from random import randint

import pygame
from pygame.locals import *


FPS = 60
ANIMATION_SPEED = 0.18
WIN_WIDTH = 284 * 2
WIN_HEIGHT = 512
HIGH_SCORE_FILE = os.path.join(os.path.dirname(__file__), "flappybird_highscore.txt")
SOUND_DIR = os.path.join(os.path.dirname(__file__), "sounds")
SAMPLE_RATE = 44100

# A small palette used by the menu and overlays.
WHITE = (255, 255, 255)
DARK = (22, 39, 58)
DARKER = (12, 25, 40)
GOLD = (255, 214, 74)
GREEN = (76, 190, 105)
RED = (224, 85, 78)
MUTED = (218, 232, 239)


def _write_wav(path, samples):
    """Write normalized mono samples as a 16-bit WAV file."""
    with wave.open(path, "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(SAMPLE_RATE)
        frames = b"".join(struct.pack("<h", max(-32767, min(32767, int(sample * 32767))))
                         for sample in samples)
        audio_file.writeframes(frames)


def _make_tone(duration, start_frequency, end_frequency=None, volume=0.35,
               wave_shape="sine"):
    """Create a short synthesized effect; this keeps the game self-contained."""
    end_frequency = start_frequency if end_frequency is None else end_frequency
    count = max(1, int(SAMPLE_RATE * duration))
    samples = []
    phase = 0.0
    for index in range(count):
        progress = index / count
        frequency = start_frequency + (end_frequency - start_frequency) * progress
        phase += 2 * math.pi * frequency / SAMPLE_RATE
        if wave_shape == "square":
            signal = 1.0 if math.sin(phase) >= 0 else -1.0
        else:
            signal = math.sin(phase)
        attack = min(1.0, index / max(1, SAMPLE_RATE * 0.012))
        release = min(1.0, (count - index) / max(1, SAMPLE_RATE * 0.045))
        samples.append(signal * volume * attack * release)
    return samples


def _make_background_music():
    """Create a bright, looping 8-bit melody with a soft bass line."""
    bpm = 132
    beat = 60.0 / bpm
    # C-major melody, repeated twice to make a smooth 16-second loop.
    melody = [
        523.25, 659.25, 783.99, 659.25, 587.33, 698.46, 880.00, 698.46,
        523.25, 659.25, 783.99, 987.77, 880.00, 783.99, 659.25, 587.33,
    ] * 2
    total_samples = int(len(melody) * beat * SAMPLE_RATE)
    samples = [0.0] * total_samples
    for note_index, frequency in enumerate(melody):
        start = int(note_index * beat * SAMPLE_RATE)
        note = _make_tone(beat * 0.88, frequency, frequency, 0.14, "square")
        for offset, sample in enumerate(note):
            if start + offset < total_samples:
                samples[start + offset] += sample
        bass_frequency = frequency / 2
        bass = _make_tone(beat * 0.92, bass_frequency, bass_frequency, 0.08)
        for offset, sample in enumerate(bass):
            if start + offset < total_samples:
                samples[start + offset] += sample
    return samples


def ensure_sound_assets():
    """Create lightweight WAV assets on first run, without external downloads."""
    os.makedirs(SOUND_DIR, exist_ok=True)
    assets = {
        "flap.wav": _make_tone(0.11, 560, 920, 0.30),
        "score.wav": _make_tone(0.10, 740, 980, 0.25) +
                     _make_tone(0.12, 980, 1320, 0.24),
        "hit.wav": _make_tone(0.36, 260, 55, 0.38),
        "click.wav": _make_tone(0.06, 640, 420, 0.22),
        "music.wav": _make_background_music(),
    }
    for filename, samples in assets.items():
        path = os.path.join(SOUND_DIR, filename)
        if not os.path.exists(path):
            _write_wav(path, samples)


def load_audio():
    """Load audio safely; returning disabled audio is valid on systems without a mixer."""
    try:
        ensure_sound_assets()
        sounds = {
            name: pygame.mixer.Sound(os.path.join(SOUND_DIR, filename))
            for name, filename in {
                "flap": "flap.wav", "score": "score.wav", "hit": "hit.wav",
                "click": "click.wav",
            }.items()
        }
        for sound in sounds.values():
            sound.set_volume(0.55)
        pygame.mixer.music.load(os.path.join(SOUND_DIR, "music.wav"))
        pygame.mixer.music.set_volume(0.22)
        return sounds, True
    except (pygame.error, OSError, ValueError):
        return {}, False


class Bird(pygame.sprite.Sprite):
    """The player-controlled bird."""

    WIDTH = HEIGHT = 32
    SINK_SPEED = 0.18
    CLIMB_SPEED = 0.3
    CLIMB_DURATION = 333.3

    def __init__(self, x, y, msec_to_climb, images):
        super(Bird, self).__init__()
        self.x, self.y = x, y
        self.msec_to_climb = msec_to_climb
        self._img_wingup, self._img_wingdown = images
        self._mask_wingup = pygame.mask.from_surface(self._img_wingup)
        self._mask_wingdown = pygame.mask.from_surface(self._img_wingdown)

    def update(self, delta_frames=1):
        if self.msec_to_climb > 0:
            frac_climb_done = 1 - self.msec_to_climb / Bird.CLIMB_DURATION
            self.y -= (Bird.CLIMB_SPEED * frames_to_msec(delta_frames) *
                       (1 - math.cos(frac_climb_done * math.pi)))
            self.msec_to_climb -= frames_to_msec(delta_frames)
        else:
            self.y += Bird.SINK_SPEED * frames_to_msec(delta_frames)

    @property
    def image(self):
        return (self._img_wingup if pygame.time.get_ticks() % 500 >= 250
                else self._img_wingdown)

    @property
    def mask(self):
        return (self._mask_wingup if pygame.time.get_ticks() % 500 >= 250
                else self._mask_wingdown)

    @property
    def rect(self):
        return Rect(self.x, self.y, Bird.WIDTH, Bird.HEIGHT)


class PipePair(pygame.sprite.Sprite):
    """A top and bottom pipe with a gap between them."""

    WIDTH = 80
    PIECE_HEIGHT = 32
    ADD_INTERVAL = 3000

    def __init__(self, pipe_end_img, pipe_body_img):
        self.x = float(WIN_WIDTH - 1)
        self.score_counted = False
        self.image = pygame.Surface((PipePair.WIDTH, WIN_HEIGHT), SRCALPHA)
        self.image.fill((0, 0, 0, 0))

        total_pipe_body_pieces = int(
            (WIN_HEIGHT - 3 * Bird.HEIGHT - 3 * PipePair.PIECE_HEIGHT)
            / PipePair.PIECE_HEIGHT
        )
        self.bottom_pieces = randint(1, total_pipe_body_pieces)
        self.top_pieces = total_pipe_body_pieces - self.bottom_pieces

        for i in range(1, self.bottom_pieces + 1):
            self.image.blit(pipe_body_img,
                            (0, WIN_HEIGHT - i * PipePair.PIECE_HEIGHT))
        bottom_pipe_end_y = WIN_HEIGHT - self.bottom_height_px
        self.image.blit(pipe_end_img,
                        (0, bottom_pipe_end_y - PipePair.PIECE_HEIGHT))

        for i in range(self.top_pieces):
            self.image.blit(pipe_body_img, (0, i * PipePair.PIECE_HEIGHT))
        self.image.blit(pipe_end_img, (0, self.top_height_px))

        self.top_pieces += 1
        self.bottom_pieces += 1
        self.mask = pygame.mask.from_surface(self.image)

    @property
    def top_height_px(self):
        return self.top_pieces * PipePair.PIECE_HEIGHT

    @property
    def bottom_height_px(self):
        return self.bottom_pieces * PipePair.PIECE_HEIGHT

    @property
    def visible(self):
        return -PipePair.WIDTH < self.x < WIN_WIDTH

    @property
    def rect(self):
        return Rect(self.x, 0, PipePair.WIDTH, PipePair.PIECE_HEIGHT)

    def update(self, delta_frames=1):
        self.x -= ANIMATION_SPEED * frames_to_msec(delta_frames)

    def collides_with(self, bird):
        return pygame.sprite.collide_mask(self, bird)


def load_images():
    """Load the original image assets from the local images directory."""
    def load_image(img_file_name):
        file_name = os.path.join(os.path.dirname(__file__), "images", img_file_name)
        img = pygame.image.load(file_name)
        return img.convert_alpha() if img.get_alpha() is not None else img.convert()

    return {
        "background": load_image("background.png"),
        "pipe-end": load_image("pipe_end.png"),
        "pipe-body": load_image("pipe_body.png"),
        "bird-wingup": load_image("bird_wing_up.png"),
        "bird-wingdown": load_image("bird_wing_down.png"),
    }


def frames_to_msec(frames, fps=FPS):
    return 1000.0 * frames / fps


def msec_to_frames(milliseconds, fps=FPS):
    return fps * milliseconds / 1000.0


def load_high_score():
    try:
        with open(HIGH_SCORE_FILE, "r", encoding="utf-8") as score_file:
            return max(0, int(score_file.read().strip()))
    except (OSError, ValueError):
        return 0


def save_high_score(score):
    try:
        with open(HIGH_SCORE_FILE, "w", encoding="utf-8") as score_file:
            score_file.write(str(score))
    except OSError:
        # A read-only folder should not prevent the game from running.
        pass


def draw_centered_text(surface, font, text, y, color=WHITE):
    rendered = font.render(text, True, color)
    surface.blit(rendered, (WIN_WIDTH // 2 - rendered.get_width() // 2, y))
    return rendered.get_rect(center=(WIN_WIDTH // 2, y + rendered.get_height() // 2))


def draw_button(surface, rect, label, font, fill, hover=False):
    color = tuple(min(255, channel + 18) for channel in fill) if hover else fill
    pygame.draw.rect(surface, color, rect, border_radius=10)
    pygame.draw.rect(surface, WHITE, rect, width=2, border_radius=10)
    text = font.render(label, True, WHITE)
    surface.blit(text, (rect.centerx - text.get_width() // 2,
                        rect.centery - text.get_height() // 2))


def draw_background(display_surface, background):
    display_surface.blit(background, (0, 0))
    display_surface.blit(background, (WIN_WIDTH / 2, 0))


def draw_overlay(surface, alpha=145):
    overlay = pygame.Surface((WIN_WIDTH, WIN_HEIGHT), SRCALPHA)
    overlay.fill((DARKER[0], DARKER[1], DARKER[2], alpha))
    surface.blit(overlay, (0, 0))


def draw_audio_status(surface, font, enabled):
    """Show the current audio state so the player knows what M will do."""
    label = "SOUND ON  [M]" if enabled else "SOUND OFF  [M]"
    color = MUTED if enabled else (180, 190, 198)
    text = font.render(label, True, color)
    surface.blit(text, (WIN_WIDTH - text.get_width() - 10, WIN_HEIGHT - 26))


def main():
    # Some systems do not have an audio device. The game still works there.
    pygame.mixer.pre_init(SAMPLE_RATE, -16, 1, 512)
    pygame.init()
    display_surface = pygame.display.set_mode((WIN_WIDTH, WIN_HEIGHT))
    pygame.display.set_caption("Flappy Bird")
    clock = pygame.time.Clock()
    images = load_images()
    sounds, audio_enabled = load_audio()

    title_font = pygame.font.SysFont(None, 58, bold=True)
    large_font = pygame.font.SysFont(None, 42, bold=True)
    score_font = pygame.font.SysFont(None, 38, bold=True)
    body_font = pygame.font.SysFont(None, 25)
    small_font = pygame.font.SysFont(None, 20)

    bird_images = (images["bird-wingup"], images["bird-wingdown"])
    high_score = load_high_score()
    state = "menu"
    paused = False
    done = False
    score = 0
    frame_clock = 0
    pipes = deque()
    bird = None
    mouse_pos = (0, 0)
    play_button = Rect(WIN_WIDTH // 2 - 90, 230, 180, 52)
    retry_button = Rect(WIN_WIDTH // 2 - 90, 302, 180, 52)
    home_button = Rect(WIN_WIDTH // 2 - 90, 370, 180, 45)

    def play_sound(name):
        if audio_enabled and name in sounds:
            sounds[name].play()

    def start_music():
        if audio_enabled:
            pygame.mixer.music.play(-1)

    def stop_music():
        if audio_enabled:
            pygame.mixer.music.stop()

    def reset_game():
        nonlocal bird, pipes, score, frame_clock, paused
        bird = Bird(50, int(WIN_HEIGHT / 2 - Bird.HEIGHT / 2),
                    Bird.CLIMB_DURATION, bird_images)
        pipes = deque()
        score = 0
        frame_clock = 0
        paused = False

    def start_game():
        nonlocal state
        reset_game()
        state = "playing"
        start_music()

    start_music()

    while not done:
        clock.tick(FPS)
        mouse_pos = pygame.mouse.get_pos()

        for event in pygame.event.get():
            if event.type == QUIT:
                done = True
                continue
            if event.type == KEYDOWN and event.key == K_ESCAPE:
                if state == "menu":
                    done = True
                else:
                    state = "menu"
                    paused = False
                continue

            if event.type == KEYDOWN and event.key == K_m:
                if not sounds:
                    continue
                audio_enabled = not audio_enabled
                if audio_enabled:
                    start_music()
                else:
                    stop_music()
                continue

            if state == "menu":
                if (event.type == MOUSEBUTTONUP and event.button == 1 and
                        play_button.collidepoint(event.pos)):
                    play_sound("click")
                    start_game()
                elif event.type == KEYDOWN and event.key in (K_RETURN, K_SPACE):
                    start_game()

            elif state == "playing":
                if event.type == KEYDOWN and event.key in (K_p, K_PAUSE):
                    paused = not paused
                elif event.type == MOUSEBUTTONUP and event.button == 1:
                    bird.msec_to_climb = Bird.CLIMB_DURATION
                    play_sound("flap")
                elif event.type == KEYDOWN and event.key in (K_UP, K_SPACE, K_RETURN):
                    bird.msec_to_climb = Bird.CLIMB_DURATION
                    play_sound("flap")

            elif state == "game_over":
                if (event.type == MOUSEBUTTONUP and event.button == 1 and
                        retry_button.collidepoint(event.pos)):
                    play_sound("click")
                    start_game()
                elif (event.type == MOUSEBUTTONUP and event.button == 1 and
                      home_button.collidepoint(event.pos)):
                    play_sound("click")
                    state = "menu"
                    start_music()
                elif event.type == KEYDOWN and event.key in (K_r, K_RETURN, K_SPACE):
                    play_sound("click")
                    start_game()
                elif event.type == KEYDOWN and event.key == K_h:
                    state = "menu"
                    start_music()

        if state == "playing" and not paused:
            pipe_interval_frames = int(msec_to_frames(PipePair.ADD_INTERVAL))
            if frame_clock % pipe_interval_frames == 0:
                pipes.append(PipePair(images["pipe-end"], images["pipe-body"]))

            while pipes and not pipes[0].visible:
                pipes.popleft()
            for pipe in pipes:
                pipe.update()

            bird.update()
            pipe_collision = any(pipe.collides_with(bird) for pipe in pipes)
            if pipe_collision or bird.y <= 0 or bird.y >= WIN_HEIGHT - Bird.HEIGHT:
                state = "game_over"
                stop_music()
                play_sound("hit")
                if score > high_score:
                    high_score = score
                    save_high_score(high_score)
            else:
                for pipe in pipes:
                    if pipe.x + PipePair.WIDTH < bird.x and not pipe.score_counted:
                        score += 1
                        pipe.score_counted = True
                        play_sound("score")
                        if score > high_score:
                            high_score = score
                            save_high_score(high_score)
            frame_clock += 1

        draw_background(display_surface, images["background"])
        if state == "playing" or state == "game_over":
            for pipe in pipes:
                display_surface.blit(pipe.image, pipe.rect)
            display_surface.blit(bird.image, bird.rect)

            # HUD: score is always visible, with the best score underneath.
            score_label = score_font.render(str(score), True, WHITE)
            display_surface.blit(score_label,
                                (WIN_WIDTH // 2 - score_label.get_width() // 2, 20))
            best_label = small_font.render("BEST  %02d" % high_score, True, WHITE)
            display_surface.blit(best_label,
                                (WIN_WIDTH // 2 - best_label.get_width() // 2, 59))
            draw_audio_status(display_surface, small_font, audio_enabled)

            if paused and state == "playing":
                draw_overlay(display_surface, 150)
                draw_centered_text(display_surface, large_font, "PAUSED", 185, GOLD)
                draw_centered_text(display_surface, body_font,
                                   "Press P to continue", 240, MUTED)

            if state == "game_over":
                draw_overlay(display_surface, 165)
                panel = Rect(26, 105, WIN_WIDTH - 52, 335)
                pygame.draw.rect(display_surface, DARK, panel, border_radius=18)
                pygame.draw.rect(display_surface, GOLD, panel, width=3, border_radius=18)
                draw_centered_text(display_surface, title_font, "GAME OVER", 130, GOLD)
                draw_centered_text(display_surface, body_font,
                                   "Nice flight! Try to beat your best.", 198, MUTED)
                result = large_font.render("SCORE  %02d" % score, True, WHITE)
                display_surface.blit(result,
                                     (WIN_WIDTH // 2 - result.get_width() // 2, 240))
                draw_button(display_surface, retry_button, "RETRY", body_font,
                            GREEN, retry_button.collidepoint(mouse_pos))
                draw_button(display_surface, home_button, "HOME", body_font,
                            (70, 116, 156), home_button.collidepoint(mouse_pos))

        elif state == "menu":
            draw_overlay(display_surface, 105)
            panel = Rect(25, 80, WIN_WIDTH - 50, 350)
            pygame.draw.rect(display_surface, DARK, panel, border_radius=20)
            pygame.draw.rect(display_surface, WHITE, panel, width=2, border_radius=20)
            draw_centered_text(display_surface, title_font, "FLAPPY BIRD", 108, GOLD)
            draw_centered_text(display_surface, body_font,
                               "Fly through the pipes and chase a new high score!",
                               180, MUTED)
            draw_button(display_surface, play_button, "PLAY", body_font, GREEN,
                        play_button.collidepoint(mouse_pos))
            best = body_font.render("BEST SCORE  %02d" % high_score, True, WHITE)
            display_surface.blit(best, (WIN_WIDTH // 2 - best.get_width() // 2, 305))
            draw_centered_text(display_surface, small_font,
                               "SPACE / UP / CLICK  •  P pause  •  M sound  •  ESC menu",
                               382, MUTED)
            draw_audio_status(display_surface, small_font, audio_enabled)

        pygame.display.flip()

    pygame.quit()
    print("Game closed. Score: %i | Best: %i" % (score, high_score))


if __name__ == "__main__":
    main()
