# Windows PowerShell 5.1 / PowerShell 7。只使用已安装的 KiCad 和官方封装库。
[CmdletBinding()]
param(
    [string]$KiCadBin = $env:KICAD_BIN,
    [switch]$Build
)
$ErrorActionPreference = 'Stop'
$gen = Join-Path $PSScriptRoot 'hardware\v1-usbc-9v\generator'
if (!$KiCadBin) {
    $bins = foreach ($version in @('10.0','9.0')) {
        foreach ($dir in @($env:ProgramFiles, "$env:LOCALAPPDATA\Programs")) {
            Join-Path $dir "KiCad\$version\bin"
        }
    }
    $KiCadBin = $bins | Where-Object {
        (Test-Path -LiteralPath (Join-Path $_ 'python.exe')) -and
        (Test-Path -LiteralPath (Join-Path $_ 'kicad-cli.exe'))
    } | Select-Object -First 1
}
if (!$KiCadBin) { throw '未找到完整的 KiCad。请安装官方封装库并用 -KiCadBin 指定 bin 目录。' }
$python = Join-Path $KiCadBin 'python.exe'
$oldCli = $env:KICAD_CLI
try {
    $env:KICAD_CLI = Join-Path $KiCadBin 'kicad-cli.exe'
    & $python (Join-Path $gen 'toolchain.py')
    if ($LASTEXITCODE) { throw 'KiCad 工具链检查未通过' }
    & $python (Join-Path $gen 'electrical_checks.py')
    if ($LASTEXITCODE) { throw '电路检查未通过' }
    & $python -m unittest discover -s $gen -v
    if ($LASTEXITCODE) { throw '回归测试未通过' }
    if ($Build) {
        & $python (Join-Path $gen 'build_all.py')
        if ($LASTEXITCODE) { throw '生成审阅包失败' }
    }
} finally {
    $env:KICAD_CLI = $oldCli
}
