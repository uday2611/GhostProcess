import argparse
import json
from urllib.error import URLError
from urllib.request import urlopen


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the GhostProcess AI health contract.")
    parser.add_argument(
        "base_url",
        nargs="?",
        default="http://127.0.0.1:8000",
        help="Backend URL or Vite URL to check the development proxy.",
    )
    args = parser.parse_args()
    url = f"{args.base_url.rstrip('/')}/api/v1/health"

    try:
        with urlopen(url, timeout=5) as response:
            if response.status != 200 or json.load(response) != {"status": "ok"}:
                parser.exit(1, f"Unexpected health response from {url}\n")
    except (URLError, ValueError, TimeoutError) as error:
        parser.exit(1, f"Health check failed for {url}: {error}\n")

    print(f"Backend connected ({url})")


if __name__ == "__main__":
    main()
