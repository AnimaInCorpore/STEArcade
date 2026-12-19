; Pengo (Sega, 1982) for the Atari STE: the Z80 program translated with its time (tools/gen.py -> build/pengo/
; code_main.s: the cycle budget), the turned picture drawn by Pac-Man's renderer (games/pacman/src/render.s, Pengo's
; board: the banks, its lines), the WSG by Pac-Man's player (games/pacman/src/wsg.s).
;
; The schedule (machine.PengoPort): Pengo's play runs free, paced by delay loops, and the frame interrupt (IM 1, $0038)
; comes between any two instructions.  The translation charges each block's Z80 cycles to the budget and calls cyc_poll
; when it went negative: an arcade frame ends there (pm_frame: the picture when due, the wait for the STE's frame, the
; sound), the IRQ is pending when latch bit 0 ($9040) is set and taken when IFF1 (pm_iff) allows: the handler runs as a
; subroutine (a token on the Z80 stack, CYC_TOKEN, returns into cyc_poll through the dispatch table).  The handler
; restarts the foreground at $0490 / $1003 / $01C7 (SP set anew, reti): hooks there reset the 68000 stack.

	ifnd MAX_PENDING
MAX_PENDING = 3				; arcade frames that may be waiting (the game catches up after a slow picture)
	endc
	ifnd MAX_SKIP
MAX_SKIP = 3				; arcade frames in a row that are not drawn while the game is behind
	endc
	ifnd FRAMES
FRAMES = 0
	endc

KEY_ESC = $01

; Border removal (engine/rt/borders.s, Pac-Man's timing): Hatari shows 274 lines from the video base, one palette at a
; time (the bank of the picture shown: render.s vbl_video).
	ifnd TA_DATA
TA_DATA = 98
	endc
	ifnd TA_NOPS
TA_NOPS = 84
	endc
BD_PALETTE = 0
	include	"game_borders.s"

; the pads (engine/rt/jagpad.s): IN0 and IN1 bits (bytes 0-1 of each long; active high there).  Either pad moves Pengo
; (upright: the players take turns); A, B and C push.
JP_SH0 = 24
JP_SH1 = 16
JP1_UP = $01<<JP_SH0
JP1_DOWN = $02<<JP_SH0
JP1_LEFT = $04<<JP_SH0
JP1_RIGHT = $08<<JP_SH0
JP1_B1 = $80<<JP_SH0
JP1_B2 = $80<<JP_SH0
JP1_B3 = $80<<JP_SH0
JP2_UP = JP1_UP
JP2_DOWN = JP1_DOWN
JP2_LEFT = JP1_LEFT
JP2_RIGHT = JP1_RIGHT
JP2_B1 = JP1_B1
JP2_B2 = JP1_B2
JP2_B3 = JP1_B3
JP_START1 = $20<<JP_SH1
JP_START2 = $40<<JP_SH1
JP_COIN1 = $10<<JP_SH0
JP_COIN2 = $20<<JP_SH0
	include	"jagpad.s"
	include	"ikbd.s"

; The Z80's 64 KB: a6 = g_block + $8000 = Z80 address 0 (signed word offsets): the ROM at G_Z80 + A, the RAM and the
; I/O ($8000 on) below a6, at ZR + A.
G_Z80 = g_block+$8000
ZR = g_block-$8000
IO_DSW1 = ZR+$9100			; what the reads of $9000, $9040, $9080, $90C0 give (gen.py IO_IN)
IO_DSW0 = ZR+$9101
IO_IN1 = ZR+$9102
IO_IN0 = ZR+$9103
LATCH_IRQ = ZR+$9040			; latch bit 0: the IRQ enable (plain stores of the program)
CYC_FRAME = 50688			; Z80 cycles a frame (192 a line, 264 lines)
CYC_FIRST = 224*192			; to the first vertical blank from power on (MAME's first frame)
CYC_IRQ = 13				; the IM 1 acknowledge (z80_cycles.IRQ_IM1)
CYC_TOKEN = $FFFF			; the handler's return into cyc_poll (gen.py dispatch_table: cyc_ret)

; Pac-Man's renderer and WSG player with Pengo's board (games/pacman/src/render.s, wsg.s)
PM_VRAM = ZR+$8000
PM_SPR = ZR+$8FF0
PM_SPR2 = ZR+$9020
PM_XHACK = 0				; (all eight sprites at the same offset: no xoffsethack)
GT = 9					; the display's first buffer line: arcade line 0 (tools/assets.py SHOWN)
BAND_TOP = 16				; MAME's sprite clip: lines 16-271
SC_KEYS = 32768				; code (7 bits with the bank) << 8 | colour (6 bits with the bank) << 2 | flips
PM_COLOURS = 64
PM_CODES = 128
PM_SHAPE_SHIFT = 9
PM_GFXBANK = ZR+$9047			; latch bit 7: tiles + 256, sprites + 64
PM_CTBANK = ZR+$9046			; latch bit 6: colours + 32
PM_PALBANK = ZR+$9042			; latch bit 2: the palette PROM's second 16
PM_PEN0 = 1				; (colours whose pen 0 is not black: an opaque pen 0)
WSG_REGS = ZR+$9000
WSG_ENABLE = ZR+$9041

	section text,code

start:
	clr.l	-(sp)
	move	#$20,-(sp)
	trap	#1
	addq	#6,sp
	move.l	d0,old_ssp
	lea	own_stack_top,sp
	lea	own_stack_top-4096,a0	; (the unused part of the stack is marked: the crash dump shows how deep it went)
	move	#1024-1,d0
.mark:	move.l	#$A5A5A5A5,(a0)+
	dbf	d0,.mark

	bsr	init_hardware
	bsr	init_render
	bsr	snd_init

	ifnd SIM			; (the test harness sets the ports, the DIP switches of its seed)
	move.b	#$CC,IO_DSW1		; DSW1: coin A and B 1 coin 1 credit
	move.b	#$B0,IO_DSW0		; DSW0: bonus 30000, demo sounds, upright, 3 lives, no rack test, medium
	ifd DSW0
	move.b	#DSW0,IO_DSW0
	endc
	move.b	#$FF,IO_IN0		; IN0, IN1: nothing pressed
	move.b	#$FF,IO_IN1
	endc
	move.b	#$FF,in0_kbd
	move.b	#$FF,in1_kbd
	move.b	#$FF,in0_now
	move.b	#$FF,in1_now
	move.b	#$FF,coin_last
	move.l	#CYC_FIRST-32767,cyc_base	; (the budget: cyc_base + d4's upper word)

	lea	z80_dispatch_sw,a4
	lea	G_Z80,a6
	lea	G_Z80-1,a5		; SP = $FFFF as after a reset (the program sets it itself)
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d2
	moveq	#0,d3
	move.l	#32767<<16,d4
	moveq	#0,d5
	moveq	#0,d6
	moveq	#0,d7
	sub.l	a0,a0
	sub.l	a1,a1
	sub.l	a2,a2
	sub.l	a3,a3
	move	#$2300,sr
	jmp	Z0000

; ------------------------------------------------------------------------------
; Hardware
; ------------------------------------------------------------------------------

init_hardware:
	move	#$2700,sr
	jsr bd_game_init
	movem.l	$ffff8240.w,d0-d7
	movem.l	d0-d7,old_palette
	move.b	$ffff8260.w,old_res
	move.b	$ffff820a.w,old_hz
	move.b	$ffff8201.w,old_screen+1
	move.b	$ffff8203.w,old_screen+2
	move.b	$ffff820d.w,old_screen+3
	clr.b	$ffff8260.w		; low resolution, 50 Hz
	move.b	#2,$ffff820a.w
	move.b	$fffffa07.w,old_fa07
	move.b	$fffffa09.w,old_fa09
	move.b	$fffffa13.w,old_fa13
	move.b	$fffffa15.w,old_fa15
	move.b	$fffffa17.w,old_fa17
	move.l	$68.w,old_hbl
	move.l	$70.w,old_vbl
	move.l	$118.w,old_acia
	move.l	$120.w,old_timer_b
	move.l	$134.w,old_timer_a
	move.b	$fffffa19.w,old_fa19
	move.b	$fffffa1b.w,old_fa1b
	move.b	$fffffa1d.w,old_fa1d
	move.b	$fffffa1f.w,old_fa1f
	move.b	$fffffa21.w,old_fa21
	clr.b	$fffffa07.w
	clr.b	$fffffa09.w
	clr.b	$fffffa13.w
	clr.b	$fffffa15.w
	bclr	#3,$fffffa17.w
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
	move.b	#$14,$fffffc02.w	; joysticks on
.w2:	btst	#1,$fffffc00.w
	beq.s	.w2
	move.b	#$12,$fffffc02.w	; mouse off
	ikbd_interrogate		; (ikbd.s: what port 0 holds at the start)
	bsr	jagpad_init
	endc
	rts

restore_hardware:
	move	#$2700,sr
	jsr bd_game_restore
	moveq	#8,d0			; the YM2149 silent
.silence:
	move.b	d0,$ffff8800.w
	clr.b	$ffff8802.w
	addq.b	#1,d0
	cmp.b	#11,d0
	blo.s	.silence
	movem.l	old_palette,d0-d7
	movem.l	d0-d7,$ffff8240.w
	move.b	old_res,$ffff8260.w
	move.b	old_hz,$ffff820a.w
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
	move.l	old_timer_b,$120.w
	move.l	old_timer_a,$134.w
	move.l	old_hbl,$68.w
	move.l	old_vbl,$70.w
	move.l	old_acia,$118.w
	ifnd SIM
.w1:	btst	#1,$fffffc00.w
	beq.s	.w1
	move.b	#$08,$fffffc02.w	; mouse on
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

; ------------------------------------------------------------------------------
; Interrupts
; ------------------------------------------------------------------------------

hbl:
	rte

; The VBL: the inputs merged (in0_now, in1_now: pm_frame gives them to the program, the coin as an impulse), the
; arcade's frames counted: 60 Hz against the STE's 50, six to five VBLs.
vbl:
	ifnd SIM
	borders_vbl			; (first: Timer B counts the frame's lines)
	endc
	movem.l	d0-d1/a0,-(sp)
	addq.l	#1,frame_counter
	tst.b	quit_flag
	bne	quit
	bsr	vbl_video
	ifnd SIM
	bsr	jagpad_poll
	jp_merge	in0_kbd,in0_now,0
	jp_merge	in1_kbd,in1_now,1
	endc
	ifd AUTOPLAY				; (measuring build: a coin and start, then the joystick in a new direction
	move.l	frame_counter,d0	; every 24 VBLs and the push now and then; period 6000 VBLs: a new game after a
	divu	#6000,d0		; game over)
	swap	d0
	cmp.w	#400,d0
	blo.s	.ap
	cmp.w	#404,d0
	bhs.s	.ap1
	move.b	#$EF,in0_now		; coin 1
	bra.s	.ap
.ap1:	cmp.w	#460,d0
	blo.s	.ap
	cmp.w	#464,d0
	bhs.s	.ap2
	move.b	#$DF,in1_now		; start 1
	bra.s	.ap
.ap2:	moveq	#0,d0
	move.w	frame_counter+2,d0
	lsr.w	#3,d0
	divu	#3,d0
	mulu	#$9E37,d0		; (a direction per 24 VBLs, scrambled)
	swap	d0
	and.w	#3,d0
	move.b	.ap_dirs(pc,d0.w),d0
	btst	#4,frame_counter+3	; (the push: 16 VBLs of 32 every other direction)
	beq.s	.ap3
	and.b	#$7F,d0
.ap3:	move.b	d0,in0_now
	move.b	#$FF,in1_now
	bra.s	.ap
.ap_dirs:	dc.b	$FE,$FD,$FB,$F7		; (active low: up, down, left, right)
.ap:
	endc
	addq.b	#1,vbl_pending		; one arcade frame a VBL, and a second one every 5th: 60 a second
	subq.b	#1,vbl_phase
	bpl.s	.ph
	move.b	#4,vbl_phase
	addq.b	#1,vbl_pending
.ph:	cmp.b	#MAX_PENDING,vbl_pending
	bls.s	.cap
	move.b	#MAX_PENDING,vbl_pending	; (a game that is behind by more than this runs slower)
.cap:
	if FRAMES
	move.l	frame_counter,d0
	cmp.l	#FRAMES,d0
	blt.s	.go_on
	st	quit_flag
.go_on:
	endc
	movem.l	(sp)+,d0-d1/a0
	rte

; ------------------------------------------------------------------------------
; The Z80 cycle budget (tools/gen.py: every block charges its cycles to z80_cyc and calls cyc_poll when it went
; negative).  Keeps every register; the caller keeps the CCR where the flags live there.
; ------------------------------------------------------------------------------

; The budget is cyc_base + the signed upper word of d4 (the count the blocks charge: subi.l #n<<16,d4; IX is d4's low
; word).  cyc_norm: all of it into cyc_base (d4's count 0), d7 = the budget; cyc_split: from cyc_base as much as fits
; the word into d4's count (-16384 .. 32767: a negative budget makes the next block poll, and the blocks charged until
; then cannot wrap the word; an ldir's 21 * BC - 5 that wrapped it made the frame end late, seed 10, 2026-11-27).

cyc_norm	macro
	move.l	d4,d7
	swap	d7
	ext.l	d7
	add.l	cyc_base,d7
	move.l	d7,cyc_base
	and.l	#$FFFF,d4
	endm

cyc_split	macro			; (d7 free)
	move.l	cyc_base,d7
	cmp.l	#32767,d7
	ble.s	.s1\@
	move.l	#32767,d7
	bra.s	.s2\@
.s1\@:	cmp.l	#-16384,d7
	bge.s	.s2\@
	move.l	#-16384,d7
.s2\@:	sub.l	d7,cyc_base
	swap	d7
	clr.w	d7
	and.l	#$FFFF,d4
	or.l	d7,d4
	endm

cyc_poll:
	move.l	d7,-(sp)
.loop:	cyc_norm
	tst.l	cyc_base
	bpl.s	.irq
	bsr	pm_frame		; an arcade frame ends here (the budget in cyc_base: logic_test.py reads it)
	btst	#0,LATCH_IRQ		; (the vertical blank raises the IRQ when latch bit 0 is set; a level: it stays
	beq.s	.nl			; pending under di, frames go on passing)
	st	cyc_pend
.nl:	add.l	#CYC_FRAME,cyc_base
.irq:	tst.b	cyc_pend
	beq.s	.again
	tst.b	pm_iff
	beq.s	.again
	sf	cyc_pend
	btst	#0,LATCH_IRQ		; (cleared since: the line is low)
	beq.s	.again
	sub.l	#CYC_IRQ,cyc_base
	sf	pm_iff
	addq.w	#1,irq_count
	cyc_split
	bsr	.call			; (the handler's reti comes back here: cyc_ret)
	bra	.loop
.again:	tst.l	cyc_base
	bmi	.loop
	cyc_split
	move.l	(sp)+,d7
	rts
.call:	move.w	#CYC_TOKEN,-(a5)	; (where the board pushes the interrupted pc)
	jmp	Z0038
cyc_ret:
	rts

; ei: IFF1 on.  With the IRQ pending (a frame ended under di) the next block has to poll: the count is made -1 and the
; rest goes to cyc_base (the budget stays exact).
cyc_ei:
	move	sr,-(sp)
	st	pm_iff
	tst.b	cyc_pend
	beq.s	.out
	move.l	d7,-(sp)
	cyc_norm
	addq.l	#1,cyc_base
	or.l	#$FFFF0000,d4
	move.l	(sp)+,d7
.out:	move	(sp)+,ccr
	rts

; d7 = cycles to charge (ldir, cpir: may not fit the word).  Keeps the registers but d7 (the CCR: the caller).
cyc_long:
	sub.l	d7,cyc_base
	cyc_norm
	cyc_split
	rts

; A frame wait (gen.py waits: `ld a,(nn) / and a / jr nz` on itself, the byte not 0): the budget c spent to where the
; loop's charge goes negative, c % 29 - 29 (c >= 0: the block's poll is done), and the frame ended there.
cyc_wait:
	move.l	d7,-(sp)
	cyc_norm
	tst.l	d7
	bmi.s	.out
	divu	#29,d7
	clr.w	d7
	swap	d7
	sub.l	#29,d7
	move.l	d7,cyc_base
	move.l	(sp)+,d7
	bra	cyc_poll
.out:	cyc_split
	move.l	(sp)+,d7
	rts

; The hooks (gen.py HOOKS): the handler's restarts of the foreground ($0490, $1003, $01C7: SP set anew, reti).  It was
; entered from cyc_poll, whose return addresses are on the 68000 stack: anew.
z80_hook:
	move.l	(sp)+,a0
	lea	own_stack_top,sp
	jmp	(a0)

; The RAM routine at $8C24 (gen.py RAM_CODE): the program builds `CB op / ret` there (the op set at $30DF: bit, set or
; res of a bit of (hl), its maze map) and jumps to it.  A block of its own: bit 12, set / res 15, ret 10 cycles.
Z8C24:
	move.b	ZR+$8C25,d7
	and.b	#$C0,d7
	cmp.b	#$40,d7
	beq.s	.cbit
	subi.l	#25<<16,d4
	bra.s	.poll
.cbit:	subi.l	#22<<16,d4
.poll:	bpl.s	.go
	jsr	cyc_poll
.go:	moveq	#0,d7
	move.b	ZR+$8C25,d7
	moveq	#7,d5
	and.b	d7,d5
	cmp.b	#6,d5
	bne.s	.bad			; ((hl) only)
	move.w	d7,d5
	lsr.w	#3,d5
	and.w	#7,d5			; the bit
	lea	(a6,d3.w),a0		; (hl)
	and.b	#$C0,d7
	cmp.b	#$40,d7
	beq.s	.bit
	cmp.b	#$80,d7
	beq.s	.res
	cmp.b	#$C0,d7
	bne.s	.bad
	bset	d5,(a0)
	bra.s	.ret
.res:	bclr	d5,(a0)
	bra.s	.ret
.bit:	and.b	#$B3,d6			; (Z, S and N cleared, H set)
	or.b	#$20,d6
	btst	d5,(a0)
	bne.s	.set
	or.b	#$04,d6			; Z: the bit is 0
	bra.s	.ret
.set:	cmp.w	#7,d5
	bne.s	.ret
	or.b	#$08,d6			; S: bit 7 set
.ret:	moveq	#0,d7
	move.w	(a5)+,d7
	lsl.l	#2,d7
	move.l	(a4,d7.l),a0
	jmp	(a0)
.bad:	move.w	#$8C24,d7
	jmp	z80_badpc

; One arcade frame ends: the picture when due, the wait for the frame, the sound (the WSG as the last frames left it),
; the inputs.  Keeps the registers and the flags.
pm_frame:
	move	sr,-(sp)
	movem.l	d0-d7/a0-a6,-(sp)
	tst.b	frame_dirty
	beq	.check
	tst.b	vbl_pending
	beq	.render
	addq.b	#1,render_skips
	cmp.b	#MAX_SKIP,render_skips
	bls	.check
.render:
	clr.b	render_skips
	clr.b	frame_dirty
	ifd SIM
	bsr	sim_render_start
	endc
	bsr	render_frame
	ifd SIM
	bsr	sim_frame_done
	endc
.check:
	tst.b	vbl_pending
	bne	.deliver
	ifd SIM
	bsr	sim_wait
	endc
	bra	.check
.deliver:
	subq.b	#1,vbl_pending
	st	frame_dirty
	addq.w	#1,isr_count
	bsr	snd_update
	ifnd SIM
	bsr	frame_inputs
	endc
	movem.l	(sp)+,d0-d7/a0-a6
	move	(sp)+,ccr
	rts

; The inputs of the next arcade frame: IN1 as merged, IN0 with the coin bits as an impulse of two frames per press
; (MAME's PORT_IMPULSE(2): the program rejects a coin held longer than nine frames, and waits while it is held).
frame_inputs:
	move.b	in1_now,IO_IN1
	move.b	in0_now,d0
	move.b	coin_last,d1		; the coin bits pressed now and not before (active low)
	move.b	d0,coin_last
	not.b	d1
	or.b	d0,d1
	not.b	d1
	and.b	#$30,d1
	beq.s	.nonew
	or.b	d1,coin_new
	move.b	#2,coin_frames
.nonew:	or.b	#$30,d0			; (the coin bits from the impulse only)
	tst.b	coin_frames
	beq.s	.out
	subq.b	#1,coin_frames
	move.b	coin_new,d1
	not.b	d1
	and.b	d1,d0
	tst.b	coin_frames
	bne.s	.out
	clr.b	coin_new
.out:	move.b	d0,IO_IN0
	rts

; The video and colour RAM's stores (gen.py tile_marks): the cell (address & $3FF: code $8000-$83FF and colour
; $8400-$87FF share it) listed once in cell_list (cell_dirty: its flag) for the renderer.  Keep everything but d7 and
; a0 (the translator's scratch registers), the flags too.  (Pac-Man's.)
pm_mark_hl:
	move	sr,-(sp)
	move.w	d3,d7
pm_mark_d7:
	and.w	#$3FF,d7
	lea	cell_dirty,a0		; (a0: a scratch register of the translated code)
	tst.b	(a0,d7.w)
	bne.s	.out
	st	(a0,d7.w)
	move.l	cell_ptr,a0
	move.w	d7,(a0)+
	move.l	a0,cell_ptr
.out:	move	(sp)+,ccr
	rts
pm_mark_de:
	move	sr,-(sp)
	move.w	d2,d7
	bra.s	pm_mark_d7
pm_mark_bc:
	move	sr,-(sp)
	move.w	d1,d7
	ror.w	#8,d7
	bra.s	pm_mark_d7
pm_mark_ix:				; (the displacement on the stack, above the return address)
	move	sr,-(sp)
	move.w	d4,d7
	add.w	8(sp),d7
	bra.s	pm_mark_d7
pm_mark_iy:
	move	sr,-(sp)
	move.w	a2,d7
	add.w	8(sp),d7
	bra.s	pm_mark_d7
pm_mark_n:				; (a static address: the cell on the stack)
	move	sr,-(sp)
	move.w	8(sp),d7
	bra.s	pm_mark_d7
pm_mark_all:
	st	tiles_all
	rts

	borders_handlers
	jagpad_text
	jagpad_maps

; ------------------------------------------------------------------------------
; Keyboard / joystick (IKBD): IN0 and IN1 are active low bytes
; ------------------------------------------------------------------------------

acia_isr:
	movem.l	d0-d2/a0,-(sp)
.again:
	ikbd_byte
	lea	key_table,a0
.find:	move.b	(a0),d0
	beq	.again
	cmp.b	d0,d1
	beq	.found
	addq	#4,a0
	bra	.find
.found:	tst.b	d2
	bmi	.release
	move.b	1(a0),d0
	or.b	d0,in0_keys
	move.b	2(a0),d0
	or.b	d0,in1_keys
	bsr	compose_inputs
	bra	.again
.release:
	move.b	1(a0),d0
	not.b	d0
	and.b	d0,in0_keys
	move.b	2(a0),d0
	not.b	d0
	and.b	d0,in1_keys
	bsr	compose_inputs
	bra	.again
.packet_byte:
	clr.b	ikbd_state
	and.b	#$8F,d1			; either joystick moves Pengo: the packet's up 0, down 1, left 2, right 3, fire 7 are
	move.b	d1,in0_joy		; IN0's bits
	bsr	compose_inputs
	bra	.again
.done:	movem.l	(sp)+,d0-d2/a0
	rte

compose_inputs:
	move.b	in0_keys,d0
	or.b	in0_joy,d0
	not.b	d0
	move.b	d0,in0_kbd
	move.b	in1_keys,d0
	not.b	d0
	move.b	d0,in1_kbd
	rts

; scancode, IN0 bits (up 0, down 1, left 2, right 3, coin 1 = 4, coin 2 = 5, push = 7), IN1 bits (start 1 = 5,
; start 2 = 6)
key_table:
	dc.b	$48,$01,$00,$00		; up
	dc.b	$50,$02,$00,$00		; down
	dc.b	$4b,$04,$00,$00		; left
	dc.b	$4d,$08,$00,$00		; right
	dc.b	$39,$80,$00,$00		; space = push
	dc.b	$1d,$80,$00,$00		; control = push
	dc.b	$38,$80,$00,$00		; alternate = push
	dc.b	$2c,$80,$00,$00		; Z = push
	dc.b	$02,$00,$20,$00		; 1 = start 1
	dc.b	$03,$00,$40,$00		; 2 = start 2
	dc.b	$06,$10,$00,$00		; 5 = coin 1
	dc.b	$07,$20,$00,$00		; 6 = coin 2
	dc.b	0,0,0,0
	even

; ------------------------------------------------------------------------------
; Crash dump (CRASH.TXT: vector, registers, the stack top)
; ------------------------------------------------------------------------------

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
.regs:	move.l	(a1)+,d1
	bsr	hex_long
	move.b	#' ',(a0)+
	dbf	d2,.regs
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

	ifd DEBUG
; COUNTERS.BIN (longs): VBLs, arcade frames, pictures drawn, pictures shown (tools/hatari.ps1)
dbg_counters:
	lea	dbg_buf,a0
	move.l	frame_counter,(a0)+
	moveq	#0,d0
	move.w	isr_count,d0
	move.l	d0,(a0)+
	move.w	pic_count,d0
	move.l	d0,(a0)+
	move.w	pic_shown,d0
	move.l	d0,(a0)+
	clr	-(sp)			; Fcreate
	pea	dbg_name
	move	#$3c,-(sp)
	trap	#1
	addq	#8,sp
	move	d0,d6
	pea	dbg_buf			; Fwrite
	move.l	#16,-(sp)
	move	d6,-(sp)
	move	#$40,-(sp)
	trap	#1
	lea	12(sp),sp
	move	d6,-(sp)		; Fclose
	move	#$3e,-(sp)
	trap	#1
	addq	#4,sp
	rts
dbg_name:
	dc.b	"COUNTERS.BIN",0
	even
	endc

	ifd SIM
sim_wait:				; the test harness stops here when an arcade frame waits with nothing pending: it
	bra.s	sim_wait		; sets vbl_pending (and the inputs) and returns (rts) from here
sim_render_start:			; (render_test.py measures from here)
	bra.s	sim_render_start
sim_frame_done:				; the harness compares here (a picture is drawn), returns with rts
	bra.s	sim_frame_done
sim_render_ret:				; sprite_test.py calls render_frame with this as the return address
	bra.s	sim_render_ret
	endc

; ------------------------------------------------------------------------------
; Fatal errors of the translated code
; ------------------------------------------------------------------------------

z80_badpc:
z80_badjump:
z80_unsupported:
	move	#$2700,sr
	ifd SIM
	bra.s	z80_badpc
	endc
	moveq	#99,d0			; the dump: d7 = the address
	bra	crash_common

; ------------------------------------------------------------------------------
	include	"../../pacman/src/wsg.s"	; (the WSG on the YM: snd_init, snd_update; sound_tables.s: tools/sound.py)
	include	"../../pacman/src/render.s"	; (the picture: pm_assets.s, pm_*.bin: tools/assets.py)

; ------------------------------------------------------------------------------
; The translated program (and its dispatch table in the data section)
	include	"code_main.s"

	section text,code
	include	"rtlib.s"

	section data,data
; The Z80's 64 KB: $8000-$FFFF first (the RAM and the I/O; nothing above $9100), then the ROM at $0000-$7FFF.
	cnop	0,4
g_block:	dcb.b	$8000,0
	incbin	"pengo.rom"

; ------------------------------------------------------------------------------
	section bss,bss
; ------------------------------------------------------------------------------

old_ssp:	ds.l	1
old_screen:	ds.l	1
old_palette:	ds.l	8
old_hbl:	ds.l	1
old_vbl:	ds.l	1
old_acia:	ds.l	1
old_timer_b:	ds.l	1
old_timer_a:	ds.l	1
old_res:	ds.b	1
old_hz:		ds.b	1
old_fa07:	ds.b	1
old_fa09:	ds.b	1
old_fa13:	ds.b	1
old_fa15:	ds.b	1
old_fa17:	ds.b	1
old_fa19:	ds.b	1
old_fa1b:	ds.b	1
old_fa1d:	ds.b	1
old_fa1f:	ds.b	1
old_fa21:	ds.b	1
quit_flag:	ds.b	1
	borders_vars
	jagpad_vars
vbl_pending:	ds.b	1		; arcade frames that have come (the VBL adds, pm_frame takes one)
vbl_phase:	ds.b	1
render_skips:	ds.b	1
frame_dirty:	ds.b	1		; an arcade frame ran since the last picture
pm_iff:		ds.b	1		; IFF1 (ei / di)
cyc_pend:	ds.b	1		; cyc_poll: the IRQ line (raised at a frame end, taken when IFF1 allows)
tiles_all:	ds.b	1		; (a block copy or fill into the video RAM: every cell)
coin_last:	ds.b	1		; frame_inputs: IN0 as merged at the last arcade frame
coin_new:	ds.b	1		; the coin bits of the impulse
coin_frames:	ds.b	1		; its arcade frames left
	even
cyc_base:	ds.l	1		; the Z80 cycles left of the arcade frame (tools/gen.py): this + d4's upper word
cyc_bc:		ds.w	1		; (BC before a cpir)
cell_ptr:	ds.l	1		; the end of cell_list (the renderer empties it)
cell_list:	ds.w	1024		; the video RAM cells written since the renderer looked (pm_mark_*), once each
cell_dirty:	ds.b	1024		; their flags
	ikbd_vars
in0_keys:	ds.b	1
in1_keys:	ds.b	1
in0_joy:	ds.b	1
in0_kbd:	ds.b	1
in1_kbd:	ds.b	1
in0_now:	ds.b	1		; IN0 and IN1 as merged by the VBL (pm_frame: the program's ports)
in1_now:	ds.b	1
	even
isr_count:	ds.w	1
irq_count:	ds.w	1
snd_wsg:	ds.b	32		; the WSG cells at the last snd_update
snd_buf:	ds.b	12		; the YM registers of this frame
snd_ym:		ds.b	12		; the YM2149's registers 0-10 as written
snd_en:		ds.b	1		; latch bit 1 at the last snd_update
	even
crash_vector:	ds.w	1
crash_sp:	ds.l	1
crash_regs:	ds.l	16
crash_text:	ds.b	512
frame_counter:	ds.l	1
	ifd DEBUG
dbg_buf:	ds.l	4
	endc
	ds.l	1024
own_stack_top:
