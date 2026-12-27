# BOOX 使用手册

[返回项目首页](README.md)　·　[视频说明书](VIDEO.md)　·　[下载源码 ZIP](https://github.com/huafeng9146-collab/BOOX/archive/refs/heads/main.zip)

BOOX 1.0.0 ｜ Windows x64 ｜ Python 3.13 ｜ stdio

用 Codex 编排视频、声音和文字，生成剪映可编辑草稿和本地 MP4。BOOX 在本地读写素材，无需提供模型 API Key 即可使用本地工具。它不调用剪映 AI Agent。Codex 本身和你在剪映中另行使用的会员资源或 AI 服务仍适用各自的计费规则。

## 开始使用

完成[安装与注册](README.md#安装)后，新开一次 Codex 会话即可调用 **BOOX**。也可通过本目录的命令行直接执行。如果你曾经安装过 BOOX，先运行 `codex mcp get BOOX` 核对启动路径。同名注册会被保留，移动项目后需要更新路径。

可以尝试以下指令。

> 用 BOOX 读取我指定的口播视频，检测超过 0.5 秒的停顿，两端各留 0.08 秒。先给我删减区间和总时长，再生成新的剪映草稿和本地 MP4。只用本机素材。

> 用 BOOX 创建 1080×1920 竖屏工程，把这两段视频依次接起来，在单独的文字轨导入我提供的 SRT。成片结尾淡出音频，保留之前的版本。

> 用 BOOX 查询 Demo 工程，另存一个带缩放缓动的版本。输出可审阅的时间线页面和剪映草稿。

**先区分三个动作。** `create_draft` 创建 BOOX 版本，`export_draft` 输出到 BOOX 的导出目录，`install_draft` 在剪映草稿根目录创建独立新工程。最后两项各自生成新目录，按需选择其中一项即可。剪映首页未刷新时，先退出当前编辑页返回首页，再检查本地草稿。

## 样片与验收

[30 秒视频说明书](VIDEO.md)展示功能。下面的 8 秒样片则用来验证安装，不需要自己准备素材。

![八秒示例。蓝绿色环形线条切换为橙色波形。](assets/boox.gif)

在项目根目录运行下列命令。

```powershell
.\.venv\Scripts\python.exe demo.py
```

脚本用原创几何动画和短促噪声生成一份新示例。它创建两个视频片段、两段可编辑中文字幕、一个音频片段和缩放关键帧。示例不调用 AI，不会自动写入剪映根目录。命令会打印 `report.json` 的路径。打开它就能找到以下结果。

| 想做什么 | 查看哪个字段 |
| --- | --- |
| 播放样片 | `preview.path` 指向本地 MP4 |
| 逐帧检查 | `preview.review` 指向 HTML，请和 MP4 放在一起 |
| 在剪映继续编辑 | 把 `project.project_id` 交给 BOOX 的 `install_draft`，回到剪映首页打开新草稿 |
| 携带素材迁移 | `package.path` 指向 OTIOZ 交换包 |

在 Windows x64 的剪映专业版 12.1.0.15067 中，已验证一份 8 秒、1280×720、30 fps 工程。检查了两个镜头、文字轨、音频轨和缩放关键帧，关闭后重新打开成功。MP4 由 BOOX 的本地渲染器生成。其他剪映版本和专属效果需要分别验证。

## 工具速查

| 任务 | 工具 |
| --- | --- |
| 读取使用说明与路径 | `rules` |
| 分析素材、静音、起音和镜头切换 | `parse_media_info`、`analyze_silence`、`detect_beats`、`detect_scenes` |
| 创建、查询、检查工程 | `create_draft`、`list_projects`、`get_project`、`validate_draft` |
| 版本查询和恢复 | `revision_history`、`restore_revision` |
| 添加轨道和片段 | `create_track`、`add_video_segment`、`add_audio_segment`、`add_text_segment`、`add_segments` |
| 改动时间线或素材 | `edit_timeline`、`replace_material`、`rough_cut`、`montage` |
| 特效查询、动画、蒙版与声音 | `find_effects_by_type`、`add_effect`、`set_keyframes`、`add_audio_fade`、`extract_audio` |
| 转写和字幕文件 | `transcribe_audio`、`auto_captions`、`import_srt`、`export_srt` |
| 剪映草稿、视频和审阅页 | `export_draft`、`install_draft`、`export_video`、`export_review` |
| 时间线交换 | `export_otioz`、`export_timeline`、`import_timeline` |

完整参数在 [工具目录](TOOLS.md) 和 [时间线格式](CONTRACT.md)。`set_keyframes` 额外接受 `linear`、`ease_in`、`ease_out`、`ease_in_out`。缓动转为逐段采样的线性关键帧，每段最多 60 步。影响同一属性和时间的点会更新。换整套动画用 `replace=true`。

### 一次提交完整时间线

将以下内容保存为 UTF-8 JSON，替换为可读取的本地绝对路径。原视频至少要有 8 秒。输入使用秒，素材时间和成片时间分开计算。

```json
{
  "name": "我的剪辑",
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "tracks": [
    {"name": "主画面", "kind": "video", "clips": [
      {"path": "F:/Media/A.mp4", "source_start": 3, "start": 0, "duration": 5,
       "keyframes": [
         {"property": "uniform_scale", "time": 0, "value": 1},
         {"property": "uniform_scale", "time": 4.95, "value": 1.2}
       ]}
    ]},
    {"name": "标题", "kind": "text", "clips": [
      {"text": "第一章", "start": 1, "duration": 2, "style": {"size": 6, "color": "#FFFFFF"}}
    ]}
  ]
}
```

### 在 PowerShell 中运行

从项目根目录运行。无参数的 `run.py` 启动 stdio 服务，等待 MCP 客户端输入。单个命令使用同一套本地存储。

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python run.py rules
& $python run.py list_projects
& $python verify_config.py
& $python run.py create_draft '@F:\Media\plan.json'
& $python run.py export_video '{"project_id":"这里替换为返回的工程ID"}'
& $python run.py install_draft '{"project_id":"这里替换为返回的工程ID"}'
```

命令行支持直接 JSON、`@文件路径` 或用 `-` 从标准输入读取 JSON。Windows PowerShell 5.1 用户可优先用文件方式，避免旧版 shell 引号转义。

### 版本与文件

- 工程默认保存在 `data/boox.sqlite`。每次编辑另存一个版本。恢复历史版本时也会创建新版本，可使用 `expected_revision` 防止并发误改。
- 素材只按路径引用。不要移动或删除源文件。要迁移素材，可以使用 `replace_material` 修正 BOOX 工程，或者通过 OTIOZ 随包携带媒体。
- `BOOX_HOME` 可指定独立工作目录。`BOOX_DRAFT_ROOT` 可指定已存在的剪映草稿根目录。否则自动读取剪映的自定义路径，再检查默认本地草稿目录。
- BOOX 不改剪映全局草稿索引，不回写已有工程。剪映内手工精修的内容留在该工程里，不会同步回 BOOX 版本库。继续修改 BOOX 版本并安装时会生成新的草稿。
- 时间线 HTML 和配套的 MP4 放在同一目录。空格播放，左右方向键逐帧，点击片段和关键帧定位。单独用 `export_review` 可在没有 MP4 时查看时间线。
- 资源查询返回库内目录，不代表该特效已下载、免费或在当前版本一定可用。客户端原生导出需在剪映中完成。BOOX 渲染器使用 FFmpeg、Pillow 和 NumPy，部分动画、蒙版及转场采用近似表现，专有效果可能跳过。请检查每次返回的 `warnings`。
- OTIOZ 采用标准 OpenTimelineIO 格式，字幕保留为标记和包内 SRT。部分效果及混音参数只写入 BOOX 元数据，未验证剪映的专用导入扩展。需要在剪映中精修请直接用 `install_draft`。
- 语音转写依赖 Windows 桌面语音识别组件。默认普通话，准确度受噪声、口音和语速影响。对已经剪过的多片段时间线，先渲染混音预览，再对预览做字幕，避免原片时间与新时间线错位。静音粗剪仅检测音量，起音检测仅提供候选卡点。

## 安装或迁移

首次安装或迁移时准备 Windows x64、CPython 3.13、可在 PATH 找到的 FFmpeg 和 ffprobe。解压后在新目录中运行下列命令。从 GitHub 下载的源码需要联网安装锁定版本的 Python 依赖。测试中的页面交互检查还可使用 Node.js。

```powershell
.\setup.ps1 -Test -Register
```

只运行 `setup.ps1` 会准备本地环境，只有加上 `-Register` 才会尝试在 Codex 中注册。也可在其他 stdio 客户端中直接指定本目录下 `.venv\Scripts\python.exe`，参数为 `-B` 和 `run.py` 的绝对路径，环境变量 `PYTHONUTF8=1`。长片渲染建议将宿主调用超时设为 1800 秒。

卸载 Codex 注册可用 `codex mcp remove BOOX`，不会删除工程、素材或样片。

## 依赖与说明

BOOX 是面向剪映专业版的非官方项目。草稿写入使用 [pyJianYingDraft](https://github.com/GuanYixuan/pyJianYingDraft)，本机工具通信使用 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)，音视频处理使用 [FFmpeg](https://ffmpeg.org/)，标准交换包通过 [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) 读回验证。

[依赖版本清单](requirements.lock)列出了 Python 包版本。资源检索基于 pyJianYingDraft 0.3.1 的本地目录，含两种背景在内共 4,533 条记录，包含会员条目。名称匹配不代表已下载或享有使用权益。各个组件的许可证见对应项目。
