"""Linux loaded-library evidence plus real Paddle CUDA tensor kernel checks."""
import ctypes
import os
from pathlib import Path
import sys

COMPONENTS = ('libcudart', 'libcudnn', 'libcublas', 'libcufft', 'libcurand',
              'libcusolver', 'libcusparse', 'libnvrtc', 'libnvJitLink', 'libnccl')


def inspect_libraries(prefix=None, *, maps=None, versions=True):
    prefix = Path(prefix or sys.prefix).resolve()
    maps = Path('/proc/self/maps').read_text() if maps is None else maps
    paths = sorted({line.split(maxsplit=5)[-1].removesuffix(' (deleted)')
                    for line in maps.splitlines() if '/' in line
                    and Path(line.split(maxsplit=5)[-1]).name.startswith(COMPONENTS)})
    outside = [p for p in paths if not Path(p).resolve().is_relative_to(prefix)]
    if outside:
        raise RuntimeError('CUDA libraries loaded outside worker venv: ' + ', '.join(outside))
    runtime = next((p for p in paths if Path(p).name.startswith('libcudart.so')), None)
    cudnn = next((p for p in paths if Path(p).name.startswith('libcudnn.so')), None)
    if runtime is None or cudnn is None:
        raise RuntimeError('Actual CUDA runtime/cuDNN library evidence missing')
    result = {'isolated': True, 'libraries': paths, 'venv': str(prefix)}
    if versions:
        value = ctypes.c_int()
        library = ctypes.CDLL(runtime)
        function = library.cudaRuntimeGetVersion
        function.argtypes = [ctypes.POINTER(ctypes.c_int)]
        function.restype = ctypes.c_int
        if function(ctypes.byref(value)) != 0:
            raise RuntimeError('Cannot query loaded CUDA runtime')
        library = ctypes.CDLL(cudnn)
        function = library.cudnnGetVersion
        function.argtypes = []
        function.restype = ctypes.c_size_t
        result.update(cuda_runtime_version=value.value, cudnn_version=int(function()))
    return result


def runtime_evidence(device, *, check_libraries=True):
    import paddle
    import cv2
    import numpy
    import PIL
    result = {'pid': os.getpid(), 'python': sys.executable, 'prefix': sys.prefix,
              'paddle': paddle.__version__, 'numpy': numpy.__version__, 'opencv': cv2.__version__,
              'pillow': PIL.__version__, 'compiled_with_cuda': paddle.is_compiled_with_cuda(),
              'device': device, 'cuda_build': paddle.version.cuda(), 'cudnn_build': paddle.version.cudnn()}
    if device == 'cpu':
        result.update(gpu_kernel='not_requested', libraries='not_requested')
        return result
    if not paddle.is_compiled_with_cuda() or paddle.device.cuda.device_count() < 1:
        raise RuntimeError('Paddle CUDA GPU unavailable')
    paddle.set_device(device)
    tensor = paddle.matmul(paddle.ones([2, 2]), paddle.ones([2, 2]))
    # Current API; paddle.device.cuda.synchronize is deprecated.
    # https://www.paddlepaddle.org.cn/documentation/docs/en/api/paddle/device/synchronize_en.html
    paddle.device.synchronize(device)
    if not tensor.place.is_gpu_place() or not (tensor.numpy() == 2).all():
        raise RuntimeError('Paddle GPU tensor kernel failed')
    result.update(device=paddle.get_device(), gpu_name=paddle.device.cuda.get_device_name(),
                  gpu_kernel='passed',
                  paddle_peak_allocated_bytes=paddle.device.cuda.max_memory_allocated(),
                  paddle_peak_reserved_bytes=paddle.device.cuda.max_memory_reserved())
    if check_libraries:
        result['libraries'] = inspect_libraries()
    return result
