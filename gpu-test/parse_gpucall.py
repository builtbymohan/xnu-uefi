#!/usr/bin/env python3
"""Parse GPUCALL/GPUTEST JSON lines from adb/ssh log -> summary. Usage: parse_gpucall.py log.txt"""
import json,sys,collections
ok=fail=0; reasons=collections.Counter(); procs=collections.Counter(); tests=[]
for line in open(sys.argv[1],errors='ignore'):
    for tag in ('GPUCALL ','GPUTEST '):
        if tag in line:
            try: d=json.loads(line.split(tag,1)[1].strip())
            except Exception: continue
            if tag=='GPUTEST ': tests.append(d); continue
            procs[d.get('proc','?')]+=1
            if d.get('ok'): ok+=1
            else: fail+=1; reasons[d.get('reason','unknown')]+=1
print(f"submits ok={ok} fail={fail} reasons={dict(reasons)} procs={dict(procs)}")
for t in tests: print(f"test {t.get('test')}: {'PASS' if t.get('ok') else 'FAIL'} hash={t.get('hash')} {t.get('reason','')}")
