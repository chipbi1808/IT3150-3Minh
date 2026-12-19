"""In-process Hunyuan Base backend. Baseline retained in tests/fixtures/hunyuan_baseline.json."""
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
from time import monotonic

from PIL import Image

from src.ocr_pipeline.config import load_config
from .client import APIResponse
from .errors import OCRError
from .images import resize_for_inference




class LocalHunyuanOCRClient:
    def __init__(self, config=None, *, torch_module=None, processor_loader=None, model_loader=None):
        self.config = load_config(config)
        h = self.config['hunyuan']
        if torch_module is None:
            import torch as torch_module
        self.torch = torch_module
        cuda = h['device'].startswith('cuda')
        self.native = self.emulation = False
        if cuda:
            if not self.torch.cuda.is_available():
                raise ValueError('Hunyuan CUDA requested but unavailable')
            # PyTorch defaults including_emulation=True; exclude it explicitly.
            # https://docs.pytorch.org/docs/stable/generated/torch.cuda.is_bf16_supported.html
            with self.torch.cuda.device(h['device']):
                self.native = self.torch.cuda.is_bf16_supported(including_emulation=False)
                self.emulation = self.torch.cuda.is_bf16_supported(including_emulation=True) and not self.native
        precision = h['precision']
        if precision == 'auto':
            precision = ('bf16' if self.native else 'fp16') if cuda else 'fp32'
        if precision == 'bf16' and not self.native:
            raise ValueError('BF16 requires native GPU support; select fp16 explicitly on T4')
        if not cuda and precision != 'fp32':
            raise ValueError('CPU inference requires fp32')
        self.precision = precision
        dtype = {'fp16': self.torch.float16, 'bf16': self.torch.bfloat16, 'fp32': self.torch.float32}[precision]
        if processor_loader is None or model_loader is None:
            if version('transformers') != h['transformers_version']:
                raise ValueError('OCR server requires transformers==5.13.0 in a separate environment')
            from transformers import AutoProcessor, HunYuanVLForConditionalGeneration
            processor_loader = processor_loader or AutoProcessor.from_pretrained
            model_loader = model_loader or HunYuanVLForConditionalGeneration.from_pretrained
        path = h['model_path'] or h['model_id']
        options = {'trust_remote_code': True}
        if h['revision'] is not None:
            options['revision'] = h['revision']
        self.processor = processor_loader(path, backend='pil', **options)
        device_map = 'auto' if h['device'] == 'cuda' else {'': h['device']}
        # Preserve successful notebook default attention: no attn_implementation override.
        self.model = model_loader(path, dtype=dtype, device_map=device_map, **options).eval()

    def describe(self):
        h = self.config['hunyuan']
        return {'mode': 'local', 'model': h['model_id'], 'revision': h['revision'],
                'device': str(self.model.device), 'precision': self.precision,
                'bf16_native': self.native, 'bf16_emulation_only': self.emulation,
                'prompt_sha256': sha256(h['prompt'].encode()).hexdigest(),
                'generation': {k: h[k] for k in ('max_new_tokens','do_sample','repetition_penalty','use_cache')}}

    def generate(self, image):
        h = self.config['hunyuan']
        original_size = image.size
        image = resize_for_inference(image, h)
        cuda = str(self.model.device).startswith('cuda')
        if cuda:
            self.torch.cuda.synchronize(self.model.device)
            self.torch.cuda.reset_peak_memory_stats(self.model.device)
        started = monotonic()
        inputs = self.processor.apply_chat_template(
            [{'role': 'user', 'content': [{'type': 'image', 'image': image}, {'type': 'text', 'text': h['prompt']}]}],
            add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors='pt').to(self.model.device)
        with self.torch.inference_mode():
            output = self.model.generate(**inputs, **{k: h[k] for k in ('max_new_tokens','do_sample','repetition_penalty','use_cache')})
        generated = output[:, inputs['input_ids'].shape[1]:]
        raw = self.processor.batch_decode(generated, skip_special_tokens=True)[0]
        eos = self.model.generation_config.eos_token_id
        eos = eos if isinstance(eos, (tuple, list)) else [eos]
        count = generated.shape[1]
        terminated = bool(count and int(generated[0, -1]) in eos)
        if cuda:
            self.torch.cuda.synchronize(self.model.device)
        return raw, {'generated_tokens': count, 'truncated': count >= h['max_new_tokens'] and not terminated,
                     'elapsed_seconds': monotonic() - started, 'original_size': list(original_size),
                     'inference_size': list(image.size),
                     'preprocessed_to_inference': [[image.width/original_size[0],0,0],[0,image.height/original_size[1],0],[0,0,1]],
                     'inference_to_preprocessed': [[original_size[0]/image.width,0,0],[0,original_size[1]/image.height,0],[0,0,1]],
                     'peak_vram_bytes': self.torch.cuda.max_memory_allocated(self.model.device) if cuda else None}

    def recognize(self, png):
        # Parser and image adapter are imported only when inference is requested.
        from .parser import parse_model_output
        started = monotonic()
        with Image.open(BytesIO(png)) as image:
            raw, generation = self.generate(image.convert('RGB'))
        try:
            payload = parse_model_output(raw, mode=self.config['hunyuan']['latex_escape_repair'], generation=generation)
            status = 200
        except OCRError as error:
            payload = {'raw_output': raw, 'lines': None, 'generation': generation,
                       'parse_error': {'code': error.code, 'message': str(error)}}
            status = 502
        return APIResponse(json.dumps(payload, ensure_ascii=False).encode(), status, monotonic() - started)
