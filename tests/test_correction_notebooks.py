"""Capture complete ordered notebook responses; never publish a partial exam."""

import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import sys

import pytest
import requests

from src.contracts.io import read_json
from src.document_construct import construct_document
from src.llm_correction.capture import capture_exam
from src.llm_correction.inputs import load_exam
from tests.test_document_construct import line, page


def ocr_response(text, *, status=200):
    r = requests.Response()
    r.status_code = status
    r._content_consumed = True
    doc = construct_document([page([line(text)])], selection_policy="preserve_predictions")
    r._content = json.dumps(doc, ensure_ascii=False).encode()
    return r


class OCRSession:
    def __init__(self, failure=False):
        self.calls = []
        self.failure = failure
    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        name, data, mime = kwargs["files"]["image"]
        return ocr_response(data.decode(), status=502 if self.failure and len(self.calls) == 2 else 200)


def test_capture_uses_explicit_order_and_keeps_raw_response_bytes(tmp_path):
    images = {"last.jpg": b"second", "first.png": b"first"}
    session = OCRSession()
    target = tmp_path / "exam"
    manifest = capture_exam(images, ["first.png", "last.jpg"], document_id="de-001",
                            base_url="https://example.test", api_key="test-key", output_dir=target, session=session)
    doc = load_exam(manifest)
    assert [p["lines"][0]["original"] for p in doc["pages"]] == ["first", "second"]
    assert (target / "ocr/page-0001.json").read_bytes() == ocr_response("first").content
    assert session.calls[1][1]["files"]["image"][2] == "image/jpeg"
    assert session.calls[0][1]["allow_redirects"] is False
    assert read_json(manifest)["pages"][1]["page_index"] == 2


@pytest.mark.parametrize("order", [[], ["first.png"], ["first.png", "first.png"], ["missing.png", "last.jpg"]])
def test_capture_refuses_incomplete_or_ambiguous_order_before_network(tmp_path, order):
    session = OCRSession()
    with pytest.raises(ValueError):
        capture_exam({"first.png": b"first", "last.jpg": b"last"}, order, document_id="exam",
                     base_url="https://example.test", api_key="test", output_dir=tmp_path / "exam", session=session)
    assert not session.calls


def test_failed_second_request_never_leaves_completed_manifest(tmp_path):
    with pytest.raises(RuntimeError):
        capture_exam({"first.png": b"first", "last.jpg": b"last"}, ["first.png", "last.jpg"],
                     document_id="exam", base_url="https://example.test", api_key="test",
                     output_dir=tmp_path / "exam", session=OCRSession(failure=True))
    assert (tmp_path / "exam/exam-progress.json").is_file()
    assert not (tmp_path / "exam/exam-input.json").exists()


@pytest.mark.parametrize("body", [b'{"invalid":true}', b'\xff', b'{"x":1,"x":2}'])
def test_capture_validates_raw_json_before_publishing_inventory(tmp_path, body):
    session = OCRSession()
    def malformed(*args, **kwargs):
        r = ocr_response("text")
        r._content = body
        return r
    session.post = malformed
    with pytest.raises(RuntimeError):
        capture_exam({"page.png": b"image"}, ["page.png"], document_id="exam",
                     base_url="https://example.test", api_key="test", output_dir=tmp_path / "exam", session=session)
    assert (tmp_path / "exam/exam-progress.json").is_file()
    assert not (tmp_path / "exam/exam-input.json").exists()


def test_capture_existing_directory_is_never_changed(tmp_path):
    target = tmp_path / "exam"
    target.mkdir()
    (target / "keep.txt").write_text("keep")
    session = OCRSession()
    with pytest.raises(FileExistsError):
        capture_exam({"page.png": b"image"}, ["page.png"], document_id="exam",
                     base_url="https://example.test", api_key="test", output_dir=target, session=session)
    assert (target / "keep.txt").read_text() == "keep" and not session.calls


def test_checked_in_example_is_complete_and_its_render_matches_bytes():
    from src.document_export import render_markdown
    source = load_exam("examples/exam_correction_input.json")
    corrected = read_json(Path("examples/deepseek_document_demo/corrected.json"))
    assert len(source["pages"]) == 2
    assert [[l["original"] for l in p["lines"]] for p in source["pages"]] == [
        [l["original"] for l in p["lines"]] for p in corrected["pages"]]
    assert render_markdown(corrected) == Path("examples/deepseek_document_demo/document.md").read_bytes()


@pytest.mark.parametrize("url", ["http://remote.example", "https://user:pass@example.test", "https://example.test/?key=x"])
def test_capture_refuses_credential_leaking_endpoints(tmp_path, url):
    session = OCRSession()
    with pytest.raises(ValueError):
        capture_exam({"first.png": b"first"}, ["first.png"], document_id="exam", base_url=url,
                     api_key="test", output_dir=tmp_path / "exam", session=session)
    assert not session.calls


@pytest.mark.parametrize("name", ["deploy_ocr_colab.ipynb", "deploy_ocr_colab_svtr_gpu.ipynb"])
def test_notebook_optional_capture_cells_execute_with_explicit_image_order(tmp_path, monkeypatch, name):
    notebook = json.loads((Path("notebooks") / name).read_text())
    cells = ["".join(c["source"]) for c in notebook["cells"]]
    upload = next(s for s in cells if "CAPTURE_EXAM =" in s)
    save = next(s for s in cells if "capture_exam(" in s or "capture_exam_run(" in s)
    downloaded = []
    files = SimpleNamespace(upload=lambda: {"last.jpg": b"second", "first.png": b"first"},
                            download=downloaded.append)
    monkeypatch.setitem(sys.modules, "google.colab", SimpleNamespace(files=files))
    session = OCRSession()
    monkeypatch.setattr(requests.Session, "post", lambda self, *a, **k: session.post(*a, **k))
    monkeypatch.setenv("OCR_API_KEY", "test")
    import os
    namespace = {"Path": lambda p: tmp_path / Path(p).name, "BASE_URL": "https://example.test", "os": os}
    exec(compile(upload.replace("CAPTURE_EXAM = False", "CAPTURE_EXAM = True"), "upload", "exec"), namespace)
    # The order must be supplied by the user, rather than inferred from upload order.
    exec(compile(save.replace("EXAM_IMAGE_ORDER = []", "EXAM_IMAGE_ORDER = ['first.png', 'last.jpg']"),
                 "capture", "exec"), namespace)
    assert len(downloaded) == 1 and Path(downloaded[0]).is_file()
    manifest = next(tmp_path.rglob("exam-input.json"))
    assert [p["lines"][0]["original"] for p in load_exam(manifest)["pages"]] == ["first", "second"]
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            compile("".join(cell["source"]), "notebook", "exec")
            assert not cell["outputs"]


@pytest.mark.parametrize("name,branch", [
    ("deploy_ocr_colab_svtr_gpu.ipynb", "feature/llm-correction-local"),
    ("ocr_colab_svtr_gpu_run_all.ipynb", "feature/frontend-ocr-api"),
])
def test_gpu_notebook_bootstrap_selects_published_branch_and_imports_from_outside_repo(tmp_path, name, branch):
    repo = Path(__file__).resolve().parents[1]
    notebook = json.loads((repo / "notebooks" / name).read_text())
    source = next("".join(c["source"]) for c in notebook["cells"]
                  if "REPO_URL =" in "".join(c["source"]))
    bootstrap = source.split("if not REPO.exists():", 1)[0]
    bootstrap = bootstrap.replace("Path('/content/ocr-pipeline')", f"Path({str(repo)!r})")
    script = bootstrap + "\nfrom src.llm_correction.capture import capture_exam\n"
    script += f"assert BRANCH == {branch!r}\nassert SOURCE_BUNDLE is None\n"
    result = subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("order", ["2,1", "", "1", "1,1", "0,1", "1,3", "first,second"])
def test_gpu_notebook_prompts_for_complete_page_order_and_can_capture_twice(tmp_path, monkeypatch, order):
    notebook = json.loads(Path("notebooks/deploy_ocr_colab_svtr_gpu.ipynb").read_text())
    sources = ["".join(c["source"]) for c in notebook["cells"]]
    upload = next(s for s in sources if "CAPTURE_EXAM =" in s)
    save = next(s for s in sources if "capture_exam(" in s or "capture_exam_run(" in s)
    downloaded = []
    files = SimpleNamespace(upload=lambda: {"last.jpg": b"second", "first.png": b"first"},
                            download=downloaded.append)
    monkeypatch.setitem(sys.modules, "google.colab", SimpleNamespace(files=files))
    monkeypatch.setattr("builtins.input", lambda prompt: order)
    monkeypatch.setenv("OCR_API_KEY", "test")
    session = OCRSession()
    monkeypatch.setattr(requests.Session, "post", lambda self, *a, **k: session.post(*a, **k))
    namespace = {"Path": lambda p: tmp_path / Path(p).name, "BASE_URL": "https://example.test", "os": os}
    exec(compile(upload, "upload", "exec"), namespace)
    if order != "2,1":
        with pytest.raises(ValueError):
            exec(compile(save, "capture", "exec"), namespace)
        assert not session.calls and not downloaded
        return
    for _ in range(2):
        exec(compile(save, "capture", "exec"), namespace)
    assert len(set(downloaded)) == 2
    manifests = list(tmp_path.rglob("exam-input.json"))
    assert len(manifests) == 2
    for manifest in manifests:
        assert [p["lines"][0]["original"] for p in load_exam(manifest)["pages"]] == ["first", "second"]


def test_gpu_notebook_valid_mixed_document_with_svtr_warning_does_not_abort(monkeypatch):
    notebook=json.loads(Path('notebooks/deploy_ocr_colab_svtr_gpu.ipynb').read_text())
    source=next(''.join(c['source']) for c in notebook['cells'] if 'response = requests.post' in ''.join(c['source']))
    response=ocr_response('Có $x$')
    monkeypatch.setattr(requests,'post',lambda *args,**kwargs:response)
    monkeypatch.setenv('OCR_API_KEY','test')
    exec(compile(source,'POST demo','exec'),{'requests':requests,'json':json,'os':os,
        'BASE_URL':'http://127.0.0.1:8000','SAMPLE_BYTES':b'image','SAMPLE_MIME':'image/png','USE_SVTR':True})


def test_gpu_notebook_downloads_partial_zip_and_resume_cell_finishes_same_run(tmp_path,monkeypatch):
    notebook=json.loads(Path('notebooks/deploy_ocr_colab_svtr_gpu.ipynb').read_text())
    sources=[''.join(c['source']) for c in notebook['cells']]
    save=next(s for s in sources if 'capture_report = capture_exam_run(' in s)
    resume=next(s for s in sources if s.startswith('# Resume captured exam'))
    downloaded=[]
    files=SimpleNamespace(download=downloaded.append)
    monkeypatch.setitem(sys.modules,'google.colab',SimpleNamespace(files=files))
    monkeypatch.setenv('OCR_API_KEY','test')
    session=OCRSession(failure=True)
    monkeypatch.setattr(requests.Session,'post',lambda self,*a,**k:session.post(*a,**k))
    monkeypatch.setattr(requests.Session,'get',lambda self,*a,**k:SimpleNamespace())
    namespace={'CAPTURE_EXAM':True,'EXAM_UPLOADS':{'one.png':b'one','two.jpg':b'two','three.png':b'three'},
        'BASE_URL':'https://example.test','os':os,'files':files,
        'Path':lambda p:tmp_path if str(p)=='/content' else tmp_path/Path(p).name}
    save=save.replace('EXAM_IMAGE_ORDER = []',"EXAM_IMAGE_ORDER = ['one.png','two.jpg','three.png']")
    exec(compile(save,'capture','exec'),namespace)
    assert len(downloaded)==1 and namespace['capture_report']['status']=='partial'
    import zipfile
    with zipfile.ZipFile(downloaded[0]) as archive:
        names=archive.namelist()
        assert any(name.endswith('ocr/page-0001.json') for name in names)
        assert any(name.endswith('ocr/page-0003.json') for name in names)
        assert not any(name.endswith('exam-input.json') for name in names)
    # The resume action selects the existing output without changing code/paths.
    from tests.test_capture_progress import ScriptedSession
    healthy=ScriptedSession([])
    monkeypatch.setattr(requests.Session,'get',lambda self,*a,**k:healthy.get(*a,**k))
    answers=iter(['1','RETRY'])
    monkeypatch.setattr('builtins.input',lambda prompt:next(answers))
    exec(compile(resume,'resume','exec'),namespace)
    assert namespace['capture_report']['status']=='complete' and len(downloaded)==2
    assert [call[1]['files']['image'][0] for call in session.calls]==['one.png','two.jpg','three.png','two.jpg']


def test_gpu_notebook_server_startup_failure_prints_original_log_tail(tmp_path,monkeypatch):
    notebook=json.loads(Path('notebooks/deploy_ocr_colab_svtr_gpu.ipynb').read_text())
    source=next(''.join(c['source']) for c in notebook['cells'] if "server = subprocess.Popen" in ''.join(c['source']))
    monkeypatch.setenv('OCR_API_KEY','private-notebook-key')
    def popen(*args,**kwargs):
        kwargs['stdout'].write('ValueError: libcuda.so.1 is unavailable; private-notebook-key\n')
        kwargs['stdout'].flush()
        return SimpleNamespace(poll=lambda:3)
    fake=SimpleNamespace(Popen=popen,STDOUT=subprocess.STDOUT)
    namespace={'SMOKES_PASSED':True,'subprocess':fake,'sys':sys,'os':os,'REPO':tmp_path,
               'open':lambda path,mode:(tmp_path/'ocr-server.log').open(mode)}
    with pytest.raises(RuntimeError) as error:exec(compile(source,'server_cell','exec'),namespace)
    namespace['server_log'].close()
    assert 'libcuda.so.1' in str(error.value)
    assert 'exit code 3' in str(error.value)
    assert 'private-notebook-key' not in str(error.value)
