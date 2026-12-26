"""Integration test for the real 32-bit .NET BinaryFormatter answer reader.

Skipped automatically on machines without the TTLX client / 32-bit PowerShell.
The fixture writes synthetic TTLX.Model.ServiceModeV4.AnswerRecord files with
the same gzip + BinaryFormatter format used by the practice client.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from ttlx_agent.saved_answers import SavedAnswerReader, find_model_dll, find_ps32

MODEL = find_model_dll(r"C:\Program Files (x86)\湖北省技能高考天天乐学学生端")


def _ps32():
    try:
        return str(find_ps32())
    except Exception:
        return ""


pytestmark = pytest.mark.skipif(not MODEL or not _ps32(), reason="TTLX.Model.dll or 32-bit PowerShell not available")


def test_reads_real_binaryformatter_choice_records(tmp_path):
    out = tmp_path / "answers"
    out.mkdir()
    script = tmp_path / "make_fixture.ps1"
    script.write_text(
        r"""
param([string]$Dir, [string]$Model)
$ErrorActionPreference = 'Stop'
$asm = [Reflection.Assembly]::LoadFrom($Model)
$t = $asm.GetType('TTLX.Model.ServiceModeV4.AnswerRecord')
$rows = @(@('201902270907495112','C',1), @('201902270907497965','A',1), @('201902270907499539','D',1), @('201902270907500000','X',2))
foreach ($r in $rows) {
  $o = [Activator]::CreateInstance($t)
  $o.QueNo = $r[0]; $o.Answer = $r[1]; $o.QueType = $r[2]
  $fs = [IO.File]::Create((Join-Path $Dir $r[0]))
  $gz = New-Object IO.Compression.GZipStream($fs, [IO.Compression.CompressionMode]::Compress)
  (New-Object Runtime.Serialization.Formatters.Binary.BinaryFormatter).Serialize($gz, $o)
  $gz.Dispose(); $fs.Dispose()
}
""",
        encoding="utf-8-sig",
    )
    cp = subprocess.run([_ps32(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Dir", str(out), "-Model", str(MODEL)], capture_output=True, timeout=60)
    assert cp.returncode == 0, cp.stderr.decode("utf-8", errors="replace")
    reader = SavedAnswerReader(model_path=MODEL)
    ok, msg = reader.available()
    assert ok, msg
    records = reader.read_dir(out)
    # Non-choice record (QueType=2) must be ignored, like the original helper did.
    assert set(records) == {"201902270907495112", "201902270907497965", "201902270907499539"}
    assert {k: v.answer for k, v in records.items()} == {
        "201902270907495112": "C",
        "201902270907497965": "A",
        "201902270907499539": "D",
    }
    assert all(v.ticks > 0 for v in records.values())


def test_reader_reports_missing_directory(tmp_path):
    reader = SavedAnswerReader(model_path=MODEL)
    with pytest.raises(Exception):
        reader.read_dir(tmp_path / "does-not-exist")

