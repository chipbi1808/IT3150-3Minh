"""Sample nvidia-smi process/global memory. Sampled peaks are lower bounds."""
import csv
from io import StringIO
import subprocess
from threading import Event, Thread
from time import monotonic


class VRAMSampler:
    def __init__(self, interval=0.05):
        self.interval = interval
        self.stop = Event()
        self.samples = 0
        self.errors = 0
        self.processes = {}
        self.gpus = {}
        self.max_gap = 0.0
        self.previous = None

    def _query(self, kind):
        # https://docs.nvidia.com/deploy/nvidia-smi/index.html#selective-query-options
        fields = 'uuid,memory.used' if kind == 'gpu' else 'pid,used_gpu_memory,gpu_uuid'
        result = subprocess.run(['nvidia-smi', f'--query-{kind}={fields}',
                                 '--format=csv,noheader,nounits'],
                                capture_output=True, text=True, timeout=2, check=True)
        return list(csv.reader(StringIO(result.stdout), skipinitialspace=True))

    def _sample(self):
        try:
            gpus = {uuid: float(memory) for uuid, memory in self._query('gpu')}
            processes = {}
            for pid, memory, uuid in self._query('compute-apps'):
                key = f'{pid}@{uuid}'
                processes[key] = float(memory)
            if not gpus:
                raise ValueError('No GPU telemetry')
            now = monotonic()
            if self.previous is not None:
                self.max_gap = max(self.max_gap, now-self.previous)
            self.previous = now
            self.samples += 1
            for key, value in gpus.items():
                self.gpus[key] = max(self.gpus.get(key, 0), value)
            for key, value in processes.items():
                self.processes[key] = max(self.processes.get(key, 0), value)
        except (OSError, ValueError, subprocess.SubprocessError):
            self.errors += 1

    def _run(self):
        while not self.stop.wait(self.interval):
            self._sample()

    def __enter__(self):
        self._sample()
        self.thread = Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(timeout=5)
        self._sample()

    def report(self):
        return {'status': 'sampled' if self.samples else 'unavailable',
                'process_peak_mib': dict(self.processes), 'gpu_peak_mib': dict(self.gpus),
                'successful_samples': self.samples, 'failed_samples': self.errors,
                'requested_interval_seconds': self.interval, 'max_observed_gap_seconds': self.max_gap,
                'limitation': 'Sampled peaks are lower bounds; global GPU memory includes other processes. '
                              'Keys are pid@GPU-UUID and GPU-UUID. Missing process data is not a measured zero.'}
