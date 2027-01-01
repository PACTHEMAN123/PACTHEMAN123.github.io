---
title: "CS144 Checkpoint 5: The Network Interface"
weight: 6
date: 2024-09-30T12:43:21+08:00
tags: [Computer-Networking]
summary: Connecting IP to Ethernet, using ARP to resolve hardware addresses, and queuing datagrams while we wait for replies.
---


## Overview

In this checkpoint we implement a **network interface**. A router or host can have several interfaces. Ours encapsulates IP datagrams in Ethernet frames for transmission over the physical link.

The question is how to build each frame and give it the correct destination hardware address.

A network interface usually keeps a table that maps **IP addresses to MAC addresses**. When we build a frame, we look up the next hop's IP address and use the corresponding hardware address.

When the lookup fails, we use the **Address Resolution Protocol (ARP)** to ask for the hardware address. The textbook covers the details. Here's how I implemented it.

## Implementation

This went pretty quickly, just a few hours. I followed the lab instructions almost to the letter, and once I'd fixed a few syntax errors, the code passed the tests on the first try.

### Member variables


```cpp
class NetworkInterface
{
...
private:
  // Human-readable name of the interface
  std::string name_;

  // The physical output port (+ a helper function `transmit` that uses it to send an Ethernet frame)
  std::shared_ptr<OutputPort> port_;
  void transmit( const EthernetFrame& frame ) const { port_->transmit( *this, frame ); }

  // Ethernet (known as hardware, network-access-layer, or link-layer) address of the interface
  EthernetAddress ethernet_address_;

  // IP (known as internet-layer or network-layer) address of the interface
  Address ip_address_;

  // Datagrams that have been received
  std::queue<InternetDatagram> datagrams_received_ {};

  // Mapping between next-hop IP address and Ethernet address
  // recording entry's exist time, delete entry if exceed 30s
  struct entry{
    EthernetAddress eaddr;
    size_t time;
  };
  std::unordered_map<uint32_t, entry> ip_map_ {};

  // Dategrams that wait to be sent
  struct dgram_buffered{
    InternetDatagram dgram;
    uint32_t ip;
  };
  std::vector<dgram_buffered> datagrams_buffered_ {};

  // send the buffered datagrams to dst after receive ARP
  void datagrams_clear( uint32_t dst );

  // Mapping between request IP and the time the ARP has been sent
  // if its time exceed 5 seconds, it should be discarded.
  std::unordered_map<uint32_t, size_t> ip_request_ {};
};
```

I added the following private members.
- `ip_map_` holds the lookup table. Each entry stores a hardware address and the age of the mapping, keyed by the raw IP address. I used an `unordered_map` because I mostly do lookups, rarely modify entries, and don't need them in order. It's a small optimization that probably makes little difference overall.
- `datagrams_buffered_` queues datagrams we can't send yet because we don't know the hardware address. I store the next hop's IP address alongside each datagram so I can find it and send it when the ARP reply arrives.
- `datagrams_clear()` sends the queued datagrams for an address once ARP resolves it.
- `ip_request_` tracks how long it's been since we sent an ARP request for each IP address. We have to wait five seconds before sending another request for the same address.

### send_datagram

```cpp
void NetworkInterface::send_datagram( const InternetDatagram& dgram, const Address& next_hop )
{
  auto it = ip_map_.find(next_hop.ipv4_numeric());
  if(it != ip_map_.end())
  {
    EthernetHeader header;
    header.type = EthernetHeader::TYPE_IPv4;
    header.dst = (it->second).eaddr;
    header.src = ethernet_address_;

    EthernetFrame frame;
    frame.header = header;
    frame.payload = serialize(dgram);
    transmit(frame);
  } else {
    // boardcast an ARP request
    if(ip_request_.find(next_hop.ipv4_numeric()) != ip_request_.end())
      return;

	dgram_buffered d;
    d.dgram = dgram;
    d.ip = next_hop.ipv4_numeric();
    datagrams_buffered_.push_back(d);
    ip_request_.insert({next_hop.ipv4_numeric(), 0});

    ARPMessage arp;
    arp.opcode = ARPMessage::OPCODE_REQUEST;
    arp.sender_ip_address = ip_address_.ipv4_numeric();
    arp.sender_ethernet_address = ethernet_address_;
    arp.target_ip_address = next_hop.ipv4_numeric();

    EthernetHeader header;
    header.type = EthernetHeader::TYPE_ARP;
    header.dst = ETHERNET_BROADCAST;
    header.src = ethernet_address_;

    EthernetFrame frame;
    frame.header = header;
    frame.payload = serialize(arp);
    transmit(frame);
  }
}
```

The handout covers most of the logic, but there's one detail worth pointing out. Checkpoint 5 runs sequentially. Maybe Checkpoint 6 runs things concurrently? I originally sent the ARP request before queuing the datagram. That passed Checkpoint 5 and failed Checkpoint 6. Queue the datagram first, then send the request. If the reply arrives before the datagram reaches the queue, we miss our chance to send it.

### recv_frame

```cpp
void NetworkInterface::datagrams_clear( uint32_t dst)
{
  auto it = ip_map_.find(dst);
  for(auto i = datagrams_buffered_.begin(); i != datagrams_buffered_.end();) {
    dgram_buffered d = *i;
    if(d.ip == dst) {
      EthernetHeader header;
      header.type = EthernetHeader::TYPE_IPv4;
      header.dst = (it->second).eaddr;
      header.src = ethernet_address_;

      EthernetFrame frame;
      frame.header = header;
      frame.payload = serialize(d.dgram);
      transmit(frame);
      i = datagrams_buffered_.erase(i);
    } else {
      i ++;
    }
  }
}


void NetworkInterface::recv_frame( const EthernetFrame& frame )
{
  if(frame.header.dst != ETHERNET_BROADCAST && frame.header.dst != ethernet_address_)
    return;

  if(frame.header.type == EthernetHeader::TYPE_IPv4) {
    InternetDatagram dgram;
    if(parse(dgram, frame.payload))
      datagrams_received_.push(dgram);
  }

  if(frame.header.type == EthernetHeader::TYPE_ARP) {
    ARPMessage arp;
    if(parse(arp, frame.payload) == false)
      return;

    if(arp.opcode == ARPMessage::OPCODE_REPLY) {
      ip_map_.insert({arp.sender_ip_address, {arp.sender_ethernet_address, 0}});
      datagrams_clear(arp.sender_ip_address);

      auto it = ip_request_.find(arp.sender_ip_address);
      if(it != ip_request_.end())
        ip_request_.erase(it);
    }

    if(arp.opcode == ARPMessage::OPCODE_REQUEST) {
      ip_map_.insert({arp.sender_ip_address, {arp.sender_ethernet_address, 0}});

      auto it = ip_request_.find(arp.sender_ip_address);
      if(it != ip_request_.end())
        ip_request_.erase(it);

      // send an ARP reply if ask for our address
      if(arp.target_ip_address == ip_address_.ipv4_numeric()){
        ARPMessage ar;
        ar.opcode = ARPMessage::OPCODE_REPLY;
        ar.sender_ip_address = ip_address_.ipv4_numeric();
        ar.sender_ethernet_address = ethernet_address_;
        ar.target_ip_address = arp.sender_ip_address;
        ar.target_ethernet_address = arp.sender_ethernet_address;

        EthernetHeader header;
        header.type = EthernetHeader::TYPE_ARP;
        header.dst = arp.sender_ethernet_address;
        header.src = ethernet_address_;

        EthernetFrame f;
        f.header = header;
        f.payload = serialize(ar);
        transmit(f);
      }

    }
  }
}
```

There's little to add here. Remember to reset the timer, then follow the handout for the rest.

### tick

```cpp
void NetworkInterface::tick( const size_t ms_since_last_tick )
{
  // check the time of the request ARP
  for(auto it = ip_request_.begin(); it != ip_request_.end();) {
    it->second += ms_since_last_tick;
    if(it->second >= 5000)
      it = ip_request_.erase(it);
    else
      it++;
  }

  // check the time of the mapping between IP address and Ethernet address
  for(auto it = ip_map_.begin(); it != ip_map_.end();) {
    (it->second).time += ms_since_last_tick;
    if((it->second).time >= 30000)
      it = ip_map_.erase(it);
    else
      it++;
  }
}
```

We keep two kinds of timers. One tracks the age of each IP-to-MAC mapping. The other tracks the time since we last sent an ARP request for a given IP address.
