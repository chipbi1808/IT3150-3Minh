import subprocess
import sys


def test_default_construct_import_does_not_require_mfr():
    code='''
import sys
from importlib.abc import MetaPathFinder
class Block(MetaPathFinder):
    def find_spec(self,fullname,*args):
        if fullname.startswith('src.mfr') or fullname=='src.document_construct.mfr':
            raise RuntimeError('MFR imported by default')
sys.meta_path.insert(0,Block())
from src.document_construct import construct_document
import src.ocr_pipeline
'''
    result=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
