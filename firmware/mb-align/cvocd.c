
//////////////////////////////////////////////////////////////
//
//       ///// //   //          /////    /////  /////
//     //     //   //         //    // //      //   //
//    //      // //    //    //    // //      //   //
//   //      // //   ////   //    // //      //   //
//   /////   ///     //     //////   /////  //////
//
// CV.OCD MIDI-TO-CV CONVERTER
// hotchk155/2016
// Sixty Four Pixels Limited
//
// This work is distibuted under terms of Creative Commons 
// License BY-NC-SA (Attribution, Non-commercial, Share-Alike)
// https://creativecommons.org/licenses/by-nc-sa/4.0/
//
//////////////////////////////////////////////////////////////

//////////////////////////////////////////////////////////////
//
// MAIN MODULE
//
//////////////////////////////////////////////////////////////

//
// HEADER FILES
//
#include <xc.h>
#include "cvocd.h"


// PIC CONFIG BITS
// - RESET INPUT DISABLED
// - WATCHDOG TIMER OFF
// - INTERNAL OSC
// XC8 port (same config words as the bootloader: CONFIG1=0xFFA4, CONFIG2=0xDEFF)
#pragma config FOSC = INTOSC, WDTE = OFF, PWRTE = OFF, MCLRE = OFF, CP = OFF, CPD = OFF
#pragma config BOREN = ON, CLKOUTEN = OFF, IESO = ON, FCMEN = ON
#pragma config WRT = OFF, PLLEN = OFF, STVREN = ON, BORV = LO, LVP = OFF
#define _XTAL_FREQ 16000000

//
// TYPES
//

// States for sysex loading
enum {
	SYSEX_NONE,		// no sysex
	SYSEX_IGNORE,	// sysex in progress, but not for us
	SYSEX_ID0,		// expect first byte of id
	SYSEX_ID1,		// expect second byte of id
	SYSEX_ID2,		// expect third byte of id
	SYSEX_PARAMH,	// expect high byte of a param number
	SYSEX_PARAML,	// expect low byte of a param number
	SYSEX_VALUEH,	// expect high byte of a param value
	SYSEX_VALUEL	// expect low byte of a param value
};

//
// LOCAL DATA
//

// define the buffer used to receive MIDI input
#define SZ_RXBUFFER 			64		// size of MIDI receive buffer (power of 2)
#define SZ_RXBUFFER_MASK 		0x3F	// mask to keep an index within range of buffer
volatile byte rx_buffer[SZ_RXBUFFER];	// the MIDI receive buffer
volatile byte rx_head = 0;				// buffer data insertion index
volatile byte rx_tail = 0;				// buffer data retrieval index

// MB-ALIGN: burst (= sequencer step) time stamps and the output scheduler
#define BURST_GAP2			500		// idle > 1.0 ms starts a new burst
#define DAC_LEAD2			300		// start the DAC transfer 0.6 ms before the fire time
#define WIRE_BYTE2			160		// 0.32 ms: due is measured from the START of the first byte
#define FIRE_COMP2			60		// 0.12 ms: interrupt + shift-register latency, fire this much earlier
volatile byte rx_burst[SZ_RXBUFFER];	// burst id of each buffered byte
volatile byte g_rx_idle_ms = 255;		// ms since the last MIDI byte (saturating)
volatile unsigned int g_last_rx2 = 0;
volatile byte g_burst_id = 0;
volatile unsigned int g_burst_t0[8];
byte g_msg_burst = 0;
unsigned int g_hold2 = 0;
unsigned int g_msg_due = 0;
byte g_msg_hold = 0;
// held steps waiting to be output, oldest first (each with its own gate word and CV)
#define NQ 4
typedef struct {
	unsigned int due;			// fire time (Timer1 units)
	unsigned int word;			// gate word to output
	unsigned int retrig;		// retrig-mode gates (short drop at fire)
	unsigned int offre;			// gates released and re-pressed in this step (drop early)
	unsigned int wait;			// gates whose CV came too late: they open after the DAC write
	int cv[CV_MAX];				// DAC values of this step
	byte dac;					// 1 = cv must be written before firing
	byte st;					// 1 = pre stage next, 2 = fire next, 3 = waiting for the DAC
	byte late;					// CV / re-press arrived after the pre stage
} HELD;
volatile HELD g_q[NQ];
volatile byte g_qh = 0;					// index of the oldest held step
volatile byte g_qn = 0;					// number of held steps
volatile byte g_out_now = 0;				// DAC-synced gates of a late message: output at once
volatile unsigned int g_out_word = 0;		// what the shift registers show right now
unsigned int g_off_seen = 0;				// gates released since the last join (main loop only)

// State flags used while receiving MIDI data
byte midi_status = 0;					// current MIDI message status (running status)
byte midi_num_params = 0;				// number of parameters needed by current MIDI message
byte midi_params[2];					// parameter values of current MIDI message
char midi_param = 0;					// number of params currently received
byte midi_ticks = 0;					// number of MIDI clock ticks received
byte sysex_state = SYSEX_NONE;			// whether we are currently inside a sysex block

// Timer related stuff
#define TIMER_0_INIT_SCALAR		5		// Timer 0 initialiser to overlow at 1ms intervals
volatile byte ms_tick = 0;				// once per millisecond tick flag used to synchronise stuff
//volatile int millis = 0;				// millisecond counter

byte nrpn_hi = 0;						// value of last NRPN param high byte			
byte nrpn_lo = 0;						// value of last NRPN param low byte
byte nrpn_value_hi = 0;					// value of last NRPN value high byte

//
// GLOBAL DATA
//
volatile byte g_cv_dac_pending;				// flag to say whether dac data is pending
volatile unsigned int g_sr_data = 0;		// gate data to load to shift registers
volatile unsigned int g_sr_retrigs = 0;		// shift register bits to send low before next load
volatile byte g_sr_data_pending = 0;		// indicates if any gate data is pending
volatile unsigned int g_sync_sr_data = 0;	// additional gate bits, synced to CV load
volatile byte g_sync_sr_data_pending = 0;	// indicates if any synched gate data is pending

volatile byte g_i2c_tx_buf[I2C_TX_BUF_SZ];	// transmit buffer for i2c
volatile byte g_i2c_tx_buf_index = 0;		// index of next byte to send over i2c
volatile byte g_i2c_tx_buf_len = 0;			// total number of bytes in buffer

byte g_led_1_timeout = 0;					// ms after which LED1 is turned off
byte g_led_2_timeout = 0;					// ms after which LED1 is turned off

////////////////////////////////////////////////////////////
// MB-ALIGN helpers
static void uart_rx(void);
static unsigned int tmr1_read(void) {
	byte h, l;
	do {
		h = TMR1H;
		l = TMR1L;
	} while(h != TMR1H);
	return ((unsigned int)h << 8) | l;
}

unsigned int now2(void) {
	return tmr1_read();
}

static void sr_shift(unsigned int d) {
	unsigned int m1 = 0x0080;
	unsigned int m2 = 0x8000;
	P_SRLAT = 0;
	while(m1) {
		P_SRCLK = 0;
		P_SRDAT1 = !!(d&m1);
		P_SRDAT2 = !!(d&m2);
		P_SRCLK = 1;
		m1>>=1;
		m2>>=1;
	}
	P_SRLAT = 1;
	g_out_word = d;
	uart_rx();				// MB-ALIGN: keep the 2-byte UART from overflowing
}

// MB-ALIGN: ISR only. Take every waiting MIDI byte (the UART holds only 2),
// called first in the interrupt and between shift-register writes
static void uart_rx(void) {
	while(PIR1bits.RCIF) {
		byte b = RCREG;
		unsigned int t = tmr1_read();
		if(g_rx_idle_ms > 1 || (unsigned int)(t - g_last_rx2) > BURST_GAP2) {
			g_burst_id = (g_burst_id + 1) & 7;
			g_burst_t0[g_burst_id] = t;
		}
		g_last_rx2 = t;
		g_rx_idle_ms = 0;
		byte next_head = (rx_head + 1)&SZ_RXBUFFER_MASK;
		if(next_head != rx_tail) {
			rx_buffer[rx_head] = b;
			rx_burst[rx_head] = g_burst_id;
			rx_head = next_head;
		}
		LED_1_PULSE(LED_PULSE_MIDI_IN);
	}
}

static void dac_send(volatile int *v) {	// ISR only: start a DAC write (I2C idle)
	cv_dac_prepare_from(v);
	PIR1bits.SSP1IF = 0;
	PIE1bits.SSP1IE = 1;
	SSP1CON2bits.SEN = 1;
}

static void q_pre(volatile HELD *h) {		// ISR only: DAC + early drop of re-pressed gates
	if(h->dac && !PIE1bits.SSP1IE) {
		dac_send(h->cv);
		h->dac = 0;
	}
	unsigned int pre = h->offre & h->word & g_out_word;
	if(pre) {
		sr_shift(g_out_word & ~pre);
	}
}

static byte ccp_wait(unsigned int t) {	// ISR only: 1 = t not reached yet, compare armed
	CCPR1L = (byte)t;
	CCPR1H = (byte)(t >> 8);
	PIE1bits.CCP1IE = 1;
	return (int)(tmr1_read() - t) < 0;
}

// ISR only: run the held steps, oldest first. Called on CCP1 compare, after
// a DAC write and whenever the main loop changed the queue (it pokes CCP1IF).
static void align_run(void) {
	while(g_qn) {
		volatile HELD *h = &g_q[g_qh];
		if(h->st == 1) {
			if(ccp_wait(h->due - DAC_LEAD2)) {
				return;
			}
			q_pre(h);
			h->late = 0;
			h->st = 2;
		}
		if(h->st == 2) {
			if(h->late) {					// late CV / re-press: do the pre stage now
				q_pre(h);
				h->late = 0;
			}
			if(ccp_wait(h->due)) {
				return;
			}
			if(h->dac && !PIE1bits.SSP1IE) {
				dac_send(h->cv);
				h->dac = 0;
			}
			if(h->dac || PIE1bits.SSP1IE) {
				// fire everything except the gates still waiting for their CV
				unsigned int w = (h->word & ~h->wait) | (g_out_word & h->wait);
				unsigned int pre = (h->retrig | (h->offre & w & g_out_word)) & ~h->wait;
				if(pre) {
					sr_shift(w & ~pre);
				}
				sr_shift(w);
				h->retrig &= h->wait;
				h->offre &= h->wait;
				h->st = 3;					// the rest when the DAC is done
			}
		}
		if(h->st == 3) {
			if(h->dac && !PIE1bits.SSP1IE) {
				dac_send(h->cv);
				h->dac = 0;
			}
			if(h->dac || PIE1bits.SSP1IE) {
				PIE1bits.CCP1IE = 0;		// the I2C interrupt calls us again
				return;
			}
		}
		// fire the oldest held step
		unsigned int w = h->word;
		unsigned int pre = h->retrig | (h->offre & w & g_out_word);
		if(pre) {
			sr_shift(w & ~pre);				// retrigger: drop first (short gap)
		}
		sr_shift(w);
		g_qh = (g_qh + 1) & (NQ - 1);
		--g_qn;
	}
	PIE1bits.CCP1IE = 0;
}

void align_set_hold(byte hold_01ms) {
	if(hold_01ms > ALIGN_HOLD_MAX) {
		hold_01ms = ALIGN_HOLD_MAX;
	}
	g_global.align_hold = hold_01ms;
	g_hold2 = (unsigned int)hold_01ms * 50;
}

// extra whole ms a trigger must last because its output is held until due
byte align_extra_ms(void) {
	if(!g_msg_hold) {
		return 0;
	}
	int d = (int)(g_msg_due - now2());
	if(d <= 0) {
		return 0;
	}
	return (byte)((unsigned int)d >> 9) + 1;	// /512 ~ /500 2us units per ms
}

////////////////////////////////////////////////////////////
// INTERRUPT SERVICE ROUTINE
void __interrupt() isr(void)
{
	uart_rx();	// MB-ALIGN: MIDI bytes first (also polled during long interrupt work)

	/////////////////////////////////////////////////////
	// MB-ALIGN: CCP1 compare = time to start the DAC / fire the held gates
	if(PIE1bits.CCP1IE && PIR1bits.CCP1IF)
	{
		PIR1bits.CCP1IF = 0;
		align_run();
	}

	/////////////////////////////////////////////////////
	// TIMER0 OVERFLOW
	// once per millisecond
	if(INTCONbits.TMR0IF)
	{
		TMR0 = TIMER_0_INIT_SCALAR;
		ms_tick = 1;
		if(g_rx_idle_ms != 255) {		// MB-ALIGN
			++g_rx_idle_ms;
		}
//		++millis;
		INTCONbits.TMR0IF = 0;		
	}		
	

	/////////////////////////////////////////////////////
	// I2C INTERRUPT
	if(PIR1bits.SSP1IF) 
	{
		PIR1bits.SSP1IF = 0;
		if(g_i2c_tx_buf_index < g_i2c_tx_buf_len) {
			// send next data byte
			SSP1BUF = g_i2c_tx_buf[g_i2c_tx_buf_index++];
		}
		else if(g_i2c_tx_buf_index == g_i2c_tx_buf_len) {
			++g_i2c_tx_buf_index;			
			SSP1CON2bits.PEN = 1; // send stop condition
		}
		else if(g_hold2 && g_qn && g_q[g_qh].dac) {
			// MB-ALIGN: the oldest held step still needs its CV: send it next
			cv_dac_prepare_from(g_q[g_qh].cv);
			g_q[g_qh].dac = 0;
			SSP1CON2bits.SEN = 1;			// start condition, interrupt stays enabled
		}
		else if(g_hold2 && !g_qn && g_cv_dac_pending) {
			// MB-ALIGN: a newer CV arrived during this transfer: send it first and
			// keep the gates that wait for their CV waiting until it is out
			g_cv_dac_pending = 0;
			cv_dac_prepare();
			SSP1CON2bits.SEN = 1;
		}
		else {			
			// check if there is any synchronised gate data (This mechanism is designed to trigger
			// a gate associated with a note only after the CV has been output to the DAC, so the 
			// gate does not open before the note CV sweeps to the new value)
			if(g_sync_sr_data_pending) {
				g_sr_data |= g_sync_sr_data;	// set the new gates
				g_sync_sr_data = 0;				// no syncronised data pending now..
				g_sync_sr_data_pending = 0;		
				g_sr_data_pending = 1;			// but we do need to load the new info to shift regs
				g_out_now = 1;					// MB-ALIGN: belongs to a late message, no hold
			}			
			PIE1bits.SSP1IE = 0; // we're done - disable the I2C interrupt
			if(g_qn) {						// MB-ALIGN: held step may be waiting for its CV
				align_run();
			}
		}
	}
}

////////////////////////////////////////////////////////////
// I2C MASTER INIT
static void i2c_init() {
	// disable output drivers on i2c pins
	TRISCbits.TRISC0 = 1;
	TRISCbits.TRISC1 = 1;
	
	//SSP1CON1bits.WCOL = 
	//SSP1CON1bits.SSPOV = 
	SSP1CON1bits.SSPEN = 1; // Enable synchronous serial port
	SSP1CON1bits.CKP = 1; // Enable SCL
	SSP1CON1bits.SSPM3 = 1; // }
	SSP1CON1bits.SSPM2 = 0; // }
	SSP1CON1bits.SSPM1 = 0; // }
	SSP1CON1bits.SSPM0 = 0; // } I2C Master with clock = Fosc/(4(SSPxADD+1))
	
	SSP1STATbits.SMP = 1;	// slew rate disabled	
	SSP1ADD = 19;	// 100kHz baud rate
}

////////////////////////////////////////////////////////////
// I2C WRITE BYTE TO BUS
void i2c_send(byte data) {
	SSP1BUF = data;
	while((SSP1CON2 & 0b00011111) || // SEN, RSEN, PEN, RCEN or ACKEN
		(SSP1STATbits.R_nW)); // data transmit in progress	
}

////////////////////////////////////////////////////////////
// I2C START WRITE MESSAGE TO A SLAVE
void i2c_begin_write(byte address) {
	PIR1bits.SSP1IF = 0; // clear SSP1IF
	SSP1CON2bits.SEN = 1; // signal start condition
	while(!PIR1bits.SSP1IF); // wait for it to complete
	i2c_send(address<<1); // address + WRITE(0) bit
}

////////////////////////////////////////////////////////////
// I2C FINISH MESSAGE
void i2c_end() {
	PIR1bits.SSP1IF = 0; // clear SSP1IF
	SSP1CON2bits.PEN = 1; // signal stop condition
	while(!PIR1bits.SSP1IF); // wait for it to complete
}

////////////////////////////////////////////////////////////
// I2C ASYNC SEND
void i2c_send_async() {
	PIR1bits.SSP1IF = 0; // clear interrupt flag
	PIE1bits.SSP1IE = 1; // enable the interrupt
	SSP1CON2bits.SEN = 1; // signal start condition					
}

////////////////////////////////////////////////////////////
// INITIALISE TIMER
void timer_init() {
	// Configure timer 0 (controls systemticks)
	// 	timer 0 runs at 4MHz
	// 	prescaled 1/16 = 250kHz
	// 	rollover at 250 = 1kHz
	// 	1ms per rollover	
	OPTION_REGbits.TMR0CS = 0; // timer 0 driven from instruction cycle clock
	OPTION_REGbits.PSA = 0; // timer 0 is prescaled
	OPTION_REGbits.PS2 = 0; // }
	OPTION_REGbits.PS1 = 1; // } 1/16 prescaler
	OPTION_REGbits.PS0 = 1; // }
	INTCONbits.TMR0IE = 1; 	  // enabled timer 0 interrrupt
	INTCONbits.TMR0IF = 0;     // clear interrupt fired flag

	// MB-ALIGN: Timer1 free running at Fosc/4 / 8 = 2 us per count
	T1GCON = 0;
	T1CON = 0b00110001;
	// CCP1 compare with Timer1, software interrupt only (pin untouched)
	CCP1CON = 0b00001010;
	PIE1bits.CCP1IE = 0;
	PIR1bits.CCP1IF = 0;
}

////////////////////////////////////////////////////////////
// INITIALISE SERIAL PORT FOR MIDI
void uart_init()
{
	PIR1bits.TXIF = 0;		//TXIF 		
	PIR1bits.RCIF = 0;		//RCIF
	
	PIE1bits.TXIE = 0;		//TXIE 		no interrupts
	PIE1bits.RCIE = 1;		//RCIE 		enable
	
	BAUDCONbits.SCKP = 0;	// SCKP		synchronous bit polarity 
	BAUDCONbits.BRG16 = 1;	// BRG16	enable 16 bit brg
	BAUDCONbits.WUE = 0;	// WUE		wake up enable off
	BAUDCONbits.ABDEN = 0;	// ABDEN	auto baud detect
		
	TXSTAbits.TX9 = 0;	// TX9		8 bit transmission
	TXSTAbits.TXEN = 0;	// TXEN		transmit enable
	TXSTAbits.SYNC = 0;	// SYNC		async mode
	TXSTAbits.SENDB = 0;	// SEDNB	break character
	TXSTAbits.BRGH = 0;	// BRGH		high baudrate 
	TXSTAbits.TX9D = 0;	// TX9D		bit 9

	RCSTAbits.SPEN = 1;	// SPEN 	serial port enable
	RCSTAbits.RX9 = 0;	// RX9 		8 bit operation
	RCSTAbits.SREN = 1;	// SREN 	enable receiver
	RCSTAbits.CREN = 1;	// CREN 	continuous receive enable
		
	SPBRGH = 0;		// brg high byte
	SPBRG = 31;		// brg low byte (31250)	
	
}

////////////////////////////////////////////////////////////
// LOAD GATE SHIFT REGISTER
void sr_write(unsigned int nmask) {
	unsigned int d = g_sr_data & ~nmask; // nmask is a bit set to force to LOW
	unsigned int m1 = 0x0080;
	unsigned int m2 = 0x8000;
	P_SRLAT = 0;
	while(m1) {
		P_SRCLK = 0;
		P_SRDAT1 = !!(d&m1);
		P_SRDAT2 = !!(d&m2);
		P_SRCLK = 1;
		m1>>=1;
		m2>>=1;
	}
	P_SRLAT = 1;
	g_out_word = d;	// MB-ALIGN
}

////////////////////////////////////////////////////////////
// RESET STATES
void all_reset()
{
	gate_reset();
	cv_reset();
	stack_reset();
}

////////////////////////////////////////////////////////////
// GET MESSAGES FROM MIDI INPUT
byte midi_in()
{
	// loop until there is no more data or
	// we receive a full message
	for(;;)
	{
		// usart buffer overrun error?
		if(RCSTAbits.OERR)
		{
			RCSTAbits.CREN = 0;
			RCSTAbits.CREN = 1;
		}
		
		// check for empty receive buffer
		if(rx_head == rx_tail)
			return 0;
		
		// read the character out of buffer
		byte ch = rx_buffer[rx_tail];
		g_msg_burst = rx_burst[rx_tail];	// MB-ALIGN
		++rx_tail;
		rx_tail&=SZ_RXBUFFER_MASK;

		// SYSTEM MESSAGE
		if((ch & 0xf0) == 0xf0)
		{
			switch(ch)
			{
			// RELEVANT REALTIME MESSAGE 
			case MIDI_SYNCH_TICK:
			case MIDI_SYNCH_START:
			case MIDI_SYNCH_CONTINUE:
			case MIDI_SYNCH_STOP:
				return ch;		
			// SYSTEM COMMON MESSAGES WITH PARAMETERS
			case MIDI_MTC_QTR_FRAME:	// 1 param byte follows
			case MIDI_SONG_SELECT:		// 1 param byte follows			
			case MIDI_SPP:				// 2 param bytes follow
				midi_param = 0;
				midi_status = ch; 
				midi_num_params = (ch==MIDI_SPP)? 2:1;
				break;
			// START OF SYSEX	
			case MIDI_SYSEX_BEGIN:
				sysex_state = SYSEX_ID0; 
				break;
			// END OF SYSEX	
			case MIDI_SYSEX_END:
				switch(sysex_state) {
				case SYSEX_IGNORE: // we're ignoring a syex block
				case SYSEX_NONE: // we weren't even in sysex mode!					
					break;			
				case SYSEX_PARAMH:	// the state we'd expect to end in
					P_LED1 = 1; 
					P_LED2 = 1; 
					__delay_ms(250); 
					__delay_ms(250); 
					__delay_ms(250); 
					__delay_ms(250); 
					P_LED1 = 0; 
					P_LED2 = 0; 
					storage_write_patch();	// store to EEPROM 
					all_reset();
					break;
				default:	// any other state would imply bad sysex data
					P_LED1 = 0; 
					for(char i=0; i<10; ++i) {
						P_LED2 = 1; 
						__delay_ms(100);
						P_LED2 = 0; 
						__delay_ms(100);
					}
					all_reset();
					break;
				}
				sysex_state = SYSEX_NONE; 
				break;
			}
			// Ignoring....			
			//  0xF4	RESERVED
			//  0xF5	RESERVED
			//  0xF6	TUNE REQUEST
			//	0xF9	RESERVED
			//	0xFD	RESERVED
			//	0xFE	ACTIVE SENSING
			//	0xFF	RESET
		}    
		// STATUS BYTE
		else if(!!(ch & 0x80))
		{
			// a status byte cancels sysex state
			sysex_state = SYSEX_NONE;
		
			midi_param = 0;
			midi_status = ch; 
			switch(ch & 0xF0)
			{
			case 0xC0: //  Patch change  1  instrument #   
			case 0xD0: //  Channel Pressure  1  pressure  
				midi_num_params = 1;
				break;    
			case 0xA0: //  Polyphonic aftertouch  2  key  touch  
			case 0x80: //  Note-off  2  key  velocity  
			case 0x90: //  Note-on  2  key  veolcity  
			case 0xB0: //  Continuous controller  2  controller #  controller value  
			case 0xE0: //  Pitch bend  2  lsb (7 bits)  msb (7 bits)  
			default:
				midi_num_params = 2;
				break;        
			}
		}    
		else 
		{
			switch(sysex_state) // are we inside a sysex block?
			{
			// SYSEX MANUFACTURER ID
			case SYSEX_ID0: sysex_state = (ch == MY_SYSEX_ID0)? SYSEX_ID1 : SYSEX_IGNORE; break;
			case SYSEX_ID1: sysex_state = (ch == MY_SYSEX_ID1)? SYSEX_ID2 : SYSEX_IGNORE; break;
			case SYSEX_ID2: sysex_state = (ch == MY_SYSEX_ID2)? SYSEX_PARAMH : SYSEX_IGNORE; break;
			// CONFIG PARAM DELIVERED BY SYSEX
			case SYSEX_PARAMH: nrpn_hi = ch; ++sysex_state; break;
			case SYSEX_PARAML: nrpn_lo = ch; ++sysex_state;break;
			case SYSEX_VALUEH: nrpn_value_hi = ch; ++sysex_state;break;
			case SYSEX_VALUEL: nrpn(nrpn_hi, nrpn_lo, nrpn_value_hi, ch); sysex_state = SYSEX_PARAMH; break;
			case SYSEX_IGNORE: break;			
			// MIDI DATA
			case SYSEX_NONE: 
				if(midi_status)
				{
					// gathering parameters
					midi_params[midi_param++] = ch;
					if(midi_param >= midi_num_params)
					{
						// we have a complete message.. is it one we care about?
						midi_param = 0;
						switch(midi_status&0xF0)
						{
						case 0x80: // note off
						case 0x90: // note on
						case 0xE0: // pitch bend
						case 0xB0: // cc
						case 0xD0: // channel pressure
							return midi_status; 
						}
					}
				}
			}
		}
	}
	// no message ready yet
	return 0;
}

////////////////////////////////////////////////////////////
// CONFIGURATION BY NRPN
void nrpn(byte param_hi, byte param_lo, byte value_hi, byte value_lo) {
	byte result = 0;
	switch(param_hi) {
		case NRPNH_GLOBAL:
			result = global_nrpn(param_lo, value_hi, value_lo);
			break;
		case NRPNH_STACK1:
		case NRPNH_STACK2:
		case NRPNH_STACK3:
		case NRPNH_STACK4:
			result = stack_nrpn(param_hi-NRPNH_STACK1, param_lo, value_hi, value_lo);
			break;
		case NRPNH_GATE1:
		case NRPNH_GATE2:
		case NRPNH_GATE3:
		case NRPNH_GATE4:
		case NRPNH_GATE5:
		case NRPNH_GATE6:
		case NRPNH_GATE7:
		case NRPNH_GATE8:
		case NRPNH_GATE9:
		case NRPNH_GATE10:
		case NRPNH_GATE11:
		case NRPNH_GATE12:
			result = gate_nrpn(param_hi-NRPNH_GATE1, param_lo, value_hi, value_lo);
			break;
		case NRPNH_CV1:
		case NRPNH_CV2:
		case NRPNH_CV3:
		case NRPNH_CV4:
			result = cv_nrpn(param_hi-NRPNH_CV1, param_lo, value_hi, value_lo);
			break;
	}
	if(result) {
		LED_2_PULSE(LED_PULSE_PARAM);						
	}
}

////////////////////////////////////////////////////////////
// MAIN
void main()
{ 		
	// osc control / 16MHz / internal
	OSCCON = 0b01111010;

	TRISA 	= TRIS_A;              	
    TRISC 	= TRIS_C;   	
	ANSELA 	= 0b00000000;
	ANSELC 	= 0b00000000;
	PORTA 	= 0b00000000;
	PORTC 	= 0b00000000;

	// enable interrupts	
	INTCONbits.GIE = 1; //GIE
	INTCONbits.PEIE = 1; //PEIE

	g_cv_dac_pending = 0;
	nrpn_hi = 0;
	nrpn_lo = 0;
	nrpn_value_hi = 0;

	unsigned int button_press = 0;

	// flash both LEDs at startup
	LED_1_PULSE(255);
	LED_2_PULSE(255);

	// initialise the various modules
	uart_init();
	i2c_init();	
	timer_init();	
	global_init();
	stack_init();
	gate_init();	
	cv_init(); 
	storage_read_patch();	
	
	// reset them
	all_reset();

	// App loop
	int bend;
	long tick_time = 0; // milliseconds between ticks x 256
	for(;;)
	{	
		// once per millisecond tick event
		if(ms_tick) {
			ms_tick = 0;
			
			// update the gates...
			gate_run();
			
			// update LED1
			if(g_led_1_timeout) {
				if(!--g_led_1_timeout) {
					P_LED1 = 0;
				}
			}
			
			// update LED2
			if(g_led_2_timeout) {
				if(!--g_led_2_timeout) {
					P_LED2 = 0;
				}
			}
			
			if(!P_SWITCH) {
				++button_press;
				if(button_press == SHORT_BUTTON_PRESS) {
					all_reset();
					LED_2_PULSE(100);				
				}
				else if(button_press == LONG_BUTTON_PRESS) {
					P_LED2 = 1;
					storage_write_patch();
					LED_2_PULSE(255);				
				}					
			}
			else {
				button_press = 0;
			}
		}
		
		// poll for incoming MIDI data
		byte msg = midi_in();		
		// MB-ALIGN: every output caused by this message is due at
		// (start of the first byte of its burst) + hold
		g_msg_hold = 0;
		if(msg && g_hold2) {
			unsigned int due = g_burst_t0[g_msg_burst] + g_hold2 - WIRE_BYTE2 - FIRE_COMP2;
			if((int)(due - now2()) > (int)g_hold2) {
				due = now2();		// stale stamp (time base wrapped): fire at once
			}
			g_msg_due = due;
			g_msg_hold = 1;
		}
		switch(msg & 0xF0) {
		// REALTIME MESSAGE
		case 0xF0:
			switch(msg) {
			case MIDI_SYNCH_TICK:
				if(!midi_ticks) {
					LED_2_PULSE(LED_PULSE_MIDI_BEAT);				
//					if(millis>0) {		
//						cv_midi_bpm(((long)256*60000)/millis);					
//						millis = 0;
//					}
				}
				if(++midi_ticks>=24) {
					midi_ticks = 0;
				}
				gate_midi_clock(msg);
				break;
			case MIDI_SYNCH_START:
				midi_ticks = 0;
				// fall thru
			case MIDI_SYNCH_CONTINUE:
			case MIDI_SYNCH_STOP:
				gate_midi_clock(msg);
				break;	
			}
			break;
				
		// MIDI NOTE OFF
		case 0x80:
			stack_midi_note(msg&0x0F, midi_params[0], 0);
			gate_midi_note(msg&0x0F, midi_params[0], 0);
			break;
		// MIDI NOTE ON
		case 0x90:
			stack_midi_note(msg&0x0F, midi_params[0], midi_params[1]);
			gate_midi_note(msg&0x0F, midi_params[0], midi_params[1]);
			break;
			
		// CONTINUOUS CONTROLLER
		case 0xB0: 
			switch(midi_params[0]) {
				case MIDI_CC_NRPN_HI:
					nrpn_hi = midi_params[1];
					nrpn_lo = 0;
					nrpn_value_hi = 0;
					break;
				case MIDI_CC_NRPN_LO:
					nrpn_lo = midi_params[1];
					nrpn_value_hi = 0;
					break;
				case MIDI_CC_DATA_HI:
					nrpn_value_hi = midi_params[1];
					break;
				case MIDI_CC_DATA_LO:
					nrpn(nrpn_hi, nrpn_lo, nrpn_value_hi, midi_params[1]);
					break;
				default:
					cv_midi_cc(msg&0x0F, midi_params[0], midi_params[1]);
					gate_midi_cc(msg&0x0F, midi_params[0], midi_params[1]);
					break;
			}
			break;

		// AFTERTOUCH
		case 0xD0: 
			cv_midi_touch(msg&0x0F, midi_params[0]);
			break;

		// PITCH BEND
		case 0xE0: 
			bend = (int)midi_params[1]<<7|(midi_params[0]&0x7F);	
			stack_midi_bend(msg&0x0F, bend);
			cv_midi_bend(msg&0x0F, bend);
			break;
		}
				
		// MB-ALIGN: held output path
		if(g_hold2) {
			if(g_sr_data_pending || g_sr_retrigs || g_cv_dac_pending || g_sync_sr_data_pending) {
				byte hold = !g_out_now && g_msg_hold && (int)(g_msg_due - now2()) > 0;
				if(hold && g_qn == NQ) {
					while(g_qn == NQ) {		// all slots busy (very dense MIDI): wait for one
					}
				}
				INTCONbits.GIE = 0;
				if(hold || g_qn) {
					volatile HELD *e;
					byte tail = (g_qh + g_qn - 1) & (NQ - 1);
					byte fresh = 0;
					if(!g_qn || (hold && g_q[tail].due != g_msg_due)) {
						tail = (g_qh + g_qn) & (NQ - 1);	// new held step
						e = &g_q[tail];
						e->due = hold ? g_msg_due : now2();
						e->retrig = 0;
						e->offre = 0;
						e->wait = 0;
						e->dac = 0;
						++g_qn;
						fresh = 1;
					}
					e = &g_q[tail];
					// the DAC is written before the fire (pre stage or wait), so the
					// note gates waiting for their CV can join the held word
					if(g_sync_sr_data_pending) {
						if((int)(now2() - (unsigned int)(e->due - DAC_LEAD2)) >= 0) {
							e->wait |= g_sync_sr_data;	// CV too late for the pre stage
						}
						g_sr_data |= g_sync_sr_data;
						g_sync_sr_data = 0;
						g_sync_sr_data_pending = 0;
					}
					g_out_now = 0;
					e->word = g_sr_data;
					e->retrig |= g_sr_retrigs;
					e->offre |= g_off_seen;
					g_off_seen = 0;
					if(g_cv_dac_pending) {
						for(byte i=0; i<CV_MAX; ++i) {
							e->cv[i] = l_dac[i];
						}
						e->dac = 1;
						g_cv_dac_pending = 0;
					}
					g_sr_data_pending = 0;
					g_sr_retrigs = 0;
					byte need_pre = e->dac || (e->offre & e->word);
					if(fresh) {
						e->st = need_pre ? 1 : 2;
						e->late = 0;
					}
					else if(need_pre && e->st == 2) {
						e->late = 1;				// pre stage done or skipped: do it before firing
					}
					PIE1bits.CCP1IE = 1;			// let the interrupt run the queue
					PIR1bits.CCP1IF = 1;
					INTCONbits.GIE = 1;
				}
				else {						// nothing held: output at once (stock behaviour,
					g_off_seen = 0;			// note gates still wait for their CV via the sync bits)
					g_out_now = 0;
					INTCONbits.GIE = 1;
					if(g_cv_dac_pending && !PIE1bits.SSP1IE) {
						cv_dac_prepare();
						i2c_send_async();
						g_cv_dac_pending = 0;
					}
					if(g_sr_retrigs) {
						sr_write(g_sr_retrigs);
						g_sr_retrigs = 0;
					}
					if(g_sr_data_pending) {
						g_sr_data_pending = 0;
						sr_write(0);
					}
				}
			}
			continue;
		}
		// check if there is any CV data to send out and no i2c transmit in progress
		if(!PIE1bits.SSP1IE && g_cv_dac_pending) {
			cv_dac_prepare(); 
			i2c_send_async();
			g_cv_dac_pending = 0; 
		}				
		// check for retrigs.. if so all retrig bits will be sent low
		if(g_sr_retrigs) {
			sr_write(g_sr_retrigs);
			g_sr_retrigs = 0;
		}
		// check if there is any shift register data pending		
		if(g_sr_data_pending) {
			g_sr_data_pending = 0;
			sr_write(0);
		}			
	}
}

//
// END
//