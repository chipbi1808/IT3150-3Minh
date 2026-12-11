"""Run the supported OCR metadata contract validator."""

import argparse

from .io import read_json
from .validators import validate_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="JSON file containing an OCR metadata bundle")
    args = parser.parse_args()
    try:
        value = read_json(args.path)
        validate_bundle(value)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Invalid: {error}\n")
    detection_count = (
        f"{len(value['text_regions'])} detected text regions"
        if "text_regions" in value
        else "detection regions unavailable"
    )
    print(
        f"Valid contract: schema_version {value['schema_version']}, "
        f"{len(value['pages'])} pages, {len(value['formula_regions'])} formula regions, "
        f"{len(value['text_lines'])} text lines; {detection_count}; model accuracy and review authorization are not verified"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
