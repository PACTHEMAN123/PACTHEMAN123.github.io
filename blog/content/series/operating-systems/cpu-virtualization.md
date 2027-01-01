---
title: "Operating Systems: CPU Virtualization"
weight: 1
date: 2024-08-30T17:09:07+08:00
tags: [Operating-System]
summary: How processes start and switch, and how scheduling policies affect turnaround time, response time, and fairness.
---

# Introduction

> A simple way to think about threads is as small processes. One **process** can contain several threads, all of which share its global variables and heap.

# Processes

## Process creation

Modern operating systems load data lazily. They bring data into a process's address space only when the process needs it.

### API

#### fork
The child gets a copy of the parent process and starts by returning from `fork`. The return value is zero in the child and the child's process ID in the parent.

#### wait
The calling process blocks until a child finishes, at which point `wait` returns.

#### exec
This replaces the program running in the current process without creating a child. The new program and its arguments determine how the code segment, heap, stack, and other parts of the process are initialized.

Keeping `fork` and `exec` separate makes a lot of things possible. For example, a shell can find an executable, fork a new process, run the program in the child with `exec`, and wait for it to finish. The gap between `fork` and `exec` gives the shell a chance to redirect I/O.

Consider `$ cat hello.c > hello.txt`. Before running `cat`, the child opens `hello.txt` and replaces its standard output descriptor with one pointing to that file. Now the output of `cat` goes straight to the file.


# Limited direct execution

## Restricted operations

To let processes run safely on the CPU, the hardware provides different execution modes.
- **User mode** restricts what a process can do.
- **Kernel mode** permits privileged operations.

A system call triggers a **trap** into the kernel and changes the CPU's execution mode. The CPU uses a **trap table** the kernel installed at boot to find the right handler.

## Switching processes

### Cooperative scheduling

In an ideal world, a program hands control back to the OS when it finishes, raises an exception, makes a system call, or voluntarily yields after running for a while.

### Timer interrupts

A hardware timer generates periodic interrupts. Each interrupt gives the OS a chance to decide what to run next.

### Context switches

A context switch saves the current process's state, including its registers, and restores the state of the next process. My understanding is that an interrupt implicitly saves user registers on the process's kernel stack, while a context switch explicitly saves state in the process data structure, using a saved pointer to restore it later. I'm still a bit unsure about that distinction.

# Scheduling basics

## Metrics

For each process, we can measure two intervals.
- **Turnaround time** = completion time − arrival time. This measures performance.
- **Response time** = time of first execution − arrival time. This helps us assess fairness.

## SJF

**Shortest job first** runs the job with the shortest run time first. This can reduce average turnaround time compared with first-in, first-out (FIFO) scheduling.

## STCF

**Shortest time-to-completion first** is the preemptive version of SJF. Whenever a new job arrives, the scheduler picks the job with the least time left to run. This can reduce turnaround time further.

## RR

**Round robin** breaks each job into time slices and cycles through the jobs. Shorter slices improve response time but increase the relative cost of context switching. Fairness and performance pull in different directions here.

## Overlap

We can treat a job's I/O as a separate activity. While one job waits for I/O, another can use the CPU.

# MLFQ

A **multilevel feedback queue** scheduler maintains several queues with different priorities. Each job belongs to one queue at a time. Each queue has its own CPU time allotment, and the scheduler uses feedback about how jobs run to adjust their priorities. The rules are simple.

- If A has a higher priority than B, run A.
- If A and B have equal priority, run them in round-robin order.
- Place a new job in the highest-priority queue.
- Lower a job's priority once it uses up its time allotment at that level.
- Every S units of time, move all jobs back to the highest-priority queue.

# Proportional-share scheduling

The goal is to give each job its intended share of CPU time.

## Lottery scheduling

The more CPU time a process should get, the more tickets it receives. At each scheduling decision, the scheduler draws a winning ticket. A process with more tickets is more likely to win and run next. Over a long enough period, the fraction of time each job runs should approach its expected share. The implementation is fairly lightweight.

One comparison that came to mind was least recently used (LRU) cache replacement. LRU can perform poorly on a repeating sequence of accesses. Random selection in a lottery avoids getting stuck in that sort of pattern.

## Stride scheduling

Stride scheduling always picks the job with the smallest pass value. It's a deterministic way to track the intended proportions at every scheduling decision.

Neither of these two approaches sees much use.
