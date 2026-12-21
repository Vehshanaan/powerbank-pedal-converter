"""Rev D 子电路复核。只需 Python 3.9+ 标准库和 ngspice。"""
from pathlib import Path
import hashlib, io, re, shutil, subprocess, sys, urllib.request, zipfile, tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = {
    'tlv3011b.lib': ('sbomce3', '31e77c154ea8bb41cc4465d2ffb15f9f17fb2ea5abf6ab03b54c625b78da3f43'),
    'TPS3700_TRANS.LIB': ('sbvm552', '70146a8d6ef83cd116a204446bbe89a730292237c747dac7eda1a55575865952'),
    'tps2552-1_trans.lib': ('slvm422', '0e575315690722ae8640931f93161fadae40f04f8dd666c473ae347447ea53ed'),
    'TPS61170_TRANS.lib': ('slvm100', 'c91728173ee9411268229ccbf88aa8d4238e956f1042c298e7eda3de68e3c45a')
}

def fetch(name, work):
    slug, digest = SOURCES[name]
    local = ROOT / name
    if local.exists():
        data = local.read_bytes()
    else:
        url = 'https://www.ti.com/lit/zip/' + slug
        print('下载', url)
        with urllib.request.urlopen(url, timeout=35) as response:
            archive = zipfile.ZipFile(io.BytesIO(response.read()))
        data = archive.read(next(s for s in archive.namelist() if s.split('/')[-1] == name))
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(name + ' 模型与试跑版本不同，请先核实来源和版本')
    (work / name).write_bytes(data)

def gates(model, gate):
    src = ['Rev D model compatibility', '.include ' + model,
           'VA a 0 PWL(0 0 2u 0 2.01u 1 4u 1)',
           'VB b 0 PWL(0 0 1u 0 1.01u 1 2u 1 2.01u 0 3u 0 3.01u 1)',
           f'X1 a b out {gate}2_BASIC_GEN', '.tran 2n 4u 0 2n']
    return '\n'.join(src + [f'.meas tran bit{i} find v(out) at={i+0.5}u' for i in range(4)] + ['.end',''])

def run(work, name, src):
    (work / name).write_text(src, encoding='ascii')
    p = subprocess.run([exe, '-b', name], cwd=work, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=90)
    log = p.stdout.decode('utf-8', errors='replace')
    (ROOT / (name + '.log')).write_text(log, encoding='utf-8')
    if p.returncode or 'measurements for transient analysis' not in log.lower():
        raise RuntimeError('仿真中断，详见 ' + name + '.log')
    return {key: float(v) for key, v in re.findall(r'(?im)^([a-z0-9_]+)\s+=\s+([-+.\dEe]+)\s*$',log)}

def test(work):
    (work / '.spiceinit').write_text('set ngbehavior=psa\nset num_threads=1\n', encoding='ascii')
    for model in SOURCES:
        fetch(model, work)
    cc = run(work, 'cc.cir', (ROOT/'cc.cir').read_text(encoding='ascii'))
    mon = run(work, 'monitor.cir', (ROOT/'monitor.cir').read_text(encoding='ascii'))
    for key in ['cc1rise','cc1fall','cc2rise','cc2fall','low1','high1','low2','high2','low3']:
        print(f'{key:14s} {cc[key]:.5f} V')
    for key in ['in_up','in_dn','boost_up','boost_dn','enabled','gated']:
        print(f'{key:14s} {mon[key]:.5f} V')
    compatible = True
    for model, label, gate, expected in [
        ('tps2552-1_trans.lib', 'U1', 'XNOR', '1001'),
        ('TPS61170_TRANS.lib', 'U2', 'XNOR', '1001'),
        ('TPS61170_TRANS.lib', 'U2', 'XOR', '0110'),
    ]:
        result = run(work, f'{label}-{gate}.cir', gates(model, gate))
        bits = ''.join('1' if result['bit'+str(i)] > 0.5 else '0' for i in range(4))
        compatible &= bits == expected
        print(label, gate, bits, '通过门逻辑检查' if bits == expected else f'应为 {expected}，模型不兼容')
    print('仅限子电路。未验证整板、9 V 输出或保护能力。')
    return 0 if compatible else 2

if __name__ == '__main__':
    exe = shutil.which(sys.argv[1] if len(sys.argv) > 1 else 'ngspice') or shutil.which('ngspice_con')
    if not exe:
        sys.exit('请安装 ngspice 或在脚本名后写入 ngspice 可执行文件路径。')
    exe = str(Path(exe).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(test(Path(tmp)))
