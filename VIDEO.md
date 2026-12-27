# BOOX 视频说明书

[回到项目首页](README.md)　·　[下载 BOOX 源码 ZIP](https://github.com/huafeng9146-collab/BOOX/archive/refs/heads/main.zip)　·　[安装](README.md#安装)

用 30 秒看完一条口播从粗剪到交付的过程。每一节下方都有一条可以交给 Codex 的指令。先在电脑上安装 BOOX，再把示例中的素材换成自己的本地文件。

https://github.com/user-attachments/assets/8f85e877-e8c0-4732-86b7-7f7f466afdf3

[下载 MP4 · 约 7.6 MB](https://github.com/huafeng9146-collab/BOOX/raw/refs/heads/main/assets/BOOX-Guide.mp4)　·　[查看中文字幕 SRT](assets/BOOX-Guide.srt)

播放器加载较慢时，可在解压后的 `assets` 目录直接打开 `BOOX-Guide.mp4`。视频自带中文字幕，单独的 SRT 用于编辑。

[00:00 建草稿](#建立工程)　·　[00:04 剪停顿](#剪掉长停顿)　·　[00:10 调字幕](#微调字幕)　·　[00:15 加缓动](#控制镜头速度)　·　[00:20 换片头](#保留旧版本)　·　[00:25 做交付](#预览与交付)

## 建立工程

**00:00–00:04**　把画面、声音和文字分开放。后面改动一条轨道，其他内容可以保持原位。

> 用 BOOX 读取这段口播的时长、画幅和帧率。按原画幅建立一个 30 fps 工程，先建空的主画面、音乐和字幕轨，告诉我工程 ID。

对应工具　`parse_media_info` · `create_draft` · `create_track`

## 剪掉长停顿

**00:04–00:10**　橙色区域是准备剪去的时间。示例里两处静音分别长 0.80 秒和 1.20 秒。每处两端各留 0.08 秒，合计缩短 1.68 秒。

> 先用 BOOX 分析长于半秒的静音，把建议的切点列出来。等我确认后，按这些参数粗剪到空主轨，每处静音前后各留 80 毫秒。

检测依据是音量，轻声和呼吸也可能被识别为静音。试听时如果句尾太紧，可以加长保留时间。粗剪不会改动源文件。

对应工具　`analyze_silence` · `rough_cut`

## 微调字幕

**00:10–00:15**　在 30 fps 工程中，3 帧等于 0.10 秒。视频里只有第一句的文字片段向右移动。

> 先导出粗剪后的预览，用 Windows 本地普通话识别把字幕放到空文字轨。把第一句往后移 3 帧，如果会碰到下一句，先提示我。

已有字幕可以直接导入 SRT。剪掉停顿后，用剪短后的音轨听写，避免沿用原片时间造成错位。记得校对专有名词。

对应工具　`auto_captions` · `import_srt` · `edit_timeline` · `export_srt`

## 控制镜头速度

**00:15–00:20**　左侧曲线两头平、中间陡。右侧图形起步轻，推近时加速，最后平稳停下。缩放和旋转都可以在剪映里继续调整。

> 把这张产品图叠在右侧，持续 5 秒。片段第 0.5 秒缩放 50%，第 4.3 秒到 70%，用 ease_in_out 缓入缓出。导出预览给我看。

BOOX 将缓动采样为多个可编辑关键帧。关键帧时间从该片段的开头开始计算。

对应工具　`add_video_segment` · `set_keyframes`

## 保留旧版本

**00:20–00:25**　只换片头，正文和片尾保持不变。BOOX 的历史版本和剪映里的手工精修各自保留。

> 先列出这个 BOOX 工程的版本。我选好旧版后，从它恢复一份新版本，检查新素材是否够长，再把旧片头的所有引用替换掉。

恢复会新增版本。手动在剪映中做的调整不会自动写回 BOOX，原草稿也不会被替换。

对应工具　`revision_history` · `restore_revision` · `replace_material`

## 预览与交付

**00:25–00:30**　这条视频在 BOOX 中组接成四轨工程。主轨有六个镜头，另有一层图形、一条配乐和十段字幕。

> 检查工程里是否有素材缺失或时间冲突，导出 MP4、审阅页和 SRT。再用 install_draft 新建剪映草稿，告诉我草稿名和所有警告。

HTML 和 MP4 放在同一目录。用桌面浏览器打开 HTML，按空格播放，左右方向键逐帧检查。回到剪映首页打开独立草稿，就可以继续精修。

对应工具　`validate_draft` · `export_video` · `export_srt` · `install_draft`

---

[下载 BOOX](https://github.com/huafeng9146-collab/BOOX/archive/refs/heads/main.zip)　·　[阅读完整手册](GUIDE.md)　·　[查看全部工具参数](TOOLS.md)
