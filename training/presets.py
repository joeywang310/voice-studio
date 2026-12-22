"""Select five recordings from the authored synthetic set for local video narration."""

import hashlib
import json
import shutil

from training.design import ROOT, examples, path_of

p = ROOT / "audio/yuzu"
p.mkdir(exist_ok=True)
pool = {i["id"]: i for i in examples()}
manifest = []
for name, key in [
    ("warm", "anchor"),
    ("curious", "wonder-18"),
    ("adventure", "spark-17"),
    ("night", "hush-14"),
    ("gentle", "tender-02"),
]:
    item = pool[key]
    rel = name + ".wav"
    shutil.copyfile(path_of(item), p / rel)
    manifest.append(
        {
            "voice": "yuzu",
            "file": rel,
            "id": name,
            "text": item["text"],
            "from": key,
            "source": "Qwen3-TTS-12Hz-1.7B-VoiceDesign-4bit",
            "sha256": hashlib.sha256((p / rel).read_bytes()).hexdigest(),
        }
    )
(p / "manifest.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
)
