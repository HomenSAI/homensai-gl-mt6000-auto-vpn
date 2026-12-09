#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Ф2 lab: a fake NordVPN servers API (only for the K13 address-proof scenario; netns `net`, 198.51.100.1:8088).
  fakeapi.py <bind ip:port> <records.json> <log>
GET /v1/servers?filters%5Bhostname%5D=<name> -> JSON list with the record of that name (or []). Every request is logged
with its SOURCE address: the proof must arrive THROUGH a tunnel (a WG server's address), never from the router's WAN."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse


def main():
    host, port = sys.argv[1].rsplit(':', 1)
    records = json.load(open(sys.argv[2]))
    log = sys.argv[3]

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            name = (q.get('filters[hostname]') or [''])[0]
            body = json.dumps([r for r in records if r.get('hostname') == name]).encode()
            with open(log, 'a') as f:
                f.write(json.dumps({'src': self.client_address[0], 'path': self.path, 'name': name}) + '\n')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    HTTPServer((host, int(port)), H).serve_forever()


if __name__ == '__main__':
    main()
