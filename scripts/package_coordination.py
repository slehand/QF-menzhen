"""Reproducible V3/V4 releases assembled from the continued QF workspace."""
import argparse
import hashlib
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT=Path(__file__).resolve().parents[1]
SKIP={".git","node_modules","target","dist","__pycache__",".idea",".vscode","logs"}

def walk(start):
    for parent, folders, files in os.walk(start):
        folders[:]=[name for name in folders if name not in SKIP]
        for name in files:
            path=Path(parent)/name
            if path.suffix not in {".pyc",".log",".key",".gz",".br"} and (
                    not name.startswith(".env") or name in {".env.production",".env.development",".env.staging"}):
                yield path

def build(output,version):
    if output.exists():
        raise FileExistsError(output)
    sources={p.relative_to(ROOT).as_posix():p for folder in ("source","scripts") for p in walk(ROOT/folder)}
    for name in ("README.md","OCMS_W34.md","start_all.bat","start_all.sh","config.env.example","configure_deepseek.bat",
                 "deliverables/接口契约.md","deliverables/阶段交付记录.md","deliverables/docs/07-研发总结与企业交接白皮书.docx"):
        sources[name]=ROOT/name
    dist=ROOT/"source/frontend/dist"
    sources.update({"deploy/web/"+p.relative_to(dist).as_posix():p for p in walk(dist)})
    sources["deploy/ruoyi-admin.jar"]=ROOT/"source/backend/ruoyi-admin/target/ruoyi-admin.jar"
    output.parent.mkdir(parents=True,exist_ok=True)
    partial=output.with_suffix(".zip.part")
    with ZipFile(partial,"w",ZIP_DEFLATED,compresslevel=4) as out:
        for name,path in sorted(sources.items()):
            out.write(path,name)
        out.writestr("VERSION.txt",version+"\n")
    with ZipFile(partial) as result:
        assert result.testzip() is None
    partial.replace(output)
    with output.open("rb") as data:
        print(output, len(sources)+1, hashlib.file_digest(data,"sha256").hexdigest())

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("version",choices=("V3.0","V4.0"))
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    build(args.output,args.version)
