---
title: "rCore — Trilobite: Booting a Bare-Metal Rust Kernel"
weight: 1
date: 2025-01-18T10:36:12+08:00
tags: [Operating-System]
summary: How RISC-V function calls, the SBI, and a little assembly get a minimal Rust kernel running on bare metal.
---

> I'm preparing for an OS kernel competition, so I need to get up to speed on Rust and OS development.

# Background

> These are a few gaps in my knowledge I wanted to fill, along with some things I found interesting.

## Execution environment

The Rust compiler describes a program's target platform with a **target triple**. It typically identifies the CPU, operating system, and runtime libraries, which guide code generation. We're targeting `riscv64gc-unknown-none-elf`. The CPU architecture is `riscv64gc`, the vendor is `unknown`, and the OS is `none`. We can produce ELF executables (`elf`), but there's no standard runtime library to wrap system calls for us.

## Function calls

The branches we've seen so far jump to addresses fixed at _compile time_. A function returns to an address determined at _runtime_, specifically when the call takes place.

On RISC-V, `jalr` saves the return address and jumps to the function. When the function finishes, the `ret` pseudoinstruction takes us back to the instruction immediately after the call. These two instructions give us the core mechanism for function calls.

We keep the return address in the `ra` register. If the function makes no further calls, `ra` stays intact and everything works. In practice, though, we often have **nested function calls**.

For nested calls to work, we need the same value in `ra` before and after a call to a subroutine. This problem extends to general-purpose registers as a whole. The set of registers whose values must survive a particular call is the **function call context**.

Keeping the context intact requires physical memory. Before the call, we **save** the relevant registers to a region of memory. Afterward, we read them back from that region to **restore** the context. The caller and the callee (the subroutine itself) share this work.

- **Callee-saved registers**. If the callee overwrites one of these registers, it must save and restore the original value before returning.

- **Caller-saved registers**. The callee is free to overwrite these registers. The caller must save and restore any values it still needs.

A **calling convention** specifies how a language implements function calls on a particular instruction set architecture. It defines the following rules.

1. How to pass arguments and return values.

2. Which registers the caller saves and which the callee saves.

3. How to use the other registers during a call.


Calling conventions can be language-specific because most calls stay within a single language. For a call across a language boundary, the compiler needs to know both conventions and adjust register usage accordingly.

The `sp` register typically holds the **stack pointer**, the address of the top of the stack. On RISC-V the stack grows from high addresses to low ones. A function's prologue reserves space by subtracting the required number of bytes from `sp`. The function can use part of this memory, its **stack frame**, to save and restore the call context. The epilogue frees the frame by adding the same number of bytes back to `sp`. This also explains why `sp` is callee-saved.

## SBI

Our kernel runs in supervisor mode. RustSBI runs in machine mode, the highest privilege level. Machine-mode software such as RustSBI provides a Supervisor Execution Environment (SEE). The interface between these layers is the Supervisor Binary Interface (SBI).

# Implementation

I'm following the tutorial step by step for now. I think I'll leave the programming exercises and labs until later. People in the comments spent hours on tasks only to find the solutions in the next chapter.

## Project layout

```
.
├── bootloader
│   └── rustsbi-qemu.bin
└── os
	├── .cargo
	|	└── config.toml
    ├── Cargo.lock
    ├── Cargo.toml
    ├── src
	|   ├── console.rs
	|	├── entry.asm
	|	├── lang_items.rs
	|	├── linker.ld
	|	├── main.rs
	|	└── sbi.rs
    └── target
```

*Trilobite OS* does two simple things. It loads the program at the correct address and supports basic output.

[![LibOS architecture](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/lib-os-detail.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/lib-os-detail.png)

## Walking through the code

### Boot sequence

On QEMU's emulated `virt` platform, physical memory starts at `0x80000000`. The default size is 128 MiB, configurable with `-m`. With the default setting, physical memory spans `[0x80000000, 0x88000000)`.

Here's the command we're using to boot the system.

```
qemu-system-riscv64 \
    -machine virt \
    -nographic \
    -bios ../bootloader/rustsbi-qemu.bin \
    -device loader,file=target/riscv64gc-unknown-none-elf/release/os.bin,addr=0x80200000
```

At startup, QEMU loads the bootloader, `rustsbi-qemu.bin`, at physical address `0x80000000` and the kernel image, `os.bin`, at `0x80200000`.

The simulated boot process has three stages. A small assembly routine built into QEMU handles the first, the bootloader handles the second, and the kernel image takes over for the third.

- **Stage 1.** Once QEMU has loaded the files into physical memory, it initializes the emulated CPU's program counter (PC) to `0x1000`. The CPU executes its first instruction there, runs a handful of instructions, then jumps to physical address `0x80000000` to enter stage two. As we'll see when debugging, this address is hardcoded in our QEMU setup. Changing it would require modifying QEMU's source.

- **Stage 2.** Since the first stage always jumps to `0x80000000`, we load `rustsbi-qemu.bin` there so the first instruction of the bootloader is exactly where the CPU expects it. The bootloader initializes the machine and jumps to the entry point of the next stage, handing control to our kernel image, `os.bin`. Different bootloaders can use different entry points and discover them at different times. Some use a fixed address agreed on in advance, while others determine the address dynamically at runtime. Our version of RustSBI uses a fixed entry point of `0x80200000` and jumps there once initialization is complete.

- **Stage 3.** To match RustSBI's expectations, the first instruction of our kernel must be at physical address `0x80200000`. We therefore preload the kernel image into QEMU's physical memory starting at that address. Once the CPU executes the first kernel instruction, our kernel has control of the machine. That's the goal of this section.

How do we make sure the kernel entry point sits right at the beginning of `os.bin`? Let's look at `linker.ld`. A linker script tells the linker how to combine and lay out the contents of multiple input files.

```ld
OUTPUT_ARCH(riscv) /* Target RISC-V. */
ENTRY(_start) /* Set the entry point to _start. */
BASE_ADDRESS = 0x80200000; /* Base address of the program in memory. */

SECTIONS /* Define the layout and contents of each section. */
{
    . = BASE_ADDRESS; /* The location counter (.) starts here. */
    skernel = .;

    stext = .; /* Put code first and mark its start with stext. */
    .text : {
        *(.text.entry) /* Collect .text.entry from all input files. */
        *(.text .text.*) /* Include the remaining code. */
    }

    . = ALIGN(4K); /* Align to a page boundary. */
    etext = .; /* Mark the end of the code section. */

    /* Read-only data, such as constants. */
    srodata = .;

    .rodata : {
        *(.rodata .rodata.*)
        *(.srodata .srodata.*)
    }

    . = ALIGN(4K);
    erodata = .;

    /* Initialized global and static variables. */
    sdata = .;
    .data : {
        *(.data .data.*)
        *(.sdata .sdata.*)
    }

    . = ALIGN(4K);
    edata = .;

    /* Uninitialized global and static variables, plus stack space. */
    .bss : {
        *(.bss.stack)
        sbss = .;
        *(.bss .bss.*)
        *(.sbss .sbss.*)
    }

    . = ALIGN(4K);
    ebss = .;
    ekernel = .;

    /DISCARD/ : {
        *(.eh_frame)
    }
}
```

Now QEMU's boot sequence takes us to `_start` at `0x80200000`. Before we enter `main`, we need to set up a stack. Otherwise, who knows what might happen on the first function call? We do this work at `_start` using the assembly in `entry.asm`.

```
   .section .text.entry
   .globl _start
_start:
   la sp, boot_stack_top
   call rust_main

   .section .bss.stack
   .globl boot_stack_lower_bound
boot_stack_lower_bound:
   .space 4096 * 16
   .globl boot_stack_top
boot_stack_top:
```

We reserve 4096 × 16 bytes in the kernel's memory layout for the stack. On RISC-V, the stack grows downward. Initially it's empty, so its top and base coincide at the higher address, marked by `boot_stack_top`. The lower address, `boot_stack_lower_bound`, marks the lowest address the *top* of the stack can reach. Both symbols are global so other object files can use them.

We put this space in a section called `.bss.stack`. As we saw in `linker.ld`, the linker collects it into `.bss`. Here's the memory layout.

From low to high addresses:
`.bss | lower_bound | space | bottom(stack_top/top)`

As the program runs, the stack pointer moves from `stack_top` toward `lower_bound` as the stack grows.

Along with allocating stack space, we load the address of the top of the stack into `sp`, the usual stack pointer register, then call our main function, `rust_main`.

The rest of Trilobite is simple enough that I'll use the remaining features as a chance to get more familiar with Rust syntax.


### Serial output

We're running on bare metal without a standard library or runtime to handle output, so we'll use the SBI API.
