---
title: "CS144 Checkpoint 0: Getting Started with Byte Streams"
weight: 1
date: 2024-09-12T17:34:39+08:00
tags: [Computer-Networking]
summary: Setting up the CS144 lab on macOS, building webget, and implementing a byte stream with a fixed capacity.
---


# Setup

> A quick guide for macOS users


- Install UTM and download the **matching** archive from the course website. Extract it and open the VM in UTM.
- My VM didn't seem to have port forwarding set up by default. I'm still fuzzy on the details, but a bit of Googling helped. In the VM settings, go to Network and set **Network Mode** to **Emulated VLAN**. The port forwarding option should now appear. Set the guest port to 22 and the host port to 2222.
- You can now connect from Terminal on your Mac with `ssh -p 2222 cs144@localhost`.

# Networking by hand

I played around with the exercises in the handout until I hit a step that required a Stanford student account.

# webget

I found managing the project in Vim a bit of a pain. After looking around, I learned that VS Code can connect to a VM over SSH. Follow the official VS Code instructions and make sure you use the exact SSH command above. Once connected, you can open and edit the VM's folders in VS Code on your Mac.

```cpp
void get_URL( const string& host, const string& path )
{
  //cerr << "Function called: get_URL(" << host << ", " << path << ")\n";
  TCPSocket tcp_socket;
  const Address host_addr(host, "http");

  tcp_socket.connect(host_addr);

  const string request = "GET "+path+" HTTP/1.1\r\nHost:"+host+"\r\nConnection: close\r\n\r\n";
  tcp_socket.write(request);

  while(!tcp_socket.eof()) {
    string buf;
    tcp_socket.read(buf);
    cout << buf;
  }
  tcp_socket.close();
  //cerr << "Warning: get_URL() has not been implemented yet.\n";
}
```

Exactly ten lines, excluding braces.

# Byte stream

I started with a string as my byte stream's backing store. It sailed through the first seven tests and timed out on `stress_test`. I figured I was spending too much time copying and modifying strings, so I went looking for a faster data structure in the C++ standard library.

While debugging a version that used a queue, I realized I'd misunderstood `peek`. I was returning just the first byte. I needed to return a read-only view of the buffer. That explained the timeout, and I could keep using a string.

```cpp
// byte_stream.hh
class ByteStream
{
public:
  explicit ByteStream( uint64_t capacity );

  // Helper functions (provided) to access the ByteStream's Reader and Writer interfaces
  Reader& reader();
  const Reader& reader() const;
  Writer& writer();
  const Writer& writer() const;

  void set_error() { error_ = true; };       // Signal that the stream suffered an error.
  bool has_error() const { return error_; }; // Has the stream had an error?

protected:
  // Please add any additional state to the ByteStream here, and not to the Writer and Reader interfaces.
  std::string buffer_{};
  uint64_t capacity_;
  uint64_t bytes_pushed_{};
  uint64_t bytes_popped_{};
  bool error_ {};
  bool closed_{};
};
```

That took me a while to figure out.

```cpp
// byte_stream.cc

#include "byte_stream.hh"

using namespace std;

ByteStream::ByteStream( uint64_t capacity ) : capacity_( capacity ) {}

bool Writer::is_closed() const
{
  return writer().closed_;
}

void Writer::push( string data )
{
  uint64_t cap = writer().available_capacity();
  if(data.length() > cap)
  {
    data = data.substr(0, cap);
  }

  writer().buffer_ += data;
  writer().bytes_pushed_ += data.size();
  return;
}

void Writer::close()
{
  writer().closed_ = true;
}

uint64_t Writer::available_capacity() const
{
  return (writer().capacity_ - writer().buffer_.size());
}

uint64_t Writer::bytes_pushed() const
{
  return writer().bytes_pushed_;
}

bool Reader::is_finished() const
{
  bool b = (reader().buffer_.size() == 0? true: false)
    && (reader().closed_);
  return b;
}

uint64_t Reader::bytes_popped() const
{
  return reader().bytes_popped_;
}

string_view Reader::peek() const
{
  string_view view = reader().buffer_;
  return view;
}

void Reader::pop( uint64_t len )
{
  // Your code here.
  reader().buffer_ = reader().buffer_.substr(len);
  reader().bytes_popped_ += len;
}

uint64_t Reader::bytes_buffered() const
{
  // Your code here.
  return reader().buffer_.size();
}
```


Checkpoint 0 was a warm-up. I could finish it without knowing much about how networks work. I spent most of my time getting comfortable with C++ syntax and idioms, trying to match the style of the starter code.
