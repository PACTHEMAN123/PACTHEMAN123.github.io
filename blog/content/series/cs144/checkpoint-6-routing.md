---
title: "CS144 Checkpoint 6: Routing with Longest Prefix Match"
weight: 7
date: 2024-09-30T12:43:27+08:00
tags: [Computer-Networking]
summary: Implementing a router that selects the next hop and outgoing interface using longest prefix match.
---


## Overview

There are eight labs, but this is really the last implementation lab. The eighth checks whether everything works on a real network. In Checkpoint 6 we implement forwarding. Our router receives datagrams on different network interfaces and has to send each one out through the correct interface. It chooses that interface using **longest prefix match**.

We need to maintain a routing table and process each datagram according to the **match and action** rules in that table.

This turned out to be surprisingly simple. We don't even need to implement a routing algorithm to compute the routes.

## Implementation

### Member variables

```cpp
class Router
{
...
private:
  // The router's collection of network interfaces
  std::vector<std::shared_ptr<NetworkInterface>> _interfaces {};

  // the routing table
  struct route_entry{
    uint32_t route_prefix;
    uint8_t prefix_length;
    std::optional<Address> next_hop;
    size_t interface_num;
  };
  std::vector<route_entry> route_table {};
};
```

The data structure is simple because all we need to store is the routing table.

### add_route

```cpp
void Router::add_route( const uint32_t route_prefix,
                        const uint8_t prefix_length,
                        const optional<Address> next_hop,
                        const size_t interface_num )
{
  cerr << "DEBUG: adding route " << Address::from_ipv4_numeric( route_prefix ).ip() << "/"
       << static_cast<int>( prefix_length ) << " => " << ( next_hop.has_value() ? next_hop->ip() : "(direct)" )
       << " on interface " << interface_num << "\n";

  route_entry re;
  re.route_prefix = route_prefix;
  re.prefix_length = prefix_length;
  re.next_hop = next_hop;
  re.interface_num = interface_num;
  route_table.push_back(re);
}
```

Just store the arguments in a new table entry.

### route

```cpp
// Go through all the interfaces, and route every incoming datagram to its proper outgoing interface.
void Router::route()
{
  for(size_t i = 0; i < _interfaces.size(); i++) {
    // for each datagram
    while(!((interface(i)->datagrams_received()).empty())) {

      InternetDatagram dgram = interface(i)->datagrams_received().front();

      // search the routing table and match
      uint32_t dst = dgram.header.dst;
      uint32_t longest_length = 0;
      route_entry *longest_prefix_match = nullptr;
      auto it = route_table.begin();
      for(; it != route_table.end(); it++) {
        route_entry e = *it;

        // search the match
        if(e.prefix_length == 0) {
          if(longest_length == 0)
            longest_prefix_match = &(*it);
          continue;
        }

        uint32_t prefix1 = (dst >> (32 - e.prefix_length)) << (32 - e.prefix_length);
        uint32_t prefix2 = (e.route_prefix >> (32 - e.prefix_length)) << (32 - e.prefix_length);

        if(prefix1 == prefix2) {
          // among the match, choose the longest-prefix-match route
          if(e.prefix_length > longest_length) {
            longest_length = e.prefix_length;
            longest_prefix_match = &(*it);
          }
        }
      }

      // if not found, drop the datagram
      if(longest_prefix_match == nullptr) {
        interface(i)->datagrams_received().pop();
        continue;
      }


      // decrement TTL
      if(dgram.header.ttl == 0 || dgram.header.ttl == 1) {
        interface(i)->datagrams_received().pop();
        continue;
      }
      dgram.header.ttl -= 1;
      dgram.header.compute_checksum();

      // send modified datagram to appropriate interface
      if(longest_prefix_match->next_hop.has_value())
        interface(longest_prefix_match->interface_num)->send_datagram(dgram, (longest_prefix_match->next_hop).value());
      else
        interface(longest_prefix_match->interface_num)->send_datagram(dgram, Address::from_ipv4_numeric(dgram.header.dst));
      interface(i)->datagrams_received().pop();
    }

  }
}
```

The handout covers most of what to do. If you've made it this far, this part is pretty easy. Double-check the bit operations and print some debug output if you're unsure. There are two things to remember when `prefix_length` is zero. First, handle that case before doing the shift. Shifting a 32-bit unsigned integer by 32 bits is **undefined behavior**. Second, a prefix of length zero matches **every IP address**. It's the default route!
