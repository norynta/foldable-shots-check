"""Drives one Android app with plain code: read the screen, tap, type, restart. No AI in here.

The display is made very tall, so one read normally shows a whole page without scrolling."""
import re, shlex, subprocess, time
import xml.etree.ElementTree as ET


def adb(*a, timeout=60):
    return subprocess.run(['adb', *a], capture_output=True, text=True, timeout=timeout).stdout


def sh(cmd, timeout=60):
    return adb('shell', cmd, timeout=timeout)


class Phone:
    def __init__(self, pkg, tall=True):
        import uiautomator2 as u2
        self.pkg = pkg
        if tall:
            sh('wm size 1080x6000')
        # No on-screen keyboard: typing arrives as real key events and nothing gets covered.
        for i in sh('ime list -s').split():
            sh('ime disable ' + i)
        self.d = u2.connect()

    def reset(self):
        sh('pm clear ' + self.pkg)
        self.open()

    def open(self):
        sh(f'monkey -p {self.pkg} -c android.intent.category.LAUNCHER 1')
        end = time.time() + 40
        while time.time() < end and not [n for n in self.read() if n['kind'] != 'text'] :
            time.sleep(0.5)
        self.settle()

    def restart(self):
        """Force the app closed, prove it is gone, open it again."""
        sh('am force-stop ' + self.pkg)
        time.sleep(1)
        assert not sh('pidof ' + self.pkg).strip(), 'app did not stop'
        self.open()

    def front(self):
        m = re.search(r'(?:topResumedActivity|ResumedActivity).*? ([\w.]+)/', sh('dumpsys activity activities'))
        return m[1] if m else ''

    def read(self):
        for i in range(4):
            try:
                xml = self.d.dump_hierarchy(compressed=False)
                break
            except Exception:
                if i == 3:
                    raise
                time.sleep(1)
        out = []

        def words(n):
            own = n.get('content-desc') or n.get('text') or ''
            return [own] if own else [w for c in n for w in words(c)]

        def walk(n):
            if n.get('package') not in (None, '', self.pkg):
                return
            cls, a = (n.get('class') or '').split('.')[-1], n.attrib
            if a.get('bounds'):
                x1, y1, x2, y2 = map(int, re.findall(r'-?\d+', a['bounds']))
                box = {'box': (x1, y1, x2, y2), 'off': a.get('enabled') == 'false'}
                if x2 > x1 and y2 > y1:
                    if cls == 'EditText':
                        label, value = a.get('content-desc') or a.get('hint') or '', a.get('text') or ''
                        out.append({'kind': 'field', 'label': label, 'value': '' if value == a.get('hint') and value else value, **box})
                        return
                    if a.get('clickable') == 'true' or cls in ('Button', 'RadioButton', 'CheckBox', 'Switch'):
                        kind = {'RadioButton': 'choice', 'CheckBox': 'checkbox', 'Switch': 'switch'}.get(cls, 'button')
                        node = {'kind': kind, 'label': ' '.join(words(n)), **box}
                        if kind != 'button' or a.get('checkable') == 'true':
                            node['on'] = a.get('checked') == 'true'
                        if a.get('selected') == 'true':
                            node['on'] = True
                        inner = ' '.join(w for c in n for w in words(c))
                        if a.get('content-desc') and inner and inner != node['label']:
                            node['shows'] = inner
                        out.append(node)
                        return
                    own = a.get('text') or a.get('content-desc')
                    if own:
                        out.append({'kind': 'text', 'label': own, **box})
                        if a.get('content-desc'):
                            return
                    if a.get('scrollable') == 'true':
                        out.append({'kind': 'scroll', 'label': '', **box})
            for c in n:
                walk(c)
        walk(ET.fromstring(xml))
        return out

    def settle(self, most=6):
        """Wait until two reads in a row are the same, then return that screen."""
        end, last = time.time() + most, None
        while time.time() < end:
            now = self.read()
            if now == last:
                return now
            last = now
            time.sleep(0.25)
        return last or self.read()

    def tap(self, node):
        x1, y1, x2, y2 = node['box']
        sh(f'input tap {(x1 + x2) // 2} {(y1 + y2) // 2}')

    def type(self, node, text):
        """Replace what the field holds, with real key presses."""
        x1, y1, x2, y2 = node['box']
        sh(f'input tap {x2 - 30} {(y1 + y2) // 2}')
        time.sleep(0.3)
        for _ in range(3):  # a long text takes a moment to clear; typing too early loses letters
            now = [n for n in self.settle() if n['kind'] == 'field' and n['label'] == node['label'] and n['box'][:2] == node['box'][:2]]
            if not now or not now[0]['value']:
                break
            sh('input keycombination 113 29 && input keyevent 67')
            time.sleep(0.4)
        for i, line in enumerate(text.split('\n')):
            if i:
                sh('input keyevent 66')
            if line:
                sh('input text ' + shlex.quote(line.replace('%', '\\%').replace(' ', '%s')))
        time.sleep(0.2)

    def back(self):
        sh('input keyevent 4')

    def shot(self, path):
        with open(path, 'wb') as f:
            subprocess.run(['adb', 'exec-out', 'screencap', '-p'], stdout=f, timeout=60)
