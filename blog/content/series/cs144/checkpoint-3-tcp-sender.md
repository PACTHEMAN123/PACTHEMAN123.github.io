---
title: "CS144 Checkpoint 3: The TCP Sender"
weight: 4
date: 2024-09-24T09:40:47+08:00
tags: [Computer-Networking]
summary: Building a TCP sender that tracks the receive window and outstanding segments and retransmits data when the timer expires.
---



## Overview

This lab covers the sending side of TCP.

> All the receiver has to do is receive. The sender has a lot more to worry about...

The sender has three main jobs.
- Use the information from the receiver to fill its window with the largest segments we can send.
- Keep track of segments we've **sent but haven't received acknowledgments for**.
- Retransmit on timeout.



## Implementation

Here's my implementation so far. I may still change it. It's a mess of code I wrote to get the tests to pass, and if I run into serious bugs later, I'll probably have to refactor it.

### Member variables

```cpp
class TCPSender
{
...
private:
  // Variables initialized in constructor
  ByteStream input_;
  Wrap32 isn_;
  uint64_t initial_RTO_ms_;
  uint64_t RTO_ {initial_RTO_ms_};
  uint64_t next_seqno_ {};
  bool is_retry_ {false};
  uint64_t retrans_times_ {};
  bool has_send_SYN {false};
  bool has_send_FIN {false};
  uint64_t window_size_ {1};
  std::list<TCPSenderMessage> segments {};
  struct retransmission_timer {
    bool has_on {false};
    uint64_t t {};
    uint64_t expire_time;
  } alarm;
};
```

### push

This is easily the messiest part of the whole thing. Two problems stand out.
- Too much copy and paste. Almost identical code for starting the timer appears four times in a single function. Changing that later will be a pain.
- Ugly conditionals. I haven't found a way to handle most cases uniformly yet, so the branches got pretty unwieldy.

```cpp
void TCPSender::push( const TransmitFunction& transmit )
{
  // if window_size_ < sequence_numbers_in_flight(),
  // the following sz will be a huge number(due to uint) and cost terrible situation...
  if(window_size_ < sequence_numbers_in_flight())
    return;

  // sz : the numbers of bytes sender should try to fill in
  uint64_t sz = window_size_ - sequence_numbers_in_flight();
  uint64_t length;

  // special case
  if(sz == 0 && window_size_ == 0){
    sz = 1;
  }

  // special case: SYN + FIN
  if(sz > 0 && next_seqno_ == 0 && input_.reader().is_finished() && !has_send_SYN && !has_send_FIN){
    TCPSenderMessage t;
    t.FIN = true;
    t.SYN = true;
    has_send_SYN = true;
    has_send_FIN = true;
    t.seqno = Wrap32::wrap(next_seqno_, isn_);
    if(input_.has_error())
      t.RST = true;
    transmit(t);
    segments.push_back(t);
    if(alarm.has_on == false){
      alarm.has_on = true;
      alarm.t = 0;
      alarm.expire_time = RTO_;
    }
    sz -= 2;
    next_seqno_ += 2;
    return;
  }

  // special case: only FIN
  if(sz > 0 && input_.reader().bytes_buffered() == 0 && input_.reader().is_finished() && !has_send_FIN){
    TCPSenderMessage t;
    t.FIN = true;
    has_send_FIN = true;
    t.seqno = Wrap32::wrap(next_seqno_, isn_);
    if(input_.has_error())
      t.RST = true;
    transmit(t);
    segments.push_back(t);
    if(alarm.has_on == false){
      alarm.has_on = true;
      alarm.t = 0;
      alarm.expire_time = RTO_;
    }
    sz -= 1;
    next_seqno_ += 1;
    return;
  }

  // normol case
  while(sz > 0 && input_.reader().bytes_buffered()){
    TCPSenderMessage t;
    uint64_t bufsz = input_.reader().bytes_buffered();
    uint64_t maxsz = TCPConfig::MAX_PAYLOAD_SIZE;


    if(input_.reader().bytes_popped() == 0 && next_seqno_ == 0){
      t.SYN = true;
      bufsz += 1;
      maxsz += 1;
    }


    if(input_.writer().is_closed()){
      t.FIN = true;
      bufsz += 1;
      maxsz += 1;
      if((bufsz > sz && maxsz > sz) || (maxsz < sz && maxsz < bufsz)){
        t.FIN = false;
        bufsz -= 1;
        maxsz -= 1;
      }
    }

    t.payload = input_.reader().peek();
    length = min({sz, maxsz, bufsz}) - t.SYN - t.FIN;
    t.payload = t.payload.substr(0, length);
    t.seqno = Wrap32::wrap(next_seqno_, isn_);
    if(input_.has_error())
      t.RST = true;

    input_.reader().pop(t.payload.size());
    sz -= t.sequence_length();

    if(t.sequence_length()){
      transmit(t);
      if(t.SYN)
        has_send_SYN = true;
      if(t.FIN)
        has_send_FIN = true;
      segments.push_back(t);
      if(window_size_ == 0)
        is_retry_ = true;
    }


    next_seqno_ += t.sequence_length();

    if(alarm.has_on == false){
      alarm.has_on = true;
      alarm.t = 0;
      alarm.expire_time = RTO_;
    }

  }

  if(sz > 0 && input_.reader().bytes_buffered() == 0 && input_.reader().bytes_popped() == 0 && next_seqno_ == 0 && !has_send_SYN){
    // send isn and syn with 0 payload
    TCPSenderMessage t;
    t.SYN = true;
    has_send_SYN = true;
    t.seqno = Wrap32::wrap(next_seqno_, isn_);
    if(input_.has_error())
      t.RST = true;
    transmit(t);
    segments.push_back(t);
    if(alarm.has_on == false){
      alarm.has_on = true;
      alarm.t = 0;
      alarm.expire_time = RTO_;
    }
    sz -= 1;
    next_seqno_ += 1;
  }
}
```


If I had to implement this again, these are the edge cases I'd watch out for.
- Both SYN and FIN take up space in the window.
    - SYN is relatively easy to handle.
    - FIN is trickier. Even if a segment carries the last byte in the stream, there might be no room in the window for FIN. In my code, I leave FIN off if `sz` is the limiting factor. I do the same when the maximum payload size is the limiting factor.
- If the advertised window is smaller than the number of outstanding sequence numbers, stop pushing data.
- A zero-sized window needs special handling.
    - Have `push` **act as though** the window size were one, while leaving the actual `window_size_` alone. Sending a probe gives the receiver a chance to tell us when its window opens up again.
    - Segments sent in this situation need a different retransmission policy, which I'll cover below.


### receive

For `receive`, I mostly followed the handout. Check `ackno`, remove any fully acknowledged segments from the outstanding list, and update the window size. When the window becomes nonzero, update `is_retry_` to change how we handle retransmission timeouts, as described below. Reject any acknowledgment for data we haven't sent yet. An `ackno` that large is invalid.

```cpp
void TCPSender::receive( const TCPReceiverMessage& msg )
{
  if(msg.RST)
    input_.set_error();

  if(msg.ackno->unwrap(isn_, input_.reader().bytes_popped()) > next_seqno_)
    return;

  for(auto it = segments.begin(); it != segments.end();){
    if(msg.ackno->unwrap(isn_, input_.reader().bytes_popped())
    >= (*it).seqno.unwrap(isn_, input_.reader().bytes_popped())
    + (*it).sequence_length())
    {
      it = segments.erase(it);
      RTO_ = initial_RTO_ms_;
      alarm.t = 0;
      alarm.expire_time = RTO_;
      retrans_times_ = 0;
    } else {
      it++;
    }
  }

  window_size_ = msg.window_size;
  if(window_size_)
    is_retry_ = false;
}
```


### tick

In `tick`, add the elapsed time to `alarm`, our timer. Here's the retransmission policy I used.
- When `push` sends a segment, start the timer if it isn't running already.
- When `receive` gets a valid acknowledgment, remove every segment whose sequence numbers are all below `ackno`. The receiver already has those segments, so we'll never have to retransmit them.
- When the timer expires in `tick`, retransmit the oldest outstanding segment, set the timeout interval, and restart the timer.
    - If the window size is zero, keep the same timeout interval. We need to keep checking whether the receiver has space.
    - If the window size is nonzero, double the interval. A timeout could indicate network congestion.

```cpp
void TCPSender::tick( uint64_t ms_since_last_tick, const TransmitFunction& transmit )
{
  alarm.t += ms_since_last_tick;
  if(segments.empty())
    return;

  if(alarm.t >= alarm.expire_time){
    retrans_times_ += 1;
    transmit(segments.front());
    alarm.t = 0;
    if(!is_retry_)
      RTO_ *= 2;
    alarm.expire_time = RTO_;
  }
}
```


### make_empty_message

This creates an empty message that doesn't need a retransmission timer.

```cpp
TCPSenderMessage TCPSender::make_empty_message() const
{
  TCPSenderMessage t;
  t.seqno = Wrap32::wrap(next_seqno_, isn_);
  if(input_.has_error())
    t.RST = true;
  return t;
}
```

### Other methods

```cpp
uint64_t TCPSender::sequence_numbers_in_flight() const
{
  uint64_t num = 0;
  for(auto it = segments.begin(); it != segments.end(); it++){
    num += (*it).sequence_length();
  }
  return num;
}

uint64_t TCPSender::consecutive_retransmissions() const
{
  return retrans_times_;
}
```


## A few tips

- You can pass every test in the earlier labs and still run into trouble at Checkpoint 4. A real network can expose cases the tests miss. I haven't started Checkpoint 4 yet, but I'm bracing myself for every bug from Checkpoints 1 through 3 to show up at once.
- **Read the handout carefully** and have a rough plan before writing code. At the very least, make sure you've understood the requirements. If you can't explain what the differential test is doing, there's probably something you missed or misunderstood.
- Will you end up writing code around the tests? Probably. The handout sometimes spends a single line on the expected behavior. The tests regularly uncover cases you never thought of, or ones you were sure your code handled. Figure out what the correct behavior should be first.
