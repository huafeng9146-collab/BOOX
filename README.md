<a href="https://github.com/huafeng9146-collab/BOOX/archive/refs/heads/main.zip"><img src="assets/boox-start.svg" width="100%" alt="BOOX · 剪映本地 MCP · 下载 Windows x64 源码 ZIP"></a>

<h1 align="center">让 Codex 先剪一版，你在剪映里接着改。</h1>

<p align="center">剪短停顿、排好字幕、给镜头加上缓动。画面、声音和字幕分轨保留，改一句不用重剪整条。</p>

<p align="center">
  <a href="https://github.com/huafeng9146-collab/BOOX/archive/refs/heads/main.zip"><strong>下载 BOOX 源码 ZIP</strong></a>　·　
  <a href="#安装"><strong>安装步骤</strong></a>　·　
  <a href="VIDEO.md"><strong>视频说明书</strong></a>　·　
  <a href="TOOLS.md">36 个工具</a>
</p>

## 30 秒看懂 BOOX

https://github.com/user-attachments/assets/8f85e877-e8c0-4732-86b7-7f7f466afdf3

**这条片子就是用 BOOX 剪的。** 拖到第 17 秒，左边的曲线越陡，右边的圆环放大得越快。打开剪映工程，还能逐个调整 6 个镜头、10 段字幕、配乐和缩放关键帧。

[下载视频 · 1080p MP4](https://github.com/huafeng9146-collab/BOOX/raw/refs/heads/main/assets/BOOX-Guide.mp4)　·　[中文字幕](assets/BOOX-Guide.srt)　·　[跟着视频做一遍](VIDEO.md)

## 从一段口播开始

> 把超过半秒的停顿找出来，每个切口前后各留 80 毫秒。先让我看切点，确认后再拼接。

在这段测试录音里，BOOX 标出了两处停顿。两端留出换气的余量后，分别剪去 0.64 秒和 1.04 秒。原来 **10.80 秒**的音频变成了 **9.12 秒**，三段仍可单独调整。

![静音粗剪示意图。两处切口用橙色标出，拼接后原有三段的顺序不变。](assets/rough-cut.svg)

| 接下来想改什么？ | 直接这样说 |
| --- | --- |
| 字幕抢在说话前面 | “把第二句往后挪 3 帧，画面和声音都别动。” |
| 产品特写推得太急 | “把缩放从 50% 推到 70%，起步和收尾都慢一点。” |
| 想再试一个片头 | “从上一版恢复，替换片头，另存为新草稿。” |
| 交片前想再看一遍 | “给我 MP4 和审阅页，方便我逐帧检查字幕和切点。” |

BOOX 在本机处理素材，生成草稿无需调用剪映 AI Agent。可以用 Windows 本地普通话听写，也可以导入现有 SRT。**每次写入剪映都新建草稿**，已经手工精修的那一版会保留下来。

## 安装

**Windows x64**　·　**Python 3.13 x64**　·　**FFmpeg 和 ffprobe**　·　**Codex CLI**

1. [下载源码 ZIP](https://github.com/huafeng9146-collab/BOOX/archive/refs/heads/main.zip)，完整解压到固定目录。首次安装需要联网下载 Python 依赖。
2. 在包含 `setup.ps1` 的文件夹中打开 PowerShell，运行下面两行。

```powershell
.\setup.ps1 -Test -Register
.\.venv\Scripts\python.exe verify_config.py
```

3. 看到 `BOOX 36 tools` 和连接检查通过的提示后，新开一个 Codex 会话，试试下面这条指令。

> 用 BOOX 检查剪映草稿目录。用我提供的视频新建工程，截取前 5 秒，在独立文字轨加上“第一版”。先导出 MP4 预览，再写入剪映本地草稿。

**手边没有素材？** 运行 `.\.venv\Scripts\python.exe demo.py`，生成另一条 8 秒样片和可交互的时间线。[查看样片与操作步骤](GUIDE.md#样片与验收)

<details>
<summary>安装前后常见问题</summary>

- **已经装过 BOOX**　安装脚本保留同名注册。用 `codex mcp get BOOX` 核对命令路径，尤其是刚移动过项目时。
- **使用其他 MCP 客户端**　支持 stdio。可省略 `-Register`，按[手动配置说明](GUIDE.md#安装或迁移)填写本地路径。
- **剪映首页没看到草稿**　`export_draft` 只生成文件夹。要在剪映里看到工程，请使用 `install_draft`，再返回剪映首页刷新。请保留原素材。
- **预览和剪映效果不同**　部分专有效果在本地 MP4 中会近似呈现或跳过。检查工具返回的 `warnings`，需要完整原生效果时在剪映中导出。

</details>

## 继续探索

[使用手册](GUIDE.md)　·　[视频分章与指令](VIDEO.md)　·　[工具目录](TOOLS.md)　·　[时间线格式](CONTRACT.md)

在 Windows x64、剪映专业版 12.1.0.15067 上验证过示例工程的打开、关闭和重新载入。BOOX 为非官方项目。会员资源、AI 功能和模型客户端遵循各自的权益与数据处理规则。[依赖与说明](GUIDE.md#依赖与说明)
