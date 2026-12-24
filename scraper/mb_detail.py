"""把 data/mb_full_specs.json 的一張主機板整理成主機板頁「詳細規格」要顯示的字。

這個檔案是第一批主機板從原廠規格頁、說明書抄下來的完整規格，華碩、華擎幾乎都有，微星有一部分，
技嘉沒有。之後新上架的主機板由 AI 查，只有 data/mb_products.json 那些欄位，不會在這個檔案裡。

已經在 data/mb_products.json 的項目（M.2 幾條、後方幾孔 USB 等）不重複放。
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Union

Text = Union[str, List[str]]


def detail(spec: Optional[dict]) -> Optional[Dict[str, Text]]:
    """{項目: 字串或一串字}。空字串和空的一串是原廠寫沒有；原廠沒寫的項目不會出現。整張都沒有就回傳 None。

    項目的中文名稱和順序在 web/mb.html 的 LINES、TEXTS。"""
    if spec is None:
        return None
    found = {name: value for name, value in {**_lines(spec), **_texts(spec)}.items() if value is not None}
    # 技嘉只有「Q-Flash Plus」按鈕，跟已經有的「免 CPU 更新 BIOS」是同一件事
    return found if set(found) - {"rb", "fe"} else None


def _lines(spec: dict) -> dict:
    wifi, audio, rear, memory = spec["wifi"], spec["audio"], spec["rear"], spec["memory"]
    inside, bios, raid = spec["internal"], spec["bios"], spec["storage"]["raid"] or {}
    fans, rgb, usb, power, headers = inside["fans"], inside["rgb"], inside["usb"], inside["power"], inside["headers"]
    cpu_fans = None if fans["cpu"] is None else fans["cpu"] + (fans["cpu_opt"] or 0)
    size = spec["size_cm"]
    return {
        "lan": _join([_lan(port) for port in spec["lan"] or []]),
        "wm": wifi["module"],
        "wx": _join([wifi["streams"], _unit(wifi["channel_mhz"], "MHz"), wifi["max_gbps"] and "最高 %g Gbps" % wifi["max_gbps"]], "，"),
        "wb": wifi["bands_ghz"] and "、".join("%g" % band for band in wifi["bands_ghz"]) + " GHz",
        "ws": wifi["slot_only"],
        "ac": audio["codec"], "ach": audio["channels"], "aq": audio["playback"],
        "aj": _unit(rear["audio_jacks"], "個"), "opt": _yes(rear["spdif_optical"]),
        "cp": _connectors(power, {"cpu_8pin": "8-pin", "cpu_4pin": "4-pin"}),
        "xp": _connectors(power, {"pcie_8pin": "8-pin", "pcie_6pin": "6-pin"}),
        "cf": _unit(cpu_fans, "個"), "sf": _unit(fans["chassis"], "個"), "pf": _unit(fans["pump"], "個"),
        "argb": _unit(rgb["argb"], "個"), "rgb": _unit(rgb["rgb"], "個"),
        "f2": _ports(usb["usb2_ports"], usb["usb2_headers"]), "f5": _ports(usb["a_5g_ports"], usb["a_5g_headers"]),
        **{name: _yes(headers[field]) for name, field in HEADERS.items()},
        "ts": _unit(headers["thermal_sensor"], "個"),
        "mt": _join(memory["modules"]), "mc": _unit(memory["channels"], "通道"),
        "ecc": memory["ecc"] and ECC[memory["ecc"]], "xmp": _join(memory["profiles"]),
        "rs": _levels(raid.get("sata") or raid.get("levels")), "rn": _levels(raid.get("nvme")), "rt": _join(raid.get("tech")),
        "bs": _join([_unit(bios["flash_mb"], "MB"), bios["chips"] and "（%s）" % bios["chips"].replace("2 x 128", "128+128")], ""),
        "sz": size and "%g × %g 公分" % tuple(size), "pcb": spec["pcb"], "tdp": _unit(spec["cpu"]["max_tdp_w"], "W"),
        "ps2": _unit(rear["ps2"], "個"), "dpi": _unit(rear["displayport_in"], "個"), "rb": _join(rear["buttons"]),
    }


HEADERS = {
    "tb": "thunderbolt", "tpm": "tpm", "com": "com", "lpt": "lpt", "fa": "front_audio",
    "spd": "spdif", "spk": "speaker", "ci": "chassis_intrusion", "cc": "clear_cmos",
}
ECC = {"non-ECC": "", "ECC": "只能用 ECC", "ECC and non-ECC": "可以用", "CPU dependent": "看 CPU"}


def _texts(spec: dict) -> dict:
    storage, expansion, memory, inside, rear = (spec[name] for name in ("storage", "expansion", "memory", "internal", "rear"))
    raid = storage["raid"] or {}
    speeds = memory["speeds_mts"]
    return {
        "m2": _m2(storage["m2"]), "pc": _slots(expansion["slots"]), "ot": _other_storage(storage["other"]),
        "sh": spec["lane_sharing"],
        "out": _outputs(spec["graphics"]["outputs"]),
        "ms": speeds and [str(speed) for speed in sorted(speeds, reverse=True)],
        "mv": _by_cpu(memory["speed_by_cpu"], str),
        "rv": _by_cpu(raid.get("by_cpu"), _levels),
        "cpu": spec["cpu"]["support"], "os": spec["os"],
        "pw": rear["usb_c_power"],
        "no": _merge(
            memory["notes"], storage["notes"], [raid["note"]] if raid.get("note") else None, expansion["notes"], spec["usb_notes"],
            spec["graphics"]["notes"], spec["wifi"]["notes"], spec["audio"]["notes"], spec["os_notes"], inside["fans"]["other"],
            [spec["note"]] if spec["note"] else None),
        "fe": _merge(
            spec["features"], memory["features"], spec["audio"]["features"], spec["bios"]["features"], spec["cpu"]["notes"],
            expansion["multi_gpu"], spec["manageability"], spec["monitoring"]),
        "in": _merge(inside["power"]["other"], inside["buttons"] and ["%s按鈕" % _spaced(name) for name in inside["buttons"]],
                     inside["other"], rear["other"], spec["remote_management"]),
        "sw": spec["software"], "ax": spec["accessories"], "ce": spec["certifications"],
    }


def _m2(slots: Optional[list]) -> Optional[list]:
    """每條 M.2 一行。只知道速度、不知道是哪一條的就不列，跟上面的條數重複。"""
    if not slots or not any(slot["name"] or slot["from"] or slot["lengths"] for slot in slots):
        return None
    lines = []
    for slot in slots:
        speed = "PCIe " + slot["pcie"] if slot["pcie"] else ""
        if slot["sata"]:
            speed = speed + " 或 SATA" if speed else "SATA"
        lines.append(_line(slot, [(slot.get("cpu"), speed)], _several_cpus(slots)))
    return lines


def _slots(slots: Optional[list]) -> Optional[list]:
    """每種 PCIe 插槽一行。"""
    if not slots or not any(slot["name"] or slot["from"] for slot in slots):
        return None
    lines = []
    for same in _same_slot(slots):
        most = max(slot["count"] for slot in same)
        speeds = [(slot.get("cpu"), ("" if slot["count"] == most else "只有 %d 條 " % slot["count"]) + _slot_speed(slot)) for slot in same]
        lines.append(_line({**same[0], "count": most}, speeds, _several_cpus(slots)))
    return lines


def _same_slot(slots: list) -> List[list]:
    """同一條插槽裝不同 CPU 時速度不同，原廠會寫成好幾筆，合在一起才不會看起來像好幾條。

    每種 CPU 都寫了一樣多筆才能照順序對起來，不然就分開列。"""
    by_cpu: Dict[Optional[str], list] = {}
    for slot in slots:
        by_cpu.setdefault(slot.get("cpu"), []).append(slot)
    fixed = [[slot] for slot in by_cpu.pop(None, [])]
    groups = list(by_cpu.values())
    if len({len(group) for group in groups}) == 1:
        return [list(same) for same in zip(*groups)] + fixed
    return [[slot] for group in groups for slot in group] + fixed


def _slot_speed(slot: dict) -> str:
    mode = slot["mode"] and MODES.sub(lambda found: MODE[found.group()], slot["mode"])
    if not mode or slot["slot"].endswith(" " + mode):  # 「x16 插槽跑 x16」不用再講一次
        return slot["slot"]
    return slot["slot"] + ("（%s）" if mode.startswith("第") else "（跑 %s）") % mode


MODE = {" or ": " 或 ", " / ": "/", ", ": "，", "slot 1": "第 1 條", "slot 2": "第 2 條", " off": "不能用"}
MODES = re.compile("|".join(MODE))


def _line(slot: dict, speeds: List[tuple], several_cpus: bool) -> str:
    """「M2_1：PCIe 5.0 x4，裝 Ryzen 8000 是 PCIe 4.0 x4；接 CPU，可裝 2280」。speeds 是 [(CPU, 速度), ...]。"""
    speeds = [(cpu if several_cpus else None, speed) for cpu, speed in speeds]
    speeds += [(cpu, speed if speed == "not supported" else "PCIe " + speed) for cpu, speed in (slot.get("other_cpu") or {}).items()]
    by_speed: Dict[str, List[str]] = {}  # 速度一樣的 CPU 寫在一起
    for cpu, speed in speeds:
        by_speed.setdefault(speed, []).append(cpu)
    parts = []
    for speed, cpus in by_speed.items():
        if len(by_speed) == 1 and len(speeds) > 1 or None in cpus:  # 裝哪一種 CPU 都一樣
            parts.append(speed)
        else:
            what = "不能用" if speed == "not supported" else speed if speed.startswith("只有") else "是 " + speed
            names = "、".join(map(_cpus, cpus)).replace("Ryzen 8000 (Phoenix 1)、Ryzen 8000 (Phoenix 2)", "Ryzen 8000")
            parts.append("裝 %s %s" % (names, what))
    text = "，".join(part for part in parts if part)
    if slot.get("count", 1) > 1 and "+" not in (slot["name"] or ""):  # 「PCIE2+PCIE3」已經看得出是兩條
        text = "%d 條%s%s" % (slot["count"], "：" if text.startswith("裝") else " ", text)
    about = "，".join(part for part in (SOURCE.get(slot["from"]), slot.get("lengths") and "可裝 " + "／".join(map(str, slot["lengths"]))) if part)
    return (slot["name"] + "：" if slot["name"] else "") + text + ("；" + about if about else "")


SOURCE = {"CPU": "接 CPU", "chipset": "接晶片組"}


def _several_cpus(slots: list) -> bool:
    """整張主機板只寫了一種 CPU，就不用每條都註明。"""
    return len({_cpus(slot["cpu"]) for slot in slots if slot.get("cpu")}) > 1 or any(slot.get("other_cpu") for slot in slots)


def _cpus(name: str) -> str:
    """原廠的寫法不一：「Core (14th & 13th & 12th Gen)」「14th 13th & 12th Gen」都寫成「Core 14／13／12 代」。"""
    generations = re.findall(r"(\d+)th", name)
    if generations:
        return "Core " + "／".join(generations) + " 代"
    name = re.sub(r"Core Ultra ?\(series 2\)", "Core Ultra (Series 2)", name, flags=re.I)
    name = re.sub(r"(\d000) G-?", r"\1G", name)
    return re.sub(r"\s*(?:&|/)\s*", "／", name).replace(" and ", "、")


def _other_storage(ports: Optional[list]) -> Optional[list]:
    lines = []
    for port in ports or []:
        name = port["port"] + (" ×%d" % port["count"] if port["count"] > 1 else "")
        speed = _join([port["pcie"] and "PCIe " + port["pcie"], port["sata"] and "%d 個 SATA" % port["sata"]], " 或 ")
        lines.append(name + _bracket(_join([speed, SOURCE.get(port["from"])], "，")))
    return None if ports is None else lines


def _outputs(ports: Optional[list]) -> Optional[list]:
    """只知道有哪些接孔、不知道版本和解析度的，跟上面的螢幕接孔重複，不列。"""
    if not ports or not any(port["version"] or port["max"] for port in ports):
        return None
    lines = []
    for port in ports:
        name = " ".join(part for part in (port["port"].replace("Gbps DP", " Gbps"), port["version"]) if part)
        most = port["max"] and "最高 " + port["max"].replace(" / ", "、")
        lines.append(_generations(name + (" ×%d" % port["count"] if port["count"] > 1 else "") + _bracket(most)))
    return lines


def _generations(text: str) -> str:
    return re.sub(r" \((\d+)th Gen\)", r" [\1 代]", text).replace(" / ", "、")


def _bracket(text: Optional[str]) -> str:
    return "（%s）" % text if text else ""


def _by_cpu(values: Optional[dict], text) -> Optional[list]:
    return values and ["%s：%s" % (_cpus(name), text(value)) for name, value in values.items()]


def _lan(port: dict) -> str:
    many = " ×%d" % port["count"] if port["count"] > 1 else ""
    return "%s %gG%s%s" % (port["chip"], port["speed_gbps"], many, "（BMC 用）" if port["use"] else "")


def _connectors(power: dict, names: Dict[str, str]) -> Optional[str]:
    if all(power[field] is None for field in names):
        return None
    return "、".join("%s ×%d" % (name, power[field]) for field, name in names.items() if power[field])


def _ports(ports: Optional[int], headers: Optional[int]) -> Optional[str]:
    if not ports:
        return _unit(ports, "孔")
    return "%d 孔" % ports + ("（%d 個接頭）" % headers if headers else "")


def _levels(levels: Optional[list]) -> Optional[str]:
    return levels and "、".join(map(str, levels))


def _yes(value: Union[bool, int, None]) -> Optional[str]:
    return None if value is None else "有" if value else ""


def _unit(value: Union[int, float, None], unit: str) -> Optional[str]:
    return None if value is None else "%g %s" % (value, unit) if value else ""


def _join(parts: Optional[list], mark: str = "、") -> Optional[str]:
    return mark.join(part for part in parts or [] if part) or None


def _merge(*lists: Optional[list]) -> Optional[list]:
    """幾份清單接在一起，重複的只留一個；每一份都沒寫就回傳 None。"""
    return list(dict.fromkeys(item for items in lists for item in items or [])) or None


def _spaced(name: str) -> str:
    return name + " " if name[-1].isascii() else name
