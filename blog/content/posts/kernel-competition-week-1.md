---
title: Kernel Competition Week 1 — Bringing lwext4 to Chronix
date: 2025-02-27T11:20:10+08:00
tags: [Operating-System]
summary: I wired up a VirtIO block device, integrated lwext4, and used GDB to track down a kernel stack overflow that froze the system.
---

#os #coding #rust #proj

It's week one of the kernel competition. I'm keeping a record of how development goes, along with the reasoning and code behind some of the modules.

## lwext4

Phoenix uses the lwext4 filesystem. After looking at its implementation, I decided to try integrating lwext4 into our kernel.

### Block device

To work with different devices, lwext4 separates the filesystem from the underlying block device. We implement the `KernelDevOp` interface so the filesystem can read, write, and seek on our device.

First we need to allocate and set up the ring buffers for the VirtIO driver. This differs a little from rCore, which seems to use an older driver version, but we can keep the overall structure. I used the Titanix and Phoenix drivers as references for the details.

```rust
// in os/src/drivers/block/virtio_blk.rs

lazy_static! {
    static ref QUEUE_FRAMES: UPSafeCell<Vec<FrameTracker>> = unsafe { UPSafeCell::new(Vec::new()) };
}

pub struct VirtioHal;

unsafe impl virtio_drivers::Hal for VirtioHal {
    fn dma_alloc(pages: usize, _direction: BufferDirection,) -> (virtio_drivers::PhysAddr, NonNull<u8>) {
        info!("dma_alloc");
        let mut ppn_base = PhysPageNum(0);
        for i in 0..pages {
            let frame = frame_alloc().unwrap();
            if i == 0 {
                ppn_base = frame.ppn;
            }
            assert_eq!(frame.ppn.0, ppn_base.0 + i);
            QUEUE_FRAMES.exclusive_access().push(frame);
        }
        let pa: PhysAddr = ppn_base.into();
        (pa.0, NonNull::new(pa.get_mut::<u8>()).unwrap())
    }

    unsafe fn dma_dealloc(paddr: virtio_drivers::PhysAddr, _vaddr: NonNull<u8>, pages: usize) -> i32 {
        info!("dma_dealloc");
        let pa = PhysAddr::from(paddr);
        let mut ppn_base: PhysPageNum = pa.into();
        for _ in 0..pages {
            frame_dealloc(ppn_base);
            ppn_base.step();
        }
        0
    }

    unsafe fn mmio_phys_to_virt(paddr: virtio_drivers::PhysAddr, _size: usize) -> NonNull<u8> {
        NonNull::new(PhysAddr::from(paddr).get_mut::<u8>()).unwrap()
    }

    unsafe fn share(
        buffer: NonNull<[u8]>,
        _direction: BufferDirection,
    ) -> virtio_drivers::PhysAddr {
        // use kernel space pagetable to get the physical address
        let page_table = PageTable::from_token(KERNEL_SPACE.exclusive_access().token());
        let pa = page_table.translate_va(VirtAddr::from(buffer.as_ptr() as *const u8 as usize)).unwrap();

        pa.0
    }

    unsafe fn unshare(
        _paddr: virtio_drivers::PhysAddr,
        _buffer: NonNull<[u8]>,
        _direction: BufferDirection,
    ) {
    }
}
```

Pay close attention to the conversions between virtual and physical addresses here. We'll have to be particularly careful if we start accepting userspace pointers when opening files. Chronix doesn't support that yet.

With the ring buffers in place, we can use `virtio-blk` to implement the block device, defining `VirtIOBlock` and its `BlockDevice` methods.

```rust
// in os/src/drivers/block/virtio_blk.rs
const VIRTIO0: usize = 0x10001000;

pub struct VirtIOBlock(UPSafeCell<VirtIOBlk<VirtioHal, MmioTransport>>);

impl VirtIOBlock {
    #[allow(unused)]
    pub fn new() -> Self {
        unsafe {
            let header = core::ptr::NonNull::new(VIRTIO0 as *mut VirtIOHeader).unwrap();
            let transport = MmioTransport::new(header).unwrap();
            Self(UPSafeCell::new(
                VirtIOBlk::<VirtioHal, MmioTransport>::new(transport).expect("failed to create blk driver"),
            ))
        }
    }
}

impl BlockDevice for VirtIOBlock {

    fn size(&self) -> u64 {
        self.0
            .exclusive_access()
            .capacity() * (BLOCK_SIZE as u64)
    }

    fn block_size(&self) -> usize {
        BLOCK_SIZE
    }

    fn read_block(&self, block_id: usize, buf: &mut [u8]) {
        self.0
            .exclusive_access()
            .read_blocks(block_id, buf)
            .expect("Error when reading VirtIOBlk");
    }
    fn write_block(&self, block_id: usize, buf: &[u8]) {
        self.0
            .exclusive_access()
            .write_blocks(block_id, buf)
            .expect("Error when writing VirtIOBlk");
    }
}

// in os/src/drivers/block/mod.rs
lazy_static! {
    pub static ref BLOCK_DEVICE: Arc<dyn BlockDevice> = Arc::new(BlockDeviceImpl::new());
}
```

### Disk

Now the filesystem needs an object that implements `KernelDevOp` to talk to the block device. Following Phoenix and the example OS in lwext4, I'll implement the interface on a `Disk` object.

```rust
/// A disk device with a cursor.
pub struct Disk {
    block_id: usize,
    offset: usize,
    dev: Arc<dyn BlockDevice>,
}

impl Disk {
    /// Create a new disk.
    pub fn new(dev: Arc<dyn BlockDevice>) -> Self {

        Self {
            block_id: 0,
            offset: 0,
            dev,
        }
    }

    /// Get the size of the disk.
    /// capacity() counts 512-byte blocks.
    pub fn size(&self) -> u64 {
        self.dev.size()
    }

    /// Get the position of the cursor.
    pub fn position(&self) -> u64 {
        (self.block_id * BLOCK_SIZE + self.offset) as u64
    }

    /// Set the position of the cursor.
    pub fn set_position(&mut self, pos: u64) {
        self.block_id = pos as usize / BLOCK_SIZE;
        self.offset = pos as usize % BLOCK_SIZE;
    }

    /// Read within one block, returns the number of bytes read.
    pub fn read_one(&mut self, buf: &mut [u8]) -> Result<usize, i32> {
        // info!("block id: {}", self.block_id);
        let read_size = if self.offset == 0 && buf.len() >= BLOCK_SIZE {
            // whole block
            self.dev.read_block(self.block_id, &mut buf[0..BLOCK_SIZE]);
            self.block_id += 1;
            BLOCK_SIZE
        } else {
            // partial block
            let mut data = [0u8; BLOCK_SIZE];
            let start = self.offset;
            let count = buf.len().min(BLOCK_SIZE - self.offset);
            if start > BLOCK_SIZE {
                info!("block size: {} start {}", BLOCK_SIZE, start);
            }

            self.dev.read_block(self.block_id, &mut data);
            buf[..count].copy_from_slice(&data[start..start + count]);

            self.offset += count;
            if self.offset >= BLOCK_SIZE {
                self.block_id += 1;
                self.offset -= BLOCK_SIZE;
            }
            count
        };
        Ok(read_size)
    }

    /// Write within one block, returns the number of bytes written.
    pub fn write_one(&mut self, buf: &[u8]) -> Result<usize, i32> {
        let write_size = if self.offset == 0 && buf.len() >= BLOCK_SIZE {
            // whole block
            self.dev.write_block(self.block_id, &buf[0..BLOCK_SIZE]);
            self.block_id += 1;
            BLOCK_SIZE
        } else {
            // partial block
            let mut data = [0u8; BLOCK_SIZE];
            let start = self.offset;
            let count = buf.len().min(BLOCK_SIZE - self.offset);

            self.dev.read_block(self.block_id, &mut data);
            data[start..start + count].copy_from_slice(&buf[..count]);
            self.dev.write_block(self.block_id, &data);

            self.offset += count;
            if self.offset >= BLOCK_SIZE {
                self.block_id += 1;
                self.offset -= BLOCK_SIZE;
            }
            count
        };
        Ok(write_size)
    }
}

impl KernelDevOp for Disk {
    //type DevType = Box<Disk>;
    type DevType = Disk;

    fn read(dev: &mut Self, mut buf: &mut [u8]) -> Result<usize, i32> {
        debug!("READ block device buf={}", buf.len());
        let mut read_len = 0;
        while !buf.is_empty() {
            match dev.read_one(buf) {
                Ok(0) => break,
                Ok(n) => {
                    let tmp = buf;
                    buf = &mut tmp[n..];
                    read_len += n;
                }
                Err(_e) => return Err(-1),
            }
        }
        debug!("READ rt len={}", read_len);
        Ok(read_len)
    }
    fn write(dev: &mut Self, mut buf: &[u8]) -> Result<usize, i32> {
        debug!("WRITE block device buf={}", buf.len());
        let mut write_len = 0;
        while !buf.is_empty() {
            match dev.write_one(buf) {
                Ok(0) => break,
                Ok(n) => {
                    buf = &buf[n..];
                    write_len += n;
                }
                Err(_e) => return Err(-1),
            }
        }
        debug!("WRITE rt len={}", write_len);
        Ok(write_len)
    }
    fn flush(_dev: &mut Self::DevType) -> Result<usize, i32> {
        Ok(0)
    }
    fn seek(dev: &mut Self, off: i64, whence: i32) -> Result<i64, i32> {
        let size = dev.size();
        debug!(
            "SEEK block device size:{}, pos:{}, offset={}, whence={}",
            size,
            &dev.position(),
            off,
            whence
        );
        let new_pos = match whence as u32 {
            lwext4_rust::bindings::SEEK_SET => Some(off),
            lwext4_rust::bindings::SEEK_CUR => {
                dev.position().checked_add_signed(off).map(|v| v as i64)
            }
            lwext4_rust::bindings::SEEK_END => size.checked_add_signed(off).map(|v| v as i64),
            _ => {
                error!("invalid seek() whence: {}", whence);
                Some(off)
            }
        }
        .ok_or(-1)?;

        if new_pos as u64 > size {
            warn!("Seek beyond the end of the block device");
        }
        dev.set_position(new_pos as u64);
        Ok(new_pos)
    }
}
```

That covers the low-level support we need to provide for the filesystem.

### VFS

Now we can explore the interface lwext4 exposes to the rest of the kernel. It gives us `Ext4File` to work with files and directories and `Ext4BlockWrapper` to initialize the block device and create the filesystem. My plan is to put a VFS layer on top, as rCore does, and give callers the same interface so we can reuse as much existing code as possible.

Here's the wrapper around `Ext4File`.

```rust
/// The inode of the Ext4 filesystem
pub struct Inode(RefCell<Ext4File>);
```

Next I implemented methods similar to those in rCore's EFS, using the file operations provided by lwext4. I borrowed some ideas from ArceOS here.

```rust
unsafe impl Send for Inode {}
unsafe impl Sync for Inode {}
impl Inode {
    /// Create a new inode
    pub fn new(path: &str, types: InodeTypes) -> Self {
        info!("Inode new {:?} {}", types, path);
        //file.file_read_test("/test/test.txt", &mut buf);

        Self(RefCell::new(Ext4File::new(path, types)))
    }

    fn path_deal_with(&self, path: &str) -> String {
        if path.starts_with('/') {
            warn!("path_deal_with: {}", path);
        }
        let p = path.trim_matches('/'); // Trim leading and trailing slashes.
        if p.is_empty() || p == "." {
            return String::new();
        }

        if let Some(rest) = p.strip_prefix("./") {
            //if starts with "./"
            return self.path_deal_with(rest);
        }
        let rest_p = p.replace("//", "/");
        if p != rest_p {
            return self.path_deal_with(&rest_p);
        }

        //Todo ? ../
        // lwext4 requires an absolute path when creating a file.
        let file = self.0.borrow_mut();
        let path = file.get_path();
        let fpath = String::from(path.to_str().unwrap().trim_end_matches('/')) + "/" + p;
        info!("dealt with full path: {}", fpath.as_str());
        fpath
    }

    /// Find inode under current inode by name
    #[allow(unused)]
    pub fn find(&self, name: &str) -> Option<Arc<Inode>> {
        let file = self.0.borrow_mut();
        info!("find name: {} in {}", name, file.get_path().to_str().unwrap());
        let (names, inode_type) = file.lwext4_dir_entries().unwrap();
        info!("out lwext4_dir_entries");
        let mut name_iter = names.iter();
        let mut inode_type_iter = inode_type.iter();

        info!("into while");
        while let Some(iname) = name_iter.next() {
            let itypes = inode_type_iter.next();
            info!("iname: {}", core::str::from_utf8(iname).unwrap());
            if core::str::from_utf8(iname).unwrap().trim_end_matches('\0') == name {
                info!("find {} success", name);

                // lwext4 needs full path
                let full_path = String::from(file.get_path().to_str().unwrap().trim_end_matches('/')) + "/" + name;
                return Some(Arc::new(Inode::new(full_path.as_str(), itypes.unwrap().clone())));
            }
        }

        info!("find {} failed", name);
        None
    }

    /// Look up the node with given `name` in the directory
    /// Return the node if found.
    pub fn lookup(&self, name: &str) -> Option<Arc<Inode>> {
        let mut file = self.0.borrow_mut();

        let full_path = String::from(file.get_path().to_str().unwrap().trim_end_matches('/')) + "/" + name;

        if file.check_inode_exist(full_path.as_str(), InodeTypes::EXT4_DE_REG_FILE) {
            info!("lookup {} success", name);
            return Some(Arc::new(Inode::new(full_path.as_str(), InodeTypes::EXT4_DE_REG_FILE)));
        }

        // todo!: add support for directory

        info!("lookup {} failed", name);
        None
    }

    /// list all files' name in the directory
    #[allow(unused)]
    pub fn ls(&self) -> Vec<String> {
        let file = self.0.borrow_mut();

        if file.get_type() != InodeTypes::EXT4_DE_DIR {
            info!("not a directory");
        }

        let (name, inode_type) = match file.lwext4_dir_entries() {
            Ok((name, inode_type)) => (name, inode_type),
            Err(e) => {
                panic!("error when ls: {}", e);
            }
        };

        let mut name_iter = name.iter();
        let  _inode_type_iter = inode_type.iter();

        let mut names = Vec::new();
        while let Some(iname) = name_iter.next() {
            names.push(String::from(core::str::from_utf8(iname).unwrap()));
        }
        names
    }

    /// Read data from inode at offset
    pub fn read_at(&self, offset: usize, buf: &mut [u8]) -> Result<usize, i32> {
        debug!("To read_at {}, buf len={}", offset, buf.len());
        let mut file = self.0.borrow_mut();
        let path = file.get_path();
        let path = path.to_str().unwrap();
        file.file_open(path, O_RDONLY)?;

        file.file_seek(offset as i64, SEEK_SET)?;
        let r = file.file_read(buf);

        let _ = file.file_close();
        r
    }

    /// Write data to inode at offset
    pub fn write_at(&self, offset: usize, buf: &[u8]) -> Result<usize, i32> {
        debug!("To write_at {}, buf len={}", offset, buf.len());
        let mut file = self.0.borrow_mut();
        let path = file.get_path();
        let path = path.to_str().unwrap();
        file.file_open(path, O_RDWR)?;

        file.file_seek(offset as i64, SEEK_SET)?;
        let r = file.file_write(buf);

        let _ = file.file_close();
        r
    }

    /// Truncate the inode to the given size
    pub fn truncate(&self, size: u64) -> Result<usize, i32> {
        info!("truncate file to size={}", size);
        let mut file = self.0.borrow_mut();
        let path = file.get_path();
        let path = path.to_str().unwrap();
        file.file_open(path, O_RDWR)?;

        let t = file.file_truncate(size);

        let _ = file.file_close();
        t
    }

    /// Create a new inode and return the inode
    pub fn create(&self, path: &str, ty: InodeTypes) -> Option<Arc<Inode>> {
        info!("create {:?} on Ext4fs: {}", ty, path);
        let fpath = self.path_deal_with(path);
        let fpath = fpath.as_str();
        if fpath.is_empty() {
            info!("given path is empty");
            return None;
        }

        let types = ty;

        let mut file = self.0.borrow_mut();

        let result = if file.check_inode_exist(fpath, types.clone()) {
            info!("inode already exists");
            Ok(0)
        } else {
            if types == InodeTypes::EXT4_DE_DIR {
                file.dir_mk(fpath)
            } else {
                file.file_open(fpath, O_WRONLY | O_CREAT | O_TRUNC)
                    .expect("create file failed");
                file.file_close()
            }
        };

        match result {
            Err(e) => {
                error!("create inode failed: {}", e);
                None
            }
            Ok(_) => {
                info!("create inode success");
                Some(Arc::new(Inode::new(fpath, types)))
            }
        }
    }

    /// Remove the inode
    #[allow(unused)]
    fn remove(&self, path: &str) -> Result<usize, i32> {
        info!("remove ext4fs: {}", path);
        let fpath = self.path_deal_with(path);
        let fpath = fpath.as_str();

        assert!(!fpath.is_empty()); // already check at `root.rs`

        let mut file = self.0.borrow_mut();
        if file.check_inode_exist(fpath, InodeTypes::EXT4_DE_DIR) {
            // Recursive directory remove
            file.dir_rm(fpath)
        } else {
            file.file_remove(fpath)
        }
    }

    /// Get the parent directory of this directory.
    /// Return `None` if the node is a file.
    #[allow(unused)]
    fn parent(&self) -> Option<Arc<Inode>> {
        let file = self.0.borrow_mut();
        if file.get_type() == InodeTypes::EXT4_DE_DIR {
            let path = file.get_path();
            let path = path.to_str().unwrap();
            info!("Get the parent dir of {}", path);
            let path = path.trim_end_matches('/').trim_end_matches(|c| c != '/');
            if !path.is_empty() {
                return Some(Arc::new(Self::new(path, InodeTypes::EXT4_DE_DIR)));
            }
        }
        None
    }

    /// Rename the inode
    #[allow(unused)]
    fn rename(&self, src_path: &str, dst_path: &str) -> Result<usize, i32> {
        info!("rename from {} to {}", src_path, dst_path);
        let mut file = self.0.borrow_mut();
        file.file_rename(src_path, dst_path)
    }
}

impl Drop for Inode {
    fn drop(&mut self) {
        let mut file = self.0.borrow_mut();
        info!("Drop struct Inode {:?}", file.get_path());
        file.file_close().expect("failed to close fd");
        drop(file); // todo
    }
}
```

We also need a wrapper around the filesystem object.

```rust
/// The Ext4 filesystem
#[allow(dead_code)]
pub struct Ext4FileSystem {
    inner: Ext4BlockWrapper<Disk>,
    root: Arc<Inode>,
}

unsafe impl Sync for Ext4FileSystem {}
unsafe impl Send for Ext4FileSystem {}

impl Ext4FileSystem {
    /// Create a new Ext4 filesystem
    pub fn new(disk: Disk) -> Self {
        info!(
            "Got Disk size:{}, position:{}",
            disk.size(),
            disk.position()
        );
        let inner = Ext4BlockWrapper::<Disk>::new(disk)
            .expect("failed to initialize EXT4 filesystem");
        let root = Arc::new(Inode::new("/", InodeTypes::EXT4_DE_DIR));
        Self { inner, root }
    }

    /// Get the root directory
    pub fn root_dir(&self) -> Arc<Inode> {
        info!("trying to get the root dir");
        Arc::clone(&self.root)
    }
}
```


### OSInode

Next we need a small change to `OSInode`, the kernel's file handle, to manage the lifetime of the underlying object and avoid invalid memory accesses.


```rust
// in os/fs/inode.rs

lazy_static! {
    /// ext4 file system
    pub static ref EXT4_FS: Arc<Ext4FileSystem> = Arc::new(Ext4FileSystem::new(Disk::new(BLOCK_DEVICE.clone())));

    /// root inode
    pub static ref ROOT_INODE: Arc<Inode> = EXT4_FS.root_dir();
}

```

That pretty much completes the integration. There are a few Makefile changes left, but they're straightforward, so I'll skip them here.

## Debugging

Once you see the design, the implementation looks pretty simple. So why did it take me three days? Most of that time went into debugging. Here are the trickiest bugs I hit and how I tracked them down.

### Loading a user program

I could parse the ELF file for a user program (one of the official test cases) and start executing it. But as soon as the userspace library tried to enter `main`, I got a page fault.

Here's how I investigated it.
- I traced the test's startup sequence in GDB. The very first statement in `__start_main` was failing. We'd set `sp` to the upper boundary of the stack. The statement tried to read eight bytes starting at `sp`, in the direction opposite to stack growth. Those bytes were outside the mapped range.

```
.section .text.entry
.globl _start
_start:
    mv a0, sp
    tail __start_main
```

```c
int __start_main(long *p)
{
	int argc = p[0];
	char **argv = (void *)(p+1);

	exit(main(argc, argv));
	return 0;
}
```



- My working hypothesis was that the test expected the kernel to pass command-line arguments and was trying to read them. Our OS couldn't pass arguments yet. As a temporary fix, we extended the stack by eight bytes at the top while still passing the original value of `sp` to the program.

### A mysterious freeze

After fixing the build issues and sorting out the differences between C and Rust strings, I had the filesystem working. Then something very strange happened. The OS could read the first application from disk and run it, but it froze when that application called `exec` to start the second one. I changed functions and added print statements, but I could never pin down where it was getting stuck.

Thanks to crw for suggesting most of the following debugging steps.

- In GDB, use `continue` and let the kernel run until it hangs.
- Press Ctrl+C to interrupt execution and see where it stopped.
- Execution had stopped in `trap_from_kernel`. The value `scause = 15` pointed to a memory access fault. Why hadn't the panic inside the handler fired? Then I noticed that `sepc` was `trap_from_kernel + 4`.

That gave me a theory about the immediate cause of the freeze.

- A kernel function triggered a trap. As soon as `trap_from_kernel` started executing, it triggered another exception, sending the CPU straight back to `trap_from_kernel` in an endless loop.

The backtrace showed a surprisingly deep call stack.

![GDB backtrace showing the nested kernel calls](/blogs/images/202502/stackoverflow.png)

The kernel stack was only two pages long, and we were running a debug build without optimizations. I suspected a stack overflow. I increased the stack to ten pages, and the freeze went away!

Looking back, the sequence of events is fairly clear.
- The kernel called a read or write function.
- The deep chain of calls exhausted the stack and raised an exception, transferring control to `trap_from_kernel`.
- The trap handler itself needed stack space. Its first stack access raised another exception.
- Control went straight back to the trap handler, and the cycle repeated.

That explains why the OS could hang without printing a single panic message!
