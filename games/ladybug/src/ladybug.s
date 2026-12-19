; Lady Bug (Universal, 1981) for the Atari STE: the Z80 program translated (tools/gen.py -> build/ladybug/code_main.s),
; the picture drawn by render.s.  After Mr. Do!'s runtime (games/mrdo/src/mrdo.s).
;
; The schedule (machine.LadyBugPort): the arcade has no frame interrupt; the program polls IN1's VBLANK bits ($9001
; bits 7 / 6).  The polls are hooks (gen.py HOOKS, d7 = the pc): START (wait for the blank) ends the arcade frame in
; the active display, END (wait for its end) starts the active display, BUDGET (the enemies' path search checks the
; blank) ends the frame after BUDGET_STEPS checks.  At a frame's end the runtime draws the picture when due, waits for
; the next arcade frame, copies the inputs into the block and delivers a coin's interrupt (coin 1 the NMI, coin 2 the
; IRQ) with TOKEN as its return address; z80_irq_ret goes on at the hook.  IN1's VBLANK bits come from the hooks.

	ifnd MAX_PENDING
MAX_PENDING = 3				; arcade frames that may be waiting (the game catches up after a slow picture)
	endc
	ifnd MAX_SKIP
MAX_SKIP = 3				; arcade frames in a row that are not drawn while the game is behind
	endc
	ifnd FRAMES
FRAMES = 0
	endc
	ifnd BUDGET_STEPS
BUDGET_STEPS = 30			; the path search's checks a frame (machine.LadyBugPort.BUDGET_STEPS; build.py passes it)
	endc

KEY_ESC = $01

; Border removal and the palette: engine/rt/borders.s (the picture's 240 lines, black above and below).
	ifnd TA_DATA
TA_DATA = 98
	endc
	ifnd TA_NOPS
TA_NOPS = 84
	endc
PIC_TOP = 18				; the picture's first displayed line (240 lines centred as the 256 of the other ports at 10)
PIC_LINES = 240
BD_PALETTE = 1
	include	"game_borders.s"

; the pads (engine/rt/jagpad.s): SYS (the coins: bit 0 coin 1, bit 1 coin 2) and P1 (IN0: the joystick 0-3, start 1 5,
; start 2 6) bytes as in key_table (bytes 0-1 of each long; active high).  Lady Bug has no button.
JP_SH1 = 16
JP_SH2 = 16				; (pad B plays too: the players take turns on the upright cabinet)
JP1_LEFT = $01<<JP_SH1
JP1_DOWN = $02<<JP_SH1
JP1_RIGHT = $04<<JP_SH1
JP1_UP = $08<<JP_SH1
JP1_B1 = 0
JP1_B2 = 0
JP1_B3 = 0
JP2_LEFT = $01<<JP_SH2
JP2_DOWN = $02<<JP_SH2
JP2_RIGHT = $04<<JP_SH2
JP2_UP = $08<<JP_SH2
JP2_B1 = 0
JP2_B2 = 0
JP2_B3 = 0
JP_START1 = $20<<JP_SH1
JP_START2 = $40<<JP_SH1
JP_COIN1 = $01<<24
JP_COIN2 = $02<<24
	include	"jagpad.s"
	include	"ikbd.s"

; The Z80's 64 KB: a6 = g_block + $8000 = Z80 address 0 (signed word offsets: $8000-$FFFF lie below a6).
G_Z80 = g_block+$8000
Z_RAM = g_block-$8000			; + a Z80 address >= $8000
TOKEN = $FEFF				; $FFFE on the Z80 stack, byte swapped (gen.py / machine.py TOKEN)
IO_IN0 = Z_RAM+$9000			; the inputs as the program reads them (the block's bytes)
IO_IN1 = Z_RAM+$9001
IO_DSW0 = Z_RAM+$9002
IO_DSW1 = Z_RAM+$9003
IO_IN2 = Z_RAM+$E000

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

	ifnd SIM			; (the test harness sets the DIP switches of its seed)
	move.b	#$DF,IO_DSW0		; DSW0: easy, 10-letter names, rack test off, no freeze, upright, no free play, 3 lives
	ifd DSW0
	move.b	#DSW0,IO_DSW0
	endc
	move.b	#$FF,IO_DSW1		; DSW1: 1 coin 1 credit, both slots
	ifd DSW1
	move.b	#DSW1,IO_DSW1
	endc
	endc
	move.w	#$ACE1,rnd_state
	move.b	#$FF,in_sys
	move.b	#$FF,in_p1
	move.b	#$FF,in_p2
	move.b	#$FF,lb_sys
	move.b	#$FF,lb_p1
	move.b	#$FF,IO_IN2		; (IN2: unused, all high)
	move.b	#$FF,IO_IN0		; nothing pressed; IN1: the joystick, 4V high, the active display
	move.b	#$7F,IO_IN1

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
; program reads, the arcade's frames counted: 59.94 Hz against the STE's 50, six to five VBLs.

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
	jp_merge	in_sys,lb_sys,0
	jp_merge	in_p1,lb_p1,1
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
	move.b	#$FE,lb_sys			; coin 1
.ap1:	cmp.w	#760,d0
	blo.s	.ap2
	cmp.w	#764,d0
	bhs.s	.ap2
	move.b	#$DF,lb_p1			; start 1
.ap2:	cmp.w	#840,d0
	blo.s	.ap3
	lsr.w	#5,d0
	and.w	#7,d0
	lea	ap_dirs(pc),a0
	move.b	(a0,d0.w),d0
	move.b	d0,lb_p1
.ap3:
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

	ifd AUTOPLAY
ap_dirs:	dc.b	$FE,$F7,$FB,$FD,$FE,$F6,$F7,$FB	; (active low: left 0, down 1, right 2, up 3)
	endc

; ------------------------------------------------------------------------------
; The hooks (gen.py HOOKS, d7 = the pc; the poll reads IN1 after the hook returns): see the header.  A frame's end
; draws the picture when due, waits for the next arcade frame, copies the inputs into the block (IN0, IN1's joystick
; bits), sets the blank, and delivers a newly inserted coin: coin 1 the NMI ($0066), coin 2 the IRQ ($0038, held until
; the program enables it), each with TOKEN as the interrupted pc.  The handler's return (z80_irq_ret) continues after
; the hook (hook_resume); the NMI handler may return elsewhere instead (a coin in the attract mode restarts the program
; at $035F): the program goes on there, nothing waits on the 68000 stack (the hook took its continuation off it).
; The flags need not be kept: a hook is a join (the translation's flags are in d6 there, not in the CCR).
; ------------------------------------------------------------------------------

z80_hook:
	movem.l	d0-d7/a0-a6,-(sp)
	cmp.w	#$4524,d7
	beq.s	.budget
	cmp.w	#$459C,d7
	beq.s	.budget
	cmp.w	#$0532,d7
	beq.s	.end
	cmp.w	#$213C,d7
	beq.s	.end
	cmp.w	#$1CAA,d7
	beq.s	.end
	tst.b	lb_vb			; START: in the blank already
	bne.s	.out
	bra.s	.frame
.budget:
	tst.b	lb_vb
	bne.s	.out
	addq.w	#1,lb_steps
	cmp.w	#BUDGET_STEPS,lb_steps
	bhs.s	.frame
.out:	movem.l	(sp)+,d0-d7/a0-a6
	rts
.end:	sf	lb_vb			; the active display: VBLANK high (bit 7) 0, low (bit 6) 1
	and.b	#$3F,IO_IN1
	or.b	#$40,IO_IN1
	bra.s	.out
.frame:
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
	subq.b	#1,vbl_pending
	st	frame_dirty
	addq.w	#1,isr_count
	move.b	lb_p1,d0		; IN0: the joystick, start 1 / 2 (bit 4 unused and the tilt: high)
	or.b	#$90,d0
	move.b	d0,IO_IN0
	and.b	#$0F,d0			; IN1: the joystick again (the upright cabinet), bit 4 and 4V high, the blank
	or.b	#$B0,d0
	move.b	d0,IO_IN1
	st	lb_vb
	clr.w	lb_steps
	moveq	#3,d0			; the coins pressed now (active high), then the new ones
	move.b	lb_sys,d1
	not.b	d1
	and.b	d1,d0
	move.b	lb_coins,d1
	move.b	d0,lb_coins
	not.b	d1
	and.b	d1,d0
	btst	#1,d0
	beq.s	.c2
	st	lb_irq_line		; (coin 2: the IRQ, held until taken)
.c2:	btst	#0,d0
	sne	lb_nmi
	movem.l	(sp)+,d0-d7/a0-a6
	move.l	(sp)+,hook_resume	; (the continuation: after the interrupts)
	tst.b	lb_nmi
	beq.s	z80_irq_ret		; (no coin 1: the IRQ's turn)
	sf	lb_nmi
	move.w	#TOKEN,-(a5)		; coin 1: the NMI
	jmp	Z0066
z80_irq_ret:
	tst.b	lb_irq_line
	beq.s	.back
	tst.b	z80_iff
	beq.s	.back
	sf	lb_irq_line
	sf	z80_iff
	move.w	#TOKEN,-(a5)
	jmp	Z0038
.back:	move.l	hook_resume,-(sp)
	rts

	ifd PLAYBACK
; The recorded play (build/ladybug/play_inputs.bin; engine/playbot.py: runs of count, SYSTEM (the coins), P1, a
; count of 0 at the end): the inputs of the arcade frame about to run.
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
	move.b	pb_sys,lb_sys
	move.b	pb_p1,lb_p1
	rts
	endc

; The stores into $B000-$CFFF (gen.py: after the instruction, its address register known): the byte (read back from
; the block) for the SN76489 #1 ($B000-$BFFF) / #2 ($C000-$CFFF) into the sound ring (pairs of chip, byte); keeps the
; registers (but d7 and a0, the translator's scratch registers) and the flags.
lb_snd_hl:
	move	sr,-(sp)
	move.w	d3,d7
lb_snd_d7:
	movem.l	d5-d6,-(sp)
	move.b	(a6,d7.w),d6		; the byte stored
	moveq	#0,d5
	cmp.w	#$C000,d7
	bcs.s	.one
	moveq	#1,d5			; (the second chip)
.one:	lea	snd_ring,a0
	moveq	#0,d7
	move.b	snd_head,d7
	move.b	d5,(a0,d7.w)
	move.b	d6,1(a0,d7.w)
	addq.b	#2,snd_head		; (128 pairs)
	movem.l	(sp)+,d5-d6
	move	(sp)+,ccr
	rts
lb_snd_de:
	move	sr,-(sp)
	move.w	d2,d7
	bra.s	lb_snd_d7
lb_snd_bc:
	move	sr,-(sp)
	move.w	d1,d7
	ror.w	#8,d7
	bra.s	lb_snd_d7
lb_snd_ix:				; (the displacement on the stack, above the return address)
	move	sr,-(sp)
	move.w	d4,d7
	add.w	8(sp),d7
	bra.s	lb_snd_d7
lb_snd_iy:
	move	sr,-(sp)
	move.w	a2,d7
	add.w	8(sp),d7
	bra.s	lb_snd_d7
lb_snd_n:				; (a static address on the stack)
	move	sr,-(sp)
	move.w	8(sp),d7
	bra.s	lb_snd_d7

; The video RAM's stores (gen.py tile_marks): the cell (address & $3FF: the code and colour halves share it) listed
; once in cell_list (cell_dirty: its flag) for the renderer.  Keep everything but d7 and a0, the flags too.
lb_mark_hl:
	move	sr,-(sp)
	move.w	d3,d7
lb_mark_d7:
	and.w	#$3FF,d7
lb_mark_cell:
	lea	cell_dirty,a0		; (a0: a scratch register of the translated code)
	tst.b	(a0,d7.w)
	bne.s	.out
	st	(a0,d7.w)
	move.l	cell_ptr,a0
	move.w	d7,(a0)+
	move.l	a0,cell_ptr
.out:	move	(sp)+,ccr
	rts
lb_mark_de:
	move	sr,-(sp)
	move.w	d2,d7
	bra.s	lb_mark_d7
lb_mark_bc:
	move	sr,-(sp)
	move.w	d1,d7
	ror.w	#8,d7
	bra.s	lb_mark_d7
lb_mark_ix:				; (the displacement on the stack, above the return address)
	move	sr,-(sp)
	move.w	d4,d7
	add.w	8(sp),d7
	bra.s	lb_mark_d7
lb_mark_iy:
	move	sr,-(sp)
	move.w	a2,d7
	add.w	8(sp),d7
	bra.s	lb_mark_d7
lb_mark_n:				; (a static address on the stack)
	move	sr,-(sp)
	move.w	8(sp),d7
	bra.s	lb_mark_d7
lb_mark_all:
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
	; both joysticks play (the players take turns): left 0, down 1, right 2, up 3, fire 4
	move.b	joy1_state,d1
	bsr	.joy
	move.b	d0,p1_joy
	move.b	joy0_state,d1
	bsr	.joy
	or.b	d0,p1_joy
	bsr	compose_inputs
	bra	.again
.joy:	moveq	#0,d0
	btst	#2,d1			; left
	beq.s	.j1
	bset	#0,d0
.j1:	btst	#1,d1			; down
	beq.s	.j2
	bset	#1,d0
.j2:	btst	#3,d1			; right
	beq.s	.j3
	bset	#2,d0
.j3:	btst	#0,d1			; up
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

; scancode, SYS bits (coin 1 = 0: the NMI, coin 2 = 1: the IRQ), P1 bits (left 0, down 1, right 2, up 3, start 1 = 5,
; start 2 = 6), unused.  (The joysticks' fire sets P1 bit 4, which the program never reads.)
key_table:
	dc.b	$4b,$00,$01,$00		; left
	dc.b	$50,$00,$02,$00		; down
	dc.b	$4d,$00,$04,$00		; right
	dc.b	$48,$00,$08,$00		; up
	dc.b	$02,$00,$20,$00		; 1 = start 1
	dc.b	$03,$00,$40,$00		; 2 = start 2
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

; `ld a,r` (the refresh register): a pseudo random byte; the reference (machine.LadyBugPort.rnd) has the same.
z80_rnd:
	move.w	rnd_state,d7
	lsr.w	#1,d7
	bcc.s	.no
	eor.w	#$B400,d7
.no:	move.w	d7,rnd_state
	move.b	d7,d0
	rts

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

; The Z80's 64 KB (a6 = its address 0, signed offsets): $8000-$FFFF (IY / F' / I at $8E00-$8E04: gen.py, the inputs at
; $9000-$9003, the sound chips' stores at $B000-$CFFF, the video RAM at $D000, IN2 at $E000) first, then the ROM at
; $0000-$5FFF, the RAM at $6000-$6FFF, the sprite RAM at $7000-$73FF.
	cnop	0,4
g_block:	dcb.b	$8000,0
	incbin	"ladybug.rom"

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
hook_resume:	ds.l	1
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
vbl_phase:	ds.b	1
render_skips:	ds.b	1
frame_dirty:	ds.b	1		; an arcade frame ran since the last picture
snd_head:	ds.b	1
	even
cell_ptr:	ds.l	1		; the end of cell_list (render_tiles empties it)
cell_list:	ds.w	1024		; the video RAM cells written since the renderer looked (lb_mark_*), once each
cell_dirty:	ds.b	1024		; their flags
tiles_all:	ds.b	1		; (a block copy into the video RAM: every cell)
	even
snd_ring:	ds.b	256		; the SN76489 bytes (the last 128: chip, byte)
rnd_state:	ds.w	1
lb_steps:	ds.w	1		; the path search's checks in this frame (BUDGET)
lb_vb:		ds.b	1		; the blank (the hooks' phase)
lb_sys:		ds.b	1		; the coins (active low: bit 0 coin 1, bit 1 coin 2), set by the VBL
lb_p1:		ds.b	1		; P1 (active low: IN0's bits), set by the VBL
lb_coins:	ds.b	1		; the coins pressed at the last frame's start (active high)
lb_irq_line:	ds.b	1		; coin 2's IRQ, held until the program enables interrupts
lb_nmi:		ds.b	1
z80_iff:	ds.b	1		; the IRQ gate (ei / di)
	even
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
