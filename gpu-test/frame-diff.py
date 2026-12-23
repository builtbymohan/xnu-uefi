#!/usr/bin/env python3
"""Pixel diff two raw RGBA frames. Usage: frame-diff.py a.rgba b.rgba WIDTH HEIGHT"""
import sys
a=open(sys.argv[1],'rb').read(); b=open(sys.argv[2],'rb').read(); w,h=int(sys.argv[3]),int(sys.argv[4])
n=min(len(a),len(b)); diff=sum(1 for i in range(0,n,4) if a[i:i+4]!=b[i:i+4])
print(f"pixels {w*h} differing {diff} ({100*diff/max(w*h,1):.2f}%) sizes {len(a)} {len(b)}")
