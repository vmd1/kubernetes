#!/usr/bin/env python3
"""Copy the non-secret parts of a Home Assistant config into OUT. Allowlist only, personal details redacted."""
import glob, json, os, re, shutil, sys
src, out = sys.argv[1], sys.argv[2]
FILES = ['configuration.yaml', 'integrations/*.yaml']
# sign-in settings, and SSH commands for network kit
EXCLUDE = {'integrations/auth_oidc.yaml', 'integrations/shell_command.yaml'}
STORAGE = ['lovelace.lovelace', 'lovelace.map', 'lovelace_dashboards', 'lovelace_resources']
VOLATILE = {'modified_at', 'created_at', 'deleted_entities', 'suggested_object_id'}
EXTRA_NAMES = '.snapshot-redact'  # in the config folder, one name per line; never synced
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
# entity ids spell an address as name_gmail_com
EMAIL_SLUG = re.compile(r'[A-Za-z0-9]+_(?:gmail|hotmail|yahoo|outlook|icloud|live)_com')
# and private addresses as camera.192_168_1_2
IP_SLUG = re.compile(r'(?<!\d)(?:10|100|172|192)(?:_\d{1,3}){3}(?!\d)')
MAC = re.compile(r'(?<![0-9A-Fa-f])[0-9A-Fa-f]{2}([:_-])(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Fa-f])')
IPV4 = re.compile(r'(?<![\d.])(?!127\.0\.0\.1|0\.0\.0\.0)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.]*\d)')


def names(src):
    """Words from Home Assistant's people, plus the extra list. Order gives stable placeholders."""
    found = []
    p = os.path.join(src, '.storage', 'person')
    if os.path.exists(p):
        found += [w for i in json.load(open(p))['data']['items'] for w in i['name'].split()]
    p = os.path.join(src, EXTRA_NAMES)
    if os.path.exists(p):
        found += open(p).read().split()
    return list(dict.fromkeys(n.lower() for n in found if len(n) >= 3))


DOMAINS = re.compile(r'(?i)(?:[a-z0-9-]+\.)*(?:vmd1\.dev|kmnet\.uk)(?![a-z0-9-])')
# areas that do not describe the house
NOT_ROOMS = {'home', 'world', 'devices', 'unifi', 'unused', 'raspberry pi'}
ROOM_WORDS = ['master[ _-]?bed', 'bedroom', 'living(?:[ _-]?room)?', 'family[ _-]?room', 'guest(?:[ _-]?room)?', 'kitchen', 'dining',
              'hallway', 'garden', 'attic', 'front[ _-]?door']
# ids in these domains name a particular phone, person's place or camera
PRIVATE_IDS = re.compile(r'(?<![a-z0-9_])(device_tracker|notify|zone|camera)\.(?!(?:home|yaml|json)(?![a-z0-9_]))([a-z0-9_]+)')
# phone, tablet, TV, car and appliance models, and belongings
DEVICES = re.compile(r'(?i)(?:google[ _])?pixel(?:[ _]?watch)?[ _]?(?:\d+a?)?|(?:samsung[ _])?(?:galaxy[ _]?)?s\d\d[ _]fe|'
                     r'sm[-_][a-z]\d{3}[a-z]?|(?<![a-z])a52s|redmi[ _]?(?:pad)?|iphone|ipad|galaxy|samsung|sony[ _]kdl[ _][a-z0-9]+|'
                     r'bravia|wiserheat[0-9a-f]{6}|tvbde[0-9a-f]+|a1[ _][0-9a-f]{10,}|u7[ _]pro|renault|bmw|rogue[ _]one')
BELONGINGS = re.compile(r"(?i)(person\d(?:'s|_s_|s_| ))(work|school|bag|keys)|car[ _]keys")
# serial numbers and Home Assistant device ids: long runs of hex with both letters and digits
SERIAL = re.compile(r'(?<![0-9a-zA-Z])(?=[0-9a-fA-F]*\d)(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{10,}(?![0-9a-zA-Z])')


def rooms(src):
    """Area names with a pattern for each spelling: "Living Room", living_room, livingroom."""
    p = os.path.join(src, '.storage', 'core.area_registry')
    if not os.path.exists(p):
        return []
    return [a['name'] for a in json.load(open(p))['data']['areas'] if a['name'].lower() not in NOT_ROOMS]


def redact_places(text, areas, people, seen):
    for n, area in sorted(enumerate(areas, 1), key=lambda x: -len(x[1])):
        words = re.findall(r'[a-z0-9]+', redact(area, people).lower())
        text = re.sub(r"(?i)" + r"(?:'|_)?[ _-]?".join(words), f'room{n}', text)
    for word in ROOM_WORDS:
        text = re.sub('(?i)' + word, 'room', text)
    text = PRIVATE_IDS.sub(lambda m: f'{m[1]}.{m[1]}{seen.setdefault(m[0], len(seen) + 1)}', text)
    text = BELONGINGS.sub(lambda m: (m[1] or '') + 'item', text)
    text = DEVICES.sub('device', text)
    return SERIAL.sub('serial', text)


def redact(text, people):
    text = DOMAINS.sub('example.com', text)
    text = EMAIL.sub('redacted@example.com', text)
    text = EMAIL_SLUG.sub('redacted_example_com', text)
    text = IP_SLUG.sub('0_0_0_0', text)
    text = MAC.sub(lambda m: m[1].join(['00'] * 6), text)
    text = IPV4.sub('XXX.XXX.XXX.XXX', text)
    for n, name in enumerate(people, 1):
        # long names are replaced even inside words ("adminsbedtemp"); short ones only as whole
        # words, also before a possessive "s", so "modi" leaves "modified" alone
        pattern = re.escape(name) if len(name) >= 5 else rf'(?<![a-z]){re.escape(name)}(?=s?(?![a-z]))'
        text = re.sub(pattern, f'person{n}', text, flags=re.IGNORECASE)
    return text

def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items() if k not in VOLATILE}
    if isinstance(o, list):
        return [clean(v) for v in o]
    return o

result = {}
for pattern in FILES:
    for p in glob.glob(os.path.join(src, pattern), recursive=True):
        rel = os.path.relpath(p, src)
        if rel not in EXCLUDE and not os.path.basename(rel).startswith('._'):
            result[rel] = open(p, encoding='utf-8').read()
for name in STORAGE:
    p = os.path.join(src, '.storage', name)
    if os.path.exists(p):
        data = clean(json.load(open(p))['data'])
        result[f'storage/{name}.json'] = json.dumps(data, indent=2, ensure_ascii=False) + '\n'

# Refuse to write anything if a secret shows up in an allowed file.
known = []
sp = os.path.join(src, 'secrets.yaml')
if os.path.exists(sp):
    for line in open(sp):
        if ':' in line and not line.lstrip().startswith('#'):
            v = line.split(':', 1)[1].strip().strip('"\'')
            if len(v) >= 8:
                known.append(v)
PATTERNS = [r'eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}', r'-----BEGIN [A-Z ]*PRIVATE KEY',
            r'gh[pousr]_[A-Za-z0-9]{20,}', r'tskey-[a-z]+-\w+', r'AIza[0-9A-Za-z_-]{30,}',
            r'(?im)^\s*[\w-]*(password|passwd|token|api_key|apikey|client_secret|secure_devices_pin)\s*:\s*(?!\s*!secret)[\'"]?[^\s\'"#{\[]{4,}']
bad = [rel for rel, text in result.items()
       if any(k in text for k in known) or any(re.search(x, text) for x in PATTERNS)]
if bad:
    sys.exit('possible secret, nothing written: ' + ', '.join(bad))

people, areas, seen = names(src), rooms(src), {}


def scrub(text):
    return redact_places(redact(text, people), areas, people, seen)


result = {scrub(rel): scrub(text) for rel, text in sorted(result.items())}

# Replace previous snapshot so deletions are tracked.
for d in ('integrations', 'blueprints', 'themes', 'storage'):
    shutil.rmtree(os.path.join(out, d), ignore_errors=True)
for f in ('automations.yaml', 'scripts.yaml', 'scenes.yaml'):
    if os.path.exists(os.path.join(out, f)):
        os.remove(os.path.join(out, f))
for rel, text in result.items():
    dst = os.path.join(out, rel)
    os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
    open(dst, 'w', encoding='utf-8').write(text)
print(len(result), 'files')
