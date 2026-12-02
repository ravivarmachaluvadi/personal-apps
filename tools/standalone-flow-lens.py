"""Write Flow Lens as one self-contained HTML file, with nothing of this site in it.

  python -I tools/standalone-flow-lens.py <output.html>

The file is site/flow-lens.html with three changes: Mermaid (docs/vendor) is written into it with its licence, its
icon is the Flow Lens mark as a data URI instead of the site's icon file, and the Google Fonts links are gone (the
page falls back to the system's fonts). So it makes no network request, needs no file beside it, and has no strip
and no link back to this site: copy it anywhere and open it. It is built from site/, never from docs/, because the
build adds the strip to docs/. Run it again after changing Flow Lens; check-flow-lens.py --only=standalone checks it.
"""
import os
import re
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'site', 'flow-lens.html')
VENDOR = os.path.join(ROOT, 'docs', 'vendor', 'mermaid@11.15.0')


def once(pattern, repl, text, what):
    out, n = re.subn(pattern, lambda m: repl, text)
    if n != 1:
        sys.exit('standalone-flow-lens: expected one %s in site/flow-lens.html, found %d' % (what, n))
    return out


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    out = os.path.abspath(sys.argv[1])
    page = open(SRC, encoding='utf-8').read()
    lib = open(os.path.join(VENDOR, 'mermaid.min.js'), encoding='utf-8').read()
    lic = open(os.path.join(VENDOR, 'LICENSE.txt'), encoding='utf-8').read().strip()

    # inside <script>, '<script' or '</script' in the code would end or confuse the element; Mermaid 11.15.0 has neither
    if re.search(r'</?script', lib, re.I):
        sys.exit('standalone-flow-lens: mermaid.min.js contains a <script sequence and cannot be written inline as is')
    if '*/' in lic:
        sys.exit('standalone-flow-lens: the licence text would end its comment')

    mark = re.search(r'<div class="brand">(<svg[\s\S]*?</svg>)', page)
    if not mark:
        sys.exit('standalone-flow-lens: no brand mark in site/flow-lens.html')
    icon = mark.group(1).replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1).replace(' aria-hidden="true"', '')
    page = once(r'<link rel="icon"[^>]*>', '<link rel="icon" href="data:image/svg+xml,%s">' % urllib.parse.quote(icon), page, 'icon link')
    page = once(r'<link rel="preconnect" href="https://fonts\.googleapis\.com">\n', '', page, 'font preconnect')
    page = once(r'<link rel="stylesheet" href="https://fonts\.googleapis\.com/[^"]*">\n', '', page, 'font stylesheet')
    page = once(r'<script src="\.\./docs/vendor/mermaid@11\.15\.0/mermaid\.min\.js"></script>',
                '<script id="mermaid-lib">/* Mermaid 11.15.0, https://github.com/mermaid-js/mermaid\n\n' + lic + '\n*/\n' + lib + '\n</script>',
                page, 'Mermaid script')

    own = re.sub(r'<script id="mermaid-lib">[\s\S]*?</script>', '', page)   # Mermaid's code builds <img> text of its own
    left = re.findall(r'<(?:script|link|img|iframe)\b[^>]*\b(?:src|href)="(?!data:)[^"]*"', own)
    if left:
        sys.exit('standalone-flow-lens: still loads from outside: %s' % left[:3])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(page)
    print('wrote %s (%.1f MB)' % (out, os.path.getsize(out) / 1e6))


if __name__ == '__main__':
    main()
