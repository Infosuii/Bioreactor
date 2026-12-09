"""Forward lines from an existing Arduino reader to the local dashboard."""

import argparse
import json
import sys
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080, help="Local live dashboard port")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port from 1 to 65535.")

    opener = build_opener(ProxyHandler({}))
    url = f"http://127.0.0.1:{args.port}/api/serial"
    try:
        for incoming in sys.stdin:
            line = incoming.rstrip("\r\n")
            if not line:
                continue
            for start in range(0, len(line), 512 * 4):
                request = Request(url, data=json.dumps({
                    "lines": [line[i:i + 512] for i in range(start, min(start + 512 * 4, len(line)), 512)],
                }, ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json"})
                with opener.open(request, timeout=3):
                    pass
    except (URLError, OSError) as error:
        parser.exit(1, f"Serial forwarding stopped: {error}\n")
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
