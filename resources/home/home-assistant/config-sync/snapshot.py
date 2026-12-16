#!/usr/bin/env python3
"""Copy the non-secret parts of a Home Assistant config into OUT. Allowlist only."""
import glob, json, os, re, shutil, sys
src, out = sys.argv[1], sys.argv[2]
FILES = ['configuration.yaml', 'automations.yaml', 'scripts.yaml', 'scenes.yaml',
         'integrations/*.yaml', 'blueprints/**/*.yaml', 'themes/**/*.yaml']
EXCLUDE = {'integrations/google_assistant.yaml'}  # holds a device PIN
STORAGE = ['lovelace.lovelace', 'lovelace.map', 'lovelace_dashboards', 'lovelace_resources',
           'core.area_registry', 'core.floor_registry', 'core.label_registry',
           'core.category_registry', 'core.entity_registry']
VOLATILE = {'modified_at', 'created_at', 'deleted_entities', 'suggested_object_id'}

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
        result[f'storage/{name}.json'] = json.dumps(clean(json.load(open(p))['data']), indent=2, ensure_ascii=False) + '\n'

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

# Replace previous snapshot so deletions are tracked.
for d in ('integrations', 'blueprints', 'themes', 'storage'):
    shutil.rmtree(os.path.join(out, d), ignore_errors=True)
for rel, text in result.items():
    dst = os.path.join(out, rel)
    os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
    open(dst, 'w', encoding='utf-8').write(text)
print(len(result), 'files')
