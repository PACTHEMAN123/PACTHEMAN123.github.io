---
title: "Computer Networking: The Link Layer"
weight: 4
date: 2024-10-03T23:43:18+08:00
tags: [Computer-Networking]
summary: What a network interface card does, how nodes detect errors and share a channel, and how link-layer addressing works.
---

# Overview

Any device that runs a link-layer protocol is a **node**. A link is the communication channel between two neighboring nodes along a path. Most of the link layer lives in the **network adapter**, also called a **network interface card** (NIC). Software handles some of the work, such as responding to interrupts, handling errors, and passing data up to the network layer.

# Error detection and correction

## Parity checks

For a block of `d` data bits, we add a parity bit so that the total number of ones in the `d + 1` bits is even. A single bit error will change the parity, so we can detect it. Two errors can cancel each other out. A better approach is **two-dimensional parity**. We arrange the data in rows and columns and add a parity bit to each row and each column. This lets us locate and correct a single bit error and detect many patterns of multiple errors.

## Checksums

We treat the data as a sequence of `k`-bit integers and add them together to derive the error-detection bits, or checksum.

## Cyclic redundancy checks

TODO

# Multiple access links and protocols

There are two kinds of links, **point-to-point links** and **broadcast links**. On a broadcast link, several senders and receivers need to coordinate access to a shared channel. This is the **multiple access problem**. When a node receives several frames at once, the signals can interfere with each other. This **collision** destroys information and wastes channel capacity. Multiple access protocols coordinate transmissions to deal with this problem.

## Channel partitioning protocols

- **Time-division multiplexing (TDM)** divides time into **frames**. Each frame contains time slots, and only one node transmits in a given slot.
- **Frequency-division multiplexing (FDM)** splits a channel into several frequency bands.
- **Code-division multiple access (CDMA)** assigns a code to each node.

## Random access protocols

TODO

## Taking-turns protocols

TODO

# Switched LANs

## Link-layer addressing

### MAC addresses

A link-layer address belongs to an individual network interface on a host or router. Other names for it include **LAN address**, **physical address**, and **MAC address**. The IEEE manages the MAC address space so manufacturers can assign a unique address to each interface.

I think of an IP address as a postal address and a MAC address as the number on an ID card. When you move, the address you put on a letter changes, but your ID number stays the same. To broadcast a frame to every adapter on a LAN, use the broadcast address `FF-FF-FF-FF-FF-FF`.

### ARP

The Address Resolution Protocol (ARP) maps network-layer addresses to link-layer addresses. Each router keeps an **ARP table** in memory with these mappings. A mapping has a time to live (TTL) and expires when that time runs out. Suppose a host wants to send a datagram to a particular IP address on its LAN but can't find the corresponding entry in its ARP table. It builds an **ARP request packet**, broadcasts it, and waits for a reply.

### Ethernet

Ethernet is the most popular wired LAN technology.

The Ethernet frame structure defines the format of data transmitted over an Ethernet network. A frame contains the addresses of the sending and receiving devices, the data being transmitted, and a check field for detecting transmission errors.

### Link-layer switches

A switch receives link-layer frames and directs them to the appropriate output links. It's transparent to hosts and routers, which don't need to know it's there. A switch doesn't need an IP or MAC address of its own to forward these frames.

A switch has two main jobs.

- **Filtering.** Decide which frames to forward and which to discard.
- **Forwarding.** Send an incoming frame onto an output link.

Here's how it works.

- The switch looks up the destination in its switch table.
- If the table identifies an output link, the switch forwards the frame there. Otherwise, it floods the frame out the other links.

Switches are **self-learning**. No manual configuration or intervention is needed to populate the table. For each arriving frame, a switch records the source MAC address, the interface it arrived on, and the time. That makes the switch a plug-and-play device.

It's worth keeping routers and switches straight. A router spans the network, link, and physical layers. A link-layer switch spans just the link and physical layers.
