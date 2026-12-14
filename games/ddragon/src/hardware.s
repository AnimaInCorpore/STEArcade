init_hardware:
	move	#$2700,sr
	jsr bd_game_init

	movem.l	$ffff8240.w,d0-d7
	movem.l	d0-d7,old_palette

	move.b	$ffff8260.w,old_res
	move.b	$ffff820a.w,old_hz
	move.b	$ffff820f.w,old_linewid
	move.b	$ffff8265.w,old_fine

	move.b	$ffff8201.w,old_screen+1
	move.b	$ffff8203.w,old_screen+2
	move.b	$ffff820d.w,old_screen+3

	move.b	$fffffa07.w,old_fa07
	move.b	$fffffa09.w,old_fa09
	move.b	$fffffa13.w,old_fa13
	move.b	$fffffa15.w,old_fa15
	move.b	$fffffa17.w,old_fa17
	move.b	$fffffa19.w,old_fa19
	move.b	$fffffa1b.w,old_fa1b
	move.b	$fffffa1d.w,old_fa1d
	move.b	$fffffa1f.w,old_fa1f
	move.b	$fffffa21.w,old_fa21

	move.l	$68.w,old_hbl
	move.l	$70.w,old_vbl
	move.l	$118.w,old_acia
	move.l	$120.w,old_timer_b
	move.l	$134.w,old_timer_a

	clr.b	$fffffa07.w
	clr.b	$fffffa09.w
	clr.b	$fffffa13.w
	clr.b	$fffffa15.w
	bclr	#3,$fffffa17.w

	lea	$08.w,a0
	lea	old_exceptions,a1
	moveq	#9,d0
.save_vectors:
	move.l	(a0)+,(a1)+
	dbf	d0,.save_vectors
	lea	crash_stubs,a0		; exception vectors 2..11 -> crash dump
	lea	$08.w,a1
	moveq	#9,d0
.crash_vec:
	move.l	a0,(a1)+
	addq	#6,a0
	dbf	d0,.crash_vec

	move.l	#hbl,$68.w
	move.l	#vbl,$70.w
	move.l	#acia_isr,$118.w
	move.l	#timer_b,$120.w
	move.l	#timer_a,$134.w

	bset	#0,$fffffa07.w		; Timer B
	bset	#0,$fffffa13.w
	bset	#5,$fffffa07.w		; Timer A
	bset	#5,$fffffa13.w
	bset	#6,$fffffa09.w		; ACIA (keyboard, joysticks)
	bset	#6,$fffffa15.w

	ifnd SIM
.w1:	btst	#1,$fffffc00.w
	beq.s	.w1
	move.b	#$14,$fffffc02.w
.w2:	btst	#1,$fffffc00.w
	beq.s	.w2
	move.b	#$12,$fffffc02.w
	ikbd_interrogate		; (ikbd.s: what port 0 holds at the start)
	bsr	jagpad_init		; (the STE pads: absent on a plain ST)
	endc
	rts

restore_hardware:
	move	#$2700,sr
	jsr bd_game_restore
	bsr	snd_off
	lea	old_exceptions,a0
	lea	$08.w,a1
	moveq	#9,d0
.restore_vectors:
	move.l	(a0)+,(a1)+
	dbf	d0,.restore_vectors

	movem.l	old_palette,d0-d7
	movem.l	d0-d7,$ffff8240.w

	move.b	old_res,$ffff8260.w
	move.b	old_hz,$ffff820a.w
	move.b	old_linewid,$ffff820f.w
	move.b	old_fine,$ffff8265.w

	move.b	old_screen+1,$ffff8201.w
	move.b	old_screen+2,$ffff8203.w
	move.b	old_screen+3,$ffff820d.w

	move.b	old_fa07,$fffffa07.w
	move.b	old_fa09,$fffffa09.w
	move.b	old_fa13,$fffffa13.w
	move.b	old_fa15,$fffffa15.w
	move.b	old_fa17,$fffffa17.w
	move.b	old_fa1f,$fffffa1f.w
	move.b	old_fa19,$fffffa19.w
	move.b	old_fa1b,$fffffa1b.w
	move.b	old_fa1d,$fffffa1d.w
	move.b	old_fa21,$fffffa21.w

	move.l	old_hbl,$68.w
	move.l	old_vbl,$70.w
	move.l	old_acia,$118.w
	move.l	old_timer_b,$120.w
	move.l	old_timer_a,$134.w

	ifnd SIM
.w1:	btst	#1,$fffffc00.w
	beq.s	.w1
	move.b	#$08,$fffffc02.w
	endc

	move	#$2300,sr
	rts

quit:
	ifd DEBUG
	bsr	dbg_counters
	endc
	bsr	restore_hardware
	move.l	old_ssp,-(sp)
	move	#$20,-(sp)
	trap	#1
	addq	#6,sp
	clr	-(sp)
	trap	#1

acia_isr:
	addq	#1,cnt_acia
	movem.l	d0-d2/a0,-(sp)

.again:
	ikbd_byte

.not_esc:
	lea	key_table,a0

.find:
	move.b	(a0),d0
	beq	.again
	cmp.b	d0,d1
	beq	.found
	addq	#4,a0
	bra	.find

.found:
	tst.b	d2
	bmi	.release

	move.b	1(a0),d0
	or.b	d0,p1_kbd
	move.b	2(a0),d0
	or.b	d0,p2_kbd
	move.b	3(a0),d0
	or.b	d0,ex_kbd
	bsr	compose_inputs
	bra	.again

.release:
	move.b	1(a0),d0
	not.b	d0
	and.b	d0,p1_kbd
	move.b	2(a0),d0
	not.b	d0
	and.b	d0,p2_kbd
	move.b	3(a0),d0
	not.b	d0
	and.b	d0,ex_kbd
	bsr	compose_inputs
	bra	.again

.packet_byte:
	clr.b	ikbd_state
	cmp.b	#1,d0
	bne	.joy1
	move.b	d1,joy0_state
	bra	.joy_update

.joy1:
	move.b	d1,joy1_state

.joy_update:
	; joystick 1 (port 1) plays player 1, joystick 0 player 2: right 0, left 1, up 2, down 3, fire 4 (button 1)
	moveq	#0,d0
	move.b	joy1_state,d1
	btst	#3,d1			; right
	beq	.j1
	bset	#0,d0
.j1:	btst	#2,d1			; left
	beq	.j2
	bset	#1,d0
.j2:	btst	#1,d1			; down
	beq	.j3
	bset	#3,d0
.j3:	btst	#0,d1			; up
	beq	.j4
	bset	#2,d0
.j4:	tst.b	d1			; fire
	bpl	.j5
	bset	#4,d0
.j5:	move.b	d0,p1_joy
	moveq	#0,d0
	move.b	joy0_state,d1
	btst	#3,d1
	beq	.k1
	bset	#0,d0
.k1:	btst	#2,d1
	beq	.k2
	bset	#1,d0
.k2:	btst	#1,d1
	beq	.k3
	bset	#3,d0
.k3:	btst	#0,d1
	beq	.k4
	bset	#2,d0
.k4:	tst.b	d1
	bpl	.k5
	bset	#4,d0
.k5:	move.b	d0,p2_joy
	bsr	compose_inputs
	bra	.again

.done:
	movem.l	(sp)+,d0-d2/a0
	rte

; in_p1 / in_p2 / in_ex: active low; the coins (P2 bits 6-7) and service (EXTRA bit 0) stay in them as held keys: the
; VBL turns a press into the port's pending coin (port_coins)

compose_inputs:
	move.b	p1_kbd,d0
	or.b	p1_joy,d0
	not.b	d0
	move.b	d0,in_p1
	move.b	p2_kbd,d0
	or.b	p2_joy,d0
	not.b	d0
	move.b	d0,in_p2
	move.b	ex_kbd,d0
	not.b	d0
	move.b	d0,in_ex
	rts

; scancode, P1 bits (right 0, left 1, up 2, down 3, button 1 = 4 (punch), button 2 = 5 (kick), start 1 = 6, start 2 = 7),
; P2 bits (coin 1 = 6, coin 2 = 7), EXTRA bits (service 0, player 1's button 3 = 1 (jump))

key_table:
	dc.b	$4d,$01,$00,$00		; right
	dc.b	$4b,$02,$00,$00		; left
	dc.b	$48,$04,$00,$00		; up
	dc.b	$50,$08,$00,$00		; down
	dc.b	$39,$10,$00,$00		; space = punch
	dc.b	$2c,$10,$00,$00		; z = punch
	dc.b	$38,$20,$00,$00		; alternate = kick
	dc.b	$2d,$20,$00,$00		; x = kick
	dc.b	$1d,$00,$00,$02		; control = jump
	dc.b	$2e,$00,$00,$02		; c = jump
	dc.b	$02,$40,$00,$00		; 1 = start 1
	dc.b	$03,$80,$00,$00		; 2 = start 2
	dc.b	$06,$00,$40,$00		; 5 = coin 1
	dc.b	$07,$00,$80,$00		; 6 = coin 2
	dc.b	$0a,$00,$00,$01		; 9 = service
	dc.b	0,0,0,0
	even

crash_stubs:
	rept 10
	moveq	#REPTN+2,d0
	bra.w	crash_common
	endr

crash_common:
	move	#$2700,sr
	move	d0,crash_vector
	movem.l	d0-d7/a0-a6,crash_regs
	move.l	sp,crash_sp
	lea	crash_text,a0
	lea	crash_vector,a1
	moveq	#0,d1
	move	(a1),d1
	bsr	hex_word
	move.b	#' ',(a0)+
	lea	crash_sp,a1
	move.l	(a1),d1
	bsr	hex_long
	move.b	#' ',(a0)+
	lea	start(pc),a1		; the load address: map address = address - this
	move.l	a1,d1
	bsr	hex_long
	move.b	#13,(a0)+
	move.b	#10,(a0)+

	lea	crash_regs,a1
	moveq	#14,d2
.regs:
	move.l	(a1)+,d1
	bsr	hex_long
	move.b	#' ',(a0)+
	dbf	d2,.regs
	move.b	#13,(a0)+
	move.b	#10,(a0)+

	move.l	crash_sp,a1
	moveq	#15,d2
.stack:
	move	(a1)+,d1
	bsr	hex_word
	move.b	#' ',(a0)+
	dbf	d2,.stack
	move.b	#13,(a0)+
	move.b	#10,(a0)+
	lea	own_stack_top-4096,a1	; untouched stack longs from the bottom
	moveq	#0,d1
.untouched:
	cmp.l	#$A5A5A5A5,(a1)+
	bne.s	.touched
	addq.l	#1,d1
	cmp.w	#1024,d1
	blo.s	.untouched
.touched:
	bsr	hex_word
	move.b	#13,(a0)+
	move.b	#10,(a0)+

	lea	own_stack_top,sp
	move.l	a0,d7
	sub.l	#crash_text,d7

	clr	-(sp)			; Fcreate
	pea	crash_name
	move	#$3c,-(sp)
	trap	#1
	addq	#8,sp
	move	d0,d6

	pea	crash_text		; Fwrite
	move.l	d7,-(sp)
	move	d6,-(sp)
	move	#$40,-(sp)
	trap	#1
	lea	12(sp),sp

	move	d6,-(sp)		; Fclose
	move	#$3e,-(sp)
	trap	#1
	addq	#4,sp

	bsr	restore_hardware
	bsr	crash_notice
	clr	-(sp)
	trap	#1

hex_long:
	swap	d1
	bsr.s	hex_word
	swap	d1
hex_word:
	move	d1,-(sp)
	lsr	#8,d1
	bsr.s	hex_byte
	move	(sp)+,d1
hex_byte:
	move	d1,-(sp)
	lsr	#4,d1
	bsr.s	hex_digit
	move	(sp)+,d1
hex_digit:
	and	#15,d1
	move.b	hex_chars(pc,d1.w),(a0)+
	rts

hex_chars:
	dc.b	"0123456789ABCDEF"
crash_name:
	dc.b	"CRASH.TXT",0
	even

