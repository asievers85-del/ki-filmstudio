# parallel range downloader: pdl.py URL OUT [conns]
import sys, os, threading, time, urllib.request
url, out = sys.argv[1], sys.argv[2]
conns = int(sys.argv[3]) if len(sys.argv) > 3 else 8
req = urllib.request.Request(url, method="HEAD")
with urllib.request.urlopen(req) as r:
    final = r.geturl(); size = int(r.headers["Content-Length"])
print("size", size, flush=True)
part = out + ".part"
if not os.path.exists(part) or os.path.getsize(part) != size:
    with open(part, "wb") as f: f.truncate(size)
CH = 64 * 1024 * 1024
chunks = [(s, min(s + CH, size) - 1) for s in range(0, size, CH)]
donef = out + ".done"
done = set(open(donef).read().split()) if os.path.exists(donef) else set()
lock = threading.Lock(); prog = [sum(c[1]-c[0]+1 for c in chunks if str(c[0]) in done)]
todo = [c for c in chunks if str(c[0]) not in done]
def worker():
    while True:
        with lock:
            if not todo: return
            s, e = todo.pop(0)
        for attempt in range(10):
            try:
                rq = urllib.request.Request(final, headers={"Range": f"bytes={s}-{e}"})
                with urllib.request.urlopen(rq, timeout=60) as r, open(part, "r+b") as f:
                    f.seek(s); pos = s
                    while True:
                        b = r.read(1 << 20)
                        if not b: break
                        f.write(b); pos += len(b)
                        with lock: prog[0] += len(b)
                if pos != e + 1: raise IOError("short read")
                with lock:
                    open(donef, "a").write(f"{s}\n")
                break
            except Exception as ex:
                print("retry", s, ex, flush=True); time.sleep(3)
                # final URL (signed) may expire: refresh
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD")) as r2:
                        globals()["final"] = r2.geturl()
                except Exception: pass
ts = [threading.Thread(target=worker, daemon=True) for _ in range(conns)]
[t.start() for t in ts]
t0 = time.time(); p0 = prog[0]
while any(t.is_alive() for t in ts):
    time.sleep(10)
    print(f"{prog[0]/1e9:.2f}/{size/1e9:.2f} GB  {(prog[0]-p0)/1e6/(time.time()-t0):.1f} MB/s", flush=True)
if prog[0] >= size and len(open(donef).read().split()) == len(chunks):
    os.replace(part, out); os.remove(donef); print("DONE", flush=True)
else:
    print("INCOMPLETE", flush=True)
