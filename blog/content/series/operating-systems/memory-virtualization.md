---
title: "Operating Systems: Memory Virtualization"
weight: 2
date: 2024-08-30T17:11:02+08:00
tags: [Operating-System]
summary: How virtual addresses become physical addresses, from dynamic relocation and segmentation to paging, TLBs, and swapping.
---

# Goals

Virtual memory has three main goals.
- **Transparency.** The program should have a convincing illusion of its own private memory.
- **Efficiency.** Hardware support helps keep the overhead of virtualization low.
- **Protection.** Processes must remain isolated from one another.

# Address translation

Let's start with a simple mechanism. Things will get more complicated soon enough.

## Dynamic relocation

The simplest hardware-based relocation scheme adds two registers to each CPU, a **base** register and a **bounds** register. When a program runs, the OS chooses a base address and sets the base register. The hardware then translates every memory reference the process makes into a physical address.

`paddr = vaddr + base`

The bounds register provides protection. An out-of-bounds access triggers an exception.

The drawback is poor space efficiency. A process can waste a great deal of memory.

## Segmentation

To address that waste, we can divide memory into segments. Each segment has its own base and bounds. We can now translate addresses using the following expression.

`paddr = bias + base`

We derive the offset (`bias`) from the virtual address. The high-order bits can identify the segment.

`[ s1 | s0 | v11 | ... | v0 ]`

The stack complicates things. Because it can grow toward lower addresses, we can't just take the remaining bits of the virtual address as a positive offset. An extra bit can record which way a segment grows.

We can improve protection by adding bits to record each segment's permissions.

A single segment of physical memory can also appear in several virtual address spaces.

Segmentation reduces fragmentation, but some remains. We need a better mechanism.

# Managing free space

Consider **external fragmentation**. Free blocks come in different sizes. Their combined space might be enough to satisfy a request, yet no individual block contains enough contiguous memory.

This section covers strategies for finding free blocks and merging them.

## Basic strategies

- **Best fit** picks the smallest block that satisfies the request, minimizing the size of the leftover fragment.
- **Worst fit** picks the largest block to leave a large fragment. This usually works poorly.
- **First fit** picks the first suitable block. It's fast.
- **Next fit** resumes the search where the last allocation left off.

## Segregated free lists

I'm still trying to wrap my head around this one.

## The buddy system

Repeatedly split a free block in half until the next split would make it too small for the request. When you free a block, check its buddy. If the buddy is also free, merge the pair and repeat recursively. The way we split the blocks makes it easy to find a buddy. Their addresses differ by just one bit.

# Paging

Segmentation divides memory into variable-sized pieces, which leads to fragmentation. What if we divide it into fixed-sized blocks instead? We call the virtual blocks **pages** and the physical blocks page frames. Mapping virtual pages to physical frames gives us a more general abstraction. We no longer have to know how a process uses its address space.

A **page table** stores the mapping from each virtual page number (VPN) to a physical frame number (PFN).
The translation `[vpn|offset] -> [pfn|offset]` replaces the page number and leaves the offset unchanged.

## Page tables

Where does the page table live? We can keep its address in a **page table base register** (PTBR). Here's the translation process in pseudocode.

```c
// extract vpn
vpn = (vaddr & vpn_mask) >> shift

// get pte
pte_addr = ptbr + vpn * sizeof(pte)
pte = M(pte_addr)

// check if can process page
if(pte.valid == false)
	error(segmentation fault)
else if(pte.ifprotect == true)
	error(protection fault)
else
	offset = vpn & offset_mask
	paddr = (pte.pfn << shift) | offset
	r = M(paddr)
```

## TLB

As we saw in the memory hierarchy, caching speeds up memory accesses. Applying that idea to page table entries (PTEs) gives us the translation lookaside buffer (TLB).

On a machine with a software-managed TLB, a miss triggers an exception. The handler loads the translation into the TLB and returns to retry the instruction that missed. This differs from the interrupts we saw earlier, where execution proceeds to the next instruction. Watch out for infinite recursion if the handler itself needs a translation missing from the TLB. A fully associative TLB can check its entries in parallel, making lookups fast.

Each process has its own mappings, so a straightforward implementation would flush the TLB on every context switch. That's expensive. An alternative is to tag entries with an address space identifier (ASID).

Two common policies are worth considering.
- **Least recently used (LRU)**, which evicts the entry that has gone unused the longest.
- **Random replacement**, which can avoid the thrashing that LRU suffers on certain access patterns.

## Smaller page tables

With *n* bits for the virtual page number, a flat page table needs 2ⁿ entries. That's a substantial amount of memory just for the page table. Here are a few ways to reduce it.

**Larger pages.** Larger pages leave fewer bits for the VPN and shrink the page table, at the cost of more internal fragmentation.

**Combining segmentation and paging.** Give each of the three logical segments its own page table instead of maintaining one table for the entire address space. We can reuse each segment's base and bounds registers. The base now points to the segment's page table, and the bounds tell us how many pages it covers.

**Multilevel page tables.** Divide the page table itself into pages and keep track of them with a higher-level table. If an entire **page** of PTEs is empty, we can mark its parent entry as invalid and skip allocating that page. Here's how the address fields break down.

```
[   vpn     |   offset  ]
[ pti | pfn |   offset  ]
[pd1|pd0|pfn|   offset  ]
...
```

## Beyond physical memory

### Mechanisms

So far we've assumed that the virtual address space fits in physical memory. To run more processes and larger programs, we can add another level to the memory hierarchy.

Let's put a disk below physical memory and reserve some space on it for swapping.

Supporting swap requires a few extra mechanisms. For example, a present bit in each PTE tells us whether the page is in physical memory. Accessing an absent page triggers a **page fault**. For a swapped-out page, the OS reads it from disk and updates the PTE. The process blocks during I/O, so another process can run. That's the [overlap between processing and I/O](/blogs/series/operating-systems/cpu-virtualization/#overlap) I mentioned in my CPU virtualization notes.

The OS can keep a small reserve of free pages by starting to reclaim memory before it runs out. It sets a **high watermark** (HW) and a **low watermark** (LW). When the number of free pages drops below LW, a background process frees memory until HW pages are available.

Handling several swap operations together can also improve performance.

### Replacement policies

When we need to reclaim a page, which one should we choose?

**Optimal replacement.** Evict the page whose next access lies farthest in the future. This would require predicting the future, which sounds like science fiction to me. We can't implement it in a real system, but it gives us a benchmark for evaluating other algorithms.

**FIFO.** Evict the page that entered the cache first. Its age tells us little about how important it is.

**Random replacement.** Leave it to luck. This doesn't use much information either.

**LRU.** Use the access history to evict the least recently used page.

**Approximating LRU.** Scanning every page to find the least recently used one is expensive. One approximation adds a hardware use bit to each page. The hardware sets it to one whenever the page is referenced. With the **clock algorithm**, the clock hand examines the use bit of the page it points to. If the bit is one, the algorithm clears it and advances the hand. It repeats until it finds a page with a zero use bit.

**Dirty pages.** Evicting an unmodified page is cheaper because we can simply release it without writing anything back to disk. A dirty bit lets us track which pages have changed.

Other techniques include **prefetching** and **clustering writes**.

## VAX/VMS

Here are a few virtual memory design choices in VAX/VMS that I found interesting.

### Address spaces

Each user's virtual address space includes the kernel's virtual address space. The kernel segment's base and bounds registers stay the same across context switches, so every process sees the same kernel mapping.

### Page replacement

**Segmented FIFO.** Each process has a limit on how many pages it can keep in memory, its resident set size (RSS). When it exceeds the limit, the oldest page leaves the resident set. VMS also uses two global second-chance lists, one for clean pages and one for dirty pages. Pages go onto these lists before final eviction.

**Page clustering.** Group many dirty pages together and write them to disk in one operation.

### Lazy optimizations

**Demand zeroing.** When a process adds a page to the heap, for example through `malloc`, the OS initially installs an inaccessible page table entry. It waits until the first read or write to find a physical frame, zero it, and map it into the address space. If the process never touches the page, the OS avoids that work entirely.

**Copy-on-write.** When the OS needs to copy a page from one address space to another, as in `fork`, it can initially share the same physical frame and mark the mappings read-only. Only on a write does it allocate a new frame, copy the data, and update the mapping.
