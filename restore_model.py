"""Restore the local speech model, or the optional teacher with --design."""

import argparse
import hashlib

from voice_studio.paths import ROOT

MODELS = {
    "Base-8bit": (
        "e7dd0585652209fa0d7783659aad4e8a324de11c",
        "b965c581ccf6aa852a4124feeb7a8a111542ee7b213139368b4cc7ba7fd4728b",
    ),
    "VoiceDesign-4bit": (
        "5c390979e4b93af5f2932f90742ca99c7dd04687",
        "d8627de7ef411f6775182925059e140a9e1edb1fde8feeb540b4fba0edee1e58",
    ),
}


def weights(variant):
    main_hash = MODELS[variant][1]
    return {
        "model.safetensors": main_hash,
        "speech_tokenizer/model.safetensors": "836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258",
    }


REQUIRED = (
    "config.json",
    "vocab.json",
    "merges.txt",
    "tokenizer_config.json",
    "generation_config.json",
    "speech_tokenizer/config.json",
)


def missing(folder, variant):
    return [
        name
        for name in (*REQUIRED, *weights(variant))
        if not (folder / name).is_file() or (folder / name).stat().st_size == 0
    ]


def damaged(folder, variant):
    failures = []
    for name, expected in weights(variant).items():
        with (folder / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                failures.append(name)
    return failures


def restore(variant):
    revision = MODELS[variant][0]
    model = "Qwen3-TTS-12Hz-1.7B-" + variant
    folder = ROOT / "models" / model
    if missing(folder, variant):
        from huggingface_hub import snapshot_download

        snapshot_download(
            "mlx-community/" + model,
            revision=revision,
            local_dir=folder,
            allow_patterns=["*.safetensors", "*.json", "*.txt", "README.md"],
        )
    failures = missing(folder, variant) or damaged(folder, variant)
    if failures:
        raise ValueError("文件校验失败，请移走无效文件后重试 " + "、".join(failures))
    print("OK", variant, *weights(variant))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--design", action="store_true")
    restore("VoiceDesign-4bit" if parser.parse_args().design else "Base-8bit")
