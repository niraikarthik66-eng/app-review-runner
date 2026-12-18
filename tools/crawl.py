#!/usr/bin/env python3
"""Generic UI crawler: taps every clickable element, depth-first, via adb.
Saves a screenshot + UI dump for every distinct screen. Prints only counts."""
import subprocess, sys, time, os, re, hashlib, json, xml.etree.ElementTree as ET

PKG, OUT, BUDGET = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(OUT, exist_ok=True)
T0 = time.time()
SKIP = re.compile(r"(delete|erase|reset all|wipe|buy|purchase|subscribe|pay |continue with google|sign in|log ?in|rate us|rate the app|write a review|share|privacy policy|terms|contact|email|send feedback|restore purchase|uninstall)", re.I)

def adb(*a, timeout=60):
    try:
        return subprocess.run(["adb", *a], capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""

def dump():
    for _ in range(3):
        adb("shell", "uiautomator", "dump", "/sdcard/w.xml")
        x = adb("shell", "cat", "/sdcard/w.xml")
        if "<hierarchy" in x:
            return x
        time.sleep(1)
    return ""

def nodes(x):
    try:
        root = ET.fromstring(x[x.index("<hierarchy"):])
    except Exception:
        return [], ""
    out, sig = [], []
    for n in root.iter("node"):
        t, d, rid, cls = n.get("text",""), n.get("content-desc",""), n.get("resource-id",""), n.get("class","")
        if n.get("package") and n.get("package") != PKG and n.get("package") not in ("com.android.systemui",):
            pass
        if t or d:
            sig.append((t[:40], d[:40]))
        if n.get("clickable") == "true" or n.get("checkable") == "true" or cls.endswith("EditText"):
            b = re.findall(r"\d+", n.get("bounds",""))
            if len(b) == 4:
                x1,y1,x2,y2 = map(int,b)
                if x2-x1 < 8 or y2-y1 < 8: continue
                label = (t or d or rid or cls)[:60]
                out.append({"label": label, "key": f"{t}|{d}|{rid}", "x": (x1+x2)//2, "y": (y1+y2)//2, "edit": cls.endswith("EditText")})
    return out, hashlib.md5(json.dumps(sorted(set(sig))).encode()).hexdigest()[:12]

def fg_pkg():
    o = adb("shell", "dumpsys", "window")
    m = re.search(r"mCurrentFocus=.*? ([\w.]+)/", o)
    if m and m.group(1) == PKG: return PKG
    o2 = adb("shell", "dumpsys", "activity", "activities")
    m2 = re.search(r"(?:topResumedActivity|mResumedActivity)=.*? ([\w.]+)/", o2)
    if m2: return m2.group(1)
    return m.group(1) if m else ""

def launch():
    adb("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1")
    for _ in range(20):
        time.sleep(3)
        if fg_pkg() == PKG: break
    time.sleep(3)

seen, shots, log = {}, 0, []
def snap(sig, path):
    global shots
    if sig in seen: return False
    shots += 1
    seen[sig] = path
    name = f"{shots:04d}"
    adb("shell", "screencap", "-p", "/sdcard/s.png"); adb("pull", "/sdcard/s.png", f"{OUT}/{name}.png")
    open(f"{OUT}/{name}.xml", "w").write(cur_xml)
    log.append({"shot": name, "path": path, "t": round(time.time()-T0)})
    return True

cur_xml = ""
def state():
    global cur_xml
    cur_xml = dump()
    return nodes(cur_xml)

def replay(path):
    adb("shell", "am", "force-stop", PKG); launch()
    for step in path:
        els, _ = state()
        m = [e for e in els if e["key"] == step]
        if not m: return False
        tap(m[0])
    return True

def tap(e):
    if e["edit"]:
        adb("shell", "input", "tap", str(e["x"]), str(e["y"])); time.sleep(1)
        adb("shell", "input", "text", "Test%sentry"); adb("shell", "input", "keyevent", "111")
    else:
        adb("shell", "input", "tap", str(e["x"]), str(e["y"]))
    time.sleep(2.5)

done = set()
def explore(path, depth):
    if time.time()-T0 > BUDGET or depth > 9: return
    els, sig = state()
    if fg_pkg() != PKG: return
    snap(sig, path)
    for e in els:
        if time.time()-T0 > BUDGET: return
        k = (sig, e["key"])
        if k in done or SKIP.search(e["label"]): continue
        done.add(k)
        tap(e)
        if fg_pkg() != PKG:
            adb("shell", "input", "keyevent", "4"); time.sleep(2)
            if fg_pkg() != PKG and not replay(path): return
            continue
        _, nsig = state()
        if nsig != sig:
            explore(path + [e["key"]], depth + 1)
            _, back = state()
            if back != sig:
                adb("shell", "input", "keyevent", "4"); time.sleep(2)
                _, back = state()
                if back != sig and not replay(path): return

rounds, stale = 0, 0
while time.time()-T0 < BUDGET and stale < 3:
    before = shots; rounds += 1
    adb("shell", "am", "force-stop", PKG); launch()
    if fg_pkg() != PKG:
        adb("shell", "input", "keyevent", "4"); time.sleep(2); launch()
    try:
        explore([], 0)
    except Exception:
        pass
    stale = stale + 1 if shots == before else 0
print(f"rounds={rounds}")
json.dump(log, open(f"{OUT}/crawl-log.json", "w"), indent=1)
print(f"screens={shots} seconds={round(time.time()-T0)}")
