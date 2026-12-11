"""Python/CLI share one pipeline; mock replay is explicitly offline."""
import argparse
import json
from pathlib import Path
import sys

from src.contracts.io import write_json_exclusive
from src.hunyuan_ocr.client import MockHunyuanOCRClient
from .config import load_config
from .errors import PipelineError
from .pipeline import OCRPipeline


def main(argv=None):
    parser=argparse.ArgumentParser(description='Hunyuan Base OCR with optional SVTR countercheck')
    parser.add_argument('--config',type=Path,default=Path('examples/ocr_server_config.json'))
    parser.add_argument('--preset',choices=['base','base_svtr'])
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--mock-response',type=Path,help='Offline replay; not recognition or a quality benchmark')
    args=parser.parse_args(argv)
    pipeline=None
    try:
        config=load_config(args.config)
        if args.preset:
            from .presets import preset_config
            config=preset_config(args.preset,config)
        client=MockHunyuanOCRClient(args.mock_response) if args.mock_response else None
        pipeline=OCRPipeline(config,hunyuan_client=client)
        result=pipeline.run(args.input)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        write_json_exclusive(args.output,result)
        return 2 if result['status']=='review_required' else 0
    except (PipelineError,ValueError,OSError,ImportError,RuntimeError) as error:
        print(json.dumps({'error':{'code':getattr(error,'code','OCR_STARTUP_OR_IO_FAILED'),
                                  'message':'OCR command failed; check configuration and diagnostics'}},ensure_ascii=False),file=sys.stderr)
        return 1
    finally:
        if pipeline is not None:pipeline.close()


if __name__=='__main__':
    raise SystemExit(main())
