---
title: "CS144 Checkpoint 7: Taking the TCP/IP Stack Online"
weight: 8
date: 2024-09-30T12:43:30+08:00
tags: [Computer-Networking]
summary: Testing my TCP/IP stack between a MacBook and a Windows machine in the final CS144 lab.
---


## Overview

We've built a complete TCP/IP stack. Time to talk to the outside world!

## Test setup

I didn't have a CS144 study partner, so I had to run both ends of the test myself.

I borrowed a Windows machine to go with my MacBook and set up the same environment on both. I pushed my final implementation to GitHub, cloned it on the Windows machine, and ran it there. On the Mac, remember to keep UTM in Shared Network mode.

## Results

Once the two machines connected through `keithw.cs144.org`, I could send messages in both directions and close the connection gracefully.

Unfortunately, something went wrong when I transferred a large file. The SHA-256 checksums of the original and the received file didn't match.

## Looking back

The labs and the textbook took me a month in total. Compared with Sponge, Minnow drops the TCP connection state machine from the old Lab 4, which makes things much simpler. I had a good time with it. I also picked up some really elegant modern C++ idioms from the starter code. I'm still a long way from writing code like that myself, but I learned a lot.
