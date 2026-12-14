; Galaxian (Namco, 1979) for the Atari STE: the main Z80 program translated (tools/gen.py -> build/galaxian/
; code_main.s), the picture drawn by the Galaxian family's renderer (gxrender.s).  After Pooyan's runtime
; (games/pooyan/src/pooyan.s).
;
; The schedule (machine.GalaxianPort): the foreground is a task loop; its idle hook ($2017) is reached after one idle
; pass with an empty queue.  There the runtime draws the picture when due, waits for the next arcade frame and
; delivers the NMI (when $7001 allows it) with TOKEN as its return address.  When the NMI handler returns
; (z80_nmi_ret), the foreground goes on after the hook (jr $200A).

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
JP1_LEFT = $01<<JP_SH1
JP1_RIGHT = $02<<JP_SH1
JP1_UP = $04<<JP_SH1
JP1_DOWN = $08<<JP_SH1
JP1_B1 = $10<<JP_SH1			; (pad A, B, C: fire)
JP1_B2 = $10<<JP_SH1
JP1_B3 = $10<<JP_SH1
JP2_LEFT = $01<<JP_SH2
JP2_RIGHT = $02<<JP_SH2
JP2_UP = $04<<JP_SH2
JP2_DOWN = $08<<JP_SH2
JP2_B1 = $10<<JP_SH2
JP2_B2 = $10<<JP_SH2
JP2_B3 = $10<<JP_SH2
JP_START1 = $08<<24
JP_START2 = $10<<24
JP_COIN1 = $01<<24
JP_COIN2 = $02<<24
	include	"jagpad.s"
	include	"ikbd.s"

; The Z80's 64 KB: a6 = g_block + $8000 = Z80 address 0 (signed word offsets: $8000-$FFFF lie below a6).
G_Z80 = g_block+$8000
Z_RAM = g_block-$8000			; + a Z80 address >= $8000
TOKEN = $0080				; $8000 on the Z80 stack, byte swapped (gen.py / machine.py TOKEN)
IO_IN0 = Z_RAM+$8100			; what the reads of IN0, IN1, IN2 and the watchdog give (gen.py IN_BASE): active high
IO_IN1 = Z_RAM+$8101
IO_IN2 = Z_RAM+$8102
IO_WDOG = Z_RAM+$8103
NMI_EN = G_Z80+$7001			; bit 0: the NMI enable
STARS_EN = G_Z80+$7004			; bit 0: the stars
STAR_POS = 28*512+1098			; the beam position taken for the enabling write (machine.GalaxianPort.STAR_POS)
	ifnd DIP0
DIP0 = $00				; IN0 bits 5-7: upright, no service
	endc
	ifnd DIP1
DIP1 = $00				; IN1 bits 6-7: 1 coin 1 credit
	endc
	ifnd DIP2
DIP2 = $04				; IN2: bonus 7000, 3 lives
	endc
; the renderer's game (gxrender.s)
GX_OBJ = G_Z80+$5800			; the object RAM
GX_VRAM = G_Z80+$5000			; the video RAM
GX_FROG = 0
GX_STARS = 1				; Galaxian's scrolling stars
GX_BULLETS = 1				; Galaxian's shells (white) and missile (yellow), 4 pixels
GX_SCRBG = 0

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
	move.b	#DIP0,IO_IN0		; nothing pressed, MAME's default DIP switches
	move.b	#DIP1,IO_IN1
	move.b	#DIP2,IO_IN2
	endc
	move.b	#$FF,IO_WDOG		; (the watchdog's read: the bus floats high)
	move.b	#$FF,sys_now
	move.b	#$FF,p1_now
	move.b	#$FF,p2_now
	move.b	#$FF,in_sys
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
	ifnd SIM
	bsr	jagpad_poll
	jp_merge	in_sys,sys_now,0
	jp_merge	in_p1,p1_now,1
	jp_merge	in_p2,p2_now,2
	ifd AUTOPLAY				; (benchmark build: coin, start and random-ish play, period 4000 frames)
	moveq	#0,d0
	move.w	isr_count,d0
	divu	#4000,d0
	swap	d0
	cmp.w	#700,d0
	blo.s	.ap1
	cmp.w	#704,d0
	bhs.s	.ap1
	move.b	#$FE,sys_now			; coin 1
.ap1:	cmp.w	#760,d0
	blo.s	.ap2
	cmp.w	#764,d0
	bhs.s	.ap2
	move.b	#$F7,sys_now			; start 1
.ap2:	cmp.w	#840,d0
	blo.s	.ap3
	lsr.w	#5,d0
	and.w	#7,d0
	lea	ap_dirs(pc),a0
	move.b	(a0,d0.w),d0
	btst	#1,frame_counter+3
	beq.s	.ap4
	and.b	#$EF,d0				; fire every other pair of frames
.ap4:	move.b	d0,p1_now
.ap3:
	endc
	bsr	arcade_inputs
	endc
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
ap_dirs:	dc.b	$FE,$FA,$FE,$FC,$FD,$F5,$FD,$FF	; (active low: left 0, right 1, fire 4)
	endc

; arcade_inputs: the active-low bytes (keyboard, joysticks, pads: sys_now, p1_now, p2_now) as IN0 and IN1 (active
; high): IN0 coin 1 / 2 (bits 0-1), left, right, fire (bits 2-4: either player, the upright cabinet's one control
; panel), IN1 start 1 / 2 (bits 0-1), the second control (bits 2-4, the cocktail table's), the DIP switches added.
arcade_inputs:
	movem.l	d2-d3,-(sp)
	move.b	sys_now,d0
	not.b	d0
	move.b	p1_now,d1
	and.b	p2_now,d1
	not.b	d1			; (either player)
	moveq	#3,d2
	and.b	d0,d2			; coins
	moveq	#3,d3
	and.b	d1,d3
	add.b	d3,d3
	add.b	d3,d3
	or.b	d3,d2			; left, right
	moveq	#$10,d3
	and.b	d1,d3
	or.b	d3,d2			; fire
	or.b	#DIP0,d2
	move.b	d2,IO_IN0
	lsr.b	#3,d0
	and.b	#3,d0			; starts
	move.b	p2_now,d1
	not.b	d1
	moveq	#3,d3
	and.b	d1,d3
	add.b	d3,d3
	add.b	d3,d3
	or.b	d3,d0
	and.b	#$10,d1
	or.b	d1,d0
	or.b	#DIP1,d0
	move.b	d0,IO_IN1
	movem.l	(sp)+,d2-d3
	rts

; ------------------------------------------------------------------------------
; The idle hook (gen.py HOOKS: $2017, d7 = the pc; reached only after an idle pass with an empty queue, once an
; arcade frame): the stars' enable looked at (its rising edge sets their origin: machine.GalaxianPort), the picture
; drawn when due, the next arcade frame awaited, and the NMI delivered with TOKEN as its return address when $7001
; allows it.  Its return (z80_nmi_ret) continues after the hook (hook_resume: jr $200A).  Without the NMI the frame
; passes and the foreground goes on.
; ------------------------------------------------------------------------------

z80_hook:
	movem.l	d0-d7/a0-a6,-(sp)
	moveq	#1,d0
	and.b	STARS_EN,d0
	cmp.b	gx_stars_on,d0
	beq.s	.st
	move.b	d0,gx_stars_on
	beq.s	.st
	move.l	#131071-STAR_POS,gx_star_org	; (machine.GalaxianPort.stars_enabled_now: this frame's picture)
.st:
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
	subq.l	#1,gx_star_org		; (the stars' origin one step back a frame)
	bpl.s	.so
	add.l	#131071,gx_star_org
.so:	btst	#0,NMI_EN		; the NMI enable
	bne.s	.nmi
	movem.l	(sp)+,d0-d7/a0-a6	; (no NMI: the frame passes)
	rts
.nmi:	movem.l	(sp)+,d0-d7/a0-a6
	move.l	(sp)+,hook_resume	; (the continuation: after the NMI)
	move.w	#TOKEN,-(a5)
	jmp	Z0066
z80_nmi_ret:
	move.l	hook_resume,-(sp)
	rts

	ifd PLAYBACK
; The recorded play (build/pooyan/play_inputs.bin; engine/playbot.py: runs of count, SYSTEM, P1, a count of 0 at the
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
	move.b	pb_sys,IO_IN0		; (the arcade's IN0 and IN1 as recorded)
	move.b	pb_p1,IO_IN1
	rts
	endc

; The video RAM's stores (gen.py tile_marks): the cell (address & $3FF) listed once in cell_list (cell_dirty: its flag)
; for the renderer.  Keep everything but d7 and a0 (the translator's scratch registers), the flags too.
gx_mark_hl:
	move	sr,-(sp)
	move.w	d3,d7
gx_mark_d7:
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
gx_mark_de:
	move	sr,-(sp)
	move.w	d2,d7
	bra.s	gx_mark_d7
gx_mark_bc:
	move	sr,-(sp)
	move.w	d1,d7
	ror.w	#8,d7
	bra.s	gx_mark_d7
gx_mark_ix:				; (the displacement on the stack, above the return address)
	move	sr,-(sp)
	move.w	d4,d7
	add.w	8(sp),d7
	bra.s	gx_mark_d7
gx_mark_iy:
	move	sr,-(sp)
	move.w	a2,d7
	add.w	8(sp),d7
	bra.s	gx_mark_d7
gx_mark_n:				; (a static address: the cell on the stack)
	move	sr,-(sp)
	move.w	8(sp),d7
	bra.s	gx_mark_d7
gx_mark_all:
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
	; joystick 1 (port 1) plays player 1, joystick 0 player 2: left 0, right 1, up 2, down 3, fire 4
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
	bset	#0,d0
.j1:	btst	#3,d1			; right
	beq.s	.j2
	bset	#1,d0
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

; scancode, SYSTEM bits (coin 1 = 0, coin 2 = 1, start 1 = 3, start 2 = 4), P1 bits (left 0, right 1, up 2, down 3,
; fire 4), P2 bits (active low in in_sys / in_p1 / in_p2; arcade_inputs makes the arcade's IN0 / IN1)
key_table:
	dc.b	$4b,$00,$01,$00		; left
	dc.b	$4d,$00,$02,$00		; right
	dc.b	$48,$00,$04,$00		; up
	dc.b	$50,$00,$08,$00		; down
	dc.b	$39,$00,$10,$00		; space = fire
	dc.b	$1d,$00,$10,$00		; control = fire
	dc.b	$2c,$00,$10,$00		; Z = fire
	dc.b	$02,$08,$00,$00		; 1 = start 1
	dc.b	$03,$10,$00,$00		; 2 = start 2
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

	include	"gxrender.s"
	ifnd NOSOUND
	include	"galsound.s"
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

; The Z80's 64 KB (a6 = its address 0, signed offsets): $8000-$FFFF (unmapped: the input bytes at $8100-$8103, IY /
; F' / I at $81F0-$81F4: gen.py) first, then the ROM at $0000-$27FF and the RAM, video RAM, object RAM and I/O image.
	cnop	0,4
g_block:	dcb.b	$8000,0
	incbin	"galaxian.rom"
	dcb.b	$8000-$2800,0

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
gx_stars_on:	ds.b	1		; $7004 bit 0 as the hook saw it last
	even
gx_star_org:	ds.l	1		; the stars' origin: the generator's step at raw (0, 0) in this frame's picture
cell_ptr:	ds.l	1		; the end of cell_list (render_tiles empties it)
cell_list:	ds.w	1024		; the video RAM cells written since the renderer looked (gx_mark_*), once each
cell_dirty:	ds.b	1024		; their flags
tiles_all:	ds.b	1		; (a block copy into the video RAM: every cell)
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
sys_now:	ds.b	1		; (the VBL's merge of keyboard, joysticks and pads: active low)
p1_now:		ds.b	1
p2_now:		ds.b	1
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
