---
title: "rCore — Eoraptor: Cooperative Multitasking"
weight: 3
date: 2025-01-24T10:29:58+08:00
tags: [Operating-System]
summary: Follow a task switch to see how a cooperative OS saves the current context, selects the next task, and resumes execution.
---

# Architecture

[![Multiprog OS architecture](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/jcy-multiprog-os-detail.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/jcy-multiprog-os-detail.png)

[![Eoraptor's cooperative multitasking architecture (CoopOS)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/more-task-multiprog-os-detail.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/more-task-multiprog-os-detail.png)


# Background

A **multiprogramming OS** keeps several applications in memory at once to improve CPU utilization. In the cooperative version, the CPU can run another program only when the current one finishes or voluntarily yields. This is **cooperative multitasking**.

# Code

## Overview

Here are the main changes we made to the batch system to support cooperative multiprogramming.

- `load_apps()` loads all applications into memory up front. In the batch OS, we had to load each application at `APP_BASE_ADDRESS` when it was time to run it.

- **Each application has its own kernel stack and user stack.**

```rust
static KERNEL_STACK: [KernelStack; MAX_APP_NUM] = [KernelStack {
    data: [0; KERNEL_STACK_SIZE],
}; MAX_APP_NUM];

static USER_STACK: [UserStack; MAX_APP_NUM] = [UserStack {
    data: [0; USER_STACK_SIZE],
}; MAX_APP_NUM];
```

- Most of the loading logic from `batch.rs` now lives in `loader.rs`.

Why didn't we need to change the code in `trap`? I think it's because that module handles transitions between kernel and user mode for **one application**. Switching between programs is transparent to each application. The logic for switching programs lives in `task`.

## Rust

> I'm jotting down some Rust syntax I'm still getting used to.

### lazy_static

Why do we need `lazy_static!`? An ordinary Rust `static` requires a constant initializer evaluated at compile time. Sometimes we need to initialize a static variable at runtime, perhaps to construct a complex data structure, allocate memory dynamically, or call a function. That's where `lazy_static!` comes in.


## Tasks

The central question in this OS is how to switch between applications. What happens during a `yield`?

>Just yield, baby.

## Startup

I'm curious about the sequence from boot to the first application. When do we switch applications, and how?

- Enter `rust_main`. See my notes on Chapter 1.
- Enter `init()` in the trap module to set the trap entry point. See the Chapter 2 notes for details.

### Loading applications

We calculate the load address of each application as follows.
```rust
/// Get base address of app i.
fn get_base_i(app_id: usize) -> usize {
    APP_BASE_ADDRESS + app_id * APP_SIZE_LIMIT
}
```

We copy the application binary from `src` to `dst` in memory.

```rust
pub fn load_apps() {
    extern "C" {
        fn _num_app();
    }
    let num_app_ptr = _num_app as usize as *const usize;
    let num_app = get_num_app();
    let app_start = unsafe { core::slice::from_raw_parts(num_app_ptr.add(1), num_app + 1) };
    // load apps
    for i in 0..num_app {
        let base_i = get_base_i(i);
        // clear region
        (base_i..base_i + APP_SIZE_LIMIT)
            .for_each(|addr| unsafe { (addr as *mut u8).write_volatile(0) });
        // load app from data section to memory
        let src = unsafe {
            core::slice::from_raw_parts(app_start[i] as *const u8, app_start[i + 1] - app_start[i])
        };
        let dst = unsafe { core::slice::from_raw_parts_mut(base_i as *mut u8, src.len()) };
        dst.copy_from_slice(src);
    }

    unsafe {
        asm!("fence.i");
    }
}
```

This differs slightly from the previous chapter because we now load every application. The way the build script generates assembly and the way we read the application count and address ranges from that assembly are essentially unchanged.


### Entering user mode for the first application

Let's start with what happens when we create and initialize the `TaskManager`.

```rust
lazy_static! {
    /// Global variable: TASK_MANAGER
    pub static ref TASK_MANAGER: TaskManager = {
        let num_app = get_num_app();
        let mut tasks = [TaskControlBlock {
            task_cx: TaskContext::zero_init(),
            task_status: TaskStatus::UnInit,
        }; MAX_APP_NUM];
        for (i, task) in tasks.iter_mut().enumerate() {
            task.task_cx = TaskContext::goto_restore(init_app_cx(i));
            task.task_status = TaskStatus::Ready;
        }
        TaskManager {
            num_app,
            inner: unsafe {
                UPSafeCell::new(TaskManagerInner {
                    tasks,
                    current_task: 0,
                })
            },
        }
    };
}
```

We set up a context for each application, mark all of them ready, and start task 0. Let's look more closely at how `goto_restore(init_app_cx(i))` initializes an application's context.

```rust
// in loader.rs
pub fn init_app_cx(app_id: usize) -> usize {
    KERNEL_STACK[app_id].push_context(TrapContext::app_init_context(
        get_base_i(app_id),
        USER_STACK[app_id].get_sp(),
    ))
}

// in trap/context.rs
impl TrapContext {
    /// set stack pointer to x_2 reg (sp)
    pub fn set_sp(&mut self, sp: usize) {
        self.x[2] = sp;
    }
    /// init app context
    pub fn app_init_context(entry: usize, sp: usize) -> Self {
        let mut sstatus = sstatus::read(); // CSR sstatus
        sstatus.set_spp(SPP::User); //previous privilege mode: user mode
        let mut cx = Self {
            x: [0; 32],
            sstatus,
            sepc: entry, // entry point of app
        };
        cx.set_sp(sp); // app's user stack pointer
        cx // return initial Trap Context of app
    }
}
```

In `init_app_cx`, we use the application's base address to set the entry PC, `sepc`, in its `TrapContext`. We set the stack pointer, `x2`, to the top of its user stack. We then push the completed `TrapContext` onto its kernel stack and return a pointer to that context (see `push_context`).

`goto_restore` takes the pointer and builds the corresponding `TaskContext`. It sets the return address `ra` to `__restore`, points `sp` at the `TrapContext`, and initializes registers `s0` through `s11`.

All tasks are now initialized. Let's see how `run_first_task` starts the first application.

```rust
fn run_first_task(&self) -> ! {
    let mut inner = self.inner.exclusive_access();
    let task0 = &mut inner.tasks[0];
    task0.task_status = TaskStatus::Running;
    let next_task_cx_ptr = &task0.task_cx as *const TaskContext;
    drop(inner);
    let mut _unused = TaskContext::zero_init();
    // before this, we should drop local variables that must be dropped manually
    unsafe {
        __switch(&mut _unused as *mut TaskContext, next_task_cx_ptr);
    }
    panic!("unreachable in run_first_task!");
}
```

Like `AppManager`, `TaskManager` is a global variable, so we first need exclusive access. We create a dummy task context, `_unused`, and switch to task 0. Its entry point and trap context are already in place, so it can start running immediately.


### Switching tasks

When an application yields, we enter kernel mode. The `TaskManager` selects the next application based on task states in `run_next_task()`, then calls `__switch` to perform the switch.

One important detail is that we call `__switch` only in kernel mode. What it actually switches is the kernel stack. Once on the new stack, we use the values saved there to enter the next application.

At this point we can piece together a task switch.
- Application A requests a switch through `sys_yield` or `sys_exit`.
- On trap entry, we save A's user stack pointer, switch to A's kernel stack, and save A's user-mode context there. Handling the system call eventually takes us to `run_next_task`.
- `__switch` saves A's `TaskContext` and loads B's into registers `ra`, `sp`, and `s0` through `s11`. This effectively switches us to B's kernel stack.
- Recall the initial context we built for B. Its `ra` holds the address of `__restore`, and `sp` points to B's user-mode `TrapContext` on B's kernel stack. On the first switch to B, the return through `ra` takes us to `__restore`, which uses the values at `sp` to enter B's user mode.


[![switch](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/switch.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/switch.png)


> In the next OS, we'll use a timer to put a running task on pause!
