import os
import subprocess
import tempfile
from pathlib import Path

import pygame


def timestamp_to_seconds(timestamp):
    minutes, seconds = timestamp.split(":")
    return int(minutes) * 60 + float(seconds)


class NarratedVideoPlayer:
    def __init__(self):
        self.narration_dir = Path(__file__).resolve().parent
        self.video_path = self.narration_dir.parent / "52APLGames.mp4"
        self.ffmpeg_dir = Path(r"D:\ffmpeg\bin")
        self.window_size = (1280, 720)
        self.frame_rate = "60000/1001"
        self.frames_per_second = 60000 / 1001
        self.frame_bytes = self.window_size[0] * self.window_size[1] * 3
        self.video_volume = 1.0
        self.narration_volume = 1.0
        self.schedule = [
            ("0:00", ["apl1.1.mp3", "apl1.2.mp3"]),
            ("0:23", ["apl2.mp3"]),
            ("0:55", ["apl3.mp3"]),
            ("1:17", ["apl4.mp3"]),
            ("1:46", ["apl5.mp3"]),
            ("1:55", ["apl6.mp3"]),
        ]
        self.screen = None
        self.frames_shown = 0
        self.video_finished = False
        self.started = False
        self.paused = False
        self.running = True

    def clip_duration(self, clip_path):
        result = subprocess.run(
            [
                str(self.ffmpeg_dir / "ffprobe.exe"),
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "csv=p=0",
                str(clip_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return float(result.stdout)

    def timed_clips(self):
        clips = []
        for timestamp, clip_names in self.schedule:
            start = timestamp_to_seconds(timestamp)
            for clip_name in clip_names:
                clip_path = self.narration_dir / clip_name
                clips.append((start, clip_path))
                start += self.clip_duration(clip_path)
        return clips

    def audio_mix_filter(self, clips):
        audio_format = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
        chains = [f"[0:a]{audio_format},volume={self.video_volume}[video_audio]"]
        labels = ["[video_audio]"]
        for input_index, (start, _) in enumerate(clips, start=1):
            label = f"[clip{input_index}]"
            delay_ms = round(start * 1000)
            chains.append(
                f"[{input_index}:a]{audio_format},volume={self.narration_volume},"
                f"adelay={delay_ms}:all=1{label}"
            )
            labels.append(label)
        chains.append(
            f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
            "alimiter=limit=0.95:level=0[mixed_audio]"
        )
        return ";".join(chains)

    def mix_audio(self, output_path):
        clips = self.timed_clips()
        command = [
            str(self.ffmpeg_dir / "ffmpeg.exe"),
            "-nostdin", "-v", "error", "-y",
            "-i", str(self.video_path),
        ]
        for _, clip_path in clips:
            command += ["-i", str(clip_path)]
        command += [
            "-filter_complex", self.audio_mix_filter(clips),
            "-map", "[mixed_audio]",
            "-c:a", "pcm_s16le",
            str(output_path),
        ]
        subprocess.run(command, check=True)

    def open_video_decoder(self):
        width, height = self.window_size
        return subprocess.Popen(
            [
                str(self.ffmpeg_dir / "ffmpeg.exe"),
                "-nostdin", "-v", "fatal",
                "-i", str(self.video_path),
                "-an",
                "-vf", f"fps={self.frame_rate},scale={width}:{height}",
                "-pix_fmt", "rgb24",
                "-f", "rawvideo", "pipe:1",
            ],
            stdout=subprocess.PIPE,
            bufsize=self.frame_bytes,
        )

    def show_frames_until(self, target_frame_count, frame_stream):
        latest_frame = None
        while self.frames_shown < target_frame_count and not self.video_finished:
            frame = frame_stream.read(self.frame_bytes)
            if len(frame) < self.frame_bytes:
                self.video_finished = True
            else:
                latest_frame = frame
                self.frames_shown += 1
        if latest_frame is not None:
            self.screen.blit(pygame.image.frombuffer(latest_frame, self.window_size, "RGB"), (0, 0))
        pygame.display.flip()

    def start(self):
        self.started = True
        pygame.mixer.music.play()

    def toggle_pause(self):
        self.paused = not self.paused
        if self.paused:
            pygame.mixer.music.pause()
        else:
            pygame.mixer.music.unpause()

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and not self.started:
                self.start()
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_q, pygame.K_ESCAPE):
                    self.running = False
                elif event.key == pygame.K_f:
                    pygame.display.toggle_fullscreen()
                elif event.key == pygame.K_SPACE and self.started:
                    self.toggle_pause()

    def update(self, frame_stream):
        if not self.started or self.paused:
            pygame.display.flip()
            return
        if not pygame.mixer.music.get_busy():
            self.running = False
            return
        elapsed_seconds = max(0, pygame.mixer.music.get_pos()) / 1000
        self.show_frames_until(int(elapsed_seconds * self.frames_per_second) + 1, frame_stream)

    def open_window(self):
        os.environ["SDL_MOUSE_FOCUS_CLICKTHROUGH"] = "1"
        pygame.mixer.init(frequency=48000, size=-16, channels=2, buffer=1024)
        pygame.init()
        self.screen = pygame.display.set_mode(self.window_size, pygame.SCALED)
        pygame.display.set_caption(self.video_path.stem)
        pygame.mouse.set_visible(False)

    def play(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            mixed_audio_path = Path(temp_dir) / "narrated.wav"
            self.mix_audio(mixed_audio_path)
            decoder = self.open_video_decoder()
            try:
                self.open_window()
                pygame.mixer.music.load(str(mixed_audio_path))
                self.show_frames_until(1, decoder.stdout)
                clock = pygame.time.Clock()
                while self.running:
                    self.handle_events()
                    self.update(decoder.stdout)
                    clock.tick(60)
            finally:
                pygame.time.wait(3000)
                pygame.quit()
                decoder.terminate()
                decoder.wait()


if __name__ == "__main__":
    NarratedVideoPlayer().play()
