---
title: Markdown and LaTeX Rendering Test
date: 2024-08-30T15:36:52+08:00
summary: A quick check of inline math, display equations, matrices, piecewise functions, aligned derivations, and Markdown formatting.
---

## Inline math

Let \(x = 1\). Then \(x^2 + 2x + 1 = 4\). Subscripts like \(x_i\), Greek letters like \(\alpha\), and fractions like \(\frac{1}{2}\) should sit comfortably within a line of text.

## Display equations

The mean of \(n\) observations is

$$
\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i.
$$

The standard normal density integrates to one.

$$
\int_{-\infty}^{\infty} \frac{1}{\sqrt{2\pi}} e^{-x^2/2}\,dx = 1.
$$

## Matrices

A matrix acting on a column vector gives another column vector.

$$
\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}
\begin{bmatrix} 2 \\ -1 \end{bmatrix}
= \begin{bmatrix} 0 \\ 2 \end{bmatrix}.
$$

## Piecewise functions

ReLU keeps positive inputs and maps everything else to zero.

$$
\operatorname{ReLU}(x) =
\begin{cases}
0 & x \leq 0, \\
x & x > 0.
\end{cases}
$$

## Aligned derivation

For a random variable \(X\) with mean \(\mu\), expanding the square gives the familiar variance identity.

$$
\begin{aligned}
\mathrm{Var}(X)
&= \mathbb{E}[(X-\mu)^2] \\
&= \mathbb{E}[X^2] - 2\mu\mathbb{E}[X] + \mu^2 \\
&= \mathbb{E}[X^2] - \mu^2.
\end{aligned}
$$

## Markdown

### Heading level three

#### Heading level four

Here is a short C program.

```c
#include <stdio.h>

int main(void) {
    puts("hello, world!");
    return 0;
}
```

An ordered list of formatting checks

1. **Bold text**
2. *Italic text*
3. Inline code such as `\frac{1}{2}` should stay literal.
