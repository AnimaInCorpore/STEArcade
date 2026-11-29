; Galaxian's sound on the STE (included by galaxian.s): the discrete sound board's model on the YM2149, as
; tools/sound.py's Sound does it (its tables: build/galaxian/gal_snd.s).  snd_frame, once an arcade frame before its NMI,
; reads the latch the program stored ($6800-$6807 bit 0: FS1-FS3, HIT, -, FIRE, VOL1, VOL2), the LFO's DAC
; ($6004-$6007 bit 0) and the pitch ($7800) and sets the YM: channel A the pitch's tone (or the background's), B the
; fire sweep, C the hit's noise.  Only the registers that changed are written.

LATCH_Z = G_Z80+$6800
LFO_Z = G_Z80+$6004
PITCH_Z = G_Z80+$7800

	section text,code

snd_init:
	movem.l	d0-d1/a0,-(sp)
	move.b	#255,gs_fire_t
	clr.b	gs_fire_prev
	clr.b	gs_vb
	clr.b	gs_vc
	lea	gs_cache,a0
	moveq	#11-1,d0
.c:	st	(a0)+			; (every register written the first time)
	dbf	d0,.c
	movem.l	(sp)+,d0-d1/a0
	rts

; snd_frame: the model's frame (sound.py Sound.frame) into gs_regs, the changed ones to the YM
snd_frame:
	movem.l	d0-d7/a0-a2,-(sp)
	lea	LATCH_Z,a0		; the latch as a byte: bit k = $6800 + k
	moveq	#0,d1
	moveq	#7,d0
.l:	move.b	(a0,d0.w),d2
	lsr.b	#1,d2
	addx.b	d1,d1
	dbf	d0,.l
	lea	LFO_Z,a0		; the DAC: bit k = $6004 + k
	moveq	#0,d2
	moveq	#3,d0
.f:	move.b	(a0,d0.w),d3
	lsr.b	#1,d3
	addx.b	d2,d2
	dbf	d0,.f
	moveq	#0,d3
	move.b	PITCH_Z,d3
	lea	gs_regs,a1
	; channel A: the pitch's tone (QD with VOL2, else QC), or the background
	moveq	#0,d4			; the period
	moveq	#0,d5			; the volume
	cmp.b	#255,d3
	beq.s	.bg
	add.w	d3,d3
	lea	gs_pt_c,a0
	btst	#7,d1
	beq.s	.qc
	lea	gs_pt_d,a0
.qc:	move.w	(a0,d3.w),d4
	moveq	#11,d5
	btst	#6,d1
	beq.s	.v1
	addq.b	#2,d5
.v1:	btst	#7,d1
	beq.s	.a
	addq.b	#2,d5
	bra.s	.a
.bg:	moveq	#7,d0
	and.b	d1,d0			; FS1-FS3
	beq.s	.a
	lsl.w	#4,d0
	add.w	d2,d0
	add.w	d0,d0
	lea	gs_bg_tp,a0
	move.w	(a0,d0.w),d4
	moveq	#9,d5
.a:	move.b	d4,(a1)
	lsr.w	#8,d4
	move.b	d4,1(a1)
	move.b	d5,8(a1)
	move.b	#$3F,d7			; the mixer: all off
	tst.b	d5
	beq.s	.b
	bclr	#0,d7
	; channel B: the fire sweep from FIRE's rising edge
.b:	moveq	#1,d0
	and.b	d1,d0
	lsr.b	#5,d1			; (FIRE in bit 0 now; HIT in bit... see below)
	moveq	#1,d6
	and.b	d1,d6			; FIRE
	tst.b	d6
	beq.s	.b1
	tst.b	gs_fire_prev
	bne.s	.b1
	clr.b	gs_fire_t
.b1:	move.b	d6,gs_fire_prev
	moveq	#0,d0
	move.b	gs_fire_t,d0
	cmp.b	#255,d0
	beq.s	.b3
	lea	gs_fire_vol,a0
	move.b	(a0,d0.w),d5
	tst.b	d6
	bne.s	.b2
	move.b	gs_vb,d5
	subq.b	#3,d5
	bcc.s	.b2
	moveq	#0,d5
.b2:	move.b	d5,gs_vb
	add.w	d0,d0
	lea	gs_fire_tp,a0
	move.w	(a0,d0.w),d4
	lsr.w	#1,d0
	addq.b	#1,d0
	cmp.b	#16,d0
	bne.s	.b4
	st	d0
.b4:	move.b	d0,gs_fire_t
	bra.s	.b5
.b3:	move.b	gs_vb,d5
	subq.b	#3,d5
	bcc.s	.b6
	moveq	#0,d5
.b6:	move.b	d5,gs_vb
	move.w	gs_fire_tp+30,d4
.b5:	move.b	d4,2(a1)
	lsr.w	#8,d4
	move.b	d4,3(a1)
	move.b	gs_vb,9(a1)
	tst.b	gs_vb
	beq.s	.c
	bclr	#1,d7
	; channel C: the hit's noise
.c:	move.b	LATCH_Z+3,d0		; HIT
	and.b	#1,d0
	beq.s	.c1
	moveq	#14,d5
	bra.s	.c2
.c1:	move.b	gs_vc,d5
	subq.b	#2,d5
	bcc.s	.c2
	moveq	#0,d5
.c2:	move.b	d5,gs_vc
	move.b	d5,10(a1)
	tst.b	d5
	beq.s	.m
	bclr	#5,d7
.m:	clr.b	4(a1)
	clr.b	5(a1)
	move.b	#16,6(a1)
	or.b	#$C0,d7			; (bits 6 / 7: the STE's ports A and B stay outputs)
	move.b	d7,7(a1)
	ifnd SIM
	lea	gs_cache,a2		; the changed registers to the YM
	moveq	#0,d0
.w:	move.b	(a1,d0.w),d1
	cmp.b	(a2,d0.w),d1
	beq.s	.wn
	move.b	d1,(a2,d0.w)
	move	sr,-(sp)
	or	#$0700,sr
	move.b	d0,$ffff8800.w
	cmp.b	#7,d0
	bne.s	.wr
	move.b	$ffff8800.w,d2		; (the mixer: the ports' direction bits as the system has them)
	and.b	#$C0,d2
	and.b	#$3F,d1
	or.b	d2,d1
.wr:	move.b	d1,$ffff8802.w
	move	(sp)+,sr
.wn:	addq.w	#1,d0
	cmp.w	#11,d0
	bne.s	.w
	endc
	movem.l	(sp)+,d0-d7/a0-a2
	rts

	section data,data
	include	"gal_snd.s"

	section bss,bss
gs_regs:	ds.b	11			; the YM's registers 0-10 of this frame (sound.py Sound.frame)
gs_cache:	ds.b	11			; as written
gs_fire_t:	ds.b	1			; frames since FIRE rose (255: no sweep)
gs_fire_prev:	ds.b	1
gs_vb:		ds.b	1			; channel B's volume
gs_vc:		ds.b	1			; channel C's volume
	even
	section text,code
