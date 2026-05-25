from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".css": "text/css",
    }


if __name__ == "__main__":
    host = "127.0.0.1"
    port = 8000
    print(f"Liquid Physics World running at http://{host}:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
