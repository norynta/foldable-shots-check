"""Local stand-in for the Claude API. ARTEMIS talks to this; it passes calls to our database relay, which holds the key and the spend cap.

Usage: TRIAL_TOKEN=... python relay.py            serve on 127.0.0.1:8787
       TRIAL_TOKEN=... python relay.py check      one tiny real call, to prove the path works
"""
import json, os, sys, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RPC = 'https://fn.norynta.com/rest/v1/rpc/'
TOKEN = os.environ['TRIAL_TOKEN'].strip()
LOG = os.environ.get('RELAY_LOG', 'relay.jsonl')
KEEP = ('messages', 'system', 'max_tokens', 'tools', 'tool_choice', 'stop_sequences')


def rpc(name, **args):
    req = urllib.request.Request(RPC + name, json.dumps({'p_token': TOKEN, **args}).encode(),
                                 {'content-type': 'application/json', 'user-agent': 'app-check/1'})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def clean(body):
    """Keep only what Haiku 5.5 accepts. Thinking is dropped from history because ARTEMIS rewrites old turns, which makes those blocks invalid."""
    out = {k: body[k] for k in KEEP if body.get(k) is not None}
    out['max_tokens'] = min(int(out.get('max_tokens') or 4096), 4096)
    for m in out['messages']:
        if isinstance(m.get('content'), list):
            m['content'] = [b for b in m['content'] if b.get('type') not in ('thinking', 'redacted_thinking')] or [{'type': 'text', 'text': '(no text)'}]
    forced = (out.get('tool_choice') or {}).get('type') in ('any', 'tool')
    out['thinking'] = {'type': 'disabled'} if forced else {'type': 'adaptive'}
    out['output_config'] = {**({'format': body['output_config']['format']} if (body.get('output_config') or {}).get('format') else {}), 'effort': 'medium'}
    return out


def error(code, kind, text):
    return code, {'type': 'error', 'error': {'type': kind, 'message': text}}


def call(body):
    if body.get('stream'):
        return error(400, 'invalid_request_error', 'stream is not supported')  # ARTEMIS then uses plain calls
    sent = rpc('artemis_trial_send', p_body=clean(body))
    if 'id' not in sent:
        return error(403, 'permission_error', 'relay: ' + str(sent.get('error')))
    end = time.time() + 95
    while time.time() < end:
        time.sleep(0.7)
        got = rpc('artemis_trial_get', p_id=sent['id'])
        if got.get('pending'):
            continue
        if not got.get('status') or not got.get('body'):
            return error(502, 'api_error', got.get('err') or 'no answer')
        if got['status'] == 200:
            got['body']['content'] = [b for b in got['body']['content'] if b.get('type') not in ('thinking', 'redacted_thinking')]
        return got['status'], got['body']
    return error(504, 'api_error', 'timed out')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        t = time.time()
        body = json.loads(self.rfile.read(int(self.headers['content-length'])))
        try:
            code, out = call(body)
        except Exception as e:  # the token is never in these messages
            code, out = error(502, 'api_error', type(e).__name__)
        with open(LOG, 'a') as f:
            f.write(json.dumps({'s': round(time.time() - t, 1), 'code': code, 'usage': out.get('usage'), 'stop': out.get('stop_reason'), 'error': (out.get('error') or {}).get('message')}) + '\n')
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    if sys.argv[1:] == ['check']:
        code, out = call({'max_tokens': 50, 'temperature': 0, 'messages': [{'role': 'user', 'content': 'Reply with OK.'}]})
        print(code, json.dumps(out)[:600])
        sys.exit(code != 200)
    ThreadingHTTPServer(('127.0.0.1', 8787), Handler).serve_forever()
