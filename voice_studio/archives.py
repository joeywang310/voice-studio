"""Small, bounded ZIPs. Only read allow-listed entries, never extract user paths."""

import io
import zipfile
import zlib
from pathlib import Path


def encode(files):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in files.items():
            archive.writestr(name, value)
    return result.getvalue()


def decode(raw, *, label, limits, required, max_bytes):
    if len(raw) > max_bytes:
        raise ValueError(f"{label}过大。")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            names = {item.filename for item in entries}
            if len(entries) != len(names) or not required <= names <= limits.keys():
                raise ValueError(f"请选择 Voice Studio 导出的{label} ZIP。")
            for item in entries:
                if (
                    item.file_size > limits[item.filename]
                    or item.compress_type
                    not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                    or item.flag_bits & 1
                ):
                    raise ValueError(f"{label}文件过大或编码不受支持。")
            return {item.filename: archive.read(item) for item in entries}
    except (
        zipfile.BadZipFile,
        EOFError,
        zlib.error,
        NotImplementedError,
        OSError,
    ) as exc:
        raise ValueError(f"{label}损坏或文件格式有误。") from exc


def read(path, limit):
    with Path(path).expanduser().open("rb") as file:
        return file.read(limit + 1)


def save(destination, raw):
    path = Path(destination).expanduser().absolute()
    if path.suffix.lower() != ".zip":
        raise ValueError("请使用 .zip 文件名。")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        try:
            file.write(raw)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    return str(path)
