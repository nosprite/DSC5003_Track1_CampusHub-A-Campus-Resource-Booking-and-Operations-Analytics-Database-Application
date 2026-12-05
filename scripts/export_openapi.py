"""Export the exact OpenAPI contract from the running FastAPI server."""

import argparse
import json
from pathlib import Path
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000/openapi.json")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "docs/openapi.json",
    )
    args = parser.parse_args()
    with urlopen(args.url, timeout=10) as response:
        data = json.load(response)
    if not data.get("openapi") or not data.get("paths"):
        raise SystemExit("Response is not an OpenAPI document")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(f"Exported {len(data['paths'])} paths to {args.output}")


if __name__ == "__main__":
    main()
