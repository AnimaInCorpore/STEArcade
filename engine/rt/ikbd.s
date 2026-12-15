; The IKBD byte stream for the ports' ACIA handlers: one byte per pass of the handler's loop, framed into keys and
; joystick packets.
;
; The keyboard sends key bytes ($01-$72 pressed, +$80 released) and packets: a header ($F6-$FF) and its data bytes
; (joystick $FE / $FF: 1, $FD: 2, relative mouse $F8-$FB: 2, time of day $FC: 6, absolute mouse $F7: 5, status $F6:
; 7).  A data byte read as a key is a key: the joystick's "up" byte ($01) is Esc, "down" ($02) is the key 1.  So:
;
; - every packet is framed by its length (the ports only ask for joystick packets, but any other is skipped whole);
; - an overrun (the ACIA's OVRN after a read: the byte after it was lost) drops the packet being read, and the next
;   byte too when it could be a joystick packet's data byte (bits 4-6 clear) whose header was the lost byte;
; - Esc quits only on its release directly after its press (no byte between): one stray $01 or $81 never quits.
;
; Joystick port 0 is the mouse port.  The ports turn the mouse off ($12) to read a second joystick there, and then a
; mouse still plugged in is read as a joystick: its quadrature lines rest in some phase, so a direction (a tester's
; report, 2026-12-14: left, from the start, in every game) is held for good, and the games OR it into the player's
; input.  Port 0's data is therefore filtered before the port sees it (joystick 1 is not):
;
; - what port 0 holds as the program starts (the reply of the interrogation, $16, which ikbd_interrogate sends after
;   the other commands: $FD, joystick 0, joystick 1) is ignored until it has been released: a direction or fire held
;   since the start is a mouse at rest (or a pressed button), not a move.  A reply the handler reads (a late one) is
;   delivered to the port as a joystick 0 packet, released (all it holds is ignored): it undoes a packet of the same
;   state that came before it;
; - opposite directions at once (up + down, left + right) are never a joystick's: a mouse in motion passes through
;   them.  Port 0 is a mouse from then on and reads as released (fire too).
;
; Diagnostics log what the ports send, not what the filter leaves: .packet_byte also gets the byte as received (d2),
; and ikbd_reply keeps the reply's two bytes as received (what both ports held at the start; ikbd_interrogate drops
; any packet before the reply).
;
; Usage, in the port's ACIA handler (registers d0-d2 free):
;
;   .again:
;	ikbd_byte		; to .done when the ACIA has no byte; joystick data: to .packet_byte (d0.b = 1:
;				; joystick 0, 2: joystick 1; d1 = data, port 0's filtered; d2.b = the byte as
;				; received); a key: falls through (d1 = scancode without the release bit, d2 = the
;				; byte); everything else: back to .again
;   (the port's key handling, then bra .again)
;
; and in the port's IKBD setup, after its commands ($14 joystick events, $12 mouse off): ikbd_interrogate (it reads
; the reply itself; the handler's part of the reply is a fallback).
;
; The port defines KEY_ESC ($01) and quit_flag, and places ikbd_vars in its bss.

IKBD_SKIP = $80				; ikbd_state: $80 + n = n more data bytes of a packet to skip

ikbd_byte macro
	move.b	$fffffc00.w,d0
	btst	#0,d0
	beq	.done

	moveq	#0,d1
	move.b	$fffffc02.w,d1
	btst	#5,$fffffc00.w		; overrun: the byte after this one was lost
	beq.s	.in_sync\@
	st	ikbd_lost		; (this one is still good; the next one tells where the stream is)
	bra.s	.read\@

.in_sync\@:
	tst.b	ikbd_lost
	beq.s	.read\@
	sf	ikbd_lost
	clr.b	ikbd_state		; the packet being read lost a byte, or the lost byte was a header
	sf	ikbd_esc
	cmp.b	#$f6,d1
	bhs.s	.read\@			; a header: in sync again
	move.b	d1,d0
	and.b	#$70,d0
	beq	.again			; maybe a joystick packet's data byte: dropped

.read\@:
	move.b	ikbd_state,d0
	beq.s	.first\@
	bmi.s	.skipped\@
	move.b	d1,d2			; (the byte as received)
	cmp.b	#3,d0
	bhs	.fd\@			; 3 / 4: the interrogation reply's joystick 0 / 1 byte
	cmp.b	#1,d0
	bne	.packet_byte		; 2: joystick 1's data byte (the port clears ikbd_state)
	bsr	.filter\@		; 1: joystick 0's, filtered
	moveq	#1,d0
	bra	.packet_byte

.skipped\@:
	subq.b	#1,d0			; a byte of a skipped packet
	cmp.b	#IKBD_SKIP,d0
	bne.s	.skip\@
	moveq	#0,d0
.skip\@:
	move.b	d0,ikbd_state
	bra	.again

.first\@:
	cmp.b	#$f6,d1
	blo	.key\@
	move.w	d1,d0
	sub.w	#$f6,d0
	move.b	.lengths\@(pc,d0.w),ikbd_state
	sf	ikbd_esc
	bra	.again

.lengths\@:
	dc.b	IKBD_SKIP+7,IKBD_SKIP+5,IKBD_SKIP+2,IKBD_SKIP+2,IKBD_SKIP+2,IKBD_SKIP+2,IKBD_SKIP+6,3
	dc.b	1,2			; $FD: the interrogation reply (3, 4); $FE / $FF: joystick 0 / 1

	; The interrogation's reply: joystick 0's byte is what port 0 held at the start (ignored until released), joystick
	; 1's byte completes the record and delivers joystick 0 as a packet: released, since all it holds is ignored.
.fd\@:	cmp.b	#4,d0
	beq.s	.fd1\@
	move.b	d1,ikbd_reply
	and.b	#$8f,d1
	move.b	d1,ikbd_hold
	bsr	.filter\@		; (a mouse: ikbd_mouse)
	move.b	#4,ikbd_state
	bra	.again
.fd1\@:	move.b	d1,ikbd_reply+1
	move.b	ikbd_reply,d2		; (joystick 0's byte as received)
	moveq	#0,d1
	moveq	#1,d0
	bra	.packet_byte		; (the port clears ikbd_state)

	; The filter for port 0's state (d1.b; d0 free): the unused bits go, a mouse reads as released, and what has been
	; held since the start is ignored until it is released (ikbd_hold keeps only the bits still held).
.filter\@:
	and.b	#$8f,d1
	tst.b	ikbd_mouse
	bne.s	.mouse\@
	move.b	d1,d0
	and.b	#$03,d0
	cmp.b	#$03,d0			; up + down
	beq.s	.is_mouse\@
	move.b	d1,d0
	and.b	#$0c,d0
	cmp.b	#$0c,d0			; left + right
	bne.s	.gate\@
.is_mouse\@:
	st	ikbd_mouse
.mouse\@:
	moveq	#0,d1
	rts
.gate\@:
	and.b	d1,ikbd_hold
	move.b	ikbd_hold,d0
	not.b	d0
	and.b	d0,d1
	rts

.key\@:
	move.b	d1,d2
	and.b	#$7f,d1
	cmp.b	#KEY_ESC,d1
	beq.s	.esc\@
	sf	ikbd_esc
	bra.s	.out\@

.esc\@:
	tst.b	d2
	bmi.s	.esc_up\@
	st	ikbd_esc		; pressed: quits on its release, if nothing comes between
	bra	.again
.esc_up\@:
	tst.b	ikbd_esc
	beq	.again
	st	quit_flag
	bra	.again

.out\@:
	endm

ikbd_vars macro
ikbd_state:	ds.b	1		; 0: a key or a header next; 1 / 2: joystick 0 / 1 data; 3 / 4: the interrogation
					; reply's joystick 0 / 1 byte; IKBD_SKIP + n
ikbd_lost:	ds.b	1		; an overrun: the next byte decides
ikbd_esc:	ds.b	1		; the last byte was Esc pressed
ikbd_hold:	ds.b	1		; port 0: the bits held since the start, still held (ignored)
ikbd_mouse:	ds.b	1		; port 0 showed opposite directions: a mouse, read as released
ikbd_reply:	ds.b	2		; the interrogation's reply as received: joystick 0's byte, joystick 1's (for
					; diagnostics: what the ports held at the start)
	endm

; ikbd_interrogate: in the port's IKBD setup, after its commands ($14 joystick events, $12 mouse off): asks the
; keyboard for the state of both joysticks ($16) and reads the reply here ($FD, joystick 0, joystick 1), with the ACIA's
; interrupt masked: the port's setup goes on for many frames before its handler can run (Hatari: 20), and the ACIA holds
; one byte, so a reply left to the handler is cut to its header.  Anything before the reply (a startup packet, a key)
; is dropped.  Joystick 0's byte is what port 0 holds at the start: ikbd_hold (ignored until released), and ikbd_mouse
; when it shows opposite directions; both bytes as received: ikbd_reply.  No reply within about 0.3 s (8 MHz): the
; handler takes it if it comes.
ikbd_interrogate macro
	movem.l	d0-d2,-(sp)
	move.b	$fffffa15.w,-(sp)
	bclr	#6,$fffffa15.w
.wi\@:	btst	#1,$fffffc00.w
	beq.s	.wi\@
	move.b	#$16,$fffffc02.w
	moveq	#0,d1			; 0: the $FD, 1: joystick 0's byte, 2: joystick 1's
.next\@:
	move.w	#$ffff,d2
.rx\@:	btst	#0,$fffffc00.w
	bne.s	.got\@
	dbf	d2,.rx\@
	bra.s	.out\@
.got\@:	move.b	$fffffc02.w,d0
	tst.b	d1
	bne.s	.data\@
	cmp.b	#$fd,d0
	bne.s	.next\@
	moveq	#1,d1
	bra.s	.next\@
.data\@:	cmp.b	#1,d1
	bne.s	.joy1\@
	move.b	d0,ikbd_reply
	and.b	#$8f,d0
	move.b	d0,ikbd_hold
	move.b	d0,d2
	and.b	#$03,d2
	cmp.b	#$03,d2
	beq.s	.mouse\@
	move.b	d0,d2
	and.b	#$0c,d2
	cmp.b	#$0c,d2
	bne.s	.more\@
.mouse\@:
	st	ikbd_mouse
.more\@:
	moveq	#2,d1
	bra.s	.next\@
.joy1\@:	move.b	d0,ikbd_reply+1
.out\@:
	move.b	(sp)+,$fffffa15.w
	movem.l	(sp)+,d0-d2
	endm
