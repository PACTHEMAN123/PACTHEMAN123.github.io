---
title: Squeeze Compressor
date: 2024-08-30T15:41:45+08:00
tags: [research]
summary: How early versions of SZ compressed floating-point data by fitting curves to predictable values and trimming bits from the rest.
---

## Overview

The idea is to fit a curve wherever we can predict the data accurately. For values that resist prediction, we can still use lossy compression by examining their binary representation.

## Implementation

We start with three parameters, the absolute error bound, the relative error bound, and the compression ratio.

### Choosing the order of the array

Experiments showed that constructing the curve accounted for the largest share of compression time. Traversing the array in its original memory order has two advantages, **low conversion overhead** and **good locality**.

### Curve fitting

For each point, we check whether one of three predictors can approximate it from earlier values within the error bound. If so, two bits suffice to record the choice.

- `01` (PNF) uses the **original value** of the previous point.
- `10` (LCF) extrapolates linearly from the **original values** of the previous two points.
- `11` (QCF) fits a quadratic curve through the previous three points.
- `00` marks a point that none of the predictors could approximate.

For a dataset of *M* points, the procedure is as follows.

1. Allocate *2M* bits for the prediction codes.
2. Compute the range of the values.
3. Visit each point and choose a predictor. Write its code into the allocated space. If prediction fails, mark the point with `00`, compress its binary representation, and store the result in a separate array.

This step takes O(n) time, scaling linearly with the number of points.

### Analyzing the binary representation

1. Subtract the median from every value to **normalize the data**. Centering the values can reduce their magnitudes and the number of bits needed to represent them.
2. Discard as many low-order significand bits as the error bound allows. Calculate how many bits remain and round up to a multiple of eight, since storage is byte-oriented.
3. Count the zero padding required. The count is in units of one all-zero byte, so two bits suffice to store it.

## Further exploration

SZ improves both compression speed and compression ratio. It has applications in scientific computing on CPUs, GPUs, and FPGAs. The algorithm above covers the earliest releases, SZ 0.1 through 1.0. By the time I wrote this, the project had reached SZ 3.0.

## Reference

Most of these notes come from the following paper.

- SZ 0.1–1.0 — Sheng Di and Franck Cappello, "[Fast Error-bounded Lossy HPC Data Compression with SZ](https://ieeexplore.ieee.org/document/7516069)," IEEE International Parallel and Distributed Processing Symposium (IPDPS 2016), Chicago, IL, USA, 2016.
