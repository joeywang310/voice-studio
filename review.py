"""Build the single-file listening comparison from existing exports. No API calls."""

import base64
import json

from offline import ROOT

OUT = ROOT / "audio/comparison"
ITEMS = [
    ("peach", "甜美桃子", "离线微调 · 逐句选录", "video/2cbc0133109f45d1"),
    ("cloud", "火山原声", "合成 2.0 · 朗读指令", "nexus-cloud/mix"),
    ("yuzu", "小柚", "本地原创音色", "video/d293ea44bbe342e1"),
    ("base", "A · 微调关", "基座模型", "comparison/base"),
    ("tuned", "B · 微调开", "相同参考、随机种子和语速", "comparison/tuned"),
]


def build():
    data = {}
    for key, name, desc, folder in ITEMS:
        p = ROOT / "audio" / folder
        j = json.loads((p / "project.json").read_text())
        data[key] = {
            "name": name,
            "desc": desc,
            "duration": j["duration"],
            "src": "data:audio/mpeg;base64,"
            + base64.b64encode((p / "voice.mp3").read_bytes()).decode(),
            "lines": [
                [l["text"], l["startMs"] / 1000, l["endMs"] / 1000] for l in j["lines"]
            ],
        }
        if [s[0] for s in data[key]["lines"]] != [s[0] for s in data["peach"]["lines"]]:
            raise ValueError("试听台词不一致")
    template = (ROOT / "src/review.html").read_text()
    page = template.replace(
        "/*RECORDINGS*/{}", json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    )
    if "data:audio/mpeg" not in page:
        raise ValueError("试听页模板缺失")
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "index.html").write_text(page)
    print(OUT / "index.html")


if __name__ == "__main__":
    build()
