#!/usr/bin/env python3
"""Generic UI crawler: taps every clickable element via adb, keeps a frontier of
screens with untried elements, and saves a screenshot + UI dump for every
distinct screen. Prints only counts."""
import subprocess, sys, time, os, re, hashlib, json, xml.etree.ElementTree as ET

PKG, OUT, BUDGET = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(OUT, exist_ok=True)
T0 = time.time()
SKIP = re.compile(r"(delete|erase|reset|restart plan|wipe|buy|purchase|subscribe|pay |continue with google|sign in|log ?in|rate us|rate the app|write a review|share|privacy policy|terms|contact|email|send feedback|restore purchase|uninstall|start free trial)", re.I)
SYS_DIALOG = re.compile(r"isn.t responding|has stopped|keeps stopping")

def left(): return BUDGET - (time.time() - T0)

def adb(*a, timeout=60):
    try:
        return subprocess.run(["adb", *a], capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""

def raw_dump():
    for _ in range(3):
        adb("shell", "uiautomator", "dump", "/sdcard/w.xml")
        x = adb("shell", "cat", "/sdcard/w.xml")
        if "<hierarchy" in x:
            return x
        time.sleep(1)
    return ""

crashes = 0
def dump():
    global crashes
    x = raw_dump()
    for _ in range(3):
        if not SYS_DIALOG.search(x): break
        if PKG in x and re.search(r"has stopped|keeps stopping", x): crashes += 1
        m = re.search(r'resource-id="android:id/aerr_wait"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x) \
            or re.search(r'resource-id="android:id/aerr_close"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x)
        if m:
            a = list(map(int, m.groups()))
            adb("shell", "input", "tap", str((a[0]+a[2])//2), str((a[1]+a[3])//2))
        else:
            adb("shell", "input", "keyevent", "4")
        time.sleep(3)
        x = raw_dump()
    return x

def nodes(x):
    try:
        root = ET.fromstring(x[x.index("<hierarchy"):])
    except Exception:
        return [], ""
    out, sig = [], []
    for n in root.iter("node"):
        if n.get("package") != PKG: continue
        t, d, rid, cls = n.get("text",""), n.get("content-desc",""), n.get("resource-id",""), n.get("class","")
        if t or d:
            sig.append((t[:40], d[:40]))
        if n.get("clickable") == "true" or n.get("checkable") == "true" or cls.endswith("EditText"):
            b = re.findall(r"\d+", n.get("bounds",""))
            if len(b) == 4:
                x1,y1,x2,y2 = map(int,b)
                if x2-x1 < 8 or y2-y1 < 8: continue
                label = (t or d or rid or cls)[:60]
                out.append({"label": label, "key": f"{t}|{d}|{rid}|{cls.split('.')[-1]}", "x": (x1+x2)//2, "y": (y1+y2)//2, "edit": cls.endswith("EditText")})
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
    adb("shell", "am", "force-stop", PKG)
    adb("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1")
    for _ in range(20):
        time.sleep(3)
        if fg_pkg() == PKG: break
    time.sleep(3)

cur_xml = ""
def state():
    global cur_xml
    cur_xml = dump()
    return nodes(cur_xml)

screens = {}   # sig -> {"path":[...], "tried": set(), "els": [...]}
shots, log = 0, []
def record(sig, els, path):
    global shots
    if sig in screens:
        s = screens[sig]
        if len(path) < len(s["path"]): s["path"] = path
        known = {e["key"] for e in s["els"]}
        s["els"] += [e for e in els if e["key"] not in known]
        return
    shots += 1
    name = f"{shots:04d}"
    screens[sig] = {"path": path, "tried": set(), "els": els, "shot": name}
    adb("shell", "screencap", "-p", "/sdcard/s.png"); adb("pull", "/sdcard/s.png", f"{OUT}/{name}.png")
    open(f"{OUT}/{name}.xml", "w").write(cur_xml)
    log.append({"shot": name, "path": path, "t": round(time.time()-T0)})

def tap(e):
    if e["edit"]:
        adb("shell", "input", "tap", str(e["x"]), str(e["y"])); time.sleep(1)
        adb("shell", "input", "text", "Test%sentry"); adb("shell", "input", "keyevent", "111")
    else:
        adb("shell", "input", "tap", str(e["x"]), str(e["y"]))
    time.sleep(2.5)

def goto(path):
    """Relaunch and replay a path of element keys; returns current sig or None."""
    launch()
    for step in path:
        els, _ = state()
        m = [e for e in els if e["key"] == step]
        if not m: return None
        tap(m[0])
    if fg_pkg() != PKG: return None
    _, sig = state()
    return sig

def untried(sig):
    s = screens[sig]
    return [e for e in s["els"] if e["key"] not in s["tried"] and not SKIP.search(e["label"])]

def explore_from(sig, path, depth=0):
    """Try untried elements on the current screen, following new screens depth-first."""
    while left() > 0:
        todo = untried(sig)
        if not todo: return True
        e = todo[0]
        screens[sig]["tried"].add(e["key"])
        tap(e)
        if fg_pkg() != PKG:
            adb("shell", "input", "keyevent", "4"); time.sleep(2)
            if fg_pkg() != PKG: return False
        els, nsig = state()
        if nsig == sig: continue
        record(nsig, els, path + [e["key"]])
        if depth < 12 and untried(nsig):
            if not explore_from(nsig, path + [e["key"]], depth + 1): return False
        # try to return to sig
        _, back = state()
        if back != sig:
            adb("shell", "input", "keyevent", "4"); time.sleep(2)
            if fg_pkg() != PKG: return False
            _, back = state()
            if back != sig: return False
    return True

time.sleep(20)
adb("shell", "input", "keyevent", "3"); time.sleep(5); dump()
launch()
els, sig = state()
if fg_pkg() == PKG: record(sig, els, [])
rounds, misses = 0, 0
while left() > 0 and misses < 6:
    rounds += 1
    targets = [s for s in screens if untried(s)]
    if not targets: break
    targets.sort(key=lambda s: len(screens[s]["path"]))
    s = targets[0]
    cur = goto(screens[s]["path"])
    if cur is None:
        launch(); els, rsig = state(); n0 = shots
        if fg_pkg() == PKG: record(rsig, els, [])
        if shots == n0: misses += 1
        # give up on this screen's remaining elements so we don't loop forever
        screens[s]["tried"] |= {e["key"] for e in screens[s]["els"]}
        continue
    if cur != s:
        els, _ = state(); record(cur, els, screens[s]["path"])
        if not untried(cur):
            screens[s]["tried"] |= {e["key"] for e in screens[s]["els"]}
            continue
        s = cur
    explore_from(s, screens[s]["path"])

json.dump(log, open(f"{OUT}/crawl-log.json", "w"), indent=1)
print(f"rounds={rounds} misses={misses} crashes={crashes}")
print(f"screens={shots} seconds={round(time.time()-T0)}")
