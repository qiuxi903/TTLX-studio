"""TTLX configuration codec tests, including real .NET BinaryFormatter interop."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ttlx_agent.codec import (
    DEFAULT_TYPE_NAME,
    TTLXCodecError,
    UTF8_BOM,
    base_name_for_edit,
    codec_encode,
    codec_encode_file,
    codec_open,
    decode_raw,
    default_capacity,
    encode_nrbf_list,
    format_edit_text,
    is_gzip_base64,
    parse_edit_text,
    parse_nrbf_list,
    unwrap_inner,
    wrap_inner,
    write_edit_file,
)

PS = shutil.which("powershell.exe") or shutil.which("powershell")
pytestmark = pytest.mark.skipif(not PS, reason="Windows PowerShell / .NET Framework not available")


def _make_dotnet_fixture(tmp_path: Path, name: str, items: list[str], capacity: int = 0, version: int = -1) -> bytes:
    """Serialize a real System.Collections.Generic.List<string> with .NET BinaryFormatter."""
    out = tmp_path / f"{name}.bin"
    script = tmp_path / f"make_{name}.ps1"
    data = tmp_path / f"{name}.json"
    data.write_text(json.dumps({"items": items, "capacity": capacity, "version": version}, ensure_ascii=True), encoding="utf-8")
    script.write_text(
        r"""
param([string]$DataFile, [string]$OutFile)
$ErrorActionPreference='Stop'
$cfg = Get-Content -Raw -Encoding UTF8 -LiteralPath $DataFile | ConvertFrom-Json
if ([int]$cfg.capacity -gt 0) {
  $list = [Activator]::CreateInstance([System.Collections.Generic.List[string]], @(,[int]$cfg.capacity))
} else {
  $list = New-Object 'System.Collections.Generic.List[string]'
}
foreach ($x in $cfg.items) { [void]$list.Add([string]$x) }
if ([int]$cfg.version -ge 0) {
  $fld = $list.GetType().GetField('_version', [Reflection.BindingFlags]'NonPublic,Instance')
  $fld.SetValue($list, [int]$cfg.version)
}
$bf = New-Object Runtime.Serialization.Formatters.Binary.BinaryFormatter
$ms = New-Object IO.MemoryStream
$bf.Serialize($ms, $list)
[IO.File]::WriteAllBytes($OutFile, $ms.ToArray())
""",
        encoding="utf-8-sig",
    )
    cp = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-DataFile", str(data), "-OutFile", str(out)], capture_output=True, timeout=60)
    assert cp.returncode == 0, cp.stderr.decode("utf-8", errors="replace") + cp.stdout.decode("utf-8", errors="replace")
    return out.read_bytes()


def _dotnet_deserialize(inner: bytes, tmp_path: Path) -> tuple[list[str], int, int]:
    binfile = tmp_path / "check_inner.bin"
    binfile.write_bytes(inner)
    script = tmp_path / "check_inner.ps1"
    script.write_text(
        r"""
param([string]$Bin)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$bf = New-Object Runtime.Serialization.Formatters.Binary.BinaryFormatter
$fs = [IO.File]::OpenRead($Bin)
try {
  $o = $bf.Deserialize($fs)
  $ver = $o.GetType().GetField('_version', [Reflection.BindingFlags]'NonPublic,Instance').GetValue($o)
  Write-Output ("META`t" + $o.Count + "`t" + $o.Capacity + "`t" + $ver)
  foreach ($x in $o) { Write-Output ("ITEM`t" + $x) }
} finally { $fs.Dispose() }
""",
        encoding="utf-8-sig",
    )
    cp = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Bin", str(binfile)], capture_output=True, timeout=60)
    assert cp.returncode == 0, cp.stderr.decode("utf-8", errors="replace")
    lines = cp.stdout.decode("utf-8").splitlines()
    meta = lines[0].split("\t")
    assert meta[0] == "META"
    return [l.split("\t", 1)[1] for l in lines[1:] if l.startswith("ITEM\t")], int(meta[2]), int(meta[3])


def test_default_nrbf_encoding_matches_dotnet_fresh_lists(tmp_path):
    cases = {
        "plain": ["alpha", "beta", "gamma"],
        "single": ["only"],
        "empty": [],
        "unicode": ["路径 > 项目 < 名称□键□值", "中文行二", 'quote " and backslash \\', "emoji test 测试", "line five"],
    }
    for name, items in cases.items():
        raw = _make_dotnet_fixture(tmp_path, name, items)
        assert encode_nrbf_list(items) == raw, f"{name}: fresh encoder must match .NET byte-for-byte"
        shape = parse_nrbf_list(raw)
        assert shape.items == items
        assert shape.type_name == DEFAULT_TYPE_NAME
        assert shape.capacity == default_capacity(len(items))
        assert shape.version == len(items)


def test_parse_and_rebuild_preserves_capacity_and_version(tmp_path):
    cases = [
        ("cap8_ver7", ["one", "two", "three", "four"], 8, 7),
        ("cap20_ver3", ["one", "two"], 20, 3),
        ("cap300_ver5", ["甲", "乙"], 300, 5),
        ("cap4_ver0", ["only"], 4, 0),
    ]
    for name, items, cap, ver in cases:
        raw = _make_dotnet_fixture(tmp_path, name, items, cap, ver)
        shape = parse_nrbf_list(raw)
        assert shape.items == items and shape.capacity == cap and shape.version == ver
        assert encode_nrbf_list(items, template=shape) == raw, f"{name}: template rebuild must be byte-identical"
    assert default_capacity(0) == 0 and default_capacity(1) == 4 and default_capacity(4) == 4
    assert default_capacity(5) == 8 and default_capacity(9) == 16 and default_capacity(33) == 64


def test_edit_text_and_suffix_rules():
    text = "  keep trailing spaces   \r\n\r\nfirst\r\nsecond\r\n"
    assert parse_edit_text(text) == ["  keep trailing spaces   ", "first", "second"]
    assert parse_edit_text("\ufeffa\r\nb") == ["a", "b"]
    formatted = format_edit_text(["a", "b"])
    assert formatted == "a\r\nb\r\n"
    assert format_edit_text([]) == ""
    assert base_name_for_edit("Edge.edit.txt") == "Edge"
    assert base_name_for_edit("Edge.edit.new.txt") == "Edge"
    assert base_name_for_edit("foo.txt") == "foo"
    assert base_name_for_edit("Edge") == "Edge"


def test_outer_wrapper_roundtrip_and_original_gzip_interop(tmp_path):
    items = ["一行", "two", "three"]
    inner = encode_nrbf_list(items)
    raw = wrap_inner(inner)
    assert raw.startswith(UTF8_BOM) and is_gzip_base64(raw)
    assert unwrap_inner(raw) == inner
    assert decode_raw(raw).items == items
    # Wrap with .NET GZipStream exactly like the original PowerShell tool, then decode in Python.
    binfile = tmp_path / "inner.bin"
    binfile.write_bytes(inner)
    outfile = tmp_path / "wrapped_by_dotnet.txt"
    script = tmp_path / "dotnet_wrap.ps1"
    script.write_text(
        r"""
param([string]$Bin, [string]$Out)
$ErrorActionPreference='Stop'
$inner = [Convert]::ToBase64String([IO.File]::ReadAllBytes($Bin))
$inBytes = [Text.Encoding]::ASCII.GetBytes($inner)
$ms = New-Object IO.MemoryStream
$gz = New-Object IO.Compression.GZipStream($ms, [IO.Compression.CompressionMode]::Compress)
$gz.Write($inBytes, 0, $inBytes.Length); $gz.Dispose()
$outer = [Convert]::ToBase64String($ms.ToArray())
[IO.File]::WriteAllBytes($Out, [byte[]](0xEF,0xBB,0xBF) + [Text.Encoding]::ASCII.GetBytes($outer))
""",
        encoding="utf-8-sig",
    )
    cp = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Bin", str(binfile), "-Out", str(outfile)], capture_output=True, timeout=60)
    assert cp.returncode == 0, cp.stderr.decode("utf-8", errors="replace")
    assert decode_raw(outfile.read_bytes()).items == items
    assert unwrap_inner(outfile.read_bytes()) == inner


def test_codec_open_decode_writes_edit_file_and_backs_up_old_edit(tmp_path):
    items = ["Edge 属性 > 隐私、搜索和服务 > 防止跟踪 < 跟踪防护□TrackProtect□1", "Edge 属性 > 防护级别□ProtectType□平衡", "中文行"]
    raw = wrap_inner(encode_nrbf_list(items, capacity=8, version=7))
    target = tmp_path / "Edge"
    target.write_bytes(raw)
    opened = codec_open(target)
    assert opened["kind"] == "encoded" and opened["count"] == 3 and opened["capacity"] == 8 and opened["version"] == 7
    assert opened["target"] == str(target.resolve())
    edit = tmp_path / "Edge.edit.txt"
    assert opened["edit_path"] == str(edit.resolve()) and edit.is_file()
    assert edit.read_bytes().startswith(UTF8_BOM)
    assert parse_edit_text(edit.read_text(encoding="utf-8-sig")) == items
    assert opened["backup_edit"] is None
    # Second decode with unchanged edit text must not create a .bak.
    again = codec_open(target)
    assert again["backup_edit"] is None and not (tmp_path / "Edge.edit.txt.bak").exists()
    # If the user had an older, different edit file, decoding backs it up first.
    edit.write_text("old edited value\r\n", encoding="utf-8-sig")
    third = codec_open(target)
    bak = tmp_path / "Edge.edit.txt.bak"
    assert third["backup_edit"] == str(bak.resolve()) and bak.is_file()
    assert "old edited value" in bak.read_text(encoding="utf-8-sig")
    assert parse_edit_text(edit.read_text(encoding="utf-8-sig")) == items


def test_codec_encode_unchanged_is_byte_identical_and_modified_preserves_shape(tmp_path):
    items = ["line one", "中文二", "third"]
    original_raw = wrap_inner(encode_nrbf_list(items, capacity=8, version=7))
    target = tmp_path / "Edge"
    target.write_bytes(original_raw)
    opened = codec_open(target)
    edit = Path(opened["edit_path"])
    # Unchanged write: byte-for-byte identical, original backed up.
    res = codec_encode(target, opened["text"], edit_path=edit)
    assert res["ok"] and res["byte_identical"] is True and res["modified"] is False and res["verification"] == "passed"
    assert target.read_bytes() == original_raw
    bak = tmp_path / "Edge.bak"
    assert bak.read_bytes() == original_raw and res["backup"] == str(bak.resolve())
    # Modified write: backup is the old original, capacity/version preserved, readback verified.
    modified = ["line one CHANGED", "中文二", "third", "new fourth line"]
    res2 = codec_encode(target, format_edit_text(modified), edit_path=edit)
    assert res2["ok"] and res2["modified"] is True and res2["byte_identical"] is False and res2["verification"] == "passed"
    assert res2["capacity"] == 8 and res2["version"] == 7 and res2["count"] == 4
    assert bak.read_bytes() == original_raw
    new_raw = target.read_bytes()
    assert new_raw != original_raw and is_gzip_base64(new_raw)
    shape = decode_raw(new_raw)
    assert shape.items == modified and shape.capacity == 8 and shape.version == 7
    assert parse_edit_text(edit.read_text(encoding="utf-8-sig")) == modified
    # Real .NET BinaryFormatter can deserialize the inner binary written by Python.
    inner = unwrap_inner(new_raw)
    dotnet_items, dotnet_cap, dotnet_ver = _dotnet_deserialize(inner, tmp_path)
    assert dotnet_items == modified and dotnet_cap == 8 and dotnet_ver == 7


def test_codec_encode_new_target_from_edit_txt(tmp_path):
    edit = tmp_path / "Edge.edit.txt"
    items = ["first", "second"]
    write_edit_file(edit, items)
    opened = codec_open(edit)
    assert opened["kind"] == "text" and opened["target"] == str((tmp_path / "Edge").resolve()) and opened["count"] == 2
    res = codec_encode_file(edit)
    target = tmp_path / "Edge"
    assert res["ok"] and target.is_file() and res["backup"] is None and res["modified"] is True
    shape = decode_raw(target.read_bytes())
    assert shape.items == items and shape.capacity == 4 and shape.version == 2


def test_codec_error_handling_and_invalid_original_target(tmp_path):
    with pytest.raises(TTLXCodecError):
        codec_open(tmp_path / "missing")
    bogus = tmp_path / "bogus.bin"
    bogus.write_bytes(b"this is neither gzip base64 nor txt")
    with pytest.raises(TTLXCodecError):
        codec_open(bogus)
    corrupt = tmp_path / "corrupt.txt"
    corrupt.write_bytes(base64.b64encode(b"\x1f\x8bnot a real gzip stream"))
    with pytest.raises(TTLXCodecError):
        decode_raw(corrupt.read_bytes())
    with pytest.raises(TTLXCodecError):
        codec_encode(tmp_path / "newtarget", "\r\n\r\n")
    # Existing target that is not a valid TTLX file: original tool backs it up and writes a fresh list.
    target = tmp_path / "Weird"
    target.write_bytes(b"not a ttlx file")
    res = codec_encode(target, "alpha\r\nbeta\r\n")
    assert res["ok"] and (tmp_path / "Weird.bak").read_bytes() == b"not a ttlx file"
    assert decode_raw(target.read_bytes()).items == ["alpha", "beta"]

