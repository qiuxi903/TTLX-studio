"""TTLX configuration codec (decode / edit / restore).

Port of the original ``TTLX-Edit.ps1`` tool.  A TTLX configuration file (for
example ``...\\NET\\3\\Edge``) is wrapped as:

    UTF-8 BOM text -> Base64 -> gzip -> Base64 -> .NET BinaryFormatter(List<string>)

This module implements the wrapper and the NRBF (MS-NRBF) subset needed for
``System.Collections.Generic.List<string>`` in pure Python.  It preserves the
original list capacity / version so an edited file is written back in the same
shape, and an unchanged file stays byte-for-byte identical.  Every write is
read back and compared item by item; the original is kept as ``*.bak``.
"""

from __future__ import annotations

import base64
import gzip
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


class TTLXCodecError(RuntimeError):
    pass


DEFAULT_TYPE_NAME = (
    "System.Collections.Generic.List`1[[System.String, mscorlib, "
    "Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089]]"
)
UTF8_BOM = b"\xef\xbb\xbf"


# --------------------------------------------------------------------------- NRBF reader / writer


def _enc7(value: int) -> bytes:
    if value < 0:
        raise ValueError("negative 7-bit integer")
    out = bytearray()
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise TTLXCodecError("BinaryFormatter 数据被截断")
        b = self.data[self.pos:self.pos + n]
        self.pos += n
        return b

    def u8(self) -> int:
        return self.take(1)[0]

    def i32(self) -> int:
        return struct.unpack("<i", self.take(4))[0]

    def enc7(self) -> int:
        shift = 0
        value = 0
        while True:
            c = self.u8()
            value |= (c & 0x7F) << shift
            if not (c & 0x80):
                return value
            shift += 7
            if shift > 28:
                raise TTLXCodecError("BinaryFormatter 7 位整数非法")

    def lp_bytes(self) -> bytes:
        return self.take(self.enc7())

    def lp_string(self) -> str:
        try:
            return self.lp_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise TTLXCodecError("BinaryFormatter 字符串不是 UTF-8") from exc


@dataclass
class ListShape:
    items: list[str]
    capacity: int
    version: int
    type_name: str
    member_names: list[str]
    member_types_raw: bytes
    root_id: int
    header_id: int
    class_id: int
    array_id: int
    first_string_id: int


def _skip_additional_type_info(r: _Reader, binary_type: int) -> None:
    if binary_type == 0:  # Primitive
        r.u8()
    elif binary_type in (1, 2, 6):  # String / Object / StringArray
        return
    elif binary_type in (3, 4):  # SystemClass / Class
        r.lp_string()
        r.i32()
    elif binary_type == 5:  # ObjectArray
        element_type = r.u8()
        _skip_additional_type_info(r, element_type)
    elif binary_type == 7:  # PrimitiveArray
        r.u8()
    else:
        raise TTLXCodecError(f"不支持的 BinaryTypeEnum: {binary_type}")


def parse_nrbf_list(data: bytes) -> ListShape:
    """Parse a BinaryFormatter stream containing exactly one ``List<string>``."""
    r = _Reader(data)
    if r.u8() != 0x00:
        raise TTLXCodecError("不是 BinaryFormatter 流（缺少 SerializedStreamHeader）")
    root_id = r.i32()
    header_id = r.i32()
    major = r.i32()
    minor = r.i32()
    if major != 1 or minor != 0:
        raise TTLXCodecError(f"不支持的 BinaryFormatter 版本 {major}.{minor}")
    record_type = r.u8()
    if record_type != 0x04:
        raise TTLXCodecError("不是 List<string>：缺少 SystemClassWithMembersAndTypes 记录")
    class_id = r.i32()
    type_name = r.lp_string()
    if not type_name.startswith("System.Collections.Generic.List`1[[System.String"):
        raise TTLXCodecError(f"只支持 BinaryFormatter(List<string>)，实际类型为: {type_name}")
    member_count = r.i32()
    member_names = [r.lp_string() for _ in range(member_count)]
    if member_names != ["_items", "_size", "_version"]:
        raise TTLXCodecError(f"List<string> 字段布局不符合预期: {member_names}")
    types_start = r.pos
    binary_types = [r.u8() for _ in range(member_count)]
    for bt in binary_types:
        _skip_additional_type_info(r, bt)
    member_types_raw = data[types_start:r.pos]
    # _items is string[] (StringArray=6), _size/_version are Int32 primitives.
    if binary_types != [6, 0, 0]:
        raise TTLXCodecError(f"List<string> 字段类型不符合预期: {binary_types}")
    if r.u8() != 0x09:
        raise TTLXCodecError("缺少 _items 的 MemberReference")
    array_ref_id = r.i32()
    size = r.i32()
    version = r.i32()
    if r.u8() != 0x11:
        raise TTLXCodecError("缺少 _items 的 ArraySingleString 记录")
    array_id = r.i32()
    if array_id != array_ref_id:
        raise TTLXCodecError("_items 引用与数组对象 ID 不一致")
    capacity = r.i32()
    if capacity < 0 or size < 0 or version < 0 or capacity < size:
        raise TTLXCodecError("List<string> 的容量 / 长度 / 版本字段非法")
    items: list[str] = []
    known: dict[int, str] = {}
    first_string_id: int | None = None
    index = 0
    while index < capacity:
        rt = r.u8()
        if rt == 0x06:
            obj_id = r.i32()
            try:
                value = r.lp_bytes().decode("utf-8")
            except UnicodeDecodeError as exc:
                raise TTLXCodecError("列表元素不是合法 UTF-8 字符串") from exc
            known[obj_id] = value
            if first_string_id is None:
                first_string_id = obj_id
            if index < size:
                items.append(value)
        elif rt in (0x0A, 0x0D, 0x0E):
            if rt == 0x0A:
                run = 1
            elif rt == 0x0D:
                run = r.u8()
            else:
                run = r.i32()
            if run <= 0 or index + run > capacity:
                raise TTLXCodecError("List<string> 的 null 游程长度非法")
            if index < size:
                raise TTLXCodecError("List<string> 有效元素区出现 null")
            index += run
            continue
        elif rt == 0x09:
            ref_id = r.i32()
            if ref_id not in known:
                raise TTLXCodecError("List<string> 中出现未知字符串引用")
            if index < size:
                items.append(known[ref_id])
        else:
            raise TTLXCodecError(f"List<string> 元素记录类型不受支持: 0x{rt:02X}")
        index += 1
    if len(items) != size:
        raise TTLXCodecError("List<string> 元素数量与 _size 不一致")
    end = r.u8()
    if end != 0x0B:
        raise TTLXCodecError("BinaryFormatter 流缺少 MessageEnd")
    if r.pos != len(data):
        raise TTLXCodecError("BinaryFormatter 流末尾存在未解析数据")
    return ListShape(
        items=items,
        capacity=capacity,
        version=version,
        type_name=type_name,
        member_names=member_names,
        member_types_raw=member_types_raw,
        root_id=root_id,
        header_id=header_id,
        class_id=class_id,
        array_id=array_id,
        first_string_id=first_string_id if first_string_id is not None else array_id + 1,
    )


def default_capacity(count: int) -> int:
    """Capacity growth of an empty .NET List<string> after ``count`` Add calls."""
    if count <= 0:
        return 0
    cap = 4
    while cap < count:
        cap *= 2
    return cap


def encode_nrbf_list(
    items: Iterable[str],
    *,
    template: ListShape | None = None,
    capacity: int | None = None,
    version: int | None = None,
) -> bytes:
    values = [str(x) for x in items]
    n = len(values)
    if template is not None:
        type_name = template.type_name
        member_names = template.member_names
        member_types_raw = template.member_types_raw
        root_id, header_id, class_id = template.root_id, template.header_id, template.class_id
        array_id = template.array_id
        first_string_id = template.first_string_id
        cap_arg = template.capacity if capacity is None else capacity
        ver_arg = template.version if version is None else version
    else:
        type_name = DEFAULT_TYPE_NAME
        member_names = ["_items", "_size", "_version"]
        # BinaryTypeEnum array first: StringArray, Primitive, Primitive;
        # then the AdditionalInfo bytes: (none), Int32, Int32.
        member_types_raw = bytes([6, 0, 0, 8, 8])
        root_id, header_id, class_id, array_id = 1, -1, 1, 2
        first_string_id = 3
        cap_arg = 0 if capacity is None else capacity
        ver_arg = -1 if version is None else version
    cap = cap_arg if (cap_arg and cap_arg >= n) else default_capacity(n)
    ver = ver_arg if ver_arg >= 0 else n
    out = bytearray()
    out += b"\x00" + struct.pack("<iiii", root_id, header_id, 1, 0)
    out += b"\x04" + struct.pack("<i", class_id) + _enc7(len(type_name.encode("utf-8"))) + type_name.encode("utf-8")
    out += struct.pack("<i", len(member_names))
    for name in member_names:
        raw = name.encode("utf-8")
        out += _enc7(len(raw)) + raw
    out += member_types_raw
    out += b"\x09" + struct.pack("<i", array_id) + struct.pack("<ii", n, ver)
    out += b"\x11" + struct.pack("<ii", array_id, cap)
    for i in range(n):
        raw = values[i].encode("utf-8")
        out += b"\x06" + struct.pack("<i", first_string_id + i) + _enc7(len(raw)) + raw
    trailing = cap - n
    if trailing == 1:
        out += b"\x0a"
    elif 2 <= trailing <= 255:
        out += b"\x0d" + bytes([trailing])
    elif trailing > 255:
        out += b"\x0e" + struct.pack("<i", trailing)
    out += b"\x0b"
    return bytes(out)


# --------------------------------------------------------------------------- outer wrapper


def is_gzip_base64(raw: bytes) -> bool:
    try:
        text = raw[3:] if raw.startswith(UTF8_BOM) else raw
        compact = re.sub(rb"\s+", b"", text)
        if not compact:
            return False
        decoded = base64.b64decode(compact, validate=True)
        return len(decoded) > 2 and decoded[0] == 0x1F and decoded[1] == 0x8B
    except Exception:
        return False


def unwrap_inner(raw: bytes) -> bytes:
    """Strip BOM / Base64 / gzip / Base64 and return the BinaryFormatter bytes."""
    text = raw[3:] if raw.startswith(UTF8_BOM) else raw
    compact = re.sub(rb"\s+", b"", text)
    if not compact:
        raise TTLXCodecError("文件为空")
    try:
        outer = base64.b64decode(compact, validate=True)
    except Exception as exc:
        raise TTLXCodecError("不是可识别的 TTLX 编码文件（外层不是合法 Base64）") from exc
    if len(outer) < 2 or outer[0] != 0x1F or outer[1] != 0x8B:
        raise TTLXCodecError("不是可识别的 TTLX 编码文件（Base64 解码后不是 gzip）")
    try:
        inner_text = gzip.decompress(outer).strip()
    except Exception as exc:
        raise TTLXCodecError(f"gzip 解压失败: {exc}") from exc
    try:
        inner = base64.b64decode(inner_text, validate=True)
    except Exception as exc:
        raise TTLXCodecError("内层不是合法 Base64") from exc
    if not inner:
        raise TTLXCodecError("内层 BinaryFormatter 数据为空")
    return inner


def wrap_inner(inner: bytes) -> bytes:
    """Wrap BinaryFormatter bytes exactly as the original tool does (BOM + Base64/gzip/Base64)."""
    inner_b64 = base64.b64encode(inner)
    gz = gzip.compress(inner_b64, compresslevel=9, mtime=0)
    outer = base64.b64encode(gz)
    return UTF8_BOM + outer


def decode_raw(raw: bytes) -> ListShape:
    inner = unwrap_inner(raw)
    return parse_nrbf_list(inner)


# --------------------------------------------------------------------------- edit text / files


def parse_edit_text(text: str) -> list[str]:
    """Split editor text into list items: ignore empty lines, keep all other whitespace."""
    text = text.lstrip("\ufeff")
    items: list[str] = []
    for line in text.splitlines():
        line = line.rstrip("\r")
        if line == "":
            continue
        items.append(line)
    return items


def format_edit_text(items: Iterable[str]) -> str:
    values = list(items)
    body = "\r\n".join(values)
    if values:
        body += "\r\n"
    return body


def base_name_for_edit(name: str) -> str:
    """Mirror Get-BaseName from TTLX-Edit.ps1."""
    if name.endswith(".edit.txt"):
        return name[:-9]
    if name.endswith(".edit.new.txt"):
        return name[:-13]
    if name.endswith(".txt"):
        return name[:-4]
    return name


def write_edit_file(path: Path, items: list[str], *, backup_existing: bool = True) -> str | None:
    """Write UTF-8 BOM + CRLF edit text; returns the backup path if an older different edit file was kept."""
    body = format_edit_text(items)
    backup_note: str | None = None
    if backup_existing and path.exists():
        try:
            old_raw = path.read_bytes()
            if old_raw.startswith(UTF8_BOM):
                old_raw = old_raw[3:]
            old = old_raw.decode("utf-8")
        except Exception:
            old = None
        if old is not None and old != body:
            bak = path.with_name(path.name + ".bak")
            try:
                if bak.exists():
                    bak.unlink()
                path.replace(bak)
                backup_note = str(bak)
            except OSError:
                backup_note = None
    path.write_bytes(UTF8_BOM + body.encode("utf-8"))
    return backup_note


def codec_open(path: str | Path) -> dict[str, Any]:
    """Open either an encoded TTLX file (decode it) or an edit .txt (ready to restore)."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise TTLXCodecError(f"找不到文件: {p}")
    raw = p.read_bytes()
    if is_gzip_base64(raw):
        shape = decode_raw(raw)
        edit_name = base_name_for_edit(p.name) + ".edit.txt"
        edit_path = p.with_name(edit_name)
        backup_edit = write_edit_file(edit_path, shape.items)
        return {
            "kind": "encoded",
            "source": str(p),
            "target": str(p),
            "edit_path": str(edit_path),
            "text": format_edit_text(shape.items),
            "count": len(shape.items),
            "capacity": shape.capacity,
            "version": shape.version,
            "type_name": shape.type_name,
            "backup_edit": backup_edit,
        }
    if p.suffix.lower() == ".txt":
        try:
            text = p.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise TTLXCodecError("可编辑文本不是 UTF-8 编码") from exc
        target = p.with_name(base_name_for_edit(p.name))
        items = parse_edit_text(text)
        return {
            "kind": "text",
            "source": str(p),
            "target": str(target),
            "edit_path": str(p),
            "text": text,
            "count": len(items),
            "capacity": None,
            "version": None,
            "type_name": None,
            "backup_edit": None,
        }
    raise TTLXCodecError("不是可识别的 TTLX 编码文件（Base64+gzip）")


def codec_encode(target: str | Path, text: str, edit_path: str | Path | None = None) -> dict[str, Any]:
    """Write edited items back to the original format with backup + readback verification."""
    target_path = Path(target).expanduser().resolve()
    items = parse_edit_text(text)
    if not items:
        raise TTLXCodecError("文件里没有任何内容，无法还原")
    original_raw: bytes | None = None
    shape: ListShape | None = None
    original_items: list[str] | None = None
    backup_path: Path | None = None
    if target_path.exists():
        if not target_path.is_file():
            raise TTLXCodecError(f"目标不是文件: {target_path}")
        original_raw = target_path.read_bytes()
        try:
            shape = decode_raw(original_raw)
            original_items = shape.items
        except TTLXCodecError:
            shape = None
            original_items = None
        backup_path = target_path.with_name(target_path.name + ".bak")
    unchanged = original_raw is not None and original_items == items
    if unchanged:
        raw_new = original_raw
    else:
        inner_new = encode_nrbf_list(items, template=shape) if shape is not None else encode_nrbf_list(items)
        raw_new = wrap_inner(inner_new)
    # Verify the bytes we are about to write before touching the target.
    precheck = decode_raw(raw_new)
    if precheck.items != items:
        raise TTLXCodecError("写入前校验失败：重新解码的内容与编辑内容不一致")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if original_raw is not None and backup_path is not None:
        backup_path.write_bytes(original_raw)
    tmp = target_path.with_name(target_path.name + ".ttlx-tmp")
    try:
        tmp.write_bytes(raw_new)
        tmp.replace(target_path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    # Read back from the real target.
    try:
        verified = decode_raw(target_path.read_bytes())
        same = verified.items == items
    except Exception as exc:
        same = False
        verified = None
        read_error = str(exc)
    else:
        read_error = ""
    if not same:
        # Best-effort rollback so a failed write never leaves a broken config behind.
        try:
            if original_raw is not None:
                target_path.write_bytes(original_raw)
            elif target_path.exists():
                target_path.unlink()
        except OSError:
            pass
        raise TTLXCodecError(f"回读校验失败，已回滚原文件：{read_error or '内容与写入不一致'}")
    if edit_path:
        ep = Path(edit_path).expanduser().resolve()
        try:
            if ep != target_path:
                write_edit_file(ep, items, backup_existing=False)
        except OSError:
            pass
    backup_str = str(backup_path) if backup_path is not None else None
    if unchanged:
        message = "回读校验通过（与原文件字节级完全一致）"
    elif original_raw is not None:
        message = "回读校验通过（内容一致，与原文件的差异仅来自你修改的内容）"
    else:
        message = "回读校验通过（新建目标文件）"
    return {
        "ok": True,
        "target": str(target_path),
        "backup": backup_str,
        "edit_path": str(Path(edit_path).expanduser().resolve()) if edit_path else None,
        "count": len(items),
        "capacity": verified.capacity if verified else None,
        "version": verified.version if verified else None,
        "byte_identical": bool(unchanged),
        "modified": not unchanged,
        "verification": "passed",
        "message": message,
    }


def codec_encode_file(edit_txt: str | Path) -> dict[str, Any]:
    """Restore an edit .txt file to its target (same naming rule as the original tool)."""
    p = Path(edit_txt).expanduser().resolve()
    if not p.is_file():
        raise TTLXCodecError(f"找不到文件: {p}")
    text = p.read_text(encoding="utf-8-sig")
    target = p.with_name(base_name_for_edit(p.name))
    if target.resolve() == p.resolve():
        raise TTLXCodecError("无法从文件名推导还原目标，请使用 .edit.txt 命名")
    return codec_encode(target, text, edit_path=p)
