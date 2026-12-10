"""Fetch each employer's public site icon once into site/logos/ (run manually; the scheduled scan never fetches logos).

Logos are served from this site so viewers' browsers never contact third parties.
"""
import json
import re
import struct
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'site/logos'
PNG = b'\x89PNG\r\n\x1a\n'


def key(company):
    return re.sub(r'[^a-z0-9]+', '-', company.lower()).strip('-')


AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'


def fetch(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept': '*/*'}), timeout=20) as response:
            return response.read(2_000_000)
    except Exception:
        return None


def declared_icons(domain):
    """Icon URLs the employer's own homepage declares, largest first. SVG is skipped (sips cannot rasterise it)."""
    page = fetch(f'https://{domain}/') or fetch(f'https://www.{domain}/') or b''
    found = []
    for tag in re.findall(r'<link\b[^>]*>', page.decode('utf-8', 'ignore'), re.I):
        rel = re.search(r'rel=["\']?([^"\'>]+)', tag, re.I)
        href = re.search(r'href=["\']?([^"\'\s>]+)', tag, re.I)
        if not rel or not href or 'icon' not in rel.group(1).lower() or '.svg' in href.group(1).lower():
            continue
        declared = re.search(r'sizes=["\']?(\d+)', tag, re.I)
        found.append((int(declared.group(1)) if declared else (120 if 'apple' in rel.group(1).lower() else 16), urllib.parse.urljoin(f'https://{domain}/', href.group(1).replace('&amp;', '&'))))
    return [url for _, url in sorted(found, reverse=True)]


def ink(path):
    """Share of the image that would show on a white disc: rejects blank, white-on-transparent and speck-sized marks."""
    with tempfile.NamedTemporaryFile(suffix='.bmp') as bitmap:
        subprocess.run(['sips', '-s', 'format', 'bmp', str(path), '--out', bitmap.name], capture_output=True)
        blob = Path(bitmap.name).read_bytes()
    if blob[:2] != b'BM':
        return 0
    offset, width, height, depth = struct.unpack_from('<I', blob, 10)[0], *struct.unpack_from('<iiHH', blob, 18)[:2], struct.unpack_from('<H', blob, 28)[0]
    step = depth // 8
    if step < 3 or not width or not height:
        return 0
    stride = (width * step + 3) // 4 * 4
    marked = 0
    for row in range(abs(height)):
        base = offset + row * stride
        for column in range(width):
            pixel = blob[base + column * step:base + column * step + step]
            alpha = pixel[3] / 255 if step == 4 else 1
            if any(channel * alpha + 255 * (1 - alpha) < 232 for channel in pixel[:3]):
                marked += 1
    return marked / (width * abs(height))


BOARD_PAGES = {'ashby': 'https://jobs.ashbyhq.com/{slug}', 'lever': 'https://jobs.lever.co/{slug}', 'greenhouse': 'https://job-boards.greenhouse.io/{slug}'}
BOARD_LOGO = re.compile(r'"logoSquareImageUrl":"([^"]+)"|<img[^>]+src="(https://lever-client-logos[^"]+)"|<img[^>]+src="(https://[^"]*greenhouse[^"]*/logos/[^"]+)"', re.I)


def board_page(board):
    page = BOARD_PAGES.get((board or {}).get('kind'))
    return (fetch(page.format(slug=board['slug'])) or b'').decode('utf-8', 'ignore') if page else ''


def board_logo(page):
    """The logo the employer uploaded to its own careers board; a wordmark when there is no square mark."""
    match = BOARD_LOGO.search(page) or re.search(r'"logoWordmarkImageUrl":"([^"]+)"', page)
    return next(url for url in match.groups() if url).replace('&amp;', '&') if match else None


def board_site(page):
    match = re.search(r'"publicWebsite":"https?://(?:www\.)?([^"/]+)', page)
    return match.group(1) if match else None


def candidates(domain, board):
    page = board_page(board)
    domain = domain or board_site(page)
    if domain:
        yield f'https://{domain}/apple-touch-icon.png', 48
        for url in declared_icons(domain)[:4]:
            yield url, 32
    logo = board_logo(page)
    if logo:
        yield logo, 32
    if domain:
        yield f'https://www.google.com/s2/favicons?domain={domain}&sz=128', 32
        yield f'https://icons.duckduckgo.com/ip3/{domain}.ico', 32
        yield f'https://{domain}/favicon.ico', 32


def size(path):
    out = subprocess.run(['sips', '-g', 'pixelWidth', '-g', 'pixelHeight', str(path)], capture_output=True, text=True).stdout
    numbers = [int(n) for n in re.findall(r'pixel(?:Width|Height): (\d+)', out)]
    return min(numbers) if len(numbers) == 2 else 0


def main():
    refresh = '--refresh' in sys.argv
    domains = json.loads((ROOT / 'config/logos.json').read_text())['domains']
    boards = {board['company']: board for board in json.loads((ROOT / 'config/sources.json').read_text())['boards']}
    OUT.mkdir(parents=True, exist_ok=True)
    found = {}
    for company in sorted(set(domains) | set(boards)):
        domain = domains.get(company)
        target = OUT / f'{key(company)}.png'
        if target.exists() and target.read_bytes()[:8] == PNG and not refresh:
            found[company] = target.name
            continue
        for url, minimum in candidates(domain, boards.get(company)):
            blob = fetch(url)
            if not blob:
                continue
            with tempfile.NamedTemporaryFile(suffix='.img') as raw:
                raw.write(blob)
                raw.flush()
                if size(raw.name) < minimum:
                    continue
                subprocess.run(['sips', '-s', 'format', 'png', '-Z', '96', raw.name, '--out', str(target)], capture_output=True)
            if target.exists() and target.read_bytes()[:8] == PNG and ink(target) >= 0.04:
                found[company] = target.name
                break
            target.unlink(missing_ok=True)
        print(f'{company:22} {found.get(company, "monogram")}')
    for stale in OUT.glob('*.png'):
        if stale.name not in found.values():
            stale.unlink()
    (OUT / 'index.json').write_text(json.dumps(found, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    main()
