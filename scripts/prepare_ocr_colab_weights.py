"""Extract a Drive ZIP into a verified immutable runtime cache; no Colab imports."""
import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import stat
import tempfile
import zipfile


def file_hash(path):
    digest=sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()


def verify_model(root,kind):
    if kind=='hunyuan':
        if not (root/'config.json').is_file() or not any(root.glob('*.safetensors')) and not any(root.glob('pytorch_model*.bin')):
            raise ValueError('Hunyuan archive requires config and weights at its root')
    elif kind=='svtr':
        from src.svtr.model import inspect_bundle
        inspect_bundle(root)
    else:raise ValueError('Unsupported model kind')


def prepare_weights(archive,destination,kind):
    archive=Path(archive);destination=Path(destination)
    digest=file_hash(archive)
    marker=destination/'.ocr-cache.json'
    if destination.exists():
        if destination.is_symlink() or not marker.is_file():raise ValueError('Refusing to overwrite an existing model directory')
        report=json.loads(marker.read_text())
        if report.get('archive_sha256')!=digest or report.get('kind')!=kind:raise ValueError('Cache source differs')
        for name,expected in report['files'].items():
            relative=PurePosixPath(name)
            if relative.is_absolute() or '..' in relative.parts:raise ValueError('Invalid cache path')
            path=destination/name
            if (path.is_symlink() or not path.resolve().is_relative_to(destination.resolve())
                    or not path.is_file() or file_hash(path)!=expected):raise ValueError('Cache integrity failure')
        verify_model(destination,kind)
        return report
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ocr-weights-',dir=destination.parent) as temp:
        root=Path(temp)/'model';root.mkdir()
        with zipfile.ZipFile(archive) as z:
            members=z.infolist()
            if len(members)>10000 or sum(m.file_size for m in members)>16*1024**3:raise ValueError('Archive exceeds model cache limits')
            for member in members:
                path=PurePosixPath(member.filename)
                if (path.is_absolute() or '..' in path.parts or '\\' in member.filename
                        or stat.S_ISLNK(member.external_attr >> 16)):
                    raise ValueError('Unsafe archive path')
                if path.as_posix()=='.ocr-cache.json':continue  # Never trust an archived cache marker.
                target=root/path
                if member.is_dir():target.mkdir(parents=True,exist_ok=True);continue
                target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(member) as source,target.open('xb') as output:
                    while chunk:=source.read(1024*1024):output.write(chunk)
        verify_model(root,kind)
        report={'kind':kind,'archive_sha256':digest,
                'files':{p.relative_to(root).as_posix():file_hash(p) for p in root.rglob('*') if p.is_file()}}
        (root/'.ocr-cache.json').write_text(json.dumps(report,indent=2)+'\n')
        if destination.exists():raise ValueError('Destination appeared during extraction; refusing overwrite')
        root.rename(destination)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--destination',type=Path,required=True)
    parser.add_argument('--kind',choices=['hunyuan','svtr'],required=True)
    args=parser.parse_args()
    result=prepare_weights(args.archive,args.destination,args.kind)
    print(json.dumps({'kind':result['kind'],'archive_sha256':result['archive_sha256']}))


if __name__=='__main__':main()
