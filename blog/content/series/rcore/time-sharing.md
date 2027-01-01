---
title: "rCore — Coelophysis: Time-Sharing with Timer Interrupts"
weight: 4
date: 2025-01-24T16:13:06+08:00
tags: [Operating-System]
summary: How does the kernel regain control when an application keeps the CPU busy? Timer interrupts and trap handling make preemptive multitasking possible.
---

# Architecture

[![Coelophysis time-sharing OS architecture](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/time-task-multiprog-os-detail.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/time-task-multiprog-os-detail.png)

# Background

With **preemptive scheduling**, the kernel can switch an application out _at any time_. Most modern schedulers are preemptive. They limit how long an application can run continuously, then force it to give up the CPU.

For this chapter we only need a basic round-robin (RR) scheduler. We keep a task queue, take the application at the head, run it for one time slice, then put it at the tail. We take the next application from the head and repeat until all applications finish.

RISC-V classifies **interrupts** and the exceptions from Chapter 2 as traps. Exceptions include program errors and deliberate traps such as an `ecall` for a system call. The distinction is what triggers the trap. On a given core, an exception is **synchronous** with instruction execution. We can trace its cause to a particular instruction. An interrupt is **asynchronous**. The device that sends it and the event that triggers it are independent of the instruction currently executing.

Leaving instruction set extensions aside, RISC-V defines the following interrupts.

RISC-V interrupts

|Interrupt|Exception Code|Description|
|---|---|---|
|1|1|Supervisor software interrupt|
|1|3|Machine software interrupt|
|1|5|Supervisor timer interrupt|
|1|7|Machine timer interrupt|
|1|9|Supervisor external interrupt|
|1|11|Machine external interrupt|

There are three categories of RISC-V interrupts.

- **Software interrupts** are raised under software control.

- **Timer interrupts** come from timer circuitry.

- **External interrupts** come from peripheral devices.

## Interrupt masking and CSRs

The book covers this briefly. Here's how I understand it.
- `sstatus` (Supervisor Status Register)
    - The `sstatus` register tracks processor state, including the interrupt enable bit.
    - The key bit is:
        - **SIE (Supervisor Interrupt Enable)** controls supervisor interrupts globally in S-mode. A value of 1 enables them and 0 disables them.

- `sie` (Supervisor Interrupt Enable Register)
    - The `sie` register enables individual interrupt types.
    - The relevant bits are:
        - **SSIE (Supervisor Software Interrupt Enable)** enables software interrupts.
        - **STIE (Supervisor Timer Interrupt Enable)** enables timer interrupts.
        - **SEIE (Supervisor External Interrupt Enable)** enables external interrupts.


- **Handling an interrupt in S-mode**
    1. **Trigger.** An interrupt becomes pending when its triggering condition is met.
    2. **Global enable check.** The processor checks `sstatus.SIE` and proceeds if the bit is set.
    3. **Interrupt type check.** The processor checks the corresponding bit in `sie`. If it is set, the interrupt can be taken.
    4. **Handling.** The processor saves the trap state and jumps to the interrupt handler.

For our current system, the important points are simple.
- System calls and faults from U-mode applications transfer control to the S-mode kernel.
- Supervisor timer, software, and external interrupts also transfer control to the S-mode kernel.

The hardware takes care of two things when handling an interrupt.

- On entry, it copies `sstatus.sie` to `sstatus.spie` and clears `sstatus.sie`. This *masks all supervisor interrupts* while the handler runs, preventing nested interrupts in our system.

- Once the software finishes handling the interrupt, it executes `sret` to resume the interrupted code. The hardware restores `sstatus.sie` from `sstatus.spie`.



# Code

## Timer

We've added a timer to the previous OS. The following functions in `timer.rs` let us read the time.

```rust
pub fn get_time() -> usize
pub fn get_time_ms() -> usize
```

Both functions read the time. The key to preemption is the function that schedules the next timer interrupt.

```rust
/// set the next timer interrupt
pub fn set_next_trigger() {
    set_timer(get_time() + CLOCK_FREQ / TICKS_PER_SEC);
}
```

`set_timer` sets `mtimecmp`. On RISC-V, `mtime` counts timer ticks since power-on. A timer interrupt becomes pending when `mtime` reaches or exceeds `mtimecmp`.

## Trap handling

The hardware has already done much of the work. Let's see how the kernel handles the interrupt.
```rust
Trap::Interrupt(Interrupt::SupervisorTimer) => {
    set_next_trigger();
    suspend_current_and_run_next();
}
```

We added a branch to `trap_handler` for supervisor timer interrupts. It schedules the next interrupt, suspends the current task, and switches to the next one.

> That was pretty straightforward. Next up, let's see how we can go beyond physical memory!
