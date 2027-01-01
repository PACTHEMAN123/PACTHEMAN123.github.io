---
title: "CS144 Checkpoint 1: Reassembling a Byte Stream"
weight: 2
date: 2024-09-12T17:34:56+08:00
tags: [Computer-Networking]
summary: How do you turn fragments that arrive out of order into an ordered byte stream? My experience designing, implementing, and debugging the Reassembler.
---


## Overview

Our job is to build a nifty little class called `Reassembler` that takes substrings arriving out of order and puts them back in sequence. I take `capacity` to mean the size of the byte stream's buffer and `available_capacity` to mean the space still available in it. I'll call the range of indices that fit in that space the **receive window**.

## First attempt

Once I understood the problem, it sounded straightforward. I'd keep the incoming substrings in a linked list, sorted by the index of their first byte. Whenever a substring arrived with `first_index` equal to `next_byte`, I'd insert it into the list, scan the list, and push all the contiguous substrings into the byte stream. It looked great on paper. As I worked my way through the tests, I found quite a few cases I'd missed.

- A substring can start before `next_byte`. If any of it falls inside the receive window, we still have to write that part.

- If the end of a substring extends past the window, trim it. Clear `is_last_substring` on the part we keep, or we'll close the stream too early.

- Overlaps are allowed anywhere in the window. We can overwrite bytes until we've pushed them into the buffer.

- The pending byte count has to account for overlaps, too. Count each byte only once, even if we overwrite it.

I was thrilled to see all the early tests pass. Just as I was about to call it a day, the last test failed. The data I read back was different from what I'd written. How?!

By then my code was such a mess that I couldn't tell where the bug was, and the sheer volume of data made debugging painful. I decided to start over.

## The version that worked

```cpp
// reassembler.hh

class Reassembler
{
...
private:
  ByteStream output_; // the Reassembler writes to this ByteStream
  uint64_t next_byte{}; // store the next byte's index aka. first unassembled index
  class substring
  {
    public:
    std::string data{};
    uint64_t first_byte{};
    bool is_last_substring{};
  };
  std::list<substring> substrings{};
  uint64_t unaccept_index(); // return the first unacceptable byte index
  uint64_t unpopped_index(); // return the first unpopped byte index
  uint64_t finish_index = 0xfffffffff;
  void update(substring &st); // scan the area and push all continous bytes in bytestream
};
```

Here's what the members of `Reassembler` do.
- **next_byte** tracks the index of the first byte we haven't assembled yet.
- **substrings** holds the incoming substrings in ascending order of `first_byte`. I wanted fast insertion and deletion, so I chose `std::list`, a doubly linked list.
- **unaccept_index** gives the first index beyond the window.
- **finish_index** marks the end of the stream. I initialize it to a large value so that an empty, nonfinal substring at the start won't prematurely end the stream.
- **update** maintains the list of substrings. More on that below.

Now for the tricky part. Here's how I broke it down.

### insert

In `insert`, I handle each incoming substring according to where it falls relative to the window.

- If it's entirely outside, discard it. A window of size zero needs special handling.
- If part of it precedes `next_byte`, trim the front.
- If any bytes are at or beyond `unaccept_index()`, trim the tail. Remember to clear `is_last_substring` because the remaining substring no longer reaches the end of the stream.

*We might need to trim both ends of the same substring!*

After handling those cases, I pass any substring I've kept to `update`, which adds it to the list and does all the heavy lifting.

### update

Before we call `update`, we know that none of the substrings in the list overlap. Every call to `update` resolves all overlaps before it returns.

Here's how `update` works.

- Find the insertion point for `st` that keeps the list sorted by `first_byte`.
- Check the preceding node. Only the immediate predecessor can overlap.
    - Skip this step if `st` is already at the front.
    - If the previous substring contains all of `st`, discard `st`. Otherwise we'd have to split the previous substring in two.
    - If they don't overlap, there's nothing to do.
    - If they overlap partially, trim the previous substring. This avoids changing `first_byte` and potentially having to reorder the list.
- Check the following substrings. Keep going until you find one that doesn't overlap.
    - Skip this step if `st` is already at the end.
    - If the next substring doesn't overlap with `st`, stop. None of the later substrings can overlap either.
    - If the next substring contains `st`, discard `st`. This can happen only when they have the same `first_byte`. Conversely, if `st` contains the next substring, discard that substring.
    - If they overlap partially, trim the next substring. Trimming `st` might be cleaner, but this version passes the tests.
- Always check for newly contiguous data. It's a bit like a tile-matching game. Keep clearing substrings from the front until you hit the first gap.
- Check whether the stream is complete.

### Key parts of the implementation

The rewrite is easier to follow, and I left fairly detailed comments. I think I picked up more of my coding style from xv6 than from C++, though I did use a few modern C++ features.

```cpp
// in reassembler.cc
#include "reassembler.hh"
using namespace std;


void Reassembler::update(substring &st)
{
  // since we will handler overlap every time,
  // we assume overlaping substrings dont exist.

  // 1.find the pos and insert.
  list<substring>::iterator it = substrings.begin();
  list<substring>::iterator backit = substrings.begin();
  list<substring>::iterator fowdit = substrings.begin();

  for(; it != substrings.end(); it++)
    if((*it).first_byte >= st.first_byte)
      break;
  it = substrings.insert(it, st);

  // 2.check the substring before pos.
  if(it != substrings.begin()){
    backit = it;
    backit --;

    substring t = (*backit);
    // case 1: st totally inside the substring. delete the st.
    if((*backit).first_byte + (*backit).data.size() >= st.first_byte + st.data.size()){
      substrings.erase(it);
      goto push;
    }

    // case 2: st overlap part of it. edit the substring.
    if((*backit).first_byte + (*backit).data.size() < st.first_byte + st.data.size()){
      (*backit).data = (*backit).data.substr(0, st.first_byte - (*backit).first_byte);
    }

    // case 3: no overlap. do nothing.
  }


  // 3.check the substring after pos.
  if(it == substrings.end())
    goto push;

  fowdit = it;
  fowdit++;
  for(; fowdit != substrings.end();){
    // case 1: no overlap.
    if((*fowdit).first_byte >= st.first_byte + st.data.size())
      break;

    // case 2: st totally inside the substring. delete the st.
    if((*fowdit).first_byte == st.first_byte && (*fowdit).data.size() >= st.data.size()){
      substrings.erase(it);
      goto push;
    }

    // case 3: substring totally inside the st. delete the substring.
    if((*fowdit).first_byte + (*fowdit).data.size() <= st.first_byte + st.data.size()){
      fowdit = substrings.erase(fowdit);
      continue;
    }

    // case 4: st overlap part of it. edit the substring.
    if((*fowdit).first_byte + (*fowdit).data.size() > st.first_byte + st.data.size()){
      (*fowdit).data = (*fowdit).data.substr(st.first_byte + st.data.size() - (*fowdit).first_byte);
      (*fowdit).first_byte = st.first_byte + st.data.size();
    }
    fowdit++;
  }

push:
  // 4.scan the list and push possible substrings
  substring t;
  while(!substrings.empty()){
    t = substrings.front();

    if(t.first_byte == next_byte){
      output_.writer().push(t.data);
      next_byte += t.data.size();
      substrings.pop_front();
    } else
      break;
  }

  if(t.first_byte + t.data.size() == finish_index && substrings.empty()){
    output_.writer().close();
  }

  return;
}

void Reassembler::insert( uint64_t first_index, string data, bool is_last_substring )
{
  // pack it up.
  substring st;
  st.first_byte = first_index;
  st.is_last_substring = is_last_substring;
  st.data = data;

  // get the finish byte index
  if(st.is_last_substring){
    finish_index = first_index + data.size();
  }
  // if the substring totally outside the available area, discarded.
  if(first_index + data.size() < next_byte || first_index >= unaccept_index()){
    return;
  }

  // if no space for substring, discarded.
  if(next_byte == unaccept_index())
    return;

  // if the substring have bytes outside the available area, cut it.
  // case 1: head outbound.
  if(st.first_byte < next_byte){
    st.data = st.data.substr(next_byte - st.first_byte);
    st.first_byte = next_byte;
  }

  // case 2: tail outside.
  if(st.first_byte + st.data.size() > unaccept_index()){
    st.data = st.data.substr(0, unaccept_index() - st.first_byte);
    st.is_last_substring = false;
  }

  // finish process, push into the list.
  update(st);

  return;
}

uint64_t Reassembler::bytes_pending() const
{
  uint64_t used_bytes = 0;
  for(substring i: substrings){
    used_bytes += i.data.size();
  }
  return used_bytes;
}


uint64_t Reassembler::unpopped_index()
{
  return output_.writer().bytes_pushed();
}

uint64_t Reassembler::unaccept_index()
{
  return next_byte + output_.writer().available_capacity();
}

```

## Lessons learned

My second attempt actually failed at the same point. This time I took a different approach to debugging.

First, I ran this command in `minnow/build`.

`ctest -R '^reassembler_speed_test$'`

I compared `minnow/build/Testing/Temporary/LastTest.log` with the debug output I had added to `reassembler.cc` and finally found the problem. I've removed those debug prints from the code above.

A couple of the bigger mistakes I found along the way were these.
- In `backit == it++`, I forgot that the expression advances `it`.
- In `insert`, a substring that extended past both ends of the window behaved differently from what I expected. After trimming one end, I forgot to use the updated `st` when checking the other.

This took me two to three days in total, largely because I was still getting used to C++.
