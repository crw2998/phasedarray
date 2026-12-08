"""What is the LR select net meant to be?  Schematic netlists (module + controller) and the controller board's port pins."""
import sys, re
mod_net, ctl_net, ctl_pcb = sys.argv[1:4]
def nets(path):
    t = open(path).read(); out = {}
    for m in re.finditer(r'\(net \(code "?(\d+)"?\) \(name "([^"]*)"\)(.*?)(?=\n\s*\(net \(code|\Z)', t, re.S):
        out[m.group(2)] = re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"\)(?: \(pinfunction "([^"]*)"\))?', m.group(3))
    return out
print("== module schematic netlist (cad/native/module/mic-module.kicad_sch)")
for name, nodes in nets(mod_net).items():
    print(f"   {name:16} " + ", ".join(f"{r}.{p}" + (f"[{f}]" if f else "") for r, p, f in nodes))
print("\n== controller schematic netlist: nets on microphone-port pins 3 (DATA) and 7 (LR)")
c = nets(ctl_net)
for name, nodes in c.items():
    ports = [(r, p, f) for r, p, f in nodes if re.fullmatch(r"J(1[4-9]|2[01])", r) and p in ("3", "7")]
    if ports:
        print(f"   {name.split('/')[-1]:14} " + ", ".join(f"{r}.{p}[{f}]" for r, p, f in ports))
print("\n== controller E7 board file: net on pin 7 [LR] of each microphone port")
t = open(ctl_pcb).read()
rows = {}
for m in re.finditer(r'\(footprint "', t):
    i = m.start(); depth = 0; j = i
    while True:
        ch = t[j]
        if ch == "(": depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0: break
        j += 1
    blk = t[i:j + 1]
    ref = re.search(r'\(property "Reference" "([^"]+)"', blk); val = re.search(r'\(property "Value" "([^"]+)"', blk)
    if ref and re.fullmatch(r"J(1[4-9]|2[01])", ref.group(1)):
        pins = {}
        for pm in re.finditer(r'\(pad "(\w+)" \w+ \w+.*?\(net \d+ "([^"]*)"\)', blk, re.S):
            pins.setdefault(pm.group(1), pm.group(2))
        rows[ref.group(1)] = (val.group(1) if val else "", pins.get("7"))
for r in sorted(rows, key=lambda s: int(s[1:])):
    print(f"   {r} ({rows[r][0]}): pin 7 -> {rows[r][1]}")
