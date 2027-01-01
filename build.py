"""Build the academic homepage, PaperMod blog and legacy Hexo redirects."""
from pathlib import Path
import os
import shutil
import subprocess
from urllib.parse import quote

os.chdir(Path(__file__).resolve().parent)
base = os.environ.get('SITE_URL', 'https://pactheman123.github.io').rstrip('/')
output = Path('public')
if output.exists():
    shutil.rmtree(output)
shutil.copytree('home', output)
subprocess.run(['hugo', '--source', 'blog', '--baseURL', base + '/blogs/',
                '--destination', (output / 'blogs').resolve(), '--panicOnWarning'], check=True)
shutil.copyfile(output / 'blogs/404.html', output / '404.html')

# Keep links from the former Hexo deployment working, even without JavaScript.
special = {'about/': '', 'links/': 'blogs/', 'categories/': 'blogs/tags/',
           'test1/': 'blogs/2024/08/30/test2/'}
for path in Path('legacy-paths.txt').read_text().splitlines():
    target = special.get(path, 'blogs/' + path)
    if path.startswith('archives/'):
        target = 'blogs/archives/'
    if not (output / target / 'index.html').is_file():
        raise FileNotFoundError(f'{path} has no destination at {target}')
    url = '/' + quote(target)
    page = output / path / 'index.html'
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(f"""<!doctype html>
<html lang="zh"><meta charset="utf-8">
<title>页面已迁移</title>
<link rel="canonical" href="{base}{url}">
<meta http-equiv="refresh" content="0; url={url}">
<script>location.replace("{url}" + location.search + location.hash)</script>
<a href="{url}">前往新地址</a></html>
""")
