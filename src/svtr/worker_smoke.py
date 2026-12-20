"""Real-model parity, GPU kernel and loaded-library gate for isolated SVTR."""
import argparse
from pathlib import Path
from src.contracts.io import write_json_exclusive
from .worker_proxy import WorkerRecognizer


def smoke(python, model_dir, device):
    model = WorkerRecognizer(model_dir, python_executable=python, device=device)
    try:
        parity = model.verify()  # Real exported tensor inference, not a mock.
        runtime = model.diagnostics()  # Check actual libraries after inference.
        return {'status': parity['status'], 'parity': parity, 'runtime': runtime,
                'model': model.describe()}
    finally:
        model.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python', required=True)
    parser.add_argument('--model-dir', required=True)
    parser.add_argument('--device', default='gpu:0')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    report = smoke(args.python, args.model_dir, args.device)
    write_json_exclusive(args.report, report)
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
