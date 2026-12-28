"""Loopback static server and streaming proxy for the prebuilt Vue package."""
import http.client
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "source/frontend/dist"
if not (WEB / "index.html").is_file():
    WEB = ROOT / "deploy/web"
JAVA = urlsplit(os.getenv("QF_JAVA_URL", "http://127.0.0.1:38080"))
API_PREFIXES = ("/prod-api/", "/dev-api/")
SKIP = {"connection","transfer-encoding","keep-alive","proxy-authenticate","proxy-authorization","te","trailers","upgrade"}


class GatewayServer(ThreadingHTTPServer):
    # Allow a 100-client burst to queue while the local server starts handler threads.
    request_queue_size = 128


class Gateway(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def api_path(self):
        return next((self.path[len(prefix)-1:] for prefix in API_PREFIXES
                     if self.path.startswith(prefix)), None)

    def end_headers(self):
        if urlsplit(self.path).path == "/index.html":
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        target = self.api_path()
        if target:
            self.proxy(target)
        elif not Path(urlsplit(self.path).path).suffix:
            self.path = "/index.html"
            super().do_GET()
        else:
            super().do_GET()

    def write_method(self):
        target = self.api_path()
        if target:
            self.proxy(target)
        else:
            self.send_error(405)

    do_POST = do_PUT = do_DELETE = do_PATCH = write_method

    def proxy(self, target):
        # HTTPMessage 按大小写无关的方式读取请求头，转成普通字典后会丢失此行为。
        length = self.headers.get("Content-Length", "0")
        if not length.isascii() or not length.isdecimal() or len(length) > 10:
            self.send_error(400)
            return
        size = int(length)
        if size > 4 * 1024 * 1024:
            self.send_error(413)
            return
        upstream = http.client.HTTPConnection(JAVA.hostname, JAVA.port or 38080, timeout=50)
        headers = {k:v for k,v in self.headers.items() if k.lower() not in SKIP | {"host","accept-encoding"}}
        try:
            upstream.request(self.command, target, self.rfile.read(size) if size else None, headers)
            response = upstream.getresponse()
        except (OSError,http.client.HTTPException):
            upstream.close()
            self.send_error(502)
            return
        try:
            self.send_response_only(response.status)
            for key,value in response.getheaders():
                if key.lower() not in SKIP:
                    self.send_header(key,value)
            self.send_header("Connection","close")
            self.end_headers()
            while data := response.read1(16_384):
                self.wfile.write(data)
                self.wfile.flush()
        except (OSError,http.client.HTTPException):
            pass
        finally:
            upstream.close()


if __name__ == "__main__":
    if not (WEB / "index.html").is_file():
        raise SystemExit("deploy/web/index.html missing")
    port = int(os.getenv("QF_WEB_PORT", "35173"))
    print(f"QF web http://127.0.0.1:{port}/clinic/assistant", flush=True)
    with GatewayServer(("127.0.0.1", port), Gateway) as server:
        server.serve_forever()
