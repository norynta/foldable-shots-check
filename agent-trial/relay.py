"""Local stand-in for the Claude API. ARTEMIS talks to this; it passes calls to our database relay, which holds the key and the spend cap.

Usage: TRIAL_TOKEN=... python relay.py            serve on 127.0.0.1:8787
       TRIAL_TOKEN=... python relay.py check      one tiny real call, to prove the path works
"""
import json, os, re, sys, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RPC = 'https://fn.norynta.com/rest/v1/rpc/'
TOKEN = os.environ['TRIAL_TOKEN'].strip()
LOG = os.environ.get('RELAY_LOG', 'relay.jsonl')
KEEP = ('messages', 'system', 'max_tokens', 'tools', 'tool_choice', 'stop_sequences')


def rpc(name, **args):
    req = urllib.request.Request(RPC + name, json.dumps({'p_token': TOKEN, **args}).encode(),
                                 {'content-type': 'application/json', 'user-agent': 'app-check/1'})
    with urllib.request.urlopen(req, timeout=60) as r:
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
    end = time.time() + 170
    sent, code, out = clean(body), *error(504, 'api_error', 'timed out')
    while time.time() < end:
        got = rpc('artemis_trial_claude', p_body=sent)
        if got.get('busy'):  # another app's call is running
            time.sleep(1.5)
            continue
        if 'status' not in got:
            return error(403, 'permission_error', 'relay: ' + str(got.get('error')))
        code, out = got['status'], got.get('body') or error(504, 'api_error', got.get('err') or 'no answer')[1]
        if code != 200:
            open('failed-%d.json' % time.time(), 'w').write(json.dumps(body))
        if code not in (429, 500, 503, 504, 529):
            break
        time.sleep(10)
    if code == 200:
        out['content'] = [b for b in out['content'] if b.get('type') not in ('thinking', 'redacted_thinking')]
    return code, out


LITE = ('gemini-3.5-flash-lite', 'gemini-3.1-flash-lite')
spent = set()  # models whose free daily quota ran out


def gemini(model, body):
    """Free Gemini Flash-Lite. Any other model name ARTEMIS asks for is answered by the first Lite model with quota left."""
    end = time.time() + 170
    conf = body.setdefault('generationConfig', {})
    conf['maxOutputTokens'] = min(conf.get('maxOutputTokens') or 4096, 4096)  # without a limit the model can ramble until it times out
    conf['thinkingConfig'] = {'thinkingLevel': 'low'}
    code, out = 429, {'error': {'code': 429, 'message': 'no free quota left', 'status': 'RESOURCE_EXHAUSTED'}}
    while time.time() < end:
        left = [m for m in ((model,) if model in LITE else ()) + LITE if m not in spent]
        if not left:
            break
        got = rpc('artemis_trial_gemini', p_model=left[0], p_body=body)
        if got.get('busy'):  # another app's call is running
            time.sleep(1.5)
            continue
        if 'status' not in got:
            return 403, {'error': {'code': 403, 'message': 'relay: ' + str(got.get('error')), 'status': 'PERMISSION_DENIED'}}
        if got['status'] != 200:
            open('failed-%d.json' % time.time(), 'w').write(json.dumps(body))
        code, out = got['status'], got.get('body') or {'error': {'code': 504, 'message': got.get('err') or 'no answer', 'status': 'UNAVAILABLE'}}
        if code == 429 and re.search('per day', json.dumps(out)):
            spent.add(left[0])
        elif code == 429:
            time.sleep(20)
        elif code in (500, 503, 504):
            time.sleep(5)
        else:
            break
    return code, out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        t = time.time()
        body = json.loads(self.rfile.read(int(self.headers['content-length'])))
        g = re.search(r'/models/([^/:]+):(generateContent|streamGenerateContent)', self.path)
        try:
            code, out = gemini(g[1], body) if g else call(body)
        except Exception as e:  # the token is never in these messages
            code, out = error(502, 'api_error', type(e).__name__)
        with open(LOG, 'a') as f:
            f.write(json.dumps({'s': round(time.time() - t, 1), 'code': code, 'model': g and g[1], 'usage': out.get('usage') or out.get('usageMetadata'), 'stop': out.get('stop_reason'), 'error': (out.get('error') or {}).get('message')}) + '\n')
        sse = bool(g) and g[2] == 'streamGenerateContent' and code == 200
        data = (b'data: ' if sse else b'') + json.dumps(out).encode() + (b'\r\n\r\n' if sse else b'')
        self.send_response(code)
        self.send_header('content-type', 'text/event-stream' if sse else 'application/json')
        self.send_header('content-length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    if sys.argv[1:2] == ['check']:
        if sys.argv[2:] == ['gemini']:
            code, out = gemini(LITE[0], {'contents': [{'role': 'user', 'parts': [{'text': 'Reply with OK.'}]}]})
        else:
            code, out = call({'max_tokens': 50, 'temperature': 0, 'messages': [{'role': 'user', 'content': 'Reply with OK.'}]})
        print(code, json.dumps(out)[:600])
        sys.exit(code != 200)
    ThreadingHTTPServer(('127.0.0.1', 8787), Handler).serve_forever()
