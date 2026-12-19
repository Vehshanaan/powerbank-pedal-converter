"""Rev C 升压级的 ngspice 兼容性实验，仅生成本机试验副本。"""
import argparse
import hashlib
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile

MODEL_HASH = "c91728173ee9411268229ccbf88aa8d4238e956f1042c298e7eda3de68e3c45a"
LIB_NAME = "TPS61170_TRANS.lib"
BENCH_NAME = "RevC-U2-load-step.cir"


def load_library(source):
    if source.suffix.lower() == ".zip":
        with ZipFile(source) as archive:
            names = [n for n in archive.namelist() if Path(n).name.lower() == LIB_NAME.lower()]
            if len(names) != 1:
                raise ValueError(f"需要一个 {LIB_NAME}")
            data = archive.read(names[0])
    else:
        data = source.read_bytes()
    data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != MODEL_HASH:
        raise ValueError("模型内容与已核对的 TI SLVM100A 不同，停止转换")
    return data.decode("ascii")


def adapt_library(source, *, stabilize):
    # 显式比较两个布尔量，避免把 PSpice XOR 当成幂运算。
    boolean = r"V\(A\)\s*>\s*\{VTHRESH\}\s*\^\s*\n\+\s*V\(B\)\s*>\s*\{VTHRESH\}"
    expression = "abs(IF(V(A) > {VTHRESH},1,0)-IF(V(B) > {VTHRESH},1,0)) > 0.5"
    text, replaced = re.subn(boolean, expression, source)
    if replaced != 2:
        raise ValueError("XOR/XNOR 模型结构不符")
    if stabilize:
        # 仅供灵敏度分析。0.1 Ω 是仿真内部电阻，不是硬件 BOM 参数。
        text, replaced = re.subn(r"^(R_U5_R1[23]\s+\S+\s+\S+\s+)10n(?=\s*$)", r"\g<1>0.1", text, flags=re.M)
        if replaced != 2:
            raise ValueError("误差放大器钳位支路与预期不同")
    return text


def logic_bench(library):
    measurements = "\n".join(
        f".meas tran {gate}_{state:02b} find v({gate}_out) at={0.25 + 0.5 * state}u"
        for gate in ("xor", "xnor", "and") for state in range(4)
    )
    return f"""XOR and XNOR - sample at 0.25, 0.75, 1.25 and 1.75 us
.include {library}
Va a 0 PWL(0 0 1u 0 1.001u 1 3u 1)
Vb b 0 PWL(0 0 0.5u 0 0.501u 1 1u 1 1.001u 0 1.5u 0 1.501u 1)
X1 a b xor_out XOR2_BASIC_GEN
X2 a b xnor_out XNOR2_BASIC_GEN
X3 a b and_out AND2_BASIC_GEN
.save time v(xor_out) v(xnor_out) v(and_out)
.tran 1n 2u 0 1n
{measurements}
.end
"""


def prepare(source, bench, parent):
    # 防止替换失效，造成网表文件名与实际使用的模型或积分法不符。
    if (re.findall(r"(?im)^[ \t]*\.include\b.*", bench) != [".include " + LIB_NAME]
            or re.findall(r"(?i)\bmethod\s*=\s*\S+", bench) != ["method=trap"]
            or re.findall(r"(?i)\bFAST_MODE\s*=\s*\S+", bench) != ["FAST_MODE=0"]):
        raise ValueError("需要 Rev C 原始试验网表、正常启动和梯形法设置")
    original = load_library(source)
    logic_only = adapt_library(original, stabilize=False)
    diagnostic = adapt_library(original, stabilize=True)
    parent.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="U2-", dir=parent))
    for name, model in (("original", original), ("logic", logic_only), ("diagnostic", diagnostic)):
        library = name + ".lib"
        (directory / library).write_bytes(model.encode("ascii"))
        (directory / f"{name}-gates.cir").write_text(logic_bench(library), encoding="ascii")
        test = bench.replace(".include " + LIB_NAME, ".include " + library)
        if name != "original":
            test = f"Rev C - ngspice {name} model, diagnostic only\n" + test.split("\n", 1)[1]
        (directory / f"{name}-trap.cir").write_text(test, encoding="ascii")
        if name == "diagnostic":
            gear = test.replace("method=trap", "method=gear maxord=2")
            (directory / "diagnostic-gear.cir").write_text(gear, encoding="ascii")
    return directory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, help="TI SLVM100A ZIP 或其中的原始 LIB")
    parser.add_argument("--out", required=True, type=Path, help="独立试验目录的父目录")
    args = parser.parse_args()
    archived_bench = Path(__file__).with_name(BENCH_NAME)
    if archived_bench.is_file():
        bench_text = archived_bench.read_text(encoding="ascii")
    else:
        import electrical_checks
        bench_text = electrical_checks.boost_step_bench()
    print(prepare(args.model, bench_text, args.out))
