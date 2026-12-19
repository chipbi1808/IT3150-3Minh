from pathlib import Path
import sys
from types import SimpleNamespace
import pytest
from src.svtr.worker_runtime import inspect_libraries


def test_actual_maps_not_environment_determine_library_isolation(tmp_path):
    prefix=tmp_path/'venv'
    cuda=prefix/'lib/libcudart.so.13';cudnn=prefix/'lib/libcudnn.so.9'
    maps=f'1-2 r-xp 0 0 0 {cuda}\n2-3 r-xp 0 0 0 {cudnn}\n'
    evidence=inspect_libraries(prefix, maps=maps, versions=False)
    assert evidence['isolated'] and len(evidence['libraries'])==2
    with pytest.raises(RuntimeError, match='outside'):
        inspect_libraries(prefix,maps=maps+'3-4 r-xp 0 0 0 /kernel/libcudnn.so.9\n',versions=False)


def test_gpu_library_evidence_cannot_claim_success_when_missing(tmp_path):
    with pytest.raises(RuntimeError, match='missing'):
        inspect_libraries(tmp_path,maps='',versions=False)


def test_kernel_gate_rejects_cpu_paddle_for_gpu_request(monkeypatch):
    from src.svtr.worker_runtime import runtime_evidence
    paddle=SimpleNamespace(__version__='3.3.0',is_compiled_with_cuda=lambda:False,
        version=SimpleNamespace(cuda=lambda:False,cudnn=lambda:False))
    monkeypatch.setitem(sys.modules,'paddle',paddle)
    with pytest.raises(RuntimeError,match='unavailable'):runtime_evidence('gpu:0')
