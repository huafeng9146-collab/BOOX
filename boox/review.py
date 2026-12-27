"""Standalone, read-only BOOX timeline viewer. No media or local paths embedded."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote


def _data(project, source):
    tracks = []
    duration = 0
    for track in project["tracks"]:
        lane = {"kind": track["kind"], "name": track["name"], "clips": []}
        if lane["kind"] not in {"video", "audio", "text"}:
            raise ValueError("未知的时间线轨道")
        for item in track["clips"]:
            title = (
                item["text"]
                if lane["kind"] == "text"
                else Path(str(item["path"]).replace("\\", "/")).name
            )
            clip = {
                k: item[k]
                for k in ("start", "duration", "source_start", "volume", "speed", "keyframes", "image")
                if k in item
            }
            clip["title"] = title
            clip["effects"] = [fx["name"] for fx in item.get("effects", [])]
            duration = max(duration, item["start"] + item["duration"])
            lane["clips"].append(clip)
        tracks.append(lane)
    if duration <= 0 or project["fps"] <= 0:
        raise ValueError("需要有效帧率和至少一个片段")
    view = {k: project[k] for k in ("name", "width", "height", "fps", "revision")}
    view.update(tracks=tracks, duration=duration, video=source)
    # JSON sits in a raw-text element. No user strings enter markup or JS source.
    return (
        json.dumps(view, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def export_review(project: dict, dest: Path, video: Path | None = None) -> dict:
    """Export a portable HTML page and optionally link to a sibling MP4."""
    dest = Path(dest)
    if dest.suffix.lower() != ".html":
        raise ValueError("审阅页文件名应以 .html 结尾")
    source = None
    if video is not None:
        video = Path(video)
        if (
            video.suffix.lower() != ".mp4"
            or not video.is_file()
            or video.resolve().parent != dest.parent.resolve()
            or video.parent.resolve() != dest.parent.resolve()
        ):
            raise ValueError("预览视频必须是审阅页同目录下的 MP4 文件")
        source = "./" + quote(video.name, safe="")
    html = _HTML.replace("__PROJECT__", _data(project, source))
    with dest.open("x", encoding="utf-8", newline="\n") as page:
        page.write(html)
    return {
        "path": str(dest),
        "warnings": [] if source else ["审阅页未绑定成片，可在页面内选择本地 MP4 以同步预览。"],
    }


_HTML = r"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; media-src 'self' file: blob:; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>BOOX · 时间线审阅</title>
<style>
:root{color-scheme:dark;--bg:#101216;--panel:#191c22;--line:#30343e;--muted:#a4acbb;--hot:#aff0c4;--rail:130px;--mono:Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;color:#f1f3f6;background:var(--bg);font:14px/1.5 "Segoe UI","Microsoft YaHei",sans-serif}
button{font:inherit;color:inherit;cursor:pointer;border:1px solid transparent;border-radius:6px;background:transparent;padding:5px 10px}
button:hover{background:#ffffff12}
:focus-visible{outline:2px solid white;outline-offset:-2px}
input{accent-color:var(--hot)}
header,.row,.controls,.toolbar,footer,.brand,.transport{display:flex;align-items:center;gap:12px}
header{height:62px;padding:0 24px;border-bottom:1px solid var(--line)}
.brand{font:bold 20px/1 Arial;letter-spacing:2px;gap:9px}
.brand svg{width:28px;fill:var(--hot)}
.divider{height:20px;width:1px;background:var(--line);margin:0 6px}
h1{font-size:15px;font-weight:550;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.dim,footer,.caps{color:var(--muted);font-size:12px}
.caps{font:12px var(--mono);letter-spacing:.4px}
.right{margin-left:auto}
.outline{border-color:#3b414b;background:#20232b;font-size:13px;white-space:nowrap}
main{max-width:2000px;margin:auto;padding:16px 22px}
.workspace{display:grid;grid-template-columns:minmax(0,1fr) 285px;gap:12px}
.panel{border-radius:10px;border:1px solid var(--line);overflow:hidden;background:var(--panel)}
.player{display:grid;grid-template-rows:1fr auto;min-width:0}
.workspace{height:clamp(320px,51vh,940px)}
.screen{min-height:0;background:#090a0d;position:relative;display:grid;place-items:center}
video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
#placeholder{max-width:85%;text-align:center;color:var(--muted);z-index:1}
#placeholder svg{width:52px;display:block;margin:0 auto 15px;stroke:#747e8e;fill:none;stroke-width:1.3}
#caption{position:absolute;bottom:6%;background:#0d1015dd;max-width:90%;white-space:pre-line;overflow-wrap:anywhere;text-align:center;border-radius:6px;padding:4px 12px;font-size:16px}
#caption:empty{display:none}
.controls{height:56px;justify-content:space-between;padding:0 14px;display:grid;grid-template-columns:1fr auto 1fr}
.clock{white-space:nowrap;font:13px var(--mono);color:var(--hot)}
.clock span{color:var(--muted)}
.transport{gap:5px}
.transport button{font-size:16px}
#play{background:var(--hot);color:#16251b;width:35px;height:35px;border-radius:50%;padding:0}
.tools{justify-self:end;white-space:nowrap}
.tools button{font-size:12px;padding:4px 7px;color:#c4cad5}
aside{display:flex;flex-direction:column}
.sideHead,.toolbar{padding:12px 16px;border-bottom:1px solid var(--line);font-weight:550}
.sideHead{justify-content:space-between}
#info{overflow:auto;padding:14px 16px}
#info h2{margin:0 0 12px;font-size:16px;overflow-wrap:anywhere;white-space:pre-wrap}
.stat{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin:7px 0;color:var(--muted);font-size:13px}
.stat span:last-child{color:#dae0e8;text-align:right;overflow-wrap:anywhere}
.stat .mono{font:13px var(--mono)}
.section{border-top:1px solid var(--line);margin-top:16px;padding-top:12px;font-size:12px;color:#abb2c1}
.key{font:12px var(--mono);display:block;text-align:left;padding:5px 0;color:#e9ce87;width:100%;overflow-wrap:anywhere}
.sheet{margin-top:12px}
.toolbar{height:48px;gap:10px}
.toolbar button{font-size:12px;padding:3px 8px}
.toolbar input{width:112px}
.scroll{overflow:auto;max-height:42vh;scrollbar-color:#414853 #15181f}
#grid{position:relative;min-width:100%;background:#121419}
.lane{display:grid;grid-template-columns:var(--rail) 1fr;border-bottom:1px solid #252931}
.label{position:sticky;left:0;background:#1b1e25;display:flex;align-items:center;border-right:1px solid var(--line);padding:0 11px;gap:8px;z-index:3;min-width:0;font-size:12px}
.ellipsis{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.video{--tint:#83bbff;--fill:#243e5d}
.text{--tint:#d4adff;--fill:#47355d}
.audio{--tint:#73d5b3;--fill:#1b4b43}
.code{font:12px var(--mono);color:var(--tint)}
.strip{position:relative;height:50px;cursor:crosshair;touch-action:pan-y}
.ruler{position:sticky;top:0;background:#16191f;z-index:2}
.ruler .strip{height:32px;touch-action:none}
.tick{position:absolute;bottom:0;white-space:nowrap;font:11px/25px var(--mono);color:#a4adbb;border-left:1px solid #535861;padding-left:6px}
.clip{position:absolute;top:4px;height:42px;overflow:hidden;color:var(--tint);border:1px solid #10141a;background:var(--fill);font-size:12px;text-align:left;padding:0;border-radius:5px}
.clip span{display:block;padding:3px 9px}
.clip:hover,.clip.active{background:var(--fill);filter:brightness(1.15)}
.clip.active{border-color:var(--tint);box-shadow:inset 0 0 0 1px var(--tint)}
.diamond{display:block;position:absolute;bottom:5px;width:6px;height:6px;transform:translateX(-50%) rotate(45deg);background:#ffdb87;cursor:pointer}
#needle{position:absolute;top:0;bottom:0;width:1px;background:#ff837a;z-index:2;pointer-events:none}
#needle:before{content:"";position:absolute;top:0;left:-5px;width:11px;height:13px;background:#ff837a;clip-path:polygon(0 0,100% 0,100% 60%,50% 100%,0 60%)}
footer{padding-top:12px;flex-wrap:wrap}
kbd{border:1px solid #39404b;border-radius:4px;padding:1px 5px;font:11px var(--mono)}
#status{color:#d8c490}
@media(max-width:900px){:root{--rail:95px}.workspace{grid-template-columns:minmax(0,1fr) 235px}.clock span,#spec{display:none}main{padding:12px}.controls{padding:0 8px;gap:4px}}
@media(max-width:720px){:root{--rail:82px}header{padding:0 10px;gap:7px;height:52px}.brand{font-size:16px}.brand svg{width:21px}.divider,#revision,.optional{display:none}.workspace{display:contents}main{display:flex;flex-direction:column;padding:8px}.player{height:clamp(270px,49vh,500px)}aside{order:3;margin-top:10px;max-height:300px}footer{order:4}.toolbar{padding:8px;gap:4px}.toolbar input{width:78px}.transport{gap:0}.toolbar .dim{font-size:11px}.transport button{padding:5px}.tools button{padding:4px}.controls{gap:2px}.label{gap:4px;padding:0 5px}.clock{font-size:11px}.sheet{margin-top:8px}}
</style>
<header>
<div class="brand"><svg viewBox="0 0 28 26" aria-hidden="true"><path fill-rule="evenodd" d="M1 2h16l7 6-5 5 5 5-7 6H1V2zm5 4v5h9l3-3-3-2zm0 9v5h9l3-2-3-3z"/></svg>BOOX</div>
<i class="divider"></i><h1 id="title"></h1><span id="revision" class="caps"></span>
<span id="spec" class="right caps"></span><button class="outline right" id="choose">选择视频</button>
<input type="file" id="file" accept="video/mp4,.mp4" hidden>
</header>
<main>
<div class="workspace">
<section class="player panel" aria-label="监看">
<div class="screen">
<video id="video" playsinline preload="auto" aria-label="成片预览"></video>
<div id="placeholder"><svg viewBox="0 0 44 36"><rect x="1" y="1" width="42" height="32" rx="5"/><path d="m18 10 11 7-11 7z"/></svg><span id="hint">选择本地 MP4 同步预览</span></div>
<div id="caption"></div>
</div>
<div class="controls">
<div class="clock"><b id="current"></b><span id="total"></span></div>
<div class="transport"><button id="prev" aria-label="上一帧" title="上一帧 ←">│◀</button><button id="play" aria-label="播放或暂停" title="播放或暂停（空格）">▶</button><button id="next" aria-label="下一帧" title="下一帧 →">▶│</button></div>
<div class="tools"><button id="cc" title="切换字幕叠加" aria-pressed="false">字幕</button><button id="mute">静音</button></div>
</div>
</section>
<aside class="panel"><div class="row sideHead">片段信息<span id="kind" class="caps"></span></div><div id="info"></div></aside>
</div>
<section class="panel sheet" aria-label="剪辑时间线">
<div class="toolbar">时间线 <span class="dim" id="count"></span><span class="right"></span>
<button id="fit">适配</button><input id="zoom" type="range" min="0" max="50" step="1" value="0" aria-label="缩放时间线"><span id="factor" class="caps"></span></div>
<div class="scroll" id="scroll"><div id="grid"></div></div>
</section>
<footer><span id="status"></span><span class="right optional"><kbd>Space</kbd> 播放 / 暂停　 <kbd>←</kbd> <kbd>→</kbd> 逐帧　 <span style="color:#ffdb87">◆</span> 关键帧</span></footer>
</main>
<script type="application/json" id="project">__PROJECT__</script>
<script>
(() => {
"use strict";
const $ = id => document.getElementById(id);
const P = JSON.parse($("project").textContent), end=P.duration, fps=P.fps;
const media=$("video"), grid=$("grid"), scroll=$("scroll");
const names={video:"视频",audio:"音频",text:"字幕"};
const props={position_x:"水平位置",position_y:"垂直位置",rotation:"旋转",
  scale_x:"水平缩放",scale_y:"垂直缩放",uniform_scale:"缩放",alpha:"不透明度",
  saturation:"饱和度",contrast:"对比度",brightness:"亮度",volume:"音量"};
const tracks=kind=>P.tracks.filter(t=>t.kind===kind);
const clips=P.tracks.flatMap(t=>t.clips), subtitles=tracks("text").flatMap(t=>t.clips);
const view=[...tracks("text").reverse(),...tracks("video").reverse(),...tracks("audio")];
let time=0, active=null, scale=1, rail=0, width=1;
let bound=false,playing=false,request=0,last=0,videoURL=null,cc=!P.video;
const pad=v=>String(v).padStart(2,"0");
function clock(t){
  const f=Math.round(t*fps),s=Math.floor(f/fps);
  return [Math.floor(s/3600),Math.floor(s/60)%60,s%60,f%fps].map(pad).join(":");
}
function el(parent,tag,cls="",text=""){
  const node=document.createElement(tag); node.className=cls;node.textContent=text;
  parent.appendChild(node);return node;
}
function stat(key,value,mono=false){
  const row=el($("info"),"div","stat");
  el(row,"span","",key);el(row,"span",mono?"mono":"",value);
}
function select(c){
  if(!c || active===c)return;
  if(active)active.button.classList.remove("active");
  active=c;c.button.classList.add("active");
  const info=$("info");info.replaceChildren();
  $("kind").textContent=c.image?"图片":names[c.track.kind];
  el(info,"h2","",c.title);
  stat("轨道",c.track.name);
  stat("开始",clock(c.start),true);stat("结束",clock(c.start+c.duration),true);
  stat("时长",Number(c.duration.toFixed(4))+" 秒");
  if(c.track.kind!=="text"&&!c.image){
    stat("素材入点",clock(c.source_start||0),true);
    stat("速度",(c.speed??1)+"×");stat("音量",Math.round((c.volume??1)*100)+"%");
  }
  if(c.effects.length){
    el(info,"div","section","片段效果");
    el(info,"div","",c.effects.join(" · ")).style.overflowWrap="anywhere";
  }
  if(c.keyframes?.length){
    el(info,"div","section","关键帧 · 点击定位");
    for(const k of [...c.keyframes].sort((a,b)=>a.time-b.time)){
      const button=el(info,"button","key","◆ "+clock(c.start+k.time)+"  "+(props[k.property]||k.property)+"  "+k.value);
      button.onclick=()=>{pause();seek(c.start+k.time)};
    }
  }
  info.scrollTop=0;
}
function move(reveal=true){
  $("current").textContent=clock(time);
  const left=rail+(width-1)*time/end;
  needle.style.left=left+"px";
  if(reveal && (left>scroll.scrollLeft+scroll.clientWidth-2 || left<scroll.scrollLeft+rail)){
    scroll.scrollLeft=Math.max(0,left-rail-(scroll.clientWidth-rail)*.25);
  }
  const text=cc?subtitles.filter(c=>time>=c.start && time<c.start+c.duration)
                        .map(c=>c.title).join("\n"):"";
  if($("caption").textContent!==text)$("caption").textContent=text;
}
function seek(t,reveal=true){
  time=Math.min(end,Math.max(0,t));
  if(bound)media.currentTime=Math.min(time,media.duration);
  last=performance.now();move(reveal);
}
function pause(){
  playing=false;cancelAnimationFrame(request);media.pause();$("play").textContent="▶";
}
function tick(now){
  if(!playing)return;
  time=Math.min(end,bound?media.currentTime:time+Math.max(0,now-last)/1000);
  last=now;move();
  if(time>=end){pause();return}
  request=requestAnimationFrame(tick);
}
async function toggle(){
  if(playing){pause();return}
  if(time>=end || (bound && time>=media.duration))seek(0);
  playing=true;$("play").textContent="Ⅱ";
  if(bound){
    try {await media.play()} catch(error){
      pause();$("status").textContent="播放受限，请重新选择可播放的本地 MP4。";return;
    }
  }
  if(playing){last=performance.now();request=requestAnimationFrame(tick)}
}
function step(delta){
  pause();seek((Math.round(time*fps)+delta)/fps);
}
function bindStrip(strip){
  let drag=null;
  function scrub(e){
    const box=strip.getBoundingClientRect();
    seek((e.clientX-box.left)/box.width*end,false);
  }
  strip.onpointerdown=e=>{
    if(e.button!==0 || !e.isPrimary)return;
    pause();
    const clip=e.target.closest(".clip")?.clip;
    if(clip)select(clip);
    if(e.target.classList.contains("diamond")){seek(+e.target.dataset.time);return}
    drag=e.pointerId;strip.setPointerCapture(drag);scrub(e);
  };
  strip.onpointermove=e=>{if(e.pointerId===drag)scrub(e)};
  strip.onlostpointercapture=()=>{drag=null};
}
function lane(cls){
  const row=el(grid,"div","lane "+cls);
  const label=el(row,"div","label");
  const strip=el(row,"div","strip");bindStrip(strip);return [label,strip];
}
const [corner,ruler]=lane("ruler");corner.textContent="时间码";corner.classList.add("dim");
for(const track of view){
  const [label,strip]=lane(track.kind);
  const id=track.kind[0].toUpperCase()+(tracks(track.kind).indexOf(track)+1);
  el(label,"span","code",id);el(label,"span","ellipsis",track.name);label.title=track.name;
  for(const c of track.clips){
    const b=el(strip,"button","clip");b.clip=c;c.button=b;c.track=track;
    b.style.left=(c.start/end*100)+"%";b.style.width=(c.duration/end*100)+"%";
    b.title=c.title+" · "+clock(c.start)+" – "+clock(c.start+c.duration);
    el(b,"span","ellipsis",c.title);
    b.onclick=e=>{if(e.detail===0){pause();select(c);seek(c.start)}};
    for(const k of c.keyframes||[]){
      const d=el(b,"i","diamond");d.dataset.time=c.start+k.time;
      d.style.left="clamp(5px,"+(100*k.time/c.duration)+"%,calc(100% - 5px))";
      d.title=(props[k.property]||k.property)+"  "+k.value+" · "+clock(c.start+k.time);
    }
  }
}
const needle=el(grid,"div");needle.id="needle";
function layout(){
  rail=corner.offsetWidth;
  width=Math.max(1,(scroll.clientWidth-rail)*scale);
  grid.style.width=(width+rail)+"px";
  ruler.replaceChildren();
  const minStep=94*end/width;
  const steps=[1/fps,2/fps,5/fps,.25,.5,1,2,5,10,15,30,60,120,300,600,1800,3600];
  const interval=steps.find(v=>v>=minStep) || Math.ceil(minStep/3600)*3600;
  for(let i=0; i*interval<end; i++){
    const t=i*interval, x=t/end*width;
    if(x>width-68 && i>0)break;
    const label=clock(t);
    el(ruler,"div","tick",interval<1 ? label.slice(3) : label.slice(0,8)).style.left=x+"px";
  }
  $("factor").textContent=Number(scale.toFixed(1))+"×";
  move();
}
function captions(){
  $("cc").setAttribute("aria-pressed",String(cc));
  $("cc").style.color=cc?"var(--hot)":"";move(false);
}
function attach(src){
  pause();bound=false;media.src=src;media.load();
  $("hint").textContent="正在载入视频…";$("placeholder").hidden=false;
}
media.onloadedmetadata=()=>{
  pause();bound=true;$("placeholder").hidden=true;seek(time);
  $("status").textContent=Math.abs(media.duration-end)>Math.max(.1,1/fps)?
    "视频与时间线时长不同，请确认预览文件。":"预览已同步";
};
media.onended=()=>{time=Math.min(end,media.currentTime);pause();move()};
media.onerror=()=>{
  pause();bound=false;$("placeholder").hidden=false;$("hint").textContent="无法播放，请选择本地 MP4";
  $("status").textContent="可独立查看时间线与字幕。";cc=true;captions();
};
$("choose").onclick=()=>$("file").click();
$("file").onchange=e=>{
  const f=e.target.files[0];if(!f)return;
  e.target.value="";
  if(!/\.mp4$/i.test(f.name)){$("status").textContent="请选择 MP4 视频。";return}
  if(videoURL)URL.revokeObjectURL(videoURL);
  videoURL=URL.createObjectURL(f);cc=false;captions();attach(videoURL);
};
$("mute").onclick=()=>{media.muted=!media.muted;$("mute").textContent=media.muted?"取消静音":"静音"};
$("play").onclick=toggle;media.onclick=toggle;
$("prev").onclick=()=>step(-1);$("next").onclick=()=>step(1);
$("cc").onclick=()=>{cc=!cc;captions()};
$("zoom").oninput=()=>{scale=Math.pow(2,$("zoom").value/10);layout()};
$("fit").onclick=()=>{$("zoom").value=0;scale=1;layout()};
window.addEventListener("resize",layout);
document.addEventListener("keydown",e=>{
  if(e.altKey||e.ctrlKey||e.metaKey||(e.target.tagName==="INPUT"&&e.code!=="Space"))return;
  if(e.code==="Space"){
    e.preventDefault();if(!e.repeat)toggle();
  }else if(e.key==="ArrowLeft"||e.key==="ArrowRight"){
    e.preventDefault();step(e.key==="ArrowLeft"?-1:1);
  }else if(e.key==="Home"||e.key==="End"){
    e.preventDefault();pause();seek(e.key==="Home"?0:end);
  }
});
$("title").textContent=P.name;document.title=P.name+" · BOOX";
$("revision").textContent="V"+String(P.revision).padStart(2,"0");
$("spec").textContent=P.width+" × "+P.height+"   /   "+fps+" FPS";
$("count").textContent=view.length+" 轨 · "+clips.length+" 段";
$("total").textContent=" / "+clock(end);
$("status").textContent="时间线模式 · 选择 MP4 可同步预览";
select(clips.find(c=>c.track.kind==="video")||clips[0]);layout();captions();
if(P.video)attach(P.video);
})();
</script>
</html>"""
