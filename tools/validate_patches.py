#!/usr/bin/env python3
"""
Static validator & ModuleManager simulator for SystemHeat-CryoTanks-KSPIE-Fix.

Validates:
1. Syntax of all .cfg patch files (balanced braces/brackets, valid :NEEDS/:LAST).
2. Full simulation against a real KSP ModuleManager.ConfigCache under two modes:
   - Mode A: Standalone (without CKAN SystemHeat-CryoTanks)
   - Mode B: Coexistence (after official SystemHeat-CryoTanks 0.9.1 runs)
3. Asserts zero NRE risks (every FuelName exists in RESOURCE_DEFINITION),
   zero 0 K cryocooler bugs, zero volume=0 NaN bugs, zero leftover EC boiloff
   modules, and zero duplicate ModuleSystemHeat / BOILOFFCONFIG entries.
"""

import copy
import fnmatch
import glob
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH_DIR = os.path.join(REPO_ROOT, "GameData", "SystemHeatCryoKSPIE", "Patches")
DEFAULT_CACHE = os.path.expanduser(
    "~/.local/share/Steam/steamapps/common/Kerbal Space Program/GameData/ModuleManager.ConfigCache"
)


# ---- Minimal KSP ConfigNode Parser ----

class Node:
    def __init__(self, ntype):
        self.type = ntype
        self.values = []   # list of (key, val)
        self.nodes = []    # list of Node

    def get_value(self, key, default=None):
        for k, v in self.values:
            if k == key:
                return v
        return default

    def has_value(self, key):
        return any(k == key for k, _ in self.values)

    def set_value(self, key, val):
        for i, (k, _) in enumerate(self.values):
            if k == key:
                self.values[i] = (key, str(val))
                return
        self.values.append((key, str(val)))

    def delete_value(self, key):
        self.values = [(k, v) for k, v in self.values if k != key]

    def get_nodes(self, ntype=None):
        if ntype is None:
            return list(self.nodes)
        return [n for n in self.nodes if n.type == ntype]


def strip_comments(line):
    idx = line.find("//")
    if idx != -1:
        line = line[:idx]
    return line.strip()


def parse_cfg(text, allow_comments=True):
    root = Node("ROOT")
    stack = [root]
    pending_header = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = strip_comments(raw) if allow_comments else raw.strip()
        if not line:
            continue
        # Handle inline empty blocks like "!MODULE[foo],* {}"
        m_inline = re.match(r"^(.+?)\{\s*\}$", line)
        if m_inline and "=" not in m_inline.group(1):
            n = Node(m_inline.group(1).strip())
            stack[-1].nodes.append(n)
            pending_header = None
            continue
        if line == "{":
            hdr = pending_header if pending_header is not None else "UNNAMED"
            n = Node(hdr)
            stack[-1].nodes.append(n)
            stack.append(n)
            pending_header = None
            continue
        if line.endswith("{") and "=" not in line:
            hdr = line[:-1].strip()
            n = Node(hdr)
            stack[-1].nodes.append(n)
            stack.append(n)
            pending_header = None
            continue
        if line == "}":
            if len(stack) <= 1:
                raise SyntaxError(f"Line {lineno}: unexpected '}}'")
            stack.pop()
            pending_header = None
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            stack[-1].values.append((k.strip(), v.strip()))
            pending_header = None
        else:
            pending_header = line
    if len(stack) != 1:
        raise SyntaxError(f"Unclosed block(s): {[n.type for n in stack[1:]]}")
    return root


# ---- Syntax Check on Patch Files ----

def validate_patch_syntax(patch_files):
    print(f"=== 1. Validating syntax of {len(patch_files)} patch files ===")
    parsed = []
    for path in patch_files:
        with open(path, encoding="utf-8") as f:
            txt = f.read()
        # Check brackets & braces balance outside comments
        brace = bracket = 0
        for lineno, raw in enumerate(txt.splitlines(), 1):
            line = strip_comments(raw)
            if not line:
                continue
            for ch in line:
                if ch == "{":
                    brace += 1
                elif ch == "}":
                    brace -= 1
                elif ch == "[":
                    bracket += 1
                elif ch == "]":
                    bracket -= 1
                if brace < 0 or bracket < 0:
                    raise SyntaxError(f"{path}:{lineno}: unbalanced delimiter")
            # Check no parentheses in :NEEDS[...]
            for nm in re.finditer(r":NEEDS\[([^\]]*)\]", line):
                if "(" in nm.group(1) or ")" in nm.group(1):
                    raise SyntaxError(f"{path}:{lineno}: parentheses are invalid in MM :NEEDS[{nm.group(1)}]")
        if brace != 0 or bracket != 0:
            raise SyntaxError(f"{path}: unclosed brace={brace} bracket={bracket}")
        root = parse_cfg(txt)
        parsed.append((os.path.basename(path), root))
        print(f"  OK: {os.path.basename(path)} ({len(root.nodes)} top-level patches)")
    return parsed


# ---- ModuleManager Constraint Evaluator ----

def split_top_level(expr, sep=","):
    parts = []
    buf = []
    depth = 0
    for ch in expr:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p]


def match_name_pattern(val, pat):
    if val is None:
        return False
    for sub in re.split(r"[,|]", pat):
        if fnmatch.fnmatchcase(val, sub):
            return True
    return False


def check_has(node, has_expr):
    for clause in split_top_level(has_expr, ","):
        if not clause:
            continue
        op = clause[0]
        rest = clause[1:]
        if op in ("@", "!"):
            neg = (op == "!")
            # Parse TYPE[name]:HAS[...]
            m = re.match(r"^([A-Za-z0-9_]+)(?:\[([^\]]*)\])?(?::HAS\[(.*)\])?$", rest)
            if not m:
                raise ValueError(f"Cannot parse node constraint: {clause}")
            ntype, npat, sub_has = m.group(1), m.group(2), m.group(3)
            found = False
            for child in node.get_nodes(ntype):
                if npat is not None and not match_name_pattern(child.get_value("name"), npat):
                    continue
                if sub_has is not None and not check_has(child, sub_has):
                    continue
                found = True
                break
            if neg == found:
                return False
        elif op in ("#", "~"):
            neg = (op == "~")
            m = re.match(r"^([A-Za-z0-9_]+)(?:\[(.*)\])?$", rest)
            if not m:
                raise ValueError(f"Cannot parse value constraint: {clause}")
            key, val_pat = m.group(1), (m.group(2) if m.group(2) is not None else "")
            present = node.has_value(key)
            if val_pat == "":
                matched = present
            elif not present:
                matched = False
            else:
                actual = node.get_value(key)
                if val_pat.startswith("<"):
                    matched = float(actual) < float(val_pat[1:])
                elif val_pat.startswith(">"):
                    matched = float(actual) > float(val_pat[1:])
                else:
                    matched = match_name_pattern(actual, val_pat)
            if neg == matched:
                return False
        else:
            raise ValueError(f"Unknown constraint operator in {clause}")
    return True


def resolve_var(val_expr, node, parent, root_part=None):
    if not val_expr.startswith("#"):
        return val_expr
    # Pure variable reference #$...$ or inline string interpolation #prefix $...$
    def lookup(path):
        if path.startswith("/"):
            cur = root_part
            segs = [s for s in path.split("/") if s]
        elif path.startswith("../"):
            cur = parent
            segs = [s for s in path[3:].split("/") if s]
        else:
            cur = node
            segs = [s for s in path.split("/") if s]
        for seg in segs[:-1]:
            m = re.match(r"^([A-Za-z0-9_]+)\[([^\]]+)\]$", seg)
            if m:
                ntype, npat = m.group(1), m.group(2)
                found = None
                for ch in cur.get_nodes(ntype):
                    if match_name_pattern(ch.get_value("name"), npat):
                        found = ch
                        break
                if found is None:
                    raise KeyError(f"Path segment not found: {seg} in {path}")
                cur = found
            else:
                cur = cur.get_nodes(seg)[0]
        val = cur.get_value(segs[-1])
        if val is None:
            raise KeyError(f"Key not found: {segs[-1]} in {path}")
        return val

    if val_expr.startswith("#$") and val_expr.endswith("$") and val_expr.count("$") == 2:
        return lookup(val_expr[2:-1])
    # Inline interpolation: strip leading '#' and replace every $...$
    body = val_expr[1:]
    return re.sub(r"\$([^$]+)\$", lambda m: lookup(m.group(1)), body)


def apply_patch_body(target, patch_node, parent=None, root_part=None):
    if root_part is None:
        root_part = target
    # Apply value operations first
    for k, v in patch_node.values:
        if k.startswith("!"):
            dkey = k[1:]
            if dkey.endswith(",*"):
                target.delete_value(dkey[:-2])
            else:
                target.delete_value(dkey)
        elif k.startswith("@"):
            # Could be "@key *= val" or "@key /= val" or "@key = val"
            m = re.match(r"^@([A-Za-z0-9_]+)\s*([*/+-])$", k)
            if m:
                key, arith = m.group(1), m.group(2)
                cur = float(target.get_value(key))
                rhs = float(resolve_var(v, target, parent, root_part))
                if arith == "*":
                    cur *= rhs
                elif arith == "/":
                    cur /= rhs
                elif arith == "+":
                    cur += rhs
                elif arith == "-":
                    cur -= rhs
                target.set_value(key, f"{cur:g}")
            else:
                key = k[1:]
                target.set_value(key, resolve_var(v, target, parent, root_part))
        elif k.startswith("%"):
            key = k[1:]
            target.set_value(key, resolve_var(v, target, parent, root_part))
        else:
            target.values.append((k, resolve_var(v, target, parent, root_part)))

    # Apply child node operations
    for sub in patch_node.nodes:
        hdr = sub.type
        if hdr.startswith("!"):
            m = re.match(r"^!([A-Za-z0-9_]+)(?:\[([^\]]*)\])?(?::HAS\[(.*)\])?(,\*)?$", hdr)
            if not m:
                raise ValueError(f"Cannot parse delete header: {hdr}")
            ntype, npat, sub_has, star = m.group(1), m.group(2), m.group(3), m.group(4)
            new_nodes = []
            deleted_any = False
            for ch in target.nodes:
                is_match = (ch.type == ntype)
                if is_match and npat is not None:
                    is_match = match_name_pattern(ch.get_value("name"), npat)
                if is_match and sub_has is not None:
                    is_match = check_has(ch, sub_has)
                if is_match and (star or not deleted_any):
                    deleted_any = True
                    continue
                new_nodes.append(ch)
            target.nodes = new_nodes
        elif hdr.startswith("@"):
            m = re.match(r"^@([A-Za-z0-9_]+)(?:\[([^\]]*)\])?(?::HAS\[(.*)\])?(,\*)?$", hdr)
            if not m:
                raise ValueError(f"Cannot parse edit header: {hdr}")
            ntype, npat, sub_has, star = m.group(1), m.group(2), m.group(3), m.group(4)
            all_matches = bool(star or (npat is None and sub_has is not None))
            matched_once = False
            for ch in target.nodes:
                if ch.type != ntype:
                    continue
                if npat is not None and not match_name_pattern(ch.get_value("name"), npat):
                    continue
                if sub_has is not None and not check_has(ch, sub_has):
                    continue
                apply_patch_body(ch, sub, parent=target, root_part=root_part)
                matched_once = True
                if not all_matches:
                    break
        else:
            # Plain node insert
            new_n = Node(hdr)
            apply_patch_body(new_n, sub, parent=target, root_part=root_part)
            target.nodes.append(new_n)


def parse_top_patch_header(hdr):
    # Extract :LAST[...] and :NEEDS[...] and :AFTER[...]
    pass_tag = None
    needs = None
    m_pass = re.search(r":(LAST|AFTER|BEFORE|FOR)\[([^\]]+)\]", hdr)
    if m_pass:
        pass_tag = (m_pass.group(1), m_pass.group(2))
        hdr = hdr[:m_pass.start()] + hdr[m_pass.end():]
    m_needs = re.search(r":NEEDS\[([^\]]+)\]", hdr)
    if m_needs:
        needs = m_needs.group(1)
        hdr = hdr[:m_needs.start()] + hdr[m_needs.end():]
    m = re.match(r"^@PART\[([^\]]+)\](?::HAS\[(.*)\])?$", hdr.strip())
    if not m:
        raise ValueError(f"Cannot parse top-level @PART header: {hdr}")
    return m.group(1), m.group(2), needs, pass_tag


def check_needs(needs_expr, installed_mods):
    if not needs_expr:
        return True
    mod_lower = {m.lower() for m in installed_mods}
    for and_part in re.split(r"[,&]", needs_expr):
        ok = False
        for or_part in and_part.split("|"):
            if not or_part:
                continue
            neg = or_part.startswith("!")
            mod = or_part[1:] if neg else or_part
            present = mod.lower() in mod_lower
            if (not neg and present) or (neg and not present):
                ok = True
                break
        if not ok:
            return False
    return True


def load_parts_and_resources(cache_path):
    print(f"\n=== 2. Loading real ConfigCache: {cache_path} ===")
    with open(cache_path, encoding="utf-8", errors="replace") as f:
        txt = f.read()
    defined_res = set(
        m.group(1).strip()
        for m in re.finditer(r"RESOURCE_DEFINITION\s*\{[^}]*?\bname\s*=\s*([^\n]+)", txt, re.S)
    )
    parts = []
    for m in re.finditer(r"UrlConfig\s*\{\s*parentUrl = ([^\n]+)\n\s*(PART\s*\{.*?\n\t\})\n\}", txt, re.S):
        url = m.group(1).strip()
        pnode = parse_cfg(m.group(2), allow_comments=False).nodes[0]
        parts.append((url, pnode))
    print(f"  Loaded {len(parts)} PART nodes and {len(defined_res)} RESOURCE_DEFINITIONs")
    return parts, defined_res


def run_simulation(label, base_parts, defined_res, patches_by_file, installed_mods, official_sh_cfg=None):
    print(f"\n=== 3. Simulating: {label} ===")
    parts = copy.deepcopy(base_parts)

    # Optionally run official SystemHeat-CryoTanks (:AFTER[zzz_CryoTanks]) first
    if official_sh_cfg is not None:
        off_root = parse_cfg(official_sh_cfg)
        for p in off_root.nodes:
            ppat, has_expr, needs, _ = parse_top_patch_header(p.type)
            if not check_needs(needs, installed_mods):
                continue
            for _, part in parts:
                if not match_name_pattern(part.get_value("name"), ppat):
                    continue
                if has_expr and not check_has(part, has_expr):
                    continue
                apply_patch_body(part, p, parent=None)

    # Group our patches by :LAST[...] pass name (sorted case-insensitively like PatchList.cs)
    pass_buckets = {}
    for fname, root in patches_by_file:
        for p in root.nodes:
            ppat, has_expr, needs, pass_tag = parse_top_patch_header(p.type)
            pkey = pass_tag[1].lower() if pass_tag else ""
            pass_buckets.setdefault(pkey, []).append((fname, p, ppat, has_expr, needs))

    for pkey in sorted(pass_buckets.keys()):
        hits = 0
        for fname, p, ppat, has_expr, needs in pass_buckets[pkey]:
            if not check_needs(needs, installed_mods):
                continue
            for _, part in parts:
                if not match_name_pattern(part.get_value("name"), ppat):
                    continue
                if has_expr and not check_has(part, has_expr):
                    continue
                apply_patch_body(part, p, parent=None)
                hits += 1
        print(f"  Pass :LAST[{pkey.upper()}]: {hits} patch applications")

    # ---- Assertions ----
    leftover_mct = []
    leftover_cryostat = []
    leftover_tag = []
    leftover_fn_solar = []
    preserved_kspi_receivers = []
    clean_ec_solar_parts = []
    sh_cryo_parts = []
    sh_rad_parts = []
    errors = []

    for url, part in parts:
        pname = part.get_value("name")
        for tv in ("__shck_ifs_cryo", "__shck_rad_area", "__shck_rad_kw", "__shck_rad_conv"):
            if part.has_value(tv):
                leftover_tag.append((pname, tv))
        mod_names = [mod.get_value("name") for mod in part.get_nodes("MODULE")]
        for mod in part.get_nodes("MODULE"):
            mname = mod.get_value("name")
            if mname == "ModuleCryoTank":
                leftover_mct.append(pname)
            elif mname in ("ModuleStorageCryostat", "IFSCryostat", "FNModuleCryostat"):
                leftover_cryostat.append((pname, mname))

        # Validate KSPIE solar panel EC fix (06_KSPIE_SolarPanel_EC_Fix.cfg)
        sp_mods = [m for m in part.get_nodes("MODULE") if m.get_value("name") == "ModuleDeployableSolarPanel"]
        if sp_mods:
            sp_res = sp_mods[0].get_value("resourceName", "ElectricCharge")
            is_kspi_receiver = any(
                rm in mod_names for rm in ("MicrowavePowerReceiverPanel", "MicrowavePowerReceiverDish", "PhotovoltaicPowerReceiverPanel")
            )
            has_fn_wh = "FNSolarPanelWasteHeatModule" in mod_names
            if is_kspi_receiver or sp_res != "ElectricCharge":
                if has_fn_wh:
                    preserved_kspi_receivers.append(pname)
            else:
                if has_fn_wh:
                    leftover_fn_solar.append(pname)
                else:
                    clean_ec_solar_parts.append(pname)
                    if "SolarBeamedPowerReceiver" not in mod_names:
                        for res in part.get_nodes("RESOURCE"):
                            if res.get_value("name") == "Megajoules" and res.get_value("maxAmount") == "0.001":
                                errors.append(f"{pname}: leftover dummy 0.001 Megajoules resource")

        # Validate ModuleSystemHeatRadiator parts
        sh_rads = [m for m in part.get_nodes("MODULE") if m.get_value("name") == "ModuleSystemHeatRadiator"]
        if sh_rads:
            sh_rad_parts.append((url, part))
            if len(sh_rads) > 1:
                errors.append(f"{pname}: duplicate ModuleSystemHeatRadiator ({len(sh_rads)})")
            tc_nodes = sh_rads[0].get_nodes("temperatureCurve")
            if not tc_nodes:
                errors.append(f"{pname}: ModuleSystemHeatRadiator missing temperatureCurve")
            else:
                keys = [v for k, v in tc_nodes[0].values if k == "key"]
                if len(keys) < 2:
                    errors.append(f"{pname}: temperatureCurve has <2 keys: {keys}")
                else:
                    pts = [tuple(float(x) for x in kv.split()[:2]) for kv in keys]
                    if pts[-1][0] <= 0 or pts[-1][1] <= 0:
                        errors.append(f"{pname}: invalid top temperatureCurve point: {pts[-1]}")
            sh_def = [m for m in part.get_nodes("MODULE") if m.get_value("name") == "ModuleSystemHeat"]
            if not sh_def:
                errors.append(f"{pname}: ModuleSystemHeatRadiator missing ModuleSystemHeat")
            else:
                rvol = float(sh_def[0].get_value("volume", "0"))
                if rvol < 0.02:
                    errors.append(f"{pname}: radiator ModuleSystemHeat volume < 0.02 ({rvol})")

        sh_cryos = [m for m in part.get_nodes("MODULE") if m.get_value("name") == "ModuleSystemHeatCryoTank"]
        if not sh_cryos:
            continue
        sh_cryo_parts.append((url, part))
        if len(sh_cryos) > 1:
            errors.append(f"{pname}: duplicate ModuleSystemHeatCryoTank ({len(sh_cryos)})")
        sh_tank_mods = [
            m for m in part.get_nodes("MODULE")
            if m.get_value("name") == "ModuleSystemHeat" and m.get_value("moduleID") == "tank"
        ]
        if len(sh_tank_mods) != 1:
            errors.append(f"{pname}: expected 1 ModuleSystemHeat[tank], got {len(sh_tank_mods)}")
        else:
            vol = float(sh_tank_mods[0].get_value("volume", "0"))
            if vol < 0.05:
                errors.append(f"{pname}: ModuleSystemHeat volume too small ({vol})")

        m = sh_cryos[0]
        base_chc = float(m.get_value("CoolingHeatCost", "0"))
        cfgs = m.get_nodes("BOILOFFCONFIG")
        if not cfgs:
            errors.append(f"{pname}: empty ModuleSystemHeatCryoTank (0 BOILOFFCONFIGs)")
        seen_fuels = set()
        for cfg in cfgs:
            fn = cfg.get_value("FuelName")
            if fn in seen_fuels:
                errors.append(f"{pname}: duplicate BOILOFFCONFIG for {fn}")
            seen_fuels.add(fn)
            if fn not in defined_res:
                errors.append(f"{pname}: FuelName '{fn}' NOT in RESOURCE_DEFINITION (NRE!)")
            temp_vals = [v for k, v in cfg.values if k == "CryocoolerTemperature"]
            if len(temp_vals) != 1:
                errors.append(f"{pname}/{fn}: expected 1 CryocoolerTemperature key, got {len(temp_vals)}")
            chc_vals = [v for k, v in cfg.values if k == "CoolingHeatCost"]
            if len(chc_vals) > 1:
                errors.append(f"{pname}/{fn}: duplicate CoolingHeatCost keys ({chc_vals})")
            temp = float(cfg.get_value("CryocoolerTemperature", "0"))
            if temp < 250 or temp > 500:
                errors.append(f"{pname}/{fn}: invalid CryocoolerTemperature={temp}")
            chc = float(cfg.get_value("CoolingHeatCost", "0"))
            if (base_chc + chc) <= 0:
                errors.append(f"{pname}/{fn}: total CoolingHeatCost <= 0 (base={base_chc}, fuel={chc})")
            rate = float(cfg.get_value("BoiloffRate", "0"))
            if rate <= 0:
                errors.append(f"{pname}/{fn}: BoiloffRate <= 0 ({rate})")

    print(f"  Total ModuleSystemHeatCryoTank parts: {len(sh_cryo_parts)}")
    print(f"  Total ModuleSystemHeatRadiator parts: {len(sh_rad_parts)} (26 baseline + 43 KSPIE = 69)")
    print(f"  Clean EC solar panels (no FNSolarPanelWasteHeatModule): {len(clean_ec_solar_parts)}")
    print(f"  Preserved native KSPIE beamed/MJ solar receivers: {len(preserved_kspi_receivers)} {preserved_kspi_receivers}")
    print(f"  Leftover FNSolarPanelWasteHeatModule on standard EC solar panels: {len(leftover_fn_solar)}")
    print(f"  Leftover ModuleCryoTank: {len(leftover_mct)}")
    print(f"  Leftover ModuleStorageCryostat/IFSCryostat/FNModuleCryostat: {len(leftover_cryostat)}")
    print(f"  Leftover temp tags: {len(leftover_tag)}")
    print(f"  Validation errors: {len(errors)}")
    if leftover_fn_solar:
        errors.append(f"Leftover FNSolarPanelWasteHeatModule on EC panels: {leftover_fn_solar[:5]}")
    if leftover_mct:
        errors.append(f"Leftover ModuleCryoTank: {leftover_mct[:5]}")
    if leftover_cryostat:
        errors.append(f"Leftover cryostats: {leftover_cryostat[:5]}")
    if leftover_tag:
        errors.append(f"Leftover tags: {leftover_tag[:5]}")
    if errors:
        for e in errors[:20]:
            print("  ERROR:", e)
        sys.exit(1)

    # Print sample part summaries
    samples = {"hydrogen-25-3", "nfex-fueltank-stack-tiny-1", "Rockomax32_BW", "CDT2500", "fft-fueltank-fusion-25-1", "ArcjetInlineRcs", "ifsWetCrewCabin16"}
    print("  Sample verified parts:")
    for url, part in sh_cryo_parts:
        pname = part.get_value("name")
        if pname in samples:
            sh = [m for m in part.get_nodes("MODULE") if m.get_value("name") == "ModuleSystemHeat" and m.get_value("moduleID") == "tank"][0]
            ct = [m for m in part.get_nodes("MODULE") if m.get_value("name") == "ModuleSystemHeatCryoTank"][0]
            cfgs = ct.get_nodes("BOILOFFCONFIG")
            f_summary = [(c.get_value("FuelName"), c.get_value("CoolingHeatCost", f"base:{ct.get_value('CoolingHeatCost')}"), c.get_value("CryocoolerTemperature") + "K") for c in cfgs]
            print(f"    - {pname}: vol={sh.get_value('volume')} | CoolingEnabled={ct.get_value('CoolingEnabled')} | fuels({len(f_summary)})={f_summary[:4]}{'...' if len(f_summary)>4 else ''}")


def main():
    cache_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CACHE
    patch_files = sorted(glob.glob(os.path.join(PATCH_DIR, "*.cfg")))
    parsed = validate_patch_syntax(patch_files)
    parts, defined_res = load_parts_and_resources(cache_path)

    installed_base = {"SystemHeat", "CryoTanks", "InterstellarFuelSwitch", "WarpPlugin", "CommunityResourcePack"}
    run_simulation("Mode A (Standalone — no CKAN SystemHeat-CryoTanks)", parts, defined_res, parsed, installed_base)

    # Also test Mode B: with official SystemHeat-CryoTanks 0.9.1 running first
    official_cfg = """
@PART[*]:HAS[@MODULE[ModuleCryoTank]]:AFTER[zzz_CryoTanks]
{
  MODULE
  {
    name = ModuleSystemHeat
    volume = #$../mass$
    @volume *= 0.5
    moduleID = tank
    iconName = Icon_Snow
  }
  @MODULE[ModuleCryoTank]:HAS[@BOILOFFCONFIG:HAS[#FuelName[LqdHe3]]]
  {
    !CoolingCost = deleted
  }
  @MODULE[ModuleCryoTank]:HAS[@BOILOFFCONFIG:HAS[#FuelName[LqdDeuterium]]]
  {
    !CoolingCost = deleted
  }
  @MODULE[ModuleCryoTank]:HAS[#CoolingCost]
  {
    CoolingHeatCost = #$CoolingCost$
    @CoolingHeatCost *= 10
    @CoolingHeatCost /= 3
  }
  @MODULE[ModuleCryoTank]
  {
    @name = ModuleSystemHeatCryoTank
    systemHeatModuleID = tank
    @BOILOFFCONFIG:HAS[#CoolingCost]
    {
      CoolingHeatCost = #$CoolingCost$
      @CoolingHeatCost *= 10
      @CoolingHeatCost /= 3
    }
    @BOILOFFCONFIG:HAS[#FuelName[LqdHydrogen]]
    {
      CryocoolerTemperature = 300
    }
    @BOILOFFCONFIG:HAS[#FuelName[LqdMethane]]
    {
      CryocoolerTemperature = 400
    }
    @BOILOFFCONFIG:HAS[#FuelName[LqdHe3]]
    {
      CoolingHeatCost = 0.22
      CryocoolerTemperature = 350
    }
    @BOILOFFCONFIG:HAS[#FuelName[LqdDeuterium]]
    {
      CoolingHeatCost = 0.25
      CryocoolerTemperature = 300
    }
  }
}
"""
    run_simulation(
        "Mode B (Coexistence — official CKAN SystemHeat-CryoTanks installed)",
        parts, defined_res, parsed, installed_base | {"SystemHeatBoiloff"}, official_sh_cfg=official_cfg
    )
    print("\nALL VALIDATIONS PASSED (0 ERRORS).")


if __name__ == "__main__":
    main()
