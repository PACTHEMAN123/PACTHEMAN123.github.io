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

## Series and math

Each directory in `blog/content/series/` has an `_index.md` overview. Give a series the `chapters` layout, set `collection: true`, and use the date of its latest chapter. The blog home and archives show one entry per series. Set each chapter's numeric `weight` to control reading order. Search indexes every chapter separately.

Use lowercase English names with hyphens for files and directories. To preserve a moved article, list its previous path and new destination in `legacy-paths.txt`, separated by a space. Paths are relative to the domain root.

Use `\( x^2 \)` for inline LaTeX and `$$` on separate lines around a display equation. Hugo renders the expressions into MathML during the build. See the [rendering test](blog/content/posts/markdown-rendering-test.md).
