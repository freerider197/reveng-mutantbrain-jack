# findings

0x0: F0 (midi sysex start)

bytes 0x1-0x6: 007F15 010200


- 0x7: default channel, 0x01-0x10 (1-16)
- 0xb: default trigger, 0x01-0x78 (1-120) (from ui. possibly highest is 0x7f?, check increments)


inputs, cv outputs and gates outputs are configured by ID'd frames

IDs

| Input | ID  |
| ----- | --- |
| 1     | 0B  |
| 2     | 0C  |
| 3     | 0D  |
| 4     | 0E  |

| CV Out | ID  |
| ------ | --- |
| A      | 15  |
| B      | 16  |
| C      | 17  |
| D      | 18  |


| Gate Out | ID  |
| -------- | --- |
| 1        | 1F  |
| 2        | 20  |
| 3        | 21  |
| 4        | 22  |
| 5        | 23  |
| 6        | 24  |
| 7        | 25  |
| 8        | 26  |
| 9        | 27  |
| 10       | 28  |
| 11       | 29  |
| 12       | 2A  |

input parameter IDs




### inputs

enabled: 0x01

- 0b010000: input 1 disabled
- 0b010100: input 1 enabled

channel: 0x02

- 0b020200: input 1 default channel
- 0b020100: input 1 omni channel
- 0b020001: input 1 channel 1
- 0b020004: input 1 channel 4
- 0b020010: input 1 channel 16

min note: 0x03

- 0b030000: input 1 min note 0
- 0b030005: input 1 min note 5 (F-1)
- 0b03007f: input 1 min note 127 (G9)

max note: 0x04

- 0b04007f: input 1 max note 127 (G9)
- 0b040001: input 1 max note 1 (C#-1)
- 0b040005: input 1 max note 5 (C#-1)

min velocity: 0x05

- 0b050001: input 1 min velocity any (1)
- 0b050002: input 1 min velocity 2
- 0b05007f: input 1 min velocity 127

pitch bend: 0x07

- 0b070003: input 1 pitch bend +/- 3
- 0b070000: input 1 pitch bend +/- 0
- 0b070018: input 1 pitch bend +/- 24

mode: 0x08

- 0b080000: input 1 mode last note priority
- 0b080001: input 1 mode lowest note priority
- 0b080003: input 1 mode highest note priority
- 0b080006: input 1 mode 2 note cycle
- 0b080007: input 1 mode 3 note cycle
- 0b080008: input 1 mode 4 note cycle
- 0b080009: input 1 mode 2 note chord
- 0b08000A: input 1 mode 3 note chord
- 0b08000B: input 1 mode 4 note chord

### cv outputs

when a cv output is enabled, additional frames are inserted into stream

- 15010000: cv1 disabled
- 15010b01: cv1 input note #1
- 15010c01: cv1 input note #2
- 15010d01: cv1 input note #3
- 15010e01: cv1 input note #4
- 15010201: cv1 midi cc
- 15010400: cv1 pitch bend
- 15010500: cv1 channel aftertouch
- 15011400: cv1 bpm to cv
- 15017f00: cv1 fixed voltage

#### note mode

ui default settings: note first note pitch, transpose none, scheme v/oct

additional frames: 0x15100000 0x150e0040

when set to `most recent note velocity` note input mode, only range shows in UI

- 15010b01: cv1 input note #1 first note pitch
- 15010b02: cv1 input note #1 second note pitch
- 15010b03: cv1 input note #1 third note pitch
- 15010b04: cv1 input note #1 fourth note pitch
- 15010b14: cv1 input note #1 most recent velocity

##### note pitch

transpose: 0x0e

- 150e001c: transpose -3oct (-36 / 0x24)
- 150e0028: transpose -2oct
- 150e0034: transpose -1oct
- 150e0035: transpose -11
- 150e003c: transpose -4
- 150e0040: transpose none
- 150e0047: transpose +7
- 150e004b: transpose +11
- 150e004c: transpose +1oct
- 150e0058: transpose +2oct
- 150e0064: transpose +3oct (+36 / 0x24)

scheme: 0x10

- 15100000: scheme V/Oct
- 15100001: scheme Hz/V
- 15100002: scheme 1.2V/Oct

##### recent note velocity

- 150f0001: cv1 range 1v
- 150f0005: cv1 range 5v
- 150f0008: cv1 range 8v


#### midi cc mode

ui default settings: channel default, cc# mod wheel, range 5v

additional frames: 0x15020200 0x150f0005

channel: 0x02

- 15020200: default channel
- 15020100: omni channel
- 15020001: channel 1

assuming same format as input channels

cc#: 0x01

- 15010201: Mod Wheel (cc#1)
- 15010202: cc#2
- 15010205: cc#5
- 1501027f: cc#127

there are some blocked out entries

- cc#6: "Data Entry MSB"
- cc#38: "Data Entry LSB"
- cc#98: "NRPN LSB"
- cc#99: "NRPN MSB"

range: 0x0f

- 150f0001: 1v
- 150f0005: 5v
- 150f0008: 8v

assuming this is for all voltage settings out cv outputs


#### pitch bend mode

ui default settings: channel default, range 5v

additional frames: 0x15020200 0x150f0005

- 15020200: default channel
- 15020001: channel 1

assuming same format as input channels

- 150f0001: 1v
- 150f0005: 5v

assuming same format as midi cc range

#### channel aftertouch mode

ui default settings: channel default, range 5v

additional frames: 0x15020200 0x150f0005

assuming channel and range are same

#### bpm to cv mode

ui default settings: range 5v

additional frames: n/a

assuming range is same as above

#### fixed voltage mode

ui default settings: range 5v

additional frames: n/a

the UI did not produce modified patches for a change in range.

assuming range is same as above

### gate outputs

gate mode: 0x01

- 1f010000: gate1 disabled
- 1f010b00: gate1 note input #1 all notes off
- 1f010b01: gate1 note input #1 first note on
- 1f010b02: gate1 note input #1 second note on
- 1f010b04: gate1 note input #1 fourth note on
- 1f010b05: gate1 note input #1 any note on
- 1f010100: gate1 midi note. additional frames: 1f020200, 1f04007f, 1f050001, 1f0c0200
- 1f010201: gate1 cc above. additional frames: 1f020200 1f0d0040, 1f0c0200
- 1f010301: gate1 cc above. additional frames: 1f020300 1f0d0040, 1f0c0200
- 1f011406: gate1 clock tick. additional frames: 1f0b0000 1f0c0200
- 1f011506: gate1 clock tick+run. additional frames: 1f0b0000 1f0c0200
- 1f011600: gate1 transport run. additional frames: 1f0c0200
- 1f011700: gate1 transport restart. additional frames: 1f0c0200
- 1f011900: gate1 transport stop. additional frames: 1f0c0200
- 1f011A00: gate1 transport start/stop. additional frames: 1f0c0200

#### trigger modes

trigger mode: 0x0c

- 1f0c0000: gate1 trig mode gate
- 1f0c0200: gate1 trig mode trigger (default trigger time)
- 1f0c0300: gate1 trig mode retrig
- 1f0c0101: gate1 trig mode 1ms
- 1f0c0132: gate1 trig mode 50ms
- 1f0c0178: gate1 trig mode 120ms

#### midi note

- 1f010100: min note 0
- 1f01010c: min note 12

assume min note follows same as input, but with id 0x0101

- 1f04000c: max note 12
- 1f04007f: max note 127

assume max note follows same as input

- 1f050001: min velocity any (1)
- 1f05000b: min velocity 11

assume velocity follows same as input

#### cc above/below

- 1f010201: cc#1 (Mod Wheel)
- 1f01020a: cc#10

cc# part of enable frame

switch: 0x0d

- 1f0d0025: switch 37
- 1f0d0040: switch 64


#### clock tick

1/xT rates set tick offset to 1, if offset is at none

- 1f011401: rate 24ppqn
- 1f011406: rate 1/16
- 1f011408 1f0b0001: rate 1/8T
- 1f011409: rate 1/16D
- 1f01140c: rate 1/8
- 1f011460: rate 1

even with 1/xT clocks, tick offset takes precedence

- 1f0b0000: tick offset none
- 1f0b0001: tick offset +1
- 1f0b0024: tick offset +36

