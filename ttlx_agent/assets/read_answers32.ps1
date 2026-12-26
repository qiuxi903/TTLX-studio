param(
  [Parameter(Mandatory = $true)][string]$ModelPath,
  [Parameter(Mandatory = $true)][string]$AnswerDir
)

# Legacy answer files are gzip-compressed .NET BinaryFormatter streams whose
# type lives in the 32-bit-only TTLX.Model.dll.  This helper must be run by
# C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe (32-bit).
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
try { [void][Reflection.Assembly]::LoadFrom($ModelPath) } catch {
  [Console]::Error.WriteLine("LOAD_FAIL`t" + $_.Exception.Message)
  exit 2
}
if (-not (Test-Path -LiteralPath $AnswerDir)) { exit 0 }
$files = Get-ChildItem -LiteralPath $AnswerDir -File -ErrorAction SilentlyContinue | Sort-Object Name
foreach ($f in $files) {
  $fs = $null
  $gz = $null
  try {
    $fs = [IO.File]::Open($f.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    $gz = New-Object IO.Compression.GZipStream($fs, [IO.Compression.CompressionMode]::Decompress)
    $o = (New-Object Runtime.Serialization.Formatters.Binary.BinaryFormatter).Deserialize($gz)
    if ($null -ne $o -and [string]$o.QueType -eq '1') {
      $ans = [string]$o.Answer
      $ticks = $f.LastWriteTimeUtc.Ticks
      [Console]::Out.WriteLine(("{0}`t{1}`t{2}" -f $f.Name, $ans, $ticks))
    }
  } catch {
    [Console]::Error.WriteLine(("ERR`t{0}`t{1}" -f $f.Name, $_.Exception.Message))
  } finally {
    if ($gz) { $gz.Dispose() }
    if ($fs) { $fs.Dispose() }
  }
}

