"""本机 Qwen3-TTS 示例。用 --instruct 设计声音，或用 --reference 复用音色。"""

import argparse
import hashlib
import json
from pathlib import Path

# 先加载项目的离线配置和 M5 兼容设置，再在 speak 里导入 MLX。
from offline import MODEL, ROOT

DESIGN = ROOT / "models/Qwen3-TTS-12Hz-1.7B-VoiceDesign-4bit"


def speak(
    text,
    *,
    instruct=None,
    reference=None,
    ref_text=None,
    out=None,
    seed=42,
    lang="chinese",
):
    """一次生成一句。返回 WAV 路径，旁边的 JSON 保存台词供复用。"""
    import mlx.core as mx
    import numpy as np
    import soundfile as sf
    from mlx_audio.tts.utils import load_model

    text = text.strip()
    if not text or len(text) > 480 or "\n" in text or "\r" in text:
        raise ValueError("请提供 1 到 480 个字符的单行台词。")
    if bool(instruct) == bool(reference):
        raise ValueError("声音描述和参考录音请选择一种。")
    if instruct:
        if not instruct.strip() or ref_text is not None:
            raise ValueError("设计新声音只需要非空的声音描述和台词。")
        checkpoint = DESIGN
        inputs = {"instruct": instruct.strip()}
    else:
        checkpoint = MODEL
        p = Path(reference).expanduser()
        if not p.is_file():
            raise ValueError(f"未找到参考音频 {p}")
        if ref_text is None:
            sidecar = p.with_suffix(".json")
            if not sidecar.is_file():
                raise ValueError("自己的录音请用 --ref-text 传入录音原文。")
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            if (
                not isinstance(data, dict)
                or data.get("sha256") != hashlib.sha256(p.read_bytes()).hexdigest()
            ):
                raise ValueError("无法核对参考文本，请用 --ref-text 明确提供录音原文。")
            ref_text = data.get("text")
        if not isinstance(ref_text, str) or not ref_text.strip():
            raise ValueError("参考音频需要提供对应的原文。")
        inputs = {"ref_audio": str(p), "ref_text": ref_text.strip()}
    if not (checkpoint / "model.safetensors").is_file():
        raise ValueError(f"本地模型缺失 {checkpoint}")
    meta = {
        "model": checkpoint.name,
        "text": text,
        "lang_code": lang,
        "seed": seed,
        **inputs,
    }
    tag = hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()[:12]
    path = Path(out).expanduser() if out else ROOT / "audio/offline" / f"demo-{tag}.wav"
    if path.suffix.lower() != ".wav":
        raise ValueError("请用 .wav 文件名。")
    note = path.with_suffix(".json")
    if path.exists() or note.exists():
        raise ValueError(f"成品或记录已存在，请用 --out 换个文件名。已有路径 {path}")
    mx.set_cache_limit(220 * 1024**2)
    model = load_model(checkpoint)
    mx.random.seed(seed)
    result = next(
        model.generate(
            text=text,
            lang_code=lang,
            **inputs,
            temperature=0.75,
            top_k=40,
            top_p=0.94,
            max_tokens=min(1600, max(150, 8 * len(text))),
        )
    )
    audio = np.asarray(result.audio, dtype=np.float32).reshape(-1)
    if (
        not np.isfinite(audio).all()
        or len(audio) < result.sample_rate * 0.12
        or np.max(np.abs(audio)) < 0.005
    ):
        raise ValueError("未生成有效音频，请换个随机种子或检查台词。")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        sf.write(
            f,
            audio * 0.88 / np.max(np.abs(audio)),
            result.sample_rate,
            format="WAV",
            subtype="PCM_16",
        )
    meta["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with note.open("x", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("text", help="要朗读的台词")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--instruct", help="声音描述，传入 VoiceDesign")
    mode.add_argument("--reference", type=Path, help="参考录音，传入 Base")
    ap.add_argument(
        "--ref-text", help="录音本身说的原文。本示例生成的同名 JSON 可以自动提供"
    )
    ap.add_argument("--lang", default="chinese", choices=["chinese", "english", "auto"])
    ap.add_argument("--seed", default=42, type=int)
    ap.add_argument("--out", type=Path, help="目标 WAV，可省略")
    args = ap.parse_args()
    try:
        print(speak(**vars(args)).resolve())
    except (ValueError, FileExistsError) as error:
        ap.error(str(error))
