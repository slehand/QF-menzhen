"""Package the staged V6 project and the V5 overlay after both production builds."""
import hashlib
import subprocess
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
out = root/'第六周'
prefixes = ('source/', 'scripts/', '第五周/', '第六周/')
entries = {'README.md','AGENTS.md','config.env.example','configure_deepseek.bat','start_all.bat',
           'start_all.sh','OCMS_W34.md','OCMS_W5.md','OCMS_W6.md'}


def git(*args):
    return subprocess.check_output(['git',*args], cwd=root).decode('utf8').strip()


def tree(ref):
    paths = {}
    for row in git('ls-tree','-rz',ref).split('\0'):
        if row:
            info, name = row.split('\t',1)
            if name.startswith(prefixes) or name in entries:
                paths[name] = info.split()[-1]
    return paths


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def build(name, selected):
    archive = out/name
    files = {p:root/p for p in selected}
    files['deploy/ruoyi-admin.jar'] = root/'source/backend/ruoyi-admin/target/ruoyi-admin.jar'
    web = root/'source/frontend/dist'
    for path in web.rglob('*'):
        if path.is_file():
            files['deploy/web/'+path.relative_to(web).as_posix()] = path
    assert 'deploy/web/index.html' in files
    checks = {}
    with ZipFile(archive,'w',compression=ZIP_DEFLATED,compresslevel=4) as z:
        for key,path in sorted(files.items()):
            assert not set(Path(key).parts).intersection({'.runtime','.git','node_modules','target','dist',
                                                          '__pycache__','.env','secrets.env','deepseek.key'})
            assert path.suffix.lower() not in {'.key','.log','.db','.sqlite','.pyc','.zip','.pem'}
            checks[key] = digest(path)
            z.write(path,key)
        z.writestr('V6-SHA256.txt',''.join(f'{v}  {k}\n' for k,v in checks.items()))
    with ZipFile(archive) as z:
        assert len(z.namelist())==len(checks)+1
        for key,expected in checks.items():
            with z.open(key) as f:
                assert hashlib.file_digest(f,'sha256').hexdigest()==expected, key
    print(name, len(checks), digest(archive))
    return checks


if __name__=='__main__':
    subprocess.run(['git','diff','--exit-code','--quiet'],cwd=root,check=True)
    base = tree('v5.0')
    current = tree(git('write-tree'))
    assert not base.keys()-current.keys(), 'Overlay cannot handle removed files'
    delta = {k:v for k,v in current.items() if base.get(k)!=v}
    assert base | delta == current
    assert {'scripts/day30_check.py','source/backend/sql/qf_week6.sql','source/frontend/package-lock.json'} <= delta.keys()
    full = build('青枫门诊-V6.0-完整工程.zip',current)
    patch = build('青枫门诊-V5.0至V6.0-增量发布.zip',delta)
    assert all(full[k]==v for k,v in patch.items())
    print('PASS V5 overlay, file checksums and prebuilt assets')
