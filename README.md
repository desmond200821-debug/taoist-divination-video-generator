# 中国道教占卜视频生成器

**English** · Chinese Taoist Divination Video Generator  
**日本語** · 中国道教占い動画ジェネレーター  
**한국어** · 중국 도교 점술 영상 생성기  
**Français** · Générateur vidéo de divination taoïste chinoise  
**Deutsch** · Generator für Videos zur chinesischen taoistischen Wahrsagerei  
**Español** · Generador de vídeos de adivinación taoísta china

Local HTTPS video composition tool with optional GPT-SoVITS speech. The current implementation overlays user-provided text and can synthesize speech when configured. It does not calculate divination results.

本地 HTTPS 视频合成工具。选择模板，输入姓名、生日和日期，生成带文字的视频。可选接入 GPT-SoVITS 的 HTTPS 推理接口生成语音。

## 从零运行

需要 Python 3.11 或更新版本，以及包含 `libx264` 的 FFmpeg 和 ffprobe。将 FFmpeg 的 bin 目录加入 PATH，或通过 `FFMPEG`、`FFPROBE` 环境变量指定可执行文件。可用 `ffmpeg -version` 检查安装。

Windows PowerShell 在项目目录执行

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m yuanm.server
```

打开终端显示的 `https://localhost:8443`。首次启动在 `runtime/tls` 生成 30 天的本机自签名证书。浏览器可能提示不受信任。请核对证书后按本机开发环境的信任流程处理，或使用受信任的本机证书

```powershell
& .\.venv\Scripts\python.exe -m yuanm.server --cert C:\\certs\\localhost.crt --key C:\\certs\\localhost.key
```

默认仅监听 127.0.0.1，不启动 HTTP、管理或监控端口。可用 `--port` 修改端口。证书过期后停服，备份并移走旧的本地证书和私钥，再启动生成新证书。Windows 下请限制证书目录的访问权限。

内置演示模板由代码生成，无需模型即可运行。默认只合成画面。结果保存在 `runtime/videos`。任务列表保存在内存中，服务重启后清空，已生成的视频仍保留在磁盘。

## 自定义模板

在 `templates/模板名/video.mp4` 放入有权使用的视频并重启服务。默认居中叠字，保留模板原声。可用 `FONT_PATH` 指定支持所需字符的字体文件。Linux 等环境建议显式设置中文字体。画面尺寸过小或文字过长时可能无法排版。

## 可选语音

单独部署 GPT-SoVITS，并将其推理 API 通过可信证书的 HTTPS 反向代理提供给本工具。上游 API 的 `POST /tts` 应返回 WAV。参考音频路径必须能被 GPT-SoVITS 服务进程读取。配置示例

本机开发可让 GPT-SoVITS 的 api_v2.py 在 127.0.0.1:9880 监听，再用 Caddy 配置本机 HTTPS。以下为示例 Caddyfile

```caddyfile
https://localhost:9443 {
    tls internal
    reverse_proxy 127.0.0.1:9880
}
```

将 Caddy 本地 CA 的根证书配置为 Python 信任的 CA，并将下方 `TTS_URL` 改为 `https://localhost:9443`。此示例中的代理到推理进程使用本机回环连接。跨主机部署应为上游连接配置 TLS。

```powershell
$env:TTS_URL = "https://tts.example.org"
$env:TTS_REF_AUDIO = "/srv/tts/reference.wav"
$env:TTS_PROMPT_TEXT = "参考音频对应的文字"
# 如使用自建 CA，指定受信任的 CA 证书包
$env:SSL_CERT_FILE = "C:\\certs\\ca-bundle.pem"
& .\.venv\Scripts\python.exe -m yuanm.server
```

勾选语音后才会请求 TTS。TLS 证书始终校验，HTTP 地址及降级重定向会被拒绝。不要将参考音频、模型权重或证书私钥提交到仓库。GPT-SoVITS 的环境、模型及音色授权需单独准备。

## 测试

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
$env:TEST_RENDER = "1"
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

第二次运行包含 FFmpeg 渲染测试。测试覆盖本机 HTTPS、输入校验和无语音演示渲染。真实 TTS 需要配置服务后另行验证。

## 项目结构

- `yuanm/server.py` 提供 HTTPS 页面、任务队列及下载。
- `yuanm/render.py` 负责模板、文字、语音调用和 FFmpeg 合成。
- `yuanm/certificates.py` 生成本地开发证书。
- `index.html` 是浏览器界面。
- `tests/` 包含自动化测试。

## 范围与许可

此版本根据原工程流程重新实现。商业授权码、余额、管理后台、监控入口和远程商业服务连接均已移除。原来的逐帧光流追踪和 GPU 专用编码未移植，当前使用固定位置叠字与 CPU 编码。原始商业素材、字体、声纹模型及第三方运行环境未包含在内。

新编写的代码按仓库中的 MIT 许可证提供。第三方软件、模型、字体和素材适用各自的许可。发布前请确认项目名称和所添加素材的权利。
