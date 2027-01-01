---
title: "rCore — Ankylosaurus: Address Spaces and Sv39 Paging"
weight: 5
date: 2025-02-06T09:20:12+08:00
tags: [Operating-System]
summary: How rCore allocates physical frames, translates virtual addresses, and builds process address spaces with RISC-V Sv39 page tables.
---

#proj #os #rust

# Architecture

[![Address space OS architecture](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/addr-space-os-detail.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/addr-space-os-detail.png)

# Development plan

The amount of code jumps considerably in this chapter, so I want to record the order in which we add the new pieces.
- Adapt applications to use virtual addresses.
- Add dynamic memory allocation in `heap_allocator.rs`.
- Implement address conversions in `address.rs`.
- Build page tables in `page_table.rs`.

# Background

## Rust

### Fixed-size allocation

A local variable may live on the stack in the current function's stack frame. A global variable typically lives in a data section. In both cases the compiler knows the size of the variable in bytes at compile time. It can reserve a fixed amount of memory and assign the variable a fixed position within its stack frame or data section.

### Dynamic allocation

Dynamic allocation gives us flexibility in both memory use and object lifetimes at little extra cost. We can create an object whose lifetime extends beyond a function call without keeping it around for the entire program. In C, for example, an object lives on the heap from the moment `malloc` returns a pointer to it until we release it with `free`. To keep using the data across function calls, we pass a small handle, often a pointer, as an argument or return value. The cost of copying that handle is negligible.

### Heap data structures in Rust

[![Rust containers](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/rust-containers.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/rust-containers.png)

- Raw pointers (`*const T` and `*mut T`) are much like ordinary C or C++ pointers (`T*`). The compiler makes only basic mutability checks, such as rejecting writes through a read-only pointer. Dereferencing a raw pointer is unsafe and requires an `unsafe` block.
- References (`&T` and `&mut T`) essentially identify a region of memory.
- Smart pointers also carry information about the region they point to.

## How software manages mappings

[Memory Virtualization](/blogs/series/operating-systems/memory-virtualization/)

### Managing page tables

The OS has two responsibilities here.
- **Physical frames.** Allocate and reclaim them.
- **Multilevel page tables.** Manage individual nodes and maintain the mappings.

### Mapped areas

A mapped area is a contiguous range of usable virtual addresses. The MMU can translate addresses in that range by walking the multilevel page table. All the virtual pages in the area use the same mapping scheme for physical frames and share attributes such as read, write, and execute permissions.

### Address spaces

An **address space** is a collection of related mapped areas that needn't be contiguous. Typically, these areas form the virtual memory of a running program, which we call a task for now and will later call a process. The program can directly access only the code and data in its own virtual address space. This is what we mean when we talk about a task's address space or the kernel's address space.

## Hardware support for address translation

### Memory management register

With the MMU initially disabled, the CPU passes addresses directly to the memory controller as physical addresses at every privilege level. We can enable paging by writing to the S-mode CSR called `satp`. The CPU then treats S-mode and U-mode memory accesses as virtual. The MMU must translate each virtual address to a physical one before accessing memory. We can keep M-mode accesses physical.

Here's how the fields of `satp` are laid out.

[![Fields of the satp register](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/satp.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/satp.png)

- `MODE` selects the page table scheme the CPU uses.
- `ASID` is the address space identifier. We haven't introduced processes yet, so we can ignore it for now.
- `PPN` holds the physical page number of the root page table. Given a virtual page number, the CPU can start at the root of the three-level page table and follow the entries to a physical page number.

With `MODE` set to 0, memory accesses use physical addresses. Setting it to 8 enables Sv39 paging. S-mode and U-mode accesses then use 39-bit virtual addresses. A successful MMU translation produces a 56-bit physical address for the memory access. A failed translation raises an exception, which is how paging enforces memory protection.

### Sv39 address translation

[![Sv39 address translation](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/sv39-full.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/sv39-full.png)


### TLB

When the kernel changes `satp` to switch to a page table with different mappings, cached translations may be stale. In our kernel we execute `sfence.vma` immediately after writing `satp` to flush the entire TLB.

Changing a page table entry by hand also changes a mapping without automatically refreshing the TLB. Again we can use `sfence.vma` to flush the entire TLB. We can also supply a virtual address as an operand to restrict the flush to the mapping for that address.

## Summary

Here's how I think about the division of work in virtual-to-physical address translation.
- Software maintains the mappings through page tables and address spaces.
- Hardware performs the translation. The MMU walks the page tables, and the TLB caches translations.

# Implementation

## Dynamic allocation

Let's start with `heap_allocator.rs`.

```rust

use crate::config::KERNEL_HEAP_SIZE;
use buddy_system_allocator::LockedHeap;

#[global_allocator]
/// heap allocator instance
static HEAP_ALLOCATOR: LockedHeap = LockedHeap::empty();

#[alloc_error_handler]
/// panic when heap allocation error occurs
pub fn handle_alloc_error(layout: core::alloc::Layout) -> ! {
    panic!("Heap allocation error, layout = {:?}", layout);
}
```

The `#[global_allocator]` attribute selects a global allocator. Rust programs with a standard runtime typically use the system heap allocator by default. This attribute lets us supply a custom allocator instead. We're using a buddy allocator.

The `#[alloc_error_handler]` attribute marks the function that handles heap allocation failures, such as a failed allocation while growing a `Vec`. Its `core::alloc::Layout` argument describes the requested size and alignment. We use `panic!` to report the error and trigger a panic. The return type `!` means the function never returns. Execution terminates or proceeds to error handling.

```rust
/// heap space ([u8; KERNEL_HEAP_SIZE])
static mut HEAP_SPACE: [u8; KERNEL_HEAP_SIZE] = [0; KERNEL_HEAP_SIZE];

/// initiate heap allocator
pub fn init_heap() {
    unsafe {
        HEAP_ALLOCATOR
            .lock()
            .init(HEAP_SPACE.as_ptr() as usize, KERNEL_HEAP_SIZE);
    }
}
```

Notice that we reserve the heap itself statically. The allocator gives the OS dynamic allocation within that space.

## Working with physical memory

The implementation in `frame_allocator.rs` **manages physical memory**.

- `FrameTracker` is an RAII object whose lifetime matches the allocation of the physical frame it tracks. It stores the frame's physical page number (PPN) and lets us operate on that frame.

```rust
/// manage a frame which has the same lifecycle as the tracker
pub struct FrameTracker {
    pub ppn: PhysPageNum,
}

impl FrameTracker {
    pub fn new(ppn: PhysPageNum) -> Self {
        // page cleaning
        let bytes_array = ppn.get_bytes_array();
        for i in bytes_array {
            *i = 0;
        }
        Self { ppn }
    }
}

impl Drop for FrameTracker {
    fn drop(&mut self) {
        frame_dealloc(self.ppn);
    }
}
```

- `StackFrameAllocator` manages a range of physical memory. We initialize it with the two ends of the range. `current` marks the beginning of the unused region and `end` marks its end. The `recycled` collection holds previously allocated PPNs that have been freed. *Here's where we use the heap data structures from earlier.*

The `FrameAllocator` trait defines the following methods.

```rust
/// an implementation for frame allocator
pub struct StackFrameAllocator {
    current: usize,
    end: usize,
    recycled: Vec<usize>,
}

impl StackFrameAllocator {
    pub fn init(&mut self, l: PhysPageNum, r: PhysPageNum) {
        self.current = l.0;
        self.end = r.0;
    }
}
impl FrameAllocator for StackFrameAllocator {
    fn new() -> Self {
        Self {
            current: 0,
            end: 0,
            recycled: Vec::new(),
        }
    }
    fn alloc(&mut self) -> Option<PhysPageNum> {
        if let Some(ppn) = self.recycled.pop() {
            Some(ppn.into())
        } else if self.current == self.end {
            None
        } else {
            self.current += 1;
            Some((self.current - 1).into())
        }
    }
    fn dealloc(&mut self, ppn: PhysPageNum) {
        let ppn = ppn.0;
        // validity check
        if ppn >= self.current || self.recycled.iter().any(|&v| v == ppn) {
            panic!("Frame ppn={:#x} has not been allocated!", ppn);
        }
        // recycle
        self.recycled.push(ppn);
    }
}
```

We also need an interface to `StackFrameAllocator` that other code, including `FrameTracker`, can use.

```rust
type FrameAllocatorImpl = StackFrameAllocator;

lazy_static! {
    /// frame allocator instance through lazy_static!
    pub static ref FRAME_ALLOCATOR: UPSafeCell<FrameAllocatorImpl> =
        unsafe { UPSafeCell::new(FrameAllocatorImpl::new()) };
}

/// initiate the frame allocator using `ekernel` and `MEMORY_END`
pub fn init_frame_allocator() {
    extern "C" {
        fn ekernel();
    }
    FRAME_ALLOCATOR.exclusive_access().init(
        PhysAddr::from(ekernel as usize).ceil(),
        PhysAddr::from(MEMORY_END).floor(),
    );
}

/// allocate a frame
pub fn frame_alloc() -> Option<FrameTracker> {
    FRAME_ALLOCATOR
        .exclusive_access()
        .alloc()
        .map(FrameTracker::new)
}

/// deallocate a frame
fn frame_dealloc(ppn: PhysPageNum) {
    FRAME_ALLOCATOR.exclusive_access().dealloc(ppn);
}
```

We create a global variable called `FRAME_ALLOCATOR`.

This module exposes three functions.
- `init_frame_allocator` initializes the physical frame allocator with `ekernel` and the end of physical memory.

We can find `ekernel` in `linker-qemu.ld`. I'm still unsure about the preceding part.

- `frame_alloc` finds an unused or recycled physical frame, initializes it, and returns it wrapped in a `FrameTracker`.
- `frame_dealloc` checks that the PPN is valid and adds it to the recycling pool. In practice, clients don't call this function directly. Once a caller gets a `FrameTracker` from `frame_alloc`, it keeps that RAII object alive for as long as it needs the frame. When the tracker goes out of scope, its `drop` method automatically calls `frame_dealloc`.

## Page tables

### Estimating memory usage

The Sv39 page table is essentially a trie.

Let's work out its memory footprint. Each page table node takes 4 KiB.
- A third-level node covers 512 × 4 KiB = 2 MiB.
- A second-level node covers 512² × 4 KiB = 1 GiB.

For a contiguous, aligned region of T bytes, the space for the lower two levels of the page table is approximately
`4 KiB × (ceil(T / 2 MiB) + ceil(T / 1 GiB))`, which is close to `T / 512` for large T.

### PPN & VPN

`address.rs` brings together operations on physical and virtual page numbers (PPNs and VPNs). It also has a design I really like, `VPNRange`.

The module defines four types.
- `PhysAddr`
- `VirtAddr`
- `PhysPageNum`
- `VirtPageNum`

Here's what we can do with them.
- Convert each type to and from its raw numeric representation (`usize`).
- Convert between the corresponding `Num` and `Addr` types.
- Use `floor`, `ceil`, `page_offset`, and `aligned` on both address types to work with page boundaries.

```rust
impl From<VirtAddr> for usize {
    fn from(v: VirtAddr) -> Self {
        if v.0 >= (1 << (VA_WIDTH_SV39 - 1)) {
            v.0 | (!((1 << VA_WIDTH_SV39) - 1))
        } else {
            v.0
        }
    }
}
```

This conversion from `VirtAddr` to `usize` gave me pause. When the top bit of the `VA_WIDTH_SV39`-bit address is set, the mask has ones above that width and zeros inside it. The bitwise OR fills the upper bits with ones while preserving the original address bits. Otherwise the address passes through unchanged.

```rust
impl VirtPageNum {
    pub fn indexes(&self) -> [usize; 3] {
        let mut vpn = self.0;
        let mut idx = [0usize; 3];
        for i in (0..3).rev() {
            idx[i] = vpn & 511;
            vpn >>= 9;
        }
        idx
    }
}
```

We use this method to extract the three indices from a VPN, one for each level of the page table.

```rust
impl PhysPageNum {
    pub fn get_pte_array(&self) -> &'static mut [PageTableEntry] {
        let pa: PhysAddr = (*self).into();
        unsafe { core::slice::from_raw_parts_mut(pa.0 as *mut PageTableEntry, 512) }
    }
    pub fn get_bytes_array(&self) -> &'static mut [u8] {
        let pa: PhysAddr = (*self).into();
        unsafe { core::slice::from_raw_parts_mut(pa.0 as *mut u8, 4096) }
    }
    pub fn get_mut<T>(&self) -> &'static mut T {
        let pa: PhysAddr = (*self).into();
        unsafe { (pa.0 as *mut T).as_mut().unwrap() }
    }
}
```

These methods give us several ways to view a physical page.
- Treat it as a page table node.
- Treat it as an array of bytes.
- Get a mutable reference to data in the page. Note that a return type of `&'static mut` promises a reference that can remain valid for the program's entire lifetime.

```rust
/// a simple range structure for type T
pub struct SimpleRange<T>
where
    T: StepByOne + Copy + PartialEq + PartialOrd + Debug,
{
    l: T,
    r: T,
}
impl<T> SimpleRange<T>
where
    T: StepByOne + Copy + PartialEq + PartialOrd + Debug,
{
    pub fn new(start: T, end: T) -> Self {
        assert!(start <= end, "start {:?} > end {:?}!", start, end);
        Self { l: start, r: end }
    }
    pub fn get_start(&self) -> T {
        self.l
    }
    pub fn get_end(&self) -> T {
        self.r
    }
}

impl<T> IntoIterator for SimpleRange<T>
where
    T: StepByOne + Copy + PartialEq + PartialOrd + Debug,
{
    type Item = T;
    type IntoIter = SimpleRangeIterator<T>;
    fn into_iter(self) -> Self::IntoIter {
        SimpleRangeIterator::new(self.l, self.r)
    }
}
```

- `SimpleRange`
This represents a range whose start and end both have the generic type `T`. The trait bounds require `T` to implement `StepByOne`, `Copy`, `PartialEq`, `PartialOrd`, and `Debug`.

Finally, we have a conversion from `SimpleRange` to `SimpleRangeIterator`.

- `SimpleRangeIterator`
It lets us iterate over a `SimpleRange`.

```rust
/// iterator for the simple range structure
pub struct SimpleRangeIterator<T>
where
    T: StepByOne + Copy + PartialEq + PartialOrd + Debug,
{
    current: T,
    end: T,
}
impl<T> SimpleRangeIterator<T>
where
    T: StepByOne + Copy + PartialEq + PartialOrd + Debug,
{
    pub fn new(l: T, r: T) -> Self {
        Self { current: l, end: r }
    }
}
impl<T> Iterator for SimpleRangeIterator<T>
where
    T: StepByOne + Copy + PartialEq + PartialOrd + Debug,
{
    type Item = T;
    fn next(&mut self) -> Option<Self::Item> {
        if self.current == self.end {
            None
        } else {
            let t = self.current;
            self.current.step();
            Some(t)
        }
    }
}

/// a simple range structure for virtual page number
pub type VPNRange = SimpleRange<VirtPageNum>;
```

So far we've only implemented the iterator's single-step increment for `VirtPageNum`.

```rust
pub trait StepByOne {
    fn step(&mut self);
}
impl StepByOne for VirtPageNum {
    fn step(&mut self) {
        self.0 += 1;
    }
}
```

All in all, `address.rs` gives us a convenient set of operations on PPNs and VPNs for the rest of the kernel.

### How page tables work

The page table implementation lives in `page_table.rs`.

- `PageTableEntry` represents a page table entry (PTE). Its methods encapsulate the bit operations needed to extract information from the entry.

- Here's the `PageTable` structure.

```rust
/// page table structure
pub struct PageTable {
    root_ppn: PhysPageNum,
    frames: Vec<FrameTracker>,
}
```

We store the base of the page table in `root_ppn`. The `frames` vector tracks the physical frames allocated for the page table's nodes as we add mappings. Let's go through the methods one at a time.

```rust
/// Assume that it won't oom when creating/mapping.
impl PageTable {
    pub fn new() -> Self {
        let frame = frame_alloc().unwrap();
        PageTable {
            root_ppn: frame.ppn,
            frames: vec![frame],
        }
    }
```

To create a page table, we allocate a physical frame, make it the root, and put its tracker in `frames`. *This is what I meant in the discussion of `frame_allocator.rs` about the caller keeping the allocation alive.*

```rust
	/// Temporarily used to get arguments from user space.
    pub fn from_token(satp: usize) -> Self {
        Self {
            root_ppn: PhysPageNum::from(satp & ((1usize << 44) - 1)),
            frames: Vec::new(),
        }
    }
```

The helper `from_token` constructs a temporary `PageTable` for walking a page table manually. It needs only the physical page number of the root node, extracted from the supplied `satp` token. Its `frames` vector is empty because it owns none of the underlying resources.

```rust
	fn find_pte_create(&mut self, vpn: VirtPageNum) -> Option<&mut PageTableEntry> {
        let idxs = vpn.indexes();
        let mut ppn = self.root_ppn;
        let mut result: Option<&mut PageTableEntry> = None;
        for (i, idx) in idxs.iter().enumerate() {
            let pte = &mut ppn.get_pte_array()[*idx];
            if i == 2 {
                result = Some(pte);
                break;
            }
            if !pte.is_valid() {
                let frame = frame_alloc().unwrap();
                *pte = PageTableEntry::new(frame.ppn, PTEFlags::V);
                self.frames.push(frame);
            }
            ppn = pte.ppn();
        }
        result
    }
    fn find_pte(&self, vpn: VirtPageNum) -> Option<&mut PageTableEntry> {
        let idxs = vpn.indexes();
        let mut ppn = self.root_ppn;
        let mut result: Option<&mut PageTableEntry> = None;
        for (i, idx) in idxs.iter().enumerate() {
            let pte = &mut ppn.get_pte_array()[*idx];
            if i == 2 {
                result = Some(pte);
                break;
            }
            if !pte.is_valid() {
                return None;
            }
            ppn = pte.ppn();
        }
        result
    }
```

Both methods look up a PTE by VPN. One of them creates missing intermediate nodes as it walks the table (see the `!pte.is_valid()` branch). The variable `i` is the page table level and `idx` is the index at that level.

When we update a PTE, we must set the V bit to 1 as well as writing the physical page number. Otherwise the hardware walker treats the entry as invalid and raises a page fault before it can descend any further.

Both methods return a mutable reference to the PTE when successful.

```rust
	#[allow(unused)]
    pub fn map(&mut self, vpn: VirtPageNum, ppn: PhysPageNum, flags: PTEFlags) {
        let pte = self.find_pte_create(vpn).unwrap();
        assert!(!pte.is_valid(), "vpn {:?} is mapped before mapping", vpn);
        *pte = PageTableEntry::new(ppn, flags | PTEFlags::V);
    }
    #[allow(unused)]
    pub fn unmap(&mut self, vpn: VirtPageNum) {
        let pte = self.find_pte(vpn).unwrap();
        assert!(pte.is_valid(), "vpn {:?} is invalid before unmapping", vpn);
        *pte = PageTableEntry::empty();
    }
```

Next comes the mapping operation. In `map`, notice that `find_pte_create`
leaves a newly allocated third-level PTE invalid. A valid entry at this level means the virtual page already has a mapping, so trying to map it again should trigger an error.

```rust
	pub fn translate(&self, vpn: VirtPageNum) -> Option<PageTableEntry> {
        self.find_pte(vpn).map(|pte| *pte)
    }
    pub fn token(&self) -> usize {
        8usize << 60 | self.root_ppn.0
    }
```

`translate` calls `find_pte` and returns a copy of the entry if it finds one, or `None` otherwise. When we want to look up a mapping in a page table other than the active one, we can construct a temporary table with `PageTable::from_token` and call its `translate` method.

```rust
/// translate a pointer to a mutable u8 Vec through page table
pub fn translated_byte_buffer(token: usize, ptr: *const u8, len: usize) -> Vec<&'static mut [u8]> {
    let page_table = PageTable::from_token(token);
    let mut start = ptr as usize;
    let end = start + len;
    let mut v = Vec::new();
    while start < end {
        let start_va = VirtAddr::from(start);
        let mut vpn = start_va.floor();
        let ppn = page_table.translate(vpn).unwrap().ppn();
        vpn.step();
        let mut end_va: VirtAddr = vpn.into();
        end_va = end_va.min(VirtAddr::from(end));
        if end_va.page_offset() == 0 {
            v.push(&mut ppn.get_bytes_array()[start_va.page_offset()..]);
        } else {
            v.push(&mut ppn.get_bytes_array()[start_va.page_offset()..end_va.page_offset()]);
        }
        start = end_va.into();
    }
    v
}
```

This function gives the kernel access to user-space data. It walks the user's page table and constructs references to byte slices spanning the requested address range.

## Address spaces

### Mapped areas

```rust
/// map area structure, controls a contiguous piece of virtual memory
pub struct MapArea {
    vpn_range: VPNRange,
    data_frames: BTreeMap<VirtPageNum, FrameTracker>,
    map_type: MapType,
    map_perm: MapPermission,
}
```

The basic structure contains the following fields.
- The range of virtual addresses to map.
- A mapping from virtual pages to physical frames. Again, we rely on the RAII behavior of `FrameTracker` to keep the frames alive.
- The mapping type, either identity mapping or separately allocated frames.
- The area's U/R/W/X permissions.

There are also methods for mapping and unmapping pages. Iteration over `VPNRange` makes these particularly elegant.

### Address spaces


```rust
pub struct MemorySet {
    page_table: PageTable,
    areas: Vec<MapArea>,
}
```

The structure has two parts.
- The page table for this address space
- The collection of logical segments in this address space

Let’s look at the methods.

```rust
// impl MemorySet
	fn push(&mut self, mut map_area: MapArea, data: Option<&[u8]>) {
        map_area.map(&mut self.page_table);
        if let Some(data) = data {
            map_area.copy_data(&self.page_table, data);
        }
        self.areas.push(map_area);
    }
```

We use the page table to map the logical segment `map_area`. If there’s data to load, we copy it into the segment. Then we add the segment to `areas`.

```rust
/// Assume that no conflicts.
    pub fn insert_framed_area(
        &mut self,
        start_va: VirtAddr,
        end_va: VirtAddr,
        permission: MapPermission,
    ) {
        self.push(
            MapArea::new(start_va, end_va, MapType::Framed, permission),
            None,
        );
    }
```

Calling `push` is a neat way to map a segment and add it to the collection. I think `insert_framed_area` is meant for external callers. Inside `MemorySet`, we use `push` directly for finer control.

```rust
/// Mention that trampoline is not collected by areas.
    fn map_trampoline(&mut self) {
        self.page_table.map(
            VirtAddr::from(TRAMPOLINE).into(),
            PhysAddr::from(strampoline as usize).into(),
            PTEFlags::R | PTEFlags::X,
        );
    }
```

Both the user and kernel address spaces need the **trampoline**.

Once paging is enabled, kernel code and application code each see their own virtual address space. In both, the same assembly code sits on the highest virtual page. The code switches address spaces as it runs, hence the name “trampoline page.”

There’s a brief **special case** when a trap occurs. The CPU has already entered supervisor mode, but it’s still fetching instructions and accessing data in the application’s virtual address space. How can it keep executing instructions across the switch? The trampoline occupies the same virtual page in both address spaces, and both page tables map it to the same physical frame containing the assembly code. When `__alltraps` or `__restore` switches address spaces, the page containing the switching instructions has exactly the same mapping on either side. That’s why **execution can continue uninterrupted across the address space switch**.

```ld
# in trap.S
    .section .text.trampoline
    .globl __alltraps
    .globl __restore
    .align 2
__alltraps:
...

# in linker-qemu.ld
	.text : {
        *(.text.entry)
        . = ALIGN(4K);
        strampoline = .;
        *(.text.trampoline);
        . = ALIGN(4K);
        *(.text .text.*)
    }
```



#### Kernel address space
[![../_images/kernel-as-high.png](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/kernel-as-high.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/kernel-as-high.png)

[![../_images/kernel-as-low.png](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/kernel-as-low.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/kernel-as-low.png)

We group the kernel stacks of all the applications together. Hardware constraints limit us to the highest and lowest 256 GiB of the virtual address range.

We identity-map the four kernel sections, `.text`, `.rodata`, `.data`, and `.bss`, to physical memory. This lets us access them just as we did before enabling paging, without changing the kernel memory layout in `os/src/linker.ld`.

With that layout in mind, we can write `new_kernel` to create the kernel address space.
- Call `map_trampoline`.
- Get the symbol addresses for the other sections from the assembly files.
- Build each logical segment from its address range, permissions, and other attributes, then `push` it into the address space.

```rust
	/// Without kernel stacks.
	pub fn new_kernel() -> Self {
        let mut memory_set = Self::new_bare();
        // map trampoline
        memory_set.map_trampoline();
        // map kernel sections
        println!(".text [{:#x}, {:#x})", stext as usize, etext as usize);
        println!(".rodata [{:#x}, {:#x})", srodata as usize, erodata as usize);
        println!(".data [{:#x}, {:#x})", sdata as usize, edata as usize);
        println!(
            ".bss [{:#x}, {:#x})",
            sbss_with_stack as usize, ebss as usize
        );
        println!("mapping .text section");
        memory_set.push(
            MapArea::new(
                (stext as usize).into(),
                (etext as usize).into(),
                MapType::Identical,
                MapPermission::R | MapPermission::X,
            ),
            None,
        );
        println!("mapping .rodata section");
        memory_set.push(
            MapArea::new(
                (srodata as usize).into(),
                (erodata as usize).into(),
                MapType::Identical,
                MapPermission::R,
            ),
            None,
        );
        println!("mapping .data section");
        memory_set.push(
            MapArea::new(
                (sdata as usize).into(),
                (edata as usize).into(),
                MapType::Identical,
                MapPermission::R | MapPermission::W,
            ),
            None,
        );
        println!("mapping .bss section");
        memory_set.push(
            MapArea::new(
                (sbss_with_stack as usize).into(),
                (ebss as usize).into(),
                MapType::Identical,
                MapPermission::R | MapPermission::W,
            ),
            None,
        );
        println!("mapping physical memory");
        memory_set.push(
            MapArea::new(
                (ekernel as usize).into(),
                MEMORY_END.into(),
                MapType::Identical,
                MapPermission::R | MapPermission::W,
            ),
            None,
        );
        println!("mapping memory-mapped registers");
        for pair in MMIO {
            memory_set.push(
                MapArea::new(
                    (*pair).0.into(),
                    ((*pair).0 + (*pair).1).into(),
                    MapType::Identical,
                    MapPermission::R | MapPermission::W,
                ),
                None,
            );
        }
        memory_set
    }
```

#### User address space

[![../_images/app-as-full.png](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/app-as-full.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/app-as-full.png)

> In Chapter 3, each application needed a different starting address in its linker script so that the code and data of different applications wouldn’t overlap. That was awkward for application developers. With the address space abstraction, we can finally give every application the same starting address. They can all share a single linker script, too.

Here’s how we actually built the applications in the previous chapter.

```makefile
# in user/Makefile
elf: $(APPS)
	@python3 build.py
```

```py
# in user/build.py
import os

base_address = 0x80400000
step = 0x20000
linker = 'src/linker.ld'

app_id = 0
apps = os.listdir('src/bin')
apps.sort()
for app in apps:
    app = app[:app.find('.')]
    lines = []
    lines_before = []
    with open(linker, 'r') as f:
        for line in f.readlines():
            lines_before.append(line)
            line = line.replace(hex(base_address), hex(base_address+step*app_id))
            lines.append(line)
    with open(linker, 'w+') as f:
        f.writelines(lines)
    os.system('cargo build --bin %s --release' % app)
    print('[build.py] application %s start with address %s' %(app, hex(base_address+step*app_id)))
    with open(linker, 'w+') as f:
        f.writelines(lines_before)
    app_id = app_id + 1
```

Essentially, we were changing `base_address` in `linker.ld` by hand before linking each application.

Now that we have virtual memory, we can drop that step and just build the applications. `.cargo/config.toml` already tells the build to use `linker.ld`.

```makefile
elf: $(APPS)
	@cargo build --release
```

```rust
	/// Include sections in elf and trampoline and TrapContext and user stack,
    /// also returns user_sp and entry point.
    pub fn from_elf(elf_data: &[u8]) -> (Self, usize, usize) {
        let mut memory_set = Self::new_bare();
        // map trampoline
        memory_set.map_trampoline();
        // map program headers of elf, with U flag
        let elf = xmas_elf::ElfFile::new(elf_data).unwrap();
        let elf_header = elf.header;
        let magic = elf_header.pt1.magic;
        assert_eq!(magic, [0x7f, 0x45, 0x4c, 0x46], "invalid elf!");
        let ph_count = elf_header.pt2.ph_count();
        let mut max_end_vpn = VirtPageNum(0);
        for i in 0..ph_count {
            let ph = elf.program_header(i).unwrap();
            if ph.get_type().unwrap() == xmas_elf::program::Type::Load {
                let start_va: VirtAddr = (ph.virtual_addr() as usize).into();
                let end_va: VirtAddr = ((ph.virtual_addr() + ph.mem_size()) as usize).into();
                let mut map_perm = MapPermission::U;
                let ph_flags = ph.flags();
                if ph_flags.is_read() {
                    map_perm |= MapPermission::R;
                }
                if ph_flags.is_write() {
                    map_perm |= MapPermission::W;
                }
                if ph_flags.is_execute() {
                    map_perm |= MapPermission::X;
                }
                let map_area = MapArea::new(start_va, end_va, MapType::Framed, map_perm);
                max_end_vpn = map_area.vpn_range.get_end();
                memory_set.push(
                    map_area,
                    Some(&elf.input[ph.offset() as usize..(ph.offset() + ph.file_size()) as usize]),
                );
            }
        }
        // map user stack with U flags
        let max_end_va: VirtAddr = max_end_vpn.into();
        let mut user_stack_bottom: usize = max_end_va.into();
        // guard page
        user_stack_bottom += PAGE_SIZE;
        let user_stack_top = user_stack_bottom + USER_STACK_SIZE;
        memory_set.push(
            MapArea::new(
                user_stack_bottom.into(),
                user_stack_top.into(),
                MapType::Framed,
                MapPermission::R | MapPermission::W | MapPermission::U,
            ),
            None,
        );
        // used in sbrk
        memory_set.push(
            MapArea::new(
                user_stack_top.into(),
                user_stack_top.into(),
                MapType::Framed,
                MapPermission::R | MapPermission::W | MapPermission::U,
            ),
            None,
        );
        // map TrapContext
        memory_set.push(
            MapArea::new(
                TRAP_CONTEXT.into(),
                TRAMPOLINE.into(),
                MapType::Framed,
                MapPermission::R | MapPermission::W,
            ),
            None,
        );
        (
            memory_set,
            user_stack_top,
            elf.header.pt2.entry_point() as usize,
        )
    }
```


The user applications and the kernel end up in a single file. We call `get_app_data` in `loader.rs` to retrieve the ELF file for a particular application. `from_elf` parses it, identifies the logical segments, and sets up the user address space. It returns the application’s address space `memory_set`, the virtual address of the top of its user stack `user_stack_top`, and the entry point read from the ELF file. We’ll use all three to build the application’s task control block.

#### Resizing a memory region

```rust
	#[allow(unused)]
    pub fn shrink_to(&mut self, start: VirtAddr, new_end: VirtAddr) -> bool {
        if let Some(area) = self
            .areas
            .iter_mut()
            .find(|area| area.vpn_range.get_start() == start.floor())
        {
            area.shrink_to(&mut self.page_table, new_end.ceil());
            true
        } else {
            false
        }
    }
    #[allow(unused)]
    pub fn append_to(&mut self, start: VirtAddr, new_end: VirtAddr) -> bool {
        if let Some(area) = self
            .areas
            .iter_mut()
            .find(|area| area.vpn_range.get_start() == start.floor())
        {
            area.append_to(&mut self.page_table, new_end.ceil());
            true
        } else {
            false
        }
    }
```

## Time-sharing across different address spaces

### Traps

Let’s focus on the code that changed.

#### Extending the trap context

```rust
#[repr(C)]
/// trap context structure containing sstatus, sepc and registers
pub struct TrapContext {
    /// general regs[0..31]
    pub x: [usize; 32],
    /// CSR sstatus
    pub sstatus: Sstatus,
    /// CSR sepc
    pub sepc: usize,
    /// Addr of Page Table
    pub kernel_satp: usize,
    /// kernel stack
    pub kernel_sp: usize,
    /// Addr of trap_handler function
    pub trap_handler: usize,
}
```

Rust can optimize the default layout of a struct, so the result may differ from the layout C would use. `#[repr(C)]` tells Rust to follow the C layout rules.

We’ve added three fields.
- `kernel_satp` is the token for the kernel address space. It encodes the physical page number of the kernel’s root page table.
- `kernel_sp` is the virtual address of the top of the current application’s kernel stack in the kernel address space.
- `trap_handler` is the virtual address of the kernel’s trap handler entry point.

All three stay fixed after initialization.

#### Adjusting the jump target

Here’s a problem. Our `trap_handler` function lives outside `TRAMPOLINE`, but `__alltraps` still needs to know where to jump. We solve this by storing the address of `trap_handler` in `TrapContext` ahead of time.

> In the linked memory layout, both the jump instruction in `.text.trampoline` and `trap_handler` are in the code section. The assembler and linker use the layout in `linker-qemu/k210.ld` to assign the jump instruction an address and calculate the offset between the two. A PC-relative jump adds this offset to the current program counter. By the time the instruction executes, though, the kernel has mapped it to the highest virtual page in the address space. Adding the link-time offset to that address won’t get us to the entry point of `trap_handler`.

```
__alltraps:
    csrrw sp, sscratch, sp
    # now sp->*TrapContext in user space, sscratch->user stack
    # save other general purpose registers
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
    # we can use t0/t1/t2 freely, because they have been saved in TrapContext
    csrr t0, sstatus
    csrr t1, sepc
    sd t0, 32*8(sp)
    sd t1, 33*8(sp)
    # read user stack from sscratch and save it in TrapContext
    csrr t2, sscratch
    sd t2, 2*8(sp)
    # load kernel_satp into t0
    ld t0, 34*8(sp)
    # load trap_handler into t1
    ld t1, 36*8(sp)
    # move to kernel_sp
    ld sp, 35*8(sp)
    # switch to kernel space
    csrw satp, t0
    sfence.vma
    # jump to trap_handler
    jr t1
```

Although we’re already in supervisor mode, we still need the application’s address space here. In the previous implementation, `TrapContext` lived on the kernel stack. Now it lives in the **application’s address space**, as shown in the user-space layout above. While that address space is active, we save the context to `TrapContext` and read back the `kernel_satp`, `trap_handler`, and `kernel_sp` values we set at initialization. We then move the stack pointer to the kernel stack, switch to the kernel address space, and jump to `trap_handler` with `jr`, in that order.

```rust
#[no_mangle]
pub fn trap_handler() -> ! {
    set_kernel_trap_entry();
    let cx = current_trap_cx();
    let scause = scause::read();
    let stval = stval::read();
    match scause.cause() {
        ...
    }
    trap_return();
}
```

On entry, we first need to prepare for traps that occur in S-mode. `set_kernel_trap_entry` sets `stvec` to the address of the S-mode trap handler, which currently just panics. The rest of the handler works as before.

Finally, we enter `trap_return` to prepare for the return to user space.

```rust
#[no_mangle]
pub fn trap_return() -> ! {
    set_user_trap_entry();
    let trap_cx_ptr = TRAP_CONTEXT;
    let user_satp = current_user_token();
    extern "C" {
        fn __alltraps();
        fn __restore();
    }
    let restore_va = __restore as usize - __alltraps as usize + TRAMPOLINE;
    unsafe {
        asm!(
            "fence.i",
            "jr {restore_va}",
            restore_va = in(reg) restore_va,
            in("a0") trap_cx_ptr,
            in("a1") user_satp,
            options(noreturn)
        );
    }
    panic!("Unreachable in back_to_user!");
}
```

First, we set `stvec` to `TRAMPOLINE`, the start of the trampoline page.

> We set `stvec` to `TRAMPOLINE`, the start of the page shared by the kernel and application address spaces, instead of using the link-time address of `__alltraps`. Once paging is enabled, the kernel needs to fetch the assembly instructions for `__alltraps` and `__restore` at their virtual addresses on the trampoline page.

`__restore` now takes two arguments, the virtual address of `TrapContext` in user space and the page table token for the application we’re about to run. With both ready, we can jump to `restore_va`.

```
__restore:
    # a0: *TrapContext in user space(Constant); a1: user space token
    # switch to user space
    csrw satp, a1
    sfence.vma
    csrw sscratch, a0
    mv sp, a0
    # now sp points to TrapContext in user space, start restoring based on it
    # restore sstatus/sepc
    ld t0, 32*8(sp)
    ld t1, 33*8(sp)
    csrw sstatus, t0
    csrw sepc, t1
    # restore general purpose registers except x0/sp/tp
    ld x1, 1*8(sp)
    ld x3, 3*8(sp)
    .set n, 5
    .rept 27
        LOAD_GP %n
        .set n, n+1
    .endr
    # back to user stack
    ld sp, 2*8(sp)
    sret
```

This is essentially the reverse of `__alltraps`. We switch to the application’s address space, restore the context using the virtual address of `TrapContext`, and finally return to user mode.

### Tasks

Next, let’s see how multitasking works when tasks have their own address spaces.

#### Extending the task control block

```rust
// os/src/task/task.rs

pub struct TaskControlBlock {
    pub task_status: TaskStatus,
    pub task_cx: TaskContext,
    pub memory_set: MemorySet,
    pub trap_cx_ppn: PhysPageNum,
    #[allow(unused)]
    pub base_size: usize,
    pub heap_bottom: usize,
    pub program_brk: usize,
}
```


> Alongside the application’s address space `memory_set`, we store `trap_cx_ppn`, the physical page number of the frame backing the trap context. The context occupies the second-highest page in the application’s address space. Keeping the frame number handy makes the context easy to access. The `base_size` field records the size of the application’s initial memory region in bytes, from the start of the address space through the end of the user stack.

We could get by without `trap_cx_ppn`, but it does make life easier. The last three fields support dynamic memory allocation within the application through `sbrk`.

#### Task management

```rust
impl TaskControlBlock {
    pub fn get_trap_cx(&self) -> &'static mut TrapContext {
        self.trap_cx_ppn.get_mut()
    }
    pub fn get_user_token(&self) -> usize {
        self.memory_set.token()
    }
    pub fn new(elf_data: &[u8], app_id: usize) -> Self {
        // memory_set with elf program headers/trampoline/trap context/user stack
        let (memory_set, user_sp, entry_point) = MemorySet::from_elf(elf_data);
        let trap_cx_ppn = memory_set
            .translate(VirtAddr::from(TRAP_CONTEXT).into())
            .unwrap()
            .ppn();
        let task_status = TaskStatus::Ready;
        // map a kernel-stack in kernel space
        let (kernel_stack_bottom, kernel_stack_top) = kernel_stack_position(app_id);
        KERNEL_SPACE.exclusive_access().insert_framed_area(
            kernel_stack_bottom.into(),
            kernel_stack_top.into(),
            MapPermission::R | MapPermission::W,
        );
        let task_control_block = Self {
            task_status,
            task_cx: TaskContext::goto_trap_return(kernel_stack_top),
            memory_set,
            trap_cx_ppn,
            base_size: user_sp,
            heap_bottom: user_sp,
            program_brk: user_sp,
        };
        // prepare TrapContext in user space
        let trap_cx = task_control_block.get_trap_cx();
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

To create a task, we first call `from_elf` to parse its ELF file. That gives us a **fully mapped** user address space, a user stack pointer, and an entry point. We then use `app_id` to calculate the offset of the application’s kernel stack, find its address, and map it. We set up both `TrapContext` and `TaskContext` for the application. As before, we arrange for `TaskContext` to resume at the function that prepares the return to user mode. Here that function is `trap_return`.

```rust
    /// change the location of the program break. return None if failed.
    pub fn change_program_brk(&mut self, size: i32) -> Option<usize> {
        let old_break = self.program_brk;
        let new_brk = self.program_brk as isize + size as isize;
        if new_brk < self.heap_bottom as isize {
            return None;
        }
        let result = if size < 0 {
            self.memory_set
                .shrink_to(VirtAddr(self.heap_bottom), VirtAddr(new_brk as usize))
        } else {
            self.memory_set
                .append_to(VirtAddr(self.heap_bottom), VirtAddr(new_brk as usize))
        };
        if result {
            self.program_brk = new_brk as usize;
            Some(old_break)
        } else {
            None
        }
    }
}
```

This exposes a method for moving the program break.

I’m too lazy to type out the rest…

## Walking through a boot

So far, we’ve looked at the system in the order we built it. Now let’s walk through it in execution order.

- Build the files. Applications are now ELF files rather than raw binaries. `build.rs` generates `link_app.S`. Every application sees the same base address, and we bundle the kernel and all the applications together.
- QEMU boots the system and control reaches `rust_main`.
	- `mm::init`
		- `init_heap` sets up the heap so the kernel can allocate memory dynamically.
		- `init_frame_allocator` initializes the pool of physical memory we can manage.
		- `new_kernel` creates the kernel address space and maps the kernel sections. We then enable hardware address translation using Sv39 page tables.
	- `trap::init`
		- Set `stvec` to the kernel trap handler entry point. For now, any trap in the kernel causes a panic.
	- `trap::enable_timer_interrupt` and `timer::set_next_trigger` enable timer interrupts and schedule the first one.
	- Start the first task.
- `task::run_first_task`
	- Initialize `TaskManager`. Load each application’s ELF file, map its address space, and build its `TaskControlBlock`.
	- Switch to the first application’s `TaskContext`. We’ve already set it up so that execution resumes at `trap_return` with the stack pointer on that application’s kernel stack. We’re still in the kernel address space, so there’s no need to change `satp` yet.
	- `trap_return` sets `stvec` to the trampoline address of `__alltraps`, gets the current task’s user page table token and the location of `TrapContext` in user space, and jumps to `__restore`.
	- `__restore` switches to the user address space, finds `TrapContext`, and restores the saved registers. On the first run, this gives us the application’s `entry_point` and the user stack pointer we set up at initialization. The first user application starts running.
- An interrupt or exception occurs.
	- A system call goes through `__alltraps` → `trap_handler` → the system call implementation → `trap_return` → `__restore`.
	- A task switch follows a similar path, with the additional step of switching to the other application’s kernel stack.
- Finish all the tasks and exit.
