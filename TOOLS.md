# BOOX 1.0 · 36 个工具

下面是 MCP 与本地命令行共用的函数签名。时间默认用秒，输入素材使用本机绝对路径。

## 01 · rules

BOOX 功能和输入约定。先读这里。只编辑 BOOX 版本，使用本地素材绝对路径。

```python
rules()
```

## 02 · parse_media_info

ffprobe 探测本地绝对路径的媒体信息，保留真实时长。

```python
parse_media_info(path: str)
```

## 03 · analyze_silence

分析静音区与建议保留区间（秒），不改变素材。

```python
analyze_silence(path: str, threshold_db: float = -38, min_silence: float = 0.45, padding: float = 0.08)
```

## 04 · create_draft

创建本地 BOOX 工程，可一次提交全部轨道。tracks 每项为 {kind,name,clips:[{start,duration,path 或 text}]}。具体结构见 rules。

```python
create_draft(name: str, width: int = 1920, height: int = 1080, fps: int = 30, tracks: list[dict] | None = None)
```

## 05 · list_projects

列出本地 BOOX 工程。不会遍历剪映草稿。

```python
list_projects(limit: int = 30, offset: int = 0)
```

## 06 · get_project

查询 BOOX 时间线和所有轨道、片段 ID。可读取指定历史版本。

```python
get_project(project_id: str, revision: int | None = None)
```

## 07 · revision_history

返回最近修改记录，时间为 UTC。

```python
revision_history(project_id: str, limit: int = 40)
```

## 08 · restore_revision

从指定版本恢复，新建版本，保留全部历史。

```python
restore_revision(project_id: str, revision: int, expected_revision: int | None = None)
```

## 09 · create_track

添加命名轨道并返回 track_id。后加的视频轨叠在上方，文字位于最上层。

```python
create_track(project_id: str, kind: Literal['video', 'audio', 'text'], name: str, expected_revision: int | None = None)
```

## 10 · add_segments

向同轨批量添加片段，每项含 start、duration 和 path 或 text，可含 transform、style、effects、keyframes。失败不写入。

```python
add_segments(project_id: str, track_id: str, clips: list[dict], expected_revision: int | None = None)
```

## 11 · add_video_segment

添加视频或静态图片。duration 为输出秒数，图片默认 3 秒。transform 可含 x,y,scale_x,scale_y,alpha,rotation。

```python
add_video_segment(project_id: str, track_id: str, path: str, start: float, duration: float | None = None, source_start: float = 0, speed: float = 1, volume: float = 1, transform: dict | None = None, expected_revision: int | None = None)
```

## 12 · add_audio_segment

添加独立音频轨片段。参数单位为秒，音量 1 为原始音量。视频需先 extract_audio。

```python
add_audio_segment(project_id: str, track_id: str, path: str, start: float, duration: float | None = None, source_start: float = 0, speed: float = 1, volume: float = 1, fade_in: float = 0, fade_out: float = 0, expected_revision: int | None = None)
```

## 13 · add_text_segment

添加可编辑文字。style 可含 size,color(#RRGGBB),bold,align,stroke_width 等。位置按半个画布归一化，y 向上为正。

```python
add_text_segment(project_id: str, track_id: str, text: str, start: float, duration: float, style: dict | None = None, transform: dict | None = None, expected_revision: int | None = None)
```

## 14 · import_srt

解析 UTF-8、带 BOM 的 UTF-16 或 GB18030 SRT 字幕，每条作为单独可编辑的文字片段。

```python
import_srt(project_id: str, track_id: str, path: str, offset: float = 0, style: dict | None = None, expected_revision: int | None = None)
```

## 15 · rough_cut

按静音区自动粗剪视频或音频，连续排入指定轨。保留原素材，无语义识别。

```python
rough_cut(project_id: str, track_id: str, path: str, start: float = 0, threshold_db: float = -38, min_silence: float = 0.45, padding: float = 0.08, expected_revision: int | None = None)
```

## 16 · edit_timeline

原子批量操作。每项含 op 和 clip_id。update 用 patch 替换字段，remove 移除，move 用 track_id 和 start，split 用 at（时间线绝对秒）。仅影响 BOOX 新版本。

```python
edit_timeline(project_id: str, operations: list[dict], expected_revision: int | None = None)
```

## 17 · replace_material

批量替换本工程引用的素材。检查所有片段区间，不改源文件。

```python
replace_material(project_id: str, source_path: str, new_path: str, expected_revision: int | None = None)
```

## 18 · set_keyframes

批量视频或音频关键帧。每项含 property、time（片段内秒数）、value。相同属性同一时刻更新。replace=true 整组替换。缓动按项目帧率采样，每段最多 60 步。

```python
set_keyframes(project_id: str, clip_id: str, frames: list[dict], replace: bool = False, expected_revision: int | None = None, easing: Literal['linear', 'ease_in', 'ease_out', 'ease_in_out'] = 'linear')
```

## 19 · add_audio_fade

设置音频片段的淡入淡出秒数。

```python
add_audio_fade(project_id: str, clip_id: str, fade_in: float, fade_out: float, expected_revision: int | None = None)
```

## 20 · find_effects_by_type

查询草稿库资源，按类别、名称、会员标记筛选。结果不能保证本机已下载或账号具备权益。

```python
find_effects_by_type(category: str = 'all', keyword: str = '', limit: int = 30, vip: bool | None = None)
```

## 21 · add_effect

添加资源效果。animation 用 phase 与 duration，transition 用 duration，filter 用 intensity，mask 用 size/feather，background 用 color/blur，画面与音频特效用 values。

```python
add_effect(project_id: str, clip_id: str, kind: Literal['animation', 'transition', 'mask', 'filter', 'background', 'video_effect', 'audio_effect'], name: str, params: dict | None = None, expected_revision: int | None = None)
```

## 22 · validate_draft

导出前检查时间线、轨道冲突、关键帧及素材区间，不能替代剪映客户端实测。

```python
validate_draft(project_id: str, revision: int | None = None)
```

## 23 · export_draft

生成新的本地可编辑剪映草稿文件夹并检查结构。保存在 BOOX 导出目录，引用原素材。

```python
export_draft(project_id: str, revision: int | None = None)
```

## 24 · install_draft

将独立新草稿写入剪映本地草稿目录，供剪映精修。不会覆盖现有草稿或改全局索引，需保留原素材。

```python
install_draft(project_id: str, revision: int | None = None)
```

## 25 · export_otioz

打包标准 OTIOZ 和媒体文件。字幕附 SRT 和标记，剪映专有扩展未保证，检查 warnings。

```python
export_otioz(project_id: str, revision: int | None = None)
```

## 26 · export_video

本地渲染 MP4 预览，默认附带可交互时间线 HTML。原生特效可能近似或跳过，检查 warnings。

```python
export_video(project_id: str, revision: int | None = None, review: bool = True)
```

## 27 · export_srt

导出单条或所有文字轨为 UTF-8 SRT 文件。

```python
export_srt(project_id: str, track_id: str | None = None, revision: int | None = None)
```

## 28 · extract_audio

分离视频的第一条音轨为本地 WAV。可用 add_audio_segment 独立混音。

```python
extract_audio(path: str)
```

## 29 · detect_beats

本地分析音频瞬态，返回候选卡点秒数。

```python
detect_beats(path: str, min_interval: float = 0.28, sensitivity: float = 1.5)
```

## 30 · detect_scenes

本地检测视频场景变化，返回候选切点秒数。

```python
detect_scenes(path: str, threshold: float = 0.32, min_interval: float = 0.5)
```

## 31 · export_timeline

导出 BOOX 项目 JSON 清单，引用本机路径，不嵌入素材。

```python
export_timeline(project_id: str, revision: int | None = None)
```

## 32 · import_timeline

导入 BOOX 时间线 JSON，校验媒体后创建全新项目。不能读剪映私有工程文件。

```python
import_timeline(path: str, name: str | None = None)
```

## 33 · transcribe_audio

使用 Windows 本机语音识别转写普通话，输出带时间的 segments。可校对后直接交给 add_segments 的文字轨。

```python
transcribe_audio(path: str, language: str = 'zh-CN')
```

## 34 · auto_captions

把一个本地媒体文件离线转写为独立字幕。offset 是相对原文件的时间线偏移。剪过的媒体请先导出预览再识别。

```python
auto_captions(project_id: str, track_id: str, path: str, offset: float = 0, language: str = 'zh-CN', style: dict | None = None, expected_revision: int | None = None)
```

## 35 · export_review

只生成可交互时间线 HTML，不渲染视频。可在页面中载入本地预览。

```python
export_review(project_id: str, revision: int | None = None)
```

## 36 · montage

按切点批量组接本地视频和图片。cuts 为递增秒数，含开始 0 和最后结束时间，须比 paths 多 1 项。每个镜头从素材开头截取。

```python
montage(project_id: str, track_id: str, paths: list[str], cuts: list[float], start: float = 0, expected_revision: int | None = None)
```
