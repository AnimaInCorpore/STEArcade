; Bomb Jack (Tehkan, 1984) for the Atari STE: the main Z80 program translated (tools/gen.py -> build/bombjack/
; code_main.s), the picture drawn by render.s, the sound board's Z80 driver translated (sound.s).  After Pooyan's
; runtime (games/pooyan/src/pooyan.s).
;
; The schedule (machine.BombJackPort): the program is a kernel of five tasks preempted by the VBLANK NMI.  The tasks
; wait for the NMI in small loops (machine.HOOKS, gen.py bj_hooks: a pc, the countdown it polls, the loop's head).
; z80_hook is called at those pcs: when the loop goes on spinning (the countdown is not 0, or the loop always spins),
; the frame's work is done: the runtime draws the picture when due, waits for the next arcade frame, runs the sound
; board's frame and delivers the NMI (when $B000 bit 0 allows it) with the loop's head as its return address.  The
; NMI handler never returns to its caller: it reloads SP and resumes a task with retn, so the 68000 stack is reset
; before it starts.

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

; Border removal and the palette: engine/rt/borders.s (the picture's 256 lines, black above and below).
	ifnd TA_DATA
TA_DATA = 98
	endc
	ifnd TA_NOPS
TA_NOPS = 84
	endc
PIC_TOP = 10				; the picture's first displayed line
PIC_LINES = 256
BD_PALETTE = 1
	include	"game_borders.s"

; the pads (engine/rt/jagpad.s): SYSTEM, P1, P2 bits as in key_table (bytes 0-2 of each long; active high there)
JP_SH1 = 16
JP_SH2 = 8
JP1_LEFT = $02<<JP_SH1
JP1_RIGHT = $01<<JP_SH1
JP1_UP = $04<<JP_SH1
JP1_DOWN = $08<<JP_SH1
JP1_B1 = $10<<JP_SH1			; (pad A, B, C: jump)
JP1_B2 = $10<<JP_SH1
JP1_B3 = $10<<JP_SH1
JP2_LEFT = $02<<JP_SH2
JP2_RIGHT = $01<<JP_SH2
JP2_UP = $04<<JP_SH2
JP2_DOWN = $08<<JP_SH2
JP2_B1 = $10<<JP_SH2
JP2_B2 = $10<<JP_SH2
JP2_B3 = $10<<JP_SH2
JP_START1 = $04<<24
JP_START2 = $08<<24
JP_COIN1 = $01<<24
JP_COIN2 = $02<<24
	include	"jagpad.s"

; jp_merge_hi byte,dst,n,set: dst = the active-high input byte of an active-low one with jp_in's byte n merged, the
; bits `set` set (SYSTEM's unused bits 4-7 read high)
jp_merge_hi macro
	move.b	jp_in+\3,d0
	not.b	d0
	and.b	\1,d0
	not.b	d0
	or.b	#\4,d0
	move.b	d0,\2
	endm
	include	"ikbd.s"

; The Z80's 64 KB: a6 = g_block + $8000 = Z80 address 0 (signed word offsets: $8000-$FFFF lie below a6).
G_Z80 = g_block+$8000
Z_RAM = g_block-$8000			; + a Z80 address >= $8000
IO_P1 = Z_RAM+$B100			; what the reads of P1, P2, SYSTEM, the watchdog, SW1, SW2 give (gen.py IN_BASE + port;
IO_P2 = Z_RAM+$B101			; active high)
IO_SYSTEM = Z_RAM+$B102
IO_SW1 = Z_RAM+$B104
IO_SW2 = Z_RAM+$B105
NMI_ON = Z_RAM+$B000			; the NMI enable as the program stores it (bit 0)
SND_LATCH = Z_RAM+$B800			; the sound latch as the program stores it
VBL_FX = 77578				; arcade frames a VBL in 16.16: 6 MHz / (384 x 264) = 59.1856 Hz against 50
	ifd SW1
	else
SW1 = $C0				; MAME's defaults: 1 coin 1 credit, 3 lives, upright, demo sounds on
	endc
	ifd SW2
	else
SW2 = $50				; bonus none, bird speed hard, enemies hard, special coin easy
	endc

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
	ifnd NOSOUND
	bsr	snd_init
	endc

	ifnd SIM			; (the test harness sets the ports, the DIP switches of its seed)
	move.b	#SW1,IO_SW1
	move.b	#SW2,IO_SW2
	move.b	#$F0,IO_SYSTEM		; SYSTEM, P1, P2: nothing pressed (SYSTEM's bits 4-7 idle high)
	clr.b	IO_P1
	clr.b	IO_P2
	endc
	move.b	#$FF,in_sys		; (the keyboard's and the pads' state, active low)
	move.b	#$FF,in_p1
	move.b	#$FF,in_p2

	lea	z80_dispatch_sw,a4
	lea	G_Z80,a6
	lea	G_Z80-1,a5		; SP = $FFFF as after a reset (the program sets it itself)
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d2
	moveq	#0,d3
	moveq	#0,d4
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
	move.b	$ffff820f.w,old_linewid
	move.b	$ffff8265.w,old_fine
	clr.b	$ffff8260.w		; low resolution, 50 Hz (the border timing is for 50)
	move.b	#2,$ffff820a.w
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
	clr.b	$ffff8901.w		; (the DMA sound off)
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

; The VBL: the borders' events, the finished picture shown (render.s vbl_video), the inputs copied into the ports the
; program reads, the arcade's frames counted: 60 Hz against the STE's 50, six to five VBLs.

vbl:
	ifnd SIM
	borders_vbl
	endc
	movem.l	d0-d1/a0,-(sp)
	addq.l	#1,frame_counter
	ifd DEBUG
	subq.w	#1,dbg_tl_n		; every 100 VBLs: the arcade frames and pictures so far (RATE.BIN, bench.sh)
	bgt.s	.tl
	move.w	#100,dbg_tl_n
	move.l	dbg_tl_p,a0
	cmp.w	#0,a0
	bne.s	.tl1
	lea	dbg_tl,a0
.tl1:	cmp.l	#dbg_tl_end,a0
	bhs.s	.tl
	move.w	isr_count,(a0)+
	move.w	pic_count,(a0)+
	move.l	a0,dbg_tl_p
.tl:
	endc
	tst.b	quit_flag
	bne	quit
	bsr	vbl_video
	ifnd PLAYBACK
	bsr	jagpad_poll
	jp_merge_hi	in_sys,IO_SYSTEM,0,$F0
	jp_merge_hi	in_p1,IO_P1,1,0
	jp_merge_hi	in_p2,IO_P2,2,0
	endc
	ifd AUTOPLAY				; (benchmark build: coin, start and random-ish play, period 4000 frames)
	moveq	#0,d0
	move.w	isr_count,d0
	divu	#4000,d0
	swap	d0
	cmp.w	#700,d0
	blo.s	.ap1
	cmp.w	#704,d0
	bhs.s	.ap1
	move.b	#$F1,IO_SYSTEM			; coin 1
.ap1:	cmp.w	#760,d0
	blo.s	.ap2
	cmp.w	#764,d0
	bhs.s	.ap2
	move.b	#$F4,IO_SYSTEM			; start 1
.ap2:	cmp.w	#840,d0
	blo.s	.ap3
	lsr.w	#5,d0
	and.w	#7,d0
	lea	ap_dirs(pc),a0
	move.b	(a0,d0.w),d0
	btst	#1,frame_counter+3
	beq.s	.ap4
	or.b	#$10,d0				; jump every other pair of frames
.ap4:	move.b	d0,IO_P1
.ap3:
	endc
	moveq	#VBL_FX>>16,d1		; 59.19 arcade frames a second against the STE's 50 VBLs (16.16)
	move.w	vbl_acc,d0
	add.w	#VBL_FX&$FFFF,d0
	bcc.s	.nc
	addq.b	#1,d1			; (the fraction's carry; tested before the store, which clears it)
.nc:	move.w	d0,vbl_acc
	add.b	d1,vbl_pending
	cmp.b	#MAX_PENDING,vbl_pending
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

	ifd AUTOPLAY
ap_dirs:	dc.b	$02,$06,$04,$05,$01,$09,$08,$0A	; (active high: right 0, left 1, up 2, down 3)
	endc

; ------------------------------------------------------------------------------
; The kernel's wait loops (gen.py bj_hooks: pc, the countdown's Z80 address or 0, its size, the loop's head byte
; swapped), d7 = the pc.  A loop whose countdown is 0 goes on (it leaves the loop).  One that spins ends the frame's
; work: the picture is drawn when due, the next arcade frame awaited, the sound board's frame run and the NMI delivered
; with the loop's head as its return address when $B000 bit 0 allows it; the NMI handler never returns here (it
; resumes a task with retn), so the 68000 stack is reset.  Without the NMI the frame passes and the loop spins on.
; ------------------------------------------------------------------------------

z80_hook:
	movem.l	d0/a0,-(sp)
	lea	bj_hooks,a0
.find:	move.w	(a0)+,d0
	beq.s	.spin0			; (not listed: cannot happen; taken as spinning)
	cmp.w	d0,d7
	beq.s	.found
	addq.l	#6,a0
	bra.s	.find
.found:	move.w	(a0)+,d0		; the countdown (0: the loop always spins)
	move.w	(a0)+,d7		; its size
	tst.w	d0
	beq.s	.spin
	tst.b	(a6,d0.w)		; (a Z80 address >= $8000: a6's signed offset)
	bne.s	.spin
	cmp.w	#2,d7
	bne.s	.go
	tst.b	1(a6,d0.w)
	bne.s	.spin
.go:	movem.l	(sp)+,d0/a0		; (the loop ends: on with the translation)
	rts
.spin:	move.w	(a0),hook_head		; (the loop's head, byte swapped)
.spin0:	movem.l	(sp)+,d0/a0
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
	bra	.check
	else
	bra	.check
	endc
.deliver:
	ifd PLAYBACK
	bsr	pb_inputs
	endc
	ifnd NOSOUND
	bsr	snd_frame
	endc
	clr.b	snd_latch		; (the sound board read it: its read clears the latch)
	subq.b	#1,vbl_pending
	st	frame_dirty
	addq.w	#1,isr_count
	btst	#0,NMI_ON		; the NMI enable
	bne.s	.nmi
	movem.l	(sp)+,d0-d7/a0-a6	; (no NMI: the frame passes, the loop spins on)
	rts
.nmi:	movem.l	(sp)+,d0-d7/a0-a6
	lea	own_stack_top,sp	; (the hook's frame is dropped)
	move.w	hook_head,-(a5)		; the NMI's return address: the loop's head
	jmp	Z0066

	ifd PLAYBACK
; The recorded play (build/bombjack/play_inputs.bin; engine/playbot.py: runs of count, SYSTEM, P1, a count of 0 at the
; end): the inputs of the arcade frame about to run.
pb_inputs:
	tst.b	pb_left
	bne.s	.same
	move.l	pb_ptr,a0
	cmp.w	#0,a0
	bne.s	.next
	lea	pb_data,a0
.next:	move.b	(a0)+,pb_left
	bne.s	.run
	st	quit_flag		; (the recording is over)
	rts
.run:	move.b	(a0)+,pb_sys
	move.b	(a0)+,pb_p1
	move.l	a0,pb_ptr
.same:	subq.b	#1,pb_left
	move.b	pb_sys,IO_SYSTEM
	move.b	pb_p1,IO_P1
	clr.b	IO_P2
	rts
	endc

; `ld ($B800),a` (the sound latch): the command for the sound board's next frame (snd_latch: the last one written
; this frame; the board reads it at the next VBLANK) and into the ring the tests read.  Keeps the registers and the
; flags.
bj_sound:
	move	sr,-(sp)
	move.l	a0,-(sp)
	move.w	d7,-(sp)
	move.b	SND_LATCH,d7
	move.b	d7,snd_latch
	lea	snd_ring,a0
	move.w	d7,-(sp)
	moveq	#0,d7
	move.b	snd_head,d7
	move.b	1(sp),(a0,d7.w)
	addq.l	#2,sp
	addq.b	#1,snd_head
	move.w	(sp)+,d7
	move.l	(sp)+,a0
	move	(sp)+,ccr
	rts

; The natives (gen.py NATIVES): $0982 and $0996, the copies of 8-byte sprite entries into the sprite RAM ($0958's
; loop).  Z80 registers (z80x.FAST): d1 BC (C in the high byte), d3 HL, d4 IX, a2 IY (its low word), a5 SP; d5, d7,
; a0, a1, a3 scratch.  The flags are dead after them (gen.py).  Each ends with the Z80 ret.
bj_n0982:				; dec b; (HL) -> (IX) 8 bytes; HL + 8; IX - 8
	subq.b	#1,d1
	lea	(a6,d3.w),a0
	lea	(a6,d4.w),a1
	rept	8
	move.b	(a0)+,(a1)+
	endr
	addq.w	#8,d3
	subq.w	#8,d4
	bra.s	bj_ret
bj_n0996:				; inc c; dec b; (HL) -> (IY) 8 bytes; HL + 8; IY + 8
	add.w	#$100,d1
	subq.b	#1,d1
	lea	(a6,d3.w),a0
	move.w	a2,d7
	lea	(a6,d7.w),a1
	rept	8
	move.b	(a0)+,(a1)+
	endr
	addq.w	#8,d3
	addq.w	#8,a2			; (as the translation's `add iy,de`: adda)
	bra.s	bj_ret
bj_n18c7:				; HL = |HL|
	tst.w	d3
	bpl.s	bj_ret
	neg.w	d3
bj_ret:					; the Z80 ret
	moveq	#0,d7
	move.w	(a5)+,d7
	lsl.l	#2,d7
	move.l	0(a4,d7.l),a3
	jmp	(a3)

; The video and colour RAM's stores (gen.py tile_marks): the cell (address & $3FF: code $9000-$93FF and colour
; $9400-$97FF share it) listed once in cell_list (cell_dirty: its flag) for the renderer.  Keep everything but d7 and
; a0 (the translator's scratch registers), the flags too.
bj_mark_hl:
	move	sr,-(sp)
	move.w	d3,d7
bj_mark_d7:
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
bj_mark_de:
	move	sr,-(sp)
	move.w	d2,d7
	bra.s	bj_mark_d7
bj_mark_bc:
	move	sr,-(sp)
	move.w	d1,d7
	ror.w	#8,d7
	bra.s	bj_mark_d7
bj_mark_ix:				; (the displacement on the stack, above the return address)
	move	sr,-(sp)
	move.w	d4,d7
	add.w	8(sp),d7
	bra.s	bj_mark_d7
bj_mark_iy:
	move	sr,-(sp)
	move.w	a2,d7
	add.w	8(sp),d7
	bra.s	bj_mark_d7
bj_mark_n:				; (a static address: the cell on the stack)
	move	sr,-(sp)
	move.w	8(sp),d7
	bra.s	bj_mark_d7
bj_mark_all:
	st	tiles_all
	rts

	borders_handlers
	jagpad_text
	jagpad_maps
	borders_blit_go

; ------------------------------------------------------------------------------
; Keyboard / joystick (IKBD): SYSTEM, P1 and P2 are active low bytes
; ------------------------------------------------------------------------------

acia_isr:
	movem.l	d0-d2/a0,-(sp)
.again:
	ikbd_byte
.not_esc:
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
	or.b	d0,sys_kbd
	move.b	2(a0),d0
	or.b	d0,p1_kbd
	move.b	3(a0),d0
	or.b	d0,p2_kbd
	bsr	compose_inputs
	bra	.again
.release:
	move.b	1(a0),d0
	not.b	d0
	and.b	d0,sys_kbd
	move.b	2(a0),d0
	not.b	d0
	and.b	d0,p1_kbd
	move.b	3(a0),d0
	not.b	d0
	and.b	d0,p2_kbd
	bsr	compose_inputs
	bra	.again
.packet_byte:
	clr.b	ikbd_state
	cmp.b	#1,d0
	bne	.joy1
	move.b	d1,joy0_state
	bra	.joy_update
.joy1:	move.b	d1,joy1_state
.joy_update:
	; joystick 1 (port 1) plays player 1, joystick 0 player 2: right 0, left 1, up 2, down 3, jump 4
	move.b	joy1_state,d1
	bsr	.joy
	move.b	d0,p1_joy
	move.b	joy0_state,d1
	bsr	.joy
	move.b	d0,p2_joy
	bsr	compose_inputs
	bra	.again
.joy:	moveq	#0,d0
	btst	#2,d1			; left
	beq.s	.j1
	bset	#1,d0
.j1:	btst	#3,d1			; right
	beq.s	.j2
	bset	#0,d0
.j2:	btst	#0,d1			; up
	beq.s	.j3
	bset	#2,d0
.j3:	btst	#1,d1			; down
	beq.s	.j4
	bset	#3,d0
.j4:	tst.b	d1			; fire
	bpl.s	.j5
	bset	#4,d0
.j5:	rts
.done:	movem.l	(sp)+,d0-d2/a0
	rte

compose_inputs:
	move.b	sys_kbd,d0
	not.b	d0
	move.b	d0,in_sys
	move.b	p1_kbd,d0
	or.b	p1_joy,d0
	not.b	d0
	move.b	d0,in_p1
	move.b	p2_kbd,d0
	or.b	p2_joy,d0
	not.b	d0
	move.b	d0,in_p2
	rts

; scancode, SYSTEM bits (coin 1 = 0, coin 2 = 1, start 1 = 2, start 2 = 3), P1 bits (right 0, left 1, up 2, down 3,
; jump 4), P2 bits
key_table:
	dc.b	$4b,$00,$02,$00		; left
	dc.b	$4d,$00,$01,$00		; right
	dc.b	$48,$00,$04,$00		; up
	dc.b	$50,$00,$08,$00		; down
	dc.b	$39,$00,$10,$00		; space = jump
	dc.b	$1d,$00,$10,$00		; control = jump
	dc.b	$2c,$00,$10,$00		; Z = jump
	dc.b	$02,$04,$00,$00		; 1 = start 1
	dc.b	$03,$08,$00,$00		; 2 = start 2
	dc.b	$06,$01,$00,$00		; 5 = coin 1
	dc.b	$07,$02,$00,$00		; 6 = coin 2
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
	move.l	crash_sp,a1
	moveq	#15,d2
.stack:	move	(a1)+,d1
	bsr	hex_word
	move.b	#' ',(a0)+
	dbf	d2,.stack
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

	ifd SIM
sim_wait:				; the test harness stops here when the foreground waits with nothing pending: it
	bra.s	sim_wait		; sets vbl_pending (and the inputs) and returns (rts) from here
sim_render_start:			; (render_test.py measures from here)
	bra.s	sim_render_start
sim_frame_done:				; the harness compares here (a picture is drawn), returns with rts
	bra.s	sim_frame_done
sim_render_ret:				; render_test.py calls render_frame with this as the return address
	bra.s	sim_render_ret
	endc

z80_halt:				; (not in the program: a halt in data taken for code)
	move.l	frame_counter,d7
.wait:	cmp.l	frame_counter,d7
	beq.s	.wait
	rts

	ifd DEBUG
; COUNTERS.BIN (words): VBLs, pictures, arcade frames, the frames whose top border the VBL armed, the late border
; events (engine/rt/borders.s); RATE.BIN: (arcade frames, pictures) every 100 VBLs
dbg_counters:
	lea	dbg_buf,a0
	move.w	frame_counter+2,(a0)+
	move.w	pic_count,(a0)+
	move.w	isr_count,(a0)+
	move.w	bd_fallbacks,(a0)+
	move.w	bd_late_top,(a0)+
	move.w	bd_late_on,(a0)+
	move.w	bd_late_low,(a0)+
	move.w	bd_late_off,(a0)+
	move.l	bd_pieced,(a0)+
	lea	dbg_name3,a1
	lea	dbg_tl,a2
	move.l	dbg_tl_p,d0
	sub.l	a2,d0
	bsr	dbg_write
	lea	dbg_name2,a1
	lea	dbg_buf,a2
	moveq	#20,d0
	bsr	dbg_write
	rts
dbg_write:				; a1 = the name, a2 = the data, d0.l = its length
	movem.l	d0/a2,-(sp)
	clr	-(sp)
	move.l	a1,-(sp)
	move	#$3c,-(sp)
	trap	#1
	addq	#8,sp
	move	d0,d6
	movem.l	(sp)+,d0/a2
	move.l	a2,-(sp)
	move.l	d0,-(sp)
	move	d6,-(sp)
	move	#$40,-(sp)
	trap	#1
	lea	12(sp),sp
	move	d6,-(sp)
	move	#$3e,-(sp)
	trap	#1
	addq	#4,sp
	rts
dbg_name2:
	dc.b	"COUNTERS.BIN",0
dbg_name3:
	dc.b	"RATE.BIN",0
	even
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

	include	"render.s"
	ifnd NOSOUND
	include	"sound.s"
	endc

; ------------------------------------------------------------------------------
; The translated program (and its dispatch table in the data section)
	include	"code_main.s"

	section text,code
	include	"rtlib.s"

	section data,data
	ifd PLAYBACK
pb_data:	incbin	"play_inputs.bin"
	even
	endc

; The Z80's 64 KB (a6 = its address 0, signed offsets): $8000-$FFFF first (RAM, video RAM, the latches, the I/O image
; with the input bytes at $B100-$B105 and IY / F' / I at $B1F0-$B1F4: gen.py; the data ROM at $C000-$DFFF), then the
; ROM at $0000-$7FFF (the self-test skipped: machine.SKIP_TESTS).
	cnop	0,4
g_block:	dcb.b	$4000,0
	incbin	"bombjack_c000.rom"
	dcb.b	$2000,0
	incbin	"bombjack.rom"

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
old_linewid:	ds.b	1
old_fine:	ds.b	1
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
	even
quit_flag:	ds.b	1
	borders_vars
	jagpad_vars
vbl_pending:	ds.b	1		; arcade frames that have come (the VBL adds, the hook takes one)
pal_dirty:	ds.b	1		; a store into the palette RAM (gen.py tile_marks: st)
snd_latch:	ds.b	1		; the sound latch: the last command of the frame (0: none)
render_skips:	ds.b	1
frame_dirty:	ds.b	1		; an arcade frame ran since the last picture
snd_head:	ds.b	1
	even
vbl_acc:	ds.w	1		; the VBL's fraction of arcade frames (16.16)
hook_head:	ds.w	1		; the NMI's return address: the spinning loop's head (byte swapped)
cell_ptr:	ds.l	1		; the end of cell_list (render_tiles empties it)
cell_list:	ds.w	1024		; the video RAM cells written since the renderer looked (bj_mark_*), once each
cell_dirty:	ds.b	1024		; their flags
tiles_all:	ds.b	1		; (a block copy into the video RAM: every cell)
	even
snd_ring:	ds.b	256		; the sound commands (the last 256)
	ikbd_vars
joy0_state:	ds.b	1
joy1_state:	ds.b	1
sys_kbd:	ds.b	1
p1_kbd:		ds.b	1
p2_kbd:		ds.b	1
p1_joy:		ds.b	1
p2_joy:		ds.b	1
in_sys:		ds.b	1
in_p1:		ds.b	1
in_p2:		ds.b	1
	even
isr_count:	ds.w	1
pic_count:	ds.w	1
	ifd PLAYBACK
pb_ptr:		ds.l	1
pb_left:	ds.b	1
pb_sys:		ds.b	1
pb_p1:		ds.b	1
	even
	endc
	ifd DEBUG
dbg_tl_n:	ds.w	1
dbg_tl_p:	ds.l	1
dbg_tl:		ds.l	400		; (40000 VBLs)
dbg_tl_end:
dbg_buf:	ds.l	16
	endc
crash_vector:	ds.w	1
crash_sp:	ds.l	1
crash_regs:	ds.l	16
crash_text:	ds.b	512
frame_counter:	ds.l	1
	ds.l	1024
own_stack_top:
