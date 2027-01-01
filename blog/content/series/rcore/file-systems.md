---
title: "rCore — Tyrannosaurus: Inside the easy-fs File System"
weight: 7
date: 2025-02-18T17:17:49+08:00
tags: [Operating-System]
summary: Follow a read or write from an application to disk through file descriptors, inodes, and the block device driver in easy-fs.
---

#os #rust #proj

[![Tyrannosaurus file system architecture](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/fsos-fsdisk.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/fsos-fsdisk.png)

# Background

In these notes, a “file” can mean a regular file, a directory, or an I/O resource a process can read or write, such as standard output, standard input, or a pipe.

## Files

- Two file names in the same file system that refer to the same inode number are *hard links* to the same file. Directories are files too. The link count tells us how many names refer to the file.

- A directory is a file with its own inode number. It stores **directory entries** (dirents), which map file and subdirectory names to the corresponding inode numbers in the file system. Users can't edit a directory's contents **directly**. They change them indirectly by creating or deleting files and subdirectories.

## File systems

- Persistent storage devices provide random reads and writes in units of sectors or blocks. Users look up files by path and read and write streams of bytes. The **file system** translates between these views. It maps the logical directory tree, including the contents and metadata of each file and directory, onto persistent storage. It decides what goes into each sector and can reconstruct the directory tree from the device.
- Different file systems can map the same logical directory tree to different layouts on disk. Familiar examples include FAT and NTFS on Windows, and Ext3, Ext4, and Btrfs on Linux.

A computer can have several storage devices, each using a different file system format. The kernel's **virtual file system** (VFS) defines a common representation for the directory tree and abstract interfaces for operations on it. When the underlying file systems implement those interfaces, the kernel can **mount** them and manage them together as one logical directory tree.

[![Files and directories](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/file-and-dir.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/file-and-dir.png)

> Blocks and sectors are distinct concepts. A **sector** is the unit of random I/O on a block device, typically 512 bytes. A **block** is the unit a file system uses to store files. It spans one or more sectors. As mentioned earlier, Linux's Ext4 typically uses 4,096-byte blocks. In our implementation of easy-fs, both a block and a sector are 512 bytes, so I'll use the terms interchangeably below.

# Implementation

I'll skip easy-fs in user space and go straight to the layers of easy-fs in the kernel.

## Block device driver

Let's assume we're running on QEMU.

```makefile
QEMU_ARGS := -machine virt \
			 -nographic \
			 -bios $(BOOTLOADER) \
			 -device loader,file=$(KERNEL_BIN),addr=$(KERNEL_ENTRY_PA) \
			 -drive file=$(FS_IMG),if=none,format=raw,id=x0 \
			 -device virtio-blk-device,drive=x0,bus=virtio-mmio-bus.0
```

We've added a virtual disk containing a file system image with our applications. It connects to the system as a VirtIO block device at bus index 0, controlled through memory-mapped I/O (MMIO).

We need to add page table mappings for the MMIO region when we initialize the kernel address space.

```rust
pub struct VirtIOBlock(UPSafeCell<VirtIOBlk<'static, VirtioHal>>);

impl VirtIOBlock {
    #[allow(unused)]
    pub fn new() -> Self {
        unsafe {
            Self(UPSafeCell::new(
                VirtIOBlk::<VirtioHal>::new(&mut *(VIRTIO0 as *mut VirtIOHeader)).unwrap(),
            ))
        }
    }
}
```

This wrapper around `VirtIOBlk` provides mutually exclusive access. The `'static` lifetime means the reference can remain valid for the entire run of the program.

```rust
impl BlockDevice for VirtIOBlock {
    fn read_block(&self, block_id: usize, buf: &mut [u8]) {
        self.0
            .exclusive_access()
            .read_block(block_id, buf)
            .expect("Error when reading VirtIOBlk");
    }
    fn write_block(&self, block_id: usize, buf: &[u8]) {
        self.0
            .exclusive_access()
            .write_block(block_id, buf)
            .expect("Error when writing VirtIOBlk");
    }
}
```

This is our wrapper around the `VirtIOBlk` interface. We also need to allocate and reclaim physical memory for the device's `VirtQueue`, but I'll skip that part here.

We now have an interface the file system above us can use!


## File system

### Block device interface

```rust
pub trait BlockDevice: Send + Sync + Any {
    ///Read data form block to buffer
    fn read_block(&self, block_id: usize, buf: &mut [u8]);
    ///Write data from buffer to block
    fn write_block(&self, block_id: usize, buf: &[u8]);
}
```

We can use the interface exposed by the hardware driver directly.

### Block cache

```rust
pub struct BlockCache {
    /// cached block data
    cache: [u8; BLOCK_SZ],
    /// underlying block id
    block_id: usize,
    /// underlying block device
    block_device: Arc<dyn BlockDevice>,
    /// whether the block is dirty
    modified: bool,
}
```

Each cache entry holds one data block. We use `dyn` for dynamic dispatch because the concrete block device can vary between the K210 and QEMU. An `Arc` gives us a shared reference to that device.

```rust
pub struct BlockCacheManager {
    queue: VecDeque<(usize, Arc<Mutex<BlockCache>>)>,
}
```

The manager handles reads and write-backs for multiple cache entries.

```rust
	pub fn get_block_cache(
        &mut self,
        block_id: usize,
        block_device: Arc<dyn BlockDevice>,
    ) -> Arc<Mutex<BlockCache>> {
        if let Some(pair) = self.queue.iter().find(|pair| pair.0 == block_id) {
            Arc::clone(&pair.1)
        } else {
            // substitute
            if self.queue.len() == BLOCK_CACHE_SIZE {
                // from front to tail
                if let Some((idx, _)) = self
                    .queue
                    .iter()
                    .enumerate()
                    .find(|(_, pair)| Arc::strong_count(&pair.1) == 1)
                {
                    self.queue.drain(idx..=idx);
                } else {
                    panic!("Run out of BlockCache!");
                }
            }
            // load block into mem and push back
            let block_cache = Arc::new(Mutex::new(BlockCache::new(
                block_id,
                Arc::clone(&block_device),
            )));
            self.queue.push_back((block_id, Arc::clone(&block_cache)));
            block_cache
        }
    }
```

We can now get the cached block for a given block ID. The next layer works in units of blocks.

### On-disk data structures

[![Disk layout of easy-fs](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/%E6%96%87%E4%BB%B6%E7%B3%BB%E7%BB%9F%E5%B8%83%E5%B1%80.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/%E6%96%87%E4%BB%B6%E7%B3%BB%E7%BB%9F%E5%B8%83%E5%B1%80.png)

#### Superblock

```rust
#[repr(C)]
pub struct SuperBlock {
    magic: u32,
    pub total_blocks: u32,
    pub inode_bitmap_blocks: u32,
    pub inode_area_blocks: u32,
    pub data_bitmap_blocks: u32,
    pub data_area_blocks: u32,
}
```

The file system starts with a magic number. Checking it tells us whether the file looks like a file system image.

#### Bitmaps

```rust
pub struct Bitmap {
    start_block_id: usize,
    blocks: usize,
}
```

The bitmap also provides methods to update the bit corresponding to a block ID using bitwise operations.

#### On-disk inodes

Every file or directory has a corresponding `DiskInode` that indexes its contents.

```rust
[repr(C)]
pub struct DiskInode {
    pub size: u32,
    pub direct: [u32; INODE_DIRECT_COUNT],
    pub indirect1: u32,
    pub indirect2: u32,
    type_: DiskInodeType,
}
```

A block number fits in a `u32`. Each `DiskInode` stores both direct and indirect block pointers. The source code shows how the indirect pointers work.

#### Data blocks

Some blocks hold ordinary file data. Others hold directory data, which consists of `DirEntry` records.

```rust
pub struct DirEntry {
    name: [u8; NAME_LENGTH_LIMIT + 1],
    inode_number: u32,
}
```

We can therefore use a name (a string) to find the inode for a file or subdirectory.

### Disk block manager

```rust
pub struct EasyFileSystem {
    ///Real device
    pub block_device: Arc<dyn BlockDevice>,
    ///Inode bitmap
    pub inode_bitmap: Bitmap,
    ///Data bitmap
    pub data_bitmap: Bitmap,
    inode_area_start_block: u32,
    data_area_start_block: u32,
}
```

`EasyFileSystem` (EFS) manages the on-disk data structures. Its `create` method takes a block device and the block and bitmap counts, zeroes the space, initializes the superblock from those parameters, and creates the root directory.

```rust
// easy-fs/src/efs.rs

impl EasyFileSystem {
    pub fn open(block_device: Arc<dyn BlockDevice>) -> Arc<Mutex<Self>> {
        // read SuperBlock
        get_block_cache(0, Arc::clone(&block_device))
            .lock()
            .read(0, |super_block: &SuperBlock| {
                assert!(super_block.is_valid(), "Error loading EFS!");
                let inode_total_blocks =
                    super_block.inode_bitmap_blocks + super_block.inode_area_blocks;
                let efs = Self {
                    block_device,
                    inode_bitmap: Bitmap::new(
                        1,
                        super_block.inode_bitmap_blocks as usize
                    ),
                    data_bitmap: Bitmap::new(
                        (1 + inode_total_blocks) as usize,
                        super_block.data_bitmap_blocks as usize,
                    ),
                    inode_area_start_block: 1 + super_block.inode_bitmap_blocks,
                    data_area_start_block: 1 + inode_total_blocks + super_block.data_bitmap_blocks,
                };
                Arc::new(Mutex::new(efs))
            })
    }
}
```

To open an existing file system, we read the superblock from the block device, which represents our file system image here. That gives EFS the layout it needs to manage the file system in memory.

### Inodes

> A `DiskInode` occupies a relatively fixed location within a disk block. An `Inode` is an in-memory structure that tracks the file's inode information.

```rust
// easy-fs/src/vfs.rs

pub struct Inode {
    block_id: usize,
    block_offset: usize,
    fs: Arc<Mutex<EasyFileSystem>>,
    block_device: Arc<dyn BlockDevice>,
}
```

Clients of the file system use `Inode` to manage files and directories. It needs `fs` and `block_device` to operate on EFS and pass references to lower-level functions.

## Kernel inodes

```rust
// os/src/fs/inode.rs

pub struct OSInode {
    readable: bool,
    writable: bool,
    inner: Mutex<OSInodeInner>,
}

pub struct OSInodeInner {
    offset: usize,
    inode: Arc<Inode>,
}

impl OSInode {
    pub fn new(
        readable: bool,
        writable: bool,
        inode: Arc<Inode>,
    ) -> Self {
        Self {
            readable,
            writable,
            inner: Mutex::new(OSInodeInner {
                offset: 0,
                inode,
            }),
        }
    }
}
```

## File descriptors

> A process can access several files. The OS keeps track of them in a **file descriptor table**. Each **file descriptor** identifies an I/O resource opened with particular read and write permissions.

An `OSInode` represents one such resource, so we need to make it accessible through a file descriptor. Each process keeps a file descriptor table in its own data structure to manage the files it has open concurrently.

```rust
pub struct TaskControlBlockInner {
    pub trap_cx_ppn: PhysPageNum,
    pub base_size: usize,
    pub task_cx_ptr: usize,
    pub task_status: TaskStatus,
    pub memory_set: MemorySet,
    pub parent: Option<Weak<TaskControlBlock>>,
    pub children: Vec<Arc<TaskControlBlock>>,
    pub exit_code: i32,
    pub fd_table: Vec<Option<Arc<dyn File + Send + Sync>>>,
}
```

We expose a common abstraction to the next layer. All resources referenced by file descriptors need to implement it.

```rust
pub trait File: Send + Sync {
    /// If readable
    fn readable(&self) -> bool;
    /// If writable
    fn writable(&self) -> bool;
    /// Read file to `UserBuffer`
    fn read(&self, buf: UserBuffer) -> usize;
    /// Write `UserBuffer` to file
    fn write(&self, buf: UserBuffer) -> usize;
}
```

That completes our bottom-up tour of the file system.

## How an application accesses a file

- Open the block device.

```rust
lazy_static! {
    pub static ref BLOCK_DEVICE: Arc<dyn BlockDevice> = Arc::new(BlockDeviceImpl::new());
}
```

- Open the file system.

```rust
lazy_static! {
    pub static ref ROOT_INODE: Arc<Inode> = {
        let efs = EasyFileSystem::open(BLOCK_DEVICE.clone());
        Arc::new(EasyFileSystem::root_inode(&efs))
    };
}
```

- Get the root directory's `Inode`.
- **Open a file.** Given a file name and flags, `open_file` looks up or creates a file in the root directory and returns a wrapped `OSInode`. Then `sys_open` puts it in the file descriptor table.
- **Read and write.** The `File` trait provides the operations behind a descriptor. We expose them to applications as `sys_read` and `sys_write`.
- **Load an executable.** `sys_exec` just reads the file and passes it to the task's `exec` method. We no longer need the loader to load the application.
- **Close the file.** `sys_close` drops the `OSInode` reference for the specified descriptor, decrementing its reference count.
