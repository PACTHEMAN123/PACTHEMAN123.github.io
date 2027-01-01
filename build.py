"""Build the homepage, PaperMod blog and redirects for earlier deployments."""
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote

os.chdir(Path(__file__).resolve().parent)
base = os.environ.get('SITE_URL', 'https://pactheman123.github.io').rstrip('/')
output = Path('public')
for source in Path('blog/content').rglob('*.md'):
    if not re.fullmatch(r'[a-z0-9_/-]+\.md', source.as_posix()):
        raise ValueError(f'Use a lowercase English filename with hyphens: {source}')

if output.exists():
    shutil.rmtree(output)
shutil.copytree('home', output)
subprocess.run(['hugo', '--source', 'blog', '--baseURL', base + '/blogs/',
                '--destination', (output / 'blogs').resolve(), '--panicOnWarning'], check=True)
shutil.copyfile(output / 'blogs/404.html', output / '404.html')


def redirect(path, target):
    if not (output / target / 'index.html').is_file():
        raise FileNotFoundError(f'{path} has no destination at {target}')
    page = output / path / 'index.html'
    if page.exists():
        raise FileExistsError(f'Redirect would overwrite {page}')
    page.parent.mkdir(parents=True, exist_ok=True)
    url = '/' + quote(target)
    page.write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<title>Page moved</title>
<link rel="canonical" href="{base}{url}">
<meta http-equiv="refresh" content="0; url={url}">
<script>location.replace("{url}" + location.search + location.hash)</script>
<a href="{url}">Continue to the new page</a></html>
""")


# Map both the original Hexo path and the first PaperMod path to the final URL.
for line in Path('legacy-paths.txt').read_text().splitlines():
    path, _, target = line.partition(' ')
    if not target:
        target = 'blogs/' + path
    if target == '/':
        target = ''
    redirect(path, target)
    if path.startswith('20') and target != 'blogs/' + path:
        redirect('blogs/' + path, target)
