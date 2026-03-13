# findings

byte 0x0: `F0` (midi sysex start)

bytes 0x1-0x3: `007F15` (possibly version or target device header?)

last byte: `F7` (midi sysex end)

inputs, cv outputs and gates outputs are configured by ID'd frames

## message structure

each message in the data are is an 4-byte chunk consisting of

- the object ID (global settings, input notes,  output CVs and gates)
- the parameter to configure
- the parameter values

### object and parameters IDs

the object IDs are as follows:

| ID   | object      |
| ---- | ----------- |
| `01` | defaults    |
| `0b` | input 1     |
| `0c` | input 2     |
| `0d` | input 3     |
| `0e` | input 4     |
| `15` | CV out A    |
| `16` | CV out B    |
| `17` | CV out C    |
| `18` | CV out D    |
| `1f` | gate out 1  |
| `20` | gate out 2  |
| `21` | gate out 3  |
| `22` | gate out 4  |
| `23` | gate out 5  |
| `24` | gate out 6  |
| `25` | gate out 7  |
| `26` | gate out 8  |
| `27` | gate out 9  |
| `28` | gate out 10 |
| `29` | gate out 11 |
| `2a` | gate out 12 |

the parameter IDs are as follows:

| ID   | parameter          |
| ---- | ------------------ |
| `01` | input/cv/gate mode |
| `02` | channel            |
| `03` | minimum note       |
| `04` | maximum note       |
| `05` | minimum velocity   |
| `07` | pitch bend         |
| `08` | note mode          |
| `0b` | tick offset        |
| `0c` | trigger mode       |
| `0d` | switch point       |
| `0e` | transpose          |
| `0f` | output range       |
| `10` | voltage scheme     |


## message examples

all messages will be formatted as `ID|param|data`.

- `ID`: the first byte is the ID of the input/cv/gate
- `param`: the second byte is the parameter being configured
- `data`: the last two bytes are the parameter data

the actual data does not include this separation. i have inserted the pipes to
help visually chunk the information

### global settings

default channel: 0x02

values: 0x01-0x10 (1-16)

- `01|02|0001`: default channel #1
- `01|02|0003`: default channel #3

default trigger: 0x0c

values: 0x01-0x78 (1-120) (from ui. possibly highest is 0x7f?, check increments)

- `01|0c|010f`: default trigger 15ms
- `01|0c|0137`: default trigger 55ms

### inputs

enabled: 0x01

- `0b|01|0000`: input 1 disabled
- `0b|01|0100`: input 1 enabled

channel: 0x02

| data   | meaning            |
| ------ | ------------------ |
| `0200` | default channel    |
| `0100` | omni (all) channel |
| `00xx` | channel #`xx`      |

channel between 0x01~0x10 (1-16)

- `0b|02|0200`: input 1 default channel
- `0b|02|0100`: input 1 omni channel
- `0b|02|0001`: input 1 channel 1
- `0b|02|0004`: input 1 channel 4
- `0b|02|0010`: input 1 channel 16

min note: 0x03

data: `00xx` - note #`xx` (0x00-0x7f | 0-127)

- `0b|03|0000`: input 1 min note 0 (C-1)
- `0b|03|0005`: input 1 min note 5 (F-1)
- `0b|03|007f`: input 1 min note 127 (G9)

max note: 0x04

data: `00xx` - note #`xx` (0x01-0x7f | 1-127)

- `0b|04|007f`: input 1 max note 127 (G9)
- `0b|04|0001`: input 1 max note 1 (C#-1)
- `0b|04|0005`: input 1 max note 5 (F-1)

min velocity: 0x05

data: `00xx` - min velocity `xx`

- `0b|05|0001`: input 1 min velocity any (1)
- `0b|05|0002`: input 1 min velocity 2
- `0b|05|007f`: input 1 min velocity 127

pitch bend: 0x07

data: `00xx` - pitch bend range

- `0b|07|0003`: input 1 pitch bend +/- 3
- `0b|07|0000`: input 1 pitch bend +/- 0
- `0b|07|0018`: input 1 pitch bend +/- 24

mode: 0x08

data: `000x` - note mode selection as below

- `0b|08|0000`: input 1 mode last note priority
- `0b|08|0001`: input 1 mode lowest note priority
- `0b|08|0003`: input 1 mode highest note priority
- `0b|08|0006`: input 1 mode 2 note cycle
- `0b|08|0007`: input 1 mode 3 note cycle
- `0b|08|0008`: input 1 mode 4 note cycle
- `0b|08|0009`: input 1 mode 2 note chord
- `0b|08|000a`: input 1 mode 3 note chord
- `0b|08|000b`: input 1 mode 4 note chord

### cv outputs

cv mode: 0x01

when a cv output is enabled, additional frames are inserted into stream

data: `XX00` OR `XX01` - mode

| value           | mode               |
| --------------- | ------------------ |
| `0000`          | cv disabled        |
| `0b01` - `0e01` | cv note input #1-4 |
| `0201`          | midi cc value      |
| `0400`          | pitch bend value   |
| `0500`          | aftertouch value   |
| `1400`          | bpm to cv          |
| `7f00`          | fixed voltage      |

- `15|01|0000`: cv1 disabled
- `15|01|0b01`: cv1 input note #1
- `15|01|0c01`: cv1 input note #2
- `15|01|0d01`: cv1 input note #3
- `15|01|0e01`: cv1 input note #4
- `15|01|0201`: cv1 midi cc
- `15|01|0400`: cv1 pitch bend
- `15|01|0500`: cv1 channel aftertouch
- `15|01|1400`: cv1 bpm to cv
- `15|01|7f00`: cv1 fixed voltage

#### note mode

ui default settings: note first note pitch, transpose none, scheme v/oct

additional frames: `15|10|0000` `15|0e|0040`

when set to `most recent note velocity` note input mode, only range shows in UI

- `15|01|0b01`: cv1 input note #1 first note pitch
- `15|01|0b02`: cv1 input note #1 second note pitch
- `15|01|0b03`: cv1 input note #1 third note pitch
- `15|01|0b04`: cv1 input note #1 fourth note pitch
- `15|01|0b14`: cv1 input note #1 most recent velocity

##### note pitch

transpose: 0x0e

- `15|0e|001c`: transpose -3oct (-36 / 0x24)
- `15|0e|0028`: transpose -2oct
- `15|0e|0034`: transpose -1oct
- `15|0e|0035`: transpose -11
- `15|0e|003c`: transpose -4
- `15|0e|0040`: transpose none
- `15|0e|0047`: transpose +7
- `15|0e|004b`: transpose +11
- `15|0e|004c`: transpose +1oct
- `15|0e|0058`: transpose +2oct
- `15|0e|0064`: transpose +3oct (+36 / 0x24)

voltage scheme: 0x10

- `15|10|0000`: scheme V/Oct
- `15|10|0001`: scheme Hz/V
- `15|10|0002`: scheme 1.2V/Oct

##### recent note velocity

- `15|0f|0001`: cv1 range 1v
- `15|0f|0005`: cv1 range 5v
- `15|0f|0008`: cv1 range 8v


#### midi cc mode

ui default settings: channel default, cc# mod wheel, range 5v

additional frames: `15|02|0200` `15|0f|0005`

channel: 0x02

- `15|02|0200`: default channel
- `15|02|0100`: omni channel
- `15|02|0001`: channel 1

assuming same format as input channels

cc#: 0x01

- `15|01|0201`: Mod Wheel (cc#1)
- `15|01|0202`: cc#2
- `15|01|0205`: cc#5
- `15|01|027f`: cc#127

there are some blocked out entries

- cc#6: "Data Entry MSB"
- cc#38: "Data Entry LSB"
- cc#98: "NRPN LSB"
- cc#99: "NRPN MSB"

output range: 0x0f

- `15|0f|0001`: 1v
- `15|0f|0005`: 5v
- `15|0f|0008`: 8v

assuming this is for all voltage settings out cv outputs


#### pitch bend mode

ui default settings: channel default, range 5v

additional frames: `15|02|0200` `15|0f|0005`

- `15|02|0200`: default channel
- `15|02|0001`: channel 1

assuming same format as input channels

- `15|0f|0001`: 1v
- `15|0f|0005`: 5v

assuming same format as midi cc range

#### channel aftertouch mode

ui default settings: channel default, range 5v

additional frames: `15|02|0200` `15|0f|0005`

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

data: `XXYY` - mode, submode

| value           | mode                 |
| --------------- | -------------------- |
| `00`            | disabled             |
| `0bYY` - `0eYY` | gate note input #1-4 |
| `01`            | midi note            |
| `02`            | cc above value       |
| `03`            | cc below value       |
| `14`            | clock tick           |
| `15`            | clock tick+run       |
| `16`            | transport run        |
| `17`            | transport restart    |
| `19`            | transport stop       |
| `1a`            | transport start/stop |

| value | gate note input submode |
| ----- | ----------------------- |
| `00`  | all notes off           |
| `01`  | first note on           |
| `02`  | second note on          |
| `03`  | third note on           |
| `04`  | fourth note on          |
| `05`  | any note on             |

- `1f|01|0000`: gate1 disabled
- `1f|01|0b00`: gate1 note input #1 all notes off
- `1f|01|0b01`: gate1 note input #1 first note on
- `1f|01|0b02`: gate1 note input #1 second note on
- `1f|01|0b04`: gate1 note input #1 fourth note on
- `1f|01|0b05`: gate1 note input #1 any note on
- `1f|01|0100`: gate1 midi note. additional frames: `1f|02|0200`, `1f|04|007f`, `1f|05|0001`, `1f|0c|0200`
- `1f|01|0201`: gate1 cc above. additional frames: `1f|02|0200`, `1f|0d|0040`, `1f|0c|0200`
- `1f|01|0301`: gate1 cc below. additional frames: `1f|02|0300`, `1f|0d|0040`, `1f|0c|0200`
- `1f|01|1406`: gate1 clock tick. additional frames: `1f|0b|0000`, `1f|0c|0200`
- `1f|01|1506`: gate1 clock tick+run. additional frames: `1f|0b|0000`, `1f|0c|0200`
- `1f|01|1600`: gate1 transport run. additional frames: `1f|0c|0200`
- `1f|01|1700`: gate1 transport restart. additional frames: `1f|0c|0200`
- `1f|01|1900`: gate1 transport stop. additional frames: `1f|0c|0200`
- `1f|01|1a00`: gate1 transport start/stop. additional frames: `1f|0c|0200`

#### trigger modes

trigger mode: 0x0c

- `1f|0c|0000`: gate1 trig mode gate
- `1f|0c|0200`: gate1 trig mode trigger (default trigger time)
- `1f|0c|0300`: gate1 trig mode retrig (default trigger time?)
- `1f|0c|0101`: gate1 trig mode 1ms
- `1f|0c|0132`: gate1 trig mode 50ms
- `1f|0c|0178`: gate1 trig mode 120ms

data parts:

- 00: gate (on while note held)
- 02: trigger with

#### midi note

the minimum note for midi note settings is part of the gate mode frame

min note: 0x01

data: `01xx` - minimum note (0x00-0x7f | 0-127)

- `1f|01|0100`: min note 0
- `1f|01|010c`: min note 12

assume min note restrictions follows same as input

max note: 0x04

data: `00xx` - maximum note (0x01-0x7f | 1-127)

- `1f|04|000c`: max note 12
- `1f|04|007f`: max note 127

assume max note restrictions follows same as input

min velocity: 0x05

dat: `00xx` - minimum velocity (0x01-0x7f | any,2-127)

- `1f|05|0001`: min velocity any (1)
- `1f|05|000b`: min velocity 11

assume velocity follows same as input

#### cc above/below

- `1f|01|0201`: cc#1 (Mod Wheel)
- `1f|01|020a`: cc#10

cc# part of enable frame

switch point: 0x0d

- `1f|0d|0025`: switch at value 37
- `1f|0d|0040`: switch at value 64


#### clock tick

clock rate: 0x01
data: `14xx` - clock tick rate

1/xT rates set tick offset to 1, if offset is at none

- `1f|01|1401`: rate 24ppqn
- `1f|01|1406`: rate 1/16
- `1f|01|1408 1f|0b|0001`: rate 1/8T
- `1f|01|1409`: rate 1/16D
- `1f|01|140c`: rate 1/8
- `1f|01|1460`: rate 1

tick offset: 0x0b

data: `00xx` - offset time (0x00-0x7f | 0-127)

even with 1/xT clocks, tick offset takes precedence

- `1f|0b|0000`: tick offset none
- `1f|0b|0001`: tick offset +1
- `1f|0b|0024`: tick offset +36

