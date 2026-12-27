"""Scripted checks of a known fix. Usage: python checks.py NAME PKG OUTDIR. Prints numbers only: this log is public."""
import json, sys, traceback
from phone import Phone, sh

name, pkg, out = sys.argv[1:]
p, results = Phone(pkg), []


def find(label, kind=None, start=False):
    hit = [n for n in p.settle() if (n['label'].startswith(label) if start else n['label'] == label) and (kind is None or n['kind'] == kind)]
    assert hit, f'not on screen: {label}'
    return hit[0]


def tap(label, **k): p.tap(find(label, **k))
def put(label, text): p.type(find(label, 'field'), text)
def value(label): return find(label, 'field')['value']
def sees(text): return any(text in n['label'] or text in n.get('shows', '') for n in p.settle())


def ok(what, passed):
    results.append({'check': what, 'pass': bool(passed)})
    if not passed:
        results[-1]['screen'] = [n['label'] + '|' + n.get('value', '') for n in p.read()]


def streakwren():
    N, T = 'Name, for example Read 10 pages', 'Times a day, for example 8 for glasses of water'
    empty, times = 'Give the habit a name.', 'Times a day must be a whole number'
    tap('Add a habit'); tap('Add habit')
    ok('empty name is refused', sees(empty))
    put(N, 'Read')
    ok('name error clears while typing', not sees(empty))
    put(N, 'a' * 80)
    ok('name stops at 60', value(N) == 'a' * 60)
    put(N, 'Read 10 pages'); put(T, '0'); tap('Add habit')
    ok('0 times a day is refused', sees(times))
    put(T, '2')
    ok('times error clears while typing', not sees(times))
    tap('Add habit')
    ok('habit is added', sees('Open Read 10 pages'))
    tap('Read 10 pages, 0 of 2 today', start=True)
    ok('one tap counts one', sees('Read 10 pages, 1 of 2 today'))
    p.restart()
    ok('habit and count kept after restart', sees('Read 10 pages, 1 of 2 today'))


def courtfinch():
    L, two, draw = 'Teams or players, one per line', 'Add at least 2 names.', 'Count extra time or the tie-break in the score, for example 3 and 2.'
    tap('New tournament'); put(L, 'Ann'); tap('Make the games')
    ok('one name is refused', sees(two))
    put(L, 'Ann\nBob')
    ok('names error clears while typing', not sees(two))
    put('Name', 'b' * 80)
    ok('name stops at 60', value('Name') == 'b' * 60)
    put('Name', 'Cup'); tap('Make the games')
    ok('tournament is made', sees('0 of 1 games played'))
    tap('Ann against Bob', start=True); put('Ann', '2'); put('Bob', '2'); tap('Save score')
    ok('draw is refused with the new message', sees(draw))
    put('Ann', '3')
    ok('draw error clears while typing', not sees(draw))
    tap('Save score')
    ok('winner is shown', sees('Winner: Ann'))
    p.restart()
    ok('winner kept after restart', sees('Winner: Ann'))


sh('logcat -b all -c')
try:
    p.reset(); globals()[name]()
except Exception:
    results.append({'check': 'script finished', 'pass': False, 'why': traceback.format_exc(), 'screen': [n['label'] for n in p.read()]})
p.shot(f'{out}/tall.png')
sh('wm size reset'); p.restart(); p.shot(f'{out}/normal.png')
crash = sh('logcat -d -b crash')
results.append({'check': 'no crash', 'pass': pkg not in crash})
json.dump(results, open(f'{out}/checks.json', 'w'), indent=1)
bad = sum(not r['pass'] for r in results)
print(f'{len(results) - bad} of {len(results)} checks passed')
sys.exit(bool(bad))
