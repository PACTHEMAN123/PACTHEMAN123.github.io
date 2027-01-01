---
title: "Computer Networking: The Application Layer"
weight: 1
date: 2024-09-12T17:18:46+08:00
tags: [Computer-Networking]
summary: How network applications are organized and how HTTP, email, DNS, and content delivery networks work.
---

## Principles of application-layer protocols

Before diving into individual concepts, it helps to see how the pieces fit together.

### Network application architectures

One of the first decisions an application developer makes is which architecture to use. Two common choices are client-server and peer-to-peer.

#### Client-server architecture

A server with a fixed IP address receives requests from clients and sends back the objects they ask for.

#### Peer-to-peer (P2P) architecture

Pairs of intermittently connected hosts communicate directly. A P2P system scales as peers join. In a simple distribution model, the time it takes to distribute a file approaches a limit as the number of peers grows, instead of growing linearly. Each peer that downloads data can also redistribute it.

BitTorrent is a popular P2P protocol with several tricks for improving efficiency. For instance, a peer can give priority to the peers sending it data the fastest.

### How processes communicate

Processes on different end systems communicate by exchanging **messages**.

#### Client and server processes

In a pair of communicating processes, one plays the role of the client and the other plays the role of the server.

#### The interface between a process and the network

A process sends messages to the network and receives them through a **socket**.

#### Addressing processes

To get a message to a particular process on a particular host, we need an **IP address** and a **port number**.

### Transport services

We can group an application's transport requirements into four categories.

- Reliable data transfer
- Throughput
- Timing
- Security

### Transport services on the Internet

#### TCP

TCP provides a connection-oriented service. Before exchanging application messages, the client and server exchange information in a handshake to establish the TCP connection.

TCP delivers data in order and without errors. Its congestion control mechanism slows the sender down when the network gets congested.

#### UDP

UDP is connectionless and has no built-in congestion control. The application can send data directly into the network.

## The Web and HTTP

### HTTP

HTTP defines how a web client requests pages from a server. In the TCP-based version of HTTP we're looking at here, both the client and the server use sockets to access TCP's reliable data transfer service. Here's what happens when a user requests a page.

- The client sends an HTTP request to the server over TCP.
- The server receives the request through TCP and sends back an HTTP response.

HTTP is a **stateless protocol**. The server doesn't have to remember anything about a user's previous requests to handle the next one.

HTTP can use either **non-persistent connections** or **persistent connections**. With a non-persistent connection, the server closes the TCP connection after sending one object. With a persistent connection, it leaves the TCP connection open after responding.

An HTTP request message has the following **format**.

```
request line | method url version
header line  | header_field_name value
               header_field_name value
               ...
entity body  | ...

```

Here's an example.

```
GET /somedir/page.html HTTP/1.1
HOST: www.someschool.edu
Connection: close
User-agent: Mozilla/5.0
Accept-language: en
(data data ...)
```

The request line contains the key parameters of an HTTP request. The method tells the server what action to take. GET and POST are two common methods. The URL identifies the resource, and the version tells the server which protocol version the client is using. The header lines carry additional parameters. The entity body carries the data.

An HTTP response message has a similar format.

```
status line | version status_code phrase
header line  | header_field_name value
               header_field_name value
               ...
entity body  | ...
```

Here's an example response.

```
HTTP/1.1 200 OK
Connection: close
Date: Wed, 12 Aug 2019 12:00:01 GMT
Server: Apache/2.2.3
Last-Modified: Wed, 12 Aug 2019 9:11:03 GMT
Content-Length: 6821
Content-Type: text/html
(data data ...)
```

Let's go through the fields.

The status line gives the protocol version, a status code indicating the outcome of the request, and a short phrase explaining the code.

The header lines carry additional parameters for the response.

The entity body carries the data.

Some common status codes are

- **200 OK** — The request succeeded.
- **301 Moved Permanently** — The resource has moved permanently. The Location header in the response gives its new URL.
- **400 Bad Request** — A general error indicating a problem with the request.
- **404 Not Found** — The server couldn't find the requested resource.
- **505 HTTP Version Not Supported** — The server doesn't support the requested HTTP version.

### Cookies

So far, our HTTP servers have been stateless. To associate content with a particular user, we can use cookies. Four pieces have to work together.

- A Set-Cookie header in the HTTP response
- A Cookie header in the HTTP request
- A cookie file on the user's end system
- A record in the site's back-end database

### Web caching

We can configure a browser to use a web cache. The cache acts as a server to the browser and as a client to the original web server. It can reduce response times, but there's a catch. When a website updates an object, the cached copy may still be out of date. A client could end up with the old version.

A **conditional GET** lets the cache check whether its copy of the requested object is still current.

## Email

### SMTP

SMTP is an application-layer protocol, just like HTTP. HTTP is primarily a **pull protocol**, while SMTP is primarily a **push protocol**. We use SMTP to send email. To retrieve mail, as when you check your inbox, we use **POP3, IMAP, or HTTP**.

## DNS

### Basic concepts

The Domain Name System (DNS) translates **hostnames** into **IP addresses**. It consists of a distributed database maintained by **DNS servers** and an application-layer protocol that typically runs over UDP on port 53.

Let's revisit what happens when we open a website.

- A DNS client runs on the host.
- The browser extracts the hostname from the URL and passes it to the DNS client.
- The DNS client sends a query to a DNS server.
- The client receives a response containing the corresponding IP address.
- The browser gets the address and opens a connection to it.

### How DNS works

An application can translate a hostname into an IP address with a function call such as `gethostbyname`. That call hides the details of DNS. Let's see what's going on underneath.

Here's a rough breakdown of the servers involved in a lookup.

- T0 — **Root DNS servers** provide the IP addresses of top-level domain servers.
- T1 — **Top-level domain (TLD) servers** handle domains such as com, org, and edu, as well as country-code domains such as cn, uk, and jp. They provide the IP addresses of authoritative DNS servers.
- T2 — **Authoritative DNS servers** store the DNS records that make publicly accessible hosts reachable by name.
- T3 — A **local DNS server** acts as a proxy. When a host sends a DNS query, the local server queries the servers above on its behalf.

DNS uses caching, too. Most lookups can skip the root servers entirely.

DNS servers store **resource records** (RRs). A DNS reply can contain several records. We can represent each one as a tuple.

`(name, value, type, ttl)`

- For an A record, `name` is a hostname and `value` is its IPv4 address.
- For an NS record, `name` is a domain and `value` is the hostname of an authoritative DNS server that knows how to find the IP addresses of hosts in that domain. A bit of a mouthful!
- For a CNAME record, `name` is an alias and `value` is the host's canonical name.
- For an MX record, `value` is the canonical hostname of a mail server for the domain in `name`.

## CDNs

Most video streaming companies use a **content delivery network** (CDN) to distribute huge amounts of data to users around the world. A CDN manages multiple servers, stores video and other content on them, and directs each request to a suitable location.

### How a CDN handles a request

Each video on a site has its own URL. Here's what happens when we request one.

- The user clicks a video link, triggering a DNS query for the video site's hostname.
- The local DNS server (LDNS) forwards the query to the site's authoritative DNS server. The reply gives a CDN hostname in place of an IP address.
- The LDNS sends a second query to the CDN's DNS service, which selects a CDN server.
- The user gets the IP address of that CDN node, opens a connection, and sends the request.
