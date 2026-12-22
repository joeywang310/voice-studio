"""Agent-facing command surface. No native dependencies for help, schema or doctor."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__, spec


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(
            2,
            json.dumps(
                {"code": "usage", "error": message, "help": f"{self.prog} --help"},
                ensure_ascii=False,
            )
            + "\n",
        )


def _identity(cmd):
    cmd.add_argument("id", help="唯一人物 ID，小写字母开头")
    cmd.add_argument("--name", required=True, help="显示名称")
    cmd.add_argument("--lang", choices=spec.LANGUAGES, default="chinese")


def _script(cmd):
    src = cmd.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="文案")
    src.add_argument("--file", help="UTF-8 文案，- 读 stdin")
    src.add_argument("--project", help="工程或 plan 输出的 JSON，- 读 stdin")
    roles = cmd.add_mutually_exclusive_group()
    roles.add_argument("--voice", help="人物 ID，显式指定时覆盖全片")
    roles.add_argument("--dialogue", action="store_true", help="逐行解析 人物ID：台词")
    cmd.add_argument("--title", help="工程标题")
    duration = cmd.add_mutually_exclusive_group()
    duration.add_argument("--target", type=float, help="目标秒数")
    duration.add_argument("--no-target", action="store_true", help="解除时长限制")
    cmd.add_argument(
        "--precise",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="按短字幕分别录制",
    )
    cmd.add_argument(
        "--variants",
        type=int,
        choices=range(1, spec.MAX_VARIANTS + 1),
        default=1,
        help="每句候选数",
    )
    cmd.add_argument(
        "--pick",
        action="append",
        default=[],
        metavar="LINE:VERSION",
        help="从 1 开始，可重复",
    )
    cmd.add_argument("--seed", type=int, help="首句种子，后续逐句加一")
    cmd.add_argument("--mood", choices=("auto", *spec.MOODS), help="全局语气")
    cmd.add_argument("--strength", type=float, help="中文情感强度，0 至 2")
    cmd.add_argument("--tempo", type=float, help="语速，0.8 至 1.2")
    cmd.add_argument("--pause", type=int, help="句后停顿，0 至 3000 毫秒")
    cmd.add_argument(
        "--reference-only",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="仅使用原始参考音，可与训练效果对比",
    )


def parser():
    root = Parser(
        prog="voice",
        description="Voice Studio · 本地千问配音和人物训练，供人或 Agent 使用。",
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True, metavar="COMMAND")
    root.commands = commands.choices
    server = commands.add_parser("serve", help="启动本机工作台")
    server.add_argument("--no-browser", action="store_true", help="只打印启动信息")
    server.add_argument("--port", type=int, default=0, help="默认使用可用端口")
    server.add_argument(
        "--cloud", action="store_true", help="显示可选的云端接口，默认禁用"
    )
    check = commands.add_parser("doctor", help="检查本机环境与模型，不联网")
    check.add_argument(
        "--verify", action="store_true", help="完整校验模型与内置资源 SHA-256"
    )
    commands.add_parser("schema", help="列出机器可读的命令、参数与输入格式")
    commands.add_parser("voices", help="列出可用人物及损坏的档案")
    commands.add_parser("info", help="查看人物样音和训练结果").add_argument("id")
    commands.add_parser("history", help="查找最近导出的本地配音工程").add_argument(
        "--limit", type=int, default=20, help="返回的工程数量，1 至 1000"
    )
    pack = commands.add_parser("pack", help="将自建人物备份为便携 ZIP")
    pack.add_argument("id")
    pack.add_argument("--out", type=Path, required=True)
    restore = commands.add_parser("unpack", help="从人物包导入，不覆盖已有档案")
    restore.add_argument("input", type=Path)
    restore.add_argument("--id", help="新 ID，默认沿用原 ID")
    restore.add_argument("--name", help="新名称，默认沿用原名称")
    add = commands.add_parser("add", help="从录音或声音描述快速创建人物")
    _identity(add)
    add.add_argument("--text", required=True, help="参考音频原文或设计样音的台词")
    src = add.add_mutually_exclusive_group(required=True)
    src.add_argument("--reference", type=Path, help="本地授权录音")
    src.add_argument("--design", help="VoiceDesign 声音描述")
    add.add_argument("--seed", type=int, default=42, help="文字设计种子")
    dataset = commands.add_parser(
        "dataset", help="将录音和有序台词保存为可重训的训练集 ZIP"
    )
    dataset.add_argument("input", help="file/text 清单 JSON，- 读 stdin")
    dataset.add_argument("--out", type=Path, required=True, help="新的 .zip 文件")
    train = commands.add_parser("train", help="用多段录音训练人物专属说话人向量")
    _identity(train)
    train.add_argument(
        "--dataset",
        required=True,
        help="file/text 清单 JSON 或训练集 ZIP，- 读 JSON stdin",
    )
    train.add_argument(
        "--epochs", type=int, default=spec.DEFAULT_EPOCHS, help="最多训练轮数，1 至 12"
    )
    train.add_argument(
        "--dry-run", action="store_true", help="只校验录音和台词，输出质量报告"
    )
    plan = commands.add_parser(
        "plan", help="预检分句、版本、语气和缓存，输出可再用的工程"
    )
    _script(plan)
    run = commands.add_parser("render", help="配音并导出 WAV、MP3、SRT 和剪辑包")
    _script(run)
    run.add_argument(
        "--out", type=Path, help="额外另存为指定 .wav、.mp3 或 .zip，已有文件不覆盖"
    )
    batch = commands.add_parser("batch", help="按 JSON 清单导出独立命名的配音文件")
    batch.add_argument("input", help="id/voice/text 对象的 JSON 数组，- 读 stdin")
    batch.add_argument("--out", type=Path, help="新的输出目录")
    batch.add_argument("--format", default="wav", choices=("wav", "mp3"))
    batch.add_argument("--dry-run", action="store_true", help="预检清单与缓存")
    return root


def arguments(argv=None):
    return parser().parse_args(argv)


def schema():
    commands = {}
    for name, cmd in parser().commands.items():
        args = {}
        for arg in cmd._actions:
            if arg.dest == "help":
                continue
            key = arg.option_strings[0] if arg.option_strings else arg.dest
            args[key] = {
                "type": "flag"
                if arg.nargs == 0
                else "int"
                if arg.type is int
                else "number"
                if arg.type is float
                else "string",
                "required": arg.required,
                **(
                    {"repeatable": True}
                    if isinstance(arg, argparse._AppendAction)
                    else {}
                ),
                **(
                    {"options": arg.option_strings}
                    if len(arg.option_strings) > 1
                    else {}
                ),
                **({"choices": list(arg.choices)} if arg.choices else {}),
                **({"default": arg.default} if arg.default is not None else {}),
                **({"help": arg.help} if arg.help else {}),
            }
        commands[name] = {
            "arguments": args,
            "exclusive": [
                {
                    "required": group.required,
                    "flags": [arg.option_strings[0] for arg in group._group_actions],
                }
                for group in cmd._mutually_exclusive_groups
                if group._group_actions
            ],
        }
    return {
        "version": __version__,
        "commands": commands,
        "inputs": {
            "project": {
                "title": "风的方向",
                "precise": True,
                "lines": [
                    {
                        "voice": "yuzu",
                        "text": "2026 年的第一场风。",
                        "spokenText": "二零二六年的第一场风。",
                        "mood": "natural",
                        "tempo": 1,
                        "pause": 300,
                    }
                ],
            },
            "dataset": [
                {"file": "a.wav", "text": "参考原文"},
                {"file": "b.wav", "text": "训练原文"},
                {"file": "c.wav", "text": "验证原文"},
            ],
            "batch": [{"id": "start", "voice": "yuzu", "text": "出发吧！"}],
        },
        "batchFields": spec.BATCH_FIELDS,
        "exitStream": {
            "result": "stdout",
            "progress": "stderr",
            "error": "stderr:last",
        },
        "limits": {
            "lines": spec.MAX_LINES,
            "characters": spec.MAX_CHARACTERS,
            "lineCharacters": spec.MAX_LINE,
            "clips": [spec.MIN_CLIPS, spec.MAX_CLIPS],
            "clipSeconds": [spec.MIN_SECONDS, spec.MAX_SECONDS],
            "referenceSeconds": [spec.MIN_SECONDS, spec.MAX_REFERENCE_SECONDS],
            "epochs": [1, spec.MAX_EPOCHS],
            "batchItems": [1, spec.MAX_ITEMS],
            "idPattern": "^" + spec.ID_PATTERN + "$",
            "variants": [1, spec.MAX_VARIANTS],
            "seed": [0, 2147483647],
        },
        "exitCodes": {
            "0": "success",
            "1": "failed",
            "2": "usage",
            "130": "interrupted",
        },
    }


def read(path):
    return (
        sys.stdin.read().lstrip("\ufeff")
        if path == "-"
        else Path(path).expanduser().read_text(encoding="utf-8-sig")
    )
