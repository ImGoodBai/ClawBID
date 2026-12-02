import argparse
import json
from pathlib import Path


def sanitize_api_keys(payload):
    if isinstance(payload, dict):
        sanitized = {}
        for key, value in payload.items():
            if key.lower() in {"api_key", "token", "access_token", "refresh_token", "client_secret", "password", "binary_path", "driver_path"} and isinstance(value, str):
                sanitized[key] = ""
            elif key == "token" and isinstance(value, str):
                sanitized[key] = ""
            else:
                sanitized[key] = sanitize_api_keys(value)
        return sanitized
    if isinstance(payload, list):
        return [sanitize_api_keys(item) for item in payload]
    return payload


def main():
    parser = argparse.ArgumentParser(description="Prepare sanitized config for release builds.")
    parser.add_argument("--input", required=True, help="Source config JSON path.")
    parser.add_argument("--output", required=True, help="Output config JSON path.")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    with input_path.open("r", encoding="utf-8") as source_file:
        payload = json.load(source_file)

    sanitized_payload = sanitize_api_keys(payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output_file:
        json.dump(sanitized_payload, output_file, ensure_ascii=False, indent=2)
        output_file.write("\n")


if __name__ == "__main__":
    main()
