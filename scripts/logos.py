"""Fetch each employer's public site icon once into site/logos/ (run manually; the scheduled scan never fetches logos).

Logos are served from this site so viewers' browsers never contact third parties.
"""
import json
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'site/logos'
PNG = b'\x89PNG\r\n\x1a\n'


def key(company):
    return re.sub(r'[^a-z0-9]+', '-', company.lower()).strip('-')


def fetch(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'mr.x-logo-fetch'}), timeout=20) as response:
            return response.read(2_000_000)
    except Exception:
        return None


def size(path):
    out = subprocess.run(['sips', '-g', 'pixelWidth', '-g', 'pixelHeight', str(path)], capture_output=True, text=True).stdout
    numbers = [int(n) for n in re.findall(r'pixel(?:Width|Height): (\d+)', out)]
    return min(numbers) if len(numbers) == 2 else 0


def main():
    domains = json.loads((ROOT / 'config/logos.json').read_text())['domains']
    OUT.mkdir(parents=True, exist_ok=True)
    found = {}
    for company, domain in sorted(domains.items()):
        target = OUT / f'{key(company)}.png'
        for url in (f'https://{domain}/apple-touch-icon.png', f'https://www.google.com/s2/favicons?domain={domain}&sz=128'):
            blob = fetch(url)
            if not blob:
                continue
            with tempfile.NamedTemporaryFile(suffix='.img') as raw:
                raw.write(blob)
                raw.flush()
                if size(raw.name) < 48:
                    continue
                subprocess.run(['sips', '-s', 'format', 'png', '-Z', '96', raw.name, '--out', str(target)], capture_output=True)
            if target.exists() and target.read_bytes()[:8] == PNG:
                found[company] = target.name
                break
        print(f'{company:22} {found.get(company, "monogram")}')
    (OUT / 'index.json').write_text(json.dumps(found, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    main()
