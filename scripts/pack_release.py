"""Assemble source and prebuilt files into a relocatable release."""
import hashlib
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT=Path(__file__).resolve().parents[1]
DEL=ROOT/"deliverables"
DEP=ROOT/"deploy"
RELEASE=DEL/"青枫门诊V2.0部署包.zip"
SKIP={".git","node_modules","target","dist","__pycache__", ".idea",".vscode","logs"}


def wanted(path):
    return path.is_file() and not set(path.relative_to(ROOT).parts).intersection(SKIP) and not (
        path.suffix in {".pyc",".gz",".log",".key"} or path.name in {".env","secrets.env","Thumbs.db"})


def main():
    DEP.mkdir(exist_ok=True)
    backend=ROOT/"source/backend/ruoyi-admin/target/ruoyi-admin.jar"
    frontend=ROOT/"source/frontend/dist"
    shutil.copy2(backend,DEP/"ruoyi-admin.jar")
    shutil.copytree(frontend,DEP/"web",dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.gz","*.br"))
    files = [ROOT/name for name in ("README.md","start_all.bat","start_all.sh","config.env.example","configure_deepseek.bat")]
    files += [DEL/"接口契约.md", DEL/"阶段交付记录.md"]
    for folder in ("source","scripts"):
        files += [p for p in (ROOT/folder).rglob("*") if wanted(p)]
    files.append(DEP/"ruoyi-admin.jar")
    files += [DEP/"web"/path.relative_to(frontend) for path in frontend.rglob("*")
              if path.is_file() and path.suffix not in {".gz",".br"}]
    partial=RELEASE.with_suffix(".zip.part")
    with ZipFile(partial,"w",ZIP_DEFLATED,compresslevel=5) as archive:
        for path in sorted(files):
            archive.write(path,path.relative_to(ROOT).as_posix())
    with ZipFile(partial) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Package integrity check failed")
    partial.replace(RELEASE)
    with RELEASE.open("rb") as data:
        digest=hashlib.file_digest(data,"sha256").hexdigest()
    (DEL/"部署包-SHA256.txt").write_text(digest+"  "+RELEASE.name+"\n",encoding="utf-8")
    print(f"{len(files)} files, {RELEASE.stat().st_size:,} bytes, SHA256 {digest}")


if __name__=="__main__":
    main()
