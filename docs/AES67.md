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
| `ptp` | off | the `ptp` command and `--ptp` of send and receive |
| `rtcp` | off | sender and receiver reports (`--rtcp`) |
| `redundancy` | off | a second path (`--dup` to send; to receive, both paths of the description) |
| `link_offset` | off | `--link-offset` of receive |
| `drift_correction` | off | resampling the received audio to the rate of this computer |

## Commands

```bash
python -m nexuswave_tools aes67 sdp 239.69.1.1 --interface 192.168.1.10 > stream.sdp
python -m nexuswave_tools aes67 send 239.69.1.1 --interface 192.168.1.10 --seconds 60 --announce
python -m nexuswave_tools aes67 receive stream.sdp --interface 192.168.1.20 --seconds 60 --wav heard.wav
python -m nexuswave_tools aes67 discover --interface 192.168.1.20
```

## Common clock (PTP)

```bash
python -m nexuswave_tools aes67 switches ptp=on multicast=on
python -m nexuswave_tools aes67 ptp --ptp-role follower --interface 192.168.1.20 --seconds 30
python -m nexuswave_tools aes67 send 239.69.1.1 --interface 192.168.1.10 --ptp --save-sdp stream.sdp
```

A PTPv2 clock (IEEE 1588-2008, two-step Sync and end-to-end delay, group 224.0.1.129, ports 319 and 320) done by the program, with timestamps taken by the program. `--ptp-role leader` makes this computer a grandmaster for a network that has none. With `--ptp` the sender takes its RTP timestamps from that clock and writes `a=ts-refclk:ptp=...` and `a=mediaclk:direct=0`. `--ptp-domain` chooses the domain; `--ptp-port` moves the two ports (ports below 1024 need privileges on Linux; a port other than 319 is not standard PTP).

**Accuracy**: software timestamps. Expect from some tens of microseconds on a quiet wired network to some milliseconds on a loaded computer. It is not the sub-microsecond of hardware timestamping, not an AES67 or SMPTE ST 2059 profile (no BMCA between several leaders beyond choosing one, no peer delay), and it does not set the clock of the system. PTP carries no authentication. Tried with its own leader on the loopback only.

## Two paths, reports, link offset and drift

* `--dup ADDRESS [--dup-port N] [--dup-interface IP]` sends the same packets to a second destination and describes both with `a=group:DUP`. With `redundancy` on, the receiver takes both and uses whichever copy comes; it counts `path_a`, `path_b` and `redundant`. This is the idea of ST 2022-7, not tried against equipment that follows it.
* `--rtcp` sends a sender report every 5 s to the port above the stream, and the receiver answers with loss, jitter and highest sequence number.
* `--link-offset MS` (with `--ptp` on both ends) counts the packets that arrive more than that after their timestamp and prints the latency seen. It measures; this tool writes a file and does not play at a fixed delay.
* `drift_correction` resamples (cubic) to the rate of the receiving computer once the drift is known (after 5 s). It changes the samples.
* `discover --save FOLDER` keeps the descriptions announced.

## Contract for the Studio and the apps

A program that shows these settings uses the same names and the same rule: every one is a switch, off keeps the network quiet.

| Meaning | This tool (`config/aes67.json`) | NEXUSWAVE-NODE-IP-MPX (settings of the node) |
|---|---|---|
| multicast input or output | `multicast` | `audio_multicast`, with `audio_group` |
| second path | `redundancy` | `audio_redundancy`, with `audio_group_b` |
| reports | `rtcp` | `audio_rtcp` |
| common clock | `ptp` | `audio_ptp`, with `audio_ptp_domain` |
| fixed delay | `link_offset` | `audio_link_offset_ms` (0 is off) |
| announcements | `announce`, `discover` | `audio_sap`, with `audio_sap_session` |
| counts of jitter and drift | `statistics` | `audio_jitter_stats` |

The settings of the node are text, set on its serial port or web panel like the other settings: switches are `1`, `0` or empty (keeps what the image says), and empty keeps the image value of the others. They are read when the node starts.

Only addresses of a local network and groups of 239.0.0.0/8 are accepted. RTP and SAP carry no authentication: use them on a trusted network.

## Covered

* RTP (RFC 3550) with L16 and L24, 1 to 8 channels, 44100, 48000 or 96000 Hz, packet times of 0.125, 0.25, 0.333, 1 and 4 ms, at most 1440 bytes of audio a packet.
* SDP with `rtpmap`, `ptime`, `ts-refclk` and `mediaclk`; SAP announcements and deletions (RFC 2974).
* Multicast (IGMP joins made by the system) and unicast; DSCP AF41 on the audio (some systems ignore it).
* Jitter buffer: reordering, loss, duplicates, late packets, and counts with interarrival jitter and the drift of the clock of the sender.

## Not covered

* Hardware timestamping and the PTP profiles of AES67 and ST 2059: without `--ptp` the description says `a=ts-refclk:local` and `a=mediaclk:sender`. Equipment that needs a precise PTP reference may not lock.
* Playing at a fixed delay and alignment between several streams or receivers.
* SIP, discovery other than SAP, authentication of RTP, RTCP, SAP or PTP.
* The pacing of the sender is that of a normal program: below 1 ms it keeps a processor core busy to hold the times, and a loaded computer still sends in bursts.
