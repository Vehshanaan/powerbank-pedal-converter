# Windows x64 项目工具链。压缩包和运行时均保存在仓库内。
[CmdletBinding()]
param([string]$SevenZip)

$ErrorActionPreference = 'Stop'
if ([System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64' -or [Environment]::OSVersion.Platform -ne 'Win32NT') {
    throw '此初始化脚本适用于 Windows x64。'
}
$toolDir = Join-Path $PSScriptRoot '.tools'
New-Item -ItemType Directory -Force $toolDir | Out-Null

function Get-Archive([string]$Name, [string]$Url, [string]$Hash) {
    $path = Join-Path $toolDir $Name
    if ((Test-Path -LiteralPath $path) -and (Get-FileHash -LiteralPath $path).Hash -eq $Hash) {
        return $path
    }
    $pending = "$path.$([guid]::NewGuid()).part"
    try {
        & curl.exe --fail --silent --show-error --location --retry 2 $Url -o $pending
        if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $pending).Hash -ne $Hash) {
            throw "下载失败或 SHA-256 不匹配 $Name"
        }
        Move-Item -LiteralPath $pending -Destination $path -Force
    } finally {
        if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending }
    }
    return $path
}

$kicad = Join-Path $toolDir 'kicad'
$python = Join-Path $kicad 'bin/python.exe'
$kicadReady = Join-Path $kicad '.extracted-10.0.8'
if (-not (Test-Path -LiteralPath $kicadReady)) {
    if (-not $SevenZip) {
        $cmd = Get-Command 7z.exe -ErrorAction SilentlyContinue
        if ($cmd) { $SevenZip = $cmd.Source }
    }
    if (-not $SevenZip) {
        $installed = Get-ItemPropertyValue 'HKLM:\SOFTWARE\7-Zip' Path -ErrorAction SilentlyContinue
        if ($installed) { $SevenZip = Join-Path $installed '7z.exe' }
    }
    if (-not $SevenZip -or -not (Test-Path -LiteralPath $SevenZip -PathType Leaf)) {
        throw '需要 7-Zip。可用 .\setup.ps1 -SevenZip 指定 7z.exe 的完整路径。'
    }
    $installer = Get-Archive 'kicad-10.0.8-x86_64.exe' 'https://github.com/KiCad/kicad-source-mirror/releases/download/10.0.8/kicad-10.0.8-x86_64.exe' '5652b9ed52fca4aa63ec2ec61c8bfd4fab4f6a2fbfdb441def2972b0e9b2dfc7'
    & $SevenZip x -y -bso0 -bsp0 $installer "-o$kicad" 'bin/*' 'lib/*' 'etc/*' 'share/*' '-xr!3dmodels' '-xr!doc' '-xr!demos'
    if ($LASTEXITCODE -ne 0) { throw 'KiCad 解包失败' }
    New-Item -ItemType File -Force $kicadReady | Out-Null
}

$jre = Join-Path $toolDir 'jdk-21.0.13.1+2-jre'
$java = Join-Path $jre 'bin/java.exe'
$jreReady = Join-Path $jre '.extracted'
if (-not (Test-Path -LiteralPath $jreReady -PathType Leaf) -or -not (Test-Path -LiteralPath $java -PathType Leaf)) {
    $zip = Get-Archive 'jre21.zip' 'https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_x64_windows_hotspot_21.0.13.1_2.zip' 'e15ee1e54a5a3b38027a09cedfa87bc3348d7dd3ce50866dd3d9671d7fffc6c1'
    if (Test-Path -LiteralPath $jreReady) { Remove-Item -LiteralPath $jreReady }
    & tar.exe -xf $zip -C $toolDir
    if ($LASTEXITCODE -ne 0) { throw 'JRE 解包失败' }
    New-Item -ItemType File -Force $jreReady | Out-Null
}
$null = Get-Archive 'freerouting-2.1.0.jar' 'https://github.com/freerouting/freerouting/releases/download/v2.1.0/freerouting-2.1.0.jar' '2c07d58f75dac03782664081e7a58b41c25400d871a9fcf166a2ea6fe60d5def'

$venv = Join-Path $PSScriptRoot '.venv'
if (-not (Test-Path -LiteralPath $venv)) {
    & $python -m venv --system-site-packages --without-pip $venv
    if ($LASTEXITCODE -ne 0) { throw 'KiCad Python 虚拟环境创建失败' }
}
$venvPython = Join-Path $venv 'Scripts/python.exe'
& $venvPython (Join-Path $PSScriptRoot 'hardware/v1-usbc-9v/generator/toolchain.py')
if ($LASTEXITCODE -ne 0) { throw '工具链自检失败。已有 .venv 时，请确认它能导入 KiCad 10 的 pcbnew。' }
