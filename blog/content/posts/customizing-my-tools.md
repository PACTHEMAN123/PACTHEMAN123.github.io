---
title: A New Look for My Everyday Tools
date: 2025-02-06T22:36:01+08:00
tags: [Tools]
summary: I set out to change the font in Obsidian and ended up tweaking iTerm2, VS Code, and my blog. Here are the settings and screenshots.
---

## How it started

I was happy with what I'd got done today, so I gave myself some time to goof off. Then I glanced at Obsidian. Something about that font made me want to do anything but write. I thought I'd try making it a little nicer to look at, and soon I was tinkering with the rest of my everyday tools.

## What I changed

Here's my setup.

- Notes and personal knowledge base — Obsidian
- Editor — Visual Studio Code
- Personal reviews and reflections — Notion
- Terminal — iTerm2
- Publishing — Zhihu and my blog

I stick with the defaults whenever I can, so I left Notion alone. I like the way it looks already. I kept the other changes simple, too. And of course, I don't get to redesign Zhihu.

### iTerm2

- Added a color-coded status bar showing memory, network activity, CPU usage, and the current Git branch.
- Installed [zsh-autosuggestions](https://github.com/zsh-users/zsh-autosuggestions) for command suggestions.
- Installed [zsh-syntax-highlighting](https://github.com/zsh-users/zsh-syntax-highlighting) for syntax highlighting.

Okay, those last two are really changes to Zsh.

![My iTerm2 setup with its new status bar](/blogs/images/202502/iterm2.png)

### VS Code

1. I switched to `Fira Code`. A quick search will turn up installation instructions. My aging eyes also appreciated a slightly heavier font weight.

   > **Why Fira Code?** I've been writing a lot of Rust, C++, and C recently, so I see operators like `->` and `++` all day. Fira Code renders these combinations as single glyphs, which I find easier to read.

2. I changed the theme. `Dracula` had started to feel too bright. I wanted a hint of neon and a softer, frosted look. After trying a few options, I settled on `Night Owl`.
3. I installed `Material Icon Theme` to give the file explorer a wider range of icons (~~to make it look more like Neovim~~).

![VS Code with Fira Code, Night Owl, and Material Icon Theme](/blogs/images/202502/vscode.png)

### Obsidian

- **Font.** I chose *LXGW WenKai*. Its delicate strokes work beautifully in a text-heavy app like Obsidian. At least now I feel like writing again!
- **Theme.** I went with *Things*.

![My Obsidian workspace with LXGW WenKai and Things](/blogs/images/202502/obsidian.png)

### The blog

All I changed here was the font. Since *LXGW WenKai* doesn't ship with the system, I had to load it through the theme's customization options.

1. Create `css/custom.css` under `source` with the following contents.

```css
html, body, .markdown-body, p {
    font-family: 'LXGW WenKai Screen';
}
```

2. Add the stylesheet to `_config.fluid.yml`.

```yml
# Custom HTML for the <head> element
custom_head: <link rel="stylesheet" href="https://npm.elemecdn.com/lxgw-wenkai-screen-webfont/style.css" media="print" onload="this.media='all'">
```

3. Update the font settings in `_config.fluid.yml`.

```yml
# Theme font settings
# Font
font:
  font_size: 18px
  font_family: "LXGW Wenkai Screen"
  letter_spacing: 0.02em
  code_font_size: 85%
```

### One last discovery

I'd never set my external monitor to use its full refresh rate or color capabilities. Everything felt so much smoother once I fixed that.

## Afterthoughts

> A craftsperson who wants to do good work must first sharpen their tools.

I'm more productive when I like looking at my tools. It's worth spending a little time tinkering every now and then.
