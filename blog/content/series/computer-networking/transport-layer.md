---
title: "Computer Networking: The Transport Layer"
weight: 2
date: 2024-09-12T17:20:19+08:00
tags: [Computer-Networking]
summary: How multiplexing and demultiplexing work, how UDP and TCP differ, and the principles behind reliable data transfer and congestion control.
---

## Basic concepts

The transport layer takes messages from the application layer, divides them into smaller chunks as needed, packages the chunks into **segments**, and passes them to the network layer. TCP and UDP are both transport-layer protocols.

The network-layer protocol is **IP**. Its service is **best effort**, which means it makes no delivery guarantees.

## Multiplexing and demultiplexing

Several processes on one host can use sockets at the same time. How do we package the data and make sure it gets to the right place?

### Demultiplexing

The receiving transport layer examines a few fields in an incoming segment to identify the destination socket and delivers the data to that socket.

### Multiplexing

The transport layer collects chunks of data from different sockets on the host, adds a header to each chunk to form a segment, and passes the segments to the network layer.

### Implementation

Here's the general layout of a segment.

```
<-------------------32bit-------------------->
[source_port_number | destination_port_number]
[other_header]
[data]
```

## UDP

Why choose UDP?

- UDP exercises very little control over how data is sent, leaving the application with finer control than TCP would give it.
- There's no delay for connection setup.
- There's no connection state to maintain.
- The header overhead is small.

UDP is a good fit for applications that can tolerate some packet loss, such as video calls and voice calls.

Here's the layout of a UDP segment.

```
<---------32bits--------->
[source_port | desti_port]
[  length    |  checksum ]
[         data           ]
```

UDP uses a checksum to detect errors at the transport layer. It can't recover from an error on its own. It can discard a damaged segment or flag the error.

## TCP

You might want to read the section on reliable data transfer below first.

A client and server establish a TCP connection with a **three-way handshake**. The application passes data through a socket. TCP takes over from there and stores the data in a **send buffer**.

### TCP segment structure

Here are the main fields.

- The **sequence number** identifies the first byte of data in the segment.
- The **acknowledgment number** tells the other host how much data has arrived in order.

  > The acknowledgment number host A puts in a segment is the sequence number of the next byte it expects to receive from host B.

- The **header length** gives the size of the header. With no options, it's 20 bytes.
- The classic **flag field** contains six bits. ACK indicates that the acknowledgment number is valid. RST, SYN, and FIN manage the connection.
- The **receive window** is used for flow control.

### How TCP transfers data

TCP retransmits data on timeout, so it needs a way to estimate round-trip time.

**RTT.** TCP periodically measures a sample round-trip time (SampleRTT). With each new sample, it updates its RTT estimate by taking a weighted average of the previous estimate and the new sample. It then uses DevRTT, a measure of the variation in RTT, to calculate the timeout interval.

Most TCP implementations make a couple of changes to the basic mechanisms in `rdt3.0`.

- **Doubling the timeout interval** provides a degree of congestion control. A timeout may mean there are too many packets on the path. Continuing to retransmit at the original interval could make congestion worse.
- **Fast retransmit.** A segment with a higher sequence number than expected suggests that a packet may have been lost. The receiver sends a **duplicate ACK** to the sender. Three duplicate ACKs for the same data are a signal for the sender to retransmit the missing segment immediately.

TCP also provides **flow control**. It's worth distinguishing this from congestion control. Flow control matches the sender's rate to the rate at which the receiver can read data. Congestion control slows the sender down in response to congestion in the IP network.

### The TCP three-way handshake in detail

1. **SYN.** The client sends a segment with the SYN bit set to 1. The sequence number is `client_isn`, an initial sequence number the client chooses at random.
2. **SYN-ACK.** The server receives the SYN segment and allocates TCP buffers and variables for the connection. Allocating resources at this point can leave the server vulnerable to a **SYN flood**. To accept the connection, it sends a SYN-ACK segment with SYN set to 1, acknowledgment number `client_isn + 1`, and sequence number `server_isn`.
3. **ACK.** The client receives the SYN-ACK, allocates buffers and variables for the connection, and sends a segment with acknowledgment number `server_isn + 1` and SYN set to 0. This segment can already carry application data.

### Closing a TCP connection

When the client process asks to close the connection, its TCP stack sends a segment with FIN set to 1. The server acknowledges it and eventually sends its own segment with FIN set to 1. The client sends a final ACK. Both sides can then finish releasing the connection's resources.

### TCP congestion control

TCP tracks an additional variable called the **congestion window**, or `cwnd`. Let's assume the TCP receive buffer is large enough that the receive window never limits the sending rate. With only `cwnd` limiting it, the sending rate is roughly `cwnd/RTT` bytes per second.

TCP treats a timeout or three duplicate ACKs as a sign of congestion.

### TCP congestion control algorithms

#### Slow start

In the classic version of slow start, a TCP connection begins with `cwnd` set to one maximum segment size (MSS). The initial sending rate is `MSS/RTT`. Each time a full window of segments is acknowledged, `cwnd` doubles. The sending rate actually grows exponentially. Hardly slow!

If the sender detects packet loss through a timeout, it resets `cwnd` to one MSS and starts over. It sets the **slow-start threshold** (`ssthresh`) to half the value of `cwnd` when congestion began.

As the window grows again, it may reach or exceed `ssthresh`. At that point TCP leaves slow start and enters **congestion avoidance**, where it increases `cwnd` more cautiously.

If TCP detects three duplicate ACKs, it performs a fast retransmit and enters **fast recovery**.

#### Congestion avoidance

TCP now increases `cwnd` by just one MSS per RTT, so the window grows linearly. The same loss signals that end slow start also stop this growth. On three duplicate ACKs, TCP cuts the window roughly in half and records half the previous `cwnd` as `ssthresh`.

#### Fast recovery

While waiting for the missing segment that triggered fast recovery to be acknowledged, TCP increases `cwnd` by one MSS for each additional duplicate ACK. A timeout has the same effect as in slow start and congestion avoidance.

## Principles of reliable data transfer

### Building a reliable data transfer protocol

The implementation gets fairly involved. I'll use version 3.0 of the reliable data transfer protocol (rdt) to show what each part does. I'll describe it with state machines and pseudocode.

`rdt3.0` deals with **packet loss** and **bit errors**. It uses timeouts, sequence numbers, and acknowledgments (ACKs) to ensure reliable delivery. The main addition over `rdt2.x` is the ability to handle lost packets.

Here are the sender and receiver sides of `rdt3.0`.

#### Sender pseudocode

```plaintext
state: WAIT_FOR_CALL_FROM_ABOVE

while true:
    if event == from_upper_layer:   // Data arrived from the upper layer
        create_packet(data, seq_num)   // Package the data and sequence number
        send(packet)   // Send the packet
        start_timer()   // Start the timer
        state = WAIT_FOR_ACK

state: WAIT_FOR_ACK

while true:
    if event == timeout:   // No ACK arrived before the timeout
        resend(packet)   // Retransmit the packet
        start_timer()   // Restart the timer

    if event == receive_ACK and is_corrupt(ACK) == false:
        if ack_seq_num == seq_num:   // Received the expected ACK
            stop_timer()
            seq_num = (seq_num + 1) % 2   // Toggle the sequence number
            state = WAIT_FOR_CALL_FROM_ABOVE   // Wait for the next call from above
```

#### Receiver pseudocode

```plaintext
state: WAIT_FOR_0_FROM_BELOW

while true:
    if event == receive_packet and is_corrupt(packet) == false:
        if packet.seq_num == 0:   // Received an intact packet with sequence number 0
            deliver_data(packet.data)   // Deliver the data to the upper layer
            send_ACK(0)   // Send ACK 0
            state = WAIT_FOR_1_FROM_BELOW   // Wait for sequence number 1
        else:
            send_ACK(1)   // Unexpected sequence number. Repeat ACK 1 for the packet already received.

    if event == receive_packet and is_corrupt(packet) == true:
        // Ignore the corrupt packet. The sender will time out and retransmit.

state: WAIT_FOR_1_FROM_BELOW

while true:
    if event == receive_packet and is_corrupt(packet) == false:
        if packet.seq_num == 1:   // Received an intact packet with sequence number 1
            deliver_data(packet.data)   // Deliver the data to the upper layer
            send_ACK(1)   // Send ACK 1
            state = WAIT_FOR_0_FROM_BELOW   // Wait for sequence number 0
        else:
            send_ACK(0)   // Unexpected sequence number. Repeat ACK 0 for the packet already received.

    if event == receive_packet and is_corrupt(packet) == true:
        // Ignore the corrupt packet. The sender will time out and retransmit.
```

#### Key mechanisms

- **Sequence numbers.** The sender and receiver alternate between 0 and 1 to distinguish duplicate packets from new ones.
- **Acknowledgments.** The receiver sends an ACK to tell the sender that a packet arrived intact.
- **Timeout and retransmission.** If the sender doesn't receive an ACK within a certain time, it retransmits the packet.

### Pipelined reliable data transfer protocols

`rdt3.0` is a stop-and-wait protocol. Ideally, we'd like to keep sending packets while waiting for an ACK for an earlier packet. Think of filling a pipeline with packets. This takes a few changes.

- Expand the range of sequence numbers. Just 0 and 1 won't do anymore. Each packet in flight needs a distinct sequence number.
- Buffer packets at the sender until they're acknowledged.
- Choose how to handle lost or damaged packets. Two options are **Go-Back-N (GBN)** and **Selective Repeat (SR)**.

## Principles of congestion control

### Causes and costs of congestion

- The sending rate can reach the throughput limit of the network.
- Timeouts can trigger excessive retransmissions. As the sender keeps increasing its rate, useful throughput may stop growing altogether because retransmissions take up more and more capacity.
- When a packet is dropped along a path, the capacity used to get it that far goes to waste.

### Approaches to congestion control

- **End-to-end control.** End systems infer congestion from the signs they observe and adjust their behavior.
- **Network-assisted control.** Routers give the sender explicit information about congestion. One way is to send a **choke packet** directly to the sender. Another is to mark a field in packets traveling from the sender to the receiver so the receiver can report the congestion.
