#!/usr/bin/env python3
"""cvis: step through a C program and view it in the browser.

Usage:  python3 cvis.py main.c      ->  writes main.html (open it)
Other .c files are found automatically: for each local `#include "foo.h"`,
a sibling foo.c is compiled too. You can also list extra .c files yourself.
Needs:  gcc, gdb (11+ recommended), Linux/WSL/Docker.
This file is also the GDB driver (it detects when GDB runs it).
"""
try:
    import gdb  # only importable when GDB is executing this file
except ImportError:
    gdb = None

import json
import os
import re
import subprocess
import sys
import tempfile

# ----------------------------------------------------------------- driver --


def run_driver():
    MASK = 2**64 - 1
    MAX = int(os.environ.get("CVIS_MAX", "2000"))
    trace_path = os.environ["CVIS_TRACE"]
    prog_out = os.environ["CVIS_PROG_OUT"]
    heap_log = os.environ["CVIS_HEAP_LOG"]
    files = set(os.environ["CVIS_FILES"].split(os.pathsep))

    def is_user(sal):
        return bool(sal.symtab) and os.path.realpath(sal.symtab.fullname()) in files

    def regs(f):
        out = {}
        try:
            for r in f.architecture().registers("general"):
                try:
                    out[r.name] = hex(int(f.read_register(r.name)) & MASK)
                except Exception:
                    pass
        except AttributeError:  # older GDB: parse `info registers`
            for ln in gdb.execute("info registers", to_string=True).splitlines():
                p = ln.split()
                if len(p) >= 2:
                    out[p[0]] = p[1]
        return out

    pending = []  # arrays whose visible cells are chosen once all pointers are known
    nodes = set()  # (addr, size) of every box already on screen this step
    budget = [0]  # number of described values this step (keeps huge structures bounded)
    LIMIT = int(os.environ.get("CVIS_NODES", "3000"))
    VOID, FUNC = gdb.TYPE_CODE_VOID, gdb.TYPE_CODE_FUNC
    STRUCTS = (gdb.TYPE_CODE_STRUCT, gdb.TYPE_CODE_UNION)

    def is_char(t):
        t = t.strip_typedefs()
        return t.code == gdb.TYPE_CODE_INT and t.sizeof == 1 and "char" in str(t)

    def describe(name, typ, v, ptrs, depth=0):
        """Turn a gdb.Value into a JSON node. Structs become fields, arrays become
        cells (filled later), pointers are remembered so they can be followed."""
        t = v.type.strip_typedefs()
        addr = int(v.address) if v.address is not None else None
        d = {"name": name, "type": str(typ), "addr": hex(addr) if addr is not None else None,
             "size": int(t.sizeof)}
        if addr is not None:
            nodes.add((addr, int(t.sizeof)))
        budget[0] += 1
        if t.code == gdb.TYPE_CODE_PTR:
            d["value"] = str(v)
            d["ptr"] = hex(int(v) & MASK)
            T = t.target().strip_typedefs()
            d["tz"] = 0 if T.code in (VOID, FUNC) else int(T.sizeof)
            ptrs.append(v)
        elif t.code == gdb.TYPE_CODE_ARRAY:
            lo, hi = t.range()
            n = hi - lo + 1
            if is_char(t.target()) and n <= 256:
                d["value"] = str(v)  # short char buffers read best as a string
            else:
                d["n"], d["esz"] = n, int(t.target().sizeof)
                pending.append((d, v, lo, depth, ptrs))
        elif t.code in STRUCTS and depth < 4 and budget[0] < LIMIT:
            d["fields"] = []
            for fld in t.fields():
                if fld.is_base_class or fld.artificial:
                    continue
                try:
                    d["fields"].append(
                        describe(fld.name or "{anon}", fld.type, v[fld], ptrs, depth + 1))
                except Exception:
                    pass
        else:
            d["value"] = str(v)
        return d

    def elem(d):
        """Array cells don't need their own name/type (the array has them)."""
        d.pop("name", None)
        d.pop("type", None)
        return d

    src_cache = {}

    def is_for(f, line):
        try:
            p = f.find_sal().symtab.fullname()
            if p not in src_cache:
                with open(p) as fh:
                    src_cache[p] = fh.read().split("\n")
            return re.search(r"\bfor\s*\(", src_cache[p][line - 1]) is not None
        except Exception:
            return True  # unsure: don't hide it

    def variables(f, ptrs):
        out = []
        try:
            block = f.block()
            line = f.find_sal().line
        except RuntimeError:
            return out
        while block and not (block.is_global or block.is_static):
            for sym in block:
                if not (sym.is_variable or sym.is_argument):
                    continue
                if sym.addr_class == gdb.SYMBOL_LOC_STATIC:
                    continue  # static locals are shown in the globals panel
                # declared at/below the current line: its value is leftover junk
                # (except a `for (int i ...)` header, which runs again each iteration)
                later = not sym.is_argument and sym.line and (
                    sym.line > line or sym.line == line and not is_for(f, line))
                try:
                    d = describe(sym.name, sym.type, sym.value(f), [] if later else ptrs)
                    if later:
                        d["later"] = 1
                    out.append(d)
                except Exception:
                    pass
            if block.function:
                break
            block = block.superblock
        return out

    # ---- globals, file-level statics, and function-level statics ----
    symtabs = []

    def find_symtabs():
        seen = set()
        for p in files:
            try:
                _, sals = gdb.decode_line(os.path.basename(p) + ":1")
                for sal in sals or ():
                    if sal.symtab and sal.symtab.fullname() not in seen:
                        seen.add(sal.symtab.fullname())
                        symtabs.append(sal.symtab)
            except gdb.error:
                pass  # e.g. a header with no code

    def statics(ptrs):
        out, seen = [], set()

        def add(label, sym):
            if sym.name.startswith("__"):
                return  # compiler-generated (e.g. assert's __PRETTY_FUNCTION__)
            try:
                v = sym.value()
                if v.address is None:
                    return
                key = (label, int(v.address))
                if key not in seen:
                    seen.add(key)
                    out.append(describe(label, sym.type, v, ptrs))
            except Exception:
                pass

        for st in symtabs:
            for blk in (st.global_block(), st.static_block()):
                for sym in blk:
                    if sym.is_variable:
                        add(sym.name, sym)
                    elif sym.is_function:
                        try:
                            fb = gdb.block_for_pc(int(sym.value().address))
                            for s in fb or ():
                                if s.is_variable and s.addr_class == gdb.SYMBOL_LOC_STATIC:
                                    add(sym.name + "::" + s.name, s)
                        except Exception:
                            pass
        return out

    # ---- heap tracking: read the log written by the LD_PRELOAD shim ----
    heap = {}  # addr -> (size, allocated_by_user_code)
    pos = [0]

    def from_user(ra):
        try:
            return is_user(gdb.find_pc_line(ra))
        except Exception:
            return False

    def update_heap():
        try:
            with open(heap_log, "rb") as fh:
                fh.seek(pos[0])
                data = fh.read()
        except OSError:
            return
        cut = data.rfind(b"\n") + 1
        pos[0] += cut
        for ln in data[:cut].decode().splitlines():
            p = ln.split()
            if len(p) != 5:
                continue
            op = p[0]
            a, b, ra = int(p[1], 16), int(p[2], 16), int(p[3], 16)
            n = int(p[4])
            if op == "m":
                heap[a] = (n, from_user(ra))
            elif op == "f":
                heap.pop(a, None)
            elif op == "r":
                if b:
                    heap.pop(a, None)
                    heap[b] = (n, from_user(ra))
                elif n == 0:
                    heap.pop(a, None)

    htypes = {}  # heap block -> element type (from the first pointer that reaches it)
    helems = {}  # heap block -> {index: node}
    refd = set()  # heap blocks some pointer reaches

    def heap_block(pv):
        for a, (n, _) in heap.items():
            if a <= pv < a + n:
                return a
        return None

    def chase(ptrs, i, objs):
        """Follow pointers (and pointers found inside what they point to).
        Heap targets become typed heap cells; anything else not already on
        screen (e.g. a struct living inside a char arena) becomes an object box."""
        while i < len(ptrs):
            v = ptrs[i]
            i += 1
            if budget[0] >= LIMIT:
                continue
            try:
                pv = int(v) & MASK
                T = v.type.strip_typedefs().target()
                Ts = T.strip_typedefs()
                if not pv:
                    continue
                a = heap_block(pv)
                if a is not None:
                    refd.add(a)
                if Ts.code in (VOID, FUNC) or Ts.sizeof == 0:
                    continue
                sz = int(Ts.sizeof)
                if (pv, sz) in nodes:
                    continue  # already drawn with this size; the arrow will find it
                obj = gdb.Value(pv).cast(T.pointer()).dereference()
                obj.fetch_lazy()  # raises if the memory isn't readable
            except Exception:
                continue
            if a is not None:
                Tb = htypes.setdefault(a, T)
                if int(Tb.strip_typedefs().sizeof) == sz and (pv - a) % sz == 0:
                    helems.setdefault(a, {})[(pv - a) // sz] = elem(describe("", T, obj, ptrs))
                continue
            if len(objs) < 64:
                objs.append(describe("*", T, obj, ptrs))
        return i

    def heap_view(ptrs):
        targets = tset(ptrs)
        out = []
        for a, (n, user) in sorted(heap.items()):
            if not (user or a in refd or a in htypes):
                continue  # hide libc-internal blocks (stdio buffers etc.)
            e = {"addr": hex(a), "size": n}
            T = htypes.get(a)
            esz = int(T.strip_typedefs().sizeof) if T is not None else 1
            cnt = n // esz
            have = helems.setdefault(a, {})
            idx = sorted(set(pick(a, esz, cnt, targets)) | set(have))[:64]
            for k in idx:
                if k in have:
                    continue
                try:
                    if T is not None:
                        x = gdb.Value(a + k * esz).cast(T.pointer()).dereference()
                        have[k] = elem(describe("", T, x, ptrs))
                    else:
                        b = gdb.selected_inferior().read_memory(a + k, 1).tobytes()[0]
                        have[k] = {"addr": hex(a + k), "size": 1, "value": "%02x" % b}
                except Exception:
                    have[k] = {"value": "?"}
            e.update({"esz": esz, "n": cnt, "idx": idx, "elems": [have[k] for k in idx]})
            if T is not None:
                e["type"] = str(T)
            out.append(e)
        return out

    def pick(base, esz, n, targets):
        """Indices worth showing: all if small, else only the pointed-at cells."""
        if n <= 32 or base is None or esz <= 0:
            return list(range(min(n, 32)))
        hit = sorted({(p - base) // esz for p in targets if base <= p < base + n * esz})
        return hit[:48] or [0]

    def tset(ptrs):
        out = set()
        for pv in ptrs:
            try:
                out.add(int(pv) & MASK)
            except Exception:
                pass
        return out

    def fill_arrays(ptrs):
        targets = tset(ptrs)
        while pending:
            d, v, lo, depth, into = pending.pop(0)
            try:
                base = int(v.address) if v.address is not None else None
                idx = pick(base, d["esz"], d["n"], targets)
                et = v.type.strip_typedefs().target()
                d["idx"] = idx
                d["elems"] = [elem(describe("", et, v[lo + k], into, depth + 1)) for k in idx]
            except Exception:
                d["idx"], d["elems"] = [], []

    def snapshot():
        pending.clear()
        nodes.clear()
        htypes.clear()
        helems.clear()
        refd.clear()
        budget[0] = 0
        update_heap()
        top = gdb.newest_frame()
        stack, ptrs, f = [], [], top
        while f is not None:
            sal = f.find_sal()
            if is_user(sal):  # skip libc and other non-user frames
                stack.append({
                    "func": f.name(),
                    "file": os.path.basename(sal.symtab.filename),
                    "line": sal.line,
                    "vars": variables(f, ptrs),
                })
            if f.name() == "main":  # don't walk into __libc_start_*
                break
            f = f.older()
        gl = statics(ptrs)
        objs, i, hv = [], 0, []
        for _ in range(6):  # follow pointers until nothing new turns up
            fill_arrays(ptrs)
            i = chase(ptrs, i, objs)
            fill_arrays(ptrs)
            hv = heap_view(ptrs)
            if i >= len(ptrs) and not pending:
                break
        try:
            outlen = os.path.getsize(prog_out)
        except OSError:
            outlen = None
        return {"stack": stack, "regs": regs(top), "statics": gl, "heap": hv, "objs": objs,
                "outlen": outlen}

    gdb.execute("set pagination off")
    shim = os.environ.get("CVIS_SHIM")
    if shim:
        gdb.execute("set environment LD_PRELOAD=" + shim)
    gdb.execute("break main")
    find_symtabs()
    gdb.execute("run > " + prog_out + " 2>&1")

    trace = []
    for _ in range(MAX):
        try:
            if not is_user(gdb.newest_frame().find_sal()):
                gdb.execute("finish", to_string=True)  # leave libc etc.
                continue
            trace.append(snapshot())
            gdb.execute("step", to_string=True)  # "stepi" for instruction level
        except gdb.error:
            break  # program exited
    with open(trace_path, "w") as fh:
        json.dump(trace, fh)
    gdb.execute("quit")


# ------------------------------------------------------------------- host --

SHIM = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void *(*r_malloc)(size_t);
static void (*r_free)(void *);
static void *(*r_calloc)(size_t, size_t);
static void *(*r_realloc)(void *, size_t);
static int fd = -1, initing, ready;
static __thread int busy;
static char early[16384] __attribute__((aligned(16)));
static size_t used;

static void *early_alloc(size_t n) {
    n = (n + 15) & ~(size_t)15;
    if (used + n > sizeof early) return NULL;
    void *p = early + used;
    used += n;
    return p;
}
static int is_early(void *p) { return (char *)p >= early && (char *)p < early + sizeof early; }

static void init(void) {
    if (ready || initing) return;
    initing = 1;
    r_malloc = dlsym(RTLD_NEXT, "malloc");
    r_free = dlsym(RTLD_NEXT, "free");
    r_calloc = dlsym(RTLD_NEXT, "calloc");
    r_realloc = dlsym(RTLD_NEXT, "realloc");
    const char *log = getenv("CVIS_HEAP_LOG"), *want = getenv("CVIS_EXE");
    char me[4096];
    ssize_t n = readlink("/proc/self/exe", me, sizeof me - 1);
    if (n > 0) me[n] = 0;
    if (log && want && n > 0 && !strcmp(me, want))
        fd = open(log, O_WRONLY | O_APPEND | O_CREAT, 0644);
    initing = 0;
    ready = 1;
}

static void note(char op, void *a, void *b, void *ra, size_t n) {
    if (fd < 0 || busy) return;
    busy = 1;
    char buf[128];
    int len = snprintf(buf, sizeof buf, "%c %lx %lx %lx %zu\n", op, (unsigned long)a,
                       (unsigned long)b, (unsigned long)ra, n);
    if (len > 0) { ssize_t w = write(fd, buf, len); (void)w; }
    busy = 0;
}

/* unbuffered stdout, so output can be shown step by step */
__attribute__((constructor)) static void unbuffer(void) {
    init();
    if (fd >= 0) setvbuf(stdout, NULL, _IONBF, 0);
}

void *malloc(size_t n) {
    void *ra = __builtin_return_address(0);
    init();
    if (!ready) return early_alloc(n);
    void *p = r_malloc(n);
    note('m', p, 0, ra, n);
    return p;
}
void free(void *p) {
    if (!p || is_early(p)) return;
    init();
    if (!ready) return;
    note('f', p, 0, 0, 0);
    r_free(p);
}
void *calloc(size_t a, size_t b) {
    void *ra = __builtin_return_address(0);
    init();
    if (!ready) { void *p = early_alloc(a * b); if (p) memset(p, 0, a * b); return p; }
    void *p = r_calloc(a, b);
    note('m', p, 0, ra, a * b);
    return p;
}
void *realloc(void *p, size_t n) {
    void *ra = __builtin_return_address(0);
    init();
    if (!ready || (p && is_early(p))) {
        void *q = early_alloc(n);
        if (q && p) memcpy(q, p, n);
        return q;
    }
    void *q = r_realloc(p, n);
    note('r', p, q, ra, n);
    return q;
}
"""

HTML = r"""<!doctype html><meta charset=utf-8><title>cvis - __TITLE__</title>
<style>
body{font:14px system-ui;margin:0;background:#fafafa;color:#222}
#top{position:sticky;top:0;z-index:10;background:#fff;border-bottom:1px solid #ddd}
#bar{padding:8px 12px 4px;display:flex;gap:6px;align-items:center}
#bar input[type=range]{flex:1}
#bar button{font:12px system-ui;padding:2px 8px;cursor:pointer}
#bar select{font:12px system-ui}
#tlw{position:relative;height:22px;margin:0 12px 6px;cursor:pointer}
#tl{width:100%;height:22px;display:block}
#tlc{position:absolute;top:-2px;bottom:-2px;width:2px;background:#d9480f;pointer-events:none}
#tlh{font:11px system-ui;color:#888;padding:0 12px 4px}
#main{display:flex;gap:12px;padding:12px}
.col{flex:1;min-width:0}
h3{margin:0 0 6px;font-size:13px;color:#666;text-transform:uppercase}
h4{margin:0 0 4px;font-size:12px;color:#888}
pre,table{font:13px ui-monospace,Menlo,monospace}
#src{background:#fff;border:1px solid #ddd;padding:4px 0;overflow:auto;max-height:60vh}
.l{white-space:pre;padding:0 8px;cursor:pointer}.l:hover{background:#f0f4ff}
.n{color:#aaa;display:inline-block;width:3ch;margin-right:1ch;text-align:right}
.hits .n{color:#6c8ebf}
.cur{background:#ffe58a!important}
.tab{border:1px solid #ccc;background:#fff;padding:2px 8px;cursor:pointer}.tab.on{background:#ffe58a}
#mem{position:relative;overflow:auto;max-height:calc(100vh - 120px)}
.gap{color:#999;border-style:dashed;background:none}
.ix{display:block;font-size:9px;color:#888}
#svg{position:absolute;left:0;top:0;pointer-events:none;overflow:visible;z-index:5}
#memcols{display:flex;gap:56px}.mc{flex:1;min-width:0}
.fr{background:#fff;border:1px solid #ddd;margin-bottom:8px;padding:6px}
.fr.inner{border-color:#e0a800;box-shadow:0 0 0 1px #e0a800}
table{border-collapse:collapse;width:100%}td{padding:1px 6px;border-top:1px solid #eee;vertical-align:top}
table.st{border-left:2px solid #ccd;margin:1px 0}table.st td{font-size:12px;padding:0 4px}
.t{color:#888;font-size:11px}
.later{opacity:.4}.later .val{font-style:italic;color:#999}
.cells{display:flex;flex-wrap:wrap;gap:2px}
.cell{border:1px solid #bbb;background:#f6f6f6;padding:1px 6px;min-width:1.5em;text-align:center;font:13px ui-monospace,monospace}
.cell:has(table){text-align:left;padding:1px 2px}
.blk{background:#fff;border:1px solid #6c8ebf;padding:4px;margin-bottom:8px}
.blk.obj{border:1px dashed #2b8a3e}
.bh{font:11px ui-monospace,monospace;color:#567;margin-bottom:3px}
.obj .bh{color:#2b8a3e}
.hit{outline:2px solid #d9480f}
.unk{text-decoration:underline dotted #d9480f}
.rchg{background:#c6f6c6}
#regs{background:#fff;border:1px solid #ddd;padding:6px}
#out{background:#111;color:#eee;padding:6px;white-space:pre-wrap;margin:0;max-height:25vh;overflow:auto}
#out .new{background:#2f6f2f}
@keyframes flash{from{background:#7fdc7f}to{background:transparent}}
@keyframes pop{from{transform:scale(.85);opacity:0}to{transform:none;opacity:1}}
@keyframes fade{to{opacity:0;transform:scale(.9)}}
@keyframes draw{from{stroke-dashoffset:var(--len)}to{stroke-dashoffset:0}}
.chg{animation:flash 1s}
.pop{animation:pop .4s}
.ghost{animation:fade .9s forwards;pointer-events:none}
path.new{stroke-dasharray:var(--len);animation:draw .7s ease-out}
kbd{font:11px ui-monospace,monospace;border:1px solid #ccc;border-radius:3px;padding:0 3px;background:#f6f6f6}
</style>
<div id=top>
<div id=bar>
 <button id=bo title="step back over calls (Shift+N)">&#x21b6; over</button>
 <button id=b title="step back (&larr;)">&larr;</button>
 <button id=pl title="play / pause (Space)">&#9654;</button>
 <button id=f title="step (&rarr;)">&rarr;</button>
 <button id=fo title="step over calls (N)">over &#x21b7;</button>
 <button id=fu title="step out of this function (O)">out &#x2934;</button>
 <input id=s type=range min=0 value=0>
 <span id=c></span>
 <select id=sp title="play speed"><option value=1000>slow</option><option value=400 selected>normal</option><option value=120>fast</option></select>
 <label><input type=checkbox id=snd checked> sound</label>
</div>
<div id=tlw><canvas id=tl></canvas><div id=tlc></div></div>
<div id=tlh>timeline: bar height = call depth, colour = function. Click it, or click a source line to run to it. Keys: <kbd>&larr;</kbd><kbd>&rarr;</kbd> step, <kbd>N</kbd>/<kbd>Shift+N</kbd> over, <kbd>O</kbd> out, <kbd>Space</kbd> play, <kbd>Home</kbd>/<kbd>End</kbd></div>
</div>
<div id=main>
 <div class=col style="flex:1.1"><h3>Source</h3><div id=tabs></div><div id=src></div><h3 style="margin-top:12px">Program output <span id=outh class=t></span></h3><pre id=out></pre></div>
 <div class=col style="flex:1.8"><h3>Memory</h3>
  <div id=mem><svg id=svg></svg>
   <div id=memcols><div class=mc id=gcol><h4>GLOBALS &amp; STATICS</h4><div id=glob></div></div><div class=mc><h4>STACK (innermost first)</h4><div id=stack></div></div><div class=mc id=hcol><h4>HEAP &amp; POINTED-TO</h4><div id=heap></div></div></div>
  </div></div>
 <div class=col style="flex:.45"><h3>Registers</h3><table id=regs></table></div>
</div>
<script>
const D=__DATA__;let i=0,lastI=null,view=null,arrows=[],prevKeys=new Set(),timer=null;
const $=id=>document.getElementById(id);
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');
const N=D.trace.length;$('s').max=N-1;
const perStep=D.trace.some(t=>t.outlen!=null);
$('outh').textContent=perStep?'(so far)':'(final)';
if(!D.trace.some(t=>(t.statics||[]).length))$('gcol').style.display='none';
if(!D.trace.some(t=>(t.heap||[]).length||(t.objs||[]).length))$('hcol').style.display='none';

// ---------- sound ----------
let ac=null,snd=true;
function tone(f,d,type,v,at){
 if(!snd)return;
 ac=ac||new(window.AudioContext||window.webkitAudioContext)();
 if(ac.state==='suspended')ac.resume();
 const o=ac.createOscillator(),g=ac.createGain(),t0=ac.currentTime+(at||0);
 o.type=type||'sine';o.frequency.value=f;
 g.gain.setValueAtTime(v||.1,t0);g.gain.exponentialRampToValueAtTime(.0001,t0+d);
 o.connect(g);g.connect(ac.destination);o.start(t0);o.stop(t0+d);
}
function sfx(P,t,nw,fwd){
 if(!fwd){tone(250,.04,'square',.03);return}
 const key=(s,k)=>(s.stack.length-1-k)+':'+s.stack[k].func;
 const a=new Set(P.stack.map((_,k)=>key(P,k))),b=new Set(t.stack.map((_,k)=>key(t,k)));
 const call=[...b].some(x=>!a.has(x)),ret=[...a].some(x=>!b.has(x));
 const ph=new Set((P.heap||[]).map(x=>x.addr)),th=new Set((t.heap||[]).map(x=>x.addr));
 const alloc=[...th].some(x=>!ph.has(x)),free=[...ph].some(x=>!th.has(x));
 const chg=document.querySelectorAll('#mem .chg').length>0;
 const q=[];
 if(call)q.push([392,'triangle'],[523,'triangle']);
 if(ret)q.push([523,'triangle'],[392,'triangle']);
 if(alloc)q.push([330,'sine'],[660,'sine']);
 if(free)q.push([440,'sawtooth'],[220,'sawtooth']);
 if(nw)q.push([784,'sine'],[988,'sine']);
 if(chg&&!q.length)q.push([440,'triangle']);
 if(!q.length)q.push([300,'square']);
 q.slice(0,4).forEach((x,k)=>tone(x[0],.1,x[1],x[1]=='square'?.03:x[1]=='sawtooth'?.05:.09,k*.09));
}

// ---------- values: scalars, pointers, structs (fields) and arrays (cells) ----------
const A=v=>v&&v.addr?parseInt(v.addr,16):0;
const ptrAttrs=(v,key,L)=>v.ptr&&!L?` data-ptr="${v.ptr}" data-tz="${v.tz||0}" data-key="${esc(key)}"`:'';
const same=(o,v)=>!o||v.fields||v.elems||o.value===v.value;
function inner(v,o,key,L){
 if(L)return '(not declared yet)';
 if(v.fields){const om={};((o&&o.fields)||[]).forEach(f=>om[f.name]=f);
  return `<table class=st>${v.fields.map(f=>row(f,om[f.name],key+'.'+f.name,false,true)).join('')}</table>`}
 if(v.elems)return `<div class=cells>${cells(v,o,key)}</div>`;
 return esc(v.value);
}
function cells(s,o,key){
 const om={};if(o&&o.elems)o.elems.forEach((x,k)=>om[o.idx[k]]=x);
 const sparse=s.n>s.elems.length;let h='',prev=-1;
 s.elems.forEach((x,k)=>{
  const j=s.idx[k],ox=om[j],a=A(x);
  if(j>prev+1)h+=`<span class="cell gap">⋯${j-prev-1}</span>`;
  h+=`<span class="cell${same(ox,x)?'':' chg'}"${a?` data-addr="${a}" data-size="${x.size}"`:''}${ptrAttrs(x,key+'['+j+']')}>`+
     `${sparse||x.fields?`<small class=ix>[${j}]</small>`:''}${inner(x,ox,key+'['+j+']')}</span>`;
  prev=j;
 });
 if(s.n-1>prev)h+=`<span class="cell gap">⋯${s.n-1-prev}</span>`;
 return h;
}
function row(v,o,key,L,field){
 L=L||v.later;const a=A(v);
 const sub=field?esc(v.type):`${esc(v.type)}${v.addr?' @'+v.addr:''}`;
 return `<tr class="vr${L?' later':''}"${a&&!L?` data-addr="${a}" data-size="${v.size}"`:''}${L?' title="declared further down; its memory still holds old junk"':''}>`+
  `<td>${esc(v.name)}<br><span class=t>${sub}</span></td><td class="val${same(o,v)?'':' chg'}"${ptrAttrs(v,key,L)}>${inner(v,o,key,L)}</td></tr>`;
}
function blk(b,o,cls){
 const a=A(b);
 const head=`${b.addr} · ${b.size} B${b.type?' · '+esc(b.type):''}`;
 return `<div class="blk${cls}" data-addr="${a}" data-size="${b.size}"><div class=bh>${head}</div><div class=cells>${cells(b,o,'h'+b.addr)}</div></div>`;
}
function objBox(v,o,cls){
 const body=v.fields||v.elems?inner(v,o,'o'+v.addr):`<span class="val${same(o,v)?'':' chg'}"${ptrAttrs(v,'o'+v.addr)}>${esc(v.value)}</span>`;
 return `<div class="blk obj${cls}" data-addr="${A(v)}" data-size="${v.size}" title="memory reached through a pointer"><div class=bh>${v.addr} · ${esc(v.type)}</div>${body}</div>`;
}

// ---------- timeline ----------
const fcol={};const col=f=>fcol[f]||(fcol[f]=`hsl(${[...f].reduce((h,c)=>(h*31+c.charCodeAt(0))%360,7)},55%,58%)`);
const maxD=Math.max(1,...D.trace.map(t=>t.stack.length));
function drawTL(){
 const c=$('tl'),W=c.clientWidth,H=22,r=devicePixelRatio||1;c.width=W*r;c.height=H*r;
 const g=c.getContext('2d');g.scale(r,r);g.clearRect(0,0,W,H);
 const w=W/Math.max(N,1);
 D.trace.forEach((t,k)=>{const h=H*t.stack.length/maxD;g.fillStyle=col(t.stack[0].func);g.fillRect(k*w,H-h,Math.max(w-(w>3?1:0),1),h)});
}
$('tlw').onclick=e=>{const R=$('tl').getBoundingClientRect();go(Math.floor((e.clientX-R.left)/R.width*N))};
$('tlw').onmousemove=e=>{const R=$('tl').getBoundingClientRect(),k=Math.max(0,Math.min(N-1,Math.floor((e.clientX-R.left)/R.width*N))),t=D.trace[k];
 $('tlw').title=`step ${k+1}: ${t.stack.map(f=>f.func).join(' ← ')} (${t.stack[0].file}:${t.stack[0].line})`};

// lines that some step stops on, per file
const hits={};D.trace.forEach(t=>{const f=t.stack[0];(hits[f.file]=hits[f.file]||new Set()).add(f.line)});

function render(){
 const t=D.trace[i],p=D.trace[i-1],top=t.stack[0],line=top.line,fn=view||top.file;
 const anim=lastI!==null&&Math.abs(i-lastI)===1,P=anim?D.trace[lastI]:null,fwd=anim&&i>lastI;
 // source
 $('tabs').innerHTML=D.files.map(f=>`<button class="tab${f.name==fn?' on':''}" data-f="${esc(f.name)}">${esc(f.name)}</button>`).join('');
 const F=D.files.find(f=>f.name==fn),hs=hits[fn]||new Set();
 $('src').innerHTML=F.lines.map((l,k)=>`<div class="l${fn==top.file&&k+1==line?' cur':''}${hs.has(k+1)?' hits':''}" data-ln="${k+1}">`+
   `<span class=n>${k+1}</span>${esc(l)||' '}</div>`).join('');
 const cur=document.querySelector('.cur');if(cur)cur.scrollIntoView({block:'nearest'});
 // previous values, keyed by frame/name
 const n=t.stack.length,pk=new Set(),pv={};
 if(P)P.stack.forEach((f,k)=>{const key=(P.stack.length-1-k)+':'+f.func;pk.add(key);f.vars.forEach(v=>pv[key+':'+v.name]=v)});
 if(P)(P.statics||[]).forEach(v=>pv['g:'+v.name]=v);
 const gs=t.statics||[];
 $('glob').innerHTML=gs.length?`<div class=fr><table>${gs.map(v=>row(v,pv['g:'+v.name],'g:'+v.name)).join('')}</table></div>`:'<span class=t>(none)</span>';
 $('stack').innerHTML=t.stack.map((f,k)=>{
  const key=(n-1-k)+':'+f.func;
  return `<div class="fr${k==0?' inner':''}${P&&!pk.has(key)?' pop':''}"><b>${esc(f.func)}</b> <span class=t>${esc(f.file)}:${f.line}</span><table>`+
   (f.vars.length?f.vars.map(v=>row(v,pv[key+':'+v.name],key+':'+v.name)).join(''):'<tr><td class=t>(no locals)</td></tr>')+`</table></div>`;
 }).join('');
 // heap, then other pointed-to memory
 const ph=P?(P.heap||[]):[],pmap={};ph.forEach(b=>pmap[b.addr]=b);
 let hh=(t.heap||[]).map(b=>blk(b,pmap[b.addr],P&&!pmap[b.addr]?' pop':'')).join('');
 if(fwd){const now=new Set((t.heap||[]).map(b=>b.addr));hh+=ph.filter(b=>!now.has(b.addr)).map(b=>blk(b,null,' ghost')).join('')}
 const po={};((P&&P.objs)||[]).forEach(v=>po[v.addr]=v);
 hh+=(t.objs||[]).map(v=>objBox(v,po[v.addr],P&&!po[v.addr]?' pop':'')).join('');
 $('heap').innerHTML=hh||'<span class=t>(empty)</span>';
 // registers
 $('regs').innerHTML=Object.entries(t.regs).map(([k,v])=>`<tr class="${p&&p.regs[k]!==v?'rchg':''}"><td>${k}</td><td>${v}</td></tr>`).join('');
 // output so far
 if(perStep){const ol=t.outlen??D.out.length,pl=p?(p.outlen??0):0;
  $('out').innerHTML=ol?esc(D.out.slice(0,Math.min(pl,ol)))+`<span class=new>${esc(D.out.slice(Math.min(pl,ol),ol))}</span>`:'<span class=t>(nothing yet)</span>';
  $('out').scrollTop=1e9;
 }else $('out').textContent=D.out||'(none)';
 $('s').value=i;$('c').textContent=`step ${i+1} / ${N}`;
 $('tlc').style.left=`calc(${(i+.5)/N*100}% - 1px)`;
 link();const nw=draw(anim);lastI=i;
 if(anim)sfx(P,t,nw,fwd);
}

// ---------- pointer arrows ----------
// Each pointer goes to the box that starts at its address and has the pointee's
// size (the outermost one if several); otherwise to the smallest box containing it.
function link(){
 arrows=[];
 const tg=[...document.querySelectorAll('#mem [data-addr]')].filter(e=>!e.closest('.ghost'))
  .map(e=>({e,a:+e.dataset.addr,z:+e.dataset.size||1}));
 document.querySelectorAll('#mem [data-ptr]').forEach(s=>{
  const p=Number(s.dataset.ptr),tz=+s.dataset.tz||0;if(!p)return;
  let best=null,bs=9;
  for(const x of tg){
   if(!(p>=x.a&&p<x.a+x.z)||x.e.contains(s))continue;
   const sc=x.a===p&&x.z===tz?0:x.a===p?1:2;
   const better=!best||sc<bs||sc===bs&&(sc===0?x.e.contains(best.e):x.z<best.z||x.z===best.z&&x.e.contains(best.e));
   if(better){best=x;bs=sc}
  }
  if(best)arrows.push({s,t:best.e,key:s.dataset.key+'>'+best.e.dataset.addr});else s.classList.add('unk');
 });
}
function draw(animate){
 const M=$('mem'),R=M.getBoundingClientRect(),svg=$('svg'),keys=new Set();let nw=0;
 const ox=M.scrollLeft-R.left,oy=M.scrollTop-R.top;
 svg.setAttribute('width',$('memcols').offsetWidth);svg.setAttribute('height',$('memcols').offsetHeight);
 let h='<defs><marker id=ah viewBox="0 0 10 10" refX=9 refY=5 markerWidth=7 markerHeight=7 orient=auto><path d="M0,0 L10,5 L0,10 z" fill="#d9480f"/></marker></defs>';
 arrows.forEach(a=>{
  const s=a.s.getBoundingClientRect(),e=a.t.getBoundingClientRect();
  const sy=s.top+s.height/2+oy,ey=e.top+Math.min(e.height/2,12)+oy;
  let sx,ex,k,d;
  if(e.left>s.right+20){sx=s.right+ox;ex=e.left+ox;k=Math.max(40,(ex-sx)/2);d=`M${sx},${sy} C${sx+k},${sy} ${ex-k},${ey} ${ex},${ey}`}
  else if(e.right<s.left-20){sx=s.left+ox;ex=e.right+ox;k=Math.max(40,(sx-ex)/2);d=`M${sx},${sy} C${sx-k},${sy} ${ex+k},${ey} ${ex},${ey}`}
  else{sx=s.right+ox;ex=e.right+ox;const b=Math.max(sx,ex)+40+Math.min(80,Math.abs(ey-sy)/6);d=`M${sx},${sy} C${b},${sy} ${b},${ey} ${ex},${ey}`}
  const isNew=animate&&!prevKeys.has(a.key);
  keys.add(a.key);a.t.classList.add('hit');if(isNew)nw++;
  h+=`<circle cx="${sx}" cy="${sy}" r=3 fill="#d9480f"/><path class="arr${isNew?' new':''}" d="${d}" fill=none stroke="#d9480f" stroke-width=1.6 marker-end="url(#ah)"/>`;
 });
 svg.innerHTML=h;
 svg.querySelectorAll('path.new').forEach(p=>p.style.setProperty('--len',p.getTotalLength()));
 prevKeys=keys;return nw;
}

// ---------- navigation ----------
const depth=k=>D.trace[k].stack.length;
function find(from,dir,ok){for(let k=from+dir;k>=0&&k<N;k+=dir)if(ok(k))return k;return dir>0?N-1:0}
const over=dir=>go(find(i,dir,k=>depth(k)<=depth(i)));
const out=()=>go(find(i,1,k=>depth(k)<depth(i)));
function runTo(file,ln){
 const at=k=>D.trace[k].stack[0].file==file&&D.trace[k].stack[0].line==ln;
 for(let k=1;k<=N;k++){const j=(i+k)%N;if(at(j)){go(j);return}}
}
function play(on){
 if(on===undefined)on=!timer;
 clearInterval(timer);timer=null;$('pl').innerHTML=on?'&#10073;&#10073;':'&#9654;';
 if(on){if(i>=N-1)go(0);timer=setInterval(()=>{if(i>=N-1)play(false);else go(i+1,true)},+$('sp').value)}
}
const go=(n,keep)=>{i=Math.max(0,Math.min(N-1,n));view=null;if(!keep&&timer)play(false);render()};
$('b').onclick=()=>go(i-1);$('f').onclick=()=>go(i+1);$('s').oninput=e=>go(+e.target.value);
$('bo').onclick=()=>over(-1);$('fo').onclick=()=>over(1);$('fu').onclick=out;$('pl').onclick=()=>play();
$('sp').onchange=()=>{if(timer)play(true)};
$('tabs').onclick=e=>{const b=e.target.closest('[data-f]');if(b){view=b.dataset.f;render()}};
$('src').onclick=e=>{const l=e.target.closest('[data-ln]');if(l)runTo(view||D.trace[i].stack[0].file,+l.dataset.ln)};
onkeydown=e=>{
 if(e.target.tagName=='INPUT'&&e.target.type!='range'||e.target.tagName=='SELECT')return;
 const k=e.key;
 if(k=='ArrowRight')go(i+1);else if(k=='ArrowLeft')go(i-1);
 else if(k=='n')over(1);else if(k=='N')over(-1);else if(k=='o'||k=='O')out();
 else if(k==' ')play();else if(k=='Home')go(0);else if(k=='End')go(N-1);
 else return;
 e.preventDefault();
};
onresize=()=>{if(N){drawTL();draw(false)}};
$('snd').onchange=e=>{snd=e.target.checked};
if(N){drawTL();render()}else $('c').textContent='empty trace';
</script>"""

INC = re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.M)


def discover(srcs):
    """Follow local #include "..." from the given files.
    Returns (files to compile, files to show). foo.h pulls in a sibling foo.c."""
    comp = [os.path.realpath(s) for s in srcs]
    view, included_c, queue = [], set(), list(comp)
    while queue:
        p = queue.pop(0)
        if p in view:
            continue
        view.append(p)
        try:
            text = open(p).read()
        except OSError:
            continue
        for inc in INC.findall(text):
            q = os.path.realpath(os.path.join(os.path.dirname(p), inc))
            if not os.path.isfile(q):
                continue
            queue.append(q)
            if q.endswith(".c"):
                included_c.add(q)  # textually included, so not compiled separately
            elif q.endswith(".h"):
                sib = q[:-2] + ".c"
                if os.path.isfile(sib) and sib not in comp and sib not in included_c:
                    comp.append(sib)
                    queue.append(sib)
    return comp, view


def main():
    if not sys.argv[1:]:
        sys.exit("usage: cvis.py main.c [more.c ...]")
    comp, view = discover(sys.argv[1:])
    names = [os.path.basename(p) for p in view]
    if len(set(names)) != len(names):
        sys.exit("file names must be unique: " + ", ".join(names))
    print("compiling:", ", ".join(os.path.basename(p) for p in comp))

    tmp = tempfile.mkdtemp()
    exe = os.path.join(tmp, "prog")
    trace_path = os.path.join(tmp, "trace.json")
    prog_out = os.path.join(tmp, "out.txt")
    heap_log = os.path.join(tmp, "heap.log")

    subprocess.run(
        ["gcc", "-g", "-O0", "-fno-omit-frame-pointer", *comp, "-o", exe], check=True
    )

    shim = os.path.join(tmp, "shim.so")
    shim_c = os.path.join(tmp, "shim.c")
    with open(shim_c, "w") as fh:
        fh.write(SHIM)
    r = subprocess.run(["gcc", "-shared", "-fPIC", "-O1", shim_c, "-o", shim, "-ldl"],
                       capture_output=True)
    env = dict(
        os.environ,
        CVIS_TRACE=trace_path,
        CVIS_PROG_OUT=prog_out,
        CVIS_HEAP_LOG=heap_log,
        CVIS_EXE=os.path.realpath(exe),
        CVIS_FILES=os.pathsep.join(view),
    )
    if r.returncode == 0:
        env["CVIS_SHIM"] = shim
    else:
        print("warning: heap tracking disabled (shim failed to build)")

    subprocess.run(["gdb", "-batch", "-x", os.path.abspath(__file__), exe],
                   env=env, check=True, stdout=subprocess.DEVNULL)

    with open(trace_path) as fh:
        trace = json.load(fh)
    out = open(prog_out).read() if os.path.exists(prog_out) else ""
    data = {
        "files": [{"name": n, "lines": open(p).read().split("\n")}
                  for n, p in zip(names, view)],
        "trace": trace,
        "out": out,
    }

    html = HTML.replace("__TITLE__", ", ".join(names))
    html = html.replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    dest = os.path.splitext(sys.argv[1])[0] + ".html"
    with open(dest, "w") as fh:
        fh.write(html)
    print(f"{len(trace)} steps -> {dest}")


if gdb is not None:
    run_driver()
elif __name__ == "__main__":
    main()