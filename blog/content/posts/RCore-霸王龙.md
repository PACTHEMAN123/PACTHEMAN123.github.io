---
title: RCore-霸王龙
date: 2025-02-18T17:17:49+08:00
tags: [Operating-System]
summary: 一次文件读写如何从应用层到达磁盘？沿着文件描述符、索引节点和块设备驱动，梳理 easy-fs 的实现。
---

#os #rust #proj

[![霸王龙操作系统 - Address Space OS总体结构](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/fsos-fsdisk.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/fsos-fsdisk.png)

# 背景知识

在下面的描述中，“文件”有可能指的是常规文件、目录，也可能是之前提到的若干种进程可以读写的 标准输出、标准输入、管道等I/O 资源

## 文件

- 同一个文件系统中如果两个文件（目录也是文件）具有相同的inode号码，那么就称它们是“*硬链接*”关系。这样links的值其实是一个文件的不同文件名的数量。

- 实际上目录也可以看作一种文件，它也有属于自己的底层编号，它的内容中保存着若干 **目录项** (Dirent, Directory Entry) ，可以看成一组映射，根据它下面的文件名或子目录名能够查到文件和子目录在文件系统中的底层编号，即 Inode 编号。但是与常规文件不同的是，用户无法 **直接** 修改目录的内容，只能通过创建/删除它下面的文件或子目录才能间接做到这一点。

## 文件系统

- 持久存储设备仅支持以扇区（或块）为单位的随机读写，这和上面介绍的通过路径即可索引到文件并以字节流进行读写的用户视角有很大的不同。负责中间转换的便是 **文件系统** (File System) 。具体而言，文件系统负责将逻辑上的目录树结构（包括其中每个文件或目录的数据和其他信息）映射到持久存储设备上，决定设备上的每个扇区应存储哪些内容。反过来，文件系统也可以从持久存储设备还原出逻辑上的目录树结构。
- 文件系统有很多种不同的实现，每一种都能将同一个逻辑上目录树结构转化为一个不同的持久存储设备上的扇区布局。最著名的文件系统有 Windows 上的 FAT/NTFS 和 Linux 上的 Ext3/Ext4/Btrfs 等。

在一个计算机系统中，可以同时包含多个持久存储设备，它们上面的数据可能是以不同文件系统格式存储的。为了能够对它们进行统一管理，在内核中有一层 **虚拟文件系统** (VFS, Virtual File System) ，它规定了逻辑上目录树结构的通用格式及相关操作的抽象接口，只要不同的底层文件系统均实现虚拟文件系统要求的那些抽象接口，再加上 **挂载** (Mount) 等方式，这些持久存储设备上的不同文件系统便可以用一个统一的逻辑目录树结构一并进行管理。

[![文件和目录示意图](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/file-and-dir.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/file-and-dir.png)

>块和扇区是两个不同的概念。 **扇区** (Sector) 是块设备随机读写的数据单位，通常每个扇区为 512 字节。而块是文件系统存储文件时的数据单位，每个块的大小等同于一个或多个扇区。之前提到过 Linux 的Ext4文件系统的单个块大小默认为 4096 字节。在我们的 easy-fs 实现中一个块和一个扇区同为 512 字节，因此在后面的讲解中我们不再区分扇区和块的概念。

# 具体实现

跳过用户态的 easy-fs，直接看内核中的 easy-fs 的多层模型。

## 块设备驱动层

我们先假设使用的硬件是qemu：

```makefile
QEMU_ARGS := -machine virt \
			 -nographic \
			 -bios $(BOOTLOADER) \
			 -device loader,file=$(KERNEL_BIN),addr=$(KERNEL_ENTRY_PA) \
			 -drive file=$(FS_IMG),if=none,format=raw,id=x0 \
			 -device virtio-blk-device,drive=x0,bus=virtio-mmio-bus.0
```

可以看到我们添加了虚拟硬盘（包含应用的文件系统镜像），并将其作为Virtio总线中的一个块设备接入系统，使用 MMIO (Memory-Mapped IO) 控制，在总线的编号为0

我们需要在初始化内核地址空间时添加 MMIO 地址空间的页表映射。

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

这是 VirtIOBlk 的包装，提供了互斥访问。`'static`代表了其生命周期等于程序运行的生命周期。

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

这个是我们对 VirtIOBlk 接口的包装。我们还需要为该设备实现 VirtQueue 的物理内存的分配回收，但这里省略。

总而言之，我们现在为上层的文件系统提供了接口！


## 文件系统层

### 块设备接口层

```rust
pub trait BlockDevice: Send + Sync + Any {
    ///Read data form block to buffer
    fn read_block(&self, block_id: usize, buf: &mut [u8]);
    ///Write data from buffer to block
    fn write_block(&self, block_id: usize, buf: &[u8]);
}
```

直接使用硬件提供的接口即可。

### 块缓存层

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

每个 cache 负责缓存一个数据块。`dyn`表示该类型只有在运行时才会被决定（因为我们并不知道使用的是 k210 还是 qemu，`Arc`得到一个块设备的引用。

```rust
pub struct BlockCacheManager {
    queue: VecDeque<(usize, Arc<Mutex<BlockCache>>)>,
}
```

负责管理多个 cache：写回/读取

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

现在我们可以通过 Block id 来获取相应的缓存块。下一层就是以块为单位进行操作。

### 磁盘数据结构层

[![easy-fs 磁盘布局](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/文件系统布局.png)](https://rcore-os.cn/rCore-Tutorial-Book-v3/_images/文件系统布局.png)

#### 超级块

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

所以文件系统的开头就是魔数，可以通过检查魔数来判断该文件是否是文件系统。

#### 位图

```rust
pub struct Bitmap {
    start_block_id: usize,
    blocks: usize,
}
```

同时位图还提供了根据 block id 修改位图的方法（一些 bit 操作）

#### 磁盘索引节点

每个文件/目录都可以用 DiskInode 来索引（一个 DiskInode 对应一个文件/目录）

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

块的编号可以用 u32 来进行存储，每个 DiskInode 都会保存直接索引 & 间接索引。关于怎么用间接索引等，看源码就行。

#### 数据块

分为单纯的数据块和目录的块。目录块由 DirEntry 构成：

```rust
pub struct DirEntry {
    name: [u8; NAME_LENGTH_LIMIT + 1],
    inode_number: u32,
}
```

即我们可以用名字（字符串）来获取对应的子目录/文件的索引节点

### 磁盘块管理器层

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

EFS 可以控制磁盘数据结构平面。其通过 block device 以及 block 和 bitmap 数来创造`create`一个新的文件系统（空间清0、通过上述参数初始化超级块、创建根目录）。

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

打开文件系统。本质是：读取块设备（这里看成是文件系统镜像）中的超级块，便可以将该文件系统的布局放在内存中，由 EFS 管理

### 索引节点层

>`DiskInode` 放在磁盘块中比较固定的位置，而 `Inode` 是放在内存中的记录文件索引节点信息的数据结构。

```rust
// easy-fs/src/vfs.rs

pub struct Inode {
    block_id: usize,
    block_offset: usize,
    fs: Arc<Mutex<EasyFileSystem>>,
    block_device: Arc<dyn BlockDevice>,
}
```

文件系统的使用者会用 Inode 来管理文件/目录。需要 fs 和 block_device 是因为 Inode 本质上需要控制 EFS 以及传递指针给下层的函数。

## 内核索引节点层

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

## 文件描述符层

>一个进程可以访问的多个文件，所以在操作系统中需要有一个管理进程访问的多个文件的结构，这就是 **文件描述符表** (File Descriptor Table) ，其中的每个 **文件描述符** (File Descriptor) 代表了一个特定读写属性的I/O资源。

OSInode 也属于这个范畴，所以需要进一步将 OSInode 封装为 fd。每个进程可能会同时访问多个文件，会在自身的结构中维护文件描述符的表：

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

同时继续向上提供抽象（所有的 fd 都需要这个抽象）：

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

至此，我们就完成了文件系统自底向上的浏览。

## 应用访问文件流程

- 打开块设备

```rust
lazy_static! {
    pub static ref BLOCK_DEVICE: Arc<dyn BlockDevice> = Arc::new(BlockDeviceImpl::new());
}
```

- 打开文件系统

```rust
lazy_static! {
    pub static ref ROOT_INODE: Arc<Inode> = {
        let efs = EasyFileSystem::open(BLOCK_DEVICE.clone());
        Arc::new(EasyFileSystem::root_inode(&efs))
    };
}
```

- 获取根目录的 Inode
- 打开文件：`open_file`根据文件名以及标志，在根目录中寻找/创建文件，返回包裹过的 OSInode，在 `sys_open`中，会放入 fd 表中
- 读写文件：使用 fd 的抽象（即 File 的 trait）来读写，向上抽象成 `sys_read/sys_write`。
- 加载文件：`sys_exec`只需要将文件读出来并交给 task 的`exec`函数即可，无需 loader 加载
- 关闭文件：`sys_close`会将指定 fd 对应的 OSInode引用 丢弃，从而减少计数
