---
title: "rCore — Dunkleosteus: A Batch Operating System"
weight: 2
date: 2025-01-18T15:15:38+08:00
tags: [Operating-System]
summary: How a batch OS isolates applications from the kernel, switches stacks, handles traps, and loads the next application.
---

[![BatchOS architecture](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/batch-os-detail.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/batch-os-detail.png)

# Background

## Designing privilege levels

### Providing services

How can *applications call functions provided by the OS*? Ordinary function calls using `call` and `ret` or equivalent instruction sequences lack the hardware checks needed for a controlled privilege transition. RISC-V provides an execution environment call instruction (`ecall`) and a family of instructions for returning from the execution environment (often called `eret` instructions).

- `ecall` can transfer control from user mode to kernel mode on a call.
- `sret` can return control from kernel mode to user mode.

![Privilege levels and execution environments](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/PrivilegeStack.png)

- SEE stands for 'Supervisor Execution Environment'
Our bootloader, RustSBI, provides an SEE.

### Exceptions

Another job of the execution environment is to *monitor and manage the software running on top of it*. When an unusual condition requires a service from the execution environment, the CPU suspends the higher-level software to run the environment's code. Since *the two typically run at different privilege levels*, this often, though **not always**, involves a **change in CPU privilege level**. Once the environment finishes its work, execution can resume where it left off. This departs from ordinary control flow through sequences, loops, branches, and function calls. RISC-V calls this form of **exceptional control flow** (ECF) an **exception**, *one type of trap*.

The **Supervisor Binary Interface** (SBI) connects the machine-mode (M-mode) SEE and the supervisor-mode (S-mode) kernel. The **Application Binary Interface** (ABI) defines how user-mode (U-mode) applications interact with the kernel. The part we use here is more commonly known as the **system call** (syscall) interface.

![Environment call flow](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/EnvironmentCallFlow.png)

The software at each of the three privilege levels can even be written in a different language.

RISC-V exceptions

|Interrupt|Exception Code|Description|
|---|---|---|
|0|0|Instruction address misaligned|
|0|1|Instruction access fault|
|0|2|Illegal instruction|
|0|3|Breakpoint|
|0|4|Load address misaligned|
|0|5|Load access fault|
|0|6|Store/AMO address misaligned|
|0|7|Store/AMO access fault|
|0|8|Environment call from U-mode|
|0|9|Environment call from S-mode|
|0|11|Environment call from M-mode|
|0|12|Instruction page fault|
|0|13|Load page fault|
|0|15|Store/AMO page fault|

#### Deliberate traps

Two exceptions in the table, **breakpoints** and **environment calls**, arise when higher-level software deliberately executes a particular instruction. In traditional OS terminology, we call these _trap instructions_ to distinguish them from instructions that trigger exceptions unintentionally.
- `ebreak` triggers a breakpoint exception.
- `ecall` triggers a different exception depending on the CPU's current privilege level. The table lists exception codes 11, 9, and 8 for M-mode, S-mode, and U-mode, respectively.
    - What makes `ecall` special is that it provides an interface for crossing privilege levels.

#### Other exceptions

Other exceptions usually arise from an error during instruction execution, such as an invalid memory access or an illegal instruction. Some architectures also trap on division by zero. The processor may detect an attempt to execute a privileged instruction or access a protected resource from a lower privilege level, either of which could endanger the system.

The processor transfers control to more privileged software, such as the OS. If the handler can recover, the less privileged software can resume. Otherwise, the handler can terminate the offending program and reclaim its resources to protect the rest of the execution environment.

### Privileged instructions

Each privilege level has special instructions and **control and status registers** (CSRs) that control its behavior and describe its state. Privileged instructions include CSR reads and writes as well as operations with other purposes.

If a program tries to execute an instruction above its privilege level, the OS will generally terminate it.

On RISC-V, we can group S-mode privileged instructions into two categories.
- Instructions that are intrinsically privileged, such as `sret`, which we use to return from S-mode to U-mode.
- Instructions that access protected memory or [registers requiring S-mode privileges](https://rcore-os.cn/rCore-Tutorial-Book-v3/chapter2/4trap-handling.html#term-s-mod-csr), such as the `sstatus` CSR that records supervisor state.

# Implementation

## Details worth noting

**How Rust gets the instruction order right**
Rust's inline assembly uses **operand constraints** to specify which inputs must be ready before execution. The constraints in `asm!` give us two guarantees.
1. Input registers are ready.
    - Every register specified by `in(...)` holds its input value before the assembly runs.
2. Instructions respect data dependencies.
    - The `ecall` instruction explicitly invokes an external environment, the kernel. The compiler schedules instructions according to the declared input dependencies.
    - In particular, the assignments for `in` operands always precede `ecall`.
That's how the compiler emits the right machine code even when the arguments appear after the assembly instruction in the source.
When a variable doesn't need a specific register, `asm!` can allocate one automatically. The compiler can't infer every side effect of an assembly block. We can use `options` to describe the block's behavior so the compiler can allocate registers efficiently and safely. There's much more to `asm!` than I've covered here. See the [Rust RFC](https://rcore-os.cn/rCore-Tutorial-Book-v3/chapter2/2application.html#rust-asm-macro-rfc) for details.

**Fat pointers**
Notice how `sys_write` describes the buffer with a slice reference, `&[u8]`. This **fat pointer** contains both the buffer's starting address and its length. We can extract them with `as_ptr` and `len` and pass them to the system call as separate arguments.

**Loading applications**

> A batch OS loads the next application's code and data into memory whenever the current one finishes. We want to package the OS and its applications in one executable and give the OS a simple way to find each application inside it. We use static binding to package applications and dynamic loading to run them.
> - **Static binding** bundles the code for several applications with the batch OS.
> - **Dynamic loading** uses the metadata left by static binding to find each application's starting address and binary length, then loads the image into memory for execution.

Recall this line from the application linker script we wrote earlier.
```ld
BASE_ADDRESS = 0x80400000;
```
From the application's perspective, its code and data are laid out starting at `0x80400000`. From the OS's perspective, the binary may be somewhere else before loading. Loading means placing it at the address it expects, `0x80400000`. We'll see how in the code.

**RefCell**
[RefCell and the Interior Mutability Pattern](https://rustwiki.org/zh-CN/book/ch15-05-interior-mutability.html)
[Cell and RefCell](https://course.rs/advance/smart-pointer/cell-refcell.html)


# Code

## Overview

Since Trilobite, we've added trap handling, system calls, and batch processing. I'm particularly interested in how context switches relate to the kernel and user stacks.

## Stacks

### Kernel stack

The kernel stack currently occupies two pages.

```rust
pub fn push_context(&self, cx: TrapContext) -> &'static mut TrapContext {
    let cx_ptr = (self.get_sp() - core::mem::size_of::<TrapContext>()) as *mut TrapContext;
    unsafe {
        *cx_ptr = cx;
    }
    unsafe { cx_ptr.as_mut().unwrap() }
}
```

This method on `KernelStack` pushes a `TrapContext` onto the stack. The stack grows downward from `sp`, and the method returns a reference at the new top of the stack.

### User stack

We also have a user stack.

Where exactly do the two stacks live?

## Trap handling

During initialization, we set `stvec` to `__alltraps`, the entry point for traps handled in S-mode.

```
__alltraps:
    # sscratch usually holds temporary context information.
    # All traps here enter the kernel from user space.
    # Switch from the user stack to the kernel stack.
    csrrw sp, sscratch, sp
    # now sp->kernel stack, sscratch->user stack


    # allocate a TrapContext on kernel stack
    addi sp, sp, -34*8

    # Use sp to save the pre-trap context
    # entirely on the kernel stack.
    # save general-purpose registers
    sd x1, 1*8(sp)
    # skip sp(x2), we will save it later
    sd x3, 3*8(sp)
    # skip tp(x4), application does not use it
    # save x5~x31
    .set n, 5
    .rept 27
        SAVE_GP %n
        .set n, n+1
    .endr

    # Read sstatus and sepc and save them on the kernel stack.
    # we can use t0/t1/t2 freely, because they were saved on kernel stack
    csrr t0, sstatus
    csrr t1, sepc
    sd t0, 32*8(sp)
    sd t1, 33*8(sp)

    # Save the user stack pointer on the kernel stack.
    # read user stack from sscratch and save it on the kernel stack
    csrr t2, sscratch
    sd t2, 2*8(sp)

    # Call trap_handler.
    # set input argument of trap_handler(cx: &mut TrapContext)
    mv a0, sp
    call trap_handler
```

Before entering `trap_handler`, `__alltraps` switches contexts and leaves the `TrapContext` in kernel space. The handler then uses that context to dispatch the trap.
- **System call.** The context `cx` holds the system call number and arguments supplied by the user program. We also write the return value back to `cx`.
    - User code invokes the system call with `ecall`.
- **Application fault.** Terminate the current application and run the next one.

The matching routine, `__restore`, switches back to user space. When `trap_handler` returns, execution falls through to `__restore` to resume user mode. Note that `run_next_app` jumps straight to `__restore`.


## Batch

Everything so far forms the foundation of our batch system. Now we can look at how it switches applications and what happens during a switch.

`AppManager` tracks the starting address of each application, the application count, and the current application. To load a program, it uses a slice to copy the binary to `APP_BASE_ADDRESS`, currently `0x80400000`. Here's the tricky part. How do we know where each binary starts?

```ld
_num_app:
    .quad 5
    .quad app_0_start
    .quad app_1_start
    .quad app_2_start
    .quad app_3_start
    .quad app_4_start
    .quad app_4_end
```

```rust
lazy_static! {
    static ref APP_MANAGER: UPSafeCell<AppManager> = unsafe {
        UPSafeCell::new({
            extern "C" {
                fn _num_app();
            }
            let num_app_ptr = _num_app as usize as *const usize;
            let num_app = num_app_ptr.read_volatile();
            let mut app_start: [usize; MAX_APP_NUM + 1] = [0; MAX_APP_NUM + 1];
            let app_start_raw: &[usize] =
                core::slice::from_raw_parts(num_app_ptr.add(1), num_app + 1);
            app_start[..=num_app].copy_from_slice(app_start_raw);
            AppManager {
                num_app,
                current_app: 0,
                app_start,
            }
        })
    };
}
```

It looks like `build.rs` generates this assembly. When we instantiate `AppManager`, we read the metadata from the assembly to find the starting address of each application.

The batch system relies on `AppManager` to switch applications. A switch calls `run_next_app`.

```rust
pub fn run_next_app() -> ! {
    let mut app_manager = APP_MANAGER.exclusive_access();
    let current_app = app_manager.get_current_app();
    unsafe {
        app_manager.load_app(current_app);
    }
    app_manager.move_to_next_app();
    drop(app_manager);
    // before this we have to drop local variables related to resources manually
    // and release the resources
    extern "C" {
        fn __restore(cx_addr: usize);
    }
    unsafe {
        __restore(KERNEL_STACK.push_context(TrapContext::app_init_context(
            APP_BASE_ADDRESS,
            USER_STACK.get_sp(),
        )) as *const _ as usize);
    }
    panic!("Unreachable in batch::run_current_app!");
}
```

In kernel mode, we load the next application by copying its code and pushing an initial context constructed by `app_init_context`. We then call `__restore` to enter user mode.

When do we switch? An application calls `sys_exit` when it finishes, which starts the next one. The kernel can also advance to the next application if it kills the current one.

That covers the main features of the batch system. The book has more details.

> Before reading the rCore Tutorial, I find it helpful to read through the code myself, sketch out how it fits together, and dig into the tricky parts. Reading with specific questions in mind makes the book much more useful!
