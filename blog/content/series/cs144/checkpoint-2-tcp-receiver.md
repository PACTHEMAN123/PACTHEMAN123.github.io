---
title: "CS144 Checkpoint 2: The TCP Receiver"
weight: 3
date: 2024-09-19T14:40:57+08:00
tags: [Computer-Networking]
summary: Implementing a TCP receiver that converts between 32-bit sequence numbers and 64-bit stream indices and advertises its acknowledgment number and window size.
---


## Overview

In this lab we implement the receiving side of TCP, focusing on **acknowledgments** and **flow control**.

## From 64-bit indices to 32-bit sequence numbers

First, we need to convert stream indices from the previous lab to the sequence numbers carried in TCP segments. The handout points out a few properties of sequence numbers.
- They are 32 bits wide and form an abelian group under addition modulo 2³².
- The starting value can be random. We call it the initial sequence number (ISN).
- The SYN at the beginning of a stream and the FIN at the end each consume a sequence number.

To make things easier, we define a 64-bit **absolute sequence number**. The ISN corresponds to absolute sequence number zero, and we count up from there. A byte's stream index is its absolute sequence number minus one, since SYN occupies position zero.

- `wrap` converts an absolute sequence number into a TCP sequence number.
- `unwrap` converts a TCP sequence number back into an absolute sequence number.

Several absolute sequence numbers can wrap to the same TCP sequence number. We choose the one closest to the checkpoint. I compare absolute distances to handle the boundary cases.

```cpp
Wrap32 Wrap32::wrap( uint64_t n, Wrap32 zero_point )
{
  return zero_point + static_cast<uint32_t>(n);
}

uint64_t Wrap32::unwrap( Wrap32 zero_point, uint64_t checkpoint ) const
{
  uint64_t offset = static_cast<uint64_t>(raw_value_ - zero_point.raw_value_);
  uint64_t t = offset + (checkpoint & 0xffffffff00000000);
  uint64_t dis1 = (t + (1UL << 32) > checkpoint) ? (t + (1UL << 32) - checkpoint) : (checkpoint - t - (1UL << 32));
  uint64_t dis2 = (t > checkpoint) ? (t - checkpoint) : (checkpoint - t);
  uint64_t dis3 = (t - (1UL << 32) > checkpoint) ? (t - (1UL << 32) - checkpoint) : (checkpoint - t + (1UL << 32));
  uint64_t ans;
  if(dis1 < dis2){
    if(dis1 < dis3)
      ans = t + (1UL << 32);
    else
      ans = t - (1UL << 32);
  } else {
    if(dis2 < dis3)
      ans = t;
    else
      ans = t - (1UL << 32);
  }
  return ans;
}
```

## TCP receiver

Now we can implement the receiver itself. I'll show the class members first and explain them below.

```cpp
class TCPReceiver
{
...
private:
  Reassembler reassembler_;
  Wrap32 ISN {0};
  bool ISN_recv {false};
  uint64_t ack_abseqno {};
};
```

The handout covers the basic ideas, but I found a couple of details unclear.

- The `ackno` we send depends on how many bytes we've received and assembled in order. Use the position of the first unassembled byte to calculate it.
- Remember that both SYN and FIN consume sequence numbers. Account for each of them in `ackno` as you reach it.

The handout covers the rest of the implementation. Reading it a few times and following the debug output helped me understand what the program was doing.

```cpp
void TCPReceiver::receive( TCPSenderMessage message )
{
  if(message.RST){
    reassembler_.reader().set_error();
    return;
  }

  if(message.SYN){
    ISN = message.seqno;
    ISN_recv = true;
    reassembler_.insert(0, message.payload, message.FIN);
    ack_abseqno += message.sequence_length();
    return;
  }

  if(!ISN_recv)
    return;


  uint64_t first_unindex = reassembler_.writer().bytes_pushed();
  reassembler_.insert(message.seqno.unwrap(ISN, first_unindex)-1, message.payload, message.FIN);
  ack_abseqno = reassembler_.writer().bytes_pushed() + 1;
  if(reassembler_.writer().is_closed())
    ack_abseqno += 1;
}


TCPReceiverMessage TCPReceiver::send() const
{
  TCPReceiverMessage t;
  if(ISN_recv){
    t.ackno = Wrap32::wrap(ack_abseqno, ISN);
  }

  if(reassembler_.reader().has_error())
    t.RST = true;

  t.window_size = (reassembler_.writer().available_capacity() > UINT16_MAX) ? UINT16_MAX : reassembler_.writer().available_capacity();
  return t;
}
```
