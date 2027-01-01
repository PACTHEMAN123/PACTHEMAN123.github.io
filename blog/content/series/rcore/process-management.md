---
title: "rCore — Troodon: Process Management"
weight: 6
date: 2025-02-13T16:59:53+08:00
tags: [Operating-System]
summary: From coroutine switches to process management in rCore, including context switches, child creation, and reaping.
---

#os #proj #rust

[![Troodon process management architecture](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/process-os-detail.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/process-os-detail.png)

# Background

## Coroutines

I already knew a bit about processes and threads, but coroutines were new to me. One way to picture a coroutine is as a user-space thread controlled by its caller.

I found a couple of helpful articles.
[Introduction to Coroutines](https://yearn.xyz/posts/techs/%E5%8D%8F%E7%A8%8B/)

[Stackful and Stackless Coroutines](https://blog.csdn.net/weixin_43705457/article/details/106924435)

Coroutines can share a single thread. In asynchronous workloads with lots of I/O, for example, one coroutine voluntarily yields the thread so another can run. This cooperation is where the name comes from. The OS can preempt a thread, while a coroutine chooses when to yield. You can even think of an ordinary function as a special kind of coroutine that only yields at the very end.

# Implementation

> I'm running short on time, so I'll trace the main ideas here. I won't be able to dig into every line of code.

## Building blocks for process management

Our goal is to manage processes with `fork` and `exec`. Here's the groundwork we've laid.
### Linking and loading applications by name

See the build script, the assembly code, and `loader.rs`.

### Process identifiers

```rust
pub struct PidHandle(pub usize);
```

The design is much like `FrameTracker`. We also have the following allocator.

```rust
struct PidAllocator {
    current: usize,
    recycled: Vec<usize>,
}
```

It allocates and recycles PIDs.

Previously we used `app_id` to manage each application's kernel stack in kernel space. The PID now serves that purpose.

```rust
pub struct KernelStack {
    pid: usize,
}
```

The new `KernelStack` structure manages the stack and provides methods to get the address of its top and push values onto it. Creating a kernel stack also sets up the virtual-to-physical mapping. When the stack goes out of scope, `drop` automatically frees its space by calling `remove_area_with_start_vpn` to remove the mapped area.

### Process control block

A process control block (PCB) keeps track of a single process.

```rust
pub struct TaskControlBlock {
    // immutable
    pub pid: PidHandle,
    pub kernel_stack: KernelStack,
    // mutable
    inner: UPSafeCell<TaskControlBlockInner>,
}

pub struct TaskControlBlockInner {
    pub trap_cx_ppn: PhysPageNum,
    pub base_size: usize,
    pub task_cx: TaskContext,
    pub task_status: TaskStatus,
    pub memory_set: MemorySet,
    pub parent: Option<Weak<TaskControlBlock>>,
    pub children: Vec<Arc<TaskControlBlock>>,
    pub exit_code: i32,
}
```

> - `parent` points to the parent process, if any. We use a `Weak` pointer to the parent's task control block so the child doesn't increase the parent's strong reference count.
> - `children` stores an `Arc` pointer to each child's task control block in a vector, making the children easy to find.
> - `trap_cx_ppn` is the physical page number of the frame holding the application's trap context in its address space (see Chapter 4).
> - `base_size` bounds the region containing application data. All such data falls within the first `base_size` bytes of the address space, which helps us track the application's memory footprint.
> - `task_cx` holds the saved task context in the task control block while the task is suspended.

We also implement the following methods on the PCB to manage processes directly.
- `new` creates a process. We only use it for `initproc`.
- `exec` loads and runs another executable.
- `fork` creates a child that's an almost identical copy of the parent.

### Task manager

```rust
pub struct TaskManager {
    ready_queue: VecDeque<Arc<TaskControlBlock>>,
}
```

The task manager maintains a double-ended queue and handles fetching and inserting tasks (PCBs). It uses references to reduce the cost of moving data.

### Processor management

To accommodate multicore environments, we introduce a structure representing a processor.

```rust
pub struct Processor {
    current: Option<Arc<TaskControlBlock>>,
    idle_task_cx: TaskContext,
}
```

> - `idle_task_cx` holds the task context of this processor's idle loop.

The structure provides methods to inspect the current task and switch tasks in and out.

### Switching processes

```rust
pub fn run_tasks() {
    loop {
        let mut processor = PROCESSOR.exclusive_access();
        if let Some(task) = fetch_task() {
            let idle_task_cx_ptr = processor.get_idle_task_cx_ptr();
            // access coming task TCB exclusively
            let mut task_inner = task.inner_exclusive_access();
            let next_task_cx_ptr = &task_inner.task_cx as *const TaskContext;
            task_inner.task_status = TaskStatus::Running;
            // stop exclusively accessing coming task TCB manually
            drop(task_inner);
            processor.current = Some(task);
            // stop exclusively accessing processor manually
            drop(processor);
            unsafe {
                __switch(
                    idle_task_cx_ptr,
                    next_task_cx_ptr,
                );
            }
        }
    }
}
```


One design choice I find interesting is the intermediate switch to the idle loop. We switch from the current task to the idle loop and from there to the next task. This keeps the scheduling work off each process's kernel stack.

> The incoming and outgoing processes each use their own kernel stacks, while the scheduler uses the boot stack from kernel initialization. Scheduling data stays off the processes' stacks, and the outgoing process's trap handler doesn't need to know how scheduling works. Once it decides to switch out, it just calls `schedule`. This gives each execution path a clearer job at the cost of extra overhead.

```rust
pub fn schedule(switched_task_cx_ptr: *mut TaskContext) {
    let mut processor = PROCESSOR.exclusive_access();
    let idle_task_cx_ptr = processor.get_idle_task_cx_ptr();
    drop(processor);
    unsafe {
        __switch(
            switched_task_cx_ptr,
            idle_task_cx_ptr,
        );
    }
}
```

Putting it together, a process switch works like this.
- The time slice expires or the application yields, trapping into the kernel.
- The kernel calls `schedule` to switch to the idle loop.
- The idle loop resumes just after the last switch and starts another iteration of `run_tasks`.
- The idle loop switches to the next process, which returns from kernel mode to user mode and continues running.

## How process management works

### Creating the initial process

```rust
// impl TaskControlBlock
pub fn new(elf_data: &[u8]) -> Self {
    // memory_set with elf program headers/trampoline/trap context/user stack
    let (memory_set, user_sp, entry_point) = MemorySet::from_elf(elf_data);
    let trap_cx_ppn = memory_set
        .translate(VirtAddr::from(TRAP_CONTEXT).into())
        .unwrap()
        .ppn();
    // alloc a pid and a kernel stack in kernel space
    let pid_handle = pid_alloc();
    let kernel_stack = KernelStack::new(&pid_handle);
    let kernel_stack_top = kernel_stack.get_top();
    // push a task context which goes to trap_return to the top of kernel stack
    let task_control_block = Self {
        pid: pid_handle,
        kernel_stack,
        inner: unsafe { UPSafeCell::new(TaskControlBlockInner {
            trap_cx_ppn,
            base_size: user_sp,
            task_cx: TaskContext::goto_trap_return(kernel_stack_top),
            task_status: TaskStatus::Ready,
            memory_set,
            parent: None,
            children: Vec::new(),
            exit_code: 0,
        })},
    };
    // prepare TrapContext in user space
    let trap_cx = task_control_block.inner_exclusive_access().get_trap_cx();
    *trap_cx = TrapContext::app_init_context(
        entry_point,
        user_sp,
        KERNEL_SPACE.exclusive_access().token(),
        kernel_stack_top,
        trap_handler as usize,
    );
    task_control_block
}
```

- Parse the executable for `initproc` and build its user address space.
- Locate the `TrapContext` in that address space.
- Allocate a PID and use it to obtain the kernel stack and the address of its top.
- Initialize the PCB.
- Initialize the `TrapContext` in the user address space, including the entry point.

### Process scheduling

We've already seen the general flow. Let's look at the interface we call just before `schedule`.

```rust
pub fn suspend_current_and_run_next() {
    // There must be an application running.
    let task = take_current_task().unwrap();

    // ---- access current TCB exclusively
    let mut task_inner = task.inner_exclusive_access();
    let task_cx_ptr = &mut task_inner.task_cx as *mut TaskContext;
    // Change status to Ready
    task_inner.task_status = TaskStatus::Ready;
    drop(task_inner);
    // ---- stop exclusively accessing current PCB

    // push back to ready queue.
    add_task(task);
    // jump to scheduling cycle
    schedule(task_cx_ptr);
}
```

Notice that we have to *take* the PCB out of the processor's current-task slot and put it back on the ready queue.

### Creating processes

The kernel creates `initproc` directly. For everything else, we use `fork` to create processes and `exec` to run new programs in them.

Let's start with `fork`. We first added `from_existed_user` to `MemorySet` to construct a new address space from an existing one.

```rust
impl TaskControlBlock {
    pub fn fork(self: &Arc<TaskControlBlock>) -> Arc<TaskControlBlock> {
        // ---- access parent PCB exclusively
        let mut parent_inner = self.inner_exclusive_access();
        // copy user space(include trap context)
        let memory_set = MemorySet::from_existed_user(
            &parent_inner.memory_set
        );
        let trap_cx_ppn = memory_set
            .translate(VirtAddr::from(TRAP_CONTEXT).into())
            .unwrap()
            .ppn();
        // alloc a pid and a kernel stack in kernel space
        let pid_handle = pid_alloc();
        let kernel_stack = KernelStack::new(&pid_handle);
        let kernel_stack_top = kernel_stack.get_top();
        let task_control_block = Arc::new(TaskControlBlock {
            pid: pid_handle,
            kernel_stack,
            inner: unsafe { UPSafeCell::new(TaskControlBlockInner {
                trap_cx_ppn,
                base_size: parent_inner.base_size,
                task_cx: TaskContext::goto_trap_return(kernel_stack_top),
                task_status: TaskStatus::Ready,
                memory_set,
                parent: Some(Arc::downgrade(self)),
                children: Vec::new(),
                exit_code: 0,
            })},
        });
        // add child
        parent_inner.children.push(task_control_block.clone());
        // modify kernel_sp in trap_cx
        // **** access children PCB exclusively
        let trap_cx = task_control_block.inner_exclusive_access().get_trap_cx();
        trap_cx.kernel_sp = kernel_stack_top;
        // return
        task_control_block
        // ---- stop exclusively accessing parent/children PCB automatically
    }
}
```

`fork` looks a lot like `new`. The clever part is that copying the address space also copies the `TrapContext`. Recall that in the previous chapter we placed it at a fixed virtual address in the user address space. When the kernel returns to user mode in the child, execution picks up just after the call to `fork`, with the state copied at the time of the call.

How do we get `fork` to return different values in the parent and child?

```rust
pub fn sys_fork() -> isize {
    let current_task = current_task().unwrap();
    let new_task = current_task.fork();
    let new_pid = new_task.pid.0;
    // modify trap context of new_task, because it returns immediately after switching
    let trap_cx = new_task.inner_exclusive_access().get_trap_cx();
    // we do not have to move to next instruction since we have done it before
    // for child process, fork returns 0
    trap_cx.x[10] = 0;  //x[10] is a0 reg
    // add new task to scheduler
    add_task(new_task);
    new_pid as isize
}
```

We set the child's system call return value explicitly by modifying its `TrapContext`.

Next, let's look at `exec`.

> The `exec` system call replaces the contents of a process's application address space with code and data from a new ELF executable and starts running it.

```rust
impl TaskControlBlock {
    pub fn exec(&self, elf_data: &[u8]) {
        // memory_set with elf program headers/trampoline/trap context/user stack
        let (memory_set, user_sp, entry_point) = MemorySet::from_elf(elf_data);
        let trap_cx_ppn = memory_set
            .translate(VirtAddr::from(TRAP_CONTEXT).into())
            .unwrap()
            .ppn();

        // **** access inner exclusively
        let mut inner = self.inner_exclusive_access();
        // substitute memory_set
        inner.memory_set = memory_set;
        // update trap_cx ppn
        inner.trap_cx_ppn = trap_cx_ppn;
        // initialize trap_cx
        let trap_cx = inner.get_trap_cx();
        *trap_cx = TrapContext::app_init_context(
            entry_point,
            user_sp,
            KERNEL_SPACE.exclusive_access().token(),
            self.kernel_stack.get_top(),
            trap_handler as usize,
        );
        // **** stop exclusively accessing inner automatically
    }
}
```

We build a new address space directly from the ELF file. When the old address space reaches the end of its lifetime, its RAII-style cleanup automatically frees the physical pages it owned. We also reinitialize the `TrapContext` much as we did in `new`. The `TaskContext` can stay as it is because this is still the same process.

```rust
// os/src/syscall/process.rs

pub fn sys_exec(path: *const u8) -> isize {
    let token = current_user_token();
    let path = translated_str(token, path);
    if let Some(data) = get_app_data_by_name(path.as_str()) {
        let task = current_task().unwrap();
        task.exec(data);
        0
    } else {
        -1
    }
}
```

Why do we need `translated_str`? The path to the target executable is a string in user space. To read it in kernel mode, we have to translate its address through the user page table.

A system call can change the location of the `TrapContext`. Our original `trap_handler` overlooked this, so we need to fetch the `TrapContext` again after calling `syscall`.

### Process exit

Both `sys_exit` and application faults lead to `exit_current_and_run_next`.

```rust
// os/src/task/mod.rs

pub fn exit_current_and_run_next(exit_code: i32) {
    // take from Processor
    let task = take_current_task().unwrap();
    // **** access current TCB exclusively
    let mut inner = task.inner_exclusive_access();
    // Change status to Zombie
    inner.task_status = TaskStatus::Zombie;
    // Record exit code
    inner.exit_code = exit_code;
    // do not move to its parent but under initproc

    // ++++++ access initproc TCB exclusively
    {
        let mut initproc_inner = INITPROC.inner_exclusive_access();
        for child in inner.children.iter() {
            child.inner_exclusive_access().parent = Some(Arc::downgrade(&INITPROC));
            initproc_inner.children.push(child.clone());
        }
    }
    // ++++++ stop exclusively accessing parent PCB

    inner.children.clear();
    // deallocate user space
    inner.memory_set.recycle_data_pages();
    drop(inner);
    // **** stop exclusively accessing current PCB
    // drop task manually to maintain rc correctly
    drop(task);
    // we do not have to save task context
    let mut _unused = TaskContext::zero_init();
    schedule(&mut _unused as *mut _);
}
```

- Take the current process out of the processor and mark it as a zombie.
> We set the state in the process control block to `TaskStatus::Zombie` so the parent can reap the process later with `waitpid`.
- Reparent all of the exiting process's children to `initproc`.
- Reclaim the application's address-space data early.
- We no longer need to save the current `TaskContext` at its original address because we'll never come back.

The parent finishes reclaiming the child's resources.

```rust
/// If there is not a child process whose pid is same as given, return -1.
/// Else if there is a child process but it is still running, return -2.
pub fn sys_waitpid(pid: isize, exit_code_ptr: *mut i32) -> isize {
    let task = current_task().unwrap();
    // find a child process

    // ---- access current TCB exclusively
    let mut inner = task.inner_exclusive_access();
    if inner.children
        .iter()
        .find(|p| {pid == -1 || pid as usize == p.getpid()})
        .is_none() {
        return -1;
        // ---- stop exclusively accessing current PCB
    }
    let pair = inner.children
        .iter()
        .enumerate()
        .find(|(_, p)| {
            // ++++ temporarily access child PCB exclusively
            p.inner_exclusive_access().is_zombie() && (pid == -1 || pid as usize == p.getpid())
            // ++++ stop exclusively accessing child PCB
        });
    if let Some((idx, _)) = pair {
        let child = inner.children.remove(idx);
        // confirm that child will be deallocated after removing from children list
        assert_eq!(Arc::strong_count(&child), 1);
        let found_pid = child.getpid();
        // ++++ temporarily access child TCB exclusively
        let exit_code = child.inner_exclusive_access().exit_code;
        // ++++ stop exclusively accessing child PCB
        *translated_refmut(inner.memory_set.token(), exit_code_ptr) = exit_code;
        found_pid as isize
    } else {
        -2
    }
    // ---- stop exclusively accessing current PCB automatically
}
```

> - Line 29 verifies that we hold the only remaining strong reference to the child's PCB. The child is no longer in any process's children vector, the processor, or the task manager. When this reference goes out of scope at the end of the block, the strong count drops to zero and all remaining resources are reclaimed. These include the kernel stack, the PID, and the physical frames holding the application's page tables.
> - Line 34 writes to the current process's user address space. The parent supplied only a pointer to the location where it wants the child's return value. Inside `translated_refmut`, we have to walk the page table to find the physical memory location where we should write `exit_code`. The implementation in `os/src/mm/page_table.rs` is straightforward, so I'll leave it there.
