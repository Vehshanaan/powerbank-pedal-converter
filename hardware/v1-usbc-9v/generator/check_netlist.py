"""独立复核 KiCad kicadsexpr 网表。包括引脚、显式未连接、在板位号与料号。"""
import json
from pathlib import Path
import re
import sys

import design as D


DEFAULT = Path(__file__).resolve().parents[1] / "release" / "reports" / "V1_USBC_9V_netlist.net"


def _parse(text):
    """读取 KiCad 导出的 S 表达式。引号内的括号和转义字符不参与分组。"""
    stack = [[]]
    for token in re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+|"', text):
        if token == "(":
            stack.append([])
        elif token == ")":
            if len(stack) == 1:
                raise ValueError("网表多余右括号")
            item = stack.pop()
            stack[-1].append(item)
        else:
            stack[-1].append(json.loads(token) if token.startswith('"') else token)
    if len(stack) != 1 or len(stack[0]) != 1 or stack[0][0][:1] != ["export"]:
        raise ValueError("不是完整的 KiCad kicadsexpr 网表")
    return stack[0][0]


def _children(item, key):
    return [x for x in item[1:] if isinstance(x, list) and x[:1] == [key]]


def _one(item, key):
    fields = _children(item, key)
    if len(fields) != 1:
        raise ValueError(f"{item[0]} 应有且仅有一个 {key}，实得 {len(fields)}")
    return fields[0]


def _value(item, key):
    field = _one(item, key)
    if len(field) != 2 or not isinstance(field[1], str):
        raise ValueError(f"无效网表字段 {field}")
    return field[1]


def _components(export):
    parts = {p["ref"]: p for p in D.PARTS}
    if len(parts) != len(D.PARTS):
        raise ValueError("design.PARTS 位号重复")
    for component in _children(_one(export, "components"), "comp"):
        ref = _value(component, "ref")
        if ref not in parts:
            raise ValueError(f"网表多余或重复的器件 {ref}")
        part = parts.pop(ref)
        for field, want in (("value", part["value"]), ("footprint", D.footprint_id(part)),
                            ("tstamps", D.symbol_uuid(ref))):
            got = _value(component, field)
            if got != want:
                raise ValueError(f"{ref} {field} 应为 {want}，实得 {got}")
        codes = [_value(prop, "value") for prop in _children(component, "property")
                 if _value(prop, "name") == "LCSC"]
        if codes != [part["lcsc"]]:
            raise ValueError(f"{ref} LCSC 应为 {part['lcsc']!r}，实得 {codes}")
    if parts:
        raise ValueError(f"网表缺少器件 {sorted(parts)}")


def check(path):
    """要求每个引脚恰好出现一次。显式 NC 须单独成网，到达对应的引脚。"""
    export = _parse(Path(path).read_text(encoding="utf-8-sig"))
    _components(export)
    expected = {(p["ref"], pin): net for p in D.PARTS for pin, net in p["pins"].items()}
    for ref, pin in D.NC_PINS:
        if (ref, pin) in expected:
            raise ValueError(f"{ref}.{pin} 同时定义为 NC 和功能引脚")
        expected[ref, pin] = D.nc_net(ref, pin)

    found, codes, seen = {}, set(), set()
    for net in _children(_one(export, "nets"), "net"):
        name, code = _value(net, "name"), _value(net, "code")
        if not name or not code or name in found or code in codes:
            raise ValueError(f"重复或无效网络 {code} {name!r}")
        nodes = _children(net, "node")
        if not nodes:
            raise ValueError(f"{name} 空网络")
        codes.add(code)
        found[name] = set()
        for node in nodes:
            ref, pin = _value(node, "ref"), _value(node, "pin")
            key = ref, pin
            if key in seen:
                raise ValueError(f"{name} 引脚 {ref}.{pin} 重复")
            if expected.get(key) != name:
                raise ValueError(f"{ref}.{pin} 应为 {expected.get(key)!r}，实得 {name}")
            function = D.PIN_NAMES.get(ref, {}).get(pin)
            if ref.startswith("D"):
                function = {"1": "K", "2": "A"}[pin]
            # KiCad 10 导出的 pinfunction 可含 _<脚号> 后缀。
            if function and _value(node, "pinfunction") not in {function, f"{function}_{pin}"}:
                raise ValueError(f"{ref}.{pin} 引脚功能应为 {function}")
            nc = key in D.NC_PINS
            marked = "no_connect" in _value(node, "pintype").split("+")
            if nc != marked or (nc and len(nodes) != 1):
                raise ValueError(f"{ref}.{pin} 的 no_connect 或独立网络错误，期望 NC={nc}，实得 {name}，标记 {marked}")
            seen.add(key)
            found[name].add(key)
    missing = sorted(expected.keys() - seen)
    if missing:
        raise ValueError("网表缺少引脚 " + ", ".join(f"{r}.{p}" for r, p in missing))
    return found


if __name__ == "__main__":
    try:
        nets = check(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
    except (OSError, ValueError) as exc:
        sys.exit(f"网表复核失败：{exc}")
    print(f"网表一致：{len(D.PARTS)} 个位号，{len(nets) - len(D.NC_PINS)} 个功能网络，"
          f"{len(D.NC_PINS)} 个显式未接引脚")
