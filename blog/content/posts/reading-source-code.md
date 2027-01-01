---
title: How I Read Source Code
date: 2025-02-09T16:01:52+08:00
tags: [Tools]
summary: I start with a question, sketch the structure of the codebase, and then use earlier releases, searches, and a debugger to fill in the details.
---

## What do I want to learn?

How I read code depends on what I'm trying to find out.

- **Skim for structure.** To see how the modules fit together and where they depend on each other, I can usually get by with the directory tree and a look at how the modules are wired up.
- **Read closely for implementation details.** To understand the design inside a module, such as how it implements a particular algorithm, I step through the code in a debugger.

## In what order?

> Once I know what I'm looking for, I read **from the top down, in several passes**.

### Start at the top

Reading source code means building a mental model of a whole system. Our **working memory** can rarely hold all that logic at once. It helps to think in **layers of abstraction**.

I focus on one layer at a time. I work through the details while they're in working memory, condense them into a concept I can use at the next layer, and put that concept somewhere more permanent, either in my notes or in long-term memory.

Computers make extensive use of the same idea.

### Read it more than once

As I read on, new details keep pushing earlier ones out of working memory. I can't expect to understand everything in one pass.

On the first few passes, I treat a handful of concepts as **black boxes** and commit them to memory. On each later pass, I recall what I know about a box and add a little more detail until I can see how it works inside.

Going back over the code helps me remember it and understand it in more depth.

## Techniques

### Start with an early release

When I'm interested in a project's design, principles, or evolution, I look for an early version. It's usually simple enough to read in full. I can then compare successive versions and trace the thinking behind the design.

### Keep a question in mind

It's easy to lose track of why I opened a file. Sometimes the whole point of a reading session is to understand one component or abstraction.

### Search the code

Learn to search for keywords on GitHub, in your IDE, and with `grep`.

### Run it

Learn to use breakpoints, the call stack, logs, and the ever-reliable print statement.

### Take notes

Write down what you're thinking and how far you've got. Give yourself a record you can pick up later.

### One more tool

I also ask ChatGPT questions as I go. It can clear up simple syntax questions quickly.

## Further reading

[How do you read code? Is studying source code a good way to learn?](https://www.bilibili.com/video/BV1SH4y1X7oA/?spm_id_from=333.1387.homepage.video_card.click&vd_source=e3398a91527a10552f4a0973bbb591f6)

[A practical guide to reading source code, using Redis](https://www.bilibili.com/video/BV1cH4y197ah?spm_id_from=333.788.videopod.sections&vd_source=e3398a91527a10552f4a0973bbb591f6)

[How to read code efficiently](https://zhuanlan.zhihu.com/p/114868001)
