"""Early model smoke report: generation evidence, not an automatic accuracy verdict."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageOps
from src.ocr_pipeline.config import load_config
from .runtime import LocalHunyuanOCRClient
from .parser import parse_model_output
from .errors import OCRError


def smoke_report(config,image,*,client=None):
    config=load_config(config)
    active=client if client is not None else LocalHunyuanOCRClient(config)
    if not isinstance(image,Image.Image):
        with Image.open(image) as source:image=ImageOps.exif_transpose(source).convert('RGB')
    raw,generation=active.generate(image)
    report={'models':active.describe(),'raw_output':raw,'generation':generation,
            'formula_separation':'requires_human_review','regions':None}
    try:
        parsed=parse_model_output(raw,mode=config['hunyuan']['latex_escape_repair'],generation=generation)
        report.update(regions=parsed['lines'],fixed_output=parsed['fixed_output'],repair_events=parsed['repair_events'])
    except OCRError as error:
        report['parse_error']={'code':error.code,'message':str(error)}
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=Path('examples/ocr_server_config.json'))
    parser.add_argument('--image',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    report=smoke_report(args.config,args.image)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('Smoke evidence written; inspect raw output/formula separation manually. No accuracy verdict.')
    return 2 if 'parse_error' in report else 0


if __name__=='__main__':raise SystemExit(main())
