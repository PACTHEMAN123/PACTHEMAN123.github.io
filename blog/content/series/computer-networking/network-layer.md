---
title: "Computer Networking: The Network Layer"
weight: 3
date: 2024-09-26T19:21:32+08:00
tags: [Computer-Networking]
summary: A look at the data and control planes of a router, IPv4 and IPv6, routing algorithms, and BGP.
---

# Overview

## The basics

We can divide the network layer into a **data plane** and a **control plane**. The data plane handles what happens at each router. The control plane coordinates the network as a whole. Before we get into the details, let's distinguish two operations.

- **Forwarding.** A router moves a packet from an incoming link to the appropriate outgoing link, or blocks it.
- **Routing.** The network layer determines which path a packet should take through the network. A **routing algorithm** computes that path.

---

> ***Part 1. The data plane***

## The network service model

The Internet offers **best-effort service**. Roughly speaking, *I'll do my best, but I can't promise anything.*

A packet switch that makes forwarding decisions based on fields in a link-layer frame is a **link-layer switch**. A packet switch that makes those decisions at the network layer is a **router**.

# Inside a router

A typical router has four main components.

- Input ports
- Switching fabric
- Output ports
- Routing processor

## Input port processing

At the input port, the router looks up the appropriate output port in a **forwarding table**. The switching fabric then takes the arriving packet to that port. Each input port has a copy of the table maintained by the routing processor.

One relatively simple approach is to match address prefixes. After all, the router has only so many output ports. Fast lookups take a combination of hardware and efficient search algorithms. Once the router has identified the output port, the packet can enter the switching fabric, though it may have to wait in a queue first.

## Switching fabric

There are several ways to move packets between ports.

### Switching via memory

Here the router works much like a computer. The CPU controls the transfer of packets between input and output ports through memory. It's easy to see how **memory bandwidth** could become the bottleneck.

### Switching via a bus

The input port labels the packet and sends it over a shared bus to all the output ports. Only the port matching the label accepts the packet and removes the label. Since all packets share a single bus, the bus bandwidth limits the switching rate.

### Switching via an interconnection network

A **crossbar switch**, for example, can forward several packets concurrently. The fabric is **nonblocking** for transfers to distinct outputs. Of course, if packets from two input ports need the same output port, one still has to wait.

### Output ports

An output port takes packets out of its memory and transmits them over the outgoing link.

### Queueing

As we've seen, queues can form at both input and output ports.

At an input port, a packet may have to wait for the packet in front of it, even when its own output port is free. This is **head-of-line (HOL) blocking**.

At an output port, packets wait for their turn on the outgoing link. A queue can build up here, too. Since buffer memory is finite, the router needs a policy for handling a growing queue. **Active queue management (AQM)** algorithms can intervene before the buffer fills up.

### Packet scheduling

When packets are queued at an output port, we need a rule to set priorities and decide which packet goes out next. Here are a few common scheduling disciplines.

- **First in, first out (FIFO).** Packets leave in the order they arrive. In a simple FIFO queue, a packet arriving when the buffer is full gets dropped.
- **Priority queueing.** Arriving packets are classified into queues of different priorities. Packets carrying network management information or real-time voice traffic over IP, for example, might get higher priority. Within each priority class, packets follow FIFO order.
- **Round-robin queueing.** Packets go into separate queues, as in priority queueing, but no queue has strict priority. The scheduler serves each queue in turn. **Weighted fair queueing** generalizes the idea of taking turns.

# Internet Protocol (IP)

## IPv4

### Datagram format

The unit of data in Internet Protocol version 4 (IPv4) is usually called an IPv4 datagram or packet. It has two main parts.

#### Header

The IPv4 header ranges from 20 to 60 bytes. It carries the control information needed to route and deliver the data. Here's a quick rundown of its fields.

- **Version (4 bits).** The IP version number, 4 for IPv4.
- **Internet Header Length (IHL, 4 bits).** The length of the header in units of four bytes. The minimum value of 5 represents a basic 20-byte header, and the maximum value of 15 represents a 60-byte header.
- **Type of Service (ToS, 8 bits).** Specifies priority and quality of service (QoS).
- **Total Length (16 bits).** The length of the entire datagram in bytes, including both header and data. The maximum is 65,535 bytes.
- **Identification (16 bits).** Identifies the datagram so the receiver can group its fragments for reassembly.
- **Flags (3 bits).** Control fragmentation. One familiar flag is DF (Don't Fragment).
- **Fragment Offset (13 bits).** Tells the receiver where the fragment belongs in the original datagram.
- **Time to Live (TTL, 8 bits).** Limits the number of hops the datagram can travel. Each router decrements it by one and discards the datagram if it reaches zero.
- **Protocol (8 bits).** Identifies the upper-layer protocol, such as TCP (6) or UDP (17).
- **Header Checksum (16 bits).** Checks the integrity of the IPv4 header.
- **Source Address (32 bits).** The sender's IP address.
- **Destination Address (32 bits).** The receiver's IP address.
- **Options (variable length).** Optional fields used mainly for debugging, testing, or special control functions.

#### Data (payload)

The payload of an IPv4 datagram carries data from an upper-layer protocol such as TCP or UDP. Its size depends on the total length and the header length. Subtracting the smallest possible header (20 bytes) from the largest possible datagram (65,535 bytes) gives a maximum payload of 65,515 bytes.

Here's the layout of a complete IPv4 datagram.

```diff
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|Version|  IHL  |Type of Service|          Total Length           |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|         Identification        |Flags|     Fragment Offset      |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|  Time to Live |    Protocol    |       Header Checksum          |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                         Source Address                         |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                      Destination Address                       |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                    Options (if any)                            |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                             Data                               |
|                                                               |
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

### Datagram fragmentation

Different link-layer protocols can carry network-layer packets of different sizes. The largest amount of data a link-layer frame can carry is its **maximum transmission unit** (MTU). To fit a large IP datagram onto a link with a smaller MTU, we can split it into smaller datagrams called **fragments**, encapsulate them in link-layer frames, and send them on their way.

To keep forwarding efficient, the destination end system handles reassembly, sparing intermediate routers that work. This is where the identification, flags, and fragment offset fields come in.

### Addressing

IPv4 addresses use **dotted-decimal notation**. An IPv4 address is 32 bits long, or four bytes. Write each byte as a decimal number and separate the numbers with dots. That gives you the familiar IP address.

In the public addressing model, each interface on a host or router has a unique IP address. The subnet determines part of that address. Interfaces on the same subnet share an address prefix.

The Internet uses **Classless Inter-Domain Routing (CIDR)** for address allocation. In subnet notation, an address takes the form `a.b.c.d/x`. The first `x` bits make up the prefix. An organization gets a contiguous block of addresses that share a prefix. Routers outside the organization can use the prefix alone, which keeps their forwarding tables smaller. The remaining bits distinguish devices inside the organization. Subnetting and allocation are flexible because `x` doesn't have to be a multiple of eight.

One special case is `255.255.255.255`. A datagram sent to this limited broadcast address goes to all hosts on the local network. Routers normally keep it within that subnet.

### Getting an address

To get a block of IP addresses for a subnet, an organization first asks its ISP. The ISP can allocate part of its existing block. If it needs more addresses, it applies through the address allocation system coordinated by ICANN.

Once the organization has its block, it needs to assign addresses to individual hosts. Doing this manually would be a pain, so networks generally use the **Dynamic Host Configuration Protocol (DHCP)**. It's often described as a **plug-and-play** or **zero-configuration** protocol. A network administrator can arrange for a host to get the same address every time it joins the network or let it receive a temporary address that may differ each time.

#### DHCP

Here's how a host joining a network gets an address through DHCP.

1. The host sends a **DHCP Discover** message to port 67 at the broadcast address `255.255.255.255`, reaching all hosts on the local network.
2. A DHCP server that receives the discovery message can broadcast a **DHCP Offer** in response. The client may receive offers from several DHCP servers.
3. The new client chooses a server and sends a **DHCP Request** indicating its choice.
4. The server responds with a **DHCP ACK** message.

### Address translation

Here's how **Network Address Translation (NAT)** works when several hosts share a single public IP address.

- All the hosts connect to a NAT router. From the outside, they look like one device with one IP address. Different ports on that address distinguish connections to the internal hosts.
- The router keeps a NAT translation table. Each entry maps a public IP address and port to a private IP address and port, identifying an endpoint on the internal network.
- To reach an internal host through an existing mapping, an external client sends a request to the NAT router's public IP address and the specified port. The router rewrites the destination address and port to those of the internal host and process, then forwards the packet.
- When an internal host contacts an external host, the request passes through the NAT router. The router replaces the source address with its own public address and the source port with one of its ports.
- All communication with the outside world goes through the NAT router. External hosts see the router's address, and the router rewrites packet headers to get the traffic to and from the right internal hosts.

### IPv6

Internet Protocol version 6 (IPv6) simplifies the packet format to improve routing efficiency and support a larger address space. An IPv6 datagram consists of a **base header** and a **payload**. Let's look at its structure and fields.

#### IPv6 header

The IPv6 base header has a fixed length of **40 bytes**. That makes it simpler to process than the variable-length IPv4 header.

- **Version (4 bits).** The IP version number, 6 for IPv6.
- **Traffic Class (8 bits).** Like the IPv4 Type of Service field, this specifies packet priority and quality of service.
- **Flow Label (20 bits).** Identifies packets in the same flow so routers can recognize them and manage their traffic more efficiently.
- **Payload Length (16 bits).** The number of bytes following the base header, up to 65,535. A larger payload requires an extension header.
- **Next Header (8 bits).** Identifies the type of the next header. This can be an upper-layer protocol such as TCP or UDP, or an IPv6 extension header.
- **Hop Limit (8 bits).** Works much like the IPv4 TTL. Each router decrements the value by one and discards the packet when it reaches zero.
- **Source Address (128 bits).** The sender's IPv6 address.
- **Destination Address (128 bits).** The receiver's IPv6 address.

#### Extension headers

IPv6 introduces **extension headers** to support functions such as routing, fragmentation, and authentication. These optional headers sit between the base header and the upper-layer data. Some common examples are

- **Routing header.** Specifies intermediate destinations along the packet's route.
- **Fragment header.** Intermediate routers don't fragment IPv6 packets. The source uses this header when it needs to fragment a large packet.
- **Authentication Header (AH).** Provides packet authentication and integrity checks.
- **Encapsulating Security Payload (ESP) header.** Supports encrypting the packet's payload to keep the data confidential.

#### Payload

The payload carries upper-layer data, such as a TCP segment or a UDP datagram. The **Payload Length** field counts the bytes after the base header, including any extension headers. For especially large packets, an extension header can provide the additional length information.

#### IPv6 datagram structure

```diff
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|Version| Traffic Class |              Flow Label                |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|      Payload Length           | Next Header |   Hop Limit      |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                                                               |
|                         Source Address                        |
|                                                               |
|                                                               |
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                                                               |
|                      Destination Address                      |
|                                                               |
|                                                               |
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                                                               |
|                      Extension Headers (if any)               |
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                                                               |
|                           Payload                             |
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

# Generalized forwarding

The destination-based forwarding we've seen so far follows a **match-and-action** pattern. Match the destination IP address, then send the packet to a particular output port.

Generalized forwarding expands both parts of that pattern. A match can involve several header fields. An action can forward the packet, rewrite header values as NAT does, block or drop the packet as a firewall might, or balance the load across destinations. In this model, a remote controller computes a match-and-action table for each packet switch.

---

> ***Part 2. The control plane***

# Routing algorithms

We can model a network as a **graph**. Each router is a node, each link is an edge, and the weight of an edge represents its cost. We want to find the least-cost path from a source to a destination. Routing algorithms generally fall into two groups.

- **Centralized algorithms** compute least-cost paths using complete, global information about the network. Algorithms with this global view are often called **link-state (LS) algorithms**.
- **Decentralized algorithms** compute least-cost paths iteratively in a distributed fashion. No single node has the full picture. One example is the **distance-vector (DV) algorithm**.

## Link-state routing

To give every node a global view, each node sends link-state packets to all other nodes using a **link-state broadcast algorithm**. Once a node has the information, it runs a routing algorithm, here Dijkstra's algorithm, to compute the least-cost paths from itself to every other node.

```
# N is the set of all nodes
# N' is the set of destinations whose least-cost paths are known
# v is a node
# u is the source node
# D(v) is the current least-cost estimate from the source to v

# Init:
N' = {u}
for all nodes v
	if v is a neighbor of u
		then D(v) = c(u,v)
	else
		D(v) = INF

# Iterate:

Loop:
find w not in N' such that D(w) is minimum
add w to N'
update D(v) for each neighbor v of w not in N':
	D(v) = min(D(v), D(w) + c(w,v))
until N' = N
```

One thing to watch out for is routing oscillation when an algorithm uses **congestion or delay** to determine link costs. Choosing a path changes the traffic on that path, which can change the decision at the next iteration. One way to mitigate this is to randomize when each router sends its advertisements.

## Distance-vector routing

```
Initialization:
for all destination y in N:
	Dx(y) = c(x,y) /* if y is not a neighbor then c(x,y) = ∞ */
for each neighbor w
	Dw(y) = ? for all destinations y in N
for each neighbor w
	send distance vector Dx = [Dx(y): y in N] to w

loop
	wait (until I see a link cost change to some neighbor w or until I receive a distance vector from some neighbor w)
	for each y in N:
		Dx(y) = minv{c(x,v) + Dv(y)}
	if Dx(y) changed for any destination y
		send distance vector Dx = [Dx(y): y in N] to all neighbors
forever

```

A change in link cost can cause a **routing loop**. Consider this simple example.

`A-1-B-1-C`

C's least-cost path to A goes through B. Suppose B suddenly loses its link to A and has to recompute its distance vector. C is still telling B that it can reach A at a cost of 2. So B updates its cost to A to 3, via C. Now C updates its cost to A to 4, which leads B to update its cost to 5, and so on. The numbers just keep climbing. This is the **count-to-infinity problem**.

**Poisoned reverse** solves this particular problem. In our example, C tells B a little white lie and advertises that it can't reach A. After all, C learned about A through B in the first place. What good would it do to tell B it could get to A through C? This effectively **poisons** the reverse path. The technique can't catch loops involving three or more nodes, though.

# OSPF

As the number of routers grows, it becomes useful to group them into **autonomous systems (ASes)** for two reasons.

- Each routing algorithm has a smaller network to work with.
- Each network can manage its own routing independently.

In the model we're considering, routers within an AS run the same routing algorithm using an **intra-AS routing protocol**. **Open Shortest Path First (OSPF)** is one such protocol. It uses a link-state algorithm, with each link's cost configured by a network administrator.

# BGP

Routing packets across several autonomous systems requires an **inter-AS routing protocol**. On the Internet, ASes use the **Border Gateway Protocol (BGP)** for this purpose. BGP identifies routing destinations by their CIDR prefixes.

## Advertising BGP routes

BGP lets routers learn **reachability information** for prefixes.

Within an AS, we distinguish between **gateway routers** and **internal routers**. A pair of BGP peers exchanges routing information over a TCP connection using port 179. The connection and the BGP messages exchanged over it form a **BGP session**. A session between ASes is an eBGP session. A session within one AS is an iBGP session.

Suppose our network has three autonomous systems arranged like this.

`AS1-AS2-AS3`

Prefix `x` belongs to AS3. How does every router learn that it can reach `x`? AS3's gateway router sends `AS3 x` to the neighboring gateway router in AS2. That router distributes the information to the other routers in AS2. AS2 then advertises `AS2 AS3 x` to AS1 in much the same way AS3 advertised the route to AS2. Eventually, all the routers in AS2 and AS1 know that `x` exists and have a path to it.

## Choosing the best route

When a router advertises a prefix over a BGP session, it includes a set of **BGP attributes**. The two we need here are **AS-PATH**, the list of autonomous systems the route advertisement has traversed, and **NEXT-HOP**, the IP address of the router to reach at the start of that path.

### Hot-potato routing

Think of the packet as a hot potato. Each AS wants to hand it to the next AS as quickly as possible.

Suppose a router can choose among several BGP routes to prefix `x`. For each route, it finds the **shortest path to the NEXT-HOP**. It then picks the BGP route with the **lowest cost** for that internal path.

### Route selection

In practice, hot-potato routing is one step in a sequence of rules. Here's a simplified version. Apply the rules in order until one route remains.

1. **Prefer the route with the highest local preference.** A network administrator can set this value to avoid carrying unwanted traffic or to steer traffic onto a dedicated link.
2. **Prefer the shortest AS-PATH.** If local preferences are equal, count AS hops rather than individual router hops.
3. **Apply hot-potato routing.** If local preference and AS-PATH length are still tied, choose the nearest next hop.
4. **Use the BGP identifier** to break a remaining tie.

## IP anycast

A CDN can use BGP and IP anycast to direct client requests to a nearby server.

IP anycast is also a common way to steer DNS queries to a nearby root DNS server.

# ICMP

The Internet Control Message Protocol lets hosts and routers exchange network-layer information. IP packets carry ICMP messages, with protocol number 1 in IPv4. ICMP has been used for congestion control and for tracing routes. That's the principle behind tools like traceroute.

# SNMP

The Simple Network Management Protocol commonly uses a request-response model… (TODO)
