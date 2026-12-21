"""Loopback-only streaming test double. Not a model."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        count = sum(1 for m in request["messages"] if m["role"] == "user")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta, reason in [
            ({"role": "assistant", "content": "收到" if any('这是 CodePost 通信诊断' in str(m['content']) for m in request['messages'] if m['role']=='user') else "fixture-" + str(count)}, None),
            ({}, "stop"),
        ]:
            obj = {
                "id": "test",
                "model": "local",
                "object": "chat.completion.chunk",
                "created": 1,
                "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
            }
            self.wfile.write(("data: " + json.dumps(obj) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


def start():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return json.dumps(
        {
            "enabled_providers": ["fixture"],
            "model": "fixture/local",
            "small_model": "fixture/local",
            "provider": {
                "fixture": {
                    "npm": "@ai-sdk/openai-compatible",
                    "name": "fixture",
                    "options": {
                        "baseURL": "http://127.0.0.1:"
                        + str(server.server_port)
                        + "/v1",
                        "apiKey": "local-test",
                    },
                    "models": {"local": {"name": "local"}},
                }
            },
        }
    )