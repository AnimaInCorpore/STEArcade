; R-Type (Irem M72) for the Atari STE.
;
; The translated main CPU program and its runtime: core.s (tools/gen.py, engine/v30x.py).  The port starts from the
; reference's state after the boot (tools/snapshot.py: build/rtype/snapshot.bin); the boot is not translated.
;
; SIM: the build the tests drive (tools/logic_test.py): the harness writes the reference's state into the image and the
; context, sets in_ports and calls port_frame once an arcade frame.
; Otherwise the program: the snapshot loaded, then in turn arcade frames (port_frame: the VBL interrupt's handler - the
; game's logic - then the raster interrupt's) and pictures (video.s m72_sync, then the renderer: render.s, the shared
; engine/rt/m72render.s, the centred 320-pixel window).  Time: the arcade runs at 55.02 Hz; the STE runs one arcade frame
; a VBL (50 Hz: the game 9% slower - the user's choice 2026-10-30, the logic's cost; -D TICK55: 11 per 10 fields, the
; arcade's pace) into `ticks`.  The logic runs one arcade frame per tick when it keeps up (it
; does not: ~100k cycles a frame, the picture ~1M); a picture after every PIC_EVERY-th arcade frame (or when no tick
; is waiting); arcade frames the logic falls behind by more than MAX_BEHIND are dropped (the game slows down, its
; pace stays even).  Game speed first (the user, 2026-11-01): PIC_EVERY 8, MAX_BEHIND 12 - the logic at full rate
; where it fits, the pictures in the time left (2 / 3 before: more pictures, the game slower).  In heavy scenes at
; least a picture every PIC_VBLS fields (the user, 2026-11-02: 3, a steady 50/3 per second; the game slows instead): after
; each heavy arcade frame (its time's estimate above HEAVY, half a field), a picture now when one more frame and the
; picture would end after the field PIC_VBLS after the
; last flip (pic_due: the time from MFP Timer D running free, 81 us ticks, and the VBLs; the frame's and the picture's
; times their recent maxima).  PIC_VBLS 0: off.  DEBUG writes separate logic/picture counters to COUNTERS.BIN on quitting.
; The display: the renderer's buffers, engine/rt/borders.s (top and bottom border open, the picture's palette and the
; status bar's own screen and palette: BD_HUD, BD_VSWITCH).  Sound: none yet (the sound latch's bytes are kept in core.s' ring).
; Untranslated code reached: CRASH.TXT "BADPC xxxxx" (the linear address), back to the desktop.

KEY_ESC = $01
    ifd STAGE
      ifnd SPRITE_LIST
SPRITE_LIST = 1				; (STAGE: the stage renderer, src/stage.s: the objects' records, src/natives.s)
      endc
    endc
    ifnd SIM
      ifnd FADE_EXACT
FADE_SNAP = 1				; (src/natives.s: the palette fades left out)
      endc
PIC_TOP = 9				; the picture's first displayed line (256 lines: 9 .. 264)
TA_DATA = 98
TA_NOPS = 84
PIC_LINES = 256
BD_PALETTE = 1
BD_HUD = 1
BD_VSWITCH = 1			; (the status bar: its own screen and palette from its first line, borders.s)
      ifnd MAX_BEHIND
MAX_BEHIND = 12				; (ticks behind before arcade frames are dropped: the game slows)
      endc
      ifnd PIC_EVERY
PIC_EVERY = 8				; (arcade frames a picture at most; game speed first, the user 2026-11-01: a picture
      endc				; when the logic has caught up, at least every 8 arcade frames)
      ifnd PIC_VBLS
PIC_VBLS = 3				; (fields between pictures at most, where the picture itself fits: the game slows)
      endc
      ifnd EST_DECAY
EST_DECAY = 4				; (the time estimates: the recent maximum, losing 1 / 2^EST_DECAY a sample; 2026-11-02 stage 2:
					; 1 - 87% / 15.1 pictures a second, 4: 77% / 19.2 - the user: at least 50/3)
      endc
TPF = 245				; (Timer D ticks a field: 2.4576 MHz / 200, 19.97 ms)
      ifnd HEAVY
HEAVY = 0				; (a heavy logic frame: its estimate above HEAVY ticks; 0: every frame - the user: at
					; least 50/3; TPF/2 kept stage 1 at 85% / 19.8, 2 and 8 at 13.2 pictures a second)
      endc
; the pads (engine/rt/jagpad.s): SYSTEM (IN1), P1 (IN0 low), P2 (IN0 high) bits as in key_table (bytes 0-2)
JP_SH1 = 16
JP_SH2 = 8
JP1_RIGHT = $01<<JP_SH1
JP1_LEFT = $02<<JP_SH1
JP1_DOWN = $04<<JP_SH1
JP1_UP = $08<<JP_SH1
JP1_B1 = $80<<JP_SH1			; (pad A: fire)
JP1_B2 = $40<<JP_SH1			; (pad B: the Force)
JP1_B3 = 0
JP2_RIGHT = $01<<JP_SH2
JP2_LEFT = $02<<JP_SH2
JP2_DOWN = $04<<JP_SH2
JP2_UP = $08<<JP_SH2
JP2_B1 = $80<<JP_SH2
JP2_B2 = $40<<JP_SH2
JP2_B3 = 0
JP_START1 = $01<<24
JP_START2 = $02<<24
JP_COIN1 = $04<<24
JP_COIN2 = $08<<24
	include	"ikbd.s"
	include	"game_borders.s"
	include	"jagpad.s"
shown_pal = m72r_vbl_pal
hud_pal = m72r_vbl_hpal
hud_top = m72r_vbl_htop
hud_bot = m72r_vbl_hbot
    endc

; (the image's tail first in the BSS: it follows the ROM, the last thing in the data section; core.s init_image)
	section bss,bss
v30_tail:	ds.b	$A0000

	section text,code
start:
	clr.l	-(sp)
	move	#$20,-(sp)
	trap	#1
	addq	#6,sp
	move.l	d0,old_ssp
	lea	own_stack_top,sp
	bsr	init_image
    ifd SIM
      ifd STAGE
	bsr	m72r_init		; (logic_test --render)
      endc
sim_wait:
	bra.s	sim_wait
    else
	bsr	snapshot_load
    ifnd STAGE
	bsr	m72_sync_all
    endc
	bsr	m72r_init
	bsr	init_hardware
main_loop:
	tst.b	quit_flag
	bne	.quit
	tst.b	ticks
	beq.s	main_loop
	cmp.b	#MAX_BEHIND,ticks	; (behind: drop arcade frames)
	bls.s	.go
	move.b	#MAX_BEHIND,ticks
	addq.l	#1,cnt_dropped
.go:	subq.b	#1,ticks
    ifd PLAYBACK
	bsr	play_next
    endc
	move.b	#1,main_state
    if PIC_VBLS
	bsr	clock
	movem.w	d0-d1,-(sp)
    endc
	bsr	port_frame
    if PIC_VBLS
	lea	est_logic,a0		; (the frame's time: its recent maximum)
	bsr	estimate
    endc
	move.b	#3,main_state
	addq.l	#1,cnt_logic
	addq.b	#1,since_pic		; a picture after every PIC_EVERY-th arcade frame, or when the logic caught up
	cmp.b	#PIC_EVERY,since_pic
	bhs.s	.pic
	tst.b	ticks
    if PIC_VBLS
	beq.s	.pic
	bsr	pic_due			; (heavy scenes: a picture now when one more arcade frame could miss PIC_VBLS)
	bne.s	.pic
	bra	main_loop
    else
	bne	main_loop
    endc
.pic:	clr.b	since_pic
    ifnd STAGE
	bsr	m72_sync
    endc
	move.b	#2,main_state
    if PIC_VBLS
	bsr	clock
	movem.w	d0-d1,-(sp)
    endc
	bsr	m72r_frame
    if PIC_VBLS
	lea	est_pic,a0
	bsr	estimate
    endc
	clr.b	main_state
	bra	main_loop
.quit:	bsr	restore_hardware
	bsr	write_counters
	ifd	DEBUG
	bsr	bd_report		; (BORDERS.BIN: the frames and events the border code had to correct)
	endc
	move.l	old_ssp,-(sp)
	move	#$20,-(sp)
	trap	#1
	addq	#6,sp
	clr	-(sp)
	trap	#1

; ---- the snapshot (tools/snapshot.py) ----
snapshot_load:
	lea	snapshot,a0
	lea	v30_image+$40000,a1	; the work RAM
	move.w	#$4000/4-1,d0
	bsr	.copy
	lea	v30_image+$C0000,a1	; the sprite RAM
	move.w	#$400/4-1,d0
	bsr	.copy
	lea	v30_image+$C8000,a1	; the palettes
	move.w	#$C00/4-1,d0
	bsr	.copy
	lea	v30_image+$CC000,a1
	move.w	#$C00/4-1,d0
	bsr	.copy
	lea	v30_image+$D0000,a1	; the video RAMs
	move.w	#$4000/4-1,d0
	bsr	.copy
	lea	v30_image+$D8000,a1
	move.w	#$4000/4-1,d0
	bsr	.copy
	lea	m72_spritebuf,a1
	move.w	#$400/4-1,d0
	bsr	.copy
	lea	ctx_main,a6
	move.l	(a0)+,V30_SEG(a6)	; DS1 PS SS DS0
	move.l	(a0)+,V30_SEG+4(a6)
	move.w	(a0)+,d0
	move.b	d0,V30_IE(a6)
	move.w	(a0)+,d0
	move.b	d0,V30_DF(a6)
	move.w	(a0)+,d0
	move.b	d0,V30_PB(a6)
	move.w	(a0)+,d0
	move.b	d0,V30_AX(a6)
	lea	R_D0(a6),a1		; AW CW DW BW IX IY BP (d0-d6)
	moveq	#7-1,d1
.r:	moveq	#0,d0
	move.w	(a0)+,d0
	move.l	d0,(a1)+
	dbf	d1,.r
	moveq	#0,d1			; the bases: a2 DS1, a3 DS0, a4 SS, a5 SS:SP
	move.w	V30_SEG(a6),d1
	lsl.l	#4,d1
	add.l	#v30_image,d1
	move.l	d1,R_A2(a6)
	moveq	#0,d1
	move.w	V30_SEG+6(a6),d1
	lsl.l	#4,d1
	add.l	#v30_image,d1
	move.l	d1,R_A2+4(a6)
	moveq	#0,d1
	move.w	V30_SEG+4(a6),d1
	lsl.l	#4,d1
	add.l	#v30_image,d1
	move.l	d1,R_A2+8(a6)
	moveq	#0,d0
	move.w	(a0)+,d0		; SP
	add.l	d1,d0
	move.l	d0,R_A2+12(a6)
	move.w	(a0)+,R_SR(a6)
	move.l	(a0)+,m72_scroll
	move.l	(a0)+,m72_scroll+4
	move.l	m72_scroll,m72_scroll_vbl
	move.l	m72_scroll+4,m72_scroll_vbl+4
	move.w	(a0)+,m72_raster
	move.w	(a0)+,m72_port02
	rts
.copy:	move.l	(a0)+,(a1)+
	dbf	d0,.copy
	rts

; untranslated code reached (core.s main_badpc: badpc = the linear address): CRASH.TXT "BADPC xxxxx", the desktop
port_crash:
	move	#$2700,sr
	lea	own_stack_top,sp
	bsr	restore_hardware
	lea	crash_pc,a1
	move.l	badpc,d0
	moveq	#5-1,d2
	add.w	#5,a1
.h:	moveq	#15,d1
	and.w	d0,d1
	move.b	.digits(pc,d1.w),-(a1)
	lsr.l	#4,d0
	dbf	d2,.h
	clr.w	-(sp)
	pea	.name(pc)
	move.w	#$3C,-(sp)		; Fcreate
	trap	#1
	addq.l	#8,sp
	tst.w	d0
	bmi.s	.out
	move.w	d0,-(sp)
	pea	crash_text
	pea	crash_end-crash_text
	move.w	d0,-(sp)
	move.w	#$40,-(sp)		; Fwrite
	trap	#1
	lea	12(sp),sp
	move.w	#$3E,-(sp)		; Fclose
	trap	#1
	addq.l	#4,sp
.out:	bsr	write_counters
	move.l	old_ssp,-(sp)
	move	#$20,-(sp)
	trap	#1
	addq	#6,sp
	clr	-(sp)
	trap	#1
.digits:	dc.b	"0123456789ABCDEF"
.name:	dc.b	"CRASH.TXT",0
	even

; COUNTERS.BIN (longs): VBLs, arcade frames run, pictures drawn, arcade frames dropped, pictures skipped (no free
; buffer), renderer calls without a picture (conversions of a new scene)
write_counters:
	ifd DEBUG
	move.l	m72r_pictures,cnt_pictures
	move.l	m72r_skipped,cnt_skipped
	move.l	m72r_lates,cnt_lates
	ifd	STAGE
	move.l	st_nlog,cnt_x
	move.l	st_nlogl,cnt_x+4
	move.l	st_nrectw,cnt_x+8
	move.l	st_nfull,cnt_x+12
	endc
	clr.w	-(sp)
	pea	.name(pc)
	move.w	#$3C,-(sp)		; Fcreate
	trap	#1
	addq.l	#8,sp
	tst.w	d0
	bmi.s	.r
	move.w	d0,-(sp)
	lea	start(pc),a0
	move.l	a0,cnt_base
	pea	cnt_vbls
	pea	128.w
	move.w	d0,-(sp)
	move.w	#$40,-(sp)		; Fwrite
	trap	#1
	lea	12(sp),sp
	move.w	#$3E,-(sp)		; Fclose (the handle is on the stack)
	trap	#1
	addq.l	#4,sp
.r:	rts
.name:	dc.b	"COUNTERS.BIN",0
	even
	else
	rts
	endc

; ---- the hardware: the VBL (borders, the picture, the ticks, the pads), the timers (borders.s), the ACIA (keys,
; joysticks) ----
; the main loop's clock: d0.w = the VBL count (low word), d1.w = Timer D ticks since that VBL
clock:	move.w	cnt_vbls+2,d0
	moveq	#0,d1
	move.b	td_vbl,d1
	sub.b	$fffffa25.w,d1		; (Timer D counts down)
	cmp.w	cnt_vbls+2,d0
	bne.s	clock
	rts

; (sp+4).w / (sp+6).w: a clock reading -> the time since, in ticks; the estimate at a0: the larger of the time and
; 15/16 of the estimate; the reading popped
estimate:
	bsr.s	clock
	sub.w	4(sp),d0		; fields
	cmp.w	#8,d0
	bls.s	.f
	moveq	#8,d0
.f:	mulu	#TPF,d0
	add.w	d1,d0
	sub.w	6(sp),d0
	move.w	(a0),d1
	move.w	d1,d2
	lsr.w	#EST_DECAY,d2
	sub.w	d2,d1
	cmp.w	d1,d0
	bls.s	.k
	move.w	d0,d1
.k:	move.w	d1,(a0)
	move.l	(sp)+,(sp)		; (the return address over the reading)
	rts

; Z clear: a picture is due - one more arcade frame and the picture would end after PIC_VBLS fields after the last
; flip (or the coming one: a picture ready)
pic_due:
	cmp.w	#HEAVY,est_logic	; (heavy logic frames only, the user 2026-11-02: else the game's speed first)
	bhi.s	.hv
	moveq	#0,d0
	rts
.hv:	bsr.s	clock
	sub.w	flip_vbl,d0		; the fields since the flip
	tst.b	m72r_ready
	beq.s	.n
	moveq	#-1,d0			; (the flip at the next VBL)
.n:	cmp.w	#8,d0
	ble.s	.c
	moveq	#8,d0
.c:	muls	#TPF,d0
	add.w	d1,d0
	add.w	est_logic,d0
	add.w	est_pic,d0
	cmp.w	#PIC_VBLS*TPF-6,d0	; (a margin: 0.5 ms)
	sgt	d0
	tst.b	d0
	rts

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
	lea	$fffffa07.w,a0
	lea	old_mfp,a1
	moveq	#$21-$07,d0		; (the MFP's registers $fffffa07-$fffffa21, odd bytes)
.mfp:	move.b	(a0),(a1)+
	addq.l	#2,a0
	subq.w	#2,d0
	bpl.s	.mfp
	move.l	$68.w,old_hbl
	move.l	$70.w,old_vbl
	move.l	$118.w,old_acia
	move.l	$120.w,old_timer_b
	move.l	$134.w,old_timer_a
	clr.b	$fffffa07.w
	clr.b	$fffffa09.w
	clr.b	$fffffa13.w
	clr.b	$fffffa15.w
	bclr	#3,$fffffa17.w		; (automatic end of interrupt)
	moveq	#0,d1			; Timer D (the serial clock; no interrupt): its reload value kept - the largest of
	moveq	#63,d2			; 64 reads - then free running, 2.4576 MHz / 200, 256 counts (main loop clock)
.tdr:	move.b	$fffffa25.w,d0
	cmp.b	d1,d0
	bls.s	.tdn
	move.b	d0,d1
.tdn:	dbf	d2,.tdr
	move.b	d1,old_tdd
	and.b	#$F0,$fffffa1d.w
	clr.b	$fffffa25.w
	or.b	#7,$fffffa1d.w
	clr.b	$fffffa19.w
	clr.b	$fffffa1b.w
	moveq	#0,d0
	movem.l	d0,$ffff8240.w
	clr.b	$ffff8260.w		; (low resolution, 50 Hz)
	move.b	#2,$ffff820a.w
	move.l	#hbl,$68.w
	move.l	#vbl,$70.w
	move.l	#acia_isr,$118.w
	move.l	#timer_b,$120.w
	move.l	#timer_a,$134.w
	bset	#0,$fffffa07.w		; Timer B
	bset	#0,$fffffa13.w
	bset	#5,$fffffa07.w		; Timer A
	bset	#5,$fffffa13.w
	bset	#6,$fffffa09.w		; ACIA
	bset	#6,$fffffa15.w
	ifd	PROF
	move.l	$114.w,old_timer_c	; (PROF: Timer C samples the main loop's state every ~3200 cycles)
	move.l	#prof_timer_c,$114.w
	and.b	#$8F,$fffffa1d.w
	move.b	#61,$fffffa23.w
	or.b	#$30,$fffffa1d.w	; (/16)
	bset	#5,$fffffa09.w
	bset	#5,$fffffa15.w
	endc
.w1:	btst	#1,$fffffc00.w
	beq.s	.w1
	move.b	#$14,$fffffc02.w	; joystick events
	ikbd_interrogate		; (ikbd.s: what port 0 holds at the start)
	bsr	jagpad_init		; (the STE pads: absent on a plain ST)
	move	#$2300,sr
	rts

restore_hardware:
	move	#$2700,sr
	jsr bd_game_restore
	ifd	PROF
	move.l	old_timer_c,$114.w
	endc
	clr.b	$fffffa19.w
	clr.b	$fffffa1b.w
	and.b	#$F0,$fffffa1d.w	; (Timer D's reload value back; its control with the MFP's registers)
	move.b	old_tdd,$fffffa25.w
	lea	old_mfp,a0
	lea	$fffffa07.w,a1
	moveq	#$21-$07,d0
.mfp:	move.b	(a0)+,(a1)
	addq.l	#2,a1
	subq.w	#2,d0
	bpl.s	.mfp
	move.l	old_hbl,$68.w
	move.l	old_vbl,$70.w
	move.l	old_acia,$118.w
	move.l	old_timer_b,$120.w
	move.l	old_timer_a,$134.w
	movem.l	old_palette,d0-d7
	movem.l	d0-d7,$ffff8240.w
	move.b	old_res,$ffff8260.w
	move.b	old_hz,$ffff820a.w
	move.b	old_linewid,$ffff820f.w
	move.b	old_fine,$ffff8265.w
	move.b	old_screen+1,$ffff8201.w
	move.b	old_screen+2,$ffff8203.w
	move.b	old_screen+3,$ffff820d.w
.w1:	btst	#1,$fffffc00.w
	beq.s	.w1
	move.b	#$08,$fffffc02.w	; mouse again
	move	#$2300,sr
	rts

hbl:	rte

	ifd	PROF
prof_timer_c:
	movem.l	d0/a0,-(sp)
	moveq	#0,d0
	move.b	main_state,d0
	lsl.w	#2,d0
	lea	cnt_state,a0
	addq.l	#1,(a0,d0.w)
	addq.l	#1,cnt_samples
	movem.l	(sp)+,d0/a0
	rte
	endc

; the VBL: borders.s' events, the picture published last, the pads, the ticks (one a field; TICK55: 11 per 10 fields)
vbl:	move.b	$fffffa25.w,td_vbl	; (Timer D at the VBL: main loop times, clock)
	borders_vbl
	tst.b	m72r_ready		; (flip_vbl: the VBL count after a flip - m72r_vbl shows a ready picture)
	beq.s	.shw
    ifd DEBUG
	movem.l	d0/a0,-(sp)		; (the gaps between flips: 1, 2, 3, more fields)
	move.w	cnt_vbls+2,d0
	addq.w	#1,d0
	sub.w	flip_vbl,d0
	subq.w	#1,d0
	cmp.w	#3,d0
	bls.s	.gp
	moveq	#3,d0
.gp:	lsl.w	#2,d0
	lea	cnt_gaps,a0
	addq.l	#1,(a0,d0.w)
	movem.l	(sp)+,d0/a0
    endc
	move.w	cnt_vbls+2,flip_vbl
	addq.w	#1,flip_vbl
.shw:	bsr	m72r_vbl
	bsr	bd_hud_plan
	movem.l	d0-d2,-(sp)
	bsr	jagpad_poll
	bsr	compose
	movem.l	(sp)+,d0-d2
	addq.l	#1,cnt_vbls
	ifd DEBUG
	ifnd PROF
	movem.l	d0/a0,-(sp)		; (the main loop's state at this VBL: a sampled profile)
	moveq	#0,d0
	move.b	main_state,d0
	lsl.w	#2,d0
	lea	cnt_state,a0
	addq.l	#1,(a0,d0.w)
	movem.l	(sp)+,d0/a0
	endc
	endc
	cmp.b	#32,ticks
	bhs.s	.r
	addq.b	#1,ticks
    ifd TICK55
	addq.b	#1,tick_phase		; (TICK55: the arcade's 55.02 Hz - 11 arcade frames per 10 fields)
	cmp.b	#10,tick_phase
	blo.s	.r
	clr.b	tick_phase
	addq.b	#1,ticks
    endc
.r:	rte

; Keyboard, joystick 1 (player 1), joystick 0 (the mouse port: player 2): IN0 low byte player 1, high byte player 2
; (right 0, left 1, down 2, up 3, button 2 = the Force 6, button 1 = fire 7), IN1 low byte (start 1 0, start 2 1,
; coin 1 2, coin 2 3), all active low.
acia_isr:
	movem.l	d0-d2/a0,-(sp)
.again:
	ikbd_byte
	lea	key_table,a0
.find:	move.b	(a0),d0
	beq	.again
	cmp.b	d0,d1
	beq.s	.found
	addq	#4,a0
	bra.s	.find
.found:	tst.b	d2
	bmi.s	.release
	move.b	1(a0),d0
	or.b	d0,kbd_sys
	move.b	2(a0),d0
	or.b	d0,kbd_p1
	move.b	3(a0),d0
	or.b	d0,kbd_p2
	bsr	compose
	bra	.again
.release:
	move.b	1(a0),d0
	not.b	d0
	and.b	d0,kbd_sys
	move.b	2(a0),d0
	not.b	d0
	and.b	d0,kbd_p1
	move.b	3(a0),d0
	not.b	d0
	and.b	d0,kbd_p2
	bsr	compose
	bra	.again
.packet_byte:
	clr.b	ikbd_state
	moveq	#0,d2			; joystick bits -> IN0 bits
	btst	#3,d1
	beq.s	.j1
	bset	#0,d2
.j1:	btst	#2,d1
	beq.s	.j2
	bset	#1,d2
.j2:	btst	#1,d1
	beq.s	.j3
	bset	#2,d2
.j3:	btst	#0,d1
	beq.s	.j4
	bset	#3,d2
.j4:	tst.b	d1
	bpl.s	.j5
	bset	#7,d2			; fire
.j5:	cmp.b	#2,d0
	bne.s	.p2
	move.b	d2,joy_p1		; joystick 1 (port 1)
	bra.s	.j6
.p2:	move.b	d2,joy_p2		; joystick 0 (the mouse port)
.j6:	bsr	compose
	bra	.again
.done:
	movem.l	(sp)+,d0-d2/a0
	rte

    ifd PLAYBACK
; PLAYBACK (a bench: tools/play_inputs.py): the inputs of a lock-step test's play by arcade frame - runs of (frames,
; IN0, IN1) - the keyboard and pads ignored; at the table's end the program quits (COUNTERS.BIN: that play alone).
play_next:
	move.l	play_ptr,a0
	tst.w	play_left
	bne.s	.run
	move.w	(a0),play_left
	bne.s	.run
	st	quit_flag		; (the end: no more arcade frames)
	move.w	#1,play_left
	rts
.run:	move.w	2(a0),in_ports
	move.w	4(a0),in_ports+2
	subq.w	#1,play_left
	bne.s	.x
	addq.l	#6,play_ptr
.x:	rts
    endc

; in_ports: IN0 (high byte player 2, low byte player 1), IN1 (low byte the coins and starts), active low
compose:
    ifd PLAYBACK
	rts
    endc
	move.b	kbd_sys,d0
	or.b	jp_in,d0
	not.b	d0
	move.b	d0,in_ports+3
	move.b	kbd_p1,d0
	or.b	joy_p1,d0
	or.b	jp_in+1,d0
	not.b	d0
	move.b	d0,in_ports+1
	move.b	kbd_p2,d0
	or.b	joy_p2,d0
	or.b	jp_in+2,d0
	not.b	d0
	move.b	d0,in_ports
	rts

; scancode, IN1 bits, player 1 bits, player 2 bits
key_table:
	dc.b	$4d,$00,$01,$00		; right
	dc.b	$4b,$00,$02,$00		; left
	dc.b	$50,$00,$04,$00		; down
	dc.b	$48,$00,$08,$00		; up
	dc.b	$39,$00,$80,$00		; space = fire
	dc.b	$1d,$00,$80,$00		; control = fire
	dc.b	$38,$00,$40,$00		; alternate = the Force
	dc.b	$02,$01,$00,$00		; 1 = start 1
	dc.b	$03,$02,$00,$00		; 2 = start 2
	dc.b	$06,$04,$00,$00		; 5 = coin 1
	dc.b	$07,$08,$00,$00		; 6 = coin 2
	dc.b	0,0,0,0
	even
	borders_handlers
	borders_blit_go
	borders_report
	jagpad_text
	jagpad_maps
    endc

	include	"core.s"
	include	"natives.s"
    ifd STAGE
	include	"stage.s"		; (the stage renderer: reads the program's state directly; SIM too: logic_test --render)
    else
      ifnd SIM
	include	"video.s"
	include	"render.s"
      endc
    endc

	section data,data
    ifd PLAYBACK
play_ptr:	dc.l	play_table
play_left:	dc.w	0
play_table:	incbin	"play_inputs.bin"
	even
    endc
    ifnd SIM
snapshot:
	incbin	"snapshot.bin"
	even
black_pal:	dcb.w	16,0
crash_text:	dc.b	"BADPC "
crash_pc:	dc.b	"00000",13,10
crash_end:
	even
    endc
; (last in the data section: the V30 image's ROM, followed by v30_tail)
	even
v30_image:
	incbin	"rom_image.bin"

	section bss,bss
old_ssp:	ds.l	1
old_vbl:	ds.l	1
old_acia:	ds.l	1
old_hbl:	ds.l	1
old_timer_a:	ds.l	1
old_timer_b:	ds.l	1
old_palette:	ds.w	16
old_screen:	ds.l	1
cnt_vbls:	ds.l	1		; (counters: VBLs, arcade frames run, pictures, frames dropped, pictures skipped,
cnt_logic:	ds.l	1		; renderer calls that converted without a picture)
cnt_pictures:	ds.l	1
cnt_dropped:	ds.l	1
cnt_skipped:	ds.l	1
cnt_lates:	ds.l	1
cnt_state:	ds.l	16		; (DEBUG: VBLs that found the main loop waiting / in the logic / drawing / between;
					; 4-9: the stage renderer's phases, src/stage.s ST_PHASE)
cnt_base:	ds.l	1		; (DEBUG: the program's text address)
cnt_samples:	ds.l	1		; (PROF: the Timer C samples)
cnt_x:		ds.l	4		; (STAGE: pens looked up, scene checks, colour rows made, scene switches)
cnt_gaps:	ds.l	4		; (DEBUG: the gaps between shown pictures: 1, 2, 3, more than 3 fields)
old_timer_c:	ds.l	1
main_state:	ds.b	1
	even
old_mfp:	ds.b	14
old_res:	ds.b	1
old_hz:		ds.b	1
old_linewid:	ds.b	1
old_fine:	ds.b	1
ticks:		ds.b	1
tick_phase:	ds.b	1
since_pic:	ds.b	1
td_vbl:		ds.b	1
old_tdd:	ds.b	1
	even
flip_vbl:	ds.w	1
est_logic:	ds.w	1
est_pic:	ds.w	1
kbd_sys:	ds.b	1
kbd_p1:		ds.b	1
kbd_p2:		ds.b	1
joy_p1:		ds.b	1
joy_p2:		ds.b	1
quit_flag:	ds.b	1
	even
    ifnd SIM
	ikbd_vars
	even
	borders_vars
	even
	jagpad_vars
	even
    endc
		ds.b	4096
own_stack_top:
