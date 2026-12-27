# BOOX · 剪映本地 MCP

**说出你想怎么剪，拿到一条还能继续改的剪映时间线。**

把口播里拖得太长的停顿收短，给字幕留一条独立轨道，再让镜头慢慢推近。BOOX 把这些操作写进本地草稿。打开剪映，你仍然可以把一句字幕往后挪三帧，或把片尾音乐再压低一点。

[快速安装](#安装) · [跟着样片试一次](#跑通第一条时间线) · [使用手册](GUIDE.md) · [36 个 MCP 工具](TOOLS.md) · [时间线格式](CONTRACT.md)

<p align="center">
  <img src="assets/boox.gif" alt="BOOX 八秒样片。蓝绿线条沿轨道环绕，切到橙红色波形，字幕随镜头切换。" width="760">
</p>

<p align="center"><sub>BOOX 实际渲染的 8 秒样片，转为静音 GIF 展示。两个镜头、两段中文字幕、一条独立音轨，素材由 demo.py 生成。</sub></p>

## 一句话，剪掉两处冷场

> 把超过半秒的停顿找出来，每个切口前后各留 80 毫秒。先让我看切点，再把保留的片段接到主轨。

在一段 **10.80 秒**的合成测试录音里，BOOX 找到两处静音，分别长 0.80 秒和 1.20 秒。每处保留两端各 0.08 秒后，三段声音接成 **9.12 秒**。想让讲述更从容？把两端的保留时间调长，再生成一版试听。

![粗剪前后示意。两处静音分别剪去 0.64 秒和 1.04 秒，输出三个片段。](assets/rough-cut.svg)

用 `analyze_silence` 查看切点，用 `rough_cut` 排入时间线。检测依据是音量。安静的气声也可能被判为静音，重要口播建议先试听。

## 交片之前，最常改的三件事

**“这句字幕能不能晚一点？”** 用 Windows 本地普通话识别生成文字片段，或直接导入 SRT。打开剪映，拖动这一句就能改时间。要把字幕交给校对，也能单独导出 SRT。

**“镜头推近时，别突然停下。”** 给同一段画面设置起点和终点，比如 4 秒里从 100% 放大到 120%。选择 `ease_in_out`，BOOX 会在中间补上采样关键帧，起步和收尾都更缓。还可以在审阅页点选关键帧，逐帧对照。

**“还是昨天那版好，但片头要换。”** 从 BOOX 的历史记录恢复一个新版本，批量替换引用的素材。再次写入剪映时生成独立草稿，昨天的工程继续保留。你在剪映中手工调整的内容保留在原草稿，不会自动同步回 BOOX。

## 功能对照

对照对象为第三方项目 [hey-jian-wei/jianying-mcp 的 f312bea 版本](https://github.com/hey-jian-wei/jianying-mcp/tree/f312beac6091c9580e85edb4094878916b7b983d)。表内比较公开的 MCP 工具入口，不代表剪映客户端本身的功能范围。

| 能做什么 | 参考项目 | BOOX 1.0 |
| --- | --- | --- |
| MCP 工具 | 20 个，含使用说明 | **36 个**，含使用说明 |
| 多轨编排 | 视频、音频、文字 | 视频、静态图片、音频、文字，支持画中画 |
| 关键帧与缓动 | 线性关键帧 | 线性、缓入、缓出、缓入缓出，按帧率采样 |
| 转场、滤镜、蒙版 | 支持 | 支持，可按名称和会员标记检索 **4,533 条目录记录** |
| 字幕工作流 | 文字片段与动画 | 增加本地中文听写、自动字幕、SRT 导入和导出 |
| 口播粗剪 | 未提供独立入口 | 检测静音、保留呼吸间隔、自动接片 |
| 节奏与镜头 | 未提供独立入口 | 音频起音候选点、镜头切换检测、按切点组接 |
| 批量修改与回退 | 同名导出可能覆盖 | 批量换素材、历史版本恢复、每次另存新稿 |
| 成片与审阅 | 生成剪映草稿 | 增加本地 MP4、可点击的 HTML 多轨时间线 |
| 工程交换 | 剪映草稿 | 剪映草稿、BOOX JSON、含素材的标准 OTIOZ 包 |

资源数量来自 pyJianYingDraft 0.3.1 的本地目录，包含会员条目和两种背景。是否已下载、可用或免费，以剪映版本和账号权益为准。

## 安装

准备 **Windows x64、CPython 3.13、FFmpeg 和 ffprobe**。两个媒体命令都需要在 PATH 中。使用 `-Register` 自动注册时还需要 Codex CLI。首次从源码安装需要联网获取 Python 依赖。

在 PowerShell 中运行以下命令，也可以从 GitHub 的 **Code → Download ZIP** 下载后解压，从第三行开始执行。

```powershell
git clone https://github.com/huafeng9146-collab/BOOX.git
Set-Location BOOX
.\setup.ps1 -Test -Register
.\.venv\Scripts\python.exe verify_config.py
```

完成后新开一个 Codex 会话，试着说「用 BOOX 检查本地剪辑环境，列出已有的 BOOX 工程」。使用其他 stdio 客户端时可省略 `-Register`，参见[手动配置](GUIDE.md#安装或迁移)。

## 跑通第一条时间线

没有现成素材也可以试。运行下面的命令，BOOX 会生成开头的几何动画、音效、字幕和多轨工程。

```powershell
.\.venv\Scripts\python.exe demo.py
```

打开命令输出中的 `report.json`，按需要选一种结果。

| 想做的事 | 去哪里看 |
| --- | --- |
| 看成片 | `preview.path` 指向本地 MP4 |
| 逐帧检查 | 用桌面浏览器打开 `preview.review` 指向的 HTML，和 MP4 放在同一目录。空格播放，左右键逐帧 |
| 在剪映里继续剪 | 让 Codex 用 BOOX 的 `install_draft` 将这次的 `project_id` 写成新草稿，回剪映首页查看 |
| 传递素材和时间线 | `package.path` 指向 OTIOZ，字幕以标记和包内 SRT 保存 |

**验证记录**　Windows x64 和剪映专业版 12.1.0.15067 下，8 秒、1280 × 720、30 fps 的示例工程通过打开、关闭和重新打开验证。视频、音轨、中文字幕与缩放关键帧已在客户端核对。发布前在本地运行了 48 项测试。

## 使用边界

- BOOX 读写本地文件，不调用剪映 AI Agent。模型客户端本身可能处理你的指令和工具返回值。使用会员资源或另行调用 AI 服务时，适用相应服务的计费规则。
- BOOX 草稿引用原素材，移动或删除源文件会导致媒体离线。BOOX 管理自己创建的时间线，不直接改写任意已有的剪映工程。
- 本地 MP4 可用于预览和交付，部分剪映专有效果会近似呈现或跳过。需要精确还原时，请查看 `warnings` 并在剪映中完成最终导出。
- 标准 OTIOZ 已通过 OpenTimelineIO 读回测试，剪映专用扩展的还原效果仍需验证。需要原生可编辑字幕和关键帧时，优先使用剪映草稿。
- 中文听写需要已安装的 Windows 桌面语音识别组件。转写后建议校对人名和专业词汇。

## 致谢

BOOX 是独立开发的非官方项目，参考了 [hey-jian-wei/jianying-mcp](https://github.com/hey-jian-wei/jianying-mcp) 的功能设计。感谢 [pyJianYingDraft](https://github.com/GuanYixuan/pyJianYingDraft)、[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)、[FFmpeg](https://ffmpeg.org/) 和 [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO)。
