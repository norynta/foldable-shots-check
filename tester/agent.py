"""App tester. Code does the driving, the record-keeping and the proof; the AI only decides what to try and judges what it sees.

- Every tap uses positions read at that moment.
- The "tested" list comes from the action log, never from the AI.
- A bug is reported only if code can replay its steps from a clean start and a second look agrees.
Usage: TRIAL_TOKEN=... python agent.py NAME PKG OUTDIR. Prints counts only: this log is public."""
import json, os, re, sys, time, traceback, urllib.request
from phone import Phone, sh

RPC = 'https://fn.norynta.com/rest/v1/rpc/artemis_trial_claude'
ONLY, MINUTES = (os.environ.get('ROUNDS') or '').split(), 55
spent = {'calls': 0, 'in': 0, 'cached': 0, 'written': 0, 'out': 0}


class Stop(Exception):
    pass


def ask(system, messages, schema, effort='medium', most=4096):
    body = {'system': [{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}], 'messages': messages, 'max_tokens': most,
            'thinking': {'type': 'adaptive'}, 'output_config': {'effort': effort, 'format': {'type': 'json_schema', 'schema': schema}}}
    end, why = time.time() + 240, ''
    while time.time() < end:
        try:
            req = urllib.request.Request(RPC, json.dumps({'p_token': os.environ['TRIAL_TOKEN'].strip(), 'p_body': body}).encode(), {'content-type': 'application/json', 'user-agent': 'app-check/1'})
            with urllib.request.urlopen(req, timeout=65) as r:
                got = json.load(r)
        except OSError as e:
            why = str(e); time.sleep(5); continue
        if got.get('busy'):
            time.sleep(1); continue
        if 'status' not in got:
            raise Stop('relay: ' + str(got.get('error')))
        if got['status'] == 200:
            j, u = got['body'], got['body']['usage']
            for k, v in (('calls', 1), ('in', u['input_tokens']), ('cached', u.get('cache_read_input_tokens') or 0), ('written', u.get('cache_creation_input_tokens') or 0), ('out', u['output_tokens'])):
                spent[k] += v
            text = ''.join(b.get('text', '') for b in j['content'] if b['type'] == 'text')
            try:
                return json.loads(text), j['content']
            except ValueError:
                why = 'cut off: ' + str(j.get('stop_reason')); body['max_tokens'] = 4096; continue
        why = json.dumps(got)[:600]
        if got['status'] not in (429, 500, 503, 504, 529):
            raise Stop(why)
        time.sleep(8)
    raise Stop('no answer: ' + why)


def show(nodes):
    """The screen as short lines the AI can read and point at."""
    seen, out = {}, []
    for n in nodes:
        if n['kind'] == 'scroll':
            continue
        if n['kind'] == 'text':
            out.append(n['label']); continue
        k = (n['kind'], n['label']); seen[k] = seen.get(k, 0) + 1
        s = f"[{n['kind']}] {n['label']}" + (f" #{seen[k]}" if seen[k] > 1 else '')
        if n['kind'] == 'field':
            s += f" = {json.dumps(n['value'], ensure_ascii=False)}"
        if n.get('shows'):
            s += f" (shows: {n['shows']})"
        if 'on' in n:
            s += ' (chosen)' if n['on'] else ' (not chosen)'
        out.append(s + (' (disabled)' if n['off'] else ''))
    return out


def diff(a, b):
    """What a screen lost and gained. Falls back to the whole new screen when most of it changed."""
    gone, new = list(a), []
    for x in b:
        gone.remove(x) if x in gone else new.append(x)
    if len(new) > 0.5 * len(b):
        return 'NEW SCREEN:\n' + '\n'.join(b)
    if not gone and not new:
        return 'NOTHING CHANGED'
    return '\n'.join(['- ' + x for x in gone] + ['+ ' + x for x in new])


ACTION = {'type': 'object', 'additionalProperties': False, 'required': ['do', 'on', 'text'], 'properties': {
    'do': {'type': 'string', 'enum': ['tap', 'type', 'back', 'restart', 'clean', 'next_day', 'scroll']},
    'on': {'type': 'string'}, 'text': {'type': 'string'}}}
ACTIONS = {'type': 'array', 'items': ACTION}


def obj(**p):
    return {'type': 'object', 'additionalProperties': False, 'required': list(p), 'properties': p}


STR = {'type': 'string'}
TURN = obj(judged=STR, bugs={'type': 'array', 'items': obj(title=STR, steps=ACTIONS, expected=STR, actual=STR)},
           questions={'type': 'array', 'items': STR}, checks_to_add={'type': 'array', 'items': STR}, checks_done={'type': 'array', 'items': {'type': 'integer'}},
           app_notes=STR, plan=STR, actions=ACTIONS, finished={'type': 'boolean'})
VERDICT = obj(expected=STR, observed_quote=STR, reason=STR, real_bug={'type': 'boolean'}, severity={'type': 'string', 'enum': ['serious', 'minor']})

RULES = """You test an Android app for functional bugs. You are careful, skeptical and thorough. You see the app as text: plain lines are text on the screen, lines like "[button] Save" are controls.

Each turn you get what your last actions changed ("-" lines left the screen, "+" lines appeared), the controls nobody has used yet, and your open checks. You answer with judged, bugs, questions, checks, plan (one sentence) and the next actions. Be brief: no repetition.

ACTIONS (up to 12 a turn, run in order; they stop early if a control is missing). Use long runs of actions when you know the way: fill a form, save it and reopen it in one turn.
- tap: on = the control's exact label, without the [kind]. For the second control with the same label add " #2".
- type: on = the field's label, text = the new content. It replaces the old content. Use \\n for a new line.
- back: the phone's back button. restart: force the app closed and open it again; saved data must survive. clean: delete all app data and start fresh. next_day: move the phone's clock one day ahead and restart the app. scroll: only if a page is longer than the screen.
Leave on and text empty when not needed.

HOW TO FIND BUGS
1. First visit every screen. Read all text: every promise, rule, limit, unit and number is something to check. Add a check for each one with exact values and the exact result you expect, for example "limit is 60: try 60, then 61".
2. Then test in depth. Work out every number yourself, digit by digit, BEFORE you compare it with the screen: sums, counts, averages, percentages, points, order, winners, dates, streaks. In judged, write your own calculation and then what the screen says. If they differ, that is a bug, even when the app looks tidy. Never talk yourself into the app's number.
3. Use enough data. One item hides ordering, counting, averaging and grouping bugs: use 3 to 5 items with different, unequal values, including ties and values out of order.
4. Try every option of every choice, and check that the option really changes the result and is still set after a restart.
5. Try each input with: empty, only spaces, 0, negative, decimal, very large, the exact limit, one past the limit, a repeated name, a repeated name with other capital letters, special characters.
6. Open every saved thing again after saving it: controls to change, clear or undo often appear only then. For everything that can be made: change it, undo or clear it, delete it, cancel deleting it. Check that the right item changed and nothing else did, and that totals follow.
7. After each kind of change, restart and check that all of it is still there and the same. Restart on each kind of data, not once for the whole app.
8. Check the same fact in all places it appears: list, detail page, summary, exported or shared text.

WHAT IS A BUG
The app contradicts its own text, computes a wrong result, loses or changes data, ignores a choice, accepts what it says it refuses, refuses what it says it accepts, accepts input that makes its own result meaningless or impossible to tell apart (something matched against itself, two entries nobody can tell apart in a table), or crashes. A field that stops taking letters at a limit is normal. The phone may put a capital at the start of a line; that is not the app. Missing features, wording taste and design choices you would have made differently are not bugs. Something you did not see is not a bug: check first.
Report each bug once, as soon as you are sure. steps = the shortest full list of actions from a freshly cleaned app that shows it; code will replay exactly those steps and a second tester will judge what appears, so make the wrong result visible at the end. expected = what must appear and why. actual = the exact text on the screen.
A doubt is not a bug, but never drop it: add a check that settles it. If the app never says what the rule is and its result is unusual, put it in questions: one sentence for the app's owner with the exact values you saw.

CHECKS: checks_to_add are short texts. checks_done are numbers of open checks you have now really carried out and judged.
app_notes: what the next tester must know: every screen and how to reach it, and every rule, limit and promise the app states. Leave it empty when nothing changed; otherwise write the full new notes in under 150 words.
finished: true only when the job of this round is done and its checks are carried out."""

# Each round is a fresh talk with one job, so nothing is forgotten halfway. Code adds a check for every field and choice it has seen.
ROUNDS = [
    ('explore', 12, 'Visit every screen, make 3 different items, enter and save a value inside at least one of them, open that saved value again, and write app_notes. Restart once at the end, not after each step. Do not test odd input yet.'),
    ('inputs', 22, 'Test every field with odd input. One form can test several values in a row without leaving it. Judge each result: accepted, refused, or silently changed.'),
    ('options', 14, 'Test every choice and switch: does it take the tap, does it change the result, is it still set after leaving and after a restart?'),
    ('changes', 18, 'Change, clear, undo and delete saved things, always with at least 3 items present, and check that only the right one changed.'),
    ('numbers', 18, 'Check every number, total, order, average, streak, date and winner the app works out, with 4 or more items and unequal values, including ties. Work each out by hand first. Use next_day if anything depends on dates.'),
    ('leftovers', 14, 'Use every control not used yet, and settle the open checks. Restart after each kind of change and compare everything.')]

JUDGE = """You decide whether a reported app bug is real. You get the claim, and the recorded result of replaying its steps from a clean start. Trust only the recording.
Work out the correct result yourself from the app's own text and the values that were entered. Then compare it with the recording.
real_bug is true only if the recording clearly shows the app contradicting its own text, computing something wrong, losing or changing data, ignoring a choice, or accepting what it should refuse or what makes its own result meaningless. It is false if the steps did not run fully, if the app did what a reasonable person would expect, if it is a missing feature or a matter of taste, or if the recording does not show the problem.
severity: serious = a user gets a wrong result, loses data, cannot use a function, or cannot trust what is shown. minor = real but harmless, such as a very long name being cut.
observed_quote: copy exactly one line from the recording that shows the wrong result."""


class Tester:
    def __init__(self, phone, out):
        self.p, self.out, self.log, self.typed = phone, out, [], set()
        self.seen, self.used, self.checks, self.bugs, self.questions = {}, {}, [], [], []
        self.days, self.notes, self.values = 0, '', {}

    def norm(self, label):
        """Labels that hold typed names or numbers count as one control."""
        for t in sorted(self.typed, key=len, reverse=True):
            label = re.sub(r'(?<!\w)' + re.escape(t) + r'(?!\w)', '…', label)
        return re.sub(r'\d+', '#', label)

    def note(self, nodes):
        for n in nodes:
            if n['kind'] not in ('text', 'scroll') and not n['off']:
                self.seen.setdefault((n['kind'], self.norm(n['label'])), n['label'])

    def untouched(self):
        # Names typed later also fold labels seen earlier.
        used = {(k, self.norm(l)) for k, l in self.used}
        return list({(k, self.norm(l)): f'[{k}] {l}' for (k, _), l in self.seen.items() if (k, self.norm(l)) not in used}.values())

    def find(self, nodes, label, field):
        label = re.sub(r'^\[\w+\]\s*', '', label.strip())
        m = re.match(r'(.*) #(\d+)$', label, re.S)
        want, nth = (m[1], int(m[2])) if m else (label, 1)
        pool = [n for n in nodes if n['kind'] not in ('text', 'scroll') and (n['kind'] == 'field') == field]
        for test in (lambda n: n['label'] == want, lambda n: n['label'].casefold() == want.casefold(), lambda n: n.get('shows') == want):
            hit = [n for n in pool if test(n)]
            if len(hit) >= nth:
                return hit[nth - 1]
        near = [n for n in pool if want and n['label'].startswith(want)]
        return near[0] if len(near) == 1 else None

    def act(self, a, record=True):
        """Do one action. Returns (worked, what happened)."""
        p, do = self.p, a['do']
        before = p.settle(); old = show(before)
        if do in ('tap', 'type'):
            n = self.find(before, a['on'], do == 'type')
            if not n:
                return False, f'NOT DONE: no such {"field" if do == "type" else "control"} on this screen: {a["on"]}'
            if n['off']:
                return False, f'NOT DONE: "{n["label"]}" is disabled'
            if do == 'tap':
                p.tap(n)
            else:
                p.type(n, a['text'])
                words = {w.strip() for w in re.split(r'[\n,]', a['text']) + [a['text']]}
                self.typed |= {w for w in words if len(w) < 80 and re.search(r'[^\W\d]', w)}
            if record:
                if do == 'type':
                    self.values.setdefault(self.norm(n['label']), []).append(a['text'][:80])
                self.used[(n['kind'], n['label'])] = self.used.get((n['kind'], n['label']), 0) + 1
        elif do == 'back':
            p.back()
        elif do == 'restart':
            p.restart()
        elif do == 'clean':
            if self.days:
                self.clock(-self.days)
            p.reset()
        elif do == 'next_day':
            self.clock(1); p.restart()
        elif do == 'scroll':
            sh('input swipe 540 4500 540 1500 400')
        time.sleep(0.3)
        after, extra = p.settle(), ''
        where = p.front()
        if where and where != p.pkg:
            extra = '(This left the app. It was opened again.)\n' if 'launcher' in where else f'(This opened another app or a system sheet: {where}. It was closed again.)\n'
            for _ in range(3):
                p.back(); time.sleep(0.8)
                if p.front() == p.pkg:
                    break
            else:
                p.open()
            after = p.settle()
        if p.pkg in sh('logcat -d -b crash'):
            extra += 'THE APP CRASHED.\n'; sh('logcat -b crash -c'); p.open(); after = p.settle()
        if record:
            self.note(after)
        return True, extra + (diff(old, show(after)) if do != 'clean' else 'FRESH APP:\n' + '\n'.join(show(after)))

    def clock(self, days):
        now = int(sh('date +%s').strip())
        sh('settings put global auto_time 0')
        sh(f'cmd alarm set-time {(now + days * 86400) * 1000}')
        got = int(sh('date +%s').strip())
        if abs(got - now - days * 86400) > 60:
            raise RuntimeError('clock did not move')
        self.days += days

    def do(self, actions, record=True, limit=12):
        lines, whole = [], True
        for a in actions[:limit]:
            say = a['do'] + (f' "{a["on"]}"' if a['on'] else '') + (f' {json.dumps(a["text"], ensure_ascii=False)}' if a['do'] == 'type' else '')
            try:
                worked, what = self.act(a, record)
            except Exception as e:
                worked, what = False, f'NOT DONE: {type(e).__name__}: {e}'
            lines.append(f'> {say}\n{what}')
            if record:
                self.log.append({'action': a, 'worked': worked, 'result': what})
            if not worked:
                whole = False; lines.append('(The remaining actions were skipped.)'); break
        return whole, '\n'.join(lines)

    def prove(self, b):
        """Replay a claim from a clean start, then let a second look decide. Returns the proof."""
        steps = [a for a in b['steps'] if a['do'] != 'clean'][:40]
        _, first = self.do([{'do': 'clean', 'on': '', 'text': ''}], record=False)
        whole, rec = self.do(steps, record=False, limit=40)
        end = show(self.p.settle())
        text = f'{first}\n{rec}\n\nSCREEN AT THE END:\n' + '\n'.join(end)
        proof = {**b, 'ran_fully': whole, 'recording': text, 'real_bug': False}
        if whole:
            v, _ = ask(JUDGE, [{'role': 'user', 'content': f'CLAIM: {b["title"]}\nEXPECTED: {b["expected"]}\nACTUAL: {b["actual"]}\n\nRECORDING:\n{text[:60000]}'}], VERDICT, 'high')
            quote = v['observed_quote'].strip().lstrip('+- ').strip()
            proof.update(judge=v, real_bug=v['real_bug'] and bool(quote) and quote in text)
        return proof

    def auto(self, name):
        """Checks written by code, so no field or choice can be forgotten."""
        kinds = {(k, self.norm(l)): l for (k, _), l in self.seen.items()}
        if name == 'inputs':
            return [f'Field "{l}": try empty, only spaces, 0, a negative, a decimal, a very large number or a very long text, the stated limit and one past it, special characters' + (', and a repeated entry, also with other capital letters' if not re.fullmatch('[…#]+', self.norm(l)) else '') for (k, _), l in kinds.items() if k == 'field']
        if name == 'options':
            return [f'{k} "{l}": tap it, see that it is chosen, see that the result follows it, see that it is kept' for (k, _), l in kinds.items() if k in ('choice', 'checkbox', 'switch')]
        if name == 'changes':
            return ['Open a saved item again and change it: the new values show everywhere', 'Open a saved item again and clear or undo its value: it is really empty again, totals follow', 'With 3 items: delete the middle one; the other two are untouched', 'Start to delete, then cancel: nothing is lost']
        return []

    def tried(self, check):
        m = re.match(r'Field "(.*?)": try', check, re.S)
        return ' (really tried so far: ' + json.dumps([v[:25] for v in self.values.get(self.norm(m[1]), [])][-14:], ensure_ascii=False) + ')' if m else ''

    def run(self):
        start = time.time()
        for name, turns, job in ROUNDS:
            if not ONLY or name in ONLY:
                self.round(name, turns, job, start)

    def round(self, name, turns, job, start):
        self.checks += [{'text': c, 'done': 0, 'round': name} for c in self.auto(name)]
        _, first = self.do([{'do': 'clean', 'on': '', 'text': ''}])
        ok = [b['title'] for b in self.bugs if b['real_bug']]
        content = f'THIS ROUND: {job}\n\nNOTES FROM EARLIER ROUNDS: {self.notes or "none"}\nBUGS ALREADY CONFIRMED, do not report again: {"; ".join(ok) or "none"}\nQUESTIONS ALREADY ASKED: {"; ".join(self.questions) or "none"}\n\n{first}'
        msgs = []
        for turn in range(turns):
            mine = [(i, c) for i, c in enumerate(self.checks) if not c['done'] and (c['round'] == name or name == 'leftovers')]
            left = self.untouched()
            state = f'\n\nNOT USED YET ({len(left)}): ' + ('; '.join(left[:40]) or 'none') + f'\nOPEN CHECKS ({len(mine)}):\n' + '\n'.join(f'{i}. {c["text"]}{self.tried(c["text"])}' for i, c in mine[:40]) + f'\nTurn {turn + 1} of {turns} in this round.'
            # Keep the talk append-only so it stays cached. Only the newest message carries the cache mark.
            for m in msgs:
                if m['role'] == 'user':
                    m['content'][0].pop('cache_control', None)
            msgs.append({'role': 'user', 'content': [{'type': 'text', 'text': content + state, 'cache_control': {'type': 'ephemeral'}}]})
            got, raw = ask(RULES, msgs, TURN)
            msgs.append({'role': 'assistant', 'content': raw})
            self.log.append({'round': name, 'turn': turn + 1, **{k: got[k] for k in ('judged', 'plan', 'checks_to_add', 'checks_done', 'finished')}})
            for i in got['checks_done']:
                if 0 <= i < len(self.checks):
                    self.checks[i]['done'] = f'{name} {turn + 1}'
            self.checks += [{'text': c, 'done': 0, 'round': name} for c in got['checks_to_add']]
            self.questions += got['questions']
            self.notes = got['app_notes'].strip() or self.notes
            parts, open_now = [], [c for c in self.checks if not c['done'] and (c['round'] == name or name == 'leftovers')]
            for b in got['bugs']:
                proof = self.prove(b); self.bugs.append(proof); self.log.append({'bug': proof})
                why = proof.get('judge', {}).get('reason') or 'a step could not be done:\n' + proof['recording'][-1200:]
                parts.append(f'BUG REPORT "{b["title"]}": ' + ('CONFIRMED by replay. Do not report it again; look for other bugs.' if proof['real_bug'] else 'NOT CONFIRMED. ' + why))
            if got['bugs']:
                self.do([{'do': 'clean', 'on': '', 'text': ''}])
                parts.append('The app was cleaned after the replay and your actions were not run. FRESH APP:\n' + '\n'.join(show(self.p.settle())))
            elif got['finished'] and not open_now and not (left and name == 'leftovers'):
                break
            else:
                if got['finished']:
                    parts.append('Not finished: there are open checks' + (' or unused controls.' if name == 'leftovers' else '.'))
                if got['actions']:
                    parts.append(self.do(got['actions'])[1])
                    now = show(self.p.settle())
                    if len(got['actions']) > 1 and len(now) <= 60:
                        parts.append('WHOLE SCREEN NOW:\n' + '\n'.join(now))
                else:
                    parts.append('No actions given.')
            content = '\n\n'.join(parts)
            self.save()
            print(f'{name} {turn + 1}: {len(self.seen)} controls seen, {len(self.untouched())} unused, {len(self.bugs)} claims, {sum(b["real_bug"] for b in self.bugs)} confirmed', flush=True)
            if time.time() - start > MINUTES * 60 or sum(len(json.dumps(m)) for m in msgs) > 250000:
                break

    def save(self):
        report = {'bugs': [{k: b[k] for k in ('title', 'steps', 'expected', 'actual', 'judge')} for b in self.bugs if b['real_bug']],
                  'not_confirmed': [b['title'] for b in self.bugs if not b['real_bug']],
                  'questions': self.questions, 'values_tried': self.values, 'app_notes': self.notes, 'controls_used': sorted(f'{k}: {l} ({n})' for (k, l), n in self.used.items()), 'controls_not_used': self.untouched(),
                  'checks': self.checks, 'spent': spent, 'usd': round((spent['in'] * .1 + spent['written'] * .125 + spent['cached'] * .01 + spent['out'] * .5) / 1e6, 4)}
        json.dump(report, open(f'{self.out}/report.json', 'w'), indent=1, ensure_ascii=False)
        json.dump(self.log, open(f'{self.out}/log.json', 'w'), indent=1, ensure_ascii=False)
        return report


if __name__ == '__main__':
    name, pkg, out = sys.argv[1:]
    sh('logcat -b crash -c')
    t = Tester(Phone(pkg), out)
    why = 'finished'
    try:
        t.run()
    except Stop as e:
        why = 'stopped'; open(f'{out}/stop.txt', 'w').write(str(e))
    except Exception:
        why = 'failed'; open(f'{out}/stop.txt', 'w').write(traceback.format_exc())
    t.p.shot(f'{out}/last.png')
    r = t.save()
    print(f'{why}: {len(r["bugs"])} confirmed, {len(r["not_confirmed"])} not confirmed, {spent["calls"]} calls, ${r["usd"]}')
    sys.exit(why == 'failed')
