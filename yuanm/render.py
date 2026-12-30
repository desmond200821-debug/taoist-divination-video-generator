"""Render local templates with FFmpeg and optional HTTPS GPT-SoVITS speech."""
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFont


def executable(name: str) -> str:
    value = os.environ.get(name.upper()) or shutil.which(name)
    if not value:
        raise RuntimeError(f"找不到 {name}，请安装 FFmpeg 并加入 PATH")
    return value


def run(args: list[str], cancel: threading.Event) -> bytes:
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errors)
        try:
            while True:
                if cancel.is_set():
                    raise RuntimeError("任务已取消")
                try:
                    output, _ = process.communicate(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if process.returncode:
                errors.seek(0)
                raise RuntimeError(errors.read().decode("utf-8", "replace")[-1500:])
            return output
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def font(size: int):
    candidates = [os.environ.get("FONT_PATH"), "C:/Windows/Fonts/msyh.ttc",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                  "/System/Library/Fonts/PingFang.ttc"]
    for path in candidates:
        if path and Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def templates(root: Path) -> dict:
    result = {"demo": {"label": "内置演示", "video": None}}
    if root.exists():
        for folder in sorted(root.iterdir()):
            if folder.is_dir() and not folder.is_symlink() and (folder / "video.mp4").is_file():
                if folder.name != "demo":
                    result[folder.name] = {"label": folder.name, "video": folder / "video.mp4"}
    return result


def speech(text: str, dest: Path):
    endpoint = os.environ.get("TTS_URL", "")
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.query or parsed.fragment or parsed.username:
        raise ValueError("TTS_URL 必须使用 HTTPS")
    ref = os.environ.get("TTS_REF_AUDIO", "")
    if not ref:
        raise ValueError("请设置 TTS_REF_AUDIO 为 TTS 服务可读取的参考音频路径")
    payload = {"text": text, "text_lang": "zh", "ref_audio_path": ref,
               "prompt_text": os.environ.get("TTS_PROMPT_TEXT", ""),
               "prompt_lang": "zh", "media_type": "wav", "streaming_mode": False}
    request = urllib.request.Request(endpoint.rstrip("/") + "/tts",
                data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    # Default TLS verification is always enabled.
    class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if urlparse(newurl).scheme != "https":
                raise ValueError("拒绝降级至 HTTP")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(HTTPSRedirect(),
                  urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(request, timeout=180) as response:
        data = response.read(64 * 1024 * 1024 + 1)
    if len(data) > 64 * 1024 * 1024 or data[:4] != b"RIFF":
        raise RuntimeError("TTS 未返回有效 WAV")
    dest.write_bytes(data)


def render(data: dict, root: Path, output: Path, cancel: threading.Event):
    ffmpeg, ffprobe = executable("ffmpeg"), executable("ffprobe")
    selected = templates(root).get(data["template"])
    if selected is None:
        raise ValueError("模板不存在")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        temp = Path(temp)
        video = selected["video"]
        if video:
            info = json.loads(run([ffprobe, "-v", "error", "-show_streams", "-show_format",
                                   "-of", "json", str(video)], cancel))
            stream = next(s for s in info["streams"] if s["codec_type"] == "video")
            w, h = int(stream["width"]), int(stream["height"])
            duration = float(info["format"]["duration"])
            audio = any(s["codec_type"] == "audio" for s in info["streams"])
            inputs = ["-i", str(video)]
        else:
            w, h, duration, audio = 960, 540, 6.0, False
            background = Image.new("RGB", (w, h), "#15263c")
            draw = ImageDraw.Draw(background)
            for x in range(0, w, 32):
                draw.line((x, 0, x + 180, h), fill="#223b54", width=2)
            background.save(temp / "background.png")
            inputs = ["-loop", "1", "-framerate", "25", "-i", str(temp / "background.png")]
        overlay = Image.new("RGBA", (w, h))
        draw = ImageDraw.Draw(overlay)
        lines = [data["name"], data["birthday"], data["date"]]
        size = max(12, min(w // 16, h // 12))
        face = font(size)
        content = "\n".join(lines)
        box = draw.multiline_textbbox((0, 0), content, font=face, spacing=10, align="center")
        tw, th = box[2] - box[0], box[3] - box[1]
        if tw > w - 32 or th > h - 32:
            raise ValueError("文字超出画面，请缩短输入")
        x, y = (w - tw) // 2, (h - th) // 2
        draw.rounded_rectangle((x-16, y-16, x+tw+16, y+th+16), radius=12, fill=(10, 20, 32, 185))
        draw.multiline_text((x-box[0], y-box[1]), content, font=face, spacing=10,
                            align="center", fill="white")
        overlay.save(temp / "overlay.png")
        inputs += ["-i", str(temp / "overlay.png")]
        if data.get("speak"):
            speech(f'{data["name"]}你好。生日是{data["birthday"]}。今天是{data["date"]}。', temp / "speech.wav")
            inputs += ["-i", str(temp / "speech.wav")]
            audio_filter = "[0:a][2:a]amix=inputs=2:duration=first[a]" if audio else "[2:a]anull[a]"
        else:
            audio_filter = "[0:a]anull[a]" if audio else ""
        filters = "[0:v][1:v]overlay=0:0,format=yuv420p[v]"
        if audio_filter:
            filters += ";" + audio_filter
        args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs,
                "-filter_complex", filters, "-map", "[v]"]
        if audio_filter:
            args += ["-map", "[a]", "-c:a", "aac"]
        args += ["-t", str(duration), "-c:v", "libx264", "-threads", "2",
                 "-preset", "fast", "-movflags", "+faststart", str(temp / "result.mp4")]
        run(args, cancel)
        if cancel.is_set():
            raise RuntimeError("任务已取消")
        shutil.move(str(temp / "result.mp4"), output)
