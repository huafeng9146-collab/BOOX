import copy
import json
import re
import shutil
import subprocess
from urllib.parse import unquote

import pytest

from boox.review import export_review


@pytest.fixture
def project(tmp_path):
    unsafe = '</script><img src=x onerror="alert(1)"> & <script>'
    return {
        "id": "a",
        "name": "审阅版 · " + unsafe,
        "fps": 25,
        "width": 1024,
        "height": 576,
        "revision": 4,
        "tracks": [
            {
                "name": "主轨",
                "kind": "video",
                "clips": [
                    {
                        "path": str(tmp_path / "private_data" / "画面.mov"),
                        "start": 0,
                        "duration": 3.25,
                        "source_start": 0.75,
                        "keyframes": [{"property": "scale_x", "time": 1.5, "value": 2}],
                        "effects": [{"kind": "filter", "name": unsafe, "params": {}}],
                    }
                ],
            },
            {
                "name": unsafe,
                "kind": "text",
                "clips": [
                    {"text": unsafe, "start": 0, "duration": 0.04},
                    {"text": "你好\n世界", "start": 1.75, "duration": 0.5},
                ],
            },
            {
                "name": "声音",
                "kind": "audio",
                "clips": [
                    {
                        "path": str(tmp_path / "private_data" / "同期声.wav"),
                        "start": 2.5,
                        "duration": 3.5,
                        "volume": 0.4,
                    }
                ],
            },
        ],
    }


def get_data(html):
    return json.loads(
        re.search(
            r'<script type="application/json" id="project">(.*?)</script>', html, re.DOTALL
        ).group(1)
    )


def test_review_private_paths_and_markup(project, tmp_path):
    before = copy.deepcopy(project)
    dest = tmp_path / "样片.html"
    video = tmp_path / "中文 #1&100%.mp4"
    video.write_bytes(b"test")
    result = export_review(project, dest, video)
    assert result == {"path": str(dest), "warnings": []}
    assert project == before
    page = dest.read_text(encoding="utf8")
    data = get_data(page)
    assert data["name"] == project["name"]
    assert data["duration"] == 6
    assert data["video"].startswith("./")
    assert "#" not in data["video"] and unquote(data["video"]) == "./" + video.name
    assert data["tracks"][0]["clips"][0]["title"] == "画面.mov"
    assert "private_data" not in page and str(tmp_path) not in page
    assert page.count("</script>") == 2
    assert "<img" not in page and "innerHTML" not in page
    assert all(x not in page for x in ("https://", "http://", "fetch("))
    with pytest.raises(FileExistsError):
        export_review(project, dest)
    assert dest.read_text(encoding="utf8") == page


def test_review_local_mp4_only(project, tmp_path):
    outside = tmp_path / "sibling"
    outside.mkdir()
    dest = tmp_path / "viewer.html"
    for media in (outside / "a.mp4", tmp_path / "file.js"):
        media.write_bytes(b"")
        with pytest.raises(ValueError, match="MP4"):
            export_review(project, dest, media)
    with pytest.raises(ValueError, match="MP4"):
        export_review(project, dest, tmp_path / "missing.mp4")
    assert not dest.exists()
    with pytest.raises(ValueError):
        export_review(project, tmp_path / "viewer.txt")
    assert export_review(project, dest)["warnings"]
    page = dest.read_text(encoding="utf8")
    assert get_data(page)["video"] is None
    assert "URL.createObjectURL" in page


def test_review_transport_without_browser(project, tmp_path):
    """Exercise the actual inline script with a tiny in-memory DOM shim."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is optional")
    dest = tmp_path / "review.html"
    export_review(project, dest)
    page = dest.read_text(encoding="utf8")
    script = page.split("<script>")[1].split("</script>")[0]
    dom = r"""
const assert = require("node:assert/strict");
class Element {
  constructor(){
    this.children=[];this.dataset={};this.style={};this.classList={add(){},remove(){}};
    this.clientWidth=940;this.offsetWidth=130;this.scrollLeft=0;
  }
  appendChild(node){this.children.push(node)}
  replaceChildren(){this.children=[]}
  setAttribute(key,value){this[key]=value}
  pause(){}
}
const elements={}, get=id=>(elements[id]??=new Element());
const document={
  getElementById:get,createElement:()=>new Element(),
  addEventListener(key,fn){this[key]=fn}
};
const window={addEventListener(){}},cancelAnimationFrame=()=>{};
let tickHandler;
const requestAnimationFrame=handler=>{tickHandler=handler;return 1};
"""
    checks = r"""
assert.equal(get('current').textContent,'00:00:00:00');
assert.equal(get('caption').textContent,JSON.parse(get('project').textContent).tracks[1].clips[0].title);
assert.match(get('count').textContent,/3 .* 4/);
const press = key=>document.keydown({key,code:key,target:{},preventDefault(){}});
press("ArrowRight");
assert.equal(get("current").textContent,"00:00:00:01");
assert.equal(get("caption").textContent,"");
press("ArrowLeft");
press("End");
assert.equal(get("current").textContent,"00:00:06:00");
get('zoom').value=20;get('zoom').oninput();
assert.equal(get('grid').style.width,'3370px');
get('fit').onclick();assert.equal(get('grid').style.width,'940px');
const firstText=get('grid').children[1].children[1].children;
firstText[1].onclick({detail:0});
assert.equal(get('caption').textContent,'你好\n世界');
get('cc').onclick();assert.equal(get('caption').textContent,'');
press("Space");tickHandler(performance.now()+1000);
assert.ok(get('current').textContent.startsWith('00:00:02:'));
press("Space");
"""
    setup = "get('project').textContent=" + json.dumps(json.dumps(get_data(page))) + ";"
    subprocess.run([node, "-"], input=(dom + setup + script + checks).encode(), check=True, timeout=15)
