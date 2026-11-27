; Bomb Jack's sound on the STE (included by bombjack.s): the sound board's Z80 driver (a Z80 and three AY-3-8910 at
; 1.5 MHz), translated (tools/sndgen.py -> build/bombjack/snd_code.s).  The driver keeps the three chips' registers as
; images in its RAM ($4360-$438F) and writes all of them every frame; the STE reads the images instead.  Their nine
; channels go to the YM2149's three each arcade frame (snd_ym: the loudest audible ones, kept on their YM channel while
; they last; Pooyan's method for nine channels), the periods scaled from the AYs' 1.5 MHz to the YM's 2 MHz.
;
; snd_frame (once an arcade frame, before the main CPU's NMI): the command the game wrote during the frame before
; (snd_latch, 0: none) into the latch byte ($6000), the driver's NMI handler ($0066, TOKEN as its return address; it
; returns into the wait at $0097), then the loop until it waits again (the hook snd_hook at $0097 with the NMI's bit
; clear), the latch cleared (the driver's read clears it), then snd_ym.  tools/sound.py STEBoard is the same in Python
; (tools/sound_test.py compares).
;
; The driver's registers between runs: snd_regs (d0-d4, d6, a2, a5: z80x.FAST's map); a6 = snd_g + $8000 (its 64 KB,
; signed offsets), a4 = snd_dispatch_sw.  The main program's registers are saved around a run.

SND_TOKEN = $FE7F			; $7FFE on the Z80 stack, byte swapped (sound.py TOKEN)
SND_WAIT_SW = $9700			; $0097 (sound.py WAIT), byte swapped
G_SND = snd_g+$8000

	section text,code

snd_init:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	snd_prev,a0		; (no images seen: the first frame mixes)
	moveq	#11,d0
.pv:	move.l	#-1,(a0)+
	dbf	d0,.pv
	lea	snd_ym_cache,a0
	moveq	#16-1,d0
.y:	move.b	#$FF,(a0)+
	dbf	d0,.y
	move.l	#-1,snd_ymch		; (no AY channel on the YM's three: -1 bytes)
	lea	snd_regs,a0
	moveq	#8-1,d0
.r:	clr.l	(a0)+
	dbf	d0,.r
	move.l	#G_SND-1,snd_regs+28	; (a5: SP = $FFFF; the driver sets it)
	bsr	snd_ptab_init
	move.l	#X0000,snd_entry
	bsr	snd_run			; the boot: to the wait
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; snd_run: the driver from snd_entry until it waits for the NMI (snd_hook with the NMI's bit clear)
snd_run:
	move.l	sp,snd_sp0
	movem.l	snd_regs,d0-d4/d6/a2/a5
	lea	G_SND,a6
	lea	snd_dispatch_sw,a4
	move.l	snd_entry,a0
	jmp	(a0)
snd_hook:				; (d7 = the pc: only the wait is a hook)
	btst	#0,G_SND+$4390		; the NMI's bit set: on (the wait ends)
	beq.s	snd_back
	rts
snd_back:
	movem.l	d0-d4/d6/a2/a5,snd_regs
	move.l	snd_sp0,sp
	rts
snd_token_ret:				; the NMI handler returned: on at the wait it interrupted
	addq.l	#2,a5
	jmp	X0097

; The natives (tools/sndgen.py NATIVES), each ending with the Z80 ret.  d1 BC (C in the high byte), d2 DE, d3 HL.
snd_n04e6:				; 16 registers of a chip written: B = 0, A = the last image byte, HL + 16
	move.b	15(a6,d3.w),d0
	add.w	#16,d3
	clr.b	d1
	bra.s	snd_ret
snd_n03f8:				; HL = HL / DE, DE = HL mod DE (unsigned); by 0: HL = $FFFF, DE = HL
	moveq	#0,d7
	move.w	d3,d7
	tst.w	d2
	beq.s	.z
	divu	d2,d7
	move.w	d7,d3
	swap	d7
	move.w	d7,d2
	bra.s	snd_ret
.z:	move.w	d3,d2
	move.w	#$FFFF,d3
snd_ret:				; the Z80 ret
	moveq	#0,d7
	move.w	(a5)+,d7
	lsl.l	#2,d7
	move.l	0(a4,d7.l),a3
	jmp	(a3)

snd_badpc:
	move	#$2700,sr
	ifd SIM
.l:	bra.s	.l
	endc
	moveq	#97,d0
	bra	crash_common

; snd_frame: an arcade frame of the sound board.  Keeps all registers.
snd_frame:
	movem.l	d0-d7/a0-a6,-(sp)
	move.b	snd_latch,G_SND+$6000
	move.l	snd_regs+28,a5		; the NMI: the wait and TOKEN pushed
	move.w	#SND_WAIT_SW,-(a5)
	move.w	#SND_TOKEN,-(a5)
	move.l	a5,snd_regs+28
	move.l	#X0066,snd_entry
	bsr	snd_run
	clr.b	G_SND+$6000
	bsr	snd_ym
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; snd_ym: the YM's registers from the three chips' images (tools/sound.py YM): each channel's score (its volume, 15
; for the envelope; silent: volume 0 or neither tone nor noise on), the three best (ties: the lower number), a YM
; channel holding a chosen one keeps it, the others take the rest in order; periods x 2000000 / 1500000 (snd_ptab);
; the noise and envelope of the first chosen channel's chip that uses them; only the changed registers written (the
; shape every frame while an envelope is chosen: the driver writes it every frame).  The three best in one pass: a
; channel's key (score + 1) * 16 + 15 - channel (0: silent) goes into d2 > d3 > d4.

SND_KEY	macro				; \1 the channel, \2 its chip's offset, \3 its voice
	moveq	#0,d0
	move.b	8+\2+\3(a0),d1
	and.b	#$1F,d1
	beq.s	.n\@
	btst	#\3,7+\2(a0)
	beq.s	.on\@
	btst	#\3+3,7+\2(a0)
	bne.s	.n\@
.on\@:	moveq	#16,d0
	btst	#4,d1
	bne.s	.k\@
	move.b	d1,d0
	addq.w	#1,d0
.k\@:	lsl.w	#4,d0
	add.w	#15-\1,d0
	cmp.w	d4,d0
	bls.s	.n\@
	cmp.w	d3,d0
	bhi.s	.g2\@
	move.w	d0,d4
	bra.s	.n\@
.g2\@:	move.w	d3,d4
	cmp.w	d2,d0
	bhi.s	.g1\@
	move.w	d0,d3
	bra.s	.n\@
.g1\@:	move.w	d2,d3
	move.w	d0,d2
.n\@:
	endm

SND_PICK macro				; \1 a key register -> d0.b its channel (-1: none)
	moveq	#-1,d0
	tst.w	\1
	beq.s	.p\@
	moveq	#15,d1
	and.w	\1,d1
	moveq	#15,d0
	sub.w	d1,d0
.p\@:
	endm

SND_YMW	macro				; \1 a YM register: written if it changed
	move.b	\1(a2),d1
	cmp.b	\1(a1),d1
	beq.s	.s\@
	move.b	d1,\1(a1)
	ifnd SIM
	move.b	#\1,$ffff8800.w
	move.b	d1,$ffff8802.w
	endc
	addq.w	#1,snd_ym_writes
.s\@:
	endm

snd_ym:
	lea	G_SND+$4360,a0		; (the images as the last call saw them and no envelope chosen: nothing changes)
	tst.b	snd_envon
	bne.s	.diff
	lea	snd_prev,a1
	moveq	#11,d0
.cmp:	cmpm.l	(a0)+,(a1)+
	dbne	d0,.cmp
	bne.s	.diff
	rts
.diff:	lea	G_SND+$4360,a0
	lea	snd_prev,a1
	moveq	#11,d0
.cpy:	move.l	(a0)+,(a1)+
	dbf	d0,.cpy
	lea	G_SND+$4360,a0
	moveq	#0,d2
	moveq	#0,d3
	moveq	#0,d4
	SND_KEY	0,0,0
	SND_KEY	1,0,1
	SND_KEY	2,0,2
	SND_KEY	3,16,0
	SND_KEY	4,16,1
	SND_KEY	5,16,2
	SND_KEY	6,32,0
	SND_KEY	7,32,1
	SND_KEY	8,32,2
	; the YM channels: one that holds a chosen channel keeps it; the others take the remaining ones in order
	lea	snd_pick,a2
	SND_PICK d2
	move.b	d0,(a2)
	SND_PICK d3
	move.b	d0,1(a2)
	SND_PICK d4
	move.b	d0,2(a2)
	lea	snd_ymch,a3
	moveq	#-1,d5			; the new choice: bytes 0-2 (-1 none)
	moveq	#2,d6
.keep:	move.b	(a2,d6.w),d0
	bmi.s	.kn
	cmp.b	(a3),d0
	bne.s	.k1
	move.b	d0,d5			; (byte 3 of d5: YM channel 0)
	bra.s	.kp
.k1:	cmp.b	1(a3),d0
	bne.s	.k2
	ror.l	#8,d5
	move.b	d0,d5
	rol.l	#8,d5
	bra.s	.kp
.k2:	cmp.b	2(a3),d0
	bne.s	.kn
	swap	d5
	move.b	d0,d5
	swap	d5
.kp:	st	(a2,d6.w)		; (placed)
.kn:	dbf	d6,.keep
	move.l	d5,snd_newch		; (bytes: YM channel 2, 1, 0, - from the top: stored reversed below)
	moveq	#0,d6
.fill:	move.b	(a2,d6.w),d0
	bmi.s	.fn
	lea	snd_newch+4,a4
.ff:	tst.b	-(a4)
	bpl.s	.ff
	move.b	d0,(a4)
.fn:	addq.w	#1,d6
	cmp.w	#3,d6
	blo.s	.fill
	lea	snd_newch,a4		; snd_ymch: channel k = newch byte 3-k
	move.b	3(a4),(a3)
	move.b	2(a4),1(a3)
	move.b	1(a4),2(a3)
	; the YM's registers into snd_ym_new
	lea	snd_ym_new,a2
	clr.l	(a2)
	clr.l	4(a2)
	clr.l	8(a2)
	clr.l	12(a2)
	lea	snd_ptab,a4
	moveq	#$3F,d7			; the mixer: all off
	moveq	#-1,d4			; the chip whose noise is used (-1 none: its offset)
	moveq	#-1,d5			; the chip whose envelope
	moveq	#0,d6			; the YM channel
.ych:	move.b	(a3,d6.w),d0
	bmi	.yn
	ext.w	d0
	add.w	d0,d0
	lea	snd_cv,a1
	move.b	(a1,d0.w),d3		; the chip's offset
	ext.w	d3
	move.b	1(a1,d0.w),d0		; the voice
	ext.w	d0
	lea	(a0,d3.w),a1		; the chip's registers
	move.w	d0,d1
	add.w	d1,d1
	move.b	1(a1,d1.w),d2		; the period (12 bits), scaled through snd_ptab
	lsl.w	#8,d2
	move.b	(a1,d1.w),d2
	and.w	#$0FFF,d2
	add.w	d2,d2
	move.w	(a4,d2.w),d2
	move.w	d6,d1
	add.w	d1,d1
	move.b	d2,(a2,d1.w)
	lsr.w	#8,d2
	move.b	d2,1(a2,d1.w)
	move.b	8(a1,d0.w),d1		; volume
	and.b	#$1F,d1
	move.b	d1,8(a2,d6.w)
	btst	#4,d1
	beq.s	.ne
	tst.w	d5
	bpl.s	.ne
	move.w	d3,d5
.ne:	move.b	7(a1),d1		; tone / noise enables (0 = on)
	btst	d0,d1
	bne.s	.nt
	bclr	d6,d7
.nt:	addq.w	#3,d0
	btst	d0,d1
	bne.s	.yn
	addq.w	#3,d6
	bclr	d6,d7
	subq.w	#3,d6
	tst.w	d4
	bpl.s	.yn
	move.w	d3,d4
.yn:	addq.w	#1,d6
	cmp.w	#3,d6
	blo	.ych
	or.b	#$C0,d7			; (bits 6 / 7: the STE's ports A and B stay outputs)
	move.b	d7,7(a2)
	tst.w	d4			; noise period
	bmi.s	.nn
	moveq	#0,d2
	move.b	6(a0,d4.w),d2
	and.w	#$1F,d2
	add.w	d2,d2
	move.w	(a4,d2.w),d2
	cmp.w	#31,d2
	bls.s	.n1
	moveq	#31,d2
.n1:	move.b	d2,6(a2)
.nn:	tst.w	d5			; envelope period and shape
	bmi.s	.ne2
	moveq	#0,d2
	move.b	12(a0,d5.w),d2
	lsl.w	#8,d2
	move.b	11(a0,d5.w),d2
	bsr	snd_scale
	cmp.l	#$FFFF,d2
	bls.s	.e1
	move.w	#$FFFF,d2
.e1:	move.b	d2,11(a2)
	lsr.w	#8,d2
	move.b	d2,12(a2)
	moveq	#15,d2
	and.b	13(a0,d5.w),d2
	move.b	d2,13(a2)
.ne2:	tst.w	d5
	smi	snd_envon
	not.b	snd_envon		; (an envelope chosen: compare nothing next time)
	; write the registers that changed; the shape every frame while an envelope is chosen
	lea	snd_ym_cache,a1
	SND_YMW	0
	SND_YMW	1
	SND_YMW	2
	SND_YMW	3
	SND_YMW	4
	SND_YMW	5
	SND_YMW	6
	SND_YMW	7
	SND_YMW	8
	SND_YMW	9
	SND_YMW	10
	SND_YMW	11
	SND_YMW	12
	tst.w	d5
	bmi.s	.yout
	move.b	13(a2),d1
	move.b	d1,13(a1)
	ifnd SIM
	move.b	#13,$ffff8800.w
	move.b	d1,$ffff8802.w
	endc
	addq.w	#1,snd_ym_writes
.yout:	rts

; snd_ptab_init: snd_ptab[p] = min(snd_scale(p), $0FFF) for the 4096 tone periods
snd_ptab_init:
	lea	snd_ptab,a0
	moveq	#0,d0
.l:	move.w	d0,d2
	bsr	snd_scale
	cmp.l	#$0FFF,d2
	bls.s	.s
	move.w	#$0FFF,d2
.s:	move.w	d2,(a0)+
	addq.w	#1,d0
	cmp.w	#$1000,d0
	blo.s	.l
	rts

snd_scale:				; d2.w = an AY period -> d2.l the YM's (x 2000000 / 1500000: p + p * 21845 / 65536)
	move.l	d3,-(sp)
	and.l	#$FFFF,d2
	move.l	d2,d3
	mulu	#21845,d3
	swap	d3
	and.l	#$FFFF,d3
	add.l	d3,d2
	move.l	(sp)+,d3
	rts

	include	"snd_code.s"

	section data,data
snd_cv:		dc.b	0,0,0,1,0,2,16,0,16,1,16,2,32,0,32,1,32,2	; channel 0-8 -> its chip's offset in the images, its voice
	even
; The sound Z80's 64 KB (a6 = its address 0, signed offsets): $8000-$FFFF first (unused: the board masks A15), then
; the ROM at $0000-$1FFF, the rest ($2000-$7FFF: the RAM at $4000-$47FF, the latch at $6000) zero.
	cnop	0,4
snd_g:		dcb.b	$8000,0
	incbin	"snd.rom"
	dcb.b	$6000,0

	section bss,bss
	even
snd_regs:	ds.l	8		; d0-d4, d6, a2, a5 between runs
snd_ptab:	ds.w	4096		; an AY tone period -> the YM's (snd_ptab_init)
snd_entry:	ds.l	1
snd_sp0:	ds.l	1
snd_ymch:	ds.l	1		; the AY channel on each YM channel (-1 none), 4th byte unused
snd_newch:	ds.l	1		; (snd_ym: the new choice, YM channel k in byte 3-k)
snd_ym_writes:	ds.w	1
snd_pick:	ds.b	4
snd_ym_new:	ds.b	16
snd_ym_cache:	ds.b	16
snd_envon:	ds.b	1		; an envelope was chosen last frame
	even
snd_prev:	ds.l	12		; the chips' images snd_ym saw last
