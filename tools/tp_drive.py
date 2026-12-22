#!/usr/bin/env python3
"""Scripted UI walker: runs a step file against one app over adb and saves a
screenshot plus visible texts after every step. Prints only counts."""
import subprocess, sys, time, os, re, shlex, hashlib, xml.etree.ElementTree as ET

PKG, PLAN, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
LOG = open(f"{OUT}/log.txt", "w")
T0 = time.time()
LIMIT = int(os.environ.get("LIMIT", "3000"))
# Never pressed by the walker: money, accounts, agreements, destructive or off-app actions, ads.
NEVER = re.compile(r"(accept|agree|i consent|buy|purchase|subscribe|start .*trial|free trial|continue with|sign ?in|log ?in|sign ?up|register|google|facebook|delete|erase|reset|wipe|rate|share|email|send|call|install|whatsapp|instagram|messenger|test ad|learn more|open ad|advert)", re.I)
n = 0

def adb(*a, timeout=60):
    try:
        return subprocess.run(["adb", *a], capture_output=True, text=True, errors="replace", timeout=timeout).stdout
    except Exception as e:
        return ""

def sh(cmd, timeout=60):
    return adb("shell", cmd, timeout=timeout)

def log(*a):
    LOG.write(" ".join(str(x) for x in a) + "\n"); LOG.flush()

def size():
    m = re.findall(r"(\d+)x(\d+)", sh("wm size"))
    w, h = map(int, m[-1]) if m else (1080, 2340)
    rot = sh("dumpsys window displays | grep -m1 -o 'cur=[0-9]*x[0-9]*'")
    m2 = re.search(r"cur=(\d+)x(\d+)", rot)
    return tuple(map(int, m2.groups())) if m2 else (w, h)

def focus():
    o = sh("dumpsys window | grep -E 'mCurrentFocus'")
    m = re.search(r"mCurrentFocus=Window\{\S+ \S+ (\S+?)\}", o)
    return m.group(1) if m else o.strip()[-120:]

def dump():
    for _ in range(3):
        sh("rm -f /sdcard/w.xml; uiautomator dump /sdcard/w.xml", timeout=40)
        x = adb("shell", "cat", "/sdcard/w.xml")
        if "<hierarchy" in x:
            if re.search(r"isn.t responding", x):
                m = re.search(r'resource-id="android:id/aerr_wait"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x)
                if m:
                    a = list(map(int, m.groups())); sh(f"input tap {(a[0]+a[2])//2} {(a[1]+a[3])//2}")
                    log("  [system dialog: not responding, waited]"); time.sleep(4); continue
            return x
        time.sleep(1.5)
    return ""

def nodes(x):
    out = []
    if "<hierarchy" not in x: return out
    try: root = ET.fromstring(x[x.index("<hierarchy"):])
    except Exception: return out
    def walk(e, inad):
        for c in e:
            if c.tag != "node": continue
            rid, cls = c.get("resource-id", ""), c.get("class", "")
            ad = inad or cls.endswith("WebView") and PKG in c.get("package", "") and "editor" not in rid.lower() \
                 or bool(re.search(r"(:id/(ad_|ads?$|adview|banner|native_ad|fl_adplaceholder|frmmainbanner))", rid, re.I))
            b = list(map(int, re.findall(r"-?\d+", c.get("bounds", ""))))
            if len(b) == 4 and b[2] > b[0] and b[3] > b[1]:
                out.append({"t": c.get("text", ""), "d": c.get("content-desc", ""), "id": rid.split("/")[-1], "cls": cls.split(".")[-1],
                            "pkg": c.get("package", ""), "click": c.get("clickable") == "true" or c.get("checkable") == "true" or cls.endswith("EditText"),
                            "long": c.get("long-clickable") == "true", "checked": c.get("checked") == "true", "scroll": c.get("scrollable") == "true",
                            "en": c.get("enabled") == "true", "x": (b[0]+b[2])//2, "y": (b[1]+b[3])//2, "b": b, "ad": ad})
            walk(c, ad)
    walk(root, False)
    return out

def snap(label):
    """Screenshot + text listing of the current screen."""
    global n
    n += 1
    name = f"{n:04d}"
    sh(f"screencap -p /sdcard/s.png"); adb("pull", "/sdcard/s.png", f"{OUT}/{name}.png")
    x = dump(); open(f"{OUT}/{name}.xml", "w").write(x)
    ns = nodes(x)
    log(f"== {name} {label} | window={focus()}")
    for e in ns:
        if e["t"] or e["d"] or e["click"]:
            flags = ("C" if e["click"] else "") + ("L" if e["long"] else "") + ("S" if e["scroll"] else "") + ("" if e["en"] else "X") + ("*" if e["checked"] else "") + ("A" if e["ad"] else "")
            log(f"   {e['cls']} id={e['id']} t={e['t'][:200]!r} d={e['d'][:80]!r} {flags} {e['b']}")
    return ns

def find(pat, ns=None):
    ns = ns if ns is not None else nodes(dump())
    idx = 0
    m = re.match(r"^(.*)#(\d+)$", pat)
    if m: pat, idx = m.group(1), int(m.group(2))
    rx = re.compile(pat, re.I)
    hits = [e for e in ns if rx.fullmatch(e["t"]) or rx.fullmatch(e["d"])] or [e for e in ns if rx.fullmatch(e["id"])] \
        or [e for e in ns if rx.search(e["t"]) or rx.search(e["d"])]
    return hits[idx] if len(hits) > idx else None

def tap(e, long=False):
    if long: sh(f"input swipe {e['x']} {e['y']} {e['x']} {e['y']} 900")
    else: sh(f"input tap {e['x']} {e['y']}")
    time.sleep(2.0)

def launch():
    sh(f"monkey -p {PKG} -c android.intent.category.LAUNCHER 1")
    for _ in range(20):
        time.sleep(2)
        if PKG in focus(): break
    time.sleep(4)

def swipe(direction, e=None):
    w, h = size()
    cx, cy = (e["x"], e["y"]) if e else (w//2, h//2)
    d = {"up": (cx, int(h*.72), cx, int(h*.30)), "down": (cx, int(h*.30), cx, int(h*.72)),
         "left": (int(w*.85), cy, int(w*.12), cy), "right": (int(w*.12), cy, int(w*.85), cy)}[direction]
    sh("input swipe %d %d %d %d 350" % d); time.sleep(1.5)

def scrollshots(label, maxn=8):
    last = None
    for i in range(maxn):
        ns = snap(f"{label} scroll{i}")
        sig = hashlib.md5("|".join(e["t"] + e["d"] + str(e["b"]) for e in ns).encode()).hexdigest()
        if sig == last: break
        last = sig
        swipe("up")

def walk(label, maxn=25, skip=None):
    """Press each control on the current screen once, record what opens, come back."""
    base = nodes(dump()); basef = focus()
    skiprx = re.compile(skip, re.I) if skip else None
    seen, done = set(), 0
    for e in base:
        if not e["click"] or e["ad"] or not e["en"] or e["pkg"] != PKG or e["cls"] == "EditText": continue
        key = (e["id"], e["t"], e["d"], tuple(e["b"]))
        lab = " ".join([e["t"], e["d"], e["id"]])
        if not e["t"] and not e["d"]:
            lab += " " + " ".join(c["t"] + " " + c["d"] for c in base if c is not e and e["b"][0] <= c["x"] <= e["b"][2] and e["b"][1] <= c["y"] <= e["b"][3])
        if key in seen or NEVER.search(lab) or (skiprx and skiprx.search(lab)): continue
        seen.add(key); done += 1
        if done > maxn or time.time() - T0 > LIMIT: break
        cur = find_same(e, nodes(dump()))
        if not cur:
            log(f"  [walk {label}: control gone: {lab[:60]}]"); continue
        tap(cur)
        snap(f"{label} > {lab[:60].strip()}")
        for _ in range(3):
            now = nodes(dump())
            if focus() == basef and sum(1 for b in base[:40] if find_same(b, now)) >= max(1, len(base[:40])*.6): break
            sh("input keyevent 4"); time.sleep(1.5)
        if PKG not in focus():
            launch(); log("  [walk: left the app, relaunched]"); break

def find_same(e, ns):
    for c in ns:
        if (c["id"], c["t"], c["d"], c["b"]) == (e["id"], e["t"], e["d"], e["b"]): return c
    return None

def run(line):
    parts = shlex.split(line, comments=True, posix=True)
    if not parts: return
    cmd, a = parts[0], parts[1:]
    if cmd == "launch": launch(); snap("launch")
    elif cmd == "restart": sh(f"am force-stop {PKG}"); time.sleep(1); launch(); snap("restart")
    elif cmd == "wait": time.sleep(float(a[0]))
    elif cmd == "shot": snap(" ".join(a))
    elif cmd in ("tap", "long", "tap?", "long?"):
        e = find(a[0])
        if not e:
            log(f"  [step '{line}': not found]")
            if not cmd.endswith("?"): snap(f"MISSING {a[0]}")
            return
        tap(e, long=cmd.startswith("long")); snap(line)
    elif cmd == "tapxy":
        w, h = size(); sh(f"input tap {int(w*float(a[0])/100)} {int(h*float(a[1])/100)}"); time.sleep(2); snap(line)
    elif cmd == "swipe":
        e = find(a[1]) if len(a) > 1 else None; swipe(a[0], e); snap(line)
    elif cmd == "back": sh("input keyevent 4"); time.sleep(1.5); snap("back")
    elif cmd == "home": sh("input keyevent 3"); time.sleep(2); snap("home")
    elif cmd == "key": sh(f"input keyevent {a[0]}"); time.sleep(1); snap(line)
    elif cmd == "type": sh("input text " + shlex.quote(a[0].replace(" ", "%s"))); time.sleep(1); snap("typed")
    elif cmd == "rot":
        sh("settings put system accelerometer_rotation 0"); sh(f"settings put system user_rotation {1 if a[0]=='land' else 0}"); time.sleep(3); snap(line)
    elif cmd == "scrollshots": scrollshots(" ".join(a) or "page")
    elif cmd == "walk": walk(a[0] if a else "walk", int(a[1]) if len(a) > 1 else 25, a[2] if len(a) > 2 else None)
    elif cmd == "sh": log(f"  [sh {a[0]}] " + sh(a[0])[:2000]); time.sleep(1)
    else: log(f"  [unknown step {line}]")

sh("settings put system screen_off_timeout 1800000"); sh("svc power stayon true")
ok = 0
for line in open(PLAN):
    line = line.strip()
    if not line or line.startswith("#"): continue
    if time.time() - T0 > LIMIT: log("[time limit]"); break
    log(f"-- step: {line}")
    try: run(line); ok += 1
    except Exception as ex: log(f"  [step error {type(ex).__name__}: {ex}]")
open(f"{OUT}/logcat-errors.txt", "w").write("\n".join(l for l in adb("logcat", "-d", "*:E", timeout=90).splitlines() if PKG in l or "AndroidRuntime" in l)[-200000:])
open(f"{OUT}/logcat-full.txt", "w").write(adb("logcat", "-d", timeout=120)[-1500000:])
print(f"steps={ok} shots={n} seconds={round(time.time()-T0)}")
