# Usage fixtures (T-USAGE-RECORD, fixture F1)

`proc-net/{none,bridge}/{route,ipv6_route}` are the kernel's routing tables as a container saw
them, copied byte for byte. Nothing here was written by hand or edited to fit a parser
(TRD USE-4; T-USAGE-RECORD, fixture F1 and criterion C5).

Captured 8 Dec 2026, under `scripts/heavy`, on Docker Desktop 29.8.2 (linux/arm64):

```
docker run --rm --pull never --network none   --entrypoint /bin/cat <image> /proc/net/route
docker run --rm --pull never --network none   --entrypoint /bin/cat <image> /proc/net/ipv6_route
docker run --rm --pull never --network bridge --entrypoint /bin/cat <image> /proc/net/route
docker run --rm --pull never --network bridge --entrypoint /bin/cat <image> /proc/net/ipv6_route
```

The image was already on the laptop; nothing was pulled. It is `packaging/images.lock`'s
`openfoam-esi-2406`:

- reference `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`
- local image id `sha256:25e9821b9e526cb735e0cc6acd362325707b12bdc275aa10bc8748fac3fc7b8d`

What the captures show:

- `none/route` holds the header line only: no IPv4 route at all.
- `none/ipv6_route` holds `::/0` on `lo` with flags `00200200`, which include the reject flag
  (`RTF_REJECT`, 0x0200), twice, and `::1/128` on `lo`. A destination of all zeros with prefix
  length 0 that is not a default route: the case a hand-written fixture would miss.
- `bridge/route` holds a default route on `eth0` (destination and mask `00000000`, gateway
  `010011AC`, flags `0003`).
- `bridge/ipv6_route` is byte-identical to `none/ipv6_route`: Docker Desktop's default bridge
  gives the container no IPv6 route. The bridge container is online through IPv4 alone.

SHA-256:

```
9bfb5e4beb5b2844bc6a69d6d480a47995940f888d810efdb2afbf2e8cc5292e  proc-net/none/route
ded3cc9bae6ff20c7b08045cf9160c2f72dc140b17e7a28599c5a8900231a94e  proc-net/none/ipv6_route
c1eec700f6b68e3966f6abf241e449b509aafb5cc4e5a35905f702a43aa5b71d  proc-net/bridge/route
ded3cc9bae6ff20c7b08045cf9160c2f72dc140b17e7a28599c5a8900231a94e  proc-net/bridge/ipv6_route
```
