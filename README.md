# Jiayu Xiao

[Academic homepage](https://pactheman123.github.io/) · [PAC's Blog](https://pactheman123.github.io/blogs/)

- Edit the homepage in `home/index.html` and `home/stylesheet.css`. The original design is based on [Jon Barron's template](https://github.com/jonbarron/website).
- Add Markdown posts to `blog/content/posts/`. Use a stable filename and set `title`, `date` (with timezone), `tags` and a short `summary` in the YAML front matter. URLs use the publication date and filename.
- Place blog images in `blog/static/images/` and reference them as `/blogs/images/filename.png`.
- Configure Hugo in `blog/hugo.yaml`. [PaperMod](https://github.com/adityatelange/hugo-PaperMod) is pinned as a Git submodule. Put style overrides in `blog/assets/css/extended/`.

## Local preview

Use Python 3 and Hugo 0.174.0. Run these commands at the repository root.

```sh
git submodule update --init
SITE_URL=http://127.0.0.1:8741 python3 build.py
python3 -m http.server 8741 --bind 127.0.0.1 --directory public
```

Rebuild after edits. The build replaces `public/`, including redirects for the former Hexo URLs listed in `legacy-paths.txt`. It fails if a destination disappears. To test production URLs, run `python3 build.py` without setting `SITE_URL`.

GitHub Actions publishes `public/` to GitHub Pages on pushes to `main`. The former Hexo deployment is preserved in commit `4b9a9f2`.
