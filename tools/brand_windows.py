"""Brand a fresh copy of an unsigned Electron executable with rcedit on Windows.

inspect EXE: list all icon groups/locales and image sizes.
verify EXE ICON: compare every embedded icon byte-for-byte to the ICO by dimensions.
build SOURCE DEST ICON: create a new, verified executable; never overwrite SOURCE or DEST.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
from ctypes import wintypes as W

author = "刘恒祯"
email = "lewis5499@outlook.com"
product = "SciPlot Studio"
copyright_text = "Copyright © 2026 刘恒祯"
app_version = "0.1.0"
k = C.WinDLL("kernel32", use_last_error=True)
ptr = C.c_void_p
NAMES = C.WINFUNCTYPE(W.BOOL, ptr, ptr, ptr, C.c_ssize_t)
LANGS = C.WINFUNCTYPE(W.BOOL, ptr, ptr, ptr, W.WORD, C.c_ssize_t)
def declare(name, ret, *args):
    f=getattr(k,name); f.restype=ret; f.argtypes=list(args); return f
load=declare("LoadLibraryExW",ptr,W.LPCWSTR,ptr,W.DWORD)
free=declare("FreeLibrary",W.BOOL,ptr)
enum_names=declare("EnumResourceNamesW",W.BOOL,ptr,ptr,NAMES,C.c_ssize_t)
enum_langs=declare("EnumResourceLanguagesW",W.BOOL,ptr,ptr,ptr,LANGS,C.c_ssize_t)
find=declare("FindResourceExW",ptr,ptr,ptr,ptr,W.WORD)
size=declare("SizeofResource",W.DWORD,ptr,ptr)
get=declare("LoadResource",ptr,ptr,ptr)
lock=declare("LockResource",ptr,ptr)
def must(ok):
    if not ok: raise C.WinError(C.get_last_error())
    return ok
def nameptr(name):
    if isinstance(name,int): return ptr(name)
    return C.cast(C.c_wchar_p(name),ptr)
def names(mod, typ):
    ids=[]
    @NAMES
    def callback(_mod,_typ,name,_):
        ids.append(name if name<=65535 else C.wstring_at(name))
        return 1
    must(enum_names(mod,typ,callback,0))
    return ids
def langs(mod,typ,name):
    result=[]
    @LANGS
    def cb(_a,_b,_c,lang,_d): result.append(lang); return 1
    must(enum_langs(mod,typ,nameptr(name),cb,0))
    return result
def resource(mod,typ,name,lang):
    entry=must(find(mod,typ,nameptr(name),lang))
    return C.string_at(must(lock(must(get(mod,entry)))),must(size(mod,entry)))
def icon_key(w,h):
    return str(w or 256)+"x"+str(h or 256)
def hash_bytes(blob):
    return hashlib.sha256(blob).hexdigest()
def ico_assets(file):
    data=Path(file).read_bytes()
    reserved,typ,count=struct.unpack_from("<HHH",data)
    if reserved or typ!=1 or not count: raise ValueError("invalid ICO header")
    entries={}
    for i in range(count):
        w,h,_,_,_,_,length,start=struct.unpack_from("<BBBBHHII",data,6+i*16)
        blob=data[start:start+length]
        if len(blob)!=length: raise ValueError("truncated ICO")
        key=icon_key(w,h)
        if key in entries: raise ValueError("ambiguous icon size: "+key)
        entries[key]=hash_bytes(blob)
    return entries
def groups(file):
    mod=must(load(str(Path(file).resolve()),None,0x22))
    try:
        out=[]
        for group in names(mod,14):
            for lang in langs(mod,14,group):
                buf=resource(mod,14,group,lang); reserved,typ,n=struct.unpack_from("<HHH",buf)
                if reserved or typ!=1: raise ValueError("non-icon group")
                items={}
                for i in range(n):
                    w,h,_,_,_,_,length,id=struct.unpack_from("<BBBBHHIH",buf,6+i*14)
                    blob=resource(mod,3,id,lang)
                    if len(blob)!=length: raise ValueError("embedded length mismatch")
                    key=icon_key(w,h)
                    if key in items: raise ValueError("duplicate size in icon group")
                    items[key]=hash_bytes(blob)
                out.append({"id":group,"lang":lang,"images":items})
        return out
    finally: free(mod)
def verify(exe,icon):
    expected=ico_assets(icon); result=groups(exe)
    if not result: raise ValueError("no icon group")
    for group in result:
        if group['images']!=expected: raise ValueError(f"embedded icon group {group['id']}/{group['lang']} differs from supplied ICO")
    n=sum(len(g['images']) for g in result)
    print(f"Verified {len(result)} group/language pair(s), {n} embedded icons byte-for-byte.")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="op",required=True)
    ins=sub.add_parser("inspect");ins.add_argument("exe")
    v=sub.add_parser("verify");v.add_argument("exe");v.add_argument("ico")
    b=sub.add_parser("build");b.add_argument("source",type=Path);b.add_argument("dest",type=Path);b.add_argument("ico",type=Path);b.add_argument("--rcedit",type=Path)
    a=p.parse_args()
    if a.op=="inspect": print(json.dumps(groups(a.exe),indent=2)); return
    if a.op=="verify": verify(a.exe,a.ico); return
    tool=a.rcedit or Path(os.environ["LOCALAPPDATA"])/"electron-builder/Cache/winCodeSign/winCodeSign-2.6.0/rcedit-x64.exe"
    for file in [a.source,a.ico,tool]:
        if not file.is_file(): raise FileNotFoundError(file)
    a.dest.parent.mkdir(parents=True,exist_ok=True)
    with a.dest.open("xb") as dst,a.source.open("rb") as src: shutil.copyfileobj(src,dst,1024*1024)
    values={"CompanyName":author,"FileDescription":product+" 科研绘图工作台","ProductName":product,"InternalName":"SciPlotStudio","OriginalFilename":"SciPlotStudio.exe","LegalCopyright":copyright_text,"Comments":"Contact: "+email,"Author":author}
    args=[str(tool),str(a.dest),"--set-icon",str(a.ico),"--set-file-version",app_version,"--set-product-version",app_version]
    for key,val in values.items(): args+=["--set-version-string",key,val]
    subprocess.run(args,check=True)
    verify(a.dest,a.ico)
if __name__=="__main__":main()
