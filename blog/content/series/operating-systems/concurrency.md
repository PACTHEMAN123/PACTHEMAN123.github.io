---
title: "Operating Systems: Concurrency"
weight: 3
date: 2024-08-30T17:15:59+08:00
tags: [Operating-System]
summary: What can go wrong when threads share memory, how locks, condition variables, and semaphores help, and when threads can deadlock.
---



# Introduction

Threads in a process share an address space but have separate program counters and stacks.

Concurrency can lead to all kinds of nasty problems. We tend to think linearly, so it's much easier to follow a program that runs sequentially than one with several threads running in parallel. For some vivid examples, check out JYY's OS lecture on [concurrency and mutual exclusion](https://www.bilibili.com/video/BV1jx4y1S7cP/?share_source=copy_web&vd_source=a9e41a90f038945729e9b5aa11e0cbc6).

A **critical section** is a piece of code that accesses a shared resource. If several threads enter a critical section at the same time, a **race condition** can make the outcome **indeterminate**. Threads can use mutual exclusion primitives to prevent these races.

What we'd like is a set of atomic instructions that we can use to build general-purpose tools for multithreaded programming.

# API

```c
// some basic api of thread
// to compile and exec multi-thread program:
// include pthread.h
// gcc ... -lpthread
#include <pthread.h>

// to create a thread to start from function mythread
// and pass parameters args
void *mythread(void *arg){
	myret_t *r;
	...
	return (void *)r;
}
pthread_t p;
int rc = pthread_create(&p, NULL, mythread, &args)

// to wait for thread to terminate
myret_t *m;
pthread_join(p, (void **)&m);

// to create a lock
pthread_mutex_t lock;
int r = pthread_mutex_init(&lock, NULL);

pthread_mutex_lock(&lock);
...
pthread_mutex_unlock(&lock);

// other lock related function
// if lock is occupied, it failed
int pthread_mutex_trylock(pthread_mutex_t *mutex);
// if request timeout, it failed
int pthread_mutex_timedlock(pthread_mutex_t *mutex, struct timespec *abs_timeout);

// use condition variable for multi-thread
pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
pthread_mutex_t cond = PTHREAD_COND_INITIALIZER;
// thread1
pthread_mutex_lock(&lock);
while(ready == 0)
	pthread_cond_wait(&cond, &lock);
pthread_mutex_unlock(&lock);
// thread2
pthread_mutex_lock(&lock);
ready = 1;
pthread_cond_signal(&cond);
pthread_mutex_unlock(&lock);


```

# Locks

One early approach to mutual exclusion was to disable interrupts. It's simple, but imagine a malicious program disabling interrupts and then looping forever. And what happens on a multiprocessor machine?

The OS can disable timer interrupts. Giving a user program the power to stop time would be asking for trouble. We can implement locks with atomic instructions instead.

## Atomic instructions

Here are a few basic operations hardware can provide.
- **Test-and-set** reads the old value of a flag and sets it to one.
- **Compare-and-exchange** compares a value with an expected value and updates it if they match.
- **Load-linked and store-conditional** work as a pair. The load establishes a reservation on an address. The conditional store succeeds only if that reservation is still valid, so an intervening write can make the store fail.

## Spinlocks

A thread waiting for a spinlock burns CPU cycles checking whether the lock is available. If the scheduler switches out the thread holding the lock, everyone else can keep spinning until the owner gets to run again. That's a lot of wasted time. What can we do about it?

### Yielding

When a thread is about to spin, it can give up the CPU by calling `yield`. This still leaves the possibility of starvation. Threads can get stuck in a cycle of yielding until the lock holder finally releases the lock.

### Queuing and sleeping

A queue lets us decide which thread gets the lock next. When several threads compete for a lock, each unsuccessful thread joins the queue and goes to sleep. The thread releasing the lock wakes up the next thread in line.

There's a subtle race here. If the owner releases the lock just before a waiting thread actually goes to sleep, the waiter could sleep forever. This is a wakeup/wait race. One solution is to add a call that announces the thread's intention to sleep. If a wakeup arrives in the gap, the subsequent sleep call returns immediately.

# Condition variables

Threads often need to wait until some condition holds before they can continue. Polling under a spinlock wastes CPU time. We'd like to *put a waiting thread to sleep and wake it when the condition is met*.

We can declare a condition variable and use `wait()` to put the current thread to sleep or `signal()` to wake another thread.

## The producer-consumer problem

Imagine two kinds of threads sharing a buffer. Producers put data in and consumers take data out. A producer needs the buffer to have free space. A consumer needs it to contain data. If either condition fails, the thread can wait using the mechanism above. Simple enough, right? What could go wrong?

### Why use a while loop?

Suppose we check the condition with an `if` statement. If it fails, we wait. Otherwise we carry on and eventually signal another thread. This seems fine with one consumer and one producer. What happens when we add a second consumer?

Start with an empty buffer and both consumers asleep. The producer fills the buffer and wakes consumer 1. Consumer 1 is ready to resume from its wait, but it hasn't reacquired the lock yet. If consumer 2 gets to the data first, then by the time consumer 1 acquires the lock and returns from its wait, the buffer is already empty.

A wakeup is only a *hint that something has changed*. It gives no guarantee that *the condition will still hold when the thread runs*. Use a `while` loop to recheck the condition every time the thread wakes up.

Are we done yet?

### More condition variables

Take the same example, this time with a `while` loop. Consumer 1 gets the data while consumer 2 waits because there's nothing left. Consumer 1 signals a waiting thread. But what if it wakes consumer 2? Consumer 2 finds the buffer empty and goes right back to sleep. If the producer was asleep waiting for space, all three threads can end up asleep.

The solution is to use two condition variables so that each signal reaches the right kind of thread. Consumers signal that space is available and wait for data. Producers signal that data is available and wait for space.

### Covering conditions

If we don't know which waiting thread can proceed, we can wake all of them and let each check its own condition. A broadcast covers every potential waiter. It even works for the producer-consumer problem with a single condition variable. Still, if switching to broadcast is the only thing that makes a program work, I'd wonder whether something else is wrong with it.

# Semaphores

A semaphore holds an integer with an initial value we choose. For now, assume its operations are atomic. In this model, `wait()` decrements the value and puts the caller to sleep if the result is negative. `post()` increments the value and wakes a waiting thread if there is one.

## Binary semaphores

Start the semaphore at one. Thread 1 calls `wait()`, brings the count to zero, and enters the critical section. If another thread tries to enter before thread 1 finishes, it decrements the count to −1 and waits. When thread 1 releases the lock, the count returns to zero and the waiter can proceed. If nobody else tried to enter, releasing the lock would bring the count back to one. That's enough to implement an ordinary lock.

## Using a semaphore to wait for a condition

Initialize the semaphore to zero. Suppose thread 1 creates thread 2 and waits for it to finish. If thread 1 calls `wait()` before thread 2 runs, the count drops to −1 and thread 1 sleeps until thread 2 calls `post()`, bringing it back to zero. If thread 2 runs immediately and finishes before thread 1 gets to `wait()`, its `post()` leaves the count at one. Thread 1 can then decrement it to zero and continue without sleeping.

## The producer-consumer problem

We've already done most of the work. We can replace the corresponding waits and signals with semaphore operations. Be careful about taking a lock before waiting on a semaphore, though. That can lead to **deadlock**. Imagine a consumer holding the lock while waiting for data. The producer needs that same lock to add data, so it waits too. Narrow the scope of the lock. Wait for the resource first, then acquire the lock to access the buffer.

## Reader-writer locks

A writer needs exclusive access, but once one reader holds the lock, other readers can join it because reads leave the shared state unchanged. The writer has to wait for all readers to finish. A steady stream of readers can therefore starve the writer.

## The dining philosophers problem

Five philosophers sit around a circular table with one fork between each pair. Each philosopher needs both the left and right forks to eat. We protect each fork with a lock so that picking it up is atomic. Suppose everyone follows the same rule and reaches for the left fork first. If they all succeed, each ends up waiting for the fork on the right. Nobody can eat.

One solution is to have a single philosopher pick up the right fork first. That breaks the cycle of dependencies.

# Common concurrency bugs

## Bugs that don't involve deadlock

Most concurrency bugs fall into this category. I'll focus on two kinds.

### Atomicity violations

Some code is intended to run atomically, but its implementation lets another thread intervene. For example, we might check that a pointer is non-null, then dereference it. Another thread could set the pointer to null between those two operations. One fix is to protect both operations with a lock.

### Order violations

Because threads can run in different orders, memory accesses may occur in a different sequence from the one the programmer expected. We can fix this by enforcing the required order, for example by synchronizing the threads with a condition variable.

## Deadlock

### Necessary conditions

Deadlock requires all four of the following conditions. Remove any one of them and deadlock becomes impossible.
- **Mutual exclusion.** Only one thread at a time can hold a resource such as a mutex.
- **Hold and wait.** A thread holds one resource, such as a lock, while waiting for another.
- **No preemption.** A resource can't be forcibly taken away from its owner.
- **Circular wait.** The threads form a cycle in which each thread holds a resource needed by the next.

That gives us four prevention strategies, each targeting one condition.

#### Preventing circular wait

One idea is to impose an order on lock acquisition. A *total order* ranks every lock in the system. A thread needing locks 1 and 2 must acquire lock 1 first. In a complex system this can be difficult, so we can use a *partial order* that specifies the relative order of only certain locks.

#### Preventing hold and wait

Acquire all the necessary locks in one atomic operation. The catch is that we have to know every lock we'll need in advance. This makes encapsulation harder and reduces concurrency.

#### Allowing resources to be released

If a thread acquires lock 1 but can't get lock 2, have it voluntarily release lock 1.

Watch out for **livelock**. If another thread tries to take the locks in the opposite order, the two threads can keep failing to acquire their second lock, backing off, and trying again in sync forever.

This approach also complicates encapsulation. If the code acquires other resources along the way, such as memory, it must remember to release them too.

#### Avoiding mutual exclusion

Use hardware-supported atomic operations to build lock-free code.

### Scheduling

We can also avoid deadlock through scheduling. Run threads that don't compete for resources in parallel and serialize the ones that do.

### Detection and recovery

Another option is to let deadlocks happen, then detect them and recover.
