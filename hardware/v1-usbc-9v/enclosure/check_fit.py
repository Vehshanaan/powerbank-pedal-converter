"""用 OpenSCAD 检查 Rev C-76 试装壳。仅需 Python 标准库，不影响电路构建。"""
import os
from pathlib import Path
import struct
import subprocess
import tempfile


def render(directory, part, *defines):
    path = directory / (part + ".stl")
    command = [os.environ.get("OPENSCAD", "openscad"), "--hardwarnings",
               "--export-format", "binstl", "-o", str(path), "-D", f'part="{part}"']
    for define in defines:
        command.extend(["-D", define])
    result = subprocess.run([*command, str(Path(__file__).with_name("rev_c.scad"))],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    log = result.stdout.decode("utf-8", errors="replace")
    if "WARNING:" in log or "ERROR:" in log:
        raise RuntimeError(log)
    if part == "interference" and "Current top level object is empty" in log:
        return None
    if result.returncode or not path.exists():
        raise RuntimeError(log)
    return path.read_bytes()


def check_mesh(data, dimensions):
    """检查二进制 STL 的有向边配对、单一连通分量和打印方向包围盒。"""
    count, = struct.unpack_from("<I", data, 80)
    if not count or len(data) != 84 + 50 * count:
        raise ValueError("STL 为空或长度错误")
    edges = {}
    for row in struct.iter_unpack("<12x9f2x", data[84:]):
        a, b, c = row[:3], row[3:6], row[6:]
        for u, v in ((a, b), (b, c), (c, a)):
            neighbors = edges.setdefault(u, set())
            if u == v or v in neighbors:
                raise ValueError(f"零长边或重复方向 {u} → {v}")
            neighbors.add(v)
    if any(u not in edges[v] for u in edges for v in edges[u]):
        raise ValueError("存在未闭合边")
    pending, seen = {next(iter(edges))}, set()
    while pending:
        point = pending.pop()
        seen.add(point)
        pending.update(edges[point] - seen)
    if len(seen) != len(edges):
        raise ValueError("壳体存在分离的网格")
    for axis, target in zip(zip(*edges), dimensions):
        if abs(min(axis)) > 0.01 or abs(max(axis) - target) > 0.01:
            raise ValueError(f"包围盒异常，实际范围 {min(axis)}..{max(axis)}，预期 0..{target} mm")
    return count


def main():
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        for part, height in (("base", 12.5), ("lid", 15.55)):
            count = check_mesh(render(directory, part), (82.2, 38.2, height))
            print(f"{part} 网格闭合，单一连通分量，{count} 个三角面")
        if render(directory, "interference") is not None:
            raise ValueError("默认尺寸下发生干涉")
        if render(directory, "interference", "usb_window=[10,9.2]") is None:
            raise ValueError("未检出故意缩窄的 USB 开口")
        print("默认包络无干涉，USB 开口缩至 10 mm 时检出干涉")


if __name__ == "__main__":
    main()
