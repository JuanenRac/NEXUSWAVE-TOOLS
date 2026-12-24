# Audio over RTP in the form of AES67

`nexuswave-tools aes67` writes the description of a stream, sends it, receives it and finds the announced ones. The receiver of NEXUSWAVE-NODE-IP-MPX takes the same streams. Tried only on the loopback of a computer: **not tried with AES67 equipment, not certified, not a claim of AES67 compliance**.

## Switches

Every feature has a switch, kept in `config/aes67.json` (another file: `--config FILE` or `NEXUSWAVE_AES67_CONFIG`). As delivered, everything that uses the network is off.

```bash
python -m nexuswave_tools aes67 switches                       # show them
python -m nexuswave_tools aes67 switches send=on receive=on    # change them
```

| Switch | As delivered | What it allows or does |
|---|---|---|
| `send` | off | sending a stream |
| `receive` | off | receiving a stream |
| `discover` | off | listening for announcements |
| `announce` | off | announcing a stream with SAP (also needs `--announce`) |
| `multicast` | off | using a group of 239.0.0.0/8 to send, receive or discover |
| `dscp` | on | marking the audio packets with DSCP AF41 |
| `reorder` | on | waiting for a missing packet (`--depth` packets) |
| `fill_losses` | on | silence in the place of lost audio |
| `statistics` | on | measuring jitter and clock drift |

## Commands

```bash
python -m nexuswave_tools aes67 sdp 239.69.1.1 --interface 192.168.1.10 > stream.sdp
python -m nexuswave_tools aes67 send 239.69.1.1 --interface 192.168.1.10 --seconds 60 --announce
python -m nexuswave_tools aes67 receive stream.sdp --interface 192.168.1.20 --seconds 60 --wav heard.wav
python -m nexuswave_tools aes67 discover --interface 192.168.1.20
```

Only addresses of a local network and groups of 239.0.0.0/8 are accepted. RTP and SAP carry no authentication: use them on a trusted network.

## Covered

* RTP (RFC 3550) with L16 and L24, 1 to 8 channels, 44100, 48000 or 96000 Hz, packet times of 0.125, 0.25, 0.333, 1 and 4 ms, at most 1440 bytes of audio a packet.
* SDP with `rtpmap`, `ptime`, `ts-refclk` and `mediaclk`; SAP announcements and deletions (RFC 2974).
* Multicast (IGMP joins made by the system) and unicast; DSCP AF41 on the audio (some systems ignore it).
* Jitter buffer: reordering, loss, duplicates, late packets, and counts with interarrival jitter and the drift of the clock of the sender.

## Not covered

* **PTP (IEEE 1588)**: there is no common clock. The sender runs on the clock of the computer and says so (`a=ts-refclk:local`, `a=mediaclk:sender`); the receiver reports the reference of a description and does not follow it. Equipment that requires a PTP reference will not lock to this sender.
* A fixed link offset and alignment between several streams or receivers.
* RTCP, SIP, discovery other than SAP, redundancy (ST 2022-7) in this tool, and clock drift correction in this receiver (the node does correct it).
* The pacing of the sender is that of a normal program: at short packet times the packets leave in bursts.
